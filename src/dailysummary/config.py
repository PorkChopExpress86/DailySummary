from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


REQUIRED_ENV_VARS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "SCHOOL_CAFE_ID",
    "SCHOOL_SERVING_LINE",
    "SCHOOL_MEAL_TYPE",
    "USER_ZIP_CODE",
)

# Antigravity (`agy`) CLI model names. Must match `agy models` output verbatim.
# Fast/low tiers keep the morning briefing latency low while staying accurate.
DEFAULT_AGY_MODEL = "Gemini 3.5 Flash (Low)"
# A stronger model is reserved for the focused S&P 500 market assessment.
DEFAULT_AGY_MARKET_MODEL = "Gemini 3.1 Pro (Low)"


@dataclass(slots=True, frozen=True)
class AppConfig:
    telegram_bot_token: str
    telegram_chat_id: str
    school_cafe_id: str
    school_serving_line: str
    school_meal_type: str
    user_zip_code: str
    weather_user_agent: str = "DailySummary/1.0 (contact: local-script)"
    agy_bin: str = "agy"
    agy_model: str = DEFAULT_AGY_MODEL
    agy_market_model: str = DEFAULT_AGY_MARKET_MODEL
    agy_timeout: int = 330
    news_story_limit: int = 3
    news_candidate_limit: int = 12
    force_flush: bool = False

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "AppConfig":
        if env_file is None:
            env_file = Path.cwd() / ".env"
        load_dotenv(env_file, override=False)

        missing = [name for name in REQUIRED_ENV_VARS if not os.getenv(name)]
        if missing:
            raise ValueError(f"Missing required env vars: {', '.join(missing)}")

        news_story_limit = int(os.getenv("NEWS_STORY_LIMIT", "3"))
        news_candidate_limit = int(os.getenv("NEWS_CANDIDATE_LIMIT", str(max(12, news_story_limit * 4))))

        return cls(
            telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
            telegram_chat_id=os.environ["TELEGRAM_CHAT_ID"],
            school_cafe_id=os.environ["SCHOOL_CAFE_ID"],
            school_serving_line=os.environ["SCHOOL_SERVING_LINE"],
            school_meal_type=os.environ["SCHOOL_MEAL_TYPE"],
            user_zip_code=os.environ["USER_ZIP_CODE"],
            weather_user_agent=os.getenv(
                "WEATHER_USER_AGENT", "DailySummary/1.0 (contact: local-script)"
            ),
            agy_bin=os.getenv("AGY_BIN", "agy"),
            agy_model=os.getenv("AGY_MODEL", DEFAULT_AGY_MODEL),
            agy_market_model=os.getenv("AGY_MARKET_MODEL", DEFAULT_AGY_MARKET_MODEL),
            agy_timeout=int(os.getenv("AGY_TIMEOUT", "330")),
            news_story_limit=news_story_limit,
            news_candidate_limit=max(news_story_limit, news_candidate_limit),
            force_flush=os.getenv("FORCE_FLUSH", "false").lower() == "true",
        )
