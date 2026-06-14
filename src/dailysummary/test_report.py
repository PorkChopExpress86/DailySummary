from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import httpx

from dailysummary.config import AppConfig
from dailysummary.services.antigravity import AntigravitySummarizer, SummarizeFn, clean_response
from dailysummary.services.telegram import send_telegram


def build_test_report_prompt(test_output: str) -> str:
    return (
        "You are a QA Assistant. Summarize the following test execution report into a concise Telegram message.\n"
        "Highlight the status (Pass/Fail) and any specific failures if they exist.\n"
        "Use <b>bold</b> for the status.\n"
        "Report:\n"
        f"{test_output}"
    )


def run_pytest(pytest_args: list[str] | None = None) -> tuple[int, str]:
    command = [sys.executable, "-m", "pytest", *(pytest_args or [])]
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    output = "\n".join(part for part in (result.stdout, result.stderr) if part)
    return result.returncode, output


def send_test_report(
    config: AppConfig,
    *,
    pytest_args: list[str] | None = None,
    dry_run: bool = False,
    summarizer: SummarizeFn | None = None,
) -> tuple[int, str]:
    exit_code, test_output = run_pytest(pytest_args)
    status = "✅ ALL TESTS PASSED" if exit_code == 0 else "❌ TESTS FAILED"
    prompt = build_test_report_prompt(test_output)

    summarizer = summarizer or AntigravitySummarizer(
        model=config.agy_model, binary=config.agy_bin, timeout=config.agy_timeout
    )
    try:
        summary = clean_response(summarizer(prompt))
    except Exception:
        summary = ""
    if not summary:
        summary = clean_response(test_output[-3500:])

    if dry_run:
        return exit_code, f"🔬 Weekly Test Report: {status}\n\n{summary}"

    with httpx.Client() as client:
        send_telegram(client, config, f"🔬 Weekly Test Report: {status}", summary)
    return exit_code, summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Python tests, summarize results, and optionally send a Telegram report.")
    parser.add_argument("--env-file", type=Path, default=Path(".env"), help="Path to the .env file.")
    parser.add_argument("--dry-run", action="store_true", help="Print the report instead of sending it to Telegram.")
    parser.add_argument("pytest_args", nargs="*", help="Additional arguments to pass to pytest.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = AppConfig.from_env(args.env_file)
    exit_code, report = send_test_report(config, pytest_args=args.pytest_args, dry_run=args.dry_run)
    if args.dry_run:
        print(report)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
