from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import re
from typing import Iterable
from xml.etree import ElementTree as ET

from dailysummary.formatting.html import html_decode_basic
from dailysummary.models import RSSRecord
from dailysummary.services.dedupe import normalize_title_key, normalize_url_key, title_keys_are_similar


_TAG_RE = re.compile(r"<[^>]+>")

_IMPACT_KEYWORDS: tuple[tuple[str, int], ...] = (
    ("suicide bomber", 34),
    ("supreme court", 30),
    ("federal reserve", 30),
    ("peace deal", 28),
    ("ceasefire", 28),
    ("ebola", 28),
    ("measles", 26),
    ("outbreak", 24),
    ("inflation", 24),
    ("recession", 24),
    ("hormuz", 22),
    ("ukraine", 22),
    ("russia", 20),
    ("iran", 20),
    ("war", 20),
    ("attack", 20),
    ("shooting", 20),
    ("killed", 20),
    ("dead", 18),
    ("tariff", 18),
    ("oil", 18),
    ("rates", 18),
    ("election", 18),
    ("congress", 16),
    ("white house", 16),
    ("china", 16),
    ("earnings", 16),
    ("nvidia", 14),
    ("market", 12),
    ("stocks", 12),
    ("s&p", 12),
    ("nasdaq", 12),
    ("dow", 12),
    ("ai", 8),
)

_MARKET_KEYWORDS: tuple[tuple[str, int], ...] = (
    ("federal reserve", 18),
    ("inflation", 18),
    ("earnings", 18),
    ("rates", 16),
    ("stocks", 16),
    ("s&p", 16),
    ("nasdaq", 14),
    ("dow", 14),
    ("oil", 14),
    ("tariff", 12),
    ("consumer sentiment", 12),
    ("recession", 12),
)

_SOFT_NEWS_TERMS: tuple[str, ...] = (
    "box office",
    "crossword",
    "celebrity",
    "movie",
    "film",
    "recipe",
    "travel tips",
)


@dataclass(slots=True, frozen=True)
class _Candidate:
    record: RSSRecord
    source_index: int
    position: int
    score: int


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


def _keyword_score(title: str, description: str, section: str) -> int:
    title_lower = title.lower()
    description_lower = description.lower()
    score = 0

    for phrase, weight in _IMPACT_KEYWORDS:
        if phrase in title_lower:
            score += weight
        elif phrase in description_lower:
            score += max(1, weight // 2)

    if section in {"market", "sp500"}:
        for phrase, weight in _MARKET_KEYWORDS:
            if phrase in title_lower:
                score += weight
            elif phrase in description_lower:
                score += max(1, weight // 2)

    for phrase in _SOFT_NEWS_TERMS:
        if phrase in title_lower:
            score -= 14
        elif phrase in description_lower:
            score -= 7

    return score


def score_rss_record(
    record: RSSRecord,
    *,
    source_index: int = 0,
    position: int = 0,
    repetition_count: int = 1,
    section: str = "general",
) -> int:
    recency_score = max(0, 90 - (position * 7))
    source_score = max(0, 12 - (source_index * 2))
    repetition_score = min(18, max(0, repetition_count - 1) * 9)
    return recency_score + source_score + repetition_score + _keyword_score(
        record.title, record.description, section
    )


def _story_key(record: RSSRecord) -> str:
    url_key = normalize_url_key(record.link)
    title_key = normalize_title_key(record.title)
    return url_key or title_key or f"{record.title}\n{record.link}"


def _find_similar_title_key(title_key: str, seen_title_keys: list[str]) -> str | None:
    for seen_title_key in seen_title_keys:
        if title_keys_are_similar(title_key, seen_title_key):
            return seen_title_key
    return None


def select_impactful_records(
    record_groups: Iterable[list[RSSRecord]],
    limit: int,
    *,
    section: str = "general",
    diversity_limit: int | None = None,
    exclude_urls: frozenset[str] = frozenset(),
) -> list[RSSRecord]:
    if limit <= 0:
        return []

    groups = [list(group) for group in record_groups]
    raw_candidates: list[tuple[RSSRecord, int, int]] = []
    title_counts: Counter[str] = Counter()
    url_counts: Counter[str] = Counter()

    for source_index, group in enumerate(groups):
        for position, record in enumerate(group):
            if exclude_urls and normalize_url_key(record.link) in exclude_urls:
                continue
            raw_candidates.append((record, source_index, position))
            title_key = normalize_title_key(record.title)
            url_key = normalize_url_key(record.link)
            if title_key:
                title_counts[title_key] += 1
            if url_key:
                url_counts[url_key] += 1

    best_by_key: dict[str, _Candidate] = {}
    canonical_title_by_key: dict[str, str] = {}
    seen_title_keys: list[str] = []
    for record, source_index, position in raw_candidates:
        title_key = normalize_title_key(record.title)
        similar_title_key = _find_similar_title_key(title_key, seen_title_keys) if title_key else None
        if title_key and similar_title_key is None:
            seen_title_keys.append(title_key)

        url_key = normalize_url_key(record.link)
        key = similar_title_key or title_key or url_key or _story_key(record)
        canonical_title_by_key.setdefault(key, similar_title_key or title_key)
        repetition_count = max(
            title_counts.get(canonical_title_by_key[key], 1),
            url_counts.get(url_key, 1) if url_key else 1,
        )
        candidate = _Candidate(
            record=record,
            source_index=source_index,
            position=position,
            score=score_rss_record(
                record,
                source_index=source_index,
                position=position,
                repetition_count=repetition_count,
                section=section,
            ),
        )
        existing = best_by_key.get(key)
        if existing is None or (candidate.score, -candidate.position) > (existing.score, -existing.position):
            best_by_key[key] = candidate

    candidates = sorted(
        best_by_key.values(),
        key=lambda item: (item.score, -item.position, -item.source_index, item.record.title),
        reverse=True,
    )
    if not candidates:
        return []

    selected: list[_Candidate] = []
    selected_keys: set[str] = set()
    source_counts: Counter[int] = Counter()
    source_count = max(1, len(groups))
    diversity_window = diversity_limit or limit
    soft_source_cap = max(1, math.ceil(diversity_window / source_count))

    for candidate in candidates:
        key = _story_key(candidate.record)
        if key in selected_keys or source_counts[candidate.source_index] >= soft_source_cap:
            continue
        selected.append(candidate)
        selected_keys.add(key)
        source_counts[candidate.source_index] += 1
        if len(selected) >= limit:
            return [item.record for item in selected]

    for candidate in candidates:
        key = _story_key(candidate.record)
        if key in selected_keys:
            continue
        selected.append(candidate)
        selected_keys.add(key)
        if len(selected) >= limit:
            break

    return [item.record for item in selected]
