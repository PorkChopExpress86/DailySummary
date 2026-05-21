from __future__ import annotations

from typing import Protocol

from dailysummary.config import AppConfig


class SupportsPost(Protocol):
    def post(self, url: str, *, data: dict[str, str] | None = None): ...


def build_telegram_message(header: str, body: str) -> str:
    return f"<b>{header}</b>\n\n{body}"


def send_telegram(client: SupportsPost, config: AppConfig, header: str, body: str) -> None:
    message = build_telegram_message(header, body)
    client.post(
        f"https://api.telegram.org/bot{config.telegram_bot_token}/sendMessage",
        data={
            "chat_id": config.telegram_chat_id,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
        },
    )
