# Recipe Book Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A saved recipe book that `recipes` checks first (book recipes you can make or nearly make, then TheMealDB ideas), with save/made/delete/staples commands and Claude tools to add and change your own recipes.

**Architecture:** Two new SQLite tables plus a staples table in the existing fridge-list database (`book.py`), a pure matching module (`matching.py`), and a suggestions builder (`suggest.py`) that merges book matches with TheMealDB results. The MCP server exposes them as tools; the router and app add plain commands. Matching costs 0 tokens.

**Tech Stack:** Python 3.12+, sqlite3, httpx (MockTransport in tests), MCP (`MCPServer`), pytest + pytest-asyncio, uv.

**Spec:** `docs/superpowers/specs/2026-11-29-recipe-book-design.md`

## Global Constraints

- Tests use no network and no API calls; run with `uv run pytest`.
- Matching is plain code; never send the book to Claude to match.
- Book recipes shown when 0 to 3 ingredients are missing; staples never count as missing.
- Default staples, seeded only when the `staples` table is first created: salt, black pepper, olive oil, vegetable oil, plain flour, sugar, baking powder, soy sauce, vinegar, tomato puree, stock cubes, dried herbs, garlic, water.
- TheMealDB "New ideas" search uses fridge-list items only, never staples.
- Recipe ids in tool output end each line as `[book:<n>]` or `[meal:<mealdb id>]`.
- Recipe names are unique, compared with `normalise()` (also on rename).
- MCP tool docstrings stay short (they are what Claude sees).
- No Claude attribution lines in commits.

## Review Focus

1. A `recipe N` / `save N` / `delete N` from an old listing after that book recipe was deleted: replies "No recipe found…", never a crash (Task 5 test `test_stale_book_id`).
2. Own-recipe ingredients from Claude with odd case, spaces and plurals ("  Eggs ", "TOMATOES") still match fridge `egg`, `tomato` (Task 2 test `test_messy_names_match`).
3. TheMealDB down during `recipes`: book section still shown, then the "couldn't reach" line (Task 4 test `test_book_survives_mealdb_down`).
4. Fridge list empty but a book recipe needs only staples: it is still shown (Task 4 test `test_staples_only_recipe_with_empty_fridge`).
5. Same name in different case ("mum's lasagne" vs "Mum's Lasagne") is a clash on add and on rename (Task 3 test `test_name_clash_ignores_case`).

## File Structure

- Create `src/kitchen/matching.py`: ingredient word matching (pure).
- Create `src/kitchen/book.py`: `RecipeBook` and `StapleStore` (SQLite).
- Create `src/kitchen/suggest.py`: builds the combined `recipes` text.
- Modify `src/kitchen/recipes.py`: keep ingredient names and amounts apart.
- Modify `src/kitchen/pantry.py`: rename `_Connection` to `Connection` (now shared).
- Modify `src/kitchen/mcp_server.py`: new tools, `recipes_from_pantry` via `suggest.py`, `recipe_details(recipe_id)`.
- Modify `src/kitchen/router.py`, `src/kitchen/app.py`, `src/kitchen/claude_chat.py`, `README.md`.
- Tests: `tests/test_matching.py`, `tests/test_book.py`, `tests/test_suggest.py` (new); `test_recipes.py`, `test_mcp_server.py`, `test_router.py`, `test_app.py`, `test_claude_chat.py` (extend).

---

### Task 1: Keep TheMealDB ingredient names and amounts apart

**Files:**
- Modify: `src/kitchen/recipes.py` (`MealDetails`, `MealDB.details`)
- Test: `tests/test_recipes.py`

**Interfaces:**
- Produces: `MealDetails.parts: list[tuple[str, str]]` as `(name, amount)` in recipe order, e.g. `("Floury Potatoes", "800g")`. `MealDetails.ingredients` (display strings) unchanged.

- [ ] **Step 1: Write the failing test** `test_details_keeps_name_and_amount_apart`: a MockTransport `lookup.php` reply with `strIngredient1="Floury Potatoes"`, `strMeasure1="800g"`, `strIngredient2="Salt"`, `strMeasure2=""`; assert `meal.parts == [("Floury Potatoes", "800g"), ("Salt", "")]` and `meal.ingredients == ["800g Floury Potatoes", "Salt"]`.
- [ ] **Step 2: Run it, expect FAIL** — `uv run pytest tests/test_recipes.py -k apart -v` → AttributeError `parts`.
- [ ] **Step 3: Add `parts` to `MealDetails` and fill it in `details()`.**
- [ ] **Step 4: Run `uv run pytest tests/test_recipes.py -v`, expect all PASS.**
- [ ] **Step 5: Commit** `feat: keep recipe ingredient names and amounts apart`

### Task 2: Ingredient matching

**Files:**
- Create: `src/kitchen/matching.py`
- Test: `tests/test_matching.py`

**Interfaces:**
- Produces:
  - `ingredient_words(name: str) -> frozenset[str]` — lower-case `[a-z]+` words, each singularised.
  - `covers(a: str, b: str) -> bool` — both word sets non-empty and one is a subset of the other.
  - `missing_for(ingredients: list[str], available: list[str]) -> list[str]` — ingredient names (as given, stripped) not covered by any available name, in order, without duplicates.

Singularise rule (exact): `ies`→`y`; `oes`→`o`; `es` after `s`, `x`, `ch`, `sh` → drop `es`; else a trailing `s` not preceded by `s` → drop it; words of 3 letters or fewer unchanged.

- [ ] **Step 1: Write the failing tests:**

```python
@pytest.mark.parametrize("a, b, expected", [
    ("potato", "floury potatoes", True),
    ("garlic", "garlic clove", True),
    ("chicken", "beef", False),
    ("egg", "eggs", True),
    ("berry", "berries", True),
    ("tomato", "tomatoes", True),
    ("milk", "coconut milk", True),        # accepted looseness
    ("black pepper", "pepper", True),      # accepted looseness
    ("", "salt", False),
])
def test_covers(a, b, expected): assert covers(a, b) is expected

def test_messy_names_match():
    assert missing_for(["  Eggs ", "TOMATOES"], ["egg", "tomato"]) == []

def test_missing_keeps_order_and_dedupes():
    assert missing_for(["Cabbage", "salt", "cabbage", "Spring Onions"], ["salt"]) == ["Cabbage", "Spring Onions"]
```

- [ ] **Step 2: Run `uv run pytest tests/test_matching.py -v`, expect FAIL (module missing).**
- [ ] **Step 3: Implement the three functions in `matching.py`.** Dedupe in `missing_for` by `normalise()` from `kitchen.pantry`.
- [ ] **Step 4: Run the tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: ingredient matching for the recipe book`

### Task 3: Recipe book and staples storage

**Files:**
- Create: `src/kitchen/book.py`
- Modify: `src/kitchen/pantry.py` (rename `_Connection` → `Connection`, update its use)
- Test: `tests/test_book.py`

**Interfaces:**
- Consumes: `Connection`, `normalise` from `kitchen.pantry`.
- Produces:

```python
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
    source: str              # "mealdb" or "own"
    mealdb_id: str | None
    url: str | None
    saved_at: str            # ISO date
    last_made: str | None    # ISO date

class NameClash(Exception): ...
class InvalidRecipe(Exception): ...   # empty name, no ingredients, or empty method

class RecipeBook:
    def __init__(self, db_path: Path): ...
    def add(self, name: str, ingredients: list[Ingredient], method: str, *,
            source: str = "own", mealdb_id: str | None = None,
            url: str | None = None, today: date | None = None) -> BookRecipe
    def get(self, recipe_id: int) -> BookRecipe | None
    def find_mealdb(self, mealdb_id: str) -> BookRecipe | None
    def list_all(self) -> list[BookRecipe]          # A to Z by name
    def update(self, recipe_id: int, *, name: str | None = None,
               ingredients: list[Ingredient] | None = None,
               method: str | None = None) -> BookRecipe   # KeyError if missing
    def mark_made(self, recipe_id: int, today: date | None = None) -> BookRecipe
    def delete(self, recipe_id: int) -> BookRecipe | None

class StapleStore:
    DEFAULTS: tuple[str, ...]    # the Global Constraints list, in that order
    def __init__(self, db_path: Path): ...
    def add(self, items: list[str]) -> list[str]    # newly added, like PantryStore.add
    def remove(self, item: str) -> bool
    def list_items(self) -> list[str]               # A to Z
```

Tables (in the same file as `pantry`): `book_recipes(id INTEGER PRIMARY KEY, name TEXT, name_key TEXT UNIQUE, method, source, mealdb_id, url, saved_at, last_made)`, `book_ingredients(recipe_id, position, name, amount)`, `staples(name TEXT PRIMARY KEY)`. Seed staples only when `staples` did not exist before (check `sqlite_master` first). `update` with `ingredients` replaces the whole list. `add`/`update` raise `NameClash` when another recipe has the same `name_key`, `InvalidRecipe` for empty name/method or no ingredients.

- [ ] **Step 1: Write the failing tests:**
  - `test_add_get_roundtrip` (ingredients keep order and amounts; `saved_at == "2026-11-29"` with `today=date(2026,11,29)`).
  - `test_name_clash_ignores_case`: add "Mum's Lasagne"; `add("mum's lasagne", …)` raises `NameClash`; renaming another recipe to "MUM'S LASAGNE" raises `NameClash`; renaming a recipe to its own name in new case works.
  - `test_invalid_recipe_rejected`: no ingredients / blank method → `InvalidRecipe`; on `update` the stored recipe is unchanged.
  - `test_update_replaces_ingredient_list`.
  - `test_mark_made_and_delete`; `delete` of a missing id returns `None`.
  - `test_find_mealdb`.
  - `test_staples_seeded_once`: new store lists the 14 defaults; remove "soy sauce"; a second `StapleStore` on the same file does not bring it back.
  - `test_staples_add_dedupes` (mirrors `PantryStore` behaviour).
- [ ] **Step 2: Run `uv run pytest tests/test_book.py -v`, expect FAIL.**
- [ ] **Step 3: Rename `_Connection` in `pantry.py`; implement `book.py`.**
- [ ] **Step 4: Run `uv run pytest -q`, expect all PASS (pantry tests included).**
- [ ] **Step 5: Commit** `feat: recipe book and staples storage`

### Task 4: Combined suggestions

**Files:**
- Create: `src/kitchen/suggest.py`
- Test: `tests/test_suggest.py`

**Interfaces:**
- Consumes: `RecipeBook`, `BookRecipe` (Task 3), `missing_for` (Task 2), `MealDB`, `RecipeServiceError` (`recipes.py`).
- Produces:
  - `book_matches(recipes: list[BookRecipe], available: list[str], max_missing: int = 3) -> list[tuple[BookRecipe, list[str]]]` — ordered by fewest missing, then `last_made` newest first (never-made last), then name A to Z.
  - `async def suggestions(book: RecipeBook, fridge: list[str], staples: list[str], meals: MealDB, limit: int = 5) -> str`
  - Module constants `RECIPES_DOWN`, `EMPTY_FRIDGE`, `NOTHING_FOUND` holding the exact strings currently in `mcp_server.py` ("Couldn't reach TheMealDB — try again in a moment.", "Your fridge list is empty — add some items first.", "No recipes found for what's on your fridge list.").

Output of `suggestions` (exact shape; numbering continues across sections):

```
From your recipe book:
1. Mum's lasagne [book:3]
2. Ham hock colcannon (missing: cabbage, spring onions) [book:5]
New ideas:
3. Mustard champ (uses: butter, milk, mustard) [meal:52xxx]
```

Rules: book section omitted when no matches. New ideas from `meals.from_pantry(fridge, limit=limit + len(book_mealdb_ids))`, dropping meals already in the book, then the first `limit`. Fridge empty → no TheMealDB call; if also no book matches return `EMPTY_FRIDGE`. TheMealDB error → book section (if any) followed by `RECIPES_DOWN` (no "New ideas:" header). No book matches and no ideas → `NOTHING_FOUND`.

- [ ] **Step 1: Write the failing tests** (real `RecipeBook` on `tmp_path`; MealDB via `httpx.MockTransport` as in `test_recipes.make_db`):
  - `test_book_first_then_ideas` (exact text above, ids included).
  - `test_more_than_three_missing_hidden`.
  - `test_ordering_missing_then_last_made_then_name`.
  - `test_book_recipe_not_repeated_in_ideas`.
  - `test_staples_never_missing` and `test_staples_not_searched` (assert no request with `i=salt`).
  - `test_staples_only_recipe_with_empty_fridge`: no MealDB requests; book line shown.
  - `test_book_survives_mealdb_down`: handler returns 500; output is book section then `RECIPES_DOWN`.
  - `test_empty_everything` → `EMPTY_FRIDGE`; `test_nothing_found` → `NOTHING_FOUND`.
- [ ] **Step 2: Run `uv run pytest tests/test_suggest.py -v`, expect FAIL.**
- [ ] **Step 3: Implement `suggest.py`.**
- [ ] **Step 4: Run the tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: recipe suggestions start from the recipe book`

### Task 5: MCP tools

**Files:**
- Modify: `src/kitchen/mcp_server.py`
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- Consumes: Tasks 3 and 4.
- Produces (tool name → arguments → reply; `id` is `"book:N"` or `"meal:N"`, a bare number means `meal:`):

| Tool | Args | Replies |
|---|---|---|
| `recipes_from_pantry` | — | `suggestions(...)` output |
| `recipe_details` | `recipe_id: str` | book: name, ingredients (`amount name`), method, url if any; meal: as today; unknown → `No recipe found with id {recipe_id}.` |
| `book_save` | `recipe_id` | `Saved to your recipe book: {name}.` / `Already in your recipe book: {name}.` / `You already have a recipe called {name}.` / `RECIPES_DOWN` |
| `book_add` | `name, ingredients: list[{name, amount}], method` | `Saved to your recipe book: {name}.` / `You already have a recipe called {name} — pick another name.` / `Not saved: a recipe needs a name, ingredients and a method.` |
| `book_update` | `recipe_id, name?, ingredients?, method?` | `Updated {name}.` / same clash and invalid replies with "Not changed" / `That one isn't in your recipe book.` |
| `book_made` | `recipe_id` | `Marked {name} as made today.` (saves a meal first) |
| `book_list` | — | `1. {name} [book:N]` lines A to Z, or `Your recipe book is empty — type 'save <number>' after 'recipes', or ask me to add your own.` |
| `book_delete` | `recipe_id` | `Deleted {name} from your recipe book.` / `That one isn't in your recipe book.` |
| `staples_list` | — | `Staples (always assumed in the kitchen): a, b, c.` |
| `staples_add` | `items: list[str]` | same wording pattern as `pantry_add`, with "staples" (`Added staples: x.` / `Already staples: x.` / `Nothing to add.`) |
| `staples_remove` | `item` | `Removed staple: {item}.` / `{item} isn't a staple.` |

Lazy singletons `book()` and `staples()` like `pantry()`. `RECIPES_DOWN` imported from `suggest.py`.

- [ ] **Step 1: Write the failing tests** over `KitchenLink` (no network: only `book_add` recipes, never `meal:` ids):
  - `test_book_add_list_details_delete`.
  - `test_book_update_rename_and_clash`.
  - `test_book_made_on_book_recipe`.
  - `test_stale_book_id`: delete then `recipe_details`, `book_delete`, `book_made` with the old id → "No recipe found…" / "isn't in your recipe book", no error.
  - `test_staples_tools`.
  - `test_recipes_from_pantry_shows_book_with_empty_fridge` (staples-only recipe; no network because fridge is empty).
  - Update `test_recipes_empty_pantry_message` only if wording changed (it shouldn't).
- [ ] **Step 2: Run `uv run pytest tests/test_mcp_server.py -v`, expect FAIL.**
- [ ] **Step 3: Implement the tools; rename `recipe_details` arg to `recipe_id`.**
- [ ] **Step 4: Run `uv run pytest -q`, expect all PASS except `test_app` lines using `meal_id` (fixed in Task 7).**
- [ ] **Step 5: Commit** `feat: recipe book and staples MCP tools`

### Task 6: Router commands

**Files:**
- Modify: `src/kitchen/router.py`
- Test: `tests/test_router.py`

**Interfaces:**
- Produces `Command` kinds: `book {}`, `save {"n": int}`, `made {"n": int}`, `delete_recipe {"n": int}`, `staples {}`, `staple_add {"items": list[str]}`, `staple_remove {"item": str}`.

- [ ] **Step 1: Add to `MATCHES`:**

```python
("book", Command("book", {})),
("recipe book", Command("book", {})),
("my recipes", Command("book", {})),
("save 3", Command("save", {"n": 3})),
("save recipe 3", Command("save", {"n": 3})),
("made 2", Command("made", {"n": 2})),
("I made 2", Command("made", {"n": 2})),
("I made number 2.", Command("made", {"n": 2})),
("delete recipe 4", Command("delete_recipe", {"n": 4})),
("remove recipe 4", Command("delete_recipe", {"n": 4})),
("staples", Command("staples", {})),
("add staple rice", Command("staple_add", {"items": ["rice"]})),
("add staples rice and pasta", Command("staple_add", {"items": ["rice", "pasta"]})),
("remove staple soy sauce", Command("staple_remove", {"item": "soy sauce"})),
```

and to `GOES_TO_CLAUDE`: `"save me some time"`, `"i made a cake what now"`, `"remove recipe from my book how"`, `"add staple foods to my diet"`.
- [ ] **Step 2: Run `uv run pytest tests/test_router.py -v`, expect the new cases to FAIL.**
- [ ] **Step 3: Add the patterns before the general `add`/`remove`/`cancel` patterns.** `book`, `recipe book`, `my recipes`, `staples` go in `_FIXED`. Staple add/remove reuse `_split_items`, `_strip_article` and the sentence guard.
- [ ] **Step 4: Run the router tests, expect PASS.**
- [ ] **Step 5: Commit** `feat: router commands for the recipe book`

### Task 7: App wiring

**Files:**
- Modify: `src/kitchen/app.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 5 tools, Task 6 command kinds.

Changes: `_RECIPE_ID` accepts `[book:3]` / `[meal:52]` (`\[([\w:]+)\]`); `book` behaves like `recipes` (calls `book_list`, keeps ids); `save`/`made`/`delete_recipe` resolve N against `last_results` exactly as `recipe N` does (same "type 'recipes' first" and out-of-range replies, "type 'recipes' or 'book' first"), then call `book_save` / `book_made` / `book_delete` with `{"recipe_id": ...}`; `recipe N` calls `recipe_details` with `{"recipe_id": ...}`; `staples` / `staple_add` / `staple_remove` call their tools. Footer after a listing with ids: `Type 'recipe <number>' for the full recipe, 'save <number>' to keep one.` (after `recipes`) and `Type 'recipe <number>' for the full recipe.` (after `book`). Help text gains: `book   save 2   made 2   remove recipe 2`, `staples   add staple rice   remove staple rice`, and `Ask me to add or change your own recipes.`

- [ ] **Step 1: Update `RECIPES` fixture ids to `[meal:111]`/`[meal:222]` and the existing assertion to `("recipe_details", {"recipe_id": "meal:222"})`; add tests:**
  - `test_headers_kept_ids_hidden` (book section header and "New ideas:" shown, no `[book:` in output).
  - `test_save_made_delete_use_numbers` (each maps to the right tool and id).
  - `test_save_without_list` and `test_save_out_of_range` (no tool called).
  - `test_book_listing_sets_numbers`.
  - `test_staple_commands_map_args`.
- [ ] **Step 2: Run `uv run pytest tests/test_app.py -v`, expect FAIL.**
- [ ] **Step 3: Implement.** One shared helper resolves N to an id for `recipe`, `save`, `made`, `delete_recipe`.
- [ ] **Step 4: Run `uv run pytest -q`, expect all PASS.**
- [ ] **Step 5: Commit** `feat: recipe book commands in the app`

### Task 8: Claude prompt, token cap, README

**Files:**
- Modify: `src/kitchen/claude_chat.py`, `README.md`
- Test: `tests/test_claude_chat.py`

- [ ] **Step 1: Change the test at `tests/test_claude_chat.py:111` to expect `max_tokens == 1500`; add `test_system_prompt_mentions_recipe_book`** asserting `"book_add"` and `"book_update"` are in `SYSTEM_PROMPT`.
- [ ] **Step 2: Run `uv run pytest tests/test_claude_chat.py -v`, expect FAIL.**
- [ ] **Step 3: Default `max_tokens=1500`; append to `SYSTEM_PROMPT`:** `"The owner has a recipe book. To save their own recipe, split each ingredient into name and amount and call book_add. To change one, read it with recipe_details, then call book_update."`
- [ ] **Step 4: README: add the new commands to the command list and a short "Recipe book" section (staples, 0 to 3 missing, saving your own through Claude). Run `uv run pytest -q`, expect all PASS.**
- [ ] **Step 5: Commit** `feat: Claude can add and change recipe book recipes`

### Task 9: Manual check

- [ ] Run `uv run kitchen` (owner, in a real terminal): `recipes` → `save 1` → `book` → `recipe 1` → `made 1` → ask Claude to add a short own recipe → ask Claude to change it → `recipes` shows it first → `staples`, `remove staple garlic`, `add staple garlic` → `remove recipe 1`. Fix anything found test-first.
