from __future__ import annotations

from datetime import date, datetime
from typing import Protocol


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


# Unofficial but publicly-used IQVIA endpoints that back pollen.com's own widgets.
# No API key, but they 404/redirect without a same-site-looking Referer.
_CURRENT_URL = "https://www.pollen.com/api/forecast/current/pollen"
_OUTLOOK_URL = "https://www.pollen.com/api/forecast/outlook"
_HEADERS = {"Referer": "https://www.pollen.com/", "User-Agent": "Mozilla/5.0 (compatible; DailySummaryBot/1.0)"}

# Refreshed daily, but guard against the same silent-staleness failure mode
# that hit the old houstonpollen.com RSS feed.
_STALE_AFTER_DAYS = 2


def _index_label(index: float) -> str:
    if index <= 2.4:
        return "Low"
    if index <= 4.8:
        return "Low-Medium"
    if index <= 7.2:
        return "Medium"
    if index <= 9.6:
        return "High-Medium"
    return "High"


def _forecast_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).date()
    except ValueError:
        return None


def parse_pollen_response(current_json: dict, outlook_json: dict, target_date: date) -> tuple[str, str]:
    periods = current_json.get("Location", {}).get("periods", [])
    today = next((period for period in periods if period.get("Type") == "Today"), None)
    if today is None or "Index" not in today:
        return "", ""

    index = today["Index"]
    triggers = ", ".join(trigger["Name"] for trigger in today.get("Triggers", []))
    pollen_raw = f"{_index_label(index)} ({index:.1f})"
    if triggers:
        pollen_raw += f" — {triggers}"

    forecast_date = _forecast_date(current_json.get("ForecastDate"))
    if forecast_date and (target_date - forecast_date).days > _STALE_AFTER_DAYS:
        pollen_raw = f"⚠️ No newer report since {forecast_date.strftime('%b %d')} — {pollen_raw}"

    # format_weather_section appends a trailing period of its own.
    allergens_raw = (outlook_json or {}).get("Outlook", "").strip().rstrip(".")
    return pollen_raw, allergens_raw


def fetch_pollen_data(client: SupportsGet, zip_code: str, target_date: date) -> tuple[str, str]:
    current_json = client.get(f"{_CURRENT_URL}/{zip_code}", headers=_HEADERS).json()
    outlook_json = client.get(f"{_OUTLOOK_URL}/{zip_code}", headers=_HEADERS).json()
    return parse_pollen_response(current_json, outlook_json, target_date)
