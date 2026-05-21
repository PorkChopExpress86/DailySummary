from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from .config import AppConfig
from .pipeline import DailySummaryPipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daily-summary-py",
        description="Python rewrite entrypoint for the DailySummary project.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="Path to the .env file to load.",
    )
    parser.add_argument(
        "--validate-config",
        action="store_true",
        help="Validate environment configuration and exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build the report and print sections without sending Telegram messages or writing history.",
    )
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="Target date for date-sensitive sections, in YYYY-MM-DD format.",
    )
    parser.add_argument(
        "--history-file",
        type=Path,
        default=Path("history.json"),
        help="Path to the JSON history file.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    config = AppConfig.from_env(args.env_file)

    if args.validate_config:
        masked_token = f"***{config.telegram_bot_token[-4:]}" if len(config.telegram_bot_token) >= 4 else "***"
        print(f"Config valid for ZIP {config.user_zip_code}; Telegram token suffix {masked_token}")
        return 0

    pipeline = DailySummaryPipeline(config=config, history_file=args.history_file)
    sections = pipeline.run(dry_run=args.dry_run, target_date=args.date)
    if args.dry_run:
        for title, body in sections:
            print(f"\n## {title}\n{body}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
