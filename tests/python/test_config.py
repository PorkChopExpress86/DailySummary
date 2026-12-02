from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from dailysummary.config import AppConfig


def test_app_config_from_env_success(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_content = (
        "TELEGRAM_BOT_TOKEN=test_token\n"
        "TELEGRAM_CHAT_ID=test_chat\n"
        "SCHOOL_CAFE_ID=12345\n"
        "SCHOOL_SERVING_LINE=Main\n"
        "SCHOOL_MEAL_TYPE=Lunch\n"
        "USER_ZIP_CODE=77040\n"
        "AGY_MODEL=Gemini 4 Hydrogen (Low)\n"
        "FORCE_FLUSH=true\n"
    )
    env_file.write_text(env_content)

    config = AppConfig.from_env(env_file)
    assert config.telegram_bot_token == "test_token"
    assert config.telegram_chat_id == "test_chat"
    assert config.user_zip_code == "77040"
    assert config.agy_model == "Gemini 4 Hydrogen (Low)"
    assert config.force_flush is True


def test_app_config_defaults_to_hydrogen(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TELEGRAM_BOT_TOKEN=test_token\n"
        "TELEGRAM_CHAT_ID=test_chat\n"
        "SCHOOL_CAFE_ID=12345\n"
        "SCHOOL_SERVING_LINE=Main\n"
        "SCHOOL_MEAL_TYPE=Lunch\n"
        "USER_ZIP_CODE=77040\n"
    )

    with patch.dict(os.environ, {}, clear=True):
        config = AppConfig.from_env(env_file)

    assert config.agy_model == "Gemini 4 Hydrogen (Low)"
    assert config.agy_market_model == "Gemini 4 Hydrogen (Low)"


def test_app_config_from_env_missing_vars(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("TELEGRAM_BOT_TOKEN=test_token\n")

    # Clear environment to ensure missing vars trigger ValueError
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError, match="Missing required env vars"):
            AppConfig.from_env(env_file)
