from __future__ import annotations

import json
from datetime import date, datetime

from dailysummary.config import AppConfig
from dailysummary.pipeline import DailySummaryPipeline
from dailysummary.summarizer import BriefingSummarizer, SummarizerError

from helpers import read_fixture


class FakeResponse:
    def __init__(self, *, text: str | None = None, json_data: dict | None = None):
        self.text = text or ""
        self._json_data = json_data

    def json(self):
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)


class FakeClient:
    def __init__(self, fixtures_dir):
        self.fixtures_dir = fixtures_dir
        self.posts = []

    def get(self, url: str, *, headers=None):
        if "schoolcafe.com" in url:
            menu_json = json.loads(read_fixture(self.fixtures_dir, "schoolcafe_menu.json"))
            menu_json["4/27/2026"] = menu_json["4/26/2026"]
            return FakeResponse(json_data=menu_json)
        if "api.zippopotam.us/us/77040" in url:
            return FakeResponse(json_data=json.loads(read_fixture(self.fixtures_dir, "zippopotam_77040.json")))
        if "api.weather.gov/points/29.8744,-95.5278" in url:
            return FakeResponse(json_data=json.loads(read_fixture(self.fixtures_dir, "weather_gov_points_77040.json")))
        if "api.weather.gov/gridpoints/HGX/57,100/forecast" in url:
            return FakeResponse(json_data=json.loads(read_fixture(self.fixtures_dir, "weather_gov_forecast_77040.json")))
        if "pollen.com/api/forecast/current/pollen" in url:
            return FakeResponse(
                json_data={
                    "ForecastDate": "2026-04-27T00:00:00-04:00",
                    "Location": {
                        "ZIP": "77040",
                        "periods": [{"Type": "Today", "Index": 3.7, "Triggers": [{"Name": "Oak"}]}],
                    },
                }
            )
        if "pollen.com/api/forecast/outlook" in url:
            return FakeResponse(json_data={"Outlook": "Grass is elevated. Ragweed is moderate."})
        if "20910258" in url:
            return FakeResponse(text="""
            <rss><channel>
                <item><title>S&amp;P Unique Story 1</title><link>https://sp.example.com/1</link><description>S&amp;P description 1.</description></item>
                <item><title>S&amp;P Unique Story 2</title><link>https://sp.example.com/2</link><description>S&amp;P description 2.</description></item>
            </channel></rss>
            """)
        if "news.ycombinator.com/rss" in url:
            return FakeResponse(text=feed_xml([
                ("Hacker News Story 1", "https://news.ycombinator.com/item?id=1", "Technology discussion 1."),
                ("Hacker News Story 2", "https://news.ycombinator.com/item?id=2", "Technology discussion 2."),
            ]))
        if "cnbc.com" in url:
            return FakeResponse(text=read_fixture(self.fixtures_dir, "cnbc_feed.xml"))
        if "1004" in url or "bbc" in url or "skynews" in url:
            return FakeResponse(text=read_fixture(self.fixtures_dir, "rss_feed_alt.xml"))
        if "feed-b" in url:
            return FakeResponse(text=read_fixture(self.fixtures_dir, "rss_feed_alt.xml"))
        return FakeResponse(text=read_fixture(self.fixtures_dir, "rss_feed.xml"))

    def post(self, url: str, *, json=None, data=None):
        self.posts.append((url, json, data))
        return FakeResponse(json_data={"ok": True})


class FakeSummarizerBackend:
    """Stand in for the agy per-item backend: one ``Summary N`` line per item."""

    def __init__(self):
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.prompts.append(prompt)
        item_count = prompt.count("\nDESC:")
        return "\n".join(f"Summary {idx}" for idx in range(1, item_count + 1))


class FakeMarketBackend:
    """Stand in for the dedicated agy S&P 500 outlook call."""

    def __init__(self):
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.prompts.append(prompt)
        return "Lean <b>bullish</b> as AI momentum offsets rate fears; watch next week's Fed meeting."


def make_config(news_story_limit: int = 2, news_candidate_limit: int = 6) -> AppConfig:
    return AppConfig(
        telegram_bot_token="mock_token",
        telegram_chat_id="mock_chat_id",
        school_cafe_id="mock_school",
        school_serving_line="mock_line",
        school_meal_type="mock_meal",
        user_zip_code="77040",
        force_flush=True,
        news_story_limit=news_story_limit,
        news_candidate_limit=news_candidate_limit,
    )


def feed_xml(items: list[tuple[str, str, str]]) -> str:
    rendered_items = "\n".join(
        f"<item><title>{title}</title><link>{link}</link><description>{description}</description></item>"
        for title, link, description in items
    )
    return f"<rss><channel>{rendered_items}</channel></rss>"


class RichNewsFakeClient(FakeClient):
    def get(self, url: str, *, headers=None):
        if "feeds.npr.org/1001" in url:
            return FakeResponse(text=feed_xml([
                ("Shared US inflation story", "https://us.example.com/shared?utm_source=rss", "Inflation affects households."),
                ("US election policy fight escalates", "https://us.example.com/election", "Congress and the White House respond."),
                ("Local culture roundup", "https://us.example.com/culture", "A lighter culture story."),
                ("US Supreme Court issues major ruling", "https://us.example.com/court", "The Supreme Court ruling affects policy."),
            ]))
        if "rss.nytimes.com/services/xml/rss/nyt/US" in url:
            return FakeResponse(text=feed_xml([
                ("Shared US inflation story", "https://us.example.com/shared?at_medium=RSS", "Duplicate inflation story."),
                ("White House responds to shooting", "https://us.example.com/shooting", "A bystander was wounded."),
                ("Recipe column returns", "https://us.example.com/recipe", "Food feature."),
            ]))
        if "feeds.npr.org/1004" in url:
            return FakeResponse(text=feed_xml([
                ("Iran ceasefire talks continue", "https://global.example.com/iran", "War and peace deal talks continue."),
                ("Ukraine attack leaves several dead", "https://global.example.com/ukraine", "Russia launched an attack."),
                ("Travel photos from Europe", "https://global.example.com/photos", "Travel feature."),
            ]))
        if "bbc" in url:
            return FakeResponse(text=feed_xml([
                ("Pakistan suicide bomber targets train", "https://global.example.com/pakistan", "A deadly attack occurred."),
                ("China trade tensions rise", "https://global.example.com/china", "Policy tensions affect markets."),
            ]))
        if "skynews" in url:
            return FakeResponse(text=feed_xml([
                ("Ebola outbreak spreads in region", "https://global.example.com/ebola", "Health officials respond."),
                ("Royal film premiere", "https://global.example.com/film", "Entertainment news."),
            ]))
        if "100003114" in url:
            return FakeResponse(text=feed_xml([
                ("Inflation weighs on holiday spending", "https://market.example.com/inflation", "Prices are rising."),
                ("Oil prices move after Hormuz uncertainty", "https://market.example.com/oil", "Energy markets respond."),
                ("Box office results lag", "https://market.example.com/box-office", "Movie ticket sales."),
            ]))
        if "Business.xml" in url:
            return FakeResponse(text=feed_xml([
                ("Federal Reserve rate outlook shifts", "https://market.example.com/fed", "Rates and inflation remain in focus."),
                ("Earnings season sends stocks higher", "https://market.example.com/earnings", "Stocks rallied."),
            ]))
        if "marketwatch.com/rss/topstories" in url:
            return FakeResponse(text=feed_xml([
                ("Consumer sentiment falls on recession fears", "https://market.example.com/consumer", "Recession concerns rise."),
                ("Travel stocks preview", "https://market.example.com/travel", "Sector feature."),
            ]))
        if "news.ycombinator.com/rss" in url:
            return FakeResponse(text=feed_xml([
                ("Open source database adds AI search", "https://news.ycombinator.com/item?id=100", "Developers discuss AI and database performance."),
                ("Python package manager improves install speed", "https://news.ycombinator.com/item?id=101", "A new release improves Python workflows."),
                ("Show HN: Local-first notes app", "https://news.ycombinator.com/item?id=102", "A developer shares a local-first project."),
                ("Ask HN: Debugging production latency", "https://news.ycombinator.com/item?id=103", "Engineers discuss latency and observability."),
            ]))
        if "20910258" in url:
            return FakeResponse(text=feed_xml([
                ("S&P 500 falls as inflation fears hit stocks", "https://sp.example.com/inflation", "Stocks fell."),
                ("Nvidia earnings lift AI shares", "https://sp.example.com/nvidia", "Earnings boosted AI stocks."),
                ("Analysts watch Fed rate path", "https://sp.example.com/fed", "Rates matter for the S&P 500."),
            ]))
        if "marketpulse" in url:
            return FakeResponse(text=feed_xml([
                ("Dow futures rise before Fed decision", "https://sp.example.com/dow", "Futures rose."),
                ("Small-cap fund profile", "https://sp.example.com/fund", "Feature."),
            ]))
        if "Economy.xml" in url:
            return FakeResponse(text=feed_xml([
                ("Consumer sentiment hits record low", "https://sp.example.com/sentiment", "Consumers worry about inflation."),
                ("Tariff worries pressure markets", "https://sp.example.com/tariff", "Tariffs affect earnings."),
            ]))
        return super().get(url, headers=headers)


def test_pipeline_dry_run_builds_ordered_sections_without_sending(fixtures_dir, tmp_path):
    client = FakeClient(fixtures_dir)
    market = FakeMarketBackend()
    pipeline = DailySummaryPipeline(
        config=make_config(),
        client=client,
        summarizer=BriefingSummarizer(backend=FakeSummarizerBackend(), market_backend=market),
        history_file=tmp_path / "history.json",
        sleep_fn=lambda _: None,
        now_fn=lambda: datetime(2026, 4, 27, 5, 45),
        time_fn=lambda: 1777296600,
    )

    sections = pipeline.run(dry_run=True, target_date=date(2026, 4, 27))

    titles = [title for title, _ in sections]
    assert titles[0] == "🍴 School Lunch Menu (Monday, April 27, 2026)"
    assert titles[1] == "☀️ Weather & Allergy - 77040"
    assert "🇺🇸 US News" in titles
    assert "🌐 Global News" in titles
    assert "📈 Market Update" in titles
    assert "📊 S&P 500 Deep-Dive" in titles
    assert "🧭 S&P 500 Market Outlook" in titles
    assert any("📍 Jersey Village, TX" in body for _, body in sections)
    # The S&P outlook is delivered as its own message immediately after S&P 500 Deep-Dive
    outlook_body = next(body for title, body in sections if title == "🧭 S&P 500 Market Outlook")
    assert "<b>Market Outlook:</b>" in outlook_body
    assert "AI momentum offsets rate fears" in outlook_body
    assert len(market.prompts) == 1
    assert client.posts == []
    assert not (tmp_path / "history.json").exists()


def test_pipeline_selects_three_ranked_unique_stories_per_news_section(fixtures_dir, tmp_path):
    client = RichNewsFakeClient(fixtures_dir)
    summarizer = FakeSummarizerBackend()
    market = FakeMarketBackend()
    pipeline = DailySummaryPipeline(
        config=make_config(news_story_limit=3, news_candidate_limit=8),
        client=client,
        summarizer=BriefingSummarizer(backend=summarizer, market_backend=market),
        history_file=tmp_path / "history.json",
        sleep_fn=lambda _: None,
        now_fn=lambda: datetime(2026, 4, 27, 5, 45),
        time_fn=lambda: 1777296600,
    )

    sections = dict(pipeline.run(dry_run=True, target_date=date(2026, 4, 27)))

    for title in ["🇺🇸 US News", "🌐 Global News", "📈 Market Update", "💻 Hacker News", "📊 S&P 500 Deep-Dive"]:
        assert sections[title].count('- <a href="') == 3

    assert sections["🇺🇸 US News"].count("Shared US inflation story") == 1
    assert "Recipe column returns" not in sections["🇺🇸 US News"]
    assert "Open source database adds AI search" in sections["💻 Hacker News"]
    # The dedicated market summarizer was used exactly once and drives the rendered outlook.
    assert len(market.prompts) == 1
    assert "AI momentum offsets rate fears" in sections["🧭 S&P 500 Market Outlook"]
    assert all(prompt.count("\nDESC:") <= 3 for prompt in summarizer.prompts)


class FailingBackend:
    def complete(self, prompt: str, *, model: str | None = None) -> str:
        raise SummarizerError("model <X> is not recognized\nAvailable models:\n  Y")


def run_live_pipeline(fixtures_dir, tmp_path, backend, market_backend):
    client = FakeClient(fixtures_dir)
    pipeline = DailySummaryPipeline(
        config=make_config(),
        client=client,
        summarizer=BriefingSummarizer(backend=backend, market_backend=market_backend),
        history_file=tmp_path / "history.json",
        sleep_fn=lambda _: None,
        now_fn=lambda: datetime(2026, 4, 27, 5, 45),
        time_fn=lambda: 1777296600,
    )
    pipeline.run(target_date=date(2026, 4, 27))
    return [data["text"] for _, _, data in client.posts]


def test_pipeline_sends_one_warning_first_when_summaries_fail(fixtures_dir, tmp_path):
    messages = run_live_pipeline(fixtures_dir, tmp_path, FailingBackend(), FakeMarketBackend())

    assert messages[0].startswith("<b>⚠️ AI summaries failed</b>")
    # Repeated reasons collapse to one escaped line, without the CLI's model list.
    assert messages[0].count("model &lt;X&gt; is not recognized") == 1
    assert "Available models" not in messages[0]
    assert sum("AI summaries failed" in message for message in messages) == 1
    # The briefing itself still goes out.
    assert any("🇺🇸 US News" in message for message in messages)


def test_pipeline_sends_no_warning_when_summaries_succeed(fixtures_dir, tmp_path):
    messages = run_live_pipeline(fixtures_dir, tmp_path, FakeSummarizerBackend(), FakeMarketBackend())

    assert messages
    assert not any("AI summaries failed" in message for message in messages)
