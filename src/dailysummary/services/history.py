from __future__ import annotations

from pathlib import Path
from typing import Sequence

from dailysummary.models import BenchmarkRecord, SectionPayload
from dailysummary.publisher import BriefingJournal


def load_sent_urls(
    path: Path, lookback_days: int = 14, now_timestamp: int | None = None
) -> frozenset[str]:
    time_fn = (lambda: float(now_timestamp)) if now_timestamp is not None else None
    journal = BriefingJournal(path, time_fn=time_fn or __import__("time").time)
    return journal.get_sent_urls(lookback_days=lookback_days)


def log_to_json(path: Path, title: str, content: str, timestamp: int | None = None) -> None:
    journal = BriefingJournal(path)
    journal.commit_run([SectionPayload(title=title, content=content)], timestamp=timestamp)


def benchmark_steps_json(step_times: dict[str, int]) -> dict[str, int]:
    return {key: value for key, value in step_times.items() if isinstance(value, int)}


def benchmark_content(total_duration: int, step_times: dict[str, int], ordered_steps: list[str]) -> str:
    lines = [f"Total generation time: {total_duration}s"]
    for step in ordered_steps:
        lines.append(f"{step}: {step_times.get(step, 'not recorded')}s")
    return "\n".join(lines)


def log_benchmark_to_json(
    path: Path,
    total_duration: int,
    step_times: dict[str, int],
    ordered_steps: Sequence[str],
    timestamp: int | None = None,
) -> None:
    journal = BriefingJournal(path)
    benchmark = BenchmarkRecord(
        total_duration_seconds=total_duration,
        step_times_seconds=benchmark_steps_json(step_times),
        ordered_step_names=tuple(ordered_steps),
        timestamp=timestamp or int(__import__("time").time()),
    )
    journal.commit_run([], benchmark=benchmark, timestamp=timestamp)


def cleanup_old_logs(path: Path, now_timestamp: int | None = None, keep_days: int = 30) -> None:
    journal = BriefingJournal(path, retention_days=keep_days)
    journal.commit_run([], timestamp=now_timestamp)
