from __future__ import annotations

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
