from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import time
from typing import Callable, Protocol, Sequence

from dailysummary.models import (
    MarketOutlook,
    NewsBatchResult,
    NewsSection,
    RSSRecord,
    SectionSpec,
    StorySummary,
)
from dailysummary.services.dedupe import apply_global_section_dedupe
from dailysummary.services.rss import parse_rss_items, select_impactful_records
from dailysummary.summarizer import BriefingSummarizer


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


# Raw items pulled per feed before ranking/exclusion, independent of a spec's
# candidate_limit (which caps the *selected* pool, not the raw fetch). Slow-churn
# feeds (financial news especially) can carry 20-30 items while the same handful
# of stories linger at the top for days; capping the raw fetch at candidate_limit
# meant the 14-day sent-URL exclusion only ever saw already-excluded items,
# starving the section even though fresher unsent stories existed further down.
_RAW_ITEM_FETCH_LIMIT = 40


@dataclass(slots=True)
class NewsSectionEngine:
    """Deep module coordinating the complete news briefing lifecycle.

    Encapsulates parallel RSS fetching, candidate scoring, global cross-section
    deduplication, parallel LLM summarization via BriefingSummarizer, market
    outlook analysis, HTML rendering, and benchmark timing.
    """

    client: SupportsGet
    summarizer: BriefingSummarizer
    time_fn: Callable[[], float] = time

    def _fetch_spec_candidates(
        self,
        spec: SectionSpec,
        exclude_urls: frozenset[str],
    ) -> list[RSSRecord]:
        record_groups: list[list[RSSRecord]] = []
        for url in spec.feed_urls:
            try:
                response = self.client.get(url, headers={"User-Agent": "Mozilla/5.0"})
                records = parse_rss_items(response.text, limit=_RAW_ITEM_FETCH_LIMIT)
                record_groups.append(records)
            except Exception:
                record_groups.append([])

        return select_impactful_records(
            record_groups,
            spec.candidate_limit,
            section=spec.section_type,
            diversity_limit=spec.diversity_limit,
            exclude_urls=exclude_urls,
        )

    def generate_sections(
        self,
        specs: Sequence[SectionSpec],
        *,
        exclude_urls: frozenset[str] = frozenset(),
        max_workers: int | None = None,
    ) -> NewsBatchResult:
        """Execute parallel aggregation, deduplication, summarization, and formatting."""
        if not specs:
            return NewsBatchResult(sections=(), step_times={})

        concurrency = max_workers or len(specs)
        spec_count = len(specs)
        candidate_records_by_spec: list[list[RSSRecord]] = [[] for _ in range(spec_count)]
        step_durations: dict[str, int] = {}

        # Phase 1: Parallel Fetch & Candidate Scoring
        def run_candidate_phase(index: int, spec: SectionSpec) -> tuple[int, list[RSSRecord], int]:
            start = self.time_fn()
            records = self._fetch_spec_candidates(spec, exclude_urls=exclude_urls)
            return index, records, int(self.time_fn() - start)

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            fetch_futures = [
                executor.submit(run_candidate_phase, i, spec) for i, spec in enumerate(specs)
            ]
            for future in fetch_futures:
                index, records, duration = future.result()
                candidate_records_by_spec[index] = records
                spec = specs[index]
                step_durations[spec.step_name] = duration

        # Phase 2: Global Cross-Section Deduplication
        deduped_records = apply_global_section_dedupe(candidate_records_by_spec)
        final_records_by_spec = [
            records[: specs[i].story_limit] for i, records in enumerate(deduped_records)
        ]

        # Phase 3: Parallel LLM Summarization & Market Assessment via BriefingSummarizer
        stories_by_spec: list[tuple[StorySummary, ...]] = [() for _ in range(spec_count)]
        outlook_by_spec: list[MarketOutlook | None] = [None for _ in range(spec_count)]

        def run_summary_phase(
            index: int, spec: SectionSpec
        ) -> tuple[int, tuple[StorySummary, ...], MarketOutlook | None, int]:
            start = self.time_fn()
            records = final_records_by_spec[index]
            stories = self.summarizer.summarize_stories(records)
            outlook = None
            if spec.requires_market_outlook and records:
                outlook = self.summarizer.assess_market_outlook(records, stories)
            return index, stories, outlook, int(self.time_fn() - start)

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            summary_futures = [
                executor.submit(run_summary_phase, i, spec) for i, spec in enumerate(specs)
            ]
            for future in summary_futures:
                index, stories, outlook, duration = future.result()
                stories_by_spec[index] = stories
                outlook_by_spec[index] = outlook
                spec = specs[index]
                step_durations[spec.step_name] = step_durations.get(spec.step_name, 0) + duration

        # Phase 4: Construct NewsSection Domain Objects
        sections: list[NewsSection] = []
        for index, spec in enumerate(specs):
            stories = stories_by_spec[index]
            outlook = outlook_by_spec[index]

            html_parts: list[str] = [story.formatted_html for story in stories]
            formatted_html = "\n".join(html_parts).strip()
            sections.append(
                NewsSection(
                    title=spec.title,
                    step_name=spec.step_name,
                    stories=stories,
                    formatted_html=formatted_html,
                    market_outlook=outlook,
                    duration_seconds=step_durations.get(spec.step_name, 0),
                )
            )

        return NewsBatchResult(sections=tuple(sections), step_times=step_durations)
