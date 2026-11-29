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

Without an API key, the plain commands still work; only questions to Claude
are disabled.

## Run

```sh
uv run kitchen
```

## Commands

| Type | Does |
|---|---|
| `add milk, eggs and bread` | add items to the fridge list |
| `remove milk` / `used the eggs` | remove an item |
| `list` / `fridge` / `what's in my fridge` | show the list |
| `timer 10 min pasta` / `set a timer for 5 minutes` | start a timer (alerts while you're idle) |
| `timers` / `cancel pasta` | list or cancel timers |
| `recipes` / `what can I make` | meal ideas from TheMealDB using your list |
| `recipe 2` | full recipe for result 2 |
| `new` | forget the conversation with Claude |
| `help` / `quit` | help, exit |

Anything else goes to Claude, and a token count is shown after each answer.

## Settings (`.env`)

| Variable | Default |
|---|---|
| `ANTHROPIC_API_KEY` | none (needed for questions) |
| `KITCHEN_MODEL` | `claude-haiku-5-5` |
| `KITCHEN_DB_PATH` | `data/pantry.db` |
| `KITCHEN_HISTORY_TURNS` | `3` |

## Development

```sh
uv run pytest                                   # tests (no network, no API calls)
npx @modelcontextprotocol/inspector .venv/Scripts/python.exe -m kitchen.mcp_server   # browse the MCP tools
```
