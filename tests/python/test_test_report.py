from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

from dailysummary.config import AppConfig
from dailysummary.summarizer import BriefingSummarizer
from dailysummary.test_report import build_parser, main, run_pytest, send_test_report


class FakeBackend:
    """SummarizerBackend adapter — keeps the suite off the live `agy` CLI."""

    def __init__(self, response: str = "Everything looks green."):
        self.response = response
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.prompts.append(prompt)
        return self.response


def test_test_report_parser_defaults():
    parser = build_parser()
    args = parser.parse_args([])
    assert args.env_file == Path(".env")
    assert not args.dry_run
    assert args.pytest_args == []


def test_test_report_parser_custom():
    parser = build_parser()
    args, unknown = parser.parse_known_args(["--dry-run", "--env-file", "test.env", "tests/python/test_cli.py", "-k", "parser"])
    assert args.dry_run
    assert args.env_file == Path("test.env")
    assert args.pytest_args == ["tests/python/test_cli.py"]
    assert unknown == ["-k", "parser"]


def test_run_pytest_executes():
    exit_code, output = run_pytest(["tests/python/test_html.py"])
    assert exit_code == 0
    assert "passed" in output


def test_run_pytest_shields_subprocess_from_vars_outside_the_given_env(tmp_path):
    """Regression test for a real leak: passing `env=` must actually isolate the
    subprocess, not just get accepted and ignored."""
    sentinel = "DAILY_SUMMARY_TEST_REPORT_SENTINEL"
    os.environ[sentinel] = "leaked"
    try:
        clean_env = {key: value for key, value in os.environ.items() if key != sentinel}
        check_file = tmp_path / "test_env_isolation.py"
        check_file.write_text(
            "import os\n\n\ndef test_sentinel_is_absent():\n"
            f"    assert {sentinel!r} not in os.environ\n"
        )

        exit_code, output = run_pytest([str(check_file)], env=clean_env)

        assert exit_code == 0, output
    finally:
        del os.environ[sentinel]


def test_main_snapshots_env_before_loading_dotenv_so_secrets_cannot_leak(monkeypatch):
    """Regression test: AppConfig.from_env()'s load_dotenv(override=False) mutates the
    real process environment. main() must snapshot os.environ before calling it, so that
    mutation never reaches the pytest subprocess -- otherwise a test asserting its own
    tmp .env values win (test_app_config_from_env_success) fails against real secrets,
    and those secrets end up in captured subprocess output."""
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    test_config = AppConfig(
        telegram_bot_token="1234567890:ABCdefGHI",
        telegram_chat_id="987654321",
        school_cafe_id="1234",
        school_serving_line="Main Line",
        school_meal_type="Lunch",
        user_zip_code="77040",
    )
    captured_env: dict[str, str] = {}

    def fake_run_pytest(pytest_args, *, env=None):
        captured_env.update(env or {})
        return 0, "1 passed"

    def leaking_from_env(env_file=None):
        # Simulates load_dotenv(override=False) mutating the real process environment,
        # exactly as it does when a real .env file is present on disk.
        os.environ["TELEGRAM_BOT_TOKEN"] = "leaked-real-secret"
        return test_config

    with patch("dailysummary.test_report.run_pytest", side_effect=fake_run_pytest):
        with patch("dailysummary.test_report.AppConfig.from_env", side_effect=leaking_from_env):
            with patch("dailysummary.test_report.AntigravityBackend", return_value=FakeBackend()):
                with patch("sys.argv", ["daily-summary-test-report", "--dry-run", "tests/python"]):
                    main()

    assert "TELEGRAM_BOT_TOKEN" not in captured_env


def test_send_test_report_dry_run(capsys):
    test_config = AppConfig(
        telegram_bot_token="1234567890:ABCdefGHI",
        telegram_chat_id="987654321",
        school_cafe_id="1234",
        school_serving_line="Main Line",
        school_meal_type="Lunch",
        user_zip_code="77040",
    )

    with patch("dailysummary.test_report.run_pytest", return_value=(0, "48 passed in 0.12s")):
        with patch("dailysummary.test_report.AppConfig.from_env", return_value=test_config):
            with patch("dailysummary.test_report.AntigravityBackend", return_value=FakeBackend()):
                with patch("sys.argv", ["daily-summary-test-report", "--dry-run", "tests/python"]):
                    exit_code = main()

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Weekly Test Report" in captured.out
    assert "ALL TESTS PASSED" in captured.out
    assert "Everything looks green." in captured.out


def test_send_test_report_live_telegram():
    test_config = AppConfig(
        telegram_bot_token="1234567890:ABCdefGHI",
        telegram_chat_id="987654321",
        school_cafe_id="1234",
        school_serving_line="Main Line",
        school_meal_type="Lunch",
        user_zip_code="77040",
    )

    backend = FakeBackend("<b>1 failure</b> in test_pipeline.")

    with patch("dailysummary.test_report.run_pytest", return_value=(1, "1 failed, 47 passed")):
        with patch("dailysummary.test_report.send_telegram") as mock_send:
            exit_code, report = send_test_report(
                test_config,
                dry_run=False,
                summarizer=BriefingSummarizer(backend=backend),
            )

    assert exit_code == 1
    assert "TESTS FAILED" in report
    # The injected summarizer is used — not the live agy CLI.
    assert "<b>1 failure</b> in test_pipeline." in report
    assert backend.prompts and "1 failed, 47 passed" in backend.prompts[0]
    mock_send.assert_called_once()
