"""The kitchen MCP server: pantry, timers and recipes exposed as MCP tools.

Run with `python -m kitchen.mcp_server` (speaks MCP over stdin/stdout).
Each tool's docstring is the description Claude sees, so keep them short.
"""

import logging

from mcp.server.mcpserver import MCPServer

from kitchen.config import load_settings
from kitchen.pantry import PantryStore, normalise
from kitchen.recipes import MealDB, RecipeServiceError
from kitchen.timers import TimerManager, parse_duration

mcp = MCPServer("kitchen")

_pantry: PantryStore | None = None
timers = TimerManager()
meals = MealDB()

RECIPES_DOWN = "Couldn't reach TheMealDB — try again in a moment."


def pantry() -> PantryStore:
    # Created on first use, so importing this module never touches the disk.
    global _pantry
    if _pantry is None:
        _pantry = PantryStore(load_settings().db_path)
    return _pantry


def _format_seconds(seconds: float) -> str:
    total = round(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


@mcp.tool()
def pantry_add(items: list[str]) -> str:
    """Add items to the fridge list."""
    added = pantry().add(items)
    already = [n for n in dict.fromkeys(normalise(i) for i in items) if n and n not in added]
    if not added and not already:
        return "Nothing to add."
    if not added:
        return f"Already on your fridge list: {', '.join(already)}."
    reply = f"Added: {', '.join(added)}."
    if already:
        reply += f" Already on your list: {', '.join(already)}."
    return reply


@mcp.tool()
def pantry_remove(item: str) -> str:
    """Remove one item from the fridge list."""
    if pantry().remove(item):
        return f"Removed {item.strip().lower()}."
    return f"{item.strip()} isn't on your fridge list."


@mcp.tool()
def pantry_list() -> str:
    """Show what's on the fridge list."""
    items = pantry().list_items()
    if not items:
        return "Your fridge list is empty."
    return "On your fridge list: " + ", ".join(items) + "."


@mcp.tool()
def timer_start(amount: float, unit: str, name: str | None = None) -> str:
    """Start a kitchen timer, e.g. amount=10 unit='min'."""
    try:
        seconds = parse_duration(str(amount), unit)
    except ValueError as e:
        return str(e)
    timer = timers.start(seconds, name)
    return f"Started {timer.name} for {_format_seconds(seconds)}."


@mcp.tool()
def timer_list() -> str:
    """Show running timers and time left."""
    running = timers.list_timers()
    if not running:
        return "No timers running."
    return "\n".join(f"{name}: {_format_seconds(left)} left" for name, left in running)


@mcp.tool()
def timer_cancel(name: str) -> str:
    """Cancel a timer by name."""
    if timers.cancel(name):
        return f"Cancelled {name}."
    return f"There's no timer called {name}."


@mcp.tool()
def timer_check_expired() -> str:
    """Names of timers that just finished (comma-separated), or empty."""
    return ", ".join(timers.pop_expired())


@mcp.tool()
async def recipes_from_pantry() -> str:
    """Suggest meals using fridge-list items; [id] at line end."""
    items = pantry().list_items()
    if not items:
        return "Your fridge list is empty — add some items first."
    try:
        found = await meals.from_pantry(items)
    except RecipeServiceError:
        return RECIPES_DOWN
    if not found:
        return "No recipes found for what's on your fridge list."
    return "\n".join(
        f"{n}. {m.name} (uses: {', '.join(m.matched)}) [{m.id}]"
        for n, m in enumerate(found, start=1)
    )


@mcp.tool()
async def recipe_details(meal_id: str) -> str:
    """Full recipe (ingredients + method) for a meal id."""
    try:
        meal = await meals.details(meal_id)
    except RecipeServiceError:
        return RECIPES_DOWN
    if meal is None:
        return f"No recipe found with id {meal_id}."
    ingredients = "\n".join(f"- {i}" for i in meal.ingredients)
    return f"{meal.name}\n\nIngredients:\n{ingredients}\n\nMethod:\n{meal.instructions}\n\n{meal.url}"


def main() -> None:
    mcp.run(transport="stdio")


# httpx logs every request at INFO; the server's stderr shows up in the
# app's terminal, so keep it to warnings.
logging.getLogger("httpx").setLevel(logging.WARNING)


if __name__ == "__main__":
    main()
