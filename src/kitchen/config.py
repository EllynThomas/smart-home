"""Settings, read from environment variables (and a .env file if present)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass
class Settings:
    api_key: str | None
    model: str
    db_path: Path
    history_turns: int


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        model=os.getenv("KITCHEN_MODEL", "claude-haiku-5-5"),
        db_path=Path(os.getenv("KITCHEN_DB_PATH", "data/pantry.db")),
        history_turns=int(os.getenv("KITCHEN_HISTORY_TURNS", "3")),
    )
