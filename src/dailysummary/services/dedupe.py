from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dailysummary.formatting.html import html_decode_basic
from dailysummary.models import RSSRecord


_TRACKING_PARAM_RE = re.compile(
    r"^(utm_[^=]*|at_[^=]*|fbclid|gclid|mc_[ce]id|igshid|cmpid|ocid|spm|rss|ref|source|partner|ns_[^=]*)$",
    re.IGNORECASE,
)


def normalize_url_key(url: str) -> str:
    if not url:
        return ""
    split = urlsplit(url.strip())
    scheme = split.scheme.lower()
    netloc = split.netloc.lower()
    path = split.path.rstrip("/")
    query_items = [
        (key, value)
        for key, value in parse_qsl(split.query, keep_blank_values=True)
        if not _TRACKING_PARAM_RE.match(key)
    ]
    query = urlencode(query_items)
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_title_key(title: str) -> str:
    decoded = html_decode_basic(title).lower()
    normalized = re.sub(r"[^a-z0-9]+", " ", decoded).strip()
    return re.sub(r"\s+", " ", normalized)


def filter_summaries_for_kept_indexes(
    summaries: list[str], kept_indexes: list[int], is_sp500: bool = False
) -> list[str]:
    summary_lines = [line for line in summaries if line and not line.lower().startswith("market outlook:")]
    filtered = [summary_lines[index] for index in kept_indexes if index < len(summary_lines)]
    if is_sp500:
        outlook = next((line for line in summaries if line.lower().startswith("market outlook:")), None)
        if outlook:
            filtered.append(outlook)
    return filtered


def apply_global_section_dedupe(
    records_by_section: list[list[RSSRecord]], summaries_by_section: list[list[str]]
) -> tuple[list[list[RSSRecord]], list[list[str]]]:
    dedupe_priority = [1, 0, 2, 3]
    seen_url_keys: set[str] = set()
    seen_title_keys: set[str] = set()

    new_records = [list(section) for section in records_by_section]
    new_summaries = [list(section) for section in summaries_by_section]

    for index in dedupe_priority:
        kept_records: list[RSSRecord] = []
        kept_indexes: list[int] = []
        for item_index, record in enumerate(new_records[index]):
            url_key = normalize_url_key(record.link)
            title_key = normalize_title_key(record.title)
            if (url_key and url_key in seen_url_keys) or (title_key and title_key in seen_title_keys):
                continue
            kept_records.append(record)
            kept_indexes.append(item_index)
            if url_key:
                seen_url_keys.add(url_key)
            if title_key:
                seen_title_keys.add(title_key)
        new_records[index] = kept_records
        new_summaries[index] = filter_summaries_for_kept_indexes(
            new_summaries[index], kept_indexes, is_sp500=index == 3
        )

    return new_records, new_summaries
