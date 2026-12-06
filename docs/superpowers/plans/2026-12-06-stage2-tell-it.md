# Stage 2 "Tell It" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lines like "got chicken and two peppers" or "used the last of the milk" update the fridge list through one small structured Claude call.

**Architecture:** The rule router spots update phrases and returns `Command("tell", {"text": line})`. A new `FridgeTeller` (`src/kitchen/tell.py`) makes one Haiku request with structured output `{add, remove}`. `KitchenApp` applies the result through the existing MCP tools (`pantry_add`, `pantry_remove`).

**Tech Stack:** Python, `anthropic` AsyncAnthropic, FastMCP link, pytest + pytest-asyncio (`uv run pytest`).

**Spec:** `docs/superpowers/specs/2026-12-06-stage2-tell-it-design.md`

## Global Constraints

- Fridge list stays names only; no database change.
- Tell request: chat model from settings (Haiku 5.5), no history, `output_config={"effort": "low", "format": {"type": "json_schema", "schema": ...}}`, `max_tokens=1024`. No forced `tool_choice`.
- Routing never depends on punctuation.
- Exact copy: `NO_ITEMS = "I didn't catch any items — try 'add chicken' or 'remove milk'."`
- Commit messages: no co-author / Claude attribution lines.

## Review Focus

- Claude asks to remove something not on the list → that item's "isn't on your fridge list" reply shows; other changes still apply. Test in Task 3.
- API/connection error during a tell → friendly message, list untouched. Test in Task 2.
- No API key + a tell line → `NO_KEY_MESSAGE`, nothing sent. Test in Task 3.
- Question that starts with a trigger ("got any ideas for dinner", "what is baking soda used for", "out of curiosity how do ovens work") → chat. Test in Task 1.
- Refusal or unparseable output → friendly message, list untouched. Test in Task 2.

---

### Task 1: Router spots update phrases

**Files:**
- Modify: `src/kitchen/router.py` (new trigger pattern + `QUESTION_WORDS`; drop `used` from the remove pattern)
- Test: `tests/test_router.py`

**Interfaces:**
- Produces: `Command("tell", {"text": <original line, stripped>})`.

- [ ] **Step 1: Write the failing tests.** In `MATCHES`, replace the `"used the eggs"` row and add rows:

```python
("used the eggs", Command("tell", {"text": "used the eggs"})),
("got chicken and two peppers", Command("tell", {"text": "got chicken and two peppers"})),
("I just bought milk, eggs.", Command("tell", {"text": "I just bought milk, eggs."})),
("we've run out of bread", Command("tell", {"text": "we've run out of bread"})),
("used up the last of the milk", Command("tell", {"text": "used up the last of the milk"})),
("Picked up some chicken from the shop", Command("tell", {"text": "Picked up some chicken from the shop"})),
("ate the yoghurt", Command("tell", {"text": "ate the yoghurt"})),
("threw out the old spinach", Command("tell", {"text": "threw out the old spinach"})),
("out of eggs", Command("tell", {"text": "out of eggs"})),
```

Add to `GOES_TO_CLAUDE`: `"got any ideas for dinner"`, `"what is baking soda used for"`, `"out of curiosity how do ovens work"`, `"finished"`, `"got"`. Keep `"used up the staples"` (book words → chat). (`"got it"` is a tell on purpose: Claude returns nothing and the reply is `NO_ITEMS`.)

- [ ] **Step 2: Run** `uv run pytest tests/test_router.py -q` — Expected: the new rows FAIL (route returns None / remove).

- [ ] **Step 3: Implement in `route()`**, placed just before the `add (.+)` rule; change the remove rule to `remove (.+)` only.

```python
_TELL = re.compile(
    r"(?:(?:i|we|ive|weve|were|im|just) )*"
    r"(?:got|bought|picked up|used up|used|finished|ran out of|run out of|out of|ate|threw out|threw away) (.+)"
)
QUESTION_WORDS = {"any", "how", "why", "what", "when", "where", "which", "who",
                  "should", "can", "could", "would", "does", "do", "did", "is", "are"}
```

A fullmatch on the normalised text is a tell unless the rest has a `QUESTION_WORDS` word, ends with `" for"`, or `_about_book(rest)` → return `None`. Return the original `line.strip()` as `text` (apostrophes help Claude).

- [ ] **Step 4: Run** `uv run pytest tests/test_router.py -q` — Expected: all PASS.

- [ ] **Step 5: Commit** `git commit -am "feat: router spots fridge updates in plain speech"`

---

### Task 2: `FridgeTeller` — one structured Claude call

**Files:**
- Create: `src/kitchen/tell.py`
- Test: `tests/test_tell.py`

**Interfaces:**
- Consumes: `kitchen.claude_chat.TokenMeter` (`record(usage) -> str`).
- Produces: `FridgeUpdate(add: list[str], remove: list[str])` dataclass; `NO_ITEMS: str`; `FridgeTeller(client, model: str, meter: TokenMeter)` with `async parse(text: str, fridge: str) -> tuple[FridgeUpdate | str, str]` — a `str` first element is a friendly reply (error/refusal), and the meter string is `""` then.

- [ ] **Step 1: Write failing tests** (`tests/test_tell.py`; reuse the `FakeClient`/`reply`/`text` style from `tests/test_claude_chat.py`, copied locally):

```python
async def test_parse_returns_update_and_meter():
    client = FakeClient([reply([text('{"add": ["chicken", "peppers"], "remove": []}')])])
    teller = FridgeTeller(client, "claude-haiku-5-5", TokenMeter())
    update, meter = await teller.parse("got chicken and two peppers", "On your fridge list: milk.")
    assert update == FridgeUpdate(add=["chicken", "peppers"], remove=[])
    assert meter.startswith("[tokens in")

async def test_request_shape():
    client = FakeClient([reply([text('{"add": [], "remove": ["milk"]}')])])
    await FridgeTeller(client, "m", TokenMeter()).parse("used the milk", "On your fridge list: semi-skimmed milk.")
    req = client.requests[0]
    assert req["output_config"]["effort"] == "low"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert set(req["output_config"]["format"]["schema"]["required"]) == {"add", "remove"}
    assert "tools" not in req and "tool_choice" not in req
    assert len(req["messages"]) == 1
    assert "semi-skimmed milk" in req["messages"][0]["content"] and "used the milk" in req["messages"][0]["content"]

async def test_refusal_and_bad_json_are_friendly():
    for r in (reply([], stop="refusal"), reply([text("not json")])):
        result, meter = await FridgeTeller(FakeClient([r]), "m", TokenMeter()).parse("got x", "")
        assert isinstance(result, str) and meter == ""

async def test_connection_error_is_friendly():
    # FakeClient whose create raises anthropic.APIConnectionError(request=httpx2.Request("POST", "http://x"))
    result, meter = ...
    assert "couldn't reach Claude" in result and meter == ""
```

(For the connection error, mirror how `tests/test_claude_chat.py::test_other_anthropic_errors_give_friendly_message` builds an exploding client.)

- [ ] **Step 2: Run** `uv run pytest tests/test_tell.py -q` — Expected: ImportError.

- [ ] **Step 3: Implement `tell.py`.**
- System prompt (exact intent, wording free): "Turn the owner's message into fridge list changes. Use plain item names: drop amounts and filler ('two peppers' -> 'peppers', 'a bag of rice' -> 'rice'), keep describing words ('chicken thighs'). For removals, use the name as it appears on the fridge list when one matches. If nothing changed, return empty lists."
- User content: `f"{fridge}\n\nMessage: {text}"`.
- Schema: object, `add`/`remove` arrays of strings, both required, `additionalProperties: False`.
- Read the first text block, `json.loads`; refusal → "Sorry, I can't help with that one."; missing/invalid JSON → `"I couldn't make sense of that — try 'add chicken' or 'remove milk'."`; errors: same three friendly messages and `except` order as `ClaudeChat.ask`. Record usage with the meter only on success.

- [ ] **Step 4: Run** `uv run pytest tests/test_tell.py -q` — Expected: PASS.

- [ ] **Step 5: Commit** `git add src/kitchen/tell.py tests/test_tell.py && git commit -m "feat: one structured Claude call turns a sentence into fridge changes"`

---

### Task 3: App applies tells

**Files:**
- Modify: `src/kitchen/app.py` (`KitchenApp.__init__`, `handle`, `HELP_TEXT`, `main`)
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 1 `Command("tell", {"text": str})`; Task 2 `FridgeTeller.parse`, `FridgeUpdate`, `NO_ITEMS`.
- Produces: `KitchenApp(link, chat, teller=None)`.

- [ ] **Step 1: Write failing tests** (`FakeTeller` in the test file returns a scripted `(result, "[meter]")` and records `(text, fridge)`):

```python
async def test_tell_applies_adds_and_removes():
    link = FakeLink({"pantry_list": "On your fridge list: milk.", "pantry_add": "Added: chicken, peppers.",
                     "pantry_remove": "Removed milk."})
    teller = FakeTeller((FridgeUpdate(["chicken", "peppers"], ["milk"]), "[meter]"))
    out = await KitchenApp(link, FakeChat(), teller).handle("got chicken and peppers, used the milk")
    assert teller.seen == [("got chicken and peppers, used the milk", "On your fridge list: milk.")]
    assert link.calls == [("pantry_list", {}), ("pantry_add", {"items": ["chicken", "peppers"]}),
                          ("pantry_remove", {"item": "milk"})]
    assert out == "Added: chicken, peppers. Removed milk.\n[meter]"

async def test_tell_remove_missing_item_still_reports():
    link = FakeLink({"pantry_remove": "cheese isn't on your fridge list."})
    teller = FakeTeller((FridgeUpdate([], ["cheese"]), "[m]"))
    out = await KitchenApp(link, FakeChat(), teller).handle("ate the cheese")
    assert out == "cheese isn't on your fridge list.\n[m]"

async def test_tell_nothing_found():
    out = await KitchenApp(FakeLink(), FakeChat(), FakeTeller((FridgeUpdate([], []), "[m]"))).handle("got it")
    assert out == f"{NO_ITEMS}\n[m]"

async def test_tell_error_passes_through_without_changes():
    link = FakeLink()
    out = await KitchenApp(link, FakeChat(), FakeTeller(("I couldn't reach Claude.", ""))).handle("got eggs")
    assert out == "I couldn't reach Claude."
    assert [c[0] for c in link.calls] == ["pantry_list"]

async def test_tell_without_key():
    link = FakeLink()
    assert await KitchenApp(link, None).handle("got eggs") == NO_KEY_MESSAGE
    assert link.calls == []

async def test_help_mentions_tell():
    assert "got chicken and peppers" in await KitchenApp(FakeLink(), None).handle("help")
```

- [ ] **Step 2: Run** `uv run pytest tests/test_app.py -q` — Expected: new tests FAIL (`teller` arg / unknown kind).

- [ ] **Step 3: Implement.** `case "tell":` — no teller → `NO_KEY_MESSAGE`; else `pantry_list` → `parse` → str passes through; empty update → `NO_ITEMS` + meter; else one `pantry_add` (if any adds) then one `pantry_remove` per remove, replies joined with `" "`, then `"\n" + meter`. `HELP_TEXT`: first line becomes `add milk, eggs and bread     remove milk`; add line `got chicken and peppers      used the milk / ran out of eggs  (uses Claude)`. `main`: when a key is set, `teller = FridgeTeller(client, settings.model, chat.meter)` and pass it to `KitchenApp`.

- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all PASS.

- [ ] **Step 5: Commit** `git commit -am "feat: tell the app what changed and the fridge list follows"`
