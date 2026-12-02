from __future__ import annotations

import html
import re


_THOUGHT_BLOCK_RE = re.compile(r"<thought>.*?</thought>", re.DOTALL | re.IGNORECASE)
_LINK_TAG_RE = re.compile(r"</?a[^>]*>", re.IGNORECASE)
_MARKDOWN_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_ALLOWED_BOLD_TAG_RE = re.compile(r"&lt;(/?b)&gt;", re.IGNORECASE)


def strip_thought_blocks(text: str) -> str:
    return _THOUGHT_BLOCK_RE.sub("", text)


def html_decode_basic(text: str) -> str:
    return html.unescape(text)


def escape_html_text(text: str) -> str:
    return html.escape(text, quote=True)


def sanitize_summary_text(text: str) -> str:
    without_thoughts = strip_thought_blocks(text)
    with_html_bold = _MARKDOWN_BOLD_RE.sub(r"<b>\1</b>", without_thoughts)
    without_links = _LINK_TAG_RE.sub("", with_html_bold)
    escaped = escape_html_text(without_links)
    return _ALLOWED_BOLD_TAG_RE.sub(r"<\1>", escaped)
