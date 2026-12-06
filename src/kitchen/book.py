"""The recipe book and the staples list: SQLite tables beside the fridge list."""

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from kitchen.matching import ingredient_words, plain_words
from kitchen.pantry import Connection, normalise


@dataclass
class Ingredient:
    name: str
    amount: str = ""


@dataclass
class BookRecipe:
    id: int
    name: str
    ingredients: list[Ingredient]
    method: str
    source: str  # "mealdb" or "own"
    mealdb_id: str | None
    url: str | None
    saved_at: str  # ISO date
    last_made: str | None = field(default=None)


class NameClash(Exception):
    """Another recipe in the book already has this name."""


class InvalidRecipe(Exception):
    """A recipe needs a name, at least one ingredient and a method."""


_COLUMNS = "id, name, method, source, mealdb_id, url, saved_at, last_made"


class RecipeBook:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with Connection(self.db_path) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS book_recipes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reuse: old listings hold ids
                    name TEXT NOT NULL,
                    name_key TEXT NOT NULL UNIQUE,
                    method TEXT NOT NULL,
                    source TEXT NOT NULL,
                    mealdb_id TEXT,
                    url TEXT,
                    saved_at TEXT NOT NULL,
                    last_made TEXT
                );
                CREATE TABLE IF NOT EXISTS book_ingredients (
                    recipe_id INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    amount TEXT NOT NULL
                );
                """
            )

    # -- writing -----------------------------------------------------------

    def add(
        self,
        name: str,
        ingredients: list[Ingredient],
        method: str,
        *,
        source: str = "own",
        mealdb_id: str | None = None,
        url: str | None = None,
        today: date | None = None,
    ) -> BookRecipe:
        name, ingredients, method = _checked(name, ingredients, method)
        saved_at = (today or date.today()).isoformat()
        with Connection(self.db_path) as conn:
            self._check_name_free(conn, name, except_id=None)
            cur = conn.execute(
                "INSERT INTO book_recipes (name, name_key, method, source, mealdb_id, url, saved_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, normalise(name), method, source, mealdb_id, url, saved_at),
            )
            _write_ingredients(conn, cur.lastrowid, ingredients)
            recipe_id = cur.lastrowid
        return self.get(recipe_id)

    def update(
        self,
        recipe_id: int,
        *,
        name: str | None = None,
        ingredients: list[Ingredient] | None = None,
        method: str | None = None,
    ) -> BookRecipe:
        current = self.get(recipe_id)
        if current is None:
            raise KeyError(recipe_id)
        name, ingredients, method = _checked(
            current.name if name is None else name,
            current.ingredients if ingredients is None else ingredients,
            current.method if method is None else method,
        )
        with Connection(self.db_path) as conn:
            self._check_name_free(conn, name, except_id=recipe_id)
            conn.execute(
                "UPDATE book_recipes SET name = ?, name_key = ?, method = ? WHERE id = ?",
                (name, normalise(name), method, recipe_id),
            )
            conn.execute("DELETE FROM book_ingredients WHERE recipe_id = ?", (recipe_id,))
            _write_ingredients(conn, recipe_id, ingredients)
        return self.get(recipe_id)

    def mark_made(self, recipe_id: int, today: date | None = None) -> BookRecipe:
        with Connection(self.db_path) as conn:
            cur = conn.execute(
                "UPDATE book_recipes SET last_made = ? WHERE id = ?",
                ((today or date.today()).isoformat(), recipe_id),
            )
            if not cur.rowcount:
                raise KeyError(recipe_id)
        return self.get(recipe_id)

    def delete(self, recipe_id: int) -> BookRecipe | None:
        recipe = self.get(recipe_id)
        if recipe is not None:
            with Connection(self.db_path) as conn:
                conn.execute("DELETE FROM book_ingredients WHERE recipe_id = ?", (recipe_id,))
                conn.execute("DELETE FROM book_recipes WHERE id = ?", (recipe_id,))
        return recipe

    # -- reading -----------------------------------------------------------

    def get(self, recipe_id: int) -> BookRecipe | None:
        found = self._select("WHERE id = ?", (recipe_id,))
        return found[0] if found else None

    def find_mealdb(self, mealdb_id: str) -> BookRecipe | None:
        found = self._select("WHERE mealdb_id = ?", (mealdb_id,))
        return found[0] if found else None

    def list_all(self) -> list[BookRecipe]:
        return self._select("ORDER BY name_key", ())

    def find_by_name(self, query: str) -> list[BookRecipe]:
        """Recipes whose name has every word of the query, A to Z, matched
        like ingredients (accents, case, plurals). An exact name wins alone."""
        # Compare both as typed (plain words) and with ingredient aliases
        # applied: aliases alone lose words ("oil" -> "vegetable oil",
        # "self raising flour" -> "flour"), plain words alone miss
        # "prawn" -> "Shrimp Scampi".
        wanted = [w for w in (_plain_set(query), ingredient_words(query)) if w]
        if not wanted:
            return []
        found, exact = [], []
        for r in self.list_all():
            have = (_plain_set(r.name), ingredient_words(r.name))
            if any(w <= h for w, h in zip(wanted, have)):
                found.append(r)
            if any(w == h for w, h in zip(wanted, have)):
                exact.append(r)
        return exact or found

    # -- helpers -----------------------------------------------------------

    def _select(self, where: str, params: tuple) -> list[BookRecipe]:
        with Connection(self.db_path) as conn:
            rows = conn.execute(f"SELECT {_COLUMNS} FROM book_recipes {where}", params).fetchall()
            recipes = []
            for rid, name, method, source, mealdb_id, url, saved_at, last_made in rows:
                parts = conn.execute(
                    "SELECT name, amount FROM book_ingredients WHERE recipe_id = ? ORDER BY position",
                    (rid,),
                ).fetchall()
                recipes.append(
                    BookRecipe(rid, name, [Ingredient(n, a) for n, a in parts], method,
                               source, mealdb_id, url, saved_at, last_made)
                )
        return recipes

    @staticmethod
    def _check_name_free(conn, name: str, except_id: int | None) -> None:
        row = conn.execute(
            "SELECT id FROM book_recipes WHERE name_key = ?", (normalise(name),)
        ).fetchone()
        if row and row[0] != except_id:
            raise NameClash(name)


def _plain_set(name: str) -> frozenset[str]:
    return frozenset(plain_words(name).split())


def _checked(name: str, ingredients: list[Ingredient], method: str):
    name, method = " ".join(name.split()), method.strip()
    ingredients = [Ingredient(i.name.strip(), i.amount.strip()) for i in ingredients if i.name.strip()]
    if not name or not method or not ingredients:
        raise InvalidRecipe("A recipe needs a name, ingredients and a method.")
    return name, ingredients, method


def _write_ingredients(conn, recipe_id: int, ingredients: list[Ingredient]) -> None:
    conn.executemany(
        "INSERT INTO book_ingredients (recipe_id, position, name, amount) VALUES (?, ?, ?, ?)",
        [(recipe_id, n, i.name, i.amount) for n, i in enumerate(ingredients)],
    )


class StapleStore:
    """Things always assumed to be in the kitchen; never count as missing."""

    DEFAULTS = (
        "salt", "black pepper", "olive oil", "vegetable oil", "plain flour",
        "sugar", "baking powder", "soy sauce", "vinegar", "tomato puree",
        "stock cubes", "dried herbs", "garlic", "water",
    )

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with Connection(self.db_path) as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'staples'"
            ).fetchone()
            if not exists:
                # Seed only on first creation, so the owner's removals stick.
                conn.execute("CREATE TABLE staples (name TEXT PRIMARY KEY)")
                conn.executemany("INSERT INTO staples (name) VALUES (?)", [(s,) for s in self.DEFAULTS])

    def add(self, items: list[str]) -> list[str]:
        added = []
        with Connection(self.db_path) as conn:
            for name in (normalise(i) for i in items):
                if not name or name in added:
                    continue
                if conn.execute("INSERT OR IGNORE INTO staples (name) VALUES (?)", (name,)).rowcount:
                    added.append(name)
        return added

    def remove(self, item: str) -> bool:
        with Connection(self.db_path) as conn:
            return conn.execute("DELETE FROM staples WHERE name = ?", (normalise(item),)).rowcount > 0

    def list_items(self) -> list[str]:
        with Connection(self.db_path) as conn:
            rows = conn.execute("SELECT name FROM staples ORDER BY name").fetchall()
        return [name for (name,) in rows]
