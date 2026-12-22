"""Weekly check for a newer agy model comparable to the one in use.

agy researches the question; this module decides. Its answer is only applied when it
names a listed Gemini model with a later release date that passes a live trial and the
test suite. The edit is one line in config.py and is left uncommitted for review.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Callable, Sequence

import httpx

from dailysummary import config as config_module
from dailysummary.config import DEFAULT_AGY_MODEL, AppConfig
from dailysummary.formatting.html import escape_html_text
from dailysummary.models import RSSRecord
from dailysummary.services.telegram import send_telegram
from dailysummary.summarizer import AntigravityBackend, BriefingSummarizer
from dailysummary.test_report import run_pytest

CONFIG_FILE = Path(config_module.__file__)
TARGET_EFFORT = "Medium"

_LABEL_RE = re.compile(r"^(?P<family>.+) \((?P<effort>[^()]+)\)$")
_DEFAULT_LINE_RE = re.compile(r'^DEFAULT_AGY_MODEL = "[^"\n]*"$', re.MULTILINE)
_ANSWER_KEYS = ("newer_model", "current_release_date", "newer_release_date", "evidence", "source_url")
_ANSWER_SCHEMA = json.dumps(
    {
        "type": "object",
        "properties": {key: {"type": "string"} for key in _ANSWER_KEYS},
        "required": list(_ANSWER_KEYS),
    }
)
_TRIAL_RECORDS = (
    RSSRecord(
        title="City council approves new bridge",
        link="https://example.com/1",
        description="The council voted 7-2 on Tuesday to fund a $40 million bridge, with work starting in March.",
    ),
    RSSRecord(
        title="Central bank holds rates steady",
        link="https://example.com/2",
        description="Officials left rates unchanged, citing slower inflation and a cooling job market.",
    ),
)


class ModelCheckError(RuntimeError):
    """The check could not finish; the message says why."""


@dataclass(slots=True, frozen=True)
class Proposal:
    model: str
    evidence: str
    source_url: str


def family_of(model: str) -> str:
    match = _LABEL_RE.match(model)
    return match["family"] if match else model


def _run_agy(command: list[str], *, timeout: float, runner: Callable[..., subprocess.CompletedProcess]) -> str:
    # An empty working directory keeps agy away from the repo while it researches.
    with tempfile.TemporaryDirectory() as workdir:
        try:
            result = runner(command, capture_output=True, text=True, timeout=timeout, cwd=workdir)
        except subprocess.TimeoutExpired as exc:
            raise ModelCheckError(f"agy timed out after {timeout:g}s") from exc
        except OSError as exc:
            raise ModelCheckError(f"agy could not run: {exc}") from exc
    if result.returncode != 0:
        lines = (result.stderr or "").strip().splitlines()
        raise ModelCheckError(f"agy exited {result.returncode}: {lines[0] if lines else 'no error text'}")
    return result.stdout or ""


def list_models(binary: str, *, timeout: float = 60.0, runner=subprocess.run) -> list[str]:
    """Return the model names `agy models` lists, e.g. "Gemini Helium (Medium)"."""
    output = _run_agy([binary, "models"], timeout=timeout, runner=runner)
    models = [line.split("\t", 1)[1].strip() for line in output.splitlines() if "\t" in line]
    if not models:
        raise ModelCheckError("`agy models` listed no models")
    return models


def candidate_models(current: str, available: Sequence[str]) -> list[str]:
    """Same-vendor models offered at the target effort, excluding the current family."""
    vendor = current.split(" ", 1)[0]
    return [
        model
        for model in available
        if model.startswith(f"{vendor} ")
        and model.endswith(f" ({TARGET_EFFORT})")
        and family_of(model) != family_of(current)
    ]


def _build_prompt(current: str, candidates: Sequence[str]) -> str:
    options = "\n".join(f"- {model}" for model in candidates)
    return (
        "Review this setting from a Python app that writes short news summaries:\n\n"
        f'DEFAULT_AGY_MODEL = "{current}"\n\n'
        f"These other models are available to it:\n{options}\n\n"
        "Search the web for the release date and the speed/cost tier of the current model and of each option. "
        "Decide whether an option is in the same speed/cost tier as the current model AND was released later. "
        "If several are, choose the most recently released.\n\n"
        "ANSWER RULES:\n"
        "- newer_model: the option's name copied exactly, or an empty string if none qualifies.\n"
        "- Rely only on what sources state. If a tier or release date cannot be confirmed, use an empty string.\n"
        "- current_release_date and newer_release_date: YYYY-MM-DD, or an empty string.\n"
        "- evidence: one or two sentences giving the tiers and release dates found.\n"
        "- source_url: the page that best supports the answer."
    )


def find_newer_model(
    current: str, available: Sequence[str], *, binary: str, timeout: float, runner=subprocess.run
) -> Proposal | None:
    """Ask agy for a newer comparable model, and reject any answer that doesn't hold up."""
    candidates = candidate_models(current, available)
    if not candidates:
        return None

    output = _run_agy(
        [
            binary, "-p", _build_prompt(current, candidates), "--model", current,
            "--disable-slash-commands", "--output-format", "json", "--json-schema", _ANSWER_SCHEMA,
        ],
        timeout=timeout,
        runner=runner,
    )
    try:
        answer = json.loads(output)["structured_output"]
        newer, current_released, newer_released, evidence, source_url = (
            str(answer[key]).strip() for key in _ANSWER_KEYS
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise ModelCheckError("agy did not return the expected answer format") from exc

    print(f"[model-check] agy: {newer or 'no newer model'} | {evidence} | {source_url}", file=sys.stderr)
    if not newer:
        return None
    if newer not in candidates:
        raise ModelCheckError(f"agy suggested {newer!r}, which is not one of the available options")
    try:
        is_later = date.fromisoformat(newer_released) > date.fromisoformat(current_released)
    except ValueError as exc:
        raise ModelCheckError(f"agy suggested {newer!r} without usable release dates") from exc
    if not is_later:
        raise ModelCheckError(f"agy suggested {newer!r}, but its own dates say it is not newer")
    return Proposal(model=newer, evidence=evidence, source_url=source_url)


def trial_failure(summarizer: BriefingSummarizer) -> str:
    """Summarize sample stories; return why the model is unusable, or "" if it works."""
    stories = summarizer.summarize_stories(_TRIAL_RECORDS)
    if summarizer.failures:
        return summarizer.failures[0]
    if any(story.summary == story.record.description for story in stories):
        return "it did not return one summary per story"
    return ""


def apply_model(model: str, *, config_file: Path, test_env: dict[str, str]) -> None:
    """Point DEFAULT_AGY_MODEL at `model`, restoring the file if the tests then fail."""
    original = config_file.read_text(encoding="utf-8")
    updated, count = _DEFAULT_LINE_RE.subn(lambda _: f'DEFAULT_AGY_MODEL = "{model}"', original)
    if count != 1:
        raise ModelCheckError(f"expected one DEFAULT_AGY_MODEL line in {config_file.name}, found {count}")

    passed = False
    try:
        config_file.write_text(updated, encoding="utf-8")
        exit_code, output = run_pytest(["tests/python"], env=test_env)
        passed = exit_code == 0
    finally:
        if not passed:
            config_file.write_text(original, encoding="utf-8")
    if not passed:
        print(output, file=sys.stderr)
        raise ModelCheckError(f"tests failed with {model!r}, so config.py was restored")


def check_for_newer_model(
    config: AppConfig,
    *,
    current: str = DEFAULT_AGY_MODEL,
    config_file: Path = CONFIG_FILE,
    dry_run: bool = False,
    test_env: dict[str, str] | None = None,
    runner=subprocess.run,
) -> str:
    """Run the check and return the message worth sending, or "" when nothing changed."""
    available = list_models(config.agy_bin, runner=runner)
    if current not in available:
        raise ModelCheckError(
            f"the current model {current!r} is no longer listed by `agy models`; set DEFAULT_AGY_MODEL by hand"
        )

    proposal = find_newer_model(
        current, available, binary=config.agy_bin, timeout=config.agy_timeout, runner=runner
    )
    if proposal is None:
        return ""

    trial = BriefingSummarizer(
        backend=AntigravityBackend(
            model=proposal.model, binary=config.agy_bin, timeout=config.agy_timeout, runner=runner
        )
    )
    if reason := trial_failure(trial):
        raise ModelCheckError(f"{proposal.model!r} looks newer but failed a trial run: {reason}")

    if not dry_run:
        apply_model(
            proposal.model,
            config_file=config_file,
            test_env=os.environ.copy() if test_env is None else test_env,
        )

    lines = [
        f"{'Would switch' if dry_run else 'Switched'} from {current} to {proposal.model}.",
        proposal.evidence[:600],
        proposal.source_url[:300],
    ]
    if not dry_run:
        lines.append("The change to config.py is not committed yet.")
    if current not in (config.agy_model, config.agy_market_model):
        lines.append("Note: .env sets AGY_MODEL and AGY_MARKET_MODEL, which override this default.")
    return "\n".join(line for line in lines if line)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Switch to a newer comparable agy model when one is available.")
    parser.add_argument("--env-file", type=Path, default=Path(".env"), help="Path to the .env file.")
    parser.add_argument(
        "--dry-run", action="store_true", help="Report without editing config.py or sending Telegram messages."
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    # Snapshot before .env is loaded, so its secrets never reach the pytest child.
    pristine_env = os.environ.copy()
    config = AppConfig.from_env(args.env_file)

    exit_code = 0
    header = "🔄 AI model updated"
    try:
        message = check_for_newer_model(config, dry_run=args.dry_run, test_env=pristine_env)
    except ModelCheckError as exc:
        exit_code = 1
        header, message = "⚠️ Weekly model check failed", f"No change was made: {exc}"

    print(message or f"No newer comparable model; keeping {DEFAULT_AGY_MODEL}.")
    if message and not args.dry_run:
        with httpx.Client() as client:
            send_telegram(client, config, header, escape_html_text(message))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
