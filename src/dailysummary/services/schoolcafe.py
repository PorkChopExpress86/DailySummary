from __future__ import annotations

from datetime import date
from typing import Protocol

from dailysummary.formatting.html import escape_html_text


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


def schoolcafe_url(config, target_date: date) -> str:
    api_date = target_date.strftime("%Y-%m-%d")
    return (
        "https://webapis.schoolcafe.com/api/CalendarView/GetWeeklyMenuitems"
        f"?SchoolId={config.school_cafe_id}"
        f"&ServingDate={api_date}"
        f"&ServingLine={config.school_serving_line}"
        f"&MealType={config.school_meal_type}"
    )


def format_schoolcafe_menu(menu_json: dict, target_date: date) -> str | None:
    key = f"{target_date.month}/{target_date.day}/{target_date.year}"
    if key not in menu_json:
        return None
    entries = menu_json[key]
    if not entries:
        return None
    lines = []
    for item in entries:
        description = item.get("MenuItemDescription", "").strip().lower().title()
        if description:
            lines.append(f"- {description}")
    content = "\n".join(lines).strip()
    if not content or "not published" in content.lower():
        return None
    return escape_html_text(content)


def fetch_schoolcafe_menu(client: SupportsGet, config, target_date: date) -> str | None:
    response = client.get(schoolcafe_url(config, target_date), headers={"Accept": "application/json"})
    menu_json = response.json()
    return format_schoolcafe_menu(menu_json, target_date)
