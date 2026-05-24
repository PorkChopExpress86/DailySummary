from __future__ import annotations

from typing import Protocol


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


def _precipitation_value(period: dict) -> int:
    precip = period.get("probabilityOfPrecipitation", {}).get("value")
    if precip is None:
        return 0
    return int(precip)


def _clean_detail_sentence(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(text.split()).strip()


def format_weather_period(period: dict) -> str:
    headline = (
        f"<b>{period.get('name')}:</b> {period.get('shortForecast')}, "
        f"{period.get('temperature')}°{period.get('temperatureUnit')}, "
        f"Precip {_precipitation_value(period)}%, "
        f"Wind {period.get('windDirection')} {period.get('windSpeed')}"
    )
    detail = _clean_detail_sentence(period.get("detailedForecast"))
    if detail:
        return f"{headline}\n  {detail}"
    return headline


def format_weather_periods(periods: list[dict], limit: int = 4) -> list[str]:
    output: list[str] = []
    for period in periods[:limit]:
        if not period.get("name") or not period.get("shortForecast"):
            continue
        output.append(format_weather_period(period))
    return output


def fetch_wttr_weather(client: SupportsGet, zip_code: str) -> str:
    response = client.get(
        f"https://wttr.in/{zip_code}?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w"
    )
    return response.text.strip()


def fetch_zip_coordinates(client: SupportsGet, zip_code: str) -> tuple[str, str] | None:
    response = client.get(f"https://api.zippopotam.us/us/{zip_code}")
    data = response.json()
    places = data.get("places") or []
    if not places:
        return None
    first_place = places[0]
    lat = first_place.get("latitude")
    lon = first_place.get("longitude")
    if lat and lon:
        return str(lat), str(lon)
    return None


def fetch_weather_gov_forecast(
    client: SupportsGet,
    zip_code: str,
    user_agent: str = "DailySummary/1.0 (contact: local-script)",
) -> str | None:
    coords = fetch_zip_coordinates(client, zip_code)
    if not coords:
        return None

    lat, lon = coords
    points_response = client.get(
        f"https://api.weather.gov/points/{lat},{lon}", headers={"User-Agent": user_agent}
    )
    points_json = points_response.json()
    forecast_url = points_json.get("properties", {}).get("forecast")
    if not forecast_url:
        return None

    forecast_response = client.get(forecast_url, headers={"User-Agent": user_agent})
    forecast_json = forecast_response.json()

    location = points_json.get("properties", {}).get("relativeLocation", {}).get("properties", {})
    city = location.get("city")
    state = location.get("state")
    location_line = f"📍 {city}, {state}" if city and state else None

    periods = forecast_json.get("properties", {}).get("periods") or []
    forecast_lines = format_weather_periods(periods)
    if not forecast_lines:
        return None

    lines = forecast_lines
    if location_line:
        lines.insert(0, location_line)
    return "\n".join(lines)


def fetch_best_weather_report(
    client: SupportsGet,
    zip_code: str,
    user_agent: str = "DailySummary/1.0 (contact: local-script)",
) -> str:
    forecast = fetch_weather_gov_forecast(client, zip_code, user_agent=user_agent)
    if forecast:
        return forecast
    return fetch_wttr_weather(client, zip_code)
