"""Recipe ideas from TheMealDB (free API, no Claude tokens)."""

import asyncio
from dataclasses import dataclass

import httpx

BASE_URL = "https://www.themealdb.com/api/json/v1/1/"


class RecipeServiceError(Exception):
    """TheMealDB couldn't be reached or sent back something unusable."""


@dataclass
class MealSummary:
    id: str
    name: str
    matched: list[str]


@dataclass
class MealDetails:
    id: str
    name: str
    ingredients: list[str]
    instructions: str
    url: str
    parts: list[tuple[str, str]]  # (name, amount), e.g. ("Floury Potatoes", "800g")


def rank_meals(hits: dict[str, list[tuple[str, str]]], limit: int) -> list[MealSummary]:
    """Combine per-ingredient results: most matched ingredients first; ties go
    to meals using rarer ingredients, then A-Z.

    Rarity is the idea behind IDF (inverse document frequency) in search:
    matching "chicken" (in few meals) says more than matching "milk" (in
    hundreds), so each matched ingredient scores 1 / (number of meals with it).
    """
    meals: dict[str, MealSummary] = {}
    for ingredient, found in hits.items():
        for meal_id, name in found:
            meal = meals.setdefault(meal_id, MealSummary(meal_id, name, []))
            meal.matched.append(ingredient)

    def rarity(meal: MealSummary) -> float:
        return sum(1 / len(hits[i]) for i in meal.matched)

    ranked = sorted(meals.values(), key=lambda m: (-len(m.matched), -rarity(m), m.name))
    return ranked[:limit]


class MealDB:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=10)
        self._cache: dict[str, list[tuple[str, str]]] = {}

    async def _get(self, endpoint: str, **params: str) -> list[dict] | None:
        try:
            response = await self._client.get(BASE_URL + endpoint, params=params)
            response.raise_for_status()
            return response.json()["meals"]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            raise RecipeServiceError("Couldn't reach the recipe service.") from e

    async def by_ingredient(self, ingredient: str) -> list[tuple[str, str]]:
        key = ingredient.strip().lower()
        if key not in self._cache:
            meals = await self._get("filter.php", i=key.replace(" ", "_"))
            self._cache[key] = [(m["idMeal"], m["strMeal"]) for m in meals or []]
        return self._cache[key]

    async def details(self, meal_id: str) -> MealDetails | None:
        meals = await self._get("lookup.php", i=meal_id)
        if not meals:
            return None
        meal = meals[0]
        ingredients, parts = [], []
        for n in range(1, 21):
            ingredient = (meal.get(f"strIngredient{n}") or "").strip()
            measure = (meal.get(f"strMeasure{n}") or "").strip()
            if ingredient:
                ingredients.append(f"{measure} {ingredient}".strip())
                parts.append((ingredient, measure))
        return MealDetails(
            id=meal["idMeal"],
            name=meal["strMeal"],
            ingredients=ingredients,
            instructions=meal.get("strInstructions") or "",
            url=f"https://www.themealdb.com/meal/{meal['idMeal']}",
            parts=parts,
        )

    async def from_pantry(self, items: list[str], limit: int = 5) -> list[MealSummary]:
        if not items:
            return []
        # Ask about every ingredient at once rather than one after another.
        results = await asyncio.gather(*(self.by_ingredient(i) for i in items))
        return rank_meals(dict(zip(items, results)), limit)
