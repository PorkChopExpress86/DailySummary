from __future__ import annotations

import json

import pytest

from dailysummary.models import RSSRecord, StorySummary
from dailysummary.summarizer import (
    BriefingSummarizer,
    OutputValidator,
    SummarizerBackend,
    SummarizerError,
)

from helpers import read_fixture


class FakeBackend:
    def __init__(self, response: str = "") -> None:
        self.response = response
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.prompts.append(prompt)
        return self.response


def test_output_validator_sanitize_html():
    raw = "<thought>Thinking about news...</thought>This is **bold** & exciting! <script>alert(1)</script>"
    sanitized = OutputValidator.sanitize_html(raw)
    assert "<thought>" not in sanitized
    assert "<b>bold</b>" in sanitized
    assert "&amp;" in sanitized
    assert "<script>" not in sanitized


def test_output_validator_sanitize_html_on_recorded_model_response(fixtures_dir):
    raw = json.loads(read_fixture(fixtures_dir, "ollama_response.json"))["response"]

    sanitized = OutputValidator.sanitize_html(raw)

    assert "<thought>" not in sanitized
    assert "<b>bold</b>" in sanitized
    assert "Test News Title 1" in sanitized
    # Model-emitted anchors are stripped — links are rendered by the summarizer, not the model
    assert "<a href=" not in sanitized


def test_output_validator_clean_and_split_lines():
    text = (
        "<thought>Ignore this</thought>\n"
        "# Header\n"
        "1. First story summary.\n"
        "- Second **story** summary.\n"
        "Market Outlook: Bullish.\n"
        "3. Third story.\n"
    )
    lines = OutputValidator.clean_and_split_lines(text)
    assert lines == ["First story summary.", "Second **story** summary.", "Third story."]


def test_output_validator_contract_fallback_on_url_dump():
    records = [
        RSSRecord(title="Title 1", link="https://example.com/1", description="Description 1"),
        RSSRecord(title="Title 2", link="https://example.com/2", description="Description 2"),
    ]
    raw_output = "https://example.com/1\nhttps://example.com/2"
    validated = OutputValidator.validate_story_contract(raw_output, records)
    assert validated == ["Description 1", "Description 2"]


def test_output_validator_contract_partial_line_fallback():
    records = [
        RSSRecord(title="Title 1", link="https://example.com/1", description="Description 1"),
        RSSRecord(title="Title 2", link="https://example.com/2", description="Description 2"),
    ]
    raw_output = "Generated Summary 1 only."
    validated = OutputValidator.validate_story_contract(raw_output, records)
    assert validated == ["Generated Summary 1 only.", "Description 2"]


def test_briefing_summarizer_summarize_stories():
    backend = FakeBackend(response="First **headline** summarized.\nSecond headline summarized.")
    summarizer = BriefingSummarizer(backend=backend)

    records = [
        RSSRecord(title="Title 1", link="https://example.com/1", description="Desc 1"),
        RSSRecord(title="Title 2", link="https://example.com/2", description="Desc 2"),
    ]

    stories = summarizer.summarize_stories(records)
    assert len(stories) == 2
    assert stories[0].summary == "First **headline** summarized."
    assert stories[0].formatted_html == '- <a href="https://example.com/1">Title 1</a>\nFirst <b>headline</b> summarized.'
    assert stories[1].summary == "Second headline summarized."
    assert stories[1].formatted_html == '- <a href="https://example.com/2">Title 2</a>\nSecond headline summarized.'


def test_briefing_summarizer_market_outlook_and_fallback():
    backend = FakeBackend(response="")
    market_backend = FakeBackend(response="We lean **bullish** on cooling CPI data.")
    summarizer = BriefingSummarizer(backend=backend, market_backend=market_backend)

    records = [RSSRecord(title="CPI Cooling", link="https://example.com/cpi", description="CPI Desc")]
    outlook = summarizer.assess_market_outlook(records)
    assert not outlook.is_fallback
    assert "<b>bullish</b>" in outlook.assessment
    assert "up or down" in market_backend.prompts[0]
    assert "probability or confidence interval" in market_backend.prompts[0]

    # Test fallback when market backend returns empty
    failing_backend = FakeBackend(response="")
    summarizer_failing = BriefingSummarizer(backend=failing_backend, market_backend=failing_backend)
    fallback_stories = [
        StorySummary(
            record=records[0],
            summary="Market Outlook: Watch bond yields carefully.",
            formatted_html="",
        )
    ]
    fallback_outlook = summarizer_failing.assess_market_outlook(records, fallback_stories)
    assert fallback_outlook.is_fallback
    assert fallback_outlook.assessment == "Watch bond yields carefully."


def test_briefing_summarizer_test_report():
    backend = FakeBackend(response="All 41 unit tests executed in 0.12 seconds.")
    summarizer = BriefingSummarizer(backend=backend)

    report_pass = summarizer.summarize_test_report("41 passed", exit_code=0)
    assert "✅ ALL TESTS PASSED" in report_pass
    assert "All 41 unit tests executed in 0.12 seconds." in report_pass

    report_fail = summarizer.summarize_test_report("1 failed, 40 passed", exit_code=1)
    assert "❌ TESTS FAILED" in report_fail


def test_antigravity_backend_success():
    from unittest.mock import MagicMock
    from dailysummary.summarizer import AntigravityBackend

    mock_runner = MagicMock()
    mock_runner.return_value.returncode = 0
    mock_runner.return_value.stdout = "Successful summary."
    mock_runner.return_value.stderr = ""

    backend = AntigravityBackend(model="Gemini Hydrogen (Low)", runner=mock_runner)
    result = backend.complete("Test prompt")
    assert result == "Successful summary."
    mock_runner.assert_called_once()
    assert mock_runner.call_args.args[0] == [
        "agy",
        "-p",
        "Test prompt",
        "--model",
        "Gemini Hydrogen (Low)",
        "--disable-slash-commands",
    ]


def test_antigravity_backend_error_exit_and_timeout():
    import subprocess
    from unittest.mock import MagicMock
    from dailysummary.summarizer import AntigravityBackend

    # Non-zero exit code
    mock_runner_err = MagicMock()
    mock_runner_err.return_value.returncode = 1
    mock_runner_err.return_value.stdout = ""
    mock_runner_err.return_value.stderr = "Model error"

    backend_err = AntigravityBackend(model="Gemini Hydrogen (Low)", runner=mock_runner_err)
    with pytest.raises(SummarizerError, match="exited 1: Model error"):
        backend_err.complete("Test prompt")

    # Timeout
    mock_runner_timeout = MagicMock(side_effect=subprocess.TimeoutExpired(cmd=["agy", "Test prompt"], timeout=10))
    backend_timeout = AntigravityBackend(model="Gemini Hydrogen (Low)", runner=mock_runner_timeout)
    with pytest.raises(SummarizerError, match="timed out after 330s") as timeout_error:
        backend_timeout.complete("Test prompt")
    assert "Test prompt" not in str(timeout_error.value)

    # Missing binary
    backend_missing = AntigravityBackend(
        model="Gemini Hydrogen (Low)", runner=MagicMock(side_effect=FileNotFoundError(2, "No such file"))
    )
    with pytest.raises(SummarizerError, match="could not run"):
        backend_missing.complete("Test prompt")


def test_failed_calls_are_recorded_and_fall_back():
    class RaisingBackend:
        def complete(self, prompt: str, *, model: str | None = None) -> str:
            raise SummarizerError("model X is not recognized\nAvailable models:\n  Y")

    records = [RSSRecord(title="T", link="https://example.com/1", description="Original description.")]

    summarizer = BriefingSummarizer(backend=RaisingBackend(), market_backend=FakeBackend("  \n"))
    assert summarizer.summarize_stories(records)[0].summary == "Original description."
    assert summarizer.assess_market_outlook(records).is_fallback
    assert summarizer.failures == ["model X is not recognized", "the model returned no output"]

    healthy = BriefingSummarizer(backend=FakeBackend("A summary."))
    healthy.summarize_stories(records)
    assert healthy.failures == []
