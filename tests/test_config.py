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
