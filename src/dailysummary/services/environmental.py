from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from time import time
from typing import Callable, Protocol

from dailysummary.formatting.html import escape_html_text
from dailysummary.models import (
    EnvironmentalBriefing,
    ForecastPeriod,
    PollenForecast,
    WeatherForecast,
)


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


def _pollen_index_label(index: float) -> str:
    if index <= 2.4:
        return "Low"
    if index <= 4.8:
        return "Low-Medium"
    if index <= 7.2:
        return "Medium"
    if index <= 9.6:
        return "High-Medium"
    return "High"


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).date()
    except ValueError:
        return None


@dataclass(slots=True)
class EnvironmentalEngine:
    """Deep module orchestrating weather forecasting and allergen reporting.

    Encapsulates geocoding, NWS grid points traversal, wttr.in failover,
    IQVIA pollen API ingestion, staleness checking, and Telegram HTML rendering
    behind a single high-leverage method.
    """

    client: SupportsGet
    user_agent: str = "DailySummary/1.0 (contact: local-script)"
    stale_after_days: int = 2
    period_limit: int = 3
    time_fn: Callable[[], float] = time

    def _fetch_wttr_weather(self, zip_code: str) -> str:
        try:
            response = self.client.get(
                f"https://wttr.in/{zip_code}?format=%25l:+%25C+%25t\nFeels+like:+%25f\nWind:+%25w"
            )
            return response.text.strip()
        except Exception:
            return "Weather information currently unavailable."

    def _fetch_weather(self, zip_code: str) -> WeatherForecast:
        # Step 1: Geocoding via Zippopotam
        try:
            zip_resp = self.client.get(f"https://api.zippopotam.us/us/{zip_code}")
            places = (zip_resp.json() or {}).get("places") or []
            if not places:
                raw = self._fetch_wttr_weather(zip_code)
                return WeatherForecast(location_name=None, periods=(), source="wttr", raw_fallback_text=raw)
            first_place = places[0]
            lat = first_place.get("latitude")
            lon = first_place.get("longitude")
            if not lat or not lon:
                raw = self._fetch_wttr_weather(zip_code)
                return WeatherForecast(location_name=None, periods=(), source="wttr", raw_fallback_text=raw)

            # Step 2: NWS Points API
            headers = {"User-Agent": self.user_agent}
            points_resp = self.client.get(f"https://api.weather.gov/points/{lat},{lon}", headers=headers)
            points_json = points_resp.json() or {}
            forecast_url = points_json.get("properties", {}).get("forecast")
            if not forecast_url:
                raw = self._fetch_wttr_weather(zip_code)
                return WeatherForecast(location_name=None, periods=(), source="wttr", raw_fallback_text=raw)

            location = points_json.get("properties", {}).get("relativeLocation", {}).get("properties", {})
            city = location.get("city")
            state = location.get("state")
            location_name = f"{city}, {state}" if city and state else None

            # Step 3: NWS Forecast Grid
            forecast_resp = self.client.get(forecast_url, headers=headers)
            forecast_json = forecast_resp.json() or {}
            raw_periods = forecast_json.get("properties", {}).get("periods") or []

            periods: list[ForecastPeriod] = []
            for p in raw_periods[: self.period_limit]:
                name = p.get("name")
                short_fc = p.get("shortForecast")
                if not name or not short_fc:
                    continue
                precip_val = p.get("probabilityOfPrecipitation", {}).get("value")
                precip = int(precip_val) if precip_val is not None else 0
                periods.append(
                    ForecastPeriod(
                        name=str(name),
                        temperature=int(p.get("temperature", 0)),
                        temperature_unit=str(p.get("temperatureUnit", "F")),
                        short_forecast=str(short_fc),
                        precipitation_probability=precip,
                        wind_direction=str(p.get("windDirection", "")),
                        wind_speed=str(p.get("windSpeed", "")),
                    )
                )

            if not periods:
                raw = self._fetch_wttr_weather(zip_code)
                return WeatherForecast(location_name=location_name, periods=(), source="wttr", raw_fallback_text=raw)

            return WeatherForecast(
                location_name=location_name,
                periods=tuple(periods),
                source="nws",
            )
        except Exception:
            raw = self._fetch_wttr_weather(zip_code)
            return WeatherForecast(location_name=None, periods=(), source="wttr", raw_fallback_text=raw)

    def _fetch_pollen(self, zip_code: str, target_date: date) -> PollenForecast | None:
        headers = {
            "Referer": "https://www.pollen.com/",
            "User-Agent": "Mozilla/5.0 (compatible; DailySummaryBot/1.0)",
        }
        try:
            cur_resp = self.client.get(
                f"https://www.pollen.com/api/forecast/current/pollen/{zip_code}", headers=headers
            )
            out_resp = self.client.get(
                f"https://www.pollen.com/api/forecast/outlook/{zip_code}", headers=headers
            )
            cur_json = cur_resp.json() or {}
            out_json = out_resp.json() or {}

            periods = cur_json.get("Location", {}).get("periods", [])
            today = next((p for p in periods if p.get("Type") == "Today"), None)
            if today is None or "Index" not in today:
                return None

            index = float(today["Index"])
            triggers = tuple(t["Name"] for t in today.get("Triggers", []) if "Name" in t)
            outlook = (out_json or {}).get("Outlook", "").strip().rstrip(".")
            forecast_date = _parse_iso_date(cur_json.get("ForecastDate"))
            is_stale = False
            if forecast_date and (target_date - forecast_date).days > self.stale_after_days:
                is_stale = True

            return PollenForecast(
                index=index,
                category=_pollen_index_label(index),
                triggers=triggers,
                outlook=outlook,
                forecast_date=forecast_date,
                is_stale=is_stale,
            )
        except Exception:
            return None

    def _format_briefing_html(self, weather: WeatherForecast, pollen: PollenForecast | None) -> str:
        lines: list[str] = []

        # Weather Section
        if weather.location_name:
            lines.append(f"📍 {escape_html_text(weather.location_name)}")

        if weather.has_periods:
            for p in weather.periods:
                wind_part = f"Wind {p.wind_direction} {p.wind_speed}".strip()
                lines.append(
                    f"<b>{escape_html_text(p.name)}:</b> {escape_html_text(p.short_forecast)}, "
                    f"{p.temperature}°{escape_html_text(p.temperature_unit)}, "
                    f"Precip {p.precipitation_probability}%, "
                    f"{escape_html_text(wind_part)}"
                )
        elif weather.raw_fallback_text:
            lines.append(weather.raw_fallback_text)

        # Allergy Section
        lines.append("")
        if pollen is not None:
            triggers_str = f" — {', '.join(pollen.triggers)}" if pollen.triggers else ""
            pollen_raw = f"{pollen.category} ({pollen.index:.1f}){triggers_str}"
            if pollen.is_stale and pollen.forecast_date:
                stale_str = pollen.forecast_date.strftime("%b %d")
                pollen_raw = f"⚠️ No newer report since {stale_str} — {pollen_raw}"
            allergens_raw = pollen.outlook
            lines.append(f"<b>🤧 Allergy:</b> {pollen_raw}\n{allergens_raw}.")
        else:
            lines.append("<b>🤧 Allergy:</b> Data unavailable.")

        return "\n".join(lines).strip()

    def generate_briefing(self, zip_code: str, target_date: date) -> EnvironmentalBriefing:
        """Fetch weather and pollen forecasts concurrently and format the briefing."""
        start = self.time_fn()

        with ThreadPoolExecutor(max_workers=2) as executor:
            weather_future = executor.submit(self._fetch_weather, zip_code)
            pollen_future = executor.submit(self._fetch_pollen, zip_code, target_date)

            weather = weather_future.result()
            pollen = pollen_future.result()

        duration = int(self.time_fn() - start)
        formatted_html = self._format_briefing_html(weather, pollen)
        title = f"☀️ Weather & Allergy - {zip_code}"

        return EnvironmentalBriefing(
            title=title,
            formatted_html=formatted_html,
            weather=weather,
            pollen=pollen,
            duration_seconds=duration,
        )
