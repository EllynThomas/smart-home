# Stage 3, part 3: spoken replies — design

Date: 2026-12-08. Branch: build on `stage3-voice` (Stage 3 voice input, not yet merged).

## Why

The owner wants to use the kitchen assistant with busy hands. Voice input already
works (Alt+P, stop on silence, 2 s auto-send). The assistant should now say its
answer out loud, so the owner doesn't have to look at the screen at the stove.

## What the owner decided

- **Keep speech short.** Long replies (a recipe, the fridge list, recipe ideas)
  are summarised in one spoken line; the full text stays on screen. Later, the
  owner will be able to ask for the full text on their phone (a future stage,
  not this one — noted in `docs/next-steps.md`).
- **Voice engine: Piper** (`piper-tts`), offline, natural sounding, runs on a
  Raspberry Pi too.
- **How the short line is made (approach B):** plain commands get a short line
  from code rules; Claude's answers carry their own spoken line, written by Claude.

## Approaches considered

| | How | Trade-off | Verdict |
|---|---|---|---|
| A | Code rules for everything; Claude answers cut to the first sentence or two | Free, instant; a rambling answer may be cut awkwardly | Not chosen |
| **B** | Code rules for plain commands; Claude writes a spoken first line | Natural Claude summaries for a few extra tokens; prompt change | **Chosen by the owner** |
| C | A separate Claude call shortens every reply | Best wording, but every reply (even "added milk") costs money and ~1 s | Ruled out |

## Goals

1. Replies to voice commands are spoken: one short line, started quickly.
2. Timer alerts are spoken ("Pasta timer is done"), as well as the bell.
3. Speech stops at once when the owner presses Alt+P or starts typing.
4. Works offline once the voice is downloaded; no cost per reply.

## Non-goals

- Reading long replies in full (the phone stage covers that).
- Wake words (Stage 4). Speaking while listening (no barge-in by voice).
- Choosing between several voices at run time beyond one setting.

## Anti-goals (would count as failure even if it "works")

- Reading out token lines (`[tokens in …]`), recipe ids, or long lists.
- The microphone hearing the assistant's own voice and transcribing it.
- Speech that can't be stopped, or that blocks typing or the timer alerts.
- A plain command becoming slower or costing tokens because of speech.

## Design

### When it speaks — setting `KITCHEN_SPEAK`

- `voice` (default): replies to commands that came from Alt+P are spoken; typed
  commands are silent (you're at the keyboard). Timer alerts are always spoken.
- `always`: every reply and alert is spoken.
- `off`: nothing is spoken (the bell still rings).

"Came from Alt+P" means the line was filled in by a voice transcript, even if
the owner then edited it before pressing Enter. A fully typed line is not voice.

### What it says

One spoken line per reply, never more than ~200 characters.

- **Claude answers:** `SYSTEM_PROMPT` in `claude_chat.py` gains one instruction:
  the first line must be one short sentence that makes sense read aloud on its
  own, summarising the answer; details follow on later lines. The displayed
  answer is unchanged. The spoken line is the answer's first line; if that is
  over the length limit, cut at the last sentence end within it (or the last
  word). The token meter line is never part of it.
- **Plain commands:** a short line per command kind, made in code from the
  reply text, e.g.
  - add / remove / tell: speak the reply as is when it is short (these are one
    line already), e.g. "Added milk and eggs."
  - list: "Your fridge has 12 things, starting with milk, eggs and peppers."
  - timer / timers / cancel: the reply as is when short; for a list,
    "Two timers: pasta, 4 minutes left, and …" capped by the limit.
  - recipes / book: "Three ideas. The first is chicken curry." (count + first
    name, ids stripped as they are on screen).
  - recipe N: "Here's chicken curry. It's on the screen."
  - help: "The commands are on the screen."
  - errors and "no API key": the first sentence.
- **Timer alerts:** "Pasta timer is done." (one per finished timer).

### Playback

- New module `src/kitchen/speech.py`: loads the Piper voice lazily on first use
  (like the Whisper model) and plays through `sounddevice` (already a voice
  dependency). Synthesis streams (`PiperVoice.synthesize` yields chunks), so
  playback starts after the first chunk.
- Runs off the event loop (thread), so typing, timers and the prompt stay live.
- One thing speaks at a time: a new reply stops the current speech and replaces
  it; a timer alert waits for the current line to finish, then plays.
- **Stopping:** Alt+P stops speech before the microphone opens (so it never
  records itself). Any key that changes the input line also stops speech.
- **Mic open (recording or transcribing):** nothing is spoken. A timer alert
  that comes due rings the bell and prints as now; its spoken line is held and
  played once recording ends. Alt+P also holds any queued alert the same way.
  (Builder's call, confirmed in the design review.)
- If speech fails (no packages, no voice file, no audio device), print one short
  note the first time and carry on silently; never crash the app.

### The voice

- `piper-tts` joins the `voice` optional extra in `pyproject.toml`.
- Default voice: provisionally `en_GB-alba-medium`. The build includes one
  checkpoint where the owner hears 2–3 English (GB) samples and picks the
  default; until then the provisional one is used. Setting `KITCHEN_VOICE`
  names another.
- Voice files live in `data/voices/` (git-ignored, like the speech model cache).
  **Downloaded automatically on first use**, like the Whisper model, with a
  printed "Downloading the voice (one time)…" note, using Piper's own voice
  downloader; offline after that. If the download fails, print one clear
  message (including the manual `python -m piper.download_voices` command) and
  carry on silent. Tests fake the downloader; no network in tests.
- **If Piper won't work on Windows/Python 3.12:** if only streaming is the
  problem, synthesise the whole line and then play it (lines are short). If
  `piper-tts` won't install or run at all, stop and ask the owner before
  switching engines (a different engine changes the "runs on a Pi" reasoning).

### Docs

- README voice section: spoken replies, `KITCHEN_SPEAK`, `KITCHEN_VOICE`, how
  to download the voice. `.env.example` lists the new settings (and the two
  missing voice settings, a known issue).
- `docs/next-steps.md`: mark spoken replies done; add "send the full reply to
  the phone on request" as a later stage.

## Constraints

- Tests and runs use `uv run --python 3.12 --extra voice` (a plain `uv run`
  breaks the running app's `.venv`).
- Tests never touch real audio or the real Piper model: synthesis and playback
  are injected/faked, like the Whisper tests.
- Codex shares this checkout: post the files being edited in `AGENT-HANDOFF.txt`
  before starting and "finished" after.
- No Claude co-author lines in commits.

## Left to the builder

- Exact wording of the plain-command spoken lines and the length limit.
- How the voice flag travels from `voice.py` to the input loop.
- Thread/queue mechanics for playback and stopping.
- Check `piper-tts` installs on Windows with Python 3.12 before relying on it.
