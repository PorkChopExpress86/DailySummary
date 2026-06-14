from __future__ import annotations

from dailysummary.models import RSSRecord
from dailysummary.services.rss import (
    combine_round_robin,
    fetch_rss_data_from_text,
    parse_rss_items,
    select_impactful_records,
)

from helpers import read_fixture


def test_fetch_rss_data_parses_titles_links_and_descriptions(fixtures_dir):
    xml_text = read_fixture(fixtures_dir, "rss_feed.xml")

    output = fetch_rss_data_from_text(xml_text)

    assert "TITLE: Test News Title 1" in output
    assert "LINK: https://example.com/test1" in output
    assert "DESC: This is a test description with HTML tags." in output


def test_parse_rss_items_preserves_cnbc_title_link_pairing(fixtures_dir):
    xml_text = read_fixture(fixtures_dir, "cnbc_feed.xml")

    records = parse_rss_items(xml_text, limit=2)

    assert records[0].title == "Trump says Iran will be bombed if they do not agree to a peace deal"
    assert records[0].link == "https://www.cnbc.com/2026/05/06/iran-story.html"
    assert records[1].title == "Nvidia and Corning strike major optical fiber deal for AI"
    assert records[1].link == "https://www.cnbc.com/2026/05/06/nvidia-story.html"


def test_combine_round_robin_preserves_feed_diversity(fixtures_dir):
    records_a = parse_rss_items(read_fixture(fixtures_dir, "rss_feed.xml"), limit=2)
    records_b = parse_rss_items(read_fixture(fixtures_dir, "rss_feed_alt.xml"), limit=2)

    combined = combine_round_robin([records_a, records_b], limit=4)

    assert [record.title for record in combined] == [
        "Test News Title 1",
        "Alt Source Title 1",
        "Test News Title 2",
        "Alt Source Title 2",
    ]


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
