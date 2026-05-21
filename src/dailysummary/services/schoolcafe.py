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


def _title_case_menu_text(text: str) -> str:
    return text.strip().lower().title()


def _format_menu_items(items: list[dict]) -> list[str]:
    lines: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        description = _title_case_menu_text(str(item.get("MenuItemDescription", "")))
        if description:
            lines.append(f"- {description}")
    return lines


def format_schoolcafe_menu(menu_json: dict, target_date: date) -> str | None:
    key = f"{target_date.month}/{target_date.day}/{target_date.year}"
    if key not in menu_json:
        return None
    entries = menu_json[key]
    if not entries:
        return None

    lines: list[str] = []
    if isinstance(entries, list):
        lines.extend(_format_menu_items(entries))
    elif isinstance(entries, dict):
        for section_name, section_items in entries.items():
            if not isinstance(section_items, list):
                continue
            section_lines = _format_menu_items(section_items)
            if not section_lines:
                continue
            lines.append(f"<b>{escape_html_text(_title_case_menu_text(str(section_name)))}</b>:")
            lines.extend(escape_html_text(line) for line in section_lines)
            lines.append("")
    else:
        return None

    content = "\n".join(lines).strip()
    if not content or "not published" in content.lower():
        return None
    if "<b>" in content:
        return content
    return escape_html_text(content)


def fetch_schoolcafe_menu(client: SupportsGet, config, target_date: date) -> str | None:
    response = client.get(schoolcafe_url(config, target_date), headers={"Accept": "application/json"})
    menu_json = response.json()
    return format_schoolcafe_menu(menu_json, target_date)
