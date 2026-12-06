from datetime import date

import pytest

from kitchen.book import Ingredient, InvalidRecipe, NameClash, RecipeBook, StapleStore

TODAY = date(2026, 11, 29)
LASAGNE = [Ingredient("Lasagne sheets", "12"), Ingredient("Beef mince", "500g"), Ingredient("Salt")]


def test_add_get_roundtrip(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    saved = book.add("Mum's Lasagne", LASAGNE, "Layer and bake.", today=TODAY)
    got = book.get(saved.id)
    assert got == saved
    assert got.ingredients == LASAGNE
    assert got.saved_at == "2026-11-29"
    assert got.source == "own" and got.last_made is None


def test_name_clash_ignores_case(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    lasagne = book.add("Mum's Lasagne", LASAGNE, "Bake.")
    other = book.add("Toast", [Ingredient("bread")], "Toast it.")
    with pytest.raises(NameClash):
        book.add("mum's  lasagne", LASAGNE, "Bake.")
    with pytest.raises(NameClash):
        book.update(other.id, name="MUM'S LASAGNE")
    assert book.update(lasagne.id, name="MUM'S LASAGNE").name == "MUM'S LASAGNE"


def test_invalid_recipe_rejected(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    with pytest.raises(InvalidRecipe):
        book.add("Nothing", [], "Bake.")
    with pytest.raises(InvalidRecipe):
        book.add("Blank", LASAGNE, "   ")
    with pytest.raises(InvalidRecipe):
        book.add("  ", LASAGNE, "Bake.")
    saved = book.add("Lasagne", LASAGNE, "Bake.")
    with pytest.raises(InvalidRecipe):
        book.update(saved.id, ingredients=[])
    with pytest.raises(InvalidRecipe):
        book.update(saved.id, method="")
    assert book.get(saved.id) == saved


def test_update_replaces_ingredient_list(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    saved = book.add("Lasagne", LASAGNE, "Bake.")
    new = [Ingredient("Garlic", "3 cloves")]
    updated = book.update(saved.id, ingredients=new, method="Bake 40 min.")
    assert updated.ingredients == new
    assert book.get(saved.id).method == "Bake 40 min."
    with pytest.raises(KeyError):
        book.update(999, name="x")


def test_mark_made_and_delete(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    saved = book.add("Lasagne", LASAGNE, "Bake.")
    assert book.mark_made(saved.id, today=TODAY).last_made == "2026-11-29"
    assert book.delete(saved.id).name == "Lasagne"
    assert book.get(saved.id) is None
    assert book.delete(saved.id) is None
    assert book.list_all() == []


def test_list_all_a_to_z(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    book.add("toast", [Ingredient("bread")], "Toast.")
    book.add("Apple pie", [Ingredient("apple")], "Bake.")
    assert [r.name for r in book.list_all()] == ["Apple pie", "toast"]


def test_find_mealdb(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    saved = book.add("Mash", [Ingredient("Potatoes", "800g")], "Mash.",
                     source="mealdb", mealdb_id="53035", url="https://x/53035")
    assert book.find_mealdb("53035") == saved
    assert book.find_mealdb("1") is None


def test_staples_seeded_once(tmp_path):
    staples = StapleStore(tmp_path / "pantry.db")
    assert staples.list_items() == sorted(StapleStore.DEFAULTS)
    assert len(StapleStore.DEFAULTS) == 14
    assert staples.remove("Soy Sauce") is True
    again = StapleStore(tmp_path / "pantry.db")
    assert "soy sauce" not in again.list_items()


def test_staples_add_dedupes(tmp_path):
    staples = StapleStore(tmp_path / "pantry.db")
    assert staples.add(["Rice", " rice ", "salt"]) == ["rice"]
    assert staples.remove("unicorn") is False


def test_ids_never_reused_after_delete(tmp_path):
    book = RecipeBook(tmp_path / "pantry.db")
    book.add("Toast", [Ingredient("bread")], "Toast.")
    newest = book.add("Lasagne", LASAGNE, "Bake.")
    book.delete(newest.id)
    again = book.add("Colcannon", [Ingredient("cabbage")], "Mash.")
    assert again.id != newest.id
    assert book.get(newest.id) is None


def test_find_by_name_loose(tmp_path):
    b = RecipeBook(tmp_path / "db")
    b.add("Mum's Lasagne", [Ingredient("pasta")], "Bake.")
    b.add("Veggie Lasagne", [Ingredient("pasta")], "Bake.")
    b.add("Crème Brûlée", [Ingredient("cream")], "Set.")
    assert [r.name for r in b.find_by_name("lasagnes")] == ["Mum's Lasagne", "Veggie Lasagne"]
    assert [r.name for r in b.find_by_name("creme brulees")] == ["Crème Brûlée"]
    assert b.find_by_name("  ") == []
    assert b.find_by_name("curry") == []


def test_find_by_name_exact_wins(tmp_path):
    b = RecipeBook(tmp_path / "db")
    b.add("Lasagne", [Ingredient("pasta")], "Bake.")
    b.add("Veggie Lasagne", [Ingredient("pasta")], "Bake.")
    assert [r.name for r in b.find_by_name("LASAGNE")] == ["Lasagne"]


def test_find_by_name_plain_words_still_match(tmp_path):
    # Ingredient aliases rewrite "oil", "green onion" and "... flour"; a
    # recipe-name search must still find these by the words the owner sees.
    b = RecipeBook(tmp_path / "db")
    b.add("Garlic Oil", [Ingredient("garlic")], "Warm.")
    b.add("Green Onion Pancakes", [Ingredient("flour")], "Fry.")
    b.add("Homemade Self Raising Flour", [Ingredient("flour")], "Mix.")
    b.add("Shrimp Scampi", [Ingredient("shrimp")], "Fry.")
    assert [r.name for r in b.find_by_name("oil")] == ["Garlic Oil"]
    assert [r.name for r in b.find_by_name("green")] == ["Green Onion Pancakes"]
    assert [r.name for r in b.find_by_name("self raising")] == ["Homemade Self Raising Flour"]
    assert [r.name for r in b.find_by_name("prawn scampi")] == ["Shrimp Scampi"]
