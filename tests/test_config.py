"""Final review I2: the fridge list must not depend on the folder you start from."""

from pathlib import Path

from kitchen.config import PROJECT_ROOT, load_settings


def test_default_db_path_is_absolute_and_ignores_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KITCHEN_DB_PATH", "data/pantry.db")
    path = load_settings().db_path
    assert path.is_absolute()
    assert path == PROJECT_ROOT / "data" / "pantry.db"


def test_absolute_db_path_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("KITCHEN_DB_PATH", str(tmp_path / "x.db"))
    assert load_settings().db_path == tmp_path / "x.db"


def test_project_root_has_pyproject():
    assert (PROJECT_ROOT / "pyproject.toml").exists()


def test_voice_settings(monkeypatch):
    monkeypatch.delenv("KITCHEN_WHISPER_MODEL", raising=False)
    monkeypatch.delenv("KITCHEN_VOICE_AUTOSEND", raising=False)
    s = load_settings()
    assert s.whisper_model == "small.en" and s.voice_autosend is True
    for off in ("0", "off", "False", "no"):
        monkeypatch.setenv("KITCHEN_VOICE_AUTOSEND", off)
        assert load_settings().voice_autosend is False
    monkeypatch.setenv("KITCHEN_VOICE_AUTOSEND", "on")
    assert load_settings().voice_autosend is True
    monkeypatch.setenv("KITCHEN_WHISPER_MODEL", "base.en")
    assert load_settings().whisper_model == "base.en"


def test_speech_settings(monkeypatch):
    monkeypatch.delenv("KITCHEN_SPEAK", raising=False)
    monkeypatch.delenv("KITCHEN_VOICE", raising=False)
    s = load_settings()
    assert s.speak == "voice" and s.voice_name == "en_GB-alba-medium"
    for value, expected in (("Always", "always"), ("off", "off"), ("voice", "voice"), ("loud", "voice")):
        monkeypatch.setenv("KITCHEN_SPEAK", value)
        assert load_settings().speak == expected
    monkeypatch.setenv("KITCHEN_VOICE", "en_GB-cori-medium")
    assert load_settings().voice_name == "en_GB-cori-medium"
