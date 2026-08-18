from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dailysummary.formatting.html import html_decode_basic
from dailysummary.models import RSSRecord


_TRACKING_PARAM_RE = re.compile(
    r"^(utm_[^=]*|at_[^=]*|fbclid|gclid|mc_[ce]id|igshid|cmpid|ocid|spm|rss|ref|source|partner|ns_[^=]*)$",
    re.IGNORECASE,
)

_TITLE_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "but",
    "by",
    "for",
    "from",
    "has",
    "have",
    "how",
    "in",
    "into",
    "is",
    "it",
    "its",
    "near",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "what",
    "when",
    "where",
    "who",
    "why",
    "will",
    "with",
}

_IMPACT_TOPIC_TERMS = {
    "attack",
    "bombing",
    "ceasefire",
    "dead",
    "deal",
    "ebola",
    "election",
    "fed",
    "hormuz",
    "inflation",
    "iran",
    "killed",
    "market",
    "measles",
    "oil",
    "outbreak",
    "rates",
    "recession",
    "russia",
    "shooting",
    "stocks",
    "tariff",
    "ukraine",
    "war",
}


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


def title_keys_are_similar(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True

    left_tokens = set(left.split())
    right_tokens = set(right.split())
    smaller_size = min(len(left_tokens), len(right_tokens))
    if smaller_size < 4:
        return False

    overlap_ratio = len(left_tokens & right_tokens) / smaller_size
    if overlap_ratio >= 0.86:
        return True

    left_topic_tokens = left_tokens - _TITLE_STOPWORDS
    right_topic_tokens = right_tokens - _TITLE_STOPWORDS
    topic_overlap = left_topic_tokens & right_topic_tokens
    return len(topic_overlap) >= 3 and bool(topic_overlap & _IMPACT_TOPIC_TERMS)


def apply_global_section_dedupe(
    records_by_section: list[list[RSSRecord]],
    priority: list[int] | None = None,
) -> list[list[RSSRecord]]:
    """Drop stories already kept by a higher-priority section, by URL key or similar title.

    Runs before summarization, so it sees candidates only — sections keep their own
    ordering, and each section's survivors are returned in their original order.
    """
    section_count = len(records_by_section)
    if priority is not None:
        dedupe_priority = [idx for idx in priority if 0 <= idx < section_count]
    else:
        # Default priority: Global (1), US (0), Market (2), HackerNews/others (3..N-1), S&P 500 (last)
        base_priority = [1, 0, 2, 3]
        dedupe_priority = [idx for idx in base_priority if idx < section_count] + [
            idx for idx in range(section_count) if idx not in set(base_priority)
        ]

    seen_url_keys: set[str] = set()
    seen_title_keys: set[str] = set()

    new_records = [list(section) for section in records_by_section]

    for index in dedupe_priority:
        kept_records: list[RSSRecord] = []
        for record in new_records[index]:
            url_key = normalize_url_key(record.link)
            title_key = normalize_title_key(record.title)
            duplicate_title = title_key and any(
                title_keys_are_similar(title_key, seen_title_key) for seen_title_key in seen_title_keys
            )
            if (url_key and url_key in seen_url_keys) or duplicate_title:
                continue
            kept_records.append(record)
            if url_key:
                seen_url_keys.add(url_key)
            if title_key:
                seen_title_keys.add(title_key)
        new_records[index] = kept_records

    return new_records
