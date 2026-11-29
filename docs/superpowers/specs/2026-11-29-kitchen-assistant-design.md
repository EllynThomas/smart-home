# Kitchen Assistant — v1 Design

Date: 2026-11-29
Status: Draft, awaiting approval

## Intent and the why

A home smart assistant, focused on the kitchen, that will eventually run on a
Raspberry Pi or similar small board. The project is primarily a **learning
vehicle** for:

- **MCP** — building an MCP server and writing an MCP client.
- **LLM skills** — calling Claude through the API, tool use, keeping calls lean.
- **Machine learning** — later stages: a self-trained intent classifier /
  keyword spotter, then image recognition.

Working style: Claude builds, but explains each step *before* doing it, and the
owner discusses and refines each decision. Plans should be broken into small,
explainable steps rather than big drops of code.

## Staged roadmap (only Stage 1 is in scope here)

| Stage | What | Notes |
|---|---|---|
| **1 (this doc)** | Typed terminal chat. Fridge list via plain commands, timers, recipe ideas from TheMealDB, general questions to Claude. | Laptop/desktop only. |
| 2 | "Tell it" — natural-language list updates ("got chicken and two peppers") parsed by Claude into list changes. | Small structured-output call. |
| 3 | Next interface (voice / phone / Pi) — to be decided once Stage 1 works. | Deliberately undecided. |
| 4 | Keyword spotting, self-trained. Possibly a learned intent classifier replacing the rule router first. | ML stage. |
| 5 | Image recognition — photo of fridge updates the list. | ML stage. |

Every later stage adds another way to *fill the same fridge list* or another
*front end to the same router*; nothing in Stage 1 should need rebuilding.

## Goals (Stage 1)

1. Typed chat in a terminal on the owner's computer.
2. **Fridge list** that persists between runs: add, remove, show.
3. **Timers**: start (with optional name), list, cancel; an alert appears in the
   terminal when one finishes, even while waiting for input.
4. **Recipe ideas** from what's on the fridge list, using TheMealDB.
5. **General questions** (any topic, not just kitchen) answered by Claude.
6. **Minimise Claude token usage**: plain commands never call Claude; Claude
   calls are small and their cost is visible.
7. Kitchen tools live in the owner's **own MCP server**; the app is an **MCP
   client** that uses them both directly and via Claude.

## Non-goals (Stage 1)

- Voice, wake word, phone/web UI, Raspberry Pi deployment.
- Natural-language list updates (that's Stage 2).
- Image recognition.
- Unit conversions, shopping lists, meal planning, expiry dates, quantities.
- Live web search for general questions (Claude answers from its own knowledge).
- Multi-user support.

## Anti-goals (failure even if it "works")

- Simple commands ("add milk", "timer 10 min") costing Claude tokens.
- Long chat histories silently resent on every call.
- Code the owner can't follow — clarity beats cleverness throughout.
- Locking into something that can't later run on a Pi (e.g. depending on
  Claude Desktop as the front end).

## Constraints

- Windows 11 dev machine now; must stay portable to Linux/Raspberry Pi.
- Python (good fit for MCP SDK, Anthropic SDK, ML, and the Pi).
- Anthropic API key from a `.env` file, never committed.
- TheMealDB free tier (test API key `1`). Its free ingredient filter takes **one
  ingredient per request** (multi-ingredient filtering is premium).

## Approaches considered

1. **Router-first app + own MCP server** — *chosen.* A rule-based router handles
   simple commands by calling MCP tools directly (0 tokens); everything else
   goes to Claude, which can call the same MCP tools. Most code of the three,
   but the only one meeting all goals: low tokens, learning MCP from both sides
   and the Claude API, an obvious slot for ML (replace the router with a learned
   classifier), and a path to the Pi.
2. **Claude decides everything** — every message goes to Claude with tools.
   Simpler, but every "add milk" costs a call plus all tool definitions.
   Rejected: conflicts with the token goal.
3. **MCP server only, Claude Desktop as front end** — fastest start, but no
   control over tokens, no Claude API learning, can't move to a Pi. Rejected.

## Design

### Architecture

```
terminal ──► app (MCP client)
               │
               ├─ router: does the whole line match a known command?
               │     yes ──► call MCP tool directly ──► print result   (0 tokens)
               │     no  ──► Claude (Haiku) with MCP tools available
               │                 └─ Claude may call MCP tools, app relays results
               │
               └─ background: poll timers every ~1s, print alert when one fires

MCP server (separate process, launched by the app over stdio)
   tools: pantry_add, pantry_remove, pantry_list,
          timer_start, timer_list, timer_cancel, timer_check_expired,
          recipes_from_pantry, recipe_details
   storage: SQLite file (pantry), in-memory (timers)
   external: TheMealDB HTTP API
```

### Components

- **MCP server** (`kitchen_mcp`): built with the official `mcp` Python SDK
  (FastMCP), stdio transport. Holds all kitchen logic so any future front end
  (voice, Pi, Claude Desktop for testing) can reuse it.
- **Pantry store**: SQLite via the standard library `sqlite3`. One table of item
  names (lower-cased, trimmed, unique). No quantities in Stage 1.
- **Timers**: live in the MCP server process, in memory (lost on restart —
  acceptable for Stage 1). `timer_check_expired` returns and clears any timers
  that have finished; the app polls it about once a second and prints an alert
  (with terminal bell) above the input prompt.
- **Recipes**: `recipes_from_pantry` queries TheMealDB's filter-by-ingredient
  endpoint once per pantry item, then ranks meals by how many pantry items they
  match, returning the top ~5 (name + link/ID). Results are cached in memory per
  ingredient for the session to avoid repeat requests.
- **Router**: deterministic rules, **conservative** — it only claims a line if
  the *whole* line fits a pattern; anything ambiguous goes to Claude. Initial
  commands:
  - `add <item>[, <item>...]` / `remove <item>` / `used <item>`
  - `list`, `fridge`, `what's in my fridge`
  - `timer <n> <min|sec|hr> [name]`, `set a <n> minute timer [for <name>]`
  - `timers`, `cancel <name>`
  - `recipes`, `what can I make` — numbered list of top matches
  - `recipe <n>` — full ingredients + instructions for result *n* (TheMealDB
    lookup, 0 tokens)
  - `help`, `quit` / `exit`
- **Claude client**: Anthropic Python SDK. Defaults chosen for low tokens:
  - Model `claude-haiku-5-5` (configurable).
  - Short system prompt asking for brief answers; `max_tokens` ~400.
  - Tool definitions fetched from the MCP server and passed to Claude; system
    prompt + tools marked for **prompt caching**.
  - History: only the last few exchanges (default 3) are sent; `new` clears it.
  - When the recipe tool finds nothing useful, Claude can suggest ideas itself
    from the pantry list.
- **Token meter**: after every Claude call, print input/output/cached token
  counts and a running session total. This makes the token goal measurable and
  is part of the learning.

### Configuration

`.env`: `ANTHROPIC_API_KEY`, optional `KITCHEN_MODEL`, `KITCHEN_DB_PATH`,
`KITCHEN_HISTORY_TURNS`. `.env.example` committed with blanks.

### Error handling

- No API key → plain commands still work; Claude-bound messages get a clear
  "no API key set" message.
- TheMealDB unreachable → friendly message, no crash.
- MCP server crash → app reports it and exits cleanly.

### Testing

- `pytest` unit tests for router patterns (including lines that must **not**
  match), pantry store, timer expiry logic, recipe ranking (HTTP mocked).
- One integration test that launches the MCP server and calls a tool through
  an MCP client session.
- Claude calls are not hit in tests; the Claude client is tested with a fake.

## Decided by the owner

- Approach 1 (router-first + own MCP server).
- Stage 1 interface: typed terminal chat on the computer; next interface
  decided after Stage 1 works.
- Fridge: running list first, then natural-language "tell it", then images.
- Scope: recipe ideas from fridge, timers, general (any-topic) questions.
- Minimise Claude token use.
- Claude builds and explains each step before doing it; decisions discussed.

## Claude's calls (open to change)

- Python 3.12+ (3.15 is installed), managed with `uv` (not yet installed —
  first setup step).
- `recipe <n>` command to view a full recipe after a search.
- Official `mcp` SDK (FastMCP), stdio transport; app launches the server.
- SQLite for pantry; timers in memory inside the MCP server, polled by the app.
- Haiku default, ~400 max tokens, 3-turn history, prompt caching, token meter.
- TheMealDB per-ingredient queries ranked by overlap (free-tier workaround).
- No unit conversions or web search in Stage 1.

## Left to the builder

- Exact module/file layout, CLI library (plain `input()` with asyncio vs.
  `prompt_toolkit`) — whichever keeps timer alerts from mangling the prompt
  while staying simple to explain.
- Exact wording of router patterns beyond the list above.
- System prompt wording.
