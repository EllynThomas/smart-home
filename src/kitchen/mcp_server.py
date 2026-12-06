"""The kitchen MCP server: pantry, timers, recipes and the recipe book as MCP tools.

Run with `python -m kitchen.mcp_server` (speaks MCP over stdin/stdout).
Each tool's docstring is the description Claude sees, so keep them short.
"""

import logging

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from kitchen.book import BookRecipe, Ingredient, InvalidRecipe, NameClash, RecipeBook, StapleStore
from kitchen.config import load_settings
from kitchen.matching import contains
from kitchen.pantry import PantryStore, normalise
from kitchen.recipes import MealDB, RecipeServiceError
from kitchen.suggest import RECIPES_DOWN, suggestions
from kitchen.timers import TimerManager, parse_duration

mcp = MCPServer("kitchen")

_pantry: PantryStore | None = None
_book: RecipeBook | None = None
_staples: StapleStore | None = None
timers = TimerManager()
meals = MealDB()

NOT_IN_BOOK = "That one isn't in your recipe book."
INVALID = "a recipe needs a name, ingredients and a method."


def pantry() -> PantryStore:
    # Created on first use, so importing this module never touches the disk.
    global _pantry
    if _pantry is None:
        _pantry = PantryStore(load_settings().db_path)
    return _pantry


def book() -> RecipeBook:
    global _book
    if _book is None:
        _book = RecipeBook(load_settings().db_path)
    return _book


def staples() -> StapleStore:
    global _staples
    if _staples is None:
        _staples = StapleStore(load_settings().db_path)
    return _staples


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
    """Meals to make: recipe-book matches first, then new ideas. [id] at line end."""
    return await suggestions(book(), pantry().list_items(), staples().list_items(), meals)


def _parse_id(recipe_id: str) -> tuple[str, str] | None:
    """'book:12' -> ('book', '12'); 'meal:52' or bare '52' -> ('meal', '52')."""
    kind, _, value = recipe_id.strip().rpartition(":")
    kind = kind or "meal"
    if kind in ("book", "meal") and value.isdigit():
        return kind, value
    return None


def _book_recipe(recipe_id: str) -> BookRecipe | None:
    parsed = _parse_id(recipe_id)
    if parsed and parsed[0] == "book":
        return book().get(int(parsed[1]))
    return None


def _show(recipe: BookRecipe) -> str:
    ingredients = "\n".join(f"- {f'{i.amount} ' if i.amount else ''}{i.name}" for i in recipe.ingredients)
    text = f"{recipe.name}\n\nIngredients:\n{ingredients}\n\nMethod:\n{recipe.method}"
    return f"{text}\n\n{recipe.url}" if recipe.url else text


@mcp.tool()
async def recipe_details(recipe_id: str) -> str:
    """Full recipe (ingredients + method) for a book: or meal: id."""
    parsed = _parse_id(recipe_id)
    if parsed is None:
        return f"No recipe found with id {recipe_id}."
    if parsed[0] == "book":
        recipe = book().get(int(parsed[1]))
        return _show(recipe) if recipe else f"No recipe found with id {recipe_id}."
    try:
        meal = await meals.details(parsed[1])
    except RecipeServiceError:
        return RECIPES_DOWN
    if meal is None:
        return f"No recipe found with id {recipe_id}."
    ingredients = "\n".join(f"- {i}" for i in meal.ingredients)
    return f"{meal.name}\n\nIngredients:\n{ingredients}\n\nMethod:\n{meal.instructions}\n\n{meal.url}"


async def _save(recipe_id: str) -> BookRecipe | str:
    """The book recipe for this id, saving a meal: first. A str is a reply."""
    parsed = _parse_id(recipe_id)
    if parsed is None:
        return f"No recipe found with id {recipe_id}."
    if parsed[0] == "book":
        return book().get(int(parsed[1])) or NOT_IN_BOOK
    if existing := book().find_mealdb(parsed[1]):
        return existing
    try:
        meal = await meals.details(parsed[1])
    except RecipeServiceError:
        return RECIPES_DOWN
    if meal is None:
        return f"No recipe found with id {recipe_id}."
    try:
        return book().add(
            meal.name,
            [Ingredient(name, amount) for name, amount in meal.parts],
            meal.instructions.strip() or f"See {meal.url}",
            source="mealdb",
            mealdb_id=meal.id,
            url=meal.url,
        )
    except NameClash:
        return f"You already have a recipe called {meal.name}."


@mcp.tool()
async def book_save(recipe_id: str) -> str:
    """Save a meal: id into the recipe book."""
    parsed = _parse_id(recipe_id)
    already = _book_recipe(recipe_id)
    if already is None and parsed and parsed[0] == "meal":
        already = book().find_mealdb(parsed[1])
    if already:
        return f"Already in your recipe book: {already.name}."
    result = await _save(recipe_id)
    return result if isinstance(result, str) else f"Saved to your recipe book: {result.name}."


class IngredientIn(BaseModel):
    name: str
    amount: str = ""


def _ingredients(items: list[IngredientIn] | None) -> list[Ingredient] | None:
    return None if items is None else [Ingredient(i.name, i.amount) for i in items]


def _clash(name: str) -> str:
    return f"already have a recipe called {' '.join(name.split())} — pick another name."


@mcp.tool()
def book_add(name: str, ingredients: list[IngredientIn], method: str) -> str:
    """Save the owner's own recipe. Ingredients as {name, amount}."""
    try:
        recipe = book().add(name, _ingredients(ingredients), method)
    except NameClash:
        return f"You {_clash(name)}"
    except InvalidRecipe:
        return f"Not saved: {INVALID}"
    return f"Saved to your recipe book: {recipe.name}."


@mcp.tool()
def book_update(
    recipe_id: str,
    name: str | None = None,
    ingredients: list[IngredientIn] | None = None,
    method: str | None = None,
) -> str:
    """Change a book: recipe. Ingredients replace the whole list."""
    recipe = _book_recipe(recipe_id)
    if recipe is None:
        return NOT_IN_BOOK
    try:
        recipe = book().update(recipe.id, name=name, ingredients=_ingredients(ingredients), method=method)
    except NameClash:
        return f"Not changed: you {_clash(name)}"
    except InvalidRecipe:
        return f"Not changed: {INVALID}"
    return f"Updated {recipe.name}."


@mcp.tool()
async def book_made(recipe_id: str) -> str:
    """Mark a recipe as made today (saves a meal: id first)."""
    result = await _save(recipe_id)
    if isinstance(result, str):
        return result
    return f"Marked {book().mark_made(result.id).name} as made today."


@mcp.tool()
def book_list() -> str:
    """Every recipe in the book, A to Z. [id] at line end."""
    recipes = book().list_all()
    if not recipes:
        return "Your recipe book is empty — type 'save <number>' after 'recipes', or ask me to add your own."
    return "\n".join(f"{n}. {r.name} [book:{r.id}]" for n, r in enumerate(recipes, start=1))


@mcp.tool()
def book_find(name: str) -> str:
    """Find a book recipe by name; one match gives the full recipe."""
    found = book().find_by_name(name)
    if not found:
        return f"No recipe called {' '.join(name.split())} in your recipe book."
    if len(found) == 1:
        recipe = found[0]
        title, rest = _show(recipe).split("\n", 1)
        return f"{title} [book:{recipe.id}]\n{rest}"
    lines = (f"{n}. {r.name} [book:{r.id}]" for n, r in enumerate(found, start=1))
    return "Several recipes match:\n" + "\n".join(lines)


@mcp.tool()
def book_delete(recipe_id: str) -> str:
    """Delete a book: recipe."""
    recipe = _book_recipe(recipe_id)
    if recipe is None:
        return NOT_IN_BOOK
    book().delete(recipe.id)
    return f"Deleted {recipe.name} from your recipe book."


@mcp.tool()
def staples_list() -> str:
    """Staples: always assumed in the kitchen."""
    return f"Staples (always assumed in the kitchen): {', '.join(staples().list_items())}."


def _with_cover(name: str, existing: list[str]) -> str:
    """'sunflower oil' -> 'sunflower oil (already counted as vegetable oil)'
    when an existing staple already covers it in recipe matching."""
    cover = next((s for s in existing if contains(s, name)), None)
    return f"{name} (already counted as {cover})" if cover else name


@mcp.tool()
def staples_add(items: list[str]) -> str:
    """Add staples."""
    before = staples().list_items()  # A to Z; names added together don't cover each other
    added = staples().add(items)
    already = [n for n in dict.fromkeys(normalise(i) for i in items) if n and n not in added]
    if not added and not already:
        return "Nothing to add."
    parts = []
    if added:
        parts.append(f"Added staples: {', '.join(_with_cover(n, before) for n in added)}.")
    if already:
        parts.append(f"Already staples: {', '.join(already)}.")
    return " ".join(parts)


@mcp.tool()
def staples_remove(item: str) -> str:
    """Remove a staple."""
    name = normalise(item)
    if staples().remove(item):
        return f"Removed staple: {name}."
    return f"{name} isn't a staple."


def main() -> None:
    mcp.run(transport="stdio")


# httpx logs every request at INFO; the server's stderr shows up in the
# app's terminal, so keep it to warnings.
logging.getLogger("httpx").setLevel(logging.WARNING)


if __name__ == "__main__":
    main()
