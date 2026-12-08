# Where we are and what's next

Last updated 2026-12-08. Roadmap: `docs/superpowers/specs/2026-11-29-kitchen-assistant-design.md`.

## Done

| Stage | What | Status |
|---|---|---|
| 1 | Terminal app: fridge list, timers, recipe ideas, Claude chat (+ recipe book, staples) | merged |
| 2 | "Tell it": "got chicken and two peppers" updates the list via one small Claude call | merged |
| 3 (part 1, by Codex) | Alt+P records, Whisper `small.en` transcribes on this computer | branch `stage3-voice` |
| 3 (parts 2+3) | Recording stops on silence (or Alt+P); draft sends itself after 2 s unless you touch a key | branch `stage3-voice`, live-tested by the owner 2026-12-06 |
| 3 (spoken replies) | Replies to Alt+P commands and timer alerts are spoken as one short line (Piper, offline, voice `en_GB-alba-medium`); any key or Alt+P stops it | branch `stage3-voice`, awaiting owner's live test |

## Next: merge Stage 3

Once the owner has live-tested spoken replies, merge `stage3-voice` into `main`.
Design: `docs/superpowers/specs/2026-12-08-stage3-spoken-replies-design.md`.

## Later: full replies on the phone (owner's idea)

Speech stays short on purpose. On request ("send that to my phone"), send the
full last reply (a recipe, the fridge list) to the owner's phone.

## Later: Stage 4, wake words (owner's decision)

Train our own keyword spotter for **"hey kitchen"** and **"hey Sue"** (maybe a few
more). No off-the-shelf wake-word detector before then. Alt+P stays as the fallback.
Possibly also a learned intent classifier to replace the rule router.

## Stage 5 (later)

Photo of the fridge updates the list (image recognition).

## Running it

```powershell
$env:HF_HOME = Join-Path (Get-Location) 'data/stage3-model-cache'   # Codex's copy of the speech model
$env:HF_HUB_OFFLINE = '1'                                           # never download it again
uv run --python 3.12 --extra voice kitchen
```

- Settings: `KITCHEN_WHISPER_MODEL` (default `small.en`), `KITCHEN_VOICE_AUTOSEND` (default on).
- Run tests with the same flags (`uv run --python 3.12 --extra voice pytest -q`).
  A plain `uv run` re-syncs `.venv` to a different setup and breaks a running app.
- Codex works in this checkout too: read and append `AGENT-HANDOFF.txt` (git-ignored).

## Small known issues (deferred, none urgent)

Voice (Stage 3):
- A microphone overflow aborts the whole recording instead of skipping a chunk.
- Chunk length is assumed to be 30 ms rather than computed from the mic's rate.
- `test_voice_settings` can be thrown off by a local `.env`.
- No test drives a real prompt session (only a bare buffer).
- `av<19` is pinned because faster-whisper 1.2 needs it; revisit when faster-whisper updates.
- Windows prints a harmless "symlinks" warning on the first model download.
- Loudness thresholds (3x the room, 1 s of quiet) are untuned beyond one live test;
  if it cuts off or waits too long in real use, adjust the constants in `voice.py`.

"Tell it" (Stage 2):
- Blank item names from Claude give an odd reply; tokens from a failed tell aren't
  counted in the session total; a length cut-off reads as "couldn't make sense of
  that"; a crash after adds hides that they landed; some idioms ("picked up the
  kids") still go to the tell path and get the "no items" reply.

Recipe book:
- "#1"/"#foodie" lose their `#` in Claude replies; a blank recipe search reply reads
  oddly; an exact recipe-name match hides close matches ("rice" hides "Egg Fried Rice").
