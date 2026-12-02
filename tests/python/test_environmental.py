from __future__ import annotations

import json
from datetime import date

from dailysummary.services.environmental import EnvironmentalEngine

from helpers import read_fixture


class FakeResponse:
    def __init__(self, *, text: str = "", json_data: dict | None = None):
        self.text = text
        self._json_data = json_data

    def json(self):
        return self._json_data if self._json_data is not None else {}


class FakeHttpClient:
    def __init__(self, routes: dict[str, FakeResponse]):
        self.routes = routes

    def get(self, url: str, *, headers=None):
        return self.routes.get(url, FakeResponse(text=""))


def test_environmental_engine_happy_path():
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(
            json_data={"places": [{"latitude": "29.8744", "longitude": "-95.5278"}]}
        ),
        "https://api.weather.gov/points/29.8744,-95.5278": FakeResponse(
            json_data={
                "properties": {
                    "forecast": "https://api.weather.gov/gridpoints/HGX/57,100/forecast",
                    "relativeLocation": {"properties": {"city": "Houston", "state": "TX"}},
                }
            }
        ),
        "https://api.weather.gov/gridpoints/HGX/57,100/forecast": FakeResponse(
            json_data={
                "properties": {
                    "periods": [
                        {
                            "name": "Today",
                            "temperature": 92,
                            "temperatureUnit": "F",
                            "shortForecast": "Sunny",
                            "probabilityOfPrecipitation": {"value": 10},
                            "windDirection": "SE",
                            "windSpeed": "5 to 10 mph",
                        },
                        {
                            "name": "Tonight",
                            "temperature": 75,
                            "temperatureUnit": "F",
                            "shortForecast": "Partly Cloudy",
                            "probabilityOfPrecipitation": {"value": 5},
                            "windDirection": "S",
                            "windSpeed": "5 mph",
                        },
                    ]
                }
            }
        ),
        "https://www.pollen.com/api/forecast/current/pollen/77040": FakeResponse(
            json_data={
                "ForecastDate": "2026-08-14T00:00:00-04:00",
                "Location": {
                    "periods": [{"Type": "Today", "Index": 4.5, "Triggers": [{"Name": "Grasses"}, {"Name": "Ragweed"}]}]
                },
            }
        ),
        "https://www.pollen.com/api/forecast/outlook/77040": FakeResponse(
            json_data={"Outlook": "Pollen levels are moderate."}
        ),
    }

    client = FakeHttpClient(routes)
    engine = EnvironmentalEngine(client=client, time_fn=lambda: 1000.0)

    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 8, 14))

    assert briefing.title == "☀️ Weather & Allergy - 77040"
    assert "📍 Houston, TX" in briefing.formatted_html
    assert "<b>Today:</b> Sunny, 92°F, Precip 10%, Wind SE 5 to 10 mph" in briefing.formatted_html
    assert "<b>Tonight:</b> Partly Cloudy, 75°F, Precip 5%, Wind S 5 mph" in briefing.formatted_html
    assert "<b>🤧 Allergy:</b> Low-Medium (4.5) — Grasses, Ragweed" in briefing.formatted_html
    assert "Pollen levels are moderate." in briefing.formatted_html
    assert briefing.pollen is not None
    assert not briefing.pollen.is_stale
    assert briefing.weather.source == "nws"


def test_environmental_engine_wttr_fallback_on_nws_failure():
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(json_data={}),
        "https://wttr.in/77040?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w": FakeResponse(
            text="Houston: Sunny +90°F\nFeels like: +95°F\nWind: 10mph"
        ),
    }

    client = FakeHttpClient(routes)
    engine = EnvironmentalEngine(client=client)

    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 8, 14))

    assert "Houston: Sunny +90°F" in briefing.formatted_html
    assert briefing.weather.source == "wttr"
    assert "<b>🤧 Allergy:</b> Data unavailable." in briefing.formatted_html


def test_environmental_engine_detects_stale_pollen_date():
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(json_data={}),
        "https://wttr.in/77040?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w": FakeResponse(
            text="Houston: +85°F"
        ),
        "https://www.pollen.com/api/forecast/current/pollen/77040": FakeResponse(
            json_data={
                "ForecastDate": "2026-08-10T00:00:00-04:00",
                "Location": {
                    "periods": [{"Type": "Today", "Index": 6.8, "Triggers": [{"Name": "Oak"}]}]
                },
            }
        ),
        "https://www.pollen.com/api/forecast/outlook/77040": FakeResponse(
            json_data={"Outlook": "Oak is elevated."}
        ),
    }

    client = FakeHttpClient(routes)
    engine = EnvironmentalEngine(client=client)

    # 4 days past forecast date -> should be marked stale
    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 8, 14))

    assert briefing.pollen is not None
    assert briefing.pollen.is_stale
    assert "⚠️ No newer report since Aug 10 — Medium (6.8) — Oak" in briefing.formatted_html


def test_environmental_engine_renders_live_nws_payload(fixtures_dir):
    """Guards the NWS response shape against the recorded api.weather.gov fixtures."""
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(
            json_data=json.loads(read_fixture(fixtures_dir, "zippopotam_77040.json"))
        ),
        "https://api.weather.gov/points/29.8744,-95.5278": FakeResponse(
            json_data=json.loads(read_fixture(fixtures_dir, "weather_gov_points_77040.json"))
        ),
        "https://api.weather.gov/gridpoints/HGX/57,100/forecast": FakeResponse(
            json_data=json.loads(read_fixture(fixtures_dir, "weather_gov_forecast_77040.json"))
        ),
    }

    engine = EnvironmentalEngine(client=FakeHttpClient(routes))
    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 4, 27))

    html = briefing.formatted_html
    assert "📍 Jersey Village, TX" in html
    assert "<b>Today:</b> Chance Showers And Thunderstorms then Mostly Sunny, 88°F, Precip 40%, Wind SE 5 to 10 mph" in html
    assert "<b>Tonight:</b> Partly Cloudy, 74°F, Precip 10%, Wind SE 5 mph" in html
    assert "<b>Monday:</b> Mostly Sunny then Slight Chance Showers And Thunderstorms, 90°F, Precip 20%, Wind S 5 to 10 mph" in html
    # period_limit trims the fourth period, and detailedForecast prose stays out
    assert "Monday Night" not in html
    assert "Heat index values" not in html


def test_environmental_engine_skips_periods_missing_name_or_forecast():
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(
            json_data={"places": [{"latitude": "29.8744", "longitude": "-95.5278"}]}
        ),
        "https://api.weather.gov/points/29.8744,-95.5278": FakeResponse(
            json_data={"properties": {"forecast": "https://api.weather.gov/forecast"}}
        ),
        "https://api.weather.gov/forecast": FakeResponse(
            json_data={
                "properties": {
                    "periods": [
                        {"name": "", "shortForecast": "Missing name", "temperature": 70, "temperatureUnit": "F"},
                        {
                            "name": "Afternoon",
                            "shortForecast": "Sunny",
                            "temperature": 91,
                            "temperatureUnit": "F",
                            "probabilityOfPrecipitation": {"value": None},
                            "windDirection": "S",
                            "windSpeed": "10 mph",
                        },
                    ]
                }
            }
        ),
    }

    engine = EnvironmentalEngine(client=FakeHttpClient(routes))
    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 8, 14))

    assert [period.name for period in briefing.weather.periods] == ["Afternoon"]
    # A null probabilityOfPrecipitation reads as 0%, not as a crash or a blank
    assert "<b>Afternoon:</b> Sunny, 91°F, Precip 0%, Wind S 10 mph" in briefing.formatted_html


def test_environmental_engine_reports_unavailable_when_pollen_has_no_today_period():
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(json_data={}),
        "https://wttr.in/77040?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w": FakeResponse(
            text="Houston: +85°F"
        ),
        "https://www.pollen.com/api/forecast/current/pollen/77040": FakeResponse(
            json_data={"ForecastDate": "2026-08-14T00:00:00-04:00", "Location": {"periods": []}}
        ),
        "https://www.pollen.com/api/forecast/outlook/77040": FakeResponse(json_data={"Outlook": "Quiet."}),
    }

    engine = EnvironmentalEngine(client=FakeHttpClient(routes))
    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 8, 14))

    assert briefing.pollen is None
    assert "<b>🤧 Allergy:</b> Data unavailable." in briefing.formatted_html


def test_environmental_engine_escapes_html_and_omits_empty_outlook():
    routes = {
        "https://api.zippopotam.us/us/77040": FakeResponse(json_data={}),
        "https://wttr.in/77040?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w": FakeResponse(
            text="Houston <TX> & Sunny"
        ),
        "https://www.pollen.com/api/forecast/current/pollen/77040": FakeResponse(
            json_data={
                "ForecastDate": "2026-08-14T00:00:00-04:00",
                "Location": {
                    "periods": [{"Type": "Today", "Index": 5.0, "Triggers": [{"Name": "Oak & <Pine>"}]}]
                },
            }
        ),
        "https://www.pollen.com/api/forecast/outlook/77040": FakeResponse(json_data={"Outlook": ""}),
    }

    engine = EnvironmentalEngine(client=FakeHttpClient(routes))
    briefing = engine.generate_briefing(zip_code="77040", target_date=date(2026, 8, 14))

    assert "Houston &lt;TX&gt; &amp; Sunny" in briefing.formatted_html
    assert "Oak &amp; &lt;Pine&gt;" in briefing.formatted_html
    assert briefing.formatted_html.endswith("Oak &amp; &lt;Pine&gt;")
