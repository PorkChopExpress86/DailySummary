from __future__ import annotations

from dailysummary.models import RSSRecord
from dailysummary.services.rss import (
    parse_rss_items,
    select_impactful_records,
)

from helpers import read_fixture


def test_parse_rss_items_parses_titles_links_and_strips_html_descriptions(fixtures_dir):
    xml_text = read_fixture(fixtures_dir, "rss_feed.xml")

    records = parse_rss_items(xml_text)

    assert len(records) >= 1
    assert records[0].title == "Test News Title 1"
    assert records[0].link == "https://example.com/test1"
    assert records[0].description == "This is a test description with HTML tags."


def test_parse_rss_items_preserves_cnbc_title_link_pairing(fixtures_dir):
    xml_text = read_fixture(fixtures_dir, "cnbc_feed.xml")

    records = parse_rss_items(xml_text, limit=2)

    assert records[0].title == "Trump says Iran will be bombed if they do not agree to a peace deal"
    assert records[0].link == "https://www.cnbc.com/2026/05/06/iran-story.html"
    assert records[1].title == "Nvidia and Corning strike major optical fiber deal for AI"
    assert records[1].link == "https://www.cnbc.com/2026/05/06/nvidia-story.html"


def test_parse_rss_items_returns_empty_for_empty_or_invalid_xml():
    assert parse_rss_items("") == []
    assert parse_rss_items("not xml at all") == []


def test_select_impactful_records_prefers_major_lower_position_story():
    records = [
        RSSRecord("Local bakery unveils cupcake menu", "https://example.com/cupcake", "A lighter feature."),
        RSSRecord(
            "Congress debates inflation bill as markets tumble",
            "https://example.com/inflation-bill",
            "The Federal Reserve and investors are watching rates closely.",
        ),
        RSSRecord("Neighborhood garden wins award", "https://example.com/garden", "Community news."),
    ]

    selected = select_impactful_records([records], limit=2, section="general", diversity_limit=2)

    assert selected[0].title == "Congress debates inflation bill as markets tumble"
    assert len(selected) == 2


def test_select_impactful_records_excludes_previously_sent_urls():
    records = [
        RSSRecord("Stale rates story", "https://example.com/rates", "Federal Reserve rates update."),
        RSSRecord("Fresh inflation story", "https://example.com/inflation", "New CPI data released."),
        RSSRecord("Fresh oil story", "https://example.com/oil", "Oil prices moved after supply concerns."),
    ]
    # Rates story was sent yesterday — should be skipped, refilling from remaining candidates
    sent_yesterday = frozenset(["https://example.com/rates"])

    selected = select_impactful_records(
        [records], limit=2, section="general", diversity_limit=2, exclude_urls=sent_yesterday
    )

    assert all(r.link != "https://example.com/rates" for r in selected)
    assert len(selected) == 2


def test_select_impactful_records_dedupes_and_refills_from_candidates():
    source_a = [
        RSSRecord("Shared inflation story", "https://example.com/shared?utm_source=rss", "Duplicate."),
        RSSRecord("Unique rates story", "https://example.com/rates", "Federal Reserve rates update."),
        RSSRecord("Unique oil story", "https://example.com/oil", "Oil prices moved after supply concerns."),
    ]
    source_b = [
        RSSRecord("Shared inflation story", "https://example.com/shared?at_medium=RSS", "Duplicate."),
        RSSRecord("Unique election story", "https://example.com/election", "Election policy stakes rise."),
    ]

    selected = select_impactful_records([source_a, source_b], limit=3, section="general", diversity_limit=3)

    assert len(selected) == 3
    assert [record.title for record in selected].count("Shared inflation story") == 1
    assert len({record.link for record in selected}) == 3


def test_select_impactful_records_excludes_same_story_from_different_feeds_in_same_section():
    npr_feed = [
        RSSRecord(
            "Supreme Court tackles its latest gun controversy in test of AR-15-style weapon bans",
            "https://www.npr.org/2026/12/02/ar15",
            "Supreme Court hears arguments on state bans.",
        ),
        RSSRecord(
            "Emails Describe Closing of Corruption Investigation Into Tom Homan",
            "https://www.npr.org/2026/12/02/homan",
            "Documents show how the inquiry ended.",
        ),
    ]
    nyt_feed = [
        RSSRecord(
            "Supreme Court to Consider Constitutionality of Bans on AR-15-Style Rifles",
            "https://www.nytimes.com/2026/12/02/ar15",
            "Justices weigh state restrictions on rifles.",
        ),
        RSSRecord(
            "Congress debates inflation bill as markets watch rates",
            "https://www.nytimes.com/2026/12/02/inflation",
            "Lawmakers negotiate fiscal terms.",
        ),
    ]

    selected = select_impactful_records([npr_feed, nyt_feed], limit=3, section="general", diversity_limit=3)

    assert len(selected) == 3
    ar15_titles = [r.title for r in selected if "AR-15" in r.title]
    assert len(ar15_titles) == 1
