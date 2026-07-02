from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
    URL_POLLEN,
)
from dailysummary.formatting.html import escape_html_text, sanitize_summary_text
from dailysummary.models import RSSRecord
from dailysummary.services.antigravity import (
    AntigravitySummarizer,
    SummarizeFn,
    clean_response,
    market_outlook_prompt,
    summarize_records_prompt,
)
from dailysummary.services.dedupe import apply_global_section_dedupe
from dailysummary.services.history import cleanup_old_logs, load_sent_urls, log_benchmark_to_json, log_to_json
from dailysummary.services.pollen import fetch_pollen_data
from dailysummary.services.rss import parse_rss_items, select_impactful_records
from dailysummary.services.schoolcafe import fetch_schoolcafe_menu
from dailysummary.services.telegram import send_telegram
from dailysummary.services.weather import fetch_best_weather_report


class SleepFn(Protocol):
    def __call__(self, seconds: float) -> None: ...


@dataclass(slots=True)
class ReportBuffer:
    sections: list[tuple[str, str]] = field(default_factory=list)

    def add(self, title: str, content: str) -> None:
        self.sections.append((title, content))


@dataclass(slots=True)
class DailySummaryPipeline:
    config: AppConfig
    client: httpx.Client | object = field(
        default_factory=lambda: httpx.Client(timeout=httpx.Timeout(180.0, connect=10.0), follow_redirects=True)
    )
    history_file: Path = field(default_factory=lambda: Path(DEFAULT_HISTORY_FILE))
    summarizer: SummarizeFn | None = None
    market_summarizer: SummarizeFn | None = None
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

    def summarize_records(self, records: list[RSSRecord]) -> list[str]:
        prompt = summarize_records_prompt(records)
        response_text = clean_response(self.summarizer(prompt))
        return [line.strip() for line in response_text.splitlines() if line.strip()]

    def assess_market_outlook(self, records: list[RSSRecord]) -> str:
        """Run a focused, stronger-model agy pass for a pointed S&P 500 outlook.

        Returns a single-line assessment (empty on failure so the caller falls back to
        :meth:`extract_market_outlook`).
        """
        outlook = clean_response(self.market_summarizer(market_outlook_prompt(records)))
        return " ".join(line.strip() for line in outlook.splitlines() if line.strip())

    @staticmethod
    def format_weather_section(weather_raw: str, pollen_raw: str, allergens_raw: str) -> str:
        return f"{weather_raw}\n\n<b>🤧 Allergy:</b> {pollen_raw}\n{allergens_raw}."

    @staticmethod
    def is_raw_url_block(text: str) -> bool:
        return text.startswith("http://") or text.startswith("https://")

    @staticmethod
    def extract_market_outlook(summaries: list[str]) -> str:
        for line in reversed(summaries):
            if line.lower().startswith("market outlook:"):
                return sanitize_summary_text(line.split(":", 1)[1].strip())
        return (
            "Mixed signals across the latest S&amp;P 500 headlines; watch earnings, rates, "
            "and policy risk before making short-term moves."
        )

    def format_news_with_links(
        self,
        records: list[RSSRecord],
        summaries: list[str],
        is_sp500: bool,
        market_outlook: str | None = None,
    ) -> str:
        summary_lines = []
        raw_url_block = False
        if summaries and isinstance(summaries[0], str):
            raw_url_block = self.is_raw_url_block(summaries[0])
        if not raw_url_block:
            for line in summaries:
                cleaned = line.strip().lstrip("-*0123456789.) ")
                if not cleaned or cleaned.lower().startswith("market outlook:"):
                    continue
                summary_lines.append(cleaned)

        output_lines: list[str] = []
        for idx, record in enumerate(records):
            summary = summary_lines[idx] if idx < len(summary_lines) else record.description
            output_lines.append(
                f'- <a href="{escape_html_text(record.link)}">{escape_html_text(record.title)}</a>'
            )
            output_lines.append(sanitize_summary_text(summary))

        if is_sp500:
            if market_outlook:
                outlook_html = sanitize_summary_text(market_outlook)
            else:
                outlook_html = self.extract_market_outlook(summaries)
            output_lines.append(f"<b>Market Outlook:</b> {outlook_html}")
        return "\n".join(output_lines).strip()

    def _maybe_wait_for_flush(self) -> None:
        if self.config.force_flush:
            return
        sleep_fn = self.sleep_fn or __import__("time").sleep
        while int(self.now_fn().strftime("%H%M")) < 545:
            sleep_fn(30)

    def flush_buffer(self, buffer: ReportBuffer, dry_run: bool = False) -> list[tuple[str, str]]:
        if not dry_run:
            self._maybe_wait_for_flush()
        delivered = []
        for title, body in buffer.sections:
            delivered.append((title, body))
            if not dry_run:
                send_telegram(self.client, self.config, title, body)
                log_to_json(self.history_file, title, body, timestamp=int(self.time_fn()))
                sleep_fn = self.sleep_fn or __import__("time").sleep
                sleep_fn(2)
        if not dry_run:
            cleanup_old_logs(self.history_file, now_timestamp=int(self.time_fn()))
        return delivered

    def build_report(self, target_date: date | None = None) -> tuple[ReportBuffer, dict[str, int]]:
        if target_date is None:
            target_date = self.now_fn().date()
        buffer = ReportBuffer()
        step_times: dict[str, int] = {}
        total_start = int(self.time_fn())

        previously_sent_urls = load_sent_urls(self.history_file)

        school_start = int(self.time_fn())
        if target_date.isoweekday() < 6:
            school_menu = fetch_schoolcafe_menu(self.client, self.config, target_date)
            if school_menu:
                display_date = target_date.strftime("%A, %B %d, %Y")
                buffer.add(f"🍴 School Lunch Menu ({display_date})", school_menu)
        step_times["School Menu"] = int(self.time_fn()) - school_start

        weather_start = int(self.time_fn())
        weather_raw = fetch_best_weather_report(self.client, self.config.user_zip_code, self.config.weather_user_agent)
        pollen_raw, allergens_raw = fetch_pollen_data(self.client, URL_POLLEN)
        buffer.add(
            f"☀️ Weather & Allergy - {self.config.user_zip_code}",
            self.format_weather_section(weather_raw, pollen_raw, allergens_raw),
        )
        step_times["Weather & Allergy"] = int(self.time_fn()) - weather_start

        feeds = [NEWS_FEEDS_US, NEWS_FEEDS_GLOBAL, NEWS_FEEDS_MARKET, NEWS_FEEDS_HACKER_NEWS]
        sp500_index = len(feeds)
        section_count = len(feeds) + 1
        section_records: list[list[RSSRecord]] = [[] for _ in range(section_count)]
        section_summaries: list[list[str]] = [[] for _ in range(section_count)]

        def build_news_candidates(index: int, feed_group: list[str], is_sp500: bool = False):
            start = int(self.time_fn())
            section_name = "sp500" if is_sp500 else ("market" if index == 2 else "general")
            records = self.fetch_section_records(
                feed_group,
                limit=self.config.news_candidate_limit,
                section=section_name,
                diversity_limit=self.config.news_story_limit,
                exclude_urls=previously_sent_urls,
            )
            name = f"News: {SECTION_TITLES[index]}" if not is_sp500 else "S&P 500"
            return index, records, int(self.time_fn()) - start, name

        with ThreadPoolExecutor(max_workers=section_count) as executor:
            futures = [executor.submit(build_news_candidates, i, feed_group, False) for i, feed_group in enumerate(feeds)]
            futures.append(executor.submit(build_news_candidates, sp500_index, NEWS_FEEDS_SP500, True))
            for future in futures:
                index, records, duration, name = future.result()
                section_records[index] = records
                step_times[name] = duration

        section_records, section_summaries = apply_global_section_dedupe(section_records, section_summaries)
        section_records = [records[: self.config.news_story_limit] for records in section_records]

        def summarize_news_section(index: int, is_sp500: bool = False):
            start = int(self.time_fn())
            records = section_records[index]
            summaries = self.summarize_records(records) if records else []
            outlook = self.assess_market_outlook(records) if (is_sp500 and records) else None
            name = f"News: {SECTION_TITLES[index]}" if not is_sp500 else "S&P 500"
            return index, summaries, outlook, int(self.time_fn()) - start, name

        market_outlook: str | None = None
        with ThreadPoolExecutor(max_workers=section_count) as executor:
            futures = [executor.submit(summarize_news_section, i, False) for i in range(len(feeds))]
            futures.append(executor.submit(summarize_news_section, sp500_index, True))
            for future in futures:
                index, summaries, outlook, duration, name = future.result()
                section_summaries[index] = summaries
                if index == sp500_index:
                    market_outlook = outlook
                step_times[name] = step_times.get(name, 0) + duration

        for idx, title in enumerate(SECTION_TITLES):
            if section_records[idx]:
                buffer.add(title, self.format_news_with_links(section_records[idx], section_summaries[idx], False))
        if section_records[sp500_index]:
            buffer.add(
                "📊 S&P 500 Deep-Dive",
                self.format_news_with_links(
                    section_records[sp500_index],
                    section_summaries[sp500_index],
                    True,
                    market_outlook=market_outlook,
                ),
            )

        total_duration = int(self.time_fn()) - total_start
        step_times["total_duration"] = total_duration
        return buffer, step_times

    def run(self, dry_run: bool = False, target_date: date | None = None) -> list[tuple[str, str]]:
        buffer, step_times = self.build_report(target_date=target_date)
        delivered = self.flush_buffer(buffer, dry_run=dry_run)
        if not dry_run:
            log_benchmark_to_json(
                self.history_file,
                step_times.get("total_duration", 0),
                {key: value for key, value in step_times.items() if key != "total_duration"},
                SECTION_STEP_NAMES,
                timestamp=int(self.time_fn()),
            )
        return delivered
