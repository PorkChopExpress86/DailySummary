from __future__ import annotations

import re
from typing import Protocol


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


_ITEM_RE = re.compile(r"<item>(.*?)</item>", re.DOTALL | re.IGNORECASE)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.DOTALL | re.IGNORECASE)
_DESCRIPTION_RE = re.compile(r"<description>(.*?)</description>", re.DOTALL | re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_ENTITY_RE = re.compile(r"&[^;]+;")
_CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)
_REPORT_TITLE_RE = re.compile(r"pollen\s*:\s*\w+", re.IGNORECASE)


def _clean_feed_text(text: str) -> str:
    match = _CDATA_RE.search(text)
    if match:
        text = match.group(1)
    text = _TAG_RE.sub("", text)
    text = _ENTITY_RE.sub("", text)
    return text.strip()


def _item_title(item_xml: str) -> str:
    match = _TITLE_RE.search(item_xml)
    return _clean_feed_text(match.group(1)) if match else ""


def parse_pollen_feed(feed_xml: str) -> tuple[str, str]:
    # Only look inside <item> blocks -- the feed's <image> block repeats the
    # channel <title>, which would otherwise be mistaken for the first item.
    items = _ITEM_RE.findall(feed_xml)
    if not items:
        return "", ""

    # Prefer the first item that actually looks like a pollen report (e.g. skip
    # one-off site announcements the feed sometimes publishes ahead of a report).
    report_item = next((item for item in items if _REPORT_TITLE_RE.search(_item_title(item))), items[0])

    pollen_raw = _item_title(report_item)
    description_match = _DESCRIPTION_RE.search(report_item)
    allergens_text = _clean_feed_text(description_match.group(1)) if description_match else ""
    sentence_parts = [part.strip() for part in allergens_text.split(".") if part.strip()]
    allergens_raw = ". ".join(sentence_parts[:2])
    return pollen_raw, allergens_raw


def fetch_pollen_data(client: SupportsGet, url: str) -> tuple[str, str]:
    response = client.get(url)
    return parse_pollen_feed(response.text)
