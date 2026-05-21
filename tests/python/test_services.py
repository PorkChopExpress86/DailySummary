from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from dailysummary.config import AppConfig
from dailysummary.services.history import log_benchmark_to_json, log_to_json
from dailysummary.services.ollama import build_ollama_payload, clean_ollama_response
from dailysummary.services.pollen import parse_pollen_feed
from dailysummary.services.schoolcafe import format_schoolcafe_menu
from dailysummary.services.telegram import build_telegram_message

from helpers import read_fixture


def make_config() -> AppConfig:
    return AppConfig(
        telegram_bot_token="mock_token",
        telegram_chat_id="mock_chat_id",
        ollama_model_name="mock_model",
        school_cafe_id="mock_school",
        school_serving_line="mock_line",
        school_meal_type="mock_meal",
        user_zip_code="77040",
        force_flush=True,
    )


def test_build_ollama_payload_uses_fast_defaults():
    payload = build_ollama_payload("test prompt", make_config())

    assert payload["model"] == "mock_model"
    assert payload["prompt"] == "test prompt"
    assert payload["think"] is True
    assert payload["stream"] is False
    assert payload["options"] == {
        "num_ctx": 8192,
        "num_predict": 160,
        "temperature": 0.2,
        "top_p": 0.8,
        "top_k": 10,
    }


def test_clean_ollama_response_strips_thoughts_and_markdown(fixtures_dir):
    response = json.loads(read_fixture(fixtures_dir, "ollama_response.json"))["response"]

    output = clean_ollama_response(response)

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


def test_parse_pollen_feed_skips_channel_title_and_description():
    feed = """
    <rss><channel>
      <title>Houston Pollen</title>
      <description>Channel description</description>
      <item><title>Oak: High</title><description><![CDATA[Grass is elevated. Ragweed is moderate. Mold is low.]]></description></item>
    </channel></rss>
    """

    pollen, allergens = parse_pollen_feed(feed)

    assert pollen == "Oak: High"
    assert allergens == "Grass is elevated. Ragweed is moderate"


def test_build_telegram_message_matches_bash_wrapper():
    assert build_telegram_message("Header", "Body") == "<b>Header</b>\n\nBody"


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
