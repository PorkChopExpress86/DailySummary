from __future__ import annotations

import json

from dailysummary.services.weather import (
    fetch_best_weather_report,
    fetch_weather_gov_forecast,
    format_weather_periods,
)

from helpers import read_fixture


class FakeResponse:
    def __init__(self, *, text: str | None = None, json_data: dict | None = None):
        self.text = text or ""
        self._json_data = json_data

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON payload configured")
        return self._json_data


class FakeClient:
    def __init__(self, routes: dict[str, FakeResponse]):
        self.routes = routes

    def get(self, url: str, *, headers=None):
        response = self.routes.get(url)
        if response is None:
            raise KeyError(f"Unexpected URL {url}")
        return response


def test_fetch_weather_gov_forecast_uses_zip_77040(fixtures_dir):
    client = FakeClient(
        {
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
    )

    output = fetch_weather_gov_forecast(client, "77040")

    assert "📍 Jersey Village, TX" in output
    assert "<b>Today:</b> Chance Showers And Thunderstorms then Mostly Sunny, 88°F, Precip 40%, Wind SE 5 to 10 mph" in output
    assert "Heat index values as high as 96." in output
    assert "<b>Tonight:</b> Partly Cloudy, 74°F, Precip 10%, Wind SE 5 mph" in output
    assert "<b>Monday:</b> Mostly Sunny then Slight Chance Showers And Thunderstorms, 90°F, Precip 20%, Wind S 5 to 10 mph" in output
    assert "<b>Monday Night:</b> Partly Cloudy, 75°F, Precip 0%, Wind S 5 mph" in output


def test_format_weather_periods_skips_invalid_periods_and_handles_missing_details():
    periods = [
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

    output = format_weather_periods(periods)

    assert output == ["<b>Afternoon:</b> Sunny, 91°F, Precip 0%, Wind S 10 mph"]


def test_fetch_best_weather_report_falls_back_to_wttr_when_geocoding_fails():
    client = FakeClient(
        {
            "https://api.zippopotam.us/us/99999": FakeResponse(json_data={"places": []}),
            "https://wttr.in/99999?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w": FakeResponse(
                text="Houston: Sunny +75°F\nFeels like: +77°F\nWind: ↘ 5mph\n"
            ),
        }
    )

    output = fetch_best_weather_report(client, "99999")

    assert "Houston: Sunny +75°F" in output
