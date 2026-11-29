from kitchen.pantry import PantryStore


def test_add_normalises_and_dedupes(tmp_path):
    store = PantryStore(tmp_path / "pantry.db")
    added = store.add(["Milk", " milk ", "Red  Pepper"])
    assert added == ["milk", "red pepper"]
    assert store.list_items() == ["milk", "red pepper"]


def test_add_existing_returns_empty(tmp_path):
    store = PantryStore(tmp_path / "pantry.db")
    store.add(["milk"])
    assert store.add(["milk"]) == []


def test_remove_present_and_absent(tmp_path):
    store = PantryStore(tmp_path / "pantry.db")
    store.add(["milk"])
    assert store.remove("MILK") is True
    assert store.remove("milk") is False
    assert store.list_items() == []


def test_persists_across_instances(tmp_path):
    path = tmp_path / "pantry.db"
    PantryStore(path).add(["eggs", "butter"])
    assert PantryStore(path).list_items() == ["butter", "eggs"]


def test_creates_missing_parent_folder(tmp_path):
    store = PantryStore(tmp_path / "data" / "pantry.db")
    store.add(["rice"])
    assert store.list_items() == ["rice"]
