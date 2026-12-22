#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
USER_UNIT_DIR = Path.home() / ".config" / "systemd" / "user"
UNIT_NAMES = (
    "daily-summary.service",
    "daily-summary.timer",
    "daily-summary-tests.service",
    "daily-summary-tests.timer",
    "daily-summary-model-check.service",
    "daily-summary-model-check.timer",
)
SERVICES = tuple(name for name in UNIT_NAMES if name.endswith(".service"))
TIMERS = tuple(name for name in UNIT_NAMES if name.endswith(".timer"))


def run_systemctl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["systemctl", "--user", *args],
        text=True,
        check=check,
    )


def install_units(source_dir: Path, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    for unit_name in UNIT_NAMES:
        source = source_dir / unit_name
        target = target_dir / unit_name
        shutil.copy2(source, target)
        target.chmod(0o644)
        print(f"Installed {unit_name} -> {target}")


def sync_units(*, target_dir: Path = USER_UNIT_DIR, restart: bool = True) -> None:
    source_dir = PROJECT_ROOT / "ops" / "systemd"
    install_units(source_dir, target_dir)
    run_systemctl("daemon-reload", check=True)
    run_systemctl("reset-failed", *SERVICES)
    run_systemctl("enable", *TIMERS, check=True)
    if restart:
        run_systemctl("restart", *TIMERS, check=True)


def show_status() -> None:
    for unit_name in UNIT_NAMES:
        run_systemctl("cat", unit_name)
    run_systemctl("list-timers", "--all", "daily-summary*", "--no-pager")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Install DailySummary Python user-systemd units.")
    parser.add_argument(
        "--target-dir",
        type=Path,
        default=USER_UNIT_DIR,
        help="Directory to install unit files into; defaults to ~/.config/systemd/user.",
    )
    parser.add_argument(
        "--no-restart",
        action="store_true",
        help="Install units and enable timers without restarting them.",
    )
    parser.add_argument(
        "--no-status",
        action="store_true",
        help="Skip printing installed unit/timer status after syncing.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    sync_units(target_dir=args.target_dir, restart=not args.no_restart)
    if not args.no_status:
        print()
        show_status()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
