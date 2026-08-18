from __future__ import annotations

from datetime import date

from dailysummary.briefing import BriefingComposer, default_briefing_table
from dailysummary.config import AppConfig
from dailysummary.models import (
    EnvironmentalBriefing,
    MarketOutlook,
    NewsBatchResult,
    NewsSection,
    RSSRecord,
    StorySummary,
    WeatherForecast,
)

MONDAY = date(2026, 4, 27)
SATURDAY = date(2026, 5, 2)


class FakeResponse:
    def __init__(self, json_data: dict):
        self._json_data = json_data

    def json(self):
        return self._json_data


class FakeMenuClient:
    """Serves the SchoolCafe payload the composer's school-menu phase fetches."""

    def __init__(self, menu_json: dict | None = None):
        self.urls: list[str] = []
        self.menu_json = menu_json if menu_json is not None else {
            "4/27/2026": {"featured entrees": [{"MenuItemDescription": "CHICKEN SANDWICH"}]}
        }

    def get(self, url: str, *, headers=None):
        self.urls.append(url)
        return FakeResponse(self.menu_json)


class FakeEnvironmentalEngine:
    def __init__(self, duration_seconds: int = 3):
        self.calls: list[tuple[str, date]] = []
        self.duration_seconds = duration_seconds

    def generate_briefing(self, zip_code: str, target_date: date) -> EnvironmentalBriefing:
        self.calls.append((zip_code, target_date))
        return EnvironmentalBriefing(
            title=f"☀️ Weather & Allergy - {zip_code}",
            formatted_html="📍 Houston, TX",
            weather=WeatherForecast(location_name="Houston, TX"),
            pollen=None,
            duration_seconds=self.duration_seconds,
        )


class FakeNewsEngine:
    """Returns one story per spec, and an outlook for the spec that asks for one."""

    def __init__(self, outlook_assessment: str = "Lean <b>bullish</b>; watch the Fed."):
        self.outlook_assessment = outlook_assessment
        self.specs: list = []
        self.exclude_urls: frozenset[str] = frozenset()

    def generate_sections(self, specs, *, exclude_urls=frozenset()) -> NewsBatchResult:
        self.specs = list(specs)
        self.exclude_urls = exclude_urls

        sections = []
        step_times: dict[str, int] = {}
        for index, spec in enumerate(self.specs):
            record = RSSRecord(
                title=f"{spec.title} story",
                link=f"https://example.com/{index}",
                description="Description.",
            )
            story = StorySummary(
                record=record,
                summary="Summary.",
                formatted_html=f'- <a href="{record.link}">{record.title}</a>\nSummary.',
            )
            outlook = (
                MarketOutlook(assessment=self.outlook_assessment)
                if spec.requires_market_outlook and self.outlook_assessment
                else None
            )
            sections.append(
                NewsSection(
                    title=spec.title,
                    step_name=spec.step_name,
                    stories=(story,),
                    formatted_html=story.formatted_html,
                    market_outlook=outlook,
                    duration_seconds=2,
                )
            )
            step_times[spec.step_name] = 2

        return NewsBatchResult(sections=tuple(sections), step_times=step_times)


class FakeUrlStore:
    def __init__(self, urls: frozenset[str] = frozenset()):
        self.urls = urls
        self.lookback_days: int | None = None

    def get_sent_urls(self, lookback_days: int = 14) -> frozenset[str]:
        self.lookback_days = lookback_days
        return self.urls


def make_config() -> AppConfig:
    return AppConfig(
        telegram_bot_token="mock_token",
        telegram_chat_id="mock_chat_id",
        school_cafe_id="mock_school",
        school_serving_line="mock_line",
        school_meal_type="mock_meal",
        user_zip_code="77040",
        news_story_limit=2,
        news_candidate_limit=6,
    )


def make_composer(
    *,
    news_engine: FakeNewsEngine | None = None,
    url_store: FakeUrlStore | None = None,
    client: FakeMenuClient | None = None,
) -> BriefingComposer:
    return BriefingComposer(
        config=make_config(),
        client=client or FakeMenuClient(),
        environmental_engine=FakeEnvironmentalEngine(),
        news_engine=news_engine or FakeNewsEngine(),
        url_store=url_store or FakeUrlStore(),
        time_fn=lambda: 1000.0,
    )


def test_compose_delivers_sections_in_table_order():
    composer = make_composer()

    briefing = composer.compose(MONDAY)

    assert [payload.title for payload in briefing.sections] == [
        "🍴 School Lunch Menu (Monday, April 27, 2026)",
        "☀️ Weather & Allergy - 77040",
        "🇺🇸 US News",
        "🌐 Global News",
        "📈 Market Update",
        "💻 Hacker News",
        "📊 S&P 500 Deep-Dive",
        "🧭 S&P 500 Market Outlook",
    ]
    assert briefing.sections[-1].content == "<b>Market Outlook:</b> Lean <b>bullish</b>; watch the Fed."
    # News payloads carry their source URLs for the anti-repetition window
    assert briefing.sections[2].source_urls == ("https://example.com/0",)


def test_benchmark_step_names_are_derived_from_the_table():
    composer = make_composer()

    briefing = composer.compose(MONDAY)

    assert briefing.ordered_step_names == (
        "School Menu",
        "Weather & Allergy",
        "News: 🇺🇸 US News",
        "News: 🌐 Global News",
        "News: 📈 Market Update",
        "News: 💻 Hacker News",
        "S&P 500",
    )
    # Every declared step is recorded — no step name can silently render as 0s
    assert tuple(briefing.step_times) == briefing.ordered_step_names
    assert briefing.step_times["Weather & Allergy"] == 3
    # The outlook row declares no step of its own; its time sits inside "S&P 500"
    assert "🧭 S&P 500 Market Outlook" not in briefing.step_times


def test_weekend_skips_the_menu_but_still_records_its_step():
    client = FakeMenuClient()
    composer = make_composer(client=client)

    briefing = composer.compose(SATURDAY)

    assert client.urls == []
    assert not any(payload.title.startswith("🍴") for payload in briefing.sections)
    assert briefing.step_times["School Menu"] == 0
    assert briefing.ordered_step_names[0] == "School Menu"


def test_outlook_row_is_omitted_when_there_is_no_assessment():
    composer = make_composer(news_engine=FakeNewsEngine(outlook_assessment=""))

    briefing = composer.compose(MONDAY)

    titles = [payload.title for payload in briefing.sections]
    assert "🧭 S&P 500 Market Outlook" not in titles
    assert titles[-1] == "📊 S&P 500 Deep-Dive"


def test_compose_passes_the_sent_url_window_to_the_news_engine():
    news_engine = FakeNewsEngine()
    url_store = FakeUrlStore(frozenset({"https://example.com/already-sent"}))

    make_composer(news_engine=news_engine, url_store=url_store).compose(MONDAY)

    assert url_store.lookback_days == 14
    assert news_engine.exclude_urls == frozenset({"https://example.com/already-sent"})


def test_table_rows_take_their_titles_and_step_names_from_their_news_spec():
    entries = default_briefing_table(make_config())

    news_rows = [entry for entry in entries if entry.kind == "news"]
    assert len(news_rows) == 5
    for entry in news_rows:
        assert entry.news_spec is not None
        assert entry.title == entry.news_spec.title
        assert entry.step_name == entry.news_spec.step_name
        assert entry.news_spec.story_limit == 2
    # Exactly one row asks for the market outlook the outlook row renders
    assert [entry.news_spec.requires_market_outlook for entry in news_rows].count(True) == 1
