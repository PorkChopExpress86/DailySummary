from __future__ import annotations

import re
from typing import Protocol


class SupportsGet(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None): ...


_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.DOTALL | re.IGNORECASE)
_DESCRIPTION_RE = re.compile(r"<description>(.*?)</description>", re.DOTALL | re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_ENTITY_RE = re.compile(r"&[^;]+;")
_CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)


def _clean_feed_text(text: str) -> str:
    match = _CDATA_RE.search(text)
    if match:
        text = match.group(1)
    text = _TAG_RE.sub("", text)
    text = _ENTITY_RE.sub("", text)
    return text.strip()


def parse_pollen_feed(feed_xml: str) -> tuple[str, str]:
    titles = _TITLE_RE.findall(feed_xml)
    descriptions = _DESCRIPTION_RE.findall(feed_xml)
    pollen_raw = _clean_feed_text(titles[1]) if len(titles) > 1 else ""
    allergens_text = _clean_feed_text(descriptions[1]) if len(descriptions) > 1 else ""
    sentence_parts = [part.strip() for part in allergens_text.split(".") if part.strip()]
    allergens_raw = ". ".join(sentence_parts[:2])
    return pollen_raw, allergens_raw


def fetch_pollen_data(client: SupportsGet, url: str) -> tuple[str, str]:
    response = client.get(url)
    return parse_pollen_feed(response.text)
