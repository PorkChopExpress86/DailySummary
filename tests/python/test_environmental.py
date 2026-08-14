from __future__ import annotations

from datetime import date

from dailysummary.services.environmental import EnvironmentalEngine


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
