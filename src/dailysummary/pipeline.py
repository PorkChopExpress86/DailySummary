from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from time import time
from typing import Callable, Protocol

import httpx

from dailysummary.config import AppConfig
from dailysummary.constants import (
    DEFAULT_HISTORY_FILE,
    NEWS_FEEDS_GLOBAL,
    NEWS_FEEDS_HACKER_NEWS,
    NEWS_FEEDS_MARKET,
    NEWS_FEEDS_SP500,
    NEWS_FEEDS_US,
    SECTION_STEP_NAMES,
    SECTION_TITLES,
)
from dailysummary.formatting.html import escape_html_text, sanitize_summary_text
from dailysummary.models import BenchmarkRecord, RSSRecord, SectionPayload, SectionSpec
from dailysummary.publisher import (
    BriefingJournal,
    BriefingPublisher,
    TelegramDeliveryChannel,
)
from dailysummary.services.antigravity import AntigravitySummarizer, SummarizeFn
from dailysummary.services.environmental import EnvironmentalEngine
from dailysummary.services.news_engine import NewsSectionEngine
from dailysummary.services.pollen import fetch_pollen_data
from dailysummary.services.rss import parse_rss_items, select_impactful_records
from dailysummary.services.schoolcafe import fetch_schoolcafe_menu
from dailysummary.services.weather import fetch_best_weather_report


class SleepFn(Protocol):
    def __call__(self, seconds: float) -> None: ...


@dataclass(slots=True)
class ReportBuffer:
    sections: list[SectionPayload] = field(default_factory=list)

    def add(self, title: str, content: str, source_urls: tuple[str, ...] = ()) -> None:
        self.sections.append(SectionPayload(title=title, content=content, source_urls=source_urls))


@dataclass(slots=True)
class DailySummaryPipeline:
    config: AppConfig
    client: httpx.Client | object = field(
        default_factory=lambda: httpx.Client(timeout=httpx.Timeout(180.0, connect=10.0), follow_redirects=True)
    )
    history_file: Path = field(default_factory=lambda: Path(DEFAULT_HISTORY_FILE))
    summarizer: SummarizeFn | None = None
    market_summarizer: SummarizeFn | None = None
    news_engine: NewsSectionEngine | None = None
    environmental_engine: EnvironmentalEngine | None = None
    publisher: BriefingPublisher | None = None
    sleep_fn: SleepFn | None = None
    now_fn: Callable[[], datetime] = datetime.now
    time_fn: Callable[[], float] = time

    def __post_init__(self) -> None:
        if self.summarizer is None:
            self.summarizer = AntigravitySummarizer(
                model=self.config.agy_model, binary=self.config.agy_bin, timeout=self.config.agy_timeout
            )
        if self.market_summarizer is None:
            self.market_summarizer = AntigravitySummarizer(
                model=self.config.agy_market_model, binary=self.config.agy_bin, timeout=self.config.agy_timeout
            )
        if self.news_engine is None:
            self.news_engine = NewsSectionEngine(
                client=self.client,
                summarizer=self.summarizer,
                market_summarizer=self.market_summarizer,
                time_fn=self.time_fn,
            )
        if self.environmental_engine is None:
            self.environmental_engine = EnvironmentalEngine(
                client=self.client,
                user_agent=self.config.weather_user_agent,
                time_fn=self.time_fn,
            )
        if self.publisher is None:
            journal = BriefingJournal(
                history_file=self.history_file,
                now_fn=self.now_fn,
                time_fn=self.time_fn,
            )
            channel = TelegramDeliveryChannel(client=self.client, config=self.config)
            self.publisher = BriefingPublisher(
                channel=channel,
                journal=journal,
                force_flush=self.config.force_flush,
                now_fn=self.now_fn,
                time_fn=self.time_fn,
                sleep_fn=self.sleep_fn or __import__("time").sleep,
            )

    def _default_news_specs(self) -> list[SectionSpec]:
        return [
            SectionSpec(
                title=SECTION_TITLES[0],
                step_name="News: 🇺🇸 US News",
                feed_urls=tuple(NEWS_FEEDS_US),
                section_type="general",
                story_limit=self.config.news_story_limit,
                candidate_limit=self.config.news_candidate_limit,
                diversity_limit=self.config.news_story_limit,
            ),
            SectionSpec(
                title=SECTION_TITLES[1],
                step_name="News: 🌐 Global News",
                feed_urls=tuple(NEWS_FEEDS_GLOBAL),
                section_type="general",
                story_limit=self.config.news_story_limit,
                candidate_limit=self.config.news_candidate_limit,
                diversity_limit=self.config.news_story_limit,
            ),
            SectionSpec(
                title=SECTION_TITLES[2],
                step_name="News: 📈 Market Update",
                feed_urls=tuple(NEWS_FEEDS_MARKET),
                section_type="market",
                story_limit=self.config.news_story_limit,
                candidate_limit=self.config.news_candidate_limit,
                diversity_limit=self.config.news_story_limit,
            ),
            SectionSpec(
                title=SECTION_TITLES[3],
                step_name="News: 💻 Hacker News",
                feed_urls=tuple(NEWS_FEEDS_HACKER_NEWS),
                section_type="general",
                story_limit=self.config.news_story_limit,
                candidate_limit=self.config.news_candidate_limit,
                diversity_limit=self.config.news_story_limit,
            ),
            SectionSpec(
                title="📊 S&P 500 Deep-Dive",
                step_name="S&P 500",
                feed_urls=tuple(NEWS_FEEDS_SP500),
                section_type="sp500",
                story_limit=self.config.news_story_limit,
                candidate_limit=self.config.news_candidate_limit,
                diversity_limit=self.config.news_story_limit,
                requires_market_outlook=True,
            ),
        ]

    def fetch_rss_records(self, url: str, limit: int | None = None) -> list[RSSRecord]:
        response = self.client.get(url, headers={"User-Agent": "Mozilla/5.0"})
        return parse_rss_items(response.text, limit=limit or self.config.news_story_limit)

    def fetch_section_records(
        self,
        feed_urls: list[str],
        limit: int | None = None,
        *,
        section: str = "general",
        diversity_limit: int | None = None,
        exclude_urls: frozenset[str] = frozenset(),
    ) -> list[RSSRecord]:
        record_groups = [self.fetch_rss_records(url, limit=limit) for url in feed_urls]
        return select_impactful_records(
            record_groups,
            limit or self.config.news_candidate_limit,
            section=section,
            diversity_limit=diversity_limit or self.config.news_story_limit,
            exclude_urls=exclude_urls,
        )

    @staticmethod
    def format_weather_section(weather_raw: str, pollen_raw: str, allergens_raw: str) -> str:
        return f"{weather_raw}\n\n<b>🤧 Allergy:</b> {pollen_raw}\n{allergens_raw}."

    def flush_buffer(self, buffer: ReportBuffer, dry_run: bool = False) -> list[tuple[str, str]]:
        result = self.publisher.publish(buffer.sections, dry_run=dry_run)
        return list(result.delivered_sections)

    def build_report(self, target_date: date | None = None) -> tuple[ReportBuffer, dict[str, int]]:
        if target_date is None:
            target_date = self.now_fn().date()
        buffer = ReportBuffer()
        step_times: dict[str, int] = {}
        total_start = int(self.time_fn())

        previously_sent_urls = self.publisher.url_store.get_sent_urls(lookback_days=14)

        # 1. School Menu
        school_start = int(self.time_fn())
        if target_date.isoweekday() < 6:
            school_menu = fetch_schoolcafe_menu(self.client, self.config, target_date)
            if school_menu:
                display_date = target_date.strftime("%A, %B %d, %Y")
                buffer.add(f"🍴 School Lunch Menu ({display_date})", school_menu)
        step_times["School Menu"] = int(self.time_fn()) - school_start

        # 2. Weather & Allergy (Deep EnvironmentalEngine)
        env_briefing = self.environmental_engine.generate_briefing(self.config.user_zip_code, target_date)
        buffer.add(env_briefing.title, env_briefing.formatted_html)
        step_times["Weather & Allergy"] = env_briefing.duration_seconds

        # 3. News Sections (Deep NewsSectionEngine)
        specs = self._default_news_specs()
        news_result = self.news_engine.generate_sections(specs, exclude_urls=previously_sent_urls)

        for section in news_result.sections:
            if section.has_content:
                source_urls = tuple(story.record.link for story in section.stories if story.record.link)
                buffer.add(section.title, section.formatted_html, source_urls=source_urls)

            if section.market_outlook and section.market_outlook.assessment:
                buffer.add(
                    "🧭 S&P 500 Market Outlook",
                    f"<b>Market Outlook:</b> {section.market_outlook.assessment}",
                )

        step_times.update(news_result.step_times)

        total_duration = int(self.time_fn()) - total_start
        step_times["total_duration"] = total_duration
        return buffer, step_times

    def run(self, dry_run: bool = False, target_date: date | None = None) -> list[tuple[str, str]]:
        buffer, step_times = self.build_report(target_date=target_date)
        benchmark = BenchmarkRecord(
            total_duration_seconds=step_times.get("total_duration", 0),
            step_times_seconds={key: value for key, value in step_times.items() if key != "total_duration"},
            ordered_step_names=tuple(SECTION_STEP_NAMES),
            timestamp=int(self.time_fn()),
        )
        result = self.publisher.publish(buffer.sections, benchmark=benchmark, dry_run=dry_run)
        return list(result.delivered_sections)
