from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time as dt_time
import html as html_lib
import json
from pathlib import Path
import re
import tempfile
import time
from typing import Callable, Protocol, Sequence

from dailysummary.config import AppConfig
from dailysummary.models import (
    BenchmarkRecord,
    DeliveryResult,
    JournalEntry,
    SectionPayload,
)
from dailysummary.services.dedupe import normalize_url_key
from dailysummary.services.telegram import send_telegram


class SupportsPost(Protocol):
    def post(self, url: str, *, data: dict[str, str] | None = None): ...


class DeliveryChannel(Protocol):
    def send(self, header: str, body: str) -> None: ...


class SentUrlStore(Protocol):
    def get_sent_urls(self, lookback_days: int = 14) -> frozenset[str]: ...


class SleepFn(Protocol):
    def __call__(self, seconds: float) -> None: ...


@dataclass(slots=True)
class TelegramDeliveryChannel:
    client: SupportsPost
    config: AppConfig

    def send(self, header: str, body: str) -> None:
        send_telegram(self.client, self.config, header, body)


_HREF_RE = re.compile(r'href="([^"]+)"')


@dataclass(slots=True)
class BriefingJournal:
    """Atomic file-backed journal managing history records, benchmarks, and sent URL queries."""

    history_file: Path
    retention_days: int = 30
    now_fn: Callable[[], datetime] = datetime.now
    time_fn: Callable[[], float] = time.time

    def _read_all(self) -> list[JournalEntry]:
        if not self.history_file.exists():
            return []
        try:
            raw_data = json.loads(self.history_file.read_text(encoding="utf-8"))
            if not isinstance(raw_data, list):
                return []
            return [JournalEntry.from_dict(d) for d in raw_data if isinstance(d, dict)]
        except (json.JSONDecodeError, OSError):
            return []

    def _atomic_write(self, entries: list[JournalEntry]) -> None:
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        payload = [e.to_dict() for e in entries]
        json_text = json.dumps(payload, ensure_ascii=False, indent=2)

        temp_dir = self.history_file.parent
        with tempfile.NamedTemporaryFile("w", dir=temp_dir, delete=False, encoding="utf-8") as tf:
            tf.write(json_text)
            temp_path = Path(tf.name)

        temp_path.replace(self.history_file)

    def get_sent_urls(self, lookback_days: int = 14) -> frozenset[str]:
        """Extract URLs directly from structured entries without HTML regex parsing.

        Falls back to regex extraction for legacy records lacking source_urls.
        """
        if not self.history_file.exists():
            return frozenset()

        cutoff = int(self.time_fn()) - (lookback_days * 86400)
        entries = self._read_all()
        urls: set[str] = set()

        for entry in entries:
            if entry.timestamp <= cutoff:
                continue
            if entry.source_urls:
                urls.update(entry.source_urls)
            else:
                for raw_url in _HREF_RE.findall(entry.content):
                    normalized = normalize_url_key(html_lib.unescape(raw_url))
                    if normalized:
                        urls.add(normalized)

        return frozenset(urls)

    def commit_run(
        self,
        sections: Sequence[SectionPayload],
        benchmark: BenchmarkRecord | None = None,
        *,
        timestamp: int | None = None,
    ) -> None:
        """Atomically persist delivered sections, benchmark record, and prune expired logs."""
        ts = timestamp if timestamp is not None else int(self.time_fn())
        existing = self._read_all()

        new_entries: list[JournalEntry] = []
        for sec in sections:
            new_entries.append(
                JournalEntry(
                    timestamp=ts,
                    title=sec.title,
                    content=sec.content,
                    source_urls=sec.source_urls,
                )
            )

        if benchmark is not None:
            new_entries.append(
                JournalEntry(
                    timestamp=ts,
                    title="⏱️ Performance Benchmark",
                    content=benchmark.formatted_summary,
                    total_duration_seconds=benchmark.total_duration_seconds,
                    step_times_seconds=benchmark.step_times_seconds,
                )
            )

        retention_cutoff = ts - (self.retention_days * 86400)
        retained = [e for e in existing if e.timestamp > retention_cutoff]
        retained.extend(new_entries)

        self._atomic_write(retained)


@dataclass(slots=True)
class BriefingPublisher:
    """Deep module coordinating schedule release, channel dispatch, rate-limiting, and atomic persistence."""

    channel: DeliveryChannel
    journal: BriefingJournal
    flush_time: dt_time = dt_time(5, 45)
    inter_message_delay_seconds: float = 2.0
    schedule_poll_interval_seconds: float = 30.0
    force_flush: bool = False
    now_fn: Callable[[], datetime] = datetime.now
    time_fn: Callable[[], float] = time.time
    sleep_fn: SleepFn = time.sleep

    @property
    def url_store(self) -> SentUrlStore:
        return self.journal

    def wait_until_schedule(self) -> float:
        """Hold execution until the target flush time (05:45) unless force_flush is active."""
        if self.force_flush:
            return 0.0

        waited = 0.0
        target_minutes = self.flush_time.hour * 60 + self.flush_time.minute

        while True:
            now = self.now_fn()
            current_minutes = now.hour * 60 + now.minute
            if current_minutes >= target_minutes:
                break
            self.sleep_fn(self.schedule_poll_interval_seconds)
            waited += self.schedule_poll_interval_seconds

        return waited

    def publish(
        self,
        sections: Sequence[SectionPayload | tuple[str, str]],
        benchmark: BenchmarkRecord | None = None,
        *,
        dry_run: bool = False,
    ) -> DeliveryResult:
        """Execute complete delivery lifecycle: schedule wait -> rate-limited dispatch -> 1-shot atomic commit."""
        waited_seconds = 0.0
        delivered_pairs: list[tuple[str, str]] = []
        payloads: list[SectionPayload] = []

        for item in sections:
            if isinstance(item, SectionPayload):
                payloads.append(item)
                delivered_pairs.append((item.title, item.content))
            else:
                title, content = item
                payloads.append(SectionPayload(title=title, content=content))
                delivered_pairs.append((title, content))

        if not dry_run:
            waited_seconds = self.wait_until_schedule()

        for idx, payload in enumerate(payloads):
            if not dry_run:
                self.channel.send(payload.title, payload.content)
                if idx < len(payloads) - 1 and self.inter_message_delay_seconds > 0:
                    self.sleep_fn(self.inter_message_delay_seconds)

        if not dry_run and payloads:
            self.journal.commit_run(payloads, benchmark=benchmark)

        return DeliveryResult(
            delivered_sections=tuple(delivered_pairs),
            is_dry_run=dry_run,
            persisted=not dry_run and len(payloads) > 0,
            waited_seconds=waited_seconds,
        )
