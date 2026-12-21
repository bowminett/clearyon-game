"""App settings, read from environment variables (or a root-level .env file).

pydantic-settings validates types for us, so a typo'd URL or bad list fails at startup
instead of deep inside a request.
"""

from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CLEARYON_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    # The scraper's output, read-only. Lives next to this repo by default.
    raw_db_path: Path = REPO_ROOT.parent / "nrl-scraper" / "nrl.db"
    # Only keep the most recent N seasons the scraper has. None = keep everything (the
    # default: career totals need the whole history; questions still lean recent).
    season_window: int | None = None
    # Password for the tier review page (web #admin). Unset = the admin API is off.
    admin_token: str | None = None
    database_url: str = f"sqlite:///{(DATA_DIR / 'clearyon.db').as_posix()}"
    cors_origins: list[str] = ["http://localhost:5173"]
    # The built web game (`npm run build`). When this folder exists the API serves it too,
    # so in production the page and /api share one address (no CORS needed).
    web_dist_dir: Path = REPO_ROOT / "web" / "dist"
    # The "day" of the daily puzzle rolls over at midnight in this timezone.
    timezone: str = "Australia/Sydney"
    questions_per_puzzle: int = 6  # a six-tackle set
    min_answers_per_question: int = 6

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
