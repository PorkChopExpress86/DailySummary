from __future__ import annotations

from dailysummary.models import RSSRecord
from dailysummary.services.dedupe import apply_global_section_dedupe, normalize_url_key


def test_normalize_url_key_strips_tracking_params():
    key = normalize_url_key(
        "https://Example.com/news/story/?utm_source=rss&at_medium=RSS&id=123#fragment"
    )

    assert key == "https://example.com/news/story?id=123"


def test_apply_global_section_dedupe_respects_priority_and_preserves_outlook():
    records = [
        [
            RSSRecord("Shared Story", "https://example.com/same-story?utm_source=rss", "US duplicate desc"),
            RSSRecord("US Unique", "https://example.com/us-unique", "US unique desc"),
        ],
        [
            RSSRecord("Shared Story", "https://example.com/same-story?at_medium=RSS", "Global duplicate desc"),
            RSSRecord("Global Unique", "https://example.com/global-unique", "Global unique desc"),
        ],
        [
            RSSRecord("Same Headline Syndicated", "https://market.example.com/story-1", "Market dup-by-title desc"),
            RSSRecord("Market Unique", "https://market.example.com/unique", "Market unique desc"),
        ],
        [
            RSSRecord("Same Headline Syndicated", "https://another.example.com/story-1", "SP dup-by-title desc"),
            RSSRecord("SP Unique", "https://sp.example.com/unique", "SP unique desc"),
        ],
    ]
    summaries = [
        ["US duplicate summary", "US unique summary"],
        ["Global duplicate summary", "Global unique summary"],
        ["Market duplicate-by-title summary", "Market unique summary"],
        ["SP duplicate-by-title summary", "SP unique summary", "Market Outlook: Stay selective."],
    ]

    new_records, new_summaries = apply_global_section_dedupe(records, summaries)

    assert [record.title for record in new_records[0]] == ["US Unique"]
    assert [record.title for record in new_records[1]] == ["Shared Story", "Global Unique"]
    assert [record.title for record in new_records[3]] == ["SP Unique"]
    assert new_summaries[0] == ["US unique summary"]
    assert "SP duplicate-by-title summary" not in new_summaries[3]
    assert "SP unique summary" in new_summaries[3]
    assert "Market Outlook: Stay selective." in new_summaries[3]
