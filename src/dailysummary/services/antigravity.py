from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Callable, Protocol

from dailysummary.models import RSSRecord


class SummarizeFn(Protocol):
    def __call__(self, prompt: str) -> str: ...


_THOUGHT_BLOCK_RE = re.compile(r"<thought>.*?</thought>", re.DOTALL | re.IGNORECASE)
_MARKDOWN_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def clean_response(text: str) -> str:
    without_thoughts = _THOUGHT_BLOCK_RE.sub("", text).strip()
    with_html_bold = _MARKDOWN_BOLD_RE.sub(r"<b>\1</b>", without_thoughts)
    lines = [line for line in with_html_bold.splitlines() if line.strip() and not line.startswith("#")]
    return "\n".join(lines).strip()


def summarize_records_prompt(records: list[RSSRecord]) -> str:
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


def market_outlook_prompt(records: list[RSSRecord]) -> str:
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


@dataclass(slots=True)
class AntigravitySummarizer:
    """Generate text by shelling out to the Antigravity (`agy`) CLI in print mode.

    The prompt is passed as a single argv element (no shell), so quoting is never an
    issue. Returns the raw model stdout; callers apply :func:`clean_response`. On any
    CLI failure (non-zero exit, timeout, missing binary) an empty string is returned so
    the caller can fall back gracefully -- but the failure is logged to stderr so a
    silently degraded briefing surfaces in the systemd journal instead of looking clean.

    ``binary`` defaults to ``"agy"`` (resolved via PATH). Set it to an absolute path
    (via ``AGY_BIN``) when the runtime PATH may not include the CLI's install dir.
    """

    model: str
    binary: str = "agy"
    timeout: float = 330.0
    runner: Callable[..., subprocess.CompletedProcess] = field(default=subprocess.run)

    def __call__(self, prompt: str) -> str:
        try:
            result = self.runner(
                [self.binary, "-p", prompt, "--model", self.model],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            print(f"[antigravity] '{self.binary}' invocation failed: {exc}", file=sys.stderr)
            return ""
        if result.returncode != 0:
            tail = (result.stderr or "").strip().splitlines()[-1:]
            detail = tail[0] if tail else "no stderr"
            print(f"[antigravity] '{self.binary}' exited {result.returncode}: {detail}", file=sys.stderr)
            return ""
        return result.stdout or ""
