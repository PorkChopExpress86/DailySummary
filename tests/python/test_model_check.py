from __future__ import annotations

import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from dailysummary import model_check
from dailysummary.config import AppConfig
from dailysummary.model_check import ModelCheckError, candidate_models, check_for_newer_model

CURRENT = "Gemini Helium (Medium)"
NEWER = "Gemini Lithium (Medium)"
MODELS = [
    "Gemini Lithium (Low)", NEWER, "Gemini Helium (Low)", CURRENT,
    "Gemini Neon (Medium)", "Claude Opus 5.5 (Medium)",
]
CONFIG_TEXT = f'# keep me\nDEFAULT_AGY_MODEL = "{CURRENT}"\nDEFAULT_AGY_MARKET_MODEL = DEFAULT_AGY_MODEL\n'


class FakeAgy:
    """Stands in for subprocess.run: model list, research answer, then trial summaries."""

    def __init__(self, *, models=MODELS, trial="First summary.\nSecond summary.", **answer):
        self.models = models
        self.trial = trial
        self.answer = {
            "newer_model": NEWER, "current_release_date": "2026-12-18", "newer_release_date": "2027-02-01",
            "evidence": "Same tier, <later> release.", "source_url": "https://example.com/lithium", **answer,
        }
        self.commands: list[list[str]] = []

    def __call__(self, command, **_):
        self.commands.append(command)
        if command[1] == "models":
            out = "Fetching available models...\n" + "\n".join(f"slug\t{name}" for name in self.models)
        elif "--json-schema" in command:
            out = json.dumps({"structured_output": self.answer})
        else:
            out = self.trial
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


def make_config(**overrides) -> AppConfig:
    values = dict(
        telegram_bot_token="t", telegram_chat_id="c", school_cafe_id="s", school_serving_line="l",
        school_meal_type="m", user_zip_code="77040", agy_model=CURRENT, agy_market_model=CURRENT,
    )
    return AppConfig(**{**values, **overrides})


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    path = tmp_path / "config.py"
    path.write_text(CONFIG_TEXT)
    return path


def run_check(agy, config_file, *, tests_exit=0, config=None, **kwargs):
    with patch.object(model_check, "run_pytest", return_value=(tests_exit, "output")) as pytest_run:
        message = check_for_newer_model(
            config or make_config(), current=CURRENT, config_file=config_file, runner=agy, test_env={}, **kwargs
        )
    return message, pytest_run


def test_candidates_are_same_vendor_medium_and_a_different_family():
    assert candidate_models(CURRENT, MODELS) == [NEWER, "Gemini Neon (Medium)"]


def test_switches_only_the_default_model_line(config_file):
    message, pytest_run = run_check(FakeAgy(), config_file)
    assert config_file.read_text() == CONFIG_TEXT.replace(CURRENT, NEWER)
    assert f"Switched from {CURRENT} to {NEWER}" in message
    assert "https://example.com/lithium" in message and "not committed" in message
    pytest_run.assert_called_once_with(["tests/python"], env={})


def test_no_newer_model_changes_nothing(config_file):
    message, pytest_run = run_check(FakeAgy(newer_model=""), config_file)
    assert message == ""
    assert config_file.read_text() == CONFIG_TEXT
    pytest_run.assert_not_called()


def test_dry_run_reports_without_editing(config_file):
    message, pytest_run = run_check(FakeAgy(), config_file, dry_run=True)
    assert "Would switch" in message
    assert config_file.read_text() == CONFIG_TEXT
    pytest_run.assert_not_called()


@pytest.mark.parametrize(
    ("agy", "error"),
    [
        (FakeAgy(newer_model="Gemini Lithium (High)"), "not one of the available options"),
        (FakeAgy(newer_model="Claude Opus 5.5 (Medium)"), "not one of the available options"),
        (FakeAgy(newer_release_date="2026-11-01"), "not newer"),
        (FakeAgy(newer_release_date="2026-12-18"), "not newer"),
        (FakeAgy(newer_release_date=""), "without usable release dates"),
        (FakeAgy(trial=""), "failed a trial run"),
        (FakeAgy(trial="Only one summary."), "failed a trial run"),
        (FakeAgy(models=[NEWER]), "no longer listed"),
        (FakeAgy(models=[]), "listed no models"),
    ],
)
def test_unsupported_answers_are_rejected(agy, error, config_file):
    with pytest.raises(ModelCheckError, match=error):
        run_check(agy, config_file)
    assert config_file.read_text() == CONFIG_TEXT


def test_config_is_restored_when_tests_fail(config_file):
    with pytest.raises(ModelCheckError, match="restored"):
        run_check(FakeAgy(), config_file, tests_exit=1)
    assert config_file.read_text() == CONFIG_TEXT


def test_message_notes_when_env_overrides_the_default(config_file):
    config = make_config(agy_model="Other", agy_market_model="Other")
    message, _ = run_check(FakeAgy(), config_file, config=config)
    assert ".env sets AGY_MODEL" in message


def test_real_config_has_exactly_one_line_to_update():
    assert len(model_check._DEFAULT_LINE_RE.findall(model_check.CONFIG_FILE.read_text())) == 1


@pytest.mark.parametrize(
    ("outcome", "args", "exit_code", "sent"),
    [
        ({"return_value": ""}, [], 0, None),
        ({"return_value": "Switched <x>"}, [], 0, ("🔄 AI model updated", "Switched &lt;x&gt;")),
        ({"return_value": "Would switch"}, ["--dry-run"], 0, None),
        ({"side_effect": ModelCheckError("boom")}, [], 1, ("⚠️ Weekly model check failed", "No change was made: boom")),
    ],
)
def test_main_sends_telegram_only_for_changes_and_failures(outcome, args, exit_code, sent):
    with (
        patch.object(model_check.AppConfig, "from_env", return_value=make_config()),
        patch.object(model_check, "check_for_newer_model", **outcome),
        patch.object(model_check, "send_telegram") as send,
        patch("sys.argv", ["daily-summary-model-check", *args]),
    ):
        assert model_check.main() == exit_code
    assert (send.call_args.args[2:] if send.called else None) == sent
