from __future__ import annotations

import json
from pathlib import Path
from time import time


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


def cleanup_old_logs(path: Path, now_timestamp: int | None = None, keep_days: int = 30) -> None:
    if not path.exists():
        return
    if now_timestamp is None:
        now_timestamp = int(time())
    limit = now_timestamp - (keep_days * 24 * 60 * 60)
    payload = [entry for entry in _load_log(path) if entry.get("timestamp", 0) > limit]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
