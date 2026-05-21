from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "fixtures"


def read_fixture(fixtures_dir: Path, name: str) -> str:
    return (fixtures_dir / name).read_text()
