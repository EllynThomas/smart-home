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
