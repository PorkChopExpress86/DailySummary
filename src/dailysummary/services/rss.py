from __future__ import annotations

import re
from typing import Iterable
from xml.etree import ElementTree as ET

from dailysummary.formatting.html import html_decode_basic
from dailysummary.models import RSSRecord


_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str) -> str:
    return _TAG_RE.sub("", text).strip()


def parse_rss_items(xml_text: str, limit: int = 10) -> list[RSSRecord]:
    if not xml_text.strip():
        return []

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    records: list[RSSRecord] = []
    for item in root.findall("./channel/item")[:limit]:
        title = html_decode_basic((item.findtext("title") or "").strip())
        link = html_decode_basic((item.findtext("link") or "").strip())
        description = html_decode_basic(_strip_html(item.findtext("description") or ""))
        records.append(RSSRecord(title=title, link=link, description=description))
    return records


def fetch_rss_data_from_text(xml_text: str, limit: int = 10) -> str:
    lines = []
    for record in parse_rss_items(xml_text, limit=limit):
        lines.append(
            f"TITLE: {record.title} | LINK: {record.link} | DESC: {record.description}"
        )
    return "\n".join(lines)


def combine_round_robin(record_groups: Iterable[list[RSSRecord]], limit: int) -> list[RSSRecord]:
    groups = [list(group) for group in record_groups]
    positions = [0 for _ in groups]
    seen_links: set[str] = set()
    emitted: list[RSSRecord] = []

    while len(emitted) < limit:
        progress = False
        for group_index, group in enumerate(groups):
            if positions[group_index] >= len(group):
                continue
            record = group[positions[group_index]]
            positions[group_index] += 1
            if record.link in seen_links:
                continue
            seen_links.add(record.link)
            emitted.append(record)
            progress = True
            if len(emitted) >= limit:
                break
        if not progress:
            break
    return emitted
