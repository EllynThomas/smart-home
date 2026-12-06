# Where we are and what's next

Last updated 2026-12-06. Roadmap: `docs/superpowers/specs/2026-11-29-kitchen-assistant-design.md`.

## Done

| Stage | What | Status |
|---|---|---|
| 1 | Terminal app: fridge list, timers, recipe ideas, Claude chat (+ recipe book, staples) | merged |
| 2 | "Tell it": "got chicken and two peppers" updates the list via one small Claude call | merged |
| 3 (part 1, by Codex) | Alt+P records, Whisper `small.en` transcribes on this computer | branch `stage3-voice` |
| 3 (parts 2+3) | Recording stops on silence (or Alt+P); draft sends itself after 2 s unless you touch a key | branch `stage3-voice`, live-tested by the owner 2026-12-06 |

## Next: Stage 3, spoken replies (not started)

Goal: the assistant says its answers out loud, so it's usable with busy hands.
Still button-only (Alt+P). Start with brainstorming; questions to settle first:

1. **Which voice engine.** Offline is the pattern so far (speech recognition
   already runs locally). Candidates to research: Piper (neural, offline, runs on
   a Pi), pyttsx3 / Windows built-in voices (no download, robotic), a cloud voice
   (best quality, costs money, needs internet). Check current docs before choosing.
2. **What gets spoken.** Everything, or only short replies? Recipes and long lists
   are better read than heard: maybe speak a one-line summary ("Three ideas — the
   first is chicken curry") and print the rest.
3. **Timer alerts.** Speak "Pasta timer is done" instead of (or as well as) the bell.
4. **Only after voice input, or always?** E.g. speak replies to Alt+P commands
   only, with a setting (`KITCHEN_SPEAK=off|voice|always`) like `KITCHEN_VOICE_AUTOSEND`.
5. **Interrupting.** Pressing Alt+P (or any key) while it's talking should stop
   the speech so you can give the next command.
6. **Markdown/plain text.** Claude replies are already plain text (no `**`), which
   suits speech; token-count lines (`[tokens in …]`) must not be read out.
7. **Target device** (laptop vs Raspberry Pi) is still undecided and affects the
   engine choice.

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
- `test_voice_settings` can be thrown off by a local `.env`; `.env.example` doesn't
  list the two voice settings.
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
