from __future__ import annotations

import json
from datetime import date

from dailysummary.services.schoolcafe import format_schoolcafe_menu
from dailysummary.services.telegram import build_telegram_message

from helpers import read_fixture


def test_format_schoolcafe_menu_uses_api_date_key(fixtures_dir):
    menu_json = json.loads(read_fixture(fixtures_dir, "schoolcafe_menu.json"))

    output = format_schoolcafe_menu(menu_json, date(2026, 4, 26))

    assert output == "- Chicken Nuggets\n- Mashed Potatoes"


def test_format_schoolcafe_menu_supports_sectioned_api_shape():
    menu_json = {
        "4/27/2026": {
            "featured entrees": [
                {"MenuItemDescription": "CHICKEN SANDWICH"},
                {"MenuItemDescription": "TOMATO SOUP"},
            ],
            "sides": [
                {"MenuItemDescription": "BABY CARROTS"},
            ],
        }
    }

    output = format_schoolcafe_menu(menu_json, date(2026, 4, 27))

    assert output == (
        "<b>Featured Entrees</b>:\n"
        "- Chicken Sandwich\n"
        "- Tomato Soup\n\n"
        "<b>Sides</b>:\n"
        "- Baby Carrots"
    )


def test_build_telegram_message_formats_html_header():
    assert build_telegram_message("Header", "Body") == "<b>Header</b>\n\nBody"
