from __future__ import annotations

import html as html_lib
import json
import re
from pathlib import Path
from time import time

from dailysummary.services.dedupe import normalize_url_key


_HREF_RE = re.compile(r'href="([^"]+)"')


def _load_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return []


def log_to_json(path: Path, title: str, content: str, timestamp: int | None = None) -> None:
    if timestamp is None:
        timestamp = int(time())
    payload = _load_log(path)
    payload.append({"timestamp": timestamp, "title": title, "content": content})
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))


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
    ordered_steps: list[str],
    timestamp: int | None = None,
) -> None:
    if timestamp is None:
        timestamp = int(time())
    payload = _load_log(path)
    payload.append(
        {
            "timestamp": timestamp,
            "title": "⏱️ Performance Benchmark",
            "content": benchmark_content(total_duration, step_times, ordered_steps),
            "total_duration_seconds": total_duration,
            "step_times_seconds": benchmark_steps_json(step_times),
        }
    )
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))


def load_sent_urls(
    path: Path, lookback_days: int = 14, now_timestamp: int | None = None
) -> frozenset[str]:
    """Return normalized URLs that were sent within the lookback window.

    Used by the pipeline to exclude already-seen articles from today's candidate
    pool so the same story is not sent on consecutive days.
    """
    if not path.exists():
        return frozenset()
    if now_timestamp is None:
        now_timestamp = int(time())
    cutoff = now_timestamp - (lookback_days * 24 * 60 * 60)
    urls: set[str] = set()
    for entry in _load_log(path):
        if entry.get("timestamp", 0) <= cutoff:
            continue
        for raw_url in _HREF_RE.findall(entry.get("content", "")):
            normalized = normalize_url_key(html_lib.unescape(raw_url))
            if normalized:
                urls.add(normalized)
    return frozenset(urls)


def cleanup_old_logs(path: Path, now_timestamp: int | None = None, keep_days: int = 30) -> None:
    if not path.exists():
        return
    if now_timestamp is None:
        now_timestamp = int(time())
    limit = now_timestamp - (keep_days * 24 * 60 * 60)
    payload = [entry for entry in _load_log(path) if entry.get("timestamp", 0) > limit]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
