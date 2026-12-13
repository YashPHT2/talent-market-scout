import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_MODEL = "anthropic/claude-haiku-5.5"
DEFAULT_FALLBACK_MODEL = "openai/gpt-6-luna"


class ConfigError(RuntimeError):
    pass


def _env(name: str) -> str:
    return re.split(r"\s+#", os.getenv(name, ""), maxsplit=1)[0].strip().strip("\"'")


def _int(name: str, default: int, minimum: int = 0, maximum: Optional[int] = None) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from exc
    if value < minimum or (maximum is not None and value > maximum):
        upper = f" and at most {maximum}" if maximum is not None else ""
        raise ConfigError(f"{name} must be at least {minimum}{upper}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    openrouter_api_key: str = ""
    model: str = DEFAULT_MODEL
    fallback_model: Optional[str] = DEFAULT_FALLBACK_MODEL
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""

    min_postings: int = 30
    max_broaden_retries: int = 2
    max_clarify_rounds: int = 5
    search_call_budget: int = 6

    analysis_batch_size: int = 25

    cache_dir: Optional[Path] = PROJECT_ROOT / ".cache" / "adzuna"
    cache_ttl_hours: int = 24
    cache_only: bool = False

    preferences_db: Path = PROJECT_ROOT / ".data" / "preferences.db"
    checkpoint_db: Optional[Path] = PROJECT_ROOT / ".data" / "checkpoints.db"
    visits_db: Optional[Path] = PROJECT_ROOT / ".data" / "visits.db"
    admin_token: str = ""
    allowed_origins: str = ""
    daily_run_limit: int = 0

    @classmethod
    def from_env(cls, require_keys: bool = True) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")

        fallback = _env("OPENROUTER_FALLBACK_MODEL") if os.getenv("OPENROUTER_FALLBACK_MODEL") is not None else None
        settings = cls(
            openrouter_api_key=_env("OPENROUTER_API_KEY"),
            model=_env("OPENROUTER_MODEL") or DEFAULT_MODEL,
            fallback_model=DEFAULT_FALLBACK_MODEL if fallback is None else (fallback.strip() or None),
            adzuna_app_id=_env("ADZUNA_APP_ID"),
            adzuna_app_key=_env("ADZUNA_APP_KEY"),
            admin_token=_env("ADMIN_TOKEN"),
            allowed_origins=_env("ALLOWED_ORIGINS"),
            daily_run_limit=_int("DAILY_RUN_LIMIT", 0, minimum=0),
            min_postings=_int("MIN_POSTINGS", 30, minimum=1),
            max_broaden_retries=_int("MAX_BROADEN_RETRIES", 2, minimum=0, maximum=2),
            max_clarify_rounds=_int("MAX_CLARIFY_ROUNDS", 5, minimum=1, maximum=8),
            search_call_budget=_int("SEARCH_CALL_BUDGET", 6, minimum=1, maximum=20),
            cache_ttl_hours=_int("ADZUNA_CACHE_TTL_HOURS", 24, minimum=0),
            cache_only=_env("ADZUNA_CACHE_ONLY").lower() in ("1", "true", "yes"),
            analysis_batch_size=_int("ANALYSIS_BATCH_SIZE", 25, minimum=5, maximum=100),
        )

        if require_keys:
            missing = [
                name
                for name, value in (
                    ("OPENROUTER_API_KEY", settings.openrouter_api_key),
                    ("ADZUNA_APP_ID", settings.adzuna_app_id),
                    ("ADZUNA_APP_KEY", settings.adzuna_app_key),
                )
                if not value
            ]
            if missing:
                raise ConfigError(
                    f"Missing {', '.join(missing)}. Copy .env.example to .env and fill them in."
                )
        return settings
