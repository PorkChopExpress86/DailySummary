from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


REQUIRED_ENV_VARS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "OLLAMA_MODEL_NAME",
    "SCHOOL_CAFE_ID",
    "SCHOOL_SERVING_LINE",
    "SCHOOL_MEAL_TYPE",
    "USER_ZIP_CODE",
)


@dataclass(slots=True, frozen=True)
class AppConfig:
    telegram_bot_token: str
    telegram_chat_id: str
    ollama_model_name: str
    school_cafe_id: str
    school_serving_line: str
    school_meal_type: str
    user_zip_code: str
    weather_user_agent: str = "DailySummary/1.0 (contact: local-script)"
    ollama_num_ctx: int = 8192
    ollama_num_predict: int = 160
    ollama_temperature: float = 0.2
    ollama_top_p: float = 0.8
    ollama_top_k: int = 10
    ollama_think: str = "true"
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
            ollama_model_name=os.environ["OLLAMA_MODEL_NAME"],
            school_cafe_id=os.environ["SCHOOL_CAFE_ID"],
            school_serving_line=os.environ["SCHOOL_SERVING_LINE"],
            school_meal_type=os.environ["SCHOOL_MEAL_TYPE"],
            user_zip_code=os.environ["USER_ZIP_CODE"],
            weather_user_agent=os.getenv(
                "WEATHER_USER_AGENT", "DailySummary/1.0 (contact: local-script)"
            ),
            ollama_num_ctx=int(os.getenv("OLLAMA_NUM_CTX", "8192")),
            ollama_num_predict=int(os.getenv("OLLAMA_NUM_PREDICT", "160")),
            ollama_temperature=float(os.getenv("OLLAMA_TEMPERATURE", "0.2")),
            ollama_top_p=float(os.getenv("OLLAMA_TOP_P", "0.8")),
            ollama_top_k=int(os.getenv("OLLAMA_TOP_K", "10")),
            ollama_think=os.getenv("OLLAMA_THINK", "true"),
            news_story_limit=news_story_limit,
            news_candidate_limit=max(news_story_limit, news_candidate_limit),
            force_flush=os.getenv("FORCE_FLUSH", "false").lower() == "true",
        )
