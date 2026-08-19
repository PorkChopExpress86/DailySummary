from __future__ import annotations

from typing import Callable

from dailysummary.models import RSSRecord, SectionSpec
from dailysummary.services.news_engine import NewsSectionEngine
from dailysummary.summarizer import BriefingSummarizer


class FakeBackend:
    """SummarizerBackend adapter returning a scripted completion per prompt."""

    def __init__(self, responder: Callable[[str], str]):
        self.responder = responder
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.prompts.append(prompt)
        return self.responder(prompt)


class FakeResponse:
    def __init__(self, text: str):
        self.text = text


class FakeClient:
    def __init__(self, feed_map: dict[str, str]):
        self.feed_map = feed_map

    def get(self, url: str, *, headers=None):
        text = self.feed_map.get(url, "<rss><channel></channel></rss>")
        return FakeResponse(text)


import html


def make_feed_xml(items: list[tuple[str, str, str]]) -> str:
    rendered_items = "\n".join(
        f"<item><title>{html.escape(title)}</title><link>{html.escape(link)}</link><description>{html.escape(description)}</description></item>"
        for title, link, description in items
    )
    return f"<rss><channel>{rendered_items}</channel></rss>"


def test_news_section_engine_generates_sections_and_telemetry():
    feed_map = {
        "https://example.com/us": make_feed_xml([
            ("US Story 1", "https://example.com/us-1", "US Desc 1"),
            ("Shared Story", "https://example.com/shared", "Shared Desc"),
        ]),
        "https://example.com/global": make_feed_xml([
            ("Global Story 1", "https://example.com/global-1", "Global Desc 1"),
            ("Shared Story", "https://example.com/shared", "Shared Desc"),
        ]),
        "https://example.com/sp500": make_feed_xml([
            ("S&P Story 1", "https://example.com/sp-1", "S&P Desc 1"),
        ]),
    }
    client = FakeClient(feed_map)

    def fake_summarizer(prompt: str) -> str:
        count = prompt.count("\nDESC:")
        return "\n".join(f"Summary line {i + 1}" for i in range(count))

    def fake_market_summarizer(prompt: str) -> str:
        return "Lean <b>bullish</b> on strong earnings momentum; watch rates."

    engine = NewsSectionEngine(
        client=client,
        summarizer=BriefingSummarizer(
            backend=FakeBackend(fake_summarizer),
            market_backend=FakeBackend(fake_market_summarizer),
        ),
        time_fn=lambda: 1000.0,
    )

    specs = [
        SectionSpec(
            title="🇺🇸 US News",
            step_name="News: 🇺🇸 US News",
            feed_urls=("https://example.com/us",),
            section_type="general",
            story_limit=2,
        ),
        SectionSpec(
            title="🌐 Global News",
            step_name="News: 🌐 Global News",
            feed_urls=("https://example.com/global",),
            section_type="general",
            story_limit=2,
        ),
        SectionSpec(
            title="📊 S&P 500",
            step_name="S&P 500",
            feed_urls=("https://example.com/sp500",),
            section_type="sp500",
            story_limit=2,
            requires_market_outlook=True,
        ),
    ]

    result = engine.generate_sections(specs)

    assert len(result.sections) == 3
    us_section = result.sections[0]
    global_section = result.sections[1]
    sp500_section = result.sections[2]

    assert us_section.title == "🇺🇸 US News"
    assert '- <a href="https://example.com/us-1">US Story 1</a>' in us_section.formatted_html
    assert "Summary line 1" in us_section.formatted_html

    # Global section gets the shared story because of default dedupe priority
    assert '- <a href="https://example.com/shared">Shared Story</a>' in global_section.formatted_html
    # US section should not duplicate the shared story
    assert '- <a href="https://example.com/shared">Shared Story</a>' not in us_section.formatted_html

    # S&P section contains market outlook in dataclass
    assert sp500_section.market_outlook is not None
    assert not sp500_section.market_outlook.is_fallback
    assert "Lean <b>bullish</b>" in sp500_section.market_outlook.assessment

    # Step times populated
    assert "News: 🇺🇸 US News" in result.step_times
    assert "News: 🌐 Global News" in result.step_times
    assert "S&P 500" in result.step_times


def test_news_section_engine_falls_back_when_summarizer_fails():
    feed_map = {
        "https://example.com/news": make_feed_xml([
            ("Article 1", "https://example.com/1", "Original description text"),
        ]),
    }
    client = FakeClient(feed_map)

    def failing_summarizer(prompt: str) -> str:
        return ""

    engine = NewsSectionEngine(
        client=client,
        summarizer=BriefingSummarizer(backend=FakeBackend(failing_summarizer)),
    )

    specs = [
        SectionSpec(
            title="News",
            step_name="News",
            feed_urls=("https://example.com/news",),
            requires_market_outlook=True,
        ),
    ]

    result = engine.generate_sections(specs)
    section = result.sections[0]

    # Falls back to RSS description
    assert "Original description text" in section.formatted_html
    # Falls back to default market outlook
    assert section.market_outlook is not None
    assert section.market_outlook.is_fallback
    assert "Mixed signals across the latest S&amp;P 500 headlines" in section.market_outlook.assessment


def test_news_section_engine_looks_past_candidate_limit_for_unsent_stories():
    """A slow-churn feed can carry far more items than candidate_limit, with the
    same already-sent stories lingering at the top for days. The raw fetch must
    look deeper than candidate_limit so the exclusion filter has fresh material
    to find, not just already-excluded items -- see _RAW_ITEM_FETCH_LIMIT."""
    stale_items = [
        (f"Stale Story {i}", f"https://example.com/stale-{i}", f"Stale desc {i}")
        for i in range(15)
    ]
    fresh_items = [
        ("Fresh Story 1", "https://example.com/fresh-1", "Fresh desc 1"),
        ("Fresh Story 2", "https://example.com/fresh-2", "Fresh desc 2"),
    ]
    feed_map = {"https://example.com/sp500": make_feed_xml(stale_items + fresh_items)}
    client = FakeClient(feed_map)

    engine = NewsSectionEngine(client=client, summarizer=BriefingSummarizer(backend=FakeBackend(lambda _: "Summary")))

    specs = [
        SectionSpec(
            title="📊 S&P 500",
            step_name="S&P 500",
            feed_urls=("https://example.com/sp500",),
            section_type="sp500",
            story_limit=3,
            candidate_limit=12,  # smaller than the 17-item feed, and smaller than the 15 stale items alone
            diversity_limit=3,
        ),
    ]
    exclude_urls = frozenset(f"https://example.com/stale-{i}" for i in range(15))

    result = engine.generate_sections(specs, exclude_urls=exclude_urls)
    section = result.sections[0]

    assert {story.record.link for story in section.stories} == {
        "https://example.com/fresh-1",
        "https://example.com/fresh-2",
    }


def test_news_section_engine_excludes_previously_sent_urls():
    feed_map = {
        "https://example.com/news": make_feed_xml([
            ("Old Article", "https://example.com/old", "Old Desc"),
            ("New Article", "https://example.com/new", "New Desc"),
        ]),
    }
    client = FakeClient(feed_map)

    engine = NewsSectionEngine(
        client=client,
        summarizer=BriefingSummarizer(backend=FakeBackend(lambda _: "Summary")),
    )

    specs = [
        SectionSpec(
            title="News",
            step_name="News",
            feed_urls=("https://example.com/news",),
        ),
    ]

    result = engine.generate_sections(
        specs, exclude_urls=frozenset(["https://example.com/old"])
    )
    section = result.sections[0]

    assert len(section.stories) == 1
    assert section.stories[0].record.link == "https://example.com/new"
