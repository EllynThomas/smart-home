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

From the project folder, in PowerShell:

```powershell
$env:HF_HOME = Join-Path (Get-Location) 'data/stage3-model-cache'   # where the speech model is saved
$env:HF_HUB_OFFLINE = '1'                                           # use the saved model, never re-download
uv run kitchen
```

The `$env:` lines last only for that PowerShell window, so run all three each
time. Optional, before the last line: `$env:KITCHEN_SPEAK = 'always'` to hear
replies to typed commands too.

The project is pinned to Python 3.12 (`.python-version`) and the voice packages
are regular dependencies, so a plain `uv run kitchen` / `uv run pytest -q` is
safe. (The older `uv run --python 3.12 --extra voice kitchen` still works.)

## Local voice input

At an empty prompt, press **Alt+P**. The first use downloads the English Whisper
model. When you see `Listening… (Alt+P to stop)`, say your command. Recording
stops by itself about a second after you stop talking (or press **Alt+P** again
to stop at once; it gives up after 5 seconds of silence and stops at 15 seconds).
Steady background noise such as an extractor fan is measured as you press Alt+P
and ignored, so switch the fan on first.

The transcript appears in the input line with `Sending in 2 s — press any key to
edit.` Do nothing and it is sent; type or move the cursor to keep it as a draft,
then press **Enter** when ready. Misheard? Press **Alt+P** to drop it and record again. Set `KITCHEN_VOICE_AUTOSEND=off` to always get a
draft instead. The recording stays in memory and speech recognition runs on your
computer. Submitted natural-language updates still use Claude as usual.

## Spoken replies

Replies to Alt+P commands are spoken, as one short line: "Your fridge has 5
things, starting with milk, eggs and peppers", "3 ideas. The first is chicken
curry", or the first sentence of Claude's answer. The full reply stays on
screen. Timer alerts are spoken too ("Pasta timer is done"), as well as the bell.
Typed commands stay silent unless `KITCHEN_SPEAK=always`.

Press any key, or Alt+P, to stop it talking. It never talks while the mic is
open: a timer alert that finishes during a recording rings the bell and is
spoken once the recording ends.

The voice is [Piper](https://github.com/OHF-Voice/piper1-gpl) and runs offline.
The first spoken reply downloads it (about 60 MB) into `data/voices/`. If that
fails, the app stays silent and tells you how to fetch it yourself:

```powershell
uv run python -m piper_tts.download_voices en_GB-alba-medium --data-dir data/voices
```

Hear other voices at <https://rhasspy.github.io/piper-samples/> and pick one with
`KITCHEN_VOICE`.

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
| `repeat` / `what?` / `pardon` / `say that again` | say the last reply (or timer alert) again, free |
| `tell me more` / `tell me more about 2` / `go on` / `explain that` | Claude expands the last reply, even one from a plain command like `recipes` |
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
| `KITCHEN_WHISPER_MODEL` | `small.en` (smaller, e.g. `base.en`, is faster on a Pi) |
| `KITCHEN_VOICE_AUTOSEND` | `on` (`off` keeps voice transcripts as drafts) |
| `KITCHEN_SPEAK` | `voice` (speak replies to Alt+P commands; `always`, or `off` for silence) |
| `KITCHEN_VOICE` | `en_GB-alba-medium` (any Piper voice name) |

## Development

```sh
uv run pytest                                   # tests (no network, no API calls)
npx @modelcontextprotocol/inspector .venv/Scripts/python.exe -m kitchen.mcp_server   # browse the MCP tools
```
