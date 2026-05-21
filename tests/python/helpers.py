from __future__ import annotations

from pathlib import Path


def read_fixture(fixtures_dir: Path, name: str) -> str:
    return (fixtures_dir / name).read_text()
