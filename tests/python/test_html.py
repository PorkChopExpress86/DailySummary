from __future__ import annotations

from dailysummary.formatting.html import sanitize_summary_text


def test_sanitize_summary_text_strips_thoughts_and_links_but_keeps_bold():
    text = "<thought>private</thought>Summary with **bold** and <a href=\"https://example.com\">link</a>."

    output = sanitize_summary_text(text)

    assert "<thought>" not in output
    assert "<a href=" not in output
    assert "Summary with <b>bold</b> and link." == output
