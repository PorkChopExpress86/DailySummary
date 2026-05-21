from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class RSSRecord:
    title: str
    link: str
    description: str


@dataclass(slots=True, frozen=True)
class SectionResult:
    records: list[RSSRecord]
    summaries: list[str]
