from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from time import sleep, time
from typing import Callable, Protocol

import httpx

from dailysummary.briefing import BriefingComposer
from dailysummary.config import AppConfig
from dailysummary.constants import DEFAULT_HISTORY_FILE
from dailysummary.models import BenchmarkRecord
from dailysummary.publisher import (
    BriefingJournal,
    BriefingPublisher,
    TelegramDeliveryChannel,
)
from dailysummary.services.environmental import EnvironmentalEngine
from dailysummary.services.news_engine import NewsSectionEngine
from dailysummary.summarizer import AntigravityBackend, BriefingSummarizer


class SleepFn(Protocol):
    def __call__(self, seconds: float) -> None: ...


@dataclass(slots=True)
class DailySummaryPipeline:
    config: AppConfig
    client: httpx.Client | object = field(
        default_factory=lambda: httpx.Client(timeout=httpx.Timeout(180.0, connect=10.0), follow_redirects=True)
    )
    history_file: Path = field(default_factory=lambda: Path(DEFAULT_HISTORY_FILE))
    summarizer: BriefingSummarizer | None = None
    news_engine: NewsSectionEngine | None = None
    environmental_engine: EnvironmentalEngine | None = None
    publisher: BriefingPublisher | None = None
    composer: BriefingComposer | None = None
    sleep_fn: SleepFn | None = None
    now_fn: Callable[[], datetime] = datetime.now
    time_fn: Callable[[], float] = time

    def __post_init__(self) -> None:
        if self.summarizer is None:
            self.summarizer = BriefingSummarizer(
                backend=AntigravityBackend(
                    model=self.config.agy_model,
                    binary=self.config.agy_bin,
                    timeout=self.config.agy_timeout,
                ),
                market_backend=AntigravityBackend(
                    model=self.config.agy_market_model,
                    binary=self.config.agy_bin,
                    timeout=self.config.agy_timeout,
                ),
            )
        if self.news_engine is None:
            self.news_engine = NewsSectionEngine(
                client=self.client,
                summarizer=self.summarizer,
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
                sleep_fn=self.sleep_fn or sleep,
            )
        if self.composer is None:
            self.composer = BriefingComposer(
                config=self.config,
                client=self.client,
                environmental_engine=self.environmental_engine,
                news_engine=self.news_engine,
                url_store=self.publisher.url_store,
                now_fn=self.now_fn,
                time_fn=self.time_fn,
            )

    def run(self, dry_run: bool = False, target_date: date | None = None) -> list[tuple[str, str]]:
        briefing = self.composer.compose(target_date)
        benchmark = BenchmarkRecord(
            total_duration_seconds=briefing.total_duration_seconds,
            step_times_seconds=dict(briefing.step_times),
            ordered_step_names=briefing.ordered_step_names,
            timestamp=int(self.time_fn()),
        )
        result = self.publisher.publish(briefing.sections, benchmark=benchmark, dry_run=dry_run)
        return list(result.delivered_sections)
