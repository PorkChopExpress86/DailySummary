from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from time import time
from typing import Callable, Iterable

from dailysummary.config import AppConfig
from dailysummary.constants import (
    NEWS_FEEDS_GLOBAL,
    NEWS_FEEDS_HACKER_NEWS,
    NEWS_FEEDS_MARKET,
    NEWS_FEEDS_SP500,
    NEWS_FEEDS_US,
)
from dailysummary.models import Briefing, BriefingEntry, NewsSection, SectionPayload, SectionSpec
from dailysummary.publisher import SentUrlStore
from dailysummary.services.environmental import EnvironmentalEngine
from dailysummary.services.news_engine import NewsSectionEngine
from dailysummary.services.schoolcafe import SupportsGet, fetch_schoolcafe_menu


def _news_entry(spec: SectionSpec) -> BriefingEntry:
    """Wrap a news spec as a table row — title and step name are never retyped."""
    return BriefingEntry(kind="news", title=spec.title, step_name=spec.step_name, news_spec=spec)


def default_briefing_table(config: AppConfig) -> tuple[BriefingEntry, ...]:
    """The ordered briefing table: the single answer to what ships, and in what order.

    Row order is the delivered message order, and the benchmark's step ordering is
    derived from it — so a section cannot appear in one and be missing from the other.
    """

    def news_spec(
        title: str,
        step_name: str,
        feed_urls: list[str],
        *,
        section_type: str = "general",
        requires_market_outlook: bool = False,
    ) -> SectionSpec:
        return SectionSpec(
            title=title,
            step_name=step_name,
            feed_urls=tuple(feed_urls),
            section_type=section_type,
            story_limit=config.news_story_limit,
            candidate_limit=config.news_candidate_limit,
            diversity_limit=config.news_story_limit,
            requires_market_outlook=requires_market_outlook,
        )

    return (
        # The composer appends the serving date: "🍴 School Lunch Menu (Monday, April 27, 2026)".
        BriefingEntry(kind="school_menu", title="🍴 School Lunch Menu", step_name="School Menu"),
        # Title is owned by EnvironmentalBriefing (it carries the ZIP), not by this row.
        BriefingEntry(kind="environmental", title="", step_name="Weather & Allergy"),
        _news_entry(news_spec("🇺🇸 US News", "News: 🇺🇸 US News", NEWS_FEEDS_US)),
        _news_entry(news_spec("🌐 Global News", "News: 🌐 Global News", NEWS_FEEDS_GLOBAL)),
        _news_entry(
            news_spec("📈 Market Update", "News: 📈 Market Update", NEWS_FEEDS_MARKET, section_type="market")
        ),
        _news_entry(news_spec("💻 Hacker News", "News: 💻 Hacker News", NEWS_FEEDS_HACKER_NEWS)),
        _news_entry(
            news_spec(
                "📊 S&P 500 Deep-Dive",
                "S&P 500",
                NEWS_FEEDS_SP500,
                section_type="sp500",
                requires_market_outlook=True,
            )
        ),
        # Derived from the S&P row's outlook; its duration is counted inside "S&P 500".
        BriefingEntry(kind="market_outlook", title="🧭 S&P 500 Market Outlook"),
    )


@dataclass(slots=True)
class BriefingComposer:
    """Deep module turning the briefing table into delivered sections and telemetry.

    Runs the school menu, environmental and news phases in that order, then lays the
    results out in table order. Section titles, message order, benchmark step names
    and the anti-repetition window all resolve here — callers supply only a date.
    """

    config: AppConfig
    client: SupportsGet
    environmental_engine: EnvironmentalEngine
    news_engine: NewsSectionEngine
    url_store: SentUrlStore
    entries: tuple[BriefingEntry, ...] = ()
    lookback_days: int = 14
    now_fn: Callable[[], datetime] = datetime.now
    time_fn: Callable[[], float] = time

    def __post_init__(self) -> None:
        if not self.entries:
            self.entries = default_briefing_table(self.config)

    @property
    def ordered_step_names(self) -> tuple[str, ...]:
        return tuple(entry.step_name for entry in self.entries if entry.step_name)

    def compose(self, target_date: date | None = None) -> Briefing:
        if target_date is None:
            target_date = self.now_fn().date()

        step_times: dict[str, int] = {}
        total_start = int(self.time_fn())
        exclude_urls = self.url_store.get_sent_urls(lookback_days=self.lookback_days)

        # Phase 1: School menu — a row records its step even on days it produces nothing.
        menu_entry = self._entry_of_kind("school_menu")
        school_menu: str | None = None
        if menu_entry is not None:
            start = int(self.time_fn())
            if target_date.isoweekday() < 6:
                school_menu = fetch_schoolcafe_menu(self.client, self.config, target_date)
            step_times[menu_entry.step_name] = int(self.time_fn()) - start

        # Phase 2: Weather & allergy
        env_entry = self._entry_of_kind("environmental")
        env_briefing = None
        if env_entry is not None:
            env_briefing = self.environmental_engine.generate_briefing(
                self.config.user_zip_code, target_date
            )
            step_times[env_entry.step_name] = env_briefing.duration_seconds

        # Phase 3: News — one batched call so cross-section deduplication still sees every candidate.
        news_entries = [entry for entry in self.entries if entry.kind == "news" and entry.news_spec]
        sections_by_step: dict[str, NewsSection] = {}
        if news_entries:
            news_result = self.news_engine.generate_sections(
                [entry.news_spec for entry in news_entries], exclude_urls=exclude_urls
            )
            sections_by_step = {section.step_name: section for section in news_result.sections}
            step_times.update(news_result.step_times)

        # Layout: table order is delivery order.
        payloads: list[SectionPayload] = []
        for entry in self.entries:
            if entry.kind == "school_menu" and school_menu:
                display_date = target_date.strftime("%A, %B %d, %Y")
                payloads.append(
                    SectionPayload(title=f"{entry.title} ({display_date})", content=school_menu)
                )
            elif entry.kind == "environmental" and env_briefing is not None:
                payloads.append(
                    SectionPayload(title=env_briefing.title, content=env_briefing.formatted_html)
                )
            elif entry.kind == "news":
                section = sections_by_step.get(entry.step_name)
                if section is not None and section.has_content:
                    source_urls = tuple(
                        story.record.link for story in section.stories if story.record.link
                    )
                    payloads.append(
                        SectionPayload(
                            title=section.title,
                            content=section.formatted_html,
                            source_urls=source_urls,
                        )
                    )
            elif entry.kind == "market_outlook":
                assessment = self._first_outlook_assessment(sections_by_step.values())
                if assessment:
                    payloads.append(
                        SectionPayload(
                            title=entry.title,
                            content=f"<b>Market Outlook:</b> {assessment}",
                        )
                    )

        return Briefing(
            sections=tuple(payloads),
            step_times=step_times,
            ordered_step_names=self.ordered_step_names,
            total_duration_seconds=int(self.time_fn()) - total_start,
        )

    def _entry_of_kind(self, kind: str) -> BriefingEntry | None:
        return next((entry for entry in self.entries if entry.kind == kind), None)

    @staticmethod
    def _first_outlook_assessment(sections: Iterable[NewsSection]) -> str:
        for section in sections:
            if section.market_outlook and section.market_outlook.assessment:
                return section.market_outlook.assessment
        return ""
