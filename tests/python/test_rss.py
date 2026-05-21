from __future__ import annotations

from dailysummary.services.rss import combine_round_robin, fetch_rss_data_from_text, parse_rss_items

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
