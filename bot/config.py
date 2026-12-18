from __future__ import annotations
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

def _ids(value: str) -> set[int]:
    result: set[int] = set()
    for item in value.split(","):
        item = item.strip()
        if item:
            try:
                result.add(int(item))
            except ValueError as exc:
                raise ValueError(f"OWNER_IDS contains a non-integer value: {item}") from exc
    return result

@dataclass(frozen=True)
class Settings:
    bot_token: str
    owner_ids: set[int]
    database_path: str
    dashboard_host: str
    dashboard_port: int
    dashboard_username: str
    dashboard_password: str
    dashboard_secret: str
    default_language: str
    log_level: str
    dashboard_cookie_secure: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("BOT_TOKEN", "").strip()
        secret = os.getenv("DASHBOARD_SECRET", "").strip()
        password = os.getenv("DASHBOARD_PASSWORD", "").strip()
        return cls(
            bot_token=token,
            owner_ids=_ids(os.getenv("OWNER_IDS", "")),
            database_path=os.getenv("DATABASE_PATH", "./data/bot.sqlite3"),
            dashboard_host=os.getenv("DASHBOARD_HOST", "127.0.0.1"),
            dashboard_port=int(os.getenv("PORT", os.getenv("DASHBOARD_PORT", "8080"))),
            dashboard_username=os.getenv("DASHBOARD_USERNAME", "admin"),
            dashboard_password=password,
            dashboard_secret=secret,
            default_language=os.getenv("DEFAULT_LANGUAGE", "en"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            dashboard_cookie_secure=os.getenv("DASHBOARD_COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes", "on"},
        )

    def validate_runtime(self) -> None:
        if not self.bot_token or ":" not in self.bot_token:
            raise ValueError("BOT_TOKEN is missing or invalid. Set it in .env.")
        if not self.owner_ids:
            raise ValueError("Set at least one Telegram numeric user ID in OWNER_IDS.")
        if len(self.dashboard_secret) < 24:
            raise ValueError("DASHBOARD_SECRET must contain at least 24 characters.")
        if not self.dashboard_password or self.dashboard_password == "change-this-password":
            raise ValueError("Set a strong DASHBOARD_PASSWORD in .env.")
