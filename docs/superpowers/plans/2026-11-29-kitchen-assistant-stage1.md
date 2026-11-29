# Kitchen Assistant Stage 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A typed terminal kitchen assistant: fridge list, timers, TheMealDB recipe ideas (all 0 tokens), and general questions answered by Claude Haiku, with kitchen tools served from our own MCP server.

**Architecture:** All kitchen logic lives in an MCP server (`kitchen.mcp_server`, FastMCP, stdio). The terminal app is an MCP client: a conservative rule-based router calls MCP tools directly for known commands; everything else goes to Claude with the MCP tools offered as Claude tools. The app polls a timer tool once a second to print alerts.

**Tech Stack:** Python ≥3.12, `uv`, `mcp` (official SDK), `anthropic`, `httpx`, `python-dotenv`, `prompt_toolkit`, `pytest`, `pytest-asyncio`.

**Spec:** `docs/superpowers/specs/2026-11-29-kitchen-assistant-design.md`

## Global Constraints

- **Working style:** before starting each task, explain to the owner what the task builds, why, and any decision inside it; discuss and adjust before writing code. Explain MCP / Claude API concepts as they first appear.
- No Claude attribution lines in commits or PRs.
- Python ≥3.12; must stay portable to Linux / Raspberry Pi (no Windows-only APIs; use `pathlib`).
- Plain router commands must **never** call Claude.
- Claude defaults: model `claude-haiku-5-5`, `max_tokens` 400, history 3 exchanges, system prompt + tools marked `cache_control: {"type": "ephemeral"}`.
- TheMealDB base URL `https://www.themealdb.com/api/json/v1/1/` (free key `1`); one ingredient per `filter.php?i=` call; details via `lookup.php?i=<id>`.
- Config from `.env`: `ANTHROPIC_API_KEY`, `KITCHEN_MODEL`, `KITCHEN_DB_PATH` (default `data/pantry.db`), `KITCHEN_HISTORY_TURNS` (default 3). `.env` and `data/` are gitignored; `.env.example` committed.
- Tests never hit the network or the real Claude API.
- When unsure of a current `mcp` / `anthropic` API, check docs via context7 before writing it.

## Review Focus

1. **Router stealing questions** — "add salt to soup, is that ok?" or "what can I make with tofu?" must go to Claude, not the list/recipe commands. Pinned in Task 5.
2. **Repeat / missing items** — "add Milk" twice keeps one `milk`; "remove eggs" when absent says so instead of silently succeeding. Pinned in Task 1.
3. **Empty pantry or no matches** — `recipes` with an empty list makes no HTTP calls and says the list is empty; TheMealDB's `{"meals": null}` means no matches, not a crash. Pinned in Task 3.
4. **Bad recipe number** — `recipe 7` with 5 results, or before any search, gives a friendly message. Pinned in Task 7.
5. **Odd timer durations** — `timer 0 min` / negative rejected; `timer 1.5 min` and `timer 90 sec` accepted. Pinned in Task 2.

---

## File Structure

```
pyproject.toml            uv project, deps, pytest config
.env.example
src/kitchen/
  __init__.py
  __main__.py             `python -m kitchen` → app.main()
  config.py               Settings dataclass loaded from env
  pantry.py               PantryStore (SQLite)
  timers.py               parse_duration, TimerManager
  recipes.py              MealDB client + rank_meals
  mcp_server.py           FastMCP server exposing the tools
  mcp_link.py             KitchenLink: launches server, calls tools, exports Claude tool schemas
  router.py               route(line) -> Command | None
  claude_chat.py          ClaudeChat: history, caching, tool loop, TokenMeter
  app.py                  terminal loop, timer alerts, command dispatch
tests/
  test_pantry.py  test_timers.py  test_recipes.py
  test_mcp_server.py  test_router.py  test_claude_chat.py  test_app.py
```

---

### Task 1: Project setup + pantry store

**Files:**
- Create: `pyproject.toml`, `.env.example`, `src/kitchen/__init__.py`, `src/kitchen/config.py`, `src/kitchen/pantry.py`
- Modify: `.gitignore` (add `data/`, `.venv/`, `__pycache__/`)
- Test: `tests/test_pantry.py`

**Interfaces:**
- Produces:
  - `Settings` dataclass: `api_key: str | None`, `model: str`, `db_path: Path`, `history_turns: int`; `load_settings() -> Settings` (calls `dotenv.load_dotenv()`).
  - `PantryStore(db_path: Path)` — creates parent dir + table on init.
    - `add(items: list[str]) -> list[str]` returns names newly added (normalised).
    - `remove(item: str) -> bool` False if not present.
    - `list_items() -> list[str]` alphabetical.
  - `normalise(item: str) -> str`: strip, lower-case, collapse internal whitespace.

- [ ] **Step 1:** Install uv (`winget install astral-sh.uv`), then `uv init --package --name kitchen`, adjust to `src/` layout; `uv add mcp anthropic httpx python-dotenv prompt_toolkit`; `uv add --dev pytest pytest-asyncio`. Set `[tool.pytest.ini_options] asyncio_mode = "auto"`. Verify: `uv run python -c "import mcp, anthropic"` exits 0.
- [ ] **Step 2: Write failing tests** in `tests/test_pantry.py` using `tmp_path`:
  - `test_add_normalises_and_dedupes`: `add(["Milk", " milk ", "Red  Pepper"])` returns `["milk", "red pepper"]`; `list_items() == ["milk", "red pepper"]`.
  - `test_add_existing_returns_empty`: second `add(["milk"])` returns `[]`.
  - `test_remove_present_and_absent`: `remove("MILK") is True`, then `remove("milk") is False`.
  - `test_persists_across_instances`: new `PantryStore` on same path sees items.
- [ ] **Step 3:** Run `uv run pytest tests/test_pantry.py -v` → FAIL (import error).
- [ ] **Step 4:** Implement `config.py` and `pantry.py` (stdlib `sqlite3`, table `pantry(name TEXT PRIMARY KEY)`, `INSERT OR IGNORE`).
- [ ] **Step 5:** Run tests → PASS.
- [ ] **Step 6:** Commit `feat: project setup and pantry store`.

### Task 2: Timers

**Files:**
- Create: `src/kitchen/timers.py`
- Test: `tests/test_timers.py`

**Interfaces:**
- Produces:
  - `parse_duration(amount: str, unit: str) -> float` seconds. Units (case-insensitive): `s, sec, secs, second, seconds`, `m, min, mins, minute, minutes`, `h, hr, hrs, hour, hours`. Raises `ValueError` for unknown unit or amount ≤ 0.
  - `Timer` dataclass: `name: str`, `ends_at: float`.
  - `TimerManager(clock: Callable[[], float] = time.monotonic)`
    - `start(seconds: float, name: str | None = None) -> Timer` — default names `timer 1`, `timer 2`…; starting a name already in use replaces it.
    - `list_timers() -> list[tuple[str, float]]` (name, seconds remaining), soonest first.
    - `cancel(name: str) -> bool`.
    - `pop_expired() -> list[str]` names finished, removed from manager.

- [ ] **Step 1: Write failing tests** (fake clock via a mutable list/lambda):
  - `test_parse_duration_units`: `("10","min")→600`, `("90","sec")→90`, `("1.5","min")→90`, `("2","HR")→7200`.
  - `test_parse_duration_rejects`: `("0","min")`, `("-1","min")`, `("5","weeks")` raise `ValueError`.
  - `test_default_names_and_list_order`: start 600 then 60 → list `[("timer 2", 60), ("timer 1", 600)]`.
  - `test_pop_expired_once`: start 60 "pasta"; advance 61 → `["pasta"]`; again → `[]`.
  - `test_cancel`: `cancel("pasta")` True, then False.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `timers.py`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: timer manager and duration parsing`.

### Task 3: TheMealDB recipes

**Files:**
- Create: `src/kitchen/recipes.py`
- Test: `tests/test_recipes.py`

**Interfaces:**
- Produces:
  - `MealSummary` dataclass: `id: str`, `name: str`, `matched: list[str]`.
  - `MealDetails` dataclass: `id`, `name`, `ingredients: list[str]` (e.g. `"200g spaghetti"`), `instructions: str`, `url: str` (`https://www.themealdb.com/meal/<id>`).
  - `MealDB(client: httpx.AsyncClient | None = None)` — per-session in-memory cache keyed by ingredient.
    - `async by_ingredient(ingredient: str) -> list[tuple[str, str]]` (id, name); `{"meals": null}` → `[]`. Ingredient sent with spaces → underscores.
    - `async details(meal_id: str) -> MealDetails | None`; builds ingredients from `strIngredient1..20` + `strMeasure1..20`, skipping blanks.
    - `async from_pantry(items: list[str], limit: int = 5) -> list[MealSummary]`.
  - `rank_meals(hits: dict[str, list[tuple[str, str]]], limit: int) -> list[MealSummary]` — pure; sort by number of matched ingredients desc, then name asc.
  - `RecipeServiceError(Exception)` raised on network/HTTP errors.

- [ ] **Step 1: Write failing tests** using `httpx.MockTransport`:
  - `test_rank_meals_orders_by_overlap`: hits `{"chicken": [("1","A"),("2","B")], "rice": [("2","B")]}` → `[B(matched=[chicken,rice]), A(matched=[chicken])]`.
  - `test_null_meals_is_empty`: transport returns `{"meals": null}` → `by_ingredient("unicorn") == []`.
  - `test_empty_pantry_no_requests`: `from_pantry([])` returns `[]` and the transport handler was never called.
  - `test_cache_avoids_repeat_calls`: two `by_ingredient("chicken")` → handler called once.
  - `test_details_parses_ingredients`: fixture meal with `strIngredient1="Spaghetti"`, `strMeasure1="200g"`, `strIngredient2=""` → `ingredients == ["200g Spaghetti"]`.
  - `test_network_error_raises_service_error`: transport raises `httpx.ConnectError` → `RecipeServiceError`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `recipes.py` (10 s timeout).
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: TheMealDB recipe search and ranking`.

### Task 4: MCP server + client link

**Files:**
- Create: `src/kitchen/mcp_server.py`, `src/kitchen/mcp_link.py`
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- Consumes: `PantryStore`, `TimerManager`, `parse_duration`, `MealDB` (Tasks 1–3).
- Produces:
  - `mcp_server.py`: `mcp = FastMCP("kitchen")`; `main()` runs stdio. DB path from `KITCHEN_DB_PATH`. Tools (all return short human-readable `str`, and errors are returned as text, not raised):
    - `pantry_add(items: list[str])`, `pantry_remove(item: str)`, `pantry_list()`
    - `timer_start(amount: float, unit: str, name: str | None = None)`, `timer_list()`, `timer_cancel(name: str)`, `timer_check_expired()` (comma-separated names or `""`)
    - `recipes_from_pantry()` — numbered list `1. Name (uses: a, b)`; empty pantry → `"Your fridge list is empty — add some items first."`
    - `recipe_details(meal_id: str)`
    - `timer_start` calls `parse_duration(str(amount), unit)`; `ValueError` → returned as text. `RecipeServiceError` → `"Couldn't reach TheMealDB — try again in a moment."`
    - Each tool has a one-line docstring (this is the description Claude sees — keep it short to save tokens).
  - `mcp_link.py`: `class KitchenLink` (async context manager) launching `python -m kitchen.mcp_server` via `StdioServerParameters` with `sys.executable` and the current env.
    - `async call(tool: str, args: dict | None = None) -> str` — joins text content.
    - `async claude_tools() -> list[dict]` — `[{"name", "description", "input_schema"}]` from `list_tools()`, excluding `timer_check_expired`.
  - `recipes_from_pantry` also needs the IDs for `recipe <n>`: return the IDs in the text as `[id]` at line end, e.g. `1. Teriyaki Chicken (uses: chicken, rice) [52772]`. The app parses the IDs; Claude can pass them to `recipe_details`.

- [ ] **Step 1: Write failing integration test** (`KITCHEN_DB_PATH` set to `tmp_path` via `monkeypatch.setenv` before opening the link):
  - `test_pantry_roundtrip_over_mcp`: `call("pantry_add", {"items": ["Eggs"]})` then `call("pantry_list")` contains `"eggs"`.
  - `test_timer_tools_over_mcp`: `timer_start` 1 sec "toast" → `timer_list` contains `"toast"`.
  - `test_claude_tools_shape`: every entry has `name`, `description`, `input_schema`; `timer_check_expired` absent; `pantry_add` present.
  - `test_recipes_empty_pantry_message`: on fresh DB, `recipes_from_pantry` returns the empty-list message.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `mcp_server.py` then `mcp_link.py`.
- [ ] **Step 4:** Run → PASS. Optional manual check: `uv run mcp dev src/kitchen/mcp_server.py` (MCP Inspector; needs Node — skip if not installed).
- [ ] **Step 5:** Commit `feat: kitchen MCP server and client link`.

### Task 5: Router

**Files:**
- Create: `src/kitchen/router.py`
- Test: `tests/test_router.py`

**Interfaces:**
- Produces:
  - `Command` dataclass: `kind: str`, `args: dict`. Kinds and args:
    `add {items: list[str]}`, `remove {item}`, `list {}`, `timer {amount: str, unit: str, name: str|None}`, `timers {}`, `cancel {name}`, `recipes {}`, `recipe {n: int}`, `new {}`, `help {}`, `quit {}`.
  - `route(line: str) -> Command | None` — whole-line, case-insensitive regex matches only; `None` means "send to Claude".

- [ ] **Step 1: Write failing tests** — parametrised table:
  - Matches: `"add milk, eggs and bread"`→add `["milk","eggs","bread"]`; `"remove milk"`, `"used the eggs"`→remove `"eggs"`; `"list"`, `"fridge"`, `"what's in my fridge?"`→list; `"timer 10 min pasta"`→timer(10,min,pasta); `"set a 5 minute timer for rice"`→timer(5,minute,rice); `"timer 90 sec"`→name None; `"timers"`; `"cancel pasta"`; `"recipes"`, `"what can I make?"`→recipes; `"recipe 2"`→n 2; `"new"`, `"help"`, `"quit"`, `"exit"`.
  - Must NOT match (→ `None`): `"add salt to soup, is that ok?"`, `"what can I make with tofu?"`, `"how long do I boil an egg"`, `"remove the skin from salmon how?"`, `"timer"`, `"list the planets"`, `""`.
  - Rule: any line containing `?` matches only the explicit question commands (`what's in my fridge?`, `what can I make?`).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `router.py`; items split on `,` and ` and `, leading `the/some/a` stripped.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: rule-based command router`.

### Task 6: Claude chat + token meter

**Files:**
- Create: `src/kitchen/claude_chat.py`
- Test: `tests/test_claude_chat.py`

**Interfaces:**
- Consumes: `KitchenLink.call`, `KitchenLink.claude_tools` (Task 4) — passed in as `call_tool: Callable[[str, dict], Awaitable[str]]` and `tools: list[dict]` so tests can fake them.
- Produces:
  - `TokenMeter`: `record(usage) -> str` returns one line, e.g. `[tokens in 312 (cached 0) · out 58 · session 370]`; counts `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens` (missing → 0).
  - `ClaudeChat(client, model: str, tools: list[dict], call_tool, history_turns: int = 3, max_tokens: int = 400)`
    - `async ask(text: str) -> tuple[str, str]` (answer text, meter line). Runs the tool loop: while `stop_reason == "tool_use"`, call each tool via `call_tool`, send `tool_result`s back. Max 5 tool rounds.
    - `reset()` clears history.
  - `SYSTEM_PROMPT` constant: short — kitchen assistant, any topic welcome, answer in ≤3 short sentences unless asked for more, use tools for the fridge list/timers/recipes.
  - System sent as a single text block with `cache_control`; last tool definition also gets `cache_control`.
  - History stores only user text + final assistant text per exchange (tool chatter dropped) and keeps the last `history_turns` exchanges.

- [ ] **Step 1: Write failing tests** with a fake client whose `messages.create` returns scripted responses:
  - `test_simple_answer_and_meter`: one `end_turn` reply "Hi" with usage in=100,out=5 → `ask` returns `("Hi", ...)`; meter line contains `in 100` and `out 5`.
  - `test_tool_loop_calls_mcp`: first reply `tool_use pantry_list {}`, second `end_turn` "You have eggs" → `call_tool` called with `("pantry_list", {})`; answer `"You have eggs"`; session total sums both calls.
  - `test_history_trimmed`: `history_turns=2`, ask 3 times → 3rd request's `messages` has 2 prior exchanges (4 messages) + new user.
  - `test_request_uses_defaults`: request kwargs have `model`, `max_tokens == 400`, `system[0]["cache_control"]`, `tools[-1]["cache_control"]`.
  - `test_reset_clears_history`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement with `anthropic.AsyncAnthropic`-compatible calls (`client.messages.create(...)`). Note in a code comment: prompt caching only activates above the model's minimum cacheable length, so `cached 0` is expected while prompts are small.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: Claude chat with tool loop and token meter`.

### Task 7: Terminal app

**Files:**
- Create: `src/kitchen/app.py`, `src/kitchen/__main__.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `class KitchenApp(link: KitchenLink, chat: ClaudeChat | None)` — `chat` is `None` when no API key.
    - `async handle(line: str) -> str` — `route()`; known command → MCP tool via `link.call` (0 tokens); `recipes` stores the parsed `[id]`s in `self.last_results`; `recipe n` → `recipe_details(last_results[n-1])`; else → `chat.ask` and append the meter line. No chat → `"No ANTHROPIC_API_KEY set — plain commands still work. Type 'help'."`
    - `async check_timers() -> str | None` — `"⏰ Time's up: pasta"` or `None`.
  - `HELP_TEXT` constant listing the router commands.
  - `main()` — `load_settings()`, open `KitchenLink`, build chat if key present, `prompt_toolkit.PromptSession` with `patch_stdout()` so a background task (polling `check_timers` every 1 s, printing alert + `\a`) prints above the prompt; loop until `quit` or Ctrl+D/Ctrl+C. If the MCP server dies, print `"Kitchen tools stopped unexpectedly — exiting."` and exit non-zero.
  - `__main__.py` calls `asyncio.run(main())`. Add `[project.scripts] kitchen = "kitchen.app:run"` where `run()` wraps `asyncio.run(main())`.

- [ ] **Step 1: Write failing tests** with a fake link (records calls, returns canned strings) and fake chat:
  - `test_plain_command_skips_claude`: `handle("add milk")` → link called `pantry_add {"items":["milk"]}`; fake chat never called.
  - `test_question_goes_to_claude`: `handle("how long to boil an egg")` → chat called; result contains meter line.
  - `test_no_api_key_message`: `chat=None`, free-text line → the no-key message.
  - `test_recipe_number_flow`: fake `recipes_from_pantry` returns two lines with `[111]` `[222]`; `handle("recipe 2")` → `recipe_details {"meal_id":"222"}`.
  - `test_recipe_number_out_of_range`: `handle("recipe 7")` before/after search → `"No recipe 7 — run 'recipes' first"` style message, no link call for details.
  - `test_timer_command_maps_args`: `handle("timer 10 min pasta")` → `timer_start {"amount":10.0,"unit":"min","name":"pasta"}`.
  - `test_check_timers`: fake `timer_check_expired` returns `"pasta"` → `"⏰ Time's up: pasta"`; `""` → `None`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `app.py`, `__main__.py`.
- [ ] **Step 4:** Run full suite `uv run pytest -v` → all PASS.
- [ ] **Step 5: Manual smoke test with the owner** (`uv run kitchen`): `add chicken, rice` → `list` → `recipes` → `recipe 1` → `timer 5 sec toast` (alert appears while idle at prompt) → `how many teaspoons in a tablespoon?` (meter shows tokens) → `quit`. Note token counts.
- [ ] **Step 6:** Update `README.md` with setup (`uv sync`, `.env`), run command, and command list.
- [ ] **Step 7:** Commit `feat: terminal app` and push.
