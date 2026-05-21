from __future__ import annotations

import json
import re
from typing import Protocol

from dailysummary.models import RSSRecord


class SupportsPost(Protocol):
    def post(self, url: str, *, json: dict | None = None): ...


_THOUGHT_BLOCK_RE = re.compile(r"<thought>.*?</thought>", re.DOTALL | re.IGNORECASE)
_MARKDOWN_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def parse_think_value(raw: str):
    normalized = raw.lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    if normalized in {"low", "medium", "high"}:
        return normalized
    return raw


def build_ollama_payload(prompt: str, config) -> dict:
    return {
        "model": config.ollama_model_name,
        "prompt": prompt,
        "think": parse_think_value(config.ollama_think),
        "stream": False,
        "options": {
            "num_ctx": config.ollama_num_ctx,
            "num_predict": config.ollama_num_predict,
            "temperature": config.ollama_temperature,
            "top_p": config.ollama_top_p,
            "top_k": config.ollama_top_k,
        },
    }


def clean_ollama_response(text: str) -> str:
    without_thoughts = _THOUGHT_BLOCK_RE.sub("", text).strip()
    with_html_bold = _MARKDOWN_BOLD_RE.sub(r"<b>\1</b>", without_thoughts)
    lines = [line for line in with_html_bold.splitlines() if line.strip() and not line.startswith("#")]
    return "\n".join(lines).strip()


def summarize_records_prompt(records: list[RSSRecord], is_sp500: bool = False) -> str:
    prompt = (
        "You are a professional news curator. For each RSS item below, write exactly one concise 1-2 sentence summary.\n\n"
        "OUTPUT RULES:\n"
        "1. Return one summary per input item, in the same order.\n"
        "2. Do not include article titles, URLs, bullets, numbering, intro text, or conclusions.\n"
        "3. Use <b>...</b> only for rare emphasis. Do not use links or markdown.\n"
        "4. If an item is unclear, summarize the supplied description.\n\n"
        "Items:"
    )
    for idx, record in enumerate(records, start=1):
        prompt += f"\n{idx}. TITLE: {record.title}\nDESC: {record.description}"
    if is_sp500:
        prompt += (
            "\n\nAfter the summaries, add one final line starting with 'Market Outlook:' "
            "followed by a brief market outlook and reasoning."
        )
    return prompt


def summarize_with_links_prompt(data: str, is_sp500: bool = False) -> str:
    prompt = (
        "You are a professional news curator. Review the following articles and select the TOP 5 most impactful and relevant stories.\n\n"
        "MANDATORY FORMAT FOR EACH STORY:\n"
        "- <a href=\"LINK\">ORIGINAL TITLE</a>\n"
        "Summary here with <b>bold</b> key terms.\n\n"
        "Example of required output:\n"
        "- <a href=\"https://npr.org/story1\">Global Markets Rally</a>\n"
        "Investors are seeing a <b>surge</b> in stock prices as inflation cools globally.\n"
        "- <a href=\"https://npr.org/story2\">New Tech Breakthrough</a>\n"
        "Scientists have developed a <b>quantum processor</b> that doubles existing speeds.\n\n"
        "CRITICAL RULES:\n"
        "1. Output EXACTLY 5 bullet points.\n"
        "2. Each bullet MUST have a clickable link using the <a href=\"...\">TITLE</a> tag.\n"
        "3. Each bullet MUST have a 1-2 sentence summary below it.\n"
        "4. NO intro text, NO thought blocks, NO markdown characters (like **).\n"
        "5. Ensure all HTML tags (<a> and <b>) are properly closed.\n\n"
        f"Items:\n{data}"
    )
    if is_sp500:
        prompt += "\n\nAfter the 5 stories, add a line starting with '<b>Market Outlook:</b>' followed by a brief prediction and reasoning."
    return prompt


def generate_text(client: SupportsPost, url: str, payload: dict) -> str:
    response = client.post(url, json=payload)
    if hasattr(response, "json"):
        data = response.json()
    else:
        data = json.loads(response.text)
    return clean_ollama_response(data.get("response", ""))
