from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Sequence


@dataclass(slots=True, frozen=True)
class RSSRecord:
    title: str
    link: str
    description: str


@dataclass(slots=True, frozen=True)
class StorySummary:
    record: RSSRecord
    summary: str
    formatted_html: str = ""


@dataclass(slots=True, frozen=True)
class MarketOutlook:
    assessment: str
    is_fallback: bool = False


@dataclass(slots=True, frozen=True)
class SectionSpec:
    title: str
    step_name: str
    feed_urls: tuple[str, ...]
    section_type: str = "general"  # "general" | "market" | "sp500"
    story_limit: int = 3
    candidate_limit: int = 12
    diversity_limit: int = 3
    requires_market_outlook: bool = False


@dataclass(slots=True, frozen=True)
class NewsSection:
    title: str
    step_name: str
    stories: tuple[StorySummary, ...]
    formatted_html: str
    market_outlook: MarketOutlook | None = None
    duration_seconds: int = 0

    @property
    def has_content(self) -> bool:
        return len(self.stories) > 0


@dataclass(slots=True, frozen=True)
class NewsBatchResult:
    sections: tuple[NewsSection, ...]
    step_times: dict[str, int]


# ============================================================================
# Briefing Composition Domain Models
# ============================================================================

@dataclass(slots=True, frozen=True)
class BriefingEntry:
    """One row of the ordered briefing table: what ships, in what position.

    ``kind`` selects the phase that produces the row's content:
    ``"school_menu"`` | ``"environmental"`` | ``"news"`` | ``"market_outlook"``.

    ``step_name`` is the benchmark telemetry key; a row that contributes no step
    of its own (the market outlook, whose time is counted inside its parent news
    section) leaves it empty. News rows take both ``title`` and ``step_name``
    from their ``news_spec`` so neither string is written twice.
    """

    kind: str
    title: str
    step_name: str = ""
    news_spec: SectionSpec | None = None


@dataclass(slots=True, frozen=True)
class Briefing:
    """A composed briefing: delivered sections in table order plus telemetry."""

    sections: tuple[SectionPayload, ...]
    step_times: dict[str, int]
    ordered_step_names: tuple[str, ...]
    total_duration_seconds: int = 0


# ============================================================================
# Environmental (Weather & Allergy) Domain Models
# ============================================================================

@dataclass(slots=True, frozen=True)
class ForecastPeriod:
    name: str
    temperature: int
    temperature_unit: str
    short_forecast: str
    precipitation_probability: int = 0
    wind_direction: str = ""
    wind_speed: str = ""


@dataclass(slots=True, frozen=True)
class WeatherForecast:
    location_name: str | None
    periods: tuple[ForecastPeriod, ...] = field(default_factory=tuple)
    source: str = "nws"  # "nws" | "wttr" | "unavailable"
    raw_fallback_text: str | None = None

    @property
    def has_periods(self) -> bool:
        return len(self.periods) > 0


@dataclass(slots=True, frozen=True)
class PollenForecast:
    index: float
    category: str
    triggers: tuple[str, ...] = field(default_factory=tuple)
    outlook: str = ""
    forecast_date: date | None = None
    is_stale: bool = False


@dataclass(slots=True, frozen=True)
class EnvironmentalBriefing:
    title: str
    formatted_html: str
    weather: WeatherForecast
    pollen: PollenForecast | None
    duration_seconds: int = 0


# ============================================================================
# Delivery & Journaling Domain Models
# ============================================================================

@dataclass(slots=True, frozen=True)
class SectionPayload:
    title: str
    content: str
    source_urls: tuple[str, ...] = field(default_factory=tuple)


@dataclass(slots=True, frozen=True)
class BenchmarkRecord:
    total_duration_seconds: int
    step_times_seconds: dict[str, int]
    ordered_step_names: tuple[str, ...]
    timestamp: int

    @property
    def formatted_summary(self) -> str:
        lines = [f"Total generation time: {self.total_duration_seconds}s"]
        for step in self.ordered_step_names:
            lines.append(f"{step}: {self.step_times_seconds.get(step, 0)}s")
        return "\n".join(lines)


@dataclass(slots=True, frozen=True)
class JournalEntry:
    timestamp: int
    title: str
    content: str
    source_urls: tuple[str, ...] = field(default_factory=tuple)
    total_duration_seconds: int | None = None
    step_times_seconds: dict[str, int] | None = None

    def to_dict(self) -> dict:
        data: dict = {
            "timestamp": self.timestamp,
            "title": self.title,
            "content": self.content,
        }
        if self.source_urls:
            data["source_urls"] = list(self.source_urls)
        if self.total_duration_seconds is not None:
            data["total_duration_seconds"] = self.total_duration_seconds
        if self.step_times_seconds is not None:
            data["step_times_seconds"] = self.step_times_seconds
        return data

    @classmethod
    def from_dict(cls, data: dict) -> JournalEntry:
        return cls(
            timestamp=data.get("timestamp", 0),
            title=data.get("title", ""),
            content=data.get("content", ""),
            source_urls=tuple(data.get("source_urls", ())),
            total_duration_seconds=data.get("total_duration_seconds"),
            step_times_seconds=data.get("step_times_seconds"),
        )


@dataclass(slots=True, frozen=True)
class DeliveryResult:
    delivered_sections: tuple[tuple[str, str], ...]
    is_dry_run: bool
    persisted: bool
    waited_seconds: float = 0.0
