from __future__ import annotations

import json
from datetime import date, datetime

from dailysummary.config import AppConfig
from dailysummary.pipeline import DailySummaryPipeline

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
        if "houstonpollen.com" in url:
            return FakeResponse(text="""
            <rss><channel><title>Houston Pollen</title><description>Channel</description>
              <item><title>Oak: High</title><description><![CDATA[Grass is elevated. Ragweed is moderate. Mold is low.]]></description></item>
            </channel></rss>
            """)
        if "20910258" in url:
            return FakeResponse(text="""
            <rss><channel>
                <item><title>S&amp;P Unique Story 1</title><link>https://sp.example.com/1</link><description>S&amp;P description 1.</description></item>
                <item><title>S&amp;P Unique Story 2</title><link>https://sp.example.com/2</link><description>S&amp;P description 2.</description></item>
            </channel></rss>
            """)
        if "cnbc.com" in url:
            return FakeResponse(text=read_fixture(self.fixtures_dir, "cnbc_feed.xml"))
        if "1004" in url or "bbc" in url or "skynews" in url:
            return FakeResponse(text=read_fixture(self.fixtures_dir, "rss_feed_alt.xml"))
        if "feed-b" in url:
            return FakeResponse(text=read_fixture(self.fixtures_dir, "rss_feed_alt.xml"))
        return FakeResponse(text=read_fixture(self.fixtures_dir, "rss_feed.xml"))

    def post(self, url: str, *, json=None, data=None):
        self.posts.append((url, json, data))
        if "localhost:11434" in url:
            return FakeResponse(json_data={"response": "Summary one\nSummary two\nMarket Outlook: Stay selective."})
        return FakeResponse(json_data={"ok": True})


def make_config() -> AppConfig:
    return AppConfig(
        telegram_bot_token="mock_token",
        telegram_chat_id="mock_chat_id",
        ollama_model_name="mock_model",
        school_cafe_id="mock_school",
        school_serving_line="mock_line",
        school_meal_type="mock_meal",
        user_zip_code="77040",
        force_flush=True,
        news_story_limit=2,
    )


def test_pipeline_dry_run_builds_ordered_sections_without_sending(fixtures_dir, tmp_path):
    client = FakeClient(fixtures_dir)
    pipeline = DailySummaryPipeline(
        config=make_config(),
        client=client,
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
    assert any("📍 Jersey Village, TX" in body for _, body in sections)
    assert any("<b>Market Outlook:</b>" in body for _, body in sections)
    assert not client.posts or all("localhost:11434" in post[0] for post in client.posts)
    assert not (tmp_path / "history.json").exists()
