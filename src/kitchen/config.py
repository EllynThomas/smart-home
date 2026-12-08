"""Settings, read from environment variables (and a .env file if present)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# src/kitchen/config.py -> the project folder. Relative paths are resolved
# against this, so the fridge list is the same whichever folder you start in.
PROJECT_ROOT = Path(__file__).resolve().parents[2]


_OFF = {"0", "off", "false", "no"}


@dataclass
class Settings:
    api_key: str | None
    model: str
    db_path: Path
    history_turns: int
    whisper_model: str = "small.en"
    voice_autosend: bool = True
    speak: str = "voice"  # off | voice (replies to Alt+P only) | always
    voice_name: str = "en_GB-alba-medium"


_SPEAK_MODES = {"off", "voice", "always"}


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    db_path = Path(os.getenv("KITCHEN_DB_PATH", "data/pantry.db"))
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path
    return Settings(
        api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        model=os.getenv("KITCHEN_MODEL", "claude-haiku-5-5"),
        db_path=db_path,
        history_turns=int(os.getenv("KITCHEN_HISTORY_TURNS", "3")),
        whisper_model=os.getenv("KITCHEN_WHISPER_MODEL", "small.en"),
        voice_autosend=os.getenv("KITCHEN_VOICE_AUTOSEND", "on").strip().lower() not in _OFF,
        speak=speak if (speak := os.getenv("KITCHEN_SPEAK", "voice").strip().lower()) in _SPEAK_MODES else "voice",
        voice_name=os.getenv("KITCHEN_VOICE", "en_GB-alba-medium"),
    )
