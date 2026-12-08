# Short answers on request, and Claude seeing plain-command changes — design

Date: 2026-12-08. Branch: `stage3-voice`. Follows the owner's live test of spoken replies.

## Why

1. Claude's answers print far more than is spoken ("What recipes can I make?" gave
   a full numbered list). The owner wants the short answer, with the details only
   if they ask: "if I want the full details written, it should ask; if I say yes,
   we do all that." Applies to typed and spoken questions alike.
2. Plain commands (`remove eggs`) change the fridge list without Claude, so Claude
   doesn't know: asked about the eggs later, it said it hadn't removed them.

## Decisions (owner)

- Short answer plus an offer, **only when the full answer is long**: a full recipe,
  a list of recipes you can make, step-by-step instructions, long lists. Ordinary
  answers stay as they are (one short line, nothing to offer).
- Same behaviour for voice and typed questions.
- Plain commands like `recipes`, `recipe 2`, `list` are unchanged: you asked for the
  list explicitly, so it shows.

## Approaches

| | How | Verdict |
|---|---|---|
| **A** | Note plain-command changes; prefix them to the next Claude question | **Chosen**: ~10 tokens, doesn't use Claude's 3-turn memory |
| B | Put every plain command and reply into Claude's history | Plain commands would push real conversation out of the 3 turns |
| C | Only tell Claude to always re-check the list | Covers the fridge but not timers/book; Claude may still trust memory |

A is combined with C's prompt line as a safety net.

## Design

- **Prompt (`claude_chat.py`):** replace "at most 3 short sentences" and the
  spoken-first-line instruction with: answer in one short sentence (under about
  20 words) that makes sense read aloud; when the full answer would be long (a full
  recipe, a list of recipes or items, step-by-step instructions), don't include
  it: end with a short offer ("Want the full list?") and give the details only if
  the owner says yes, starting again with a short spoken first line. Also: the
  fridge list, timers and recipe book can change between messages; check with your
  tools instead of relying on earlier messages.
- **Change notes (`app.py`):** after a plain command that changes something (add,
  remove, tell, timer, cancel, save, made, remove recipe, staple add/remove), keep
  the reply's first line (no token meter). The next question to Claude is sent as
  `(Since your last reply, changed outside this chat: Removed eggs.; Added: pasta.)`
  then a newline and the question. Notes clear once sent; at most the last 10 kept.
  `new` clears them too.
- **Spoken line (`speech.py`):** never cut mid-sentence. The 200-character limit
  only stops a second sentence being added; a single long first sentence is spoken
  whole (word-cut only past 400 characters, a safety net).

## Not doing

Hiding the token line; changing plain-command output.
