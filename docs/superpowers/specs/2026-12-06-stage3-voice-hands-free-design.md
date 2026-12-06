# Stage 3 voice: stop on silence + hands-free send — design

Builds on Codex's baseline (`src/kitchen/voice.py`, commit 9784bbc): Alt+P at an
empty prompt records a fixed 5 s clip, Whisper `small.en` transcribes it locally
on the CPU, and the text is inserted as an editable draft; Enter sends it.

## Why
The owner uses this in the kitchen, often with busy hands. A fixed 5 s clip cuts
off long sentences and makes short ones wait; pressing Enter still needs the
keyboard. Stage 3 stays button-only (Alt+P). Wake words ("hey kitchen", "hey Sue")
are Stage 4 and out of scope. Spoken replies are a later, separate piece.

## Approaches considered (recording end)
- **A. Loudness-based end of speech, Alt+P to stop early (chosen — Claude's
  recommendation, owner did not object).** No new packages; testable without a mic.
- B. A trained voice detector (Silero, which faster-whisper bundles, or webrtcvad):
  better against clatter but awkward to stream and harder to test. Revisit only if
  A is fooled in the owner's kitchen.
- C. Manual stop only (Alt+P again): simplest, not hands-free.

## 1. Recording ends on silence
- Read the mic in short chunks (~30 ms). The first ~0.3 s measures the room's
  background level; "speech" is a chunk clearly louder than that (a multiple of the
  background, with a fixed floor so a silent room still works).
- After speech has started, ~1.0 s of non-speech ends the recording.
- If no speech starts within ~5 s: stop, and the existing "No speech recognised"
  message shows. Hard cap: 15 s total.
- Pressing Alt+P while recording stops at once and transcribes what was heard.
- Messages: "Listening… (Alt+P to stop)" replaces "Recording for five seconds".
- The speech-end logic is a pure function/class fed chunk levels, so tests need no
  microphone. Numbers above live as named constants.

## 2. Hands-free send
- After the transcript is inserted, the app shows "Sending in 2 s — press any key
  to edit" and submits the line after 2 s through the normal path (router etc.).
- Any key pressed during those 2 s cancels the auto-send; the draft stays editable
  and Enter sends it, as today.
- `KITCHEN_VOICE_AUTOSEND` (default on; `0`/`off` disables) — when off, behaviour is
  exactly Codex's baseline (draft only).
- Claude's call: default on, because hands-free is the point; the grace period keeps
  the owner's safety net.

## 3. Swappable model
- `KITCHEN_WHISPER_MODEL`, default `small.en`, read in config like the other
  `KITCHEN_*` settings. Lets a smaller model be used on a Pi later.

## Non-goals
- Wake words / keyword spotting (Stage 4). Spoken replies (later piece).
- Changing the router, Claude calls, or the Python 3.12 voice setup Codex verified.

## Left to the builder
Exact chunk size and loudness maths; how the any-key cancel is detected in
prompt_toolkit; README wording.
