from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

import httpx

from dailysummary.config import AppConfig
from dailysummary.services.telegram import send_telegram
from dailysummary.summarizer import AntigravityBackend, BriefingSummarizer


def run_pytest(
    pytest_args: list[str] | None = None, *, env: dict[str, str] | None = None
) -> tuple[int, str]:
    """Run pytest in a subprocess.

    ``env`` defaults to ``None`` (inherit the current process environment) so
    existing callers are unaffected. Pass an explicit snapshot to shield the
    subprocess from environment mutations the caller made after that snapshot
    was taken -- see ``main()``, which snapshots before loading ``.env``.
    """
    command = [sys.executable, "-m", "pytest", *(pytest_args or [])]
    result = subprocess.run(command, text=True, capture_output=True, check=False, env=env)
    output = "\n".join(part for part in (result.stdout, result.stderr) if part)
    return result.returncode, output


def send_test_report(
    config: AppConfig,
    *,
    pytest_args: list[str] | None = None,
    dry_run: bool = False,
    summarizer: BriefingSummarizer | None = None,
    env: dict[str, str] | None = None,
) -> tuple[int, str]:
    exit_code, test_output = run_pytest(pytest_args, env=env)

    engine = summarizer or BriefingSummarizer(
        backend=AntigravityBackend(
            model=config.agy_model, binary=config.agy_bin, timeout=config.agy_timeout
        )
    )

    report = engine.summarize_test_report(test_output, exit_code)

    if dry_run:
        return exit_code, report

    header, body = report.split("\n\n", 1) if "\n\n" in report else ("🔬 Weekly Test Report", report)
    with httpx.Client() as client:
        send_telegram(client, config, header, body)
    return exit_code, report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Python tests, summarize results, and optionally send a Telegram report.")
    parser.add_argument("--env-file", type=Path, default=Path(".env"), help="Path to the .env file.")
    parser.add_argument("--dry-run", action="store_true", help="Print the report instead of sending it to Telegram.")
    parser.add_argument("pytest_args", nargs="*", help="Additional arguments to pass to pytest.")
    return parser


def main() -> int:
    parser = build_parser()
    args, unknown = parser.parse_known_args()
    all_pytest_args = [*args.pytest_args, *unknown]
    # Snapshot before AppConfig.from_env() loads .env: load_dotenv(override=False)
    # mutates this process's os.environ, which subprocess.run() would otherwise hand
    # straight to the pytest child -- leaking real secrets into tests that assert
    # their own tmp .env values win (e.g. test_app_config_from_env_success).
    pristine_env = os.environ.copy()
    config = AppConfig.from_env(args.env_file)
    exit_code, report = send_test_report(
        config, pytest_args=all_pytest_args, dry_run=args.dry_run, env=pristine_env
    )
    if args.dry_run:
        print(report)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
