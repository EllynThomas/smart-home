"""End-to-end: start the real MCP server as a subprocess and talk to it over stdio.

Each test opens the link with `async with` itself (not via a yield fixture):
MCP's connection must be closed by the same asyncio task that opened it, and
pytest-asyncio runs fixture setup and teardown in different tasks.
"""

import pytest

from kitchen.mcp_link import KitchenLink


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    # The server subprocess inherits our environment, so it uses a throwaway DB.
    monkeypatch.setenv("KITCHEN_DB_PATH", str(tmp_path / "pantry.db"))


async def test_pantry_roundtrip_over_mcp():
    async with KitchenLink() as link:
        await link.call("pantry_add", {"items": ["Eggs"]})
        assert "eggs" in await link.call("pantry_list")


async def test_timer_tools_over_mcp():
    async with KitchenLink() as link:
        await link.call("timer_start", {"amount": 1, "unit": "sec", "name": "toast"})
        assert "toast" in await link.call("timer_list")


async def test_bad_timer_returns_text_not_crash():
    async with KitchenLink() as link:
        reply = await link.call("timer_start", {"amount": 0, "unit": "min"})
        assert "greater than zero" in reply


async def test_claude_tools_shape():
    async with KitchenLink() as link:
        tools = await link.claude_tools()
    names = {t["name"] for t in tools}
    for tool in tools:
        assert set(tool) == {"name", "description", "input_schema"}
    assert "pantry_add" in names
    assert "book_find" in names
    assert "timer_check_expired" not in names


async def test_recipes_empty_pantry_message():
    async with KitchenLink() as link:
        reply = await link.call("recipes_from_pantry")
    assert reply == "Your fridge list is empty — add some items first."


async def test_add_reports_items_already_on_list():
    async with KitchenLink() as link:
        await link.call("pantry_add", {"items": ["eggs"]})
        reply = await link.call("pantry_add", {"items": ["Milk", "Eggs"]})
    assert reply == "Added: milk. Already on your list: eggs."


async def test_add_names_items_when_all_already_on_list():
    async with KitchenLink() as link:
        await link.call("pantry_add", {"items": ["milk", "eggs"]})
        reply = await link.call("pantry_add", {"items": ["Milk", "eggs"]})
    assert reply == "Already on your fridge list: milk, eggs."


async def test_add_nothing():
    async with KitchenLink() as link:
        reply = await link.call("pantry_add", {"items": ["  "]})
    assert reply == "Nothing to add."


LASAGNE = {
    "name": "Mum's lasagne",
    "ingredients": [{"name": "Beef mince", "amount": "500g"}, {"name": "Lasagne sheets", "amount": "12"}],
    "method": "Layer and bake.",
}


def book_id(listing: str) -> str:
    return listing.split("[")[1].split("]")[0]


async def test_book_add_list_details_delete():
    async with KitchenLink() as link:
        assert await link.call("book_add", LASAGNE) == "Saved to your recipe book: Mum's lasagne."
        listing = await link.call("book_list")
        assert listing.startswith("1. Mum's lasagne [book:")
        rid = book_id(listing)
        details = await link.call("recipe_details", {"recipe_id": rid})
        assert details == "Mum's lasagne\n\nIngredients:\n- 500g Beef mince\n- 12 Lasagne sheets\n\nMethod:\nLayer and bake."
        assert await link.call("book_add", LASAGNE) == (
            "You already have a recipe called Mum's lasagne — pick another name."
        )
        assert await link.call("book_add", {**LASAGNE, "name": "Empty", "ingredients": []}) == (
            "Not saved: a recipe needs a name, ingredients and a method."
        )
        assert await link.call("book_delete", {"recipe_id": rid}) == "Deleted Mum's lasagne from your recipe book."
        assert (await link.call("book_list")).startswith("Your recipe book is empty")


async def test_book_update_rename_and_clash():
    async with KitchenLink() as link:
        await link.call("book_add", LASAGNE)
        await link.call("book_add", {**LASAGNE, "name": "Toast"})
        listing = await link.call("book_list")
        toast = book_id(listing.splitlines()[1])
        assert await link.call("book_update", {"recipe_id": toast, "name": "MUM'S LASAGNE"}) == (
            "Not changed: you already have a recipe called MUM'S LASAGNE — pick another name."
        )
        assert await link.call("book_update", {"recipe_id": toast, "method": ""}) == (
            "Not changed: a recipe needs a name, ingredients and a method."
        )
        reply = await link.call("book_update", {
            "recipe_id": toast, "name": "Cheese toast",
            "ingredients": [{"name": "Bread", "amount": "2 slices"}, {"name": "Cheddar"}],
        })
        assert reply == "Updated Cheese toast."
        details = await link.call("recipe_details", {"recipe_id": toast})
        assert "- 2 slices Bread\n- Cheddar" in details


async def test_book_made_on_book_recipe():
    async with KitchenLink() as link:
        await link.call("book_add", LASAGNE)
        rid = book_id(await link.call("book_list"))
        assert await link.call("book_made", {"recipe_id": rid}) == "Marked Mum's lasagne as made today."
        assert await link.call("book_save", {"recipe_id": rid}) == "Already in your recipe book: Mum's lasagne."


async def test_stale_book_id():
    async with KitchenLink() as link:
        await link.call("book_add", LASAGNE)
        rid = book_id(await link.call("book_list"))
        await link.call("book_delete", {"recipe_id": rid})
        assert await link.call("recipe_details", {"recipe_id": rid}) == f"No recipe found with id {rid}."
        assert await link.call("book_delete", {"recipe_id": rid}) == "That one isn't in your recipe book."
        assert await link.call("book_made", {"recipe_id": rid}) == "That one isn't in your recipe book."
        assert await link.call("book_update", {"recipe_id": rid, "name": "x"}) == "That one isn't in your recipe book."
        assert await link.call("book_delete", {"recipe_id": "meal:52"}) == "That one isn't in your recipe book."
        assert await link.call("recipe_details", {"recipe_id": "book:abc"}) == "No recipe found with id book:abc."


async def test_staples_tools():
    async with KitchenLink() as link:
        assert (await link.call("staples_list")).startswith(
            "Staples (always assumed in the kitchen): baking powder, black pepper,"
        )
        assert await link.call("staples_add", {"items": ["Rice", "salt"]}) == "Added staples: rice. Already staples: salt."
        assert await link.call("staples_add", {"items": ["salt"]}) == "Already staples: salt."
        assert await link.call("staples_add", {"items": [" "]}) == "Nothing to add."
        assert await link.call("staples_remove", {"item": "Rice"}) == "Removed staple: rice."
        assert await link.call("staples_remove", {"item": "rice"}) == "rice isn't a staple."


async def test_recipes_from_pantry_shows_book_with_empty_fridge():
    async with KitchenLink() as link:
        await link.call("book_add", {
            "name": "Garlic oil", "method": "Warm.",
            "ingredients": [{"name": "garlic"}, {"name": "olive oil"}],
        })
        reply = await link.call("recipes_from_pantry")
    assert reply.startswith("From your recipe book:\n1. Garlic oil [book:")


async def test_book_find():
    async with KitchenLink() as link:
        for name in ("Mum's Lasagne", "Veggie Lasagne"):
            await link.call("book_add", {
                "name": name, "method": "Bake.",
                "ingredients": [{"name": "pasta", "amount": "200g"}],
            })
        one = await link.call("book_find", {"name": "mum lasagne"})
        assert one.startswith("Mum's Lasagne [book:") and "- 200g pasta" in one and "Method:\nBake." in one
        many = await link.call("book_find", {"name": "lasagne"})
        assert many.startswith("Several recipes match:\n1. Mum's Lasagne [book:")
        assert "2. Veggie Lasagne [book:" in many
        assert await link.call("book_find", {"name": "curry"}) == "No recipe called curry in your recipe book."


async def test_staples_add_notes_covered():
    async with KitchenLink() as link:
        assert await link.call("staples_add", {"items": ["Sunflower oil"]}) == (
            "Added staples: sunflower oil (already counted as vegetable oil)."
        )
        assert await link.call("staples_add", {"items": ["chicken stock", "rice", "self raising flour"]}) == (
            "Added staples: chicken stock (already counted as stock cubes), rice, "
            "self raising flour (already counted as plain flour)."
        )
        assert await link.call("staples_add", {"items": ["salt"]}) == "Already staples: salt."
        assert "sunflower oil" in await link.call("staples_list")
