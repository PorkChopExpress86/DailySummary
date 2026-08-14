from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from types import SimpleNamespace

from dailysummary.config import AppConfig
from dailysummary.services.antigravity import AntigravitySummarizer, clean_response
from dailysummary.services.history import load_sent_urls, log_benchmark_to_json, log_to_json
from dailysummary.services.pollen import parse_pollen_response
from dailysummary.services.schoolcafe import format_schoolcafe_menu
from dailysummary.services.telegram import build_telegram_message

from helpers import read_fixture


def make_config() -> AppConfig:
    return AppConfig(
        telegram_bot_token="mock_token",
        telegram_chat_id="mock_chat_id",
        school_cafe_id="mock_school",
        school_serving_line="mock_line",
        school_meal_type="mock_meal",
        user_zip_code="77040",
        force_flush=True,
    )


def test_antigravity_summarizer_builds_print_command_and_returns_stdout():
    captured = {}

    def fake_runner(cmd, *, capture_output, text, timeout):
        captured["cmd"] = cmd
        captured["timeout"] = timeout
        return SimpleNamespace(returncode=0, stdout="**Hello** world\n", stderr="")

    summarizer = AntigravitySummarizer(model="Gemini 3.5 Flash (Low)", timeout=42, runner=fake_runner)
    output = summarizer("my prompt")

    assert captured["cmd"] == ["agy", "-p", "my prompt", "--model", "Gemini 3.5 Flash (Low)"]
    assert captured["timeout"] == 42
    assert output == "**Hello** world\n"


def test_antigravity_summarizer_returns_empty_on_failure():
    def failing_runner(cmd, **_kwargs):
        return SimpleNamespace(returncode=1, stdout="partial", stderr="boom")

    summarizer = AntigravitySummarizer(model="m", runner=failing_runner)

    assert summarizer("prompt") == ""


def test_clean_response_strips_thoughts_and_markdown(fixtures_dir):
    response = json.loads(read_fixture(fixtures_dir, "ollama_response.json"))["response"]

    output = clean_response(response)

    assert "<thought>" not in output
    assert "<b>bold</b>" in output
    assert "Test News Title 1" in output


def test_format_schoolcafe_menu_uses_api_date_key(fixtures_dir):
    menu_json = json.loads(read_fixture(fixtures_dir, "schoolcafe_menu.json"))

    output = format_schoolcafe_menu(menu_json, date(2026, 4, 26))

    assert output == "- Chicken Nuggets\n- Mashed Potatoes"


def test_format_schoolcafe_menu_supports_sectioned_api_shape():
    menu_json = {
        "4/27/2026": {
            "featured entrees": [
                {"MenuItemDescription": "CHICKEN SANDWICH"},
                {"MenuItemDescription": "TOMATO SOUP"},
            ],
            "sides": [
                {"MenuItemDescription": "BABY CARROTS"},
            ],
        }
    }

    output = format_schoolcafe_menu(menu_json, date(2026, 4, 27))

    assert output == (
        "<b>Featured Entrees</b>:\n"
        "- Chicken Sandwich\n"
        "- Tomato Soup\n\n"
        "<b>Sides</b>:\n"
        "- Baby Carrots"
    )


def _pollen_current_json(forecast_date: str, index: float, triggers: list[str]) -> dict:
    return {
        "ForecastDate": forecast_date,
        "Location": {
            "ZIP": "77040",
            "periods": [
                {"Type": "Today", "Index": index, "Triggers": [{"Name": name} for name in triggers]},
            ],
        },
    }


def test_parse_pollen_response_formats_index_label_and_triggers():
    current = _pollen_current_json("2026-07-03T00:00:00-04:00", 3.7, ["Grasses"])
    outlook = {"Outlook": "Pollen concentrations for Friday will be rising but will still remain in the low range."}

    pollen, allergens = parse_pollen_response(current, outlook, date(2026, 7, 3))

    assert pollen == "Low-Medium (3.7) — Grasses"
    assert allergens == "Pollen concentrations for Friday will be rising but will still remain in the low range"


def test_parse_pollen_response_flags_stale_report():
    current = _pollen_current_json("2026-05-15T00:00:00-04:00", 4.9, ["Grasses"])
    outlook = {"Outlook": "Grass pollen is elevated."}

    pollen, _ = parse_pollen_response(current, outlook, date(2026, 7, 3))

    assert pollen == "⚠️ No newer report since May 15 — Medium (4.9) — Grasses"


def test_parse_pollen_response_handles_missing_today_period():
    pollen, allergens = parse_pollen_response({"Location": {"periods": []}}, {}, date(2026, 7, 3))

    assert pollen == ""
    assert allergens == ""


def test_build_telegram_message_formats_html_header():
    assert build_telegram_message("Header", "Body") == "<b>Header</b>\n\nBody"


def test_load_sent_urls_returns_normalized_urls_within_window(tmp_path: Path):
    history_file = tmp_path / "history.json"
    now = 1_000_000
    # Recent entry with a news link (tracking param should be stripped)
    log_to_json(
        history_file,
        "🇺🇸 US News",
        '- <a href="https://example.com/story?utm_source=rss">Title</a>\nSummary.',
        timestamp=now - 3600,
    )
    # Old entry beyond the 14-day window — should be excluded
    log_to_json(
        history_file,
        "🌐 Global News",
        '- <a href="https://example.com/old-story">Old</a>\nOld summary.',
        timestamp=now - (15 * 24 * 3600),
    )

    sent = load_sent_urls(history_file, lookback_days=14, now_timestamp=now)

    assert "https://example.com/story" in sent
    assert "https://example.com/old-story" not in sent


def test_load_sent_urls_returns_empty_when_no_history(tmp_path: Path):
    assert load_sent_urls(tmp_path / "missing.json") == frozenset()


def test_history_logging_and_benchmark_json(tmp_path: Path):
    history_file = tmp_path / "history.json"

    log_to_json(history_file, "Title", "Content", timestamp=10)
    log_benchmark_to_json(
        history_file,
        9,
        {"School Menu": 1, "Weather & Allergy": 2},
        ["School Menu", "Weather & Allergy"],
        timestamp=20,
    )

    payload = json.loads(history_file.read_text())
    assert payload[0] == {"timestamp": 10, "title": "Title", "content": "Content"}
    assert payload[1]["title"] == "⏱️ Performance Benchmark"
    assert payload[1]["total_duration_seconds"] == 9
    assert payload[1]["step_times_seconds"]["School Menu"] == 1
