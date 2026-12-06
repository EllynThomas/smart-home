# Recipe book follow-ups — design

Three small changes to the kitchen assistant, following the recipe book
(`2026-11-29-recipe-book-design.md`).

## Why
- Claude's replies print straight to a terminal, so markdown shows as stray `**` and `#`.
- Opening one book recipe by name costs Claude the whole book list plus a details call.
- Staples are matched loosely, so the owner can't tell when a new staple is already
  covered by one they have. They still want the exact name saved: knowing whether
  they have the exact ingredient matters.

## 1. Plain-text replies
- Add to `SYSTEM_PROMPT` in `claude_chat.py`: reply in plain text, no markdown.
- Safety net in code: before returning the answer, drop `**` emphasis and leading
  `#` heading marks. `- ` lists are left alone (they read fine in a terminal).
  `__` is not touched: it would mangle code names like `__init__`.

## 2. `book_find` tool
- New MCP tool `book_find(name)` in `mcp_server.py`, backed by a `RecipeBook` lookup.
- Loose match: every word of the query (accents dropped, plurals singular) appears in
  the recipe name, so "lasagne" finds "Mum's Lasagne".
- One match → the full recipe (same text as `recipe_details`) with its `[book:N]` id.
- Several → their names with `[book:N]` ids. None → a short "not in your book" reply.
- `SYSTEM_PROMPT` tells Claude to use `book_find` when the owner names a recipe.

## 3. "Already counts as" note for staples
- `staples_add` still saves every new name (owner's decision).
- If an existing staple already covers the new one (same rule recipe matching uses:
  `matching.contains(existing, new)`), the reply adds a note, e.g.
  "Added staple: sunflower oil (already counted as vegetable oil)."
- Exact duplicates keep today's "Already staples: …" reply.

## Approaches considered
- Plain text: prompt only vs. prompt + code cleanup. Chose both: the prompt does the
  work, the cleanup catches the occasional slip.
- Staple duplicates: skip saving vs. save with a note. Owner chose save with a note.
- `book_find`: one sensible way; growing `book_list` with filters would mix two jobs.

## Non-goals
- No change to how recipes are matched or suggested.
- No new terminal commands; these are Claude-side and reply-wording changes
  (the `add staple` command shows the new note because it calls the same tool).
