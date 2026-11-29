import asyncio

import httpx
import pytest

from kitchen.recipes import MealDB, MealSummary, RecipeServiceError, rank_meals


def make_db(handler):
    """A MealDB whose 'internet' is our handler function."""
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return MealDB(client=client)


def test_rank_meals_orders_by_overlap():
    hits = {"chicken": [("1", "A"), ("2", "B")], "rice": [("2", "B")]}
    assert rank_meals(hits, limit=5) == [
        MealSummary(id="2", name="B", matched=["chicken", "rice"]),
        MealSummary(id="1", name="A", matched=["chicken"]),
    ]


async def test_null_meals_is_empty():
    db = make_db(lambda request: httpx.Response(200, json={"meals": None}))
    assert await db.by_ingredient("unicorn") == []


async def test_empty_pantry_no_requests():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"meals": None})

    db = make_db(handler)
    assert await db.from_pantry([]) == []
    assert calls == []


async def test_cache_avoids_repeat_calls():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"meals": [{"idMeal": "1", "strMeal": "Curry"}]})

    db = make_db(handler)
    await db.by_ingredient("chicken")
    await db.by_ingredient("chicken")
    assert len(calls) == 1


async def test_ingredient_spaces_become_underscores():
    seen = []

    def handler(request):
        seen.append(request.url.params["i"])
        return httpx.Response(200, json={"meals": None})

    db = make_db(handler)
    await db.by_ingredient("chicken breast")
    assert seen == ["chicken_breast"]


async def test_details_parses_ingredients():
    meal = {
        "idMeal": "52771",
        "strMeal": "Spicy Pasta",
        "strInstructions": "Boil it.",
        "strIngredient1": "Spaghetti",
        "strMeasure1": "200g",
        "strIngredient2": "",
        "strMeasure2": "",
    }
    db = make_db(lambda request: httpx.Response(200, json={"meals": [meal]}))
    details = await db.details("52771")
    assert details.ingredients == ["200g Spaghetti"]
    assert details.name == "Spicy Pasta"
    assert details.instructions == "Boil it."
    assert details.url == "https://www.themealdb.com/meal/52771"


async def test_details_unknown_id_is_none():
    db = make_db(lambda request: httpx.Response(200, json={"meals": None}))
    assert await db.details("999") is None


async def test_network_error_raises_service_error():
    def handler(request):
        raise httpx.ConnectError("no internet")

    db = make_db(handler)
    with pytest.raises(RecipeServiceError):
        await db.by_ingredient("chicken")


async def test_from_pantry_combines_and_ranks():
    menus = {
        "chicken": [{"idMeal": "1", "strMeal": "A"}, {"idMeal": "2", "strMeal": "B"}],
        "rice": [{"idMeal": "2", "strMeal": "B"}],
    }

    def handler(request):
        return httpx.Response(200, json={"meals": menus.get(request.url.params["i"])})

    db = make_db(handler)
    result = await db.from_pantry(["chicken", "rice"])
    assert [m.name for m in result] == ["B", "A"]


async def test_from_pantry_sends_requests_at_the_same_time():
    # Each fake request waits until BOTH have arrived. If MealDB sent them
    # one after another, the first would wait forever (we time out instead).
    both_arrived = asyncio.Event()
    arrived = 0

    async def handler(request):
        nonlocal arrived
        arrived += 1
        if arrived == 2:
            both_arrived.set()
        await asyncio.wait_for(both_arrived.wait(), timeout=1)
        return httpx.Response(200, json={"meals": None})

    db = make_db(handler)
    assert await db.from_pantry(["chicken", "rice"]) == []


def test_rarer_ingredients_break_ties():
    # eggs and milk are in lots of meals; chicken in few. Among meals using two
    # of your ingredients, the one using the rarer ingredient comes first
    # (it used to be alphabetical, so egg-and-milk desserts filled the list).
    common = [(str(i), f"Dessert {i}") for i in range(10)]
    hits = {
        "eggs": common + [("A", "Almond cake")],
        "milk": common + [("A", "Almond cake"), ("Z", "Zesty chicken pie")],
        "chicken": [("Z", "Zesty chicken pie"), ("C", "Chicken soup")],
    }
    ranked = rank_meals(hits, limit=3)
    assert [m.name for m in ranked][:2] == ["Zesty chicken pie", "Almond cake"]
    assert ranked[0].matched == ["milk", "chicken"]


async def test_details_keeps_name_and_amount_apart():
    meal = {
        "idMeal": "1",
        "strMeal": "Mash",
        "strInstructions": "Mash it.",
        "strIngredient1": "Floury Potatoes",
        "strMeasure1": "800g",
        "strIngredient2": "Salt",
        "strMeasure2": "",
    }
    db = make_db(lambda request: httpx.Response(200, json={"meals": [meal]}))
    details = await db.details("1")
    assert details.parts == [("Floury Potatoes", "800g"), ("Salt", "")]
    assert details.ingredients == ["800g Floury Potatoes", "Salt"]
