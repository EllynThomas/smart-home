# Recipe Book Follow-ups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plain-text Claude replies, a `book_find` tool, and an "already counted as" note when adding a covered staple.

**Architecture:** Three independent edits to the existing kitchen package: a text cleanup in `claude_chat.py`, a name lookup on `RecipeBook` exposed as an MCP tool, and a wording change in the `staples_add` MCP tool using `matching.contains`.

**Tech Stack:** Python, FastMCP, SQLite, pytest + pytest-asyncio, run with `uv run pytest`.

**Spec:** `docs/superpowers/specs/2026-12-06-recipe-book-followups-design.md`

## Global Constraints

- No change to recipe matching or suggestion logic (`matching.py` rules, `suggest.py`).
- No new terminal commands.
- `staples_add` still saves every new name; the note is wording only.
- Commit messages: no co-author / Claude attribution lines.

## Review Focus

- Query equal to one recipe's full name while other names also contain it ("Lasagne" vs "Veggie Lasagne") → that exact recipe is returned in full. Test in Task 2.
- Query with accents / different case / plural ("Crème brûlées") → still finds "Creme Brulee". Test in Task 2.
- Blank query → "not in your book" reply, never the whole book. Test in Task 2.
- Answer containing `__init__` or a `#` mid-line (e.g. "Gas mark #4") → left untouched. Test in Task 1.
- Exact duplicate staple ("salt" when "salt" exists) → keeps "Already staples: salt.", no "counted as" note. Test in Task 3.

---

### Task 1: Plain-text Claude replies

**Files:**
- Modify: `src/kitchen/claude_chat.py` (`SYSTEM_PROMPT`, new `plain_text`, `_final_text`)
- Test: `tests/test_claude_chat.py`

**Interfaces:**
- Produces: `plain_text(text: str) -> str` in `kitchen.claude_chat`.

- [ ] **Step 1: Write the failing tests**

```python
from kitchen.claude_chat import plain_text

def test_plain_text_strips_bold_and_headings():
    assert plain_text("## Pancakes\n**Mix** the flour\n- eggs") == "Pancakes\nMix the flour\n- eggs"

def test_plain_text_leaves_other_marks():
    assert plain_text("Call __init__ at gas mark #4") == "Call __init__ at gas mark #4"

async def test_answer_is_plain_text():
    chat, _, _ = make_chat([reply([text("# Tip\n**Salt** the water")])])
    answer, _ = await chat.ask("tip?")
    assert answer == "Tip\nSalt the water"

def test_system_prompt_asks_for_plain_text():
    assert "plain text" in SYSTEM_PROMPT and "markdown" in SYSTEM_PROMPT
```

- [ ] **Step 2: Run and confirm they fail**

Run: `uv run pytest tests/test_claude_chat.py -v`
Expected: ImportError for `plain_text` (whole file errors).

- [ ] **Step 3: Implement**

`plain_text`: remove every `**`; strip leading `#`s plus following spaces at the start of each line (regex `^#+\s*`, multiline). Call it on the joined text inside `_final_text` before the empty check. Append to `SYSTEM_PROMPT`: "Replies show in a plain terminal: use plain text, no markdown."

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_claude_chat.py -v` — Expected: all PASS.

- [ ] **Step 5: Commit**

`git commit -am "feat: Claude replies in plain text"`

---

### Task 2: `book_find` tool

**Files:**
- Modify: `src/kitchen/book.py` (new `RecipeBook.find_by_name`)
- Modify: `src/kitchen/mcp_server.py` (new tool `book_find`)
- Modify: `src/kitchen/claude_chat.py` (`SYSTEM_PROMPT`)
- Test: `tests/test_book.py`, `tests/test_mcp_server.py`, `tests/test_claude_chat.py`

**Interfaces:**
- Consumes: `matching.ingredient_words(name) -> frozenset[str]` (accents dropped, lower case, singular, aliases).
- Produces: `RecipeBook.find_by_name(query: str) -> list[BookRecipe]`; MCP tool `book_find(name: str) -> str`.

- [ ] **Step 1: Write failing book tests** (`tests/test_book.py`, reuse its existing `add` helper style)

```python
def test_find_by_name_loose(tmp_path):
    b = RecipeBook(tmp_path / "db")
    b.add("Mum's Lasagne", [Ingredient("pasta")], "Bake.")
    b.add("Veggie Lasagne", [Ingredient("pasta")], "Bake.")
    b.add("Crème Brûlée", [Ingredient("cream")], "Set.")
    assert [r.name for r in b.find_by_name("lasagnes")] == ["Mum's Lasagne", "Veggie Lasagne"]
    assert [r.name for r in b.find_by_name("creme brulees")] == ["Crème Brûlée"]
    assert b.find_by_name("  ") == []
    assert b.find_by_name("curry") == []

def test_find_by_name_exact_wins(tmp_path):
    b = RecipeBook(tmp_path / "db")
    b.add("Lasagne", [Ingredient("pasta")], "Bake.")
    b.add("Veggie Lasagne", [Ingredient("pasta")], "Bake.")
    assert [r.name for r in b.find_by_name("LASAGNE")] == ["Lasagne"]
```

- [ ] **Step 2: Run** `uv run pytest tests/test_book.py -v` — Expected: FAIL, no attribute `find_by_name`.

- [ ] **Step 3: Implement `find_by_name`**

Empty word set → `[]`. Match = query words ⊆ recipe-name words (via `ingredient_words`). If any match's words equal the query's words exactly, return only those. Result in A-to-Z order (filter `list_all()`; books are small).

- [ ] **Step 4: Run** `uv run pytest tests/test_book.py -v` — Expected: PASS.

- [ ] **Step 5: Write failing MCP test** (`tests/test_mcp_server.py`)

```python
async def test_book_find():
    async with KitchenLink() as link:
        for name in ("Mum's Lasagne", "Veggie Lasagne"):
            await link.call("book_add", {"name": name, "method": "Bake.", "ingredients": [{"name": "pasta", "amount": "200g"}]})
        one = await link.call("book_find", {"name": "mum lasagne"})
        assert one.startswith("Mum's Lasagne [book:") and "- 200g pasta" in one and "Method:\nBake." in one
        many = await link.call("book_find", {"name": "lasagne"})
        assert many.startswith("Several recipes match:\n1. Mum's Lasagne [book:")
        assert "2. Veggie Lasagne [book:" in many
        assert await link.call("book_find", {"name": "curry"}) == "No recipe called curry in your recipe book."
```

Also add `"book_find"` to the expected names in `test_claude_tools_shape` if it checks an exact set.

- [ ] **Step 6: Run** `uv run pytest tests/test_mcp_server.py -v` — Expected: FAIL (unknown tool).

- [ ] **Step 7: Implement `book_find(name: str) -> str`**

Docstring: "Find a book recipe by name; one match gives the full recipe." One match: `_show(recipe)` with ` [book:N]` appended to its first line (the name). Several: `"Several recipes match:\n"` + numbered `"{n}. {name} [book:{id}]"` lines (same format as `book_list`). None: `f"No recipe called {' '.join(name.split())} in your recipe book."`

- [ ] **Step 8: Prompt.** In `SYSTEM_PROMPT`, change "To change one, read it with recipe_details" to "When the owner names a book recipe, look it up with book_find. To change one, read it with book_find, then call book_update." Extend `test_system_prompt_mentions_recipe_book` with `assert "book_find" in SYSTEM_PROMPT`.

- [ ] **Step 9: Run** `uv run pytest -v` — Expected: all PASS.

- [ ] **Step 10: Commit** `git commit -am "feat: Claude finds book recipes by name"`

---

### Task 3: "Already counted as" note for staples

**Files:**
- Modify: `src/kitchen/mcp_server.py` (`staples_add`)
- Test: `tests/test_mcp_server.py` (`test_staples_tools` stays as is; add a new test)

**Interfaces:**
- Consumes: `matching.contains(staple: str, ingredient: str) -> bool`.

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run** `uv run pytest tests/test_mcp_server.py::test_staples_add_notes_covered -v` — Expected: FAIL on wording.

- [ ] **Step 3: Implement**

Read `staples().list_items()` **before** adding. For each added name, the first existing staple (A to Z) with `contains(existing, name)` gives the note ` (already counted as {existing})`. Names added in the same call don't count each other. Rest of the reply unchanged.

- [ ] **Step 4: Run** `uv run pytest -v` — Expected: all PASS (including unchanged `test_staples_tools`).

- [ ] **Step 5: Commit** `git commit -am "feat: note when a new staple is already counted"`
