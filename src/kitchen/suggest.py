"""What can I make? Recipe-book matches first, then new ideas from TheMealDB.

Each line ends with an id for code, not people: [book:<n>] or [meal:<id>].
"""

from kitchen.book import BookRecipe, RecipeBook
from kitchen.matching import missing_for, uses_any
from kitchen.recipes import MealDB, RecipeServiceError

RECIPES_DOWN = "Couldn't reach TheMealDB — try again in a moment."
EMPTY_FRIDGE = "Your fridge list is empty — add some items first."
NOTHING_FOUND = "No recipes found for what's on your fridge list."


def book_matches(
    recipes: list[BookRecipe], fridge: list[str], staples: list[str] = (), max_missing: int = 3
) -> list[tuple[BookRecipe, list[str]]]:
    """Book recipes you can make now, or that are missing at most max_missing
    ingredients and use at least one thing from the fridge. Fewest missing
    first, then most recently made (never made last), then A to Z."""
    found = []
    for recipe in recipes:
        names = [i.name for i in recipe.ingredients]
        missing = missing_for(names, fridge, staples)
        if not missing or (len(missing) <= max_missing and uses_any(names, fridge)):
            found.append((recipe, missing))
    found.sort(key=lambda rm: rm[0].name.lower())
    found.sort(key=lambda rm: rm[0].last_made or "", reverse=True)
    found.sort(key=lambda rm: len(rm[1]))
    return found


async def suggestions(
    book: RecipeBook, fridge: list[str], staples: list[str], meals: MealDB, limit: int = 5
) -> str:
    recipes = book.list_all()
    matches = book_matches(recipes, fridge, staples)
    lines: list[str] = []
    if matches:
        lines.append("From your recipe book:")
        for n, (recipe, missing) in enumerate(matches, start=1):
            note = f" (missing: {', '.join(missing)})" if missing else ""
            lines.append(f"{n}. {recipe.name}{note} [book:{recipe.id}]")
    numbered = len(matches)

    if not fridge:
        return "\n".join(lines) if lines else EMPTY_FRIDGE

    in_book = {r.mealdb_id for r in recipes if r.mealdb_id}
    try:
        found = await meals.from_pantry(fridge, limit=limit + len(in_book))
    except RecipeServiceError:
        return "\n".join(lines + [RECIPES_DOWN])
    ideas = [m for m in found if m.id not in in_book][:limit]
    if ideas:
        lines.append("New ideas:")
        for n, meal in enumerate(ideas, start=numbered + 1):
            lines.append(f"{n}. {meal.name} (uses: {', '.join(meal.matched)}) [meal:{meal.id}]")
    return "\n".join(lines) if lines else NOTHING_FOUND
