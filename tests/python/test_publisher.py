from __future__ import annotations

from datetime import datetime, time as dt_time
import json
from pathlib import Path

from dailysummary.models import BenchmarkRecord, SectionPayload
from dailysummary.publisher import (
    BriefingJournal,
    BriefingPublisher,
    DeliveryChannel,
)


class FakeDeliveryChannel:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, header: str, body: str) -> None:
        self.sent.append((header, body))


def test_briefing_journal_commit_and_native_url_lookup(tmp_path: Path):
    history_file = tmp_path / "history.json"
    journal = BriefingJournal(
        history_file=history_file,
        retention_days=30,
        time_fn=lambda: 1700000000.0,
    )

    sections = [
        SectionPayload(
            title="News",
            content='- <a href="https://example.com/1">Story 1</a>',
            source_urls=("https://example.com/1",),
        ),
        SectionPayload(
            title="Market",
            content='- <a href="https://example.com/2">Story 2</a>',
            source_urls=("https://example.com/2",),
        ),
    ]
    benchmark = BenchmarkRecord(
        total_duration_seconds=10,
        step_times_seconds={"News": 5, "Market": 5},
        ordered_step_names=("News", "Market"),
        timestamp=1700000000,
    )

    journal.commit_run(sections, benchmark=benchmark)

    assert history_file.exists()
    entries = json.loads(history_file.read_text())
    assert len(entries) == 3
    assert entries[0]["title"] == "News"
    assert entries[0]["source_urls"] == ["https://example.com/1"]
    assert entries[2]["title"] == "⏱️ Performance Benchmark"

    # Fast structured lookup without regex
    sent_urls = journal.get_sent_urls(lookback_days=14)
    assert sent_urls == frozenset({"https://example.com/1", "https://example.com/2"})


def test_briefing_journal_legacy_regex_url_fallback(tmp_path: Path):
    history_file = tmp_path / "history.json"
    # Write legacy format without source_urls field
    legacy_payload = [
        {
            "timestamp": 1700000000,
            "title": "Legacy Section",
            "content": '- <a href="https://example.com/legacy-story?utm_source=rss">Legacy Title</a>',
        }
    ]
    history_file.write_text(json.dumps(legacy_payload))

    journal = BriefingJournal(
        history_file=history_file,
        time_fn=lambda: 1700000000.0,
    )

    sent_urls = journal.get_sent_urls(lookback_days=14)
    assert sent_urls == frozenset({"https://example.com/legacy-story"})


def test_briefing_journal_excludes_urls_older_than_the_lookback_window(tmp_path: Path):
    history_file = tmp_path / "history.json"
    now = 1_000_000
    payload = [
        {
            "timestamp": now - 3600,
            "title": "🇺🇸 US News",
            "content": '- <a href="https://example.com/story?utm_source=rss">Title</a>\nSummary.',
        },
        {
            "timestamp": now - (15 * 24 * 3600),
            "title": "🌐 Global News",
            "content": '- <a href="https://example.com/old-story">Old</a>\nOld summary.',
        },
    ]
    history_file.write_text(json.dumps(payload))

    journal = BriefingJournal(history_file=history_file, time_fn=lambda: float(now))

    sent_urls = journal.get_sent_urls(lookback_days=14)

    assert "https://example.com/story" in sent_urls
    assert "https://example.com/old-story" not in sent_urls


def test_briefing_publisher_dry_run_skips_channel_and_journal(tmp_path: Path):
    channel = FakeDeliveryChannel()
    history_file = tmp_path / "history.json"
    journal = BriefingJournal(history_file=history_file)
    sleeps: list[float] = []

    publisher = BriefingPublisher(
        channel=channel,
        journal=journal,
        force_flush=True,
        sleep_fn=sleeps.append,
    )

    sections = [
        SectionPayload(title="Section 1", content="Body 1"),
        SectionPayload(title="Section 2", content="Body 2"),
    ]

    result = publisher.publish(sections, dry_run=True)

    assert result.is_dry_run
    assert not result.persisted
    assert len(result.delivered_sections) == 2
    assert channel.sent == []
    assert sleeps == []
    assert not history_file.exists()


def test_briefing_publisher_live_delivery_pacing_and_atomic_commit(tmp_path: Path):
    channel = FakeDeliveryChannel()
    history_file = tmp_path / "history.json"
    journal = BriefingJournal(history_file=history_file, time_fn=lambda: 1700000000.0)
    sleeps: list[float] = []

    publisher = BriefingPublisher(
        channel=channel,
        journal=journal,
        inter_message_delay_seconds=2.0,
        force_flush=True,
        sleep_fn=sleeps.append,
    )

    sections = [
        SectionPayload(title="Title 1", content="Body 1"),
        SectionPayload(title="Title 2", content="Body 2"),
    ]

    result = publisher.publish(sections, dry_run=False)

    assert not result.is_dry_run
    assert result.persisted
    assert len(channel.sent) == 2
    assert channel.sent[0] == ("Title 1", "Body 1")
    assert channel.sent[1] == ("Title 2", "Body 2")
    assert sleeps == [2.0]  # Pacing between message 1 and 2
    assert history_file.exists()


def test_briefing_publisher_schedule_holding():
    channel = FakeDeliveryChannel()
    journal = BriefingJournal(history_file=Path("/dev/null"))
    sleeps: list[float] = []
    clock_calls = [
        datetime(2026, 8, 14, 5, 40),  # Before 05:45
        datetime(2026, 8, 14, 5, 45),  # Reached 05:45
    ]

    def mock_now():
        return clock_calls.pop(0) if clock_calls else datetime(2026, 8, 14, 5, 45)

    publisher = BriefingPublisher(
        channel=channel,
        journal=journal,
        flush_time=dt_time(5, 45),
        schedule_poll_interval_seconds=30.0,
        force_flush=False,
        now_fn=mock_now,
        sleep_fn=sleeps.append,
    )

    waited = publisher.wait_until_schedule()

    assert waited == 30.0
    assert sleeps == [30.0]


def test_briefing_journal_invalid_json_handling(tmp_path: Path):
    history_file = tmp_path / "corrupt_history.json"
    history_file.write_text("invalid json content {{{")
    journal = BriefingJournal(history_file=history_file)

    # Should gracefully handle invalid json and return empty set
    assert journal.get_sent_urls(lookback_days=14) == frozenset()

    # Should overwrite safely on commit_run
    journal.commit_run([SectionPayload(title="New", content="Body")])
    assert history_file.exists()
    assert len(json.loads(history_file.read_text())) == 1


def test_briefing_publisher_publish_tuple_sections():
    channel = FakeDeliveryChannel()
    journal = BriefingJournal(history_file=Path("/dev/null"))
    publisher = BriefingPublisher(channel=channel, journal=journal, force_flush=True)

    # Calling publish with list of (str, str) tuples instead of SectionPayloads
    result = publisher.publish([("Header 1", "Body 1"), ("Header 2", "Body 2")], dry_run=True)
    assert len(result.delivered_sections) == 2
    assert result.delivered_sections[0] == ("Header 1", "Body 1")
