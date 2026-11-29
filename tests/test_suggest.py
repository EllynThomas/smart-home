from datetime import date

import httpx

from kitchen.book import Ingredient, RecipeBook
from kitchen.recipes import MealDB
from kitchen.suggest import EMPTY_FRIDGE, NOTHING_FOUND, RECIPES_DOWN, book_matches, suggestions

STAPLES = ["salt", "olive oil", "garlic"]


def ings(*names):
    return [Ingredient(n) for n in names]


def mealdb(by_ingredient, seen=None):
    """A MealDB answering filter.php from a dict {ingredient: [(id, name)]}."""

    def handler(request):
        item = request.url.params["i"]
        if seen is not None:
            seen.append(item)
        meals = [{"idMeal": i, "strMeal": n} for i, n in by_ingredient.get(item, [])]
        return httpx.Response(200, json={"meals": meals or None})

    return MealDB(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def make_book(tmp_path):
    return RecipeBook(tmp_path / "pantry.db")


async def test_book_first_then_ideas(tmp_path):
    book = make_book(tmp_path)
    book.add("Mum's lasagne", ings("Beef mince", "Lasagne sheets", "Salt"), "Bake.")
    book.add("Ham hock colcannon", ings("Butter", "Cabbage", "Spring Onions", "Ham"), "Mash.")
    meals = mealdb({"butter": [("52", "Mustard champ")], "ham": [("52", "Mustard champ")]})
    text = await suggestions(book, ["beef mince", "lasagne sheets", "butter", "ham"], STAPLES, meals)
    lasagne, colcannon = book.list_all()[1], book.list_all()[0]
    assert text == (
        "From your recipe book:\n"
        f"1. Mum's lasagne [book:{lasagne.id}]\n"
        f"2. Ham hock colcannon (missing: Cabbage, Spring Onions) [book:{colcannon.id}]\n"
        "New ideas:\n"
        "3. Mustard champ (uses: butter, ham) [meal:52]"
    )


async def test_more_than_three_missing_hidden(tmp_path):
    book = make_book(tmp_path)
    book.add("Big stew", ings("beef", "carrot", "leek", "turnip", "swede"), "Stew.")
    book.add("Small stew", ings("beef", "carrot", "leek", "turnip"), "Stew.")
    found = book_matches(book.list_all(), ["beef"])
    assert [(r.name, missing) for r, missing in found] == [("Small stew", ["carrot", "leek", "turnip"])]


def test_ordering_missing_then_last_made_then_name(tmp_path):
    book = make_book(tmp_path)
    a = book.add("A toast", ings("bread", "jam"), "x")
    b = book.add("B toast", ings("bread", "jam"), "x")
    c = book.add("C toast", ings("bread", "jam"), "x")
    book.add("Plain toast", ings("bread"), "x")
    book.mark_made(c.id, today=date(2026, 11, 1))
    book.mark_made(b.id, today=date(2026, 11, 20))
    found = book_matches(book.list_all(), ["bread"])
    assert [r.name for r, _ in found] == ["Plain toast", "B toast", "C toast", "A toast"]
    assert a.id  # never made, so last among the one-missing


async def test_book_recipe_not_repeated_in_ideas(tmp_path):
    book = make_book(tmp_path)
    book.add("Mustard champ", ings("butter"), "Mash.", source="mealdb", mealdb_id="52")
    meals = mealdb({"butter": [("52", "Mustard champ"), ("60", "Butter chicken")]})
    text = await suggestions(book, ["butter"], STAPLES, meals)
    assert text.count("Mustard champ") == 1
    assert "2. Butter chicken (uses: butter) [meal:60]" in text


async def test_staples_never_missing_and_not_searched(tmp_path):
    book = make_book(tmp_path)
    book.add("Garlic bread", ings("bread", "garlic", "olive oil", "salt"), "Bake.")
    seen = []
    text = await suggestions(book, ["bread"], STAPLES, mealdb({}, seen))
    assert "Garlic bread [book:" in text and "missing" not in text
    assert seen == ["bread"]


async def test_staples_only_recipe_with_empty_fridge(tmp_path):
    book = make_book(tmp_path)
    book.add("Garlic oil", ings("garlic", "olive oil"), "Warm.")
    seen = []
    text = await suggestions(book, [], STAPLES, mealdb({}, seen))
    assert text.startswith("From your recipe book:\n1. Garlic oil [book:")
    assert seen == []


async def test_book_survives_mealdb_down(tmp_path):
    book = make_book(tmp_path)
    saved = book.add("Toast", ings("bread"), "Toast.")
    down = MealDB(client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    text = await suggestions(book, ["bread"], STAPLES, down)
    assert text == f"From your recipe book:\n1. Toast [book:{saved.id}]\n{RECIPES_DOWN}"


async def test_mealdb_down_and_no_book_matches(tmp_path):
    down = MealDB(client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    assert await suggestions(make_book(tmp_path), ["bread"], STAPLES, down) == RECIPES_DOWN


async def test_empty_everything(tmp_path):
    assert await suggestions(make_book(tmp_path), [], STAPLES, mealdb({})) == EMPTY_FRIDGE


async def test_nothing_found(tmp_path):
    assert await suggestions(make_book(tmp_path), ["unicorn"], STAPLES, mealdb({})) == NOTHING_FOUND


def test_staples_do_not_cover_real_ingredients(tmp_path):
    book = make_book(tmp_path)
    book.add("Tomato salad", ings("Lettuce", "Tomatoes", "Olives", "Garlic clove", "Sea salt"), "Toss.")
    staples = ["tomato puree", "olive oil", "garlic", "salt"]
    [(recipe, missing)] = book_matches(book.list_all(), ["lettuce"], staples)
    assert missing == ["Tomatoes", "Olives"]


def test_fridge_items_still_match_both_ways(tmp_path):
    book = make_book(tmp_path)
    book.add("Peppers", ings("pepper"), "Roast.")
    [(recipe, missing)] = book_matches(book.list_all(), ["red pepper"], [])
    assert missing == []


def test_recipe_missing_things_needs_a_fridge_ingredient(tmp_path):
    book = make_book(tmp_path)
    book.add("Omelette", ings("eggs", "milk", "cheese", "salt"), "Whisk.")
    book.add("Garlic oil", ings("garlic", "olive oil"), "Warm.")
    assert [r.name for r, _ in book_matches(book.list_all(), [], STAPLES)] == ["Garlic oil"]
    assert [r.name for r, _ in book_matches(book.list_all(), ["eggs"], STAPLES)] == ["Garlic oil", "Omelette"]
