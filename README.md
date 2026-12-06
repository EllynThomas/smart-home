# Smart Home — Kitchen Assistant

A typed terminal kitchen assistant: a fridge list, kitchen timers and recipe
ideas (all plain code, 0 AI tokens), plus general questions answered by Claude
Haiku. The kitchen tools run as an [MCP](https://modelcontextprotocol.io)
server, so any MCP client (this app, Claude Desktop, Claude Code) can use them.

## Setup

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
cp .env.example .env    # then put your Anthropic API key in .env
```

Without an API key, plain commands still work. Natural-language fridge updates
and questions to Claude require a key.

## Run

```sh
uv run kitchen
```

## Local voice input

For the optional voice feature, start the app with Python 3.12.

```powershell
uv run --python 3.12 --extra voice kitchen
```

At an empty prompt, press **Alt+P**. The first use downloads the English Whisper
model. Wait for `Speak now`, then say a short command during the five-second
recording. The transcript appears in the input line. Edit it or clear it, and
press **Enter** to submit when ready. The recording stays in memory and speech
recognition runs on your computer. Submitted natural-language updates still
use Claude as usual.

## Commands

| Type | Does |
|---|---|
| `add milk, eggs and bread` | add items to the fridge list |
| `remove milk` | remove an item without using Claude |
| `used the eggs` / `got chicken and peppers` | update the fridge list using Claude |
| `list` / `fridge` / `what's in my fridge` | show the list |
| `timer 10 min pasta` / `set a timer for 5 minutes` | start a timer (alerts while you're idle) |
| `timers` / `cancel pasta` | list or cancel timers |
| `recipes` / `what can I make` | your recipe book first, then new ideas from TheMealDB |
| `recipe 2` | full recipe for result 2 |
| `book` / `recipe book` | list your recipe book |
| `save 2` / `made 2` | save result 2 to your book / save it and note you made it today |
| `remove recipe 2` | delete result 2 from your book |
| `staples` / `add staple rice` / `remove staple rice` | view or change your staples |
| `new` | forget the conversation with Claude |
| `help` / `quit` | help, exit |

Anything else goes to Claude, and a token count is shown after each answer.

## Recipe book

`recipes` lists book recipes you can make first, then ones missing 1 to 3
ingredients (with what's missing), then a few new ideas from TheMealDB.
Matching is plain code, so it costs no tokens.

Staples (salt, oil, flour and so on) are always assumed to be in the
kitchen, so recipes are never held back for them. Change the list with
`add staple` and `remove staple`.

To save your own recipe, ask Claude: "add my lasagne to the recipe book",
then paste or describe it. To change one: "in my lasagne, use 3 garlic
cloves". Saving from TheMealDB copies the whole recipe, so your book keeps
working if the site changes.

## Settings (`.env`)

| Variable | Default |
|---|---|
| `ANTHROPIC_API_KEY` | none (needed for natural-language updates and chat) |
| `KITCHEN_MODEL` | `claude-haiku-5-5` |
| `KITCHEN_DB_PATH` | `data/pantry.db` |
| `KITCHEN_HISTORY_TURNS` | `3` |

## Development

```sh
uv run pytest                                   # tests (no network, no API calls)
npx @modelcontextprotocol/inspector .venv/Scripts/python.exe -m kitchen.mcp_server   # browse the MCP tools
```
