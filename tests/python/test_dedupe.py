from __future__ import annotations

from dailysummary.models import RSSRecord
from dailysummary.services.dedupe import apply_global_section_dedupe, normalize_url_key, title_keys_are_similar


def test_normalize_url_key_strips_tracking_params():
    key = normalize_url_key(
        "https://Example.com/news/story/?utm_source=rss&at_medium=RSS&id=123#fragment"
    )

    assert key == "https://example.com/news/story?id=123"


def test_apply_global_section_dedupe_respects_priority():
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
    new_records = apply_global_section_dedupe(records)

    # Default priority is Global → US → Market → S&P, so the earlier section keeps the story
    assert [record.title for record in new_records[1]] == ["Shared Story", "Global Unique"]
    assert [record.title for record in new_records[0]] == ["US Unique"]
    # Market sees the syndicated headline first; S&P loses its title-duplicate
    assert [record.title for record in new_records[2]] == ["Same Headline Syndicated", "Market Unique"]
    assert [record.title for record in new_records[3]] == ["SP Unique"]


def test_title_keys_are_similar_for_syndicated_headline_variants():
    assert title_keys_are_similar(
        "trump says iran deal is near but questions remain",
        "trump says iran deal near but many questions remain",
    )


def test_title_keys_are_similar_for_same_topic_hard_news_cluster():
    assert title_keys_are_similar(
        "bystander wounded in white house shooting is in stable condition",
        "what to know about the white house shooting on memorial day weekend",
    )


def test_apply_global_section_dedupe_removes_similar_titles_with_different_urls():
    records = [
        [RSSRecord("Trump says Iran deal near but many questions remain", "https://us.example.com/iran", "US desc")],
        [RSSRecord("Trump says Iran deal is near but questions remain", "https://global.example.com/iran", "Global desc")],
        [],
        [],
    ]
    new_records = apply_global_section_dedupe(records)

    assert new_records[1][0].title == "Trump says Iran deal is near but questions remain"
    assert new_records[0] == []


def test_title_keys_are_similar_for_same_story_without_hardcoded_keywords():
    assert title_keys_are_similar(
        "supreme court tackles its latest gun controversy in test of ar 15 style weapon bans",
        "supreme court to consider constitutionality of bans on ar 15 style rifles",
    )
    assert title_keys_are_similar(
        "nasdaq futures fall as nvidia sinks 8 after hours on report board may oust huang",
        "nvidia stock falls 7 as investors await jensen huang s fate",
    )


def test_title_keys_do_not_match_distinct_stories_sharing_only_acronym_or_entity():
    assert not title_keys_are_similar(
        "will stocks go up in december what history shows for the dow s p 500 and nasdaq",
        "s p 500 bear market ai defeats inflation a fund manager s most outrageous 2027 predictions",
    )
    assert not title_keys_are_similar(
        "trump family s ties to nvidia draw questions and criticism",
        "challenge to trump s r n c pick tests his hold on the g o p",
    )
