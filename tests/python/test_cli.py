from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

from dailysummary.cli import build_parser, main
from dailysummary.config import AppConfig


def test_build_parser_defaults():
    parser = build_parser()
    args = parser.parse_args([])
    assert args.env_file == Path(".env")
    assert not args.validate_config
    assert not args.dry_run
    assert args.date is None
    assert args.history_file == Path("history.json")


def test_build_parser_custom_args():
    parser = build_parser()
    args = parser.parse_args([
        "--env-file", "custom.env",
        "--validate-config",
        "--dry-run",
        "--date", "2026-08-14",
        "--history-file", "data/custom_history.json",
    ])
    assert args.env_file == Path("custom.env")
    assert args.validate_config
    assert args.dry_run
    assert args.date == date(2026, 8, 14)
    assert args.history_file == Path("data/custom_history.json")


def test_main_validate_config(capsys):
    test_config = AppConfig(
        telegram_bot_token="1234567890:ABCdefGHI",
        telegram_chat_id="987654321",
        school_cafe_id="1234",
        school_serving_line="Main Line",
        school_meal_type="Lunch",
        user_zip_code="77040",
    )

    with patch("dailysummary.cli.AppConfig.from_env", return_value=test_config):
        with patch("sys.argv", ["daily-summary", "--validate-config"]):
            exit_code = main()

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Config valid for ZIP 77040" in captured.out
    assert "***fGHI" in captured.out


def test_main_dry_run(capsys):
    test_config = AppConfig(
        telegram_bot_token="1234567890:ABCdefGHI",
        telegram_chat_id="987654321",
        school_cafe_id="1234",
        school_serving_line="Main Line",
        school_meal_type="Lunch",
        user_zip_code="77040",
    )

    with patch("dailysummary.cli.AppConfig.from_env", return_value=test_config):
        with patch("dailysummary.cli.DailySummaryPipeline.run", return_value=[("Section Title", "Section Body")]):
            with patch("sys.argv", ["daily-summary", "--dry-run"]):
                exit_code = main()

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "## Section Title" in captured.out
    assert "Section Body" in captured.out
