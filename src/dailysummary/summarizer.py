from __future__ import annotations

from dataclasses import dataclass, field
import html as html_lib
import re
import subprocess
import sys
from typing import Callable, Protocol, Sequence

from dailysummary.formatting.html import escape_html_text
from dailysummary.models import MarketOutlook, RSSRecord, StorySummary


# ============================================================================
# Low-Level Adapter Protocol (LLM Execution Seam)
# ============================================================================

class SummarizerBackend(Protocol):
    """Execution adapter protocol decoupling LLM invocation from completion logic."""

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        """Execute raw prompt against model backend, returning raw stdout/text."""
        ...


@dataclass(slots=True)
class AntigravityBackend:
    """Production adapter invoking Antigravity CLI via subprocess."""

    model: str
    binary: str = "agy"
    timeout: float = 330.0
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        target_model = model or self.model
        try:
            result = self.runner(
                [self.binary, "-p", prompt, "--model", target_model],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            if result.returncode != 0:
                print(f"[AntigravityBackend] '{self.binary}' exited {result.returncode}: {result.stderr}", file=sys.stderr)
                return ""
            return result.stdout or ""
        except (subprocess.TimeoutExpired, OSError) as exc:
            print(f"[AntigravityBackend] Invocation failed: {exc}", file=sys.stderr)
            return ""


# ============================================================================
# Output Validation & Sanitization Engine
# ============================================================================

class OutputValidator:
    """Encapsulates completion validation, regex filtering, and safe HTML transformation."""

    _THOUGHT_BLOCK_RE = re.compile(r"<thought>.*?</thought>", re.DOTALL | re.IGNORECASE)
    _MARKDOWN_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
    _ALLOWED_BOLD_TAG_RE = re.compile(r"&lt;(/?b)&gt;", re.IGNORECASE)
    _LINK_TAG_RE = re.compile(r"</?a[^>]*>", re.IGNORECASE)

    @classmethod
    def sanitize_html(cls, text: str) -> str:
        """Sanitize text in a single pass to eliminate the double-sanitization trap."""
        without_thoughts = cls._THOUGHT_BLOCK_RE.sub("", text).strip()
        with_bold_tokens = cls._MARKDOWN_BOLD_RE.sub(r"<b>\1</b>", without_thoughts)
        without_links = cls._LINK_TAG_RE.sub("", with_bold_tokens)
        escaped = html_lib.escape(without_links, quote=True)
        return cls._ALLOWED_BOLD_TAG_RE.sub(r"<\1>", escaped)

    @classmethod
    def is_raw_url_dump(cls, line: str) -> bool:
        """Check whether LLM hallucinated/dumped raw web links instead of summarizing."""
        cleaned = line.strip().lower()
        return cleaned.startswith("http://") or cleaned.startswith("https://")

    @classmethod
    def clean_and_split_lines(cls, text: str) -> list[str]:
        """Extract non-empty, non-header content lines and clean list decorators."""
        cleaned_text = cls._THOUGHT_BLOCK_RE.sub("", text).strip()
        lines: list[str] = []
        for raw_line in cleaned_text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            line = line.lstrip("-*0123456789.) ")
            if line and not line.lower().startswith("market outlook:"):
                lines.append(line)
        return lines

    @classmethod
    def validate_story_contract(
        cls,
        raw_output: str,
        records: Sequence[RSSRecord],
    ) -> list[str]:
        """Validate N-in / N-out line contracts, falling back to record descriptions on mismatch."""
        if not records:
            return []

        lines = cls.clean_and_split_lines(raw_output)

        # Immediate fallback if backend failed, dumped URLs, or produced zero lines
        if not lines or cls.is_raw_url_dump(lines[0]):
            return [record.description for record in records]

        validated: list[str] = []
        for i, record in enumerate(records):
            if i < len(lines) and lines[i].strip() and not cls.is_raw_url_dump(lines[i]):
                validated.append(lines[i].strip())
            else:
                validated.append(record.description)
        return validated


# ============================================================================
# High-Leverage Deep Module Interface
# ============================================================================

@dataclass(slots=True)
class BriefingSummarizer:
    """Deep module coordinating prompt generation, LLM completion, validation, and domain mapping."""

    backend: SummarizerBackend
    market_backend: SummarizerBackend | None = None
    validator: type[OutputValidator] = OutputValidator

    def summarize_stories(self, records: Sequence[RSSRecord]) -> tuple[StorySummary, ...]:
        """Summarize news records with guaranteed 1:1 cardinality and safe HTML formatting."""
        if not records:
            return ()

        prompt = self._build_news_prompt(records)
        raw_output = self._safe_complete(self.backend, prompt)
        validated_summaries = self.validator.validate_story_contract(raw_output, records)

        stories: list[StorySummary] = []
        for record, summary_text in zip(records, validated_summaries):
            sanitized_summary = self.validator.sanitize_html(summary_text)
            escaped_link = escape_html_text(record.link)
            escaped_title = escape_html_text(record.title)
            formatted_html = f'- <a href="{escaped_link}">{escaped_title}</a>\n{sanitized_summary}'

            stories.append(
                StorySummary(
                    record=record,
                    summary=summary_text,
                    formatted_html=formatted_html,
                )
            )
        return tuple(stories)

    def assess_market_outlook(
        self,
        records: Sequence[RSSRecord],
        story_summaries: Sequence[StorySummary] = (),
    ) -> MarketOutlook:
        """Synthesize market headlines into a high-conviction outlook."""
        if not records:
            return MarketOutlook(assessment="", is_fallback=True)

        target_backend = self.market_backend or self.backend
        prompt = self._build_market_prompt(records)
        raw_output = self._safe_complete(target_backend, prompt)

        if raw_output:
            lines = self.validator.clean_and_split_lines(raw_output)
            if lines and not self.validator.is_raw_url_dump(lines[0]):
                outlook_text = " ".join(lines)
                return MarketOutlook(
                    assessment=self.validator.sanitize_html(outlook_text),
                    is_fallback=False,
                )

        # Fallback: inspect story summaries for market outlook line, or provide curated default
        for story in reversed(story_summaries):
            if story.summary.lower().startswith("market outlook:"):
                extracted = story.summary.split(":", 1)[1].strip()
                return MarketOutlook(
                    assessment=self.validator.sanitize_html(extracted),
                    is_fallback=True,
                )

        default_outlook = (
            "Mixed signals across the latest S&P 500 headlines; watch earnings, rates, "
            "and policy risk before making short-term moves."
        )
        return MarketOutlook(
            assessment=self.validator.sanitize_html(default_outlook),
            is_fallback=True,
        )

    def summarize_test_report(self, test_output: str, exit_code: int) -> str:
        """Summarize pytest execution output into a formatted Telegram QA message."""
        status = "✅ ALL TESTS PASSED" if exit_code == 0 else "❌ TESTS FAILED"
        # Truncate large test output safely to avoid token limit overflow
        trimmed_output = test_output[-3500:] if len(test_output) > 3500 else test_output
        prompt = (
            "You are a QA Assistant. Summarize the following test execution report into a concise Telegram message.\n"
            "Highlight the status (Pass/Fail) and any specific failures if they exist.\n"
            "Use <b>bold</b> for the status.\n"
            f"Report:\n{trimmed_output}"
        )
        raw_output = self._safe_complete(self.backend, prompt)
        if not raw_output:
            raw_output = trimmed_output

        sanitized_summary = self.validator.sanitize_html(raw_output)
        return f"🔬 Weekly Test Report: {status}\n\n{sanitized_summary}"

    def _safe_complete(self, backend: SummarizerBackend, prompt: str) -> str:
        try:
            return backend.complete(prompt)
        except Exception as exc:
            print(f"[BriefingSummarizer] Backend execution error: {exc}", file=sys.stderr)
            return ""

    def _build_news_prompt(self, records: Sequence[RSSRecord]) -> str:
        prompt = (
            "You are a professional news curator. For each RSS item below, write exactly one concise 1-2 sentence summary.\n\n"
            "OUTPUT RULES:\n"
            "1. Return one summary per input item, in the same order.\n"
            "2. Put each summary on its own single line. Do not include article titles, URLs, bullets, numbering, intro text, or conclusions.\n"
            "3. Use <b>...</b> only for rare emphasis. Do not use links or markdown.\n"
            "4. If an item is unclear, summarize the supplied description.\n\n"
            "Items:"
        )
        for idx, record in enumerate(records, start=1):
            prompt += f"\n{idx}. TITLE: {record.title}\nDESC: {record.description}"
        return prompt

    def _build_market_prompt(self, records: Sequence[RSSRecord]) -> str:
        prompt = (
            "You are a sharp, decisive equity market strategist. Based ONLY on today's S&P 500 headlines below, "
            "write a pointed near-term (next 1-2 weeks) outlook for the S&P 500.\n\n"
            "REQUIREMENTS:\n"
            "- 2 to 4 sentences of plain prose on a single line. No bullets, no markdown, no preamble, no title.\n"
            "- State a clear directional bias (lean bullish, lean bearish, or range-bound) with conviction.\n"
            "- Name the single dominant driver and the one key risk that could flip the thesis.\n"
            "- End with one concrete thing to watch.\n"
            "- Use <b>...</b> only for one or two key terms. Do not begin with 'Market Outlook'.\n\n"
            "Headlines:"
        )
        for idx, record in enumerate(records, start=1):
            prompt += f"\n{idx}. TITLE: {record.title}\nDESC: {record.description}"
        return prompt
