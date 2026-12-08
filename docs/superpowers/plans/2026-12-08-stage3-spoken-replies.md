# Spoken Replies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The kitchen assistant speaks one short line for each reply to a voice command, and speaks timer alerts, using an offline Piper voice.

**Architecture:** A new `src/kitchen/speech.py` holds three parts: pure text rules that turn a reply into one spoken line, a `Speaker` that plays lines one at a time on a worker thread (it can be stopped, paused while the mic is open, and resumed), and a `PiperEngine` that downloads the voice, synthesises it and plays it through `sounddevice`. `app.py` decides when to speak. `voice.py` marks drafts that came from the mic and pauses speech while recording. Claude's system prompt asks for a stand-alone spoken first line.

**Tech Stack:** Python 3.12, `piper-tts` (voice extra), `sounddevice`, prompt_toolkit, pytest (asyncio auto mode, as in the existing tests).

**Spec:** `docs/superpowers/specs/2026-12-08-stage3-spoken-replies-design.md`

## Global Constraints

- Run everything with `uv run --python 3.12 --extra voice …`. A plain `uv run` re-syncs `.venv` to a different setup.
- Tests never touch real audio, the network or the real Piper model. Inject or fake them.
- `KITCHEN_SPEAK` takes `off|voice|always`, default `voice`. Anything else means `voice`.
- `KITCHEN_VOICE` defaults to `en_GB-alba-medium`. Voice files go in `data/voices/` (already git-ignored via `data/`).
- A spoken line is never longer than 200 characters and never contains a `[tokens …]` line or a `[book:…]`/`[meal:…]` id.
- Speech failures never crash the app: print one note the first time, then stay silent.
- Commits: plain messages, **no Co-Authored-By / Claude attribution lines**.
- Before starting, append to `AGENT-HANDOFF.txt` the files you will edit (`speech.py`, `app.py`, `voice.py`, `config.py`, `claude_chat.py`, `pyproject.toml`, `README.md`, `.env.example`, `docs/next-steps.md`, tests). Append "finished" at the end.

## Review Focus

1. A reply that is only a token line, or empty: nothing is spoken (no "[tokens" read out). Test in Task 1.
2. A timer alert while the mic is open: the bell rings and the alert prints at once, and the spoken line plays only after `resume()`. Tests in Tasks 2 and 4.
3. Piper is missing, the voice download fails, or there's no audio device: one printed note, the app keeps working, and later lines fail silently. Test in Task 3.
4. Quitting while speaking or with alerts queued: exit doesn't hang (daemon worker plus `close()`). Test in Task 2.
5. A long Claude answer on one line with no line breaks: cut to 200 characters or less, at a sentence end if there is one, otherwise at a word boundary. Test in Task 1.

---

### Task 1: Spoken-line rules, settings, Claude prompt

**Files:**
- Create: `src/kitchen/speech.py` (text rules only in this task)
- Modify: `src/kitchen/config.py`, `src/kitchen/claude_chat.py:9-18`
- Test: `tests/test_speech.py` (new), `tests/test_config.py`, `tests/test_claude_chat.py`

**Interfaces:**
- Produces: `MAX_SPOKEN = 200`; `spoken_line(kind: str | None, reply: str) -> str`, where `kind` is the router command kind (`"add"`, `"list"`, `"recipes"`, …) or `None` for Claude answers. Returns `""` when there's nothing to say. Also `alert_lines(finished: str) -> list[str]`, where `finished` is the comma-joined names from `timer_check_expired`.
- Produces: `Settings.speak: str = "voice"`, `Settings.voice_name: str = "en_GB-alba-medium"`.

- [ ] **Step 1: Write failing tests** in `tests/test_speech.py`:

```python
from kitchen.speech import MAX_SPOKEN, alert_lines, spoken_line

def test_claude_answer_speaks_first_line_only():
    reply = "Yes, about 20 minutes.\nPreheat to 200C first.\n[tokens in 900 (cached 0) · out 40 · session 940]"
    assert spoken_line(None, reply) == "Yes, about 20 minutes."

def test_token_line_alone_says_nothing():
    assert spoken_line(None, "[tokens in 1 (cached 0) · out 1 · session 2]") == ""
    assert spoken_line(None, "") == ""

def test_long_line_cut_at_sentence_then_word():
    one = "Short start. " + "word " * 80
    assert spoken_line(None, one) == "Short start."
    words = "word " * 80
    out = spoken_line(None, words)
    assert len(out) <= MAX_SPOKEN and out.endswith("word") and "  " not in out

def test_tell_reply_drops_meter():
    assert spoken_line("tell", "Added chicken.\n[tokens in 5 (cached 0) · out 2 · session 7]") == "Added chicken."

def test_fridge_list_counts_and_names_first_three():
    reply = "On your fridge list: milk, eggs, peppers, cheese, ham."
    assert spoken_line("list", reply) == "Your fridge has 5 things, starting with milk, eggs and peppers."
    assert spoken_line("list", "Your fridge list is empty.") == "Your fridge list is empty."

def test_recipe_listing_counts_and_names_first():
    reply = "1. Chicken Curry (uses: chicken) \n2. Omelette\n3. Soup\nType 'recipe <number>' for the full recipe."
    assert spoken_line("recipes", reply) == "3 ideas. The first is Chicken Curry."
    assert spoken_line("book", "1. Pancakes\nType 'recipe <number>' for the full recipe.") == "1 recipe. The first is Pancakes."

def test_recipe_details_and_help_point_to_screen():
    assert spoken_line("recipe", "Chicken Curry\nIngredients: ...") == "Here's Chicken Curry. It's on the screen."
    assert spoken_line("help", "Plain commands ...") == "The commands are on the screen."

def test_timers_list_joined():
    assert spoken_line("timers", "pasta: 4 min left\neggs: 30 s left") == "pasta: 4 min left, eggs: 30 s left"

def test_alert_lines():
    assert alert_lines("pasta, timer 2") == ["Pasta timer is done.", "Timer 2 is done."]
```

Add to `tests/test_config.py`: `KITCHEN_SPEAK` unset gives `"voice"`, `"Always"` gives `"always"`, `"loud"` gives `"voice"`, and `KITCHEN_VOICE` defaults to `"en_GB-alba-medium"` (use `monkeypatch.delenv`/`setenv`, as the existing config tests do). Add to `tests/test_claude_chat.py`: `assert "read aloud" in SYSTEM_PROMPT`.

- [ ] **Step 2: Run, expect FAIL** (`ImportError: kitchen.speech`): `uv run --python 3.12 --extra voice pytest tests/test_speech.py tests/test_config.py tests/test_claude_chat.py -q`

- [ ] **Step 3: Implement.**
  - `speech.py`: drop lines starting with `[tokens`. Kinds `recipes`/`book` count lines matching `^\d+\. `. The first name is the text after `N. `, cut at ` (` or ` [`. Use "idea(s)" for `recipes` and "recipe(s)" for `book`. If there are no numbered lines, speak the first line. `recipe`: the first line, with any `[id]` stripped. `list`: parse after `"On your fridge list: "`, trim the final `.`, split on `", "`. `timers`: join the lines with `", "`. Every other kind and `None`: the first non-meter line. Always finish with the 200-character cap (the last `. `/`! `/`? ` sentence end within the limit, otherwise the last space).
  - `alert_lines`: split on `", "`. If the name starts with "timer", the line is `"{Name} is done."`, otherwise `"{Name} timer is done."`, with the first letter capitalised.
  - `config.py`: add the two fields and parse them as described above.
  - `claude_chat.py`: add this exact sentence to `SYSTEM_PROMPT`, before the plain-text sentence: `"Start with one short sentence, on its own line, that makes sense read aloud by itself and sums up the answer; put any details on the lines after it. "`

- [ ] **Step 4: Run, expect PASS** (same command), then the full suite: `uv run --python 3.12 --extra voice pytest -q`.

- [ ] **Step 5: Commit** `feat: spoken-line rules, KITCHEN_SPEAK/KITCHEN_VOICE settings, spoken first line from Claude`

---

### Task 2: Speaker (one line at a time, stop, pause while the mic is open)

**Files:**
- Modify: `src/kitchen/speech.py`
- Test: `tests/test_speech.py`

**Interfaces:**
- Consumes: an engine with `speak(text: str, stop: threading.Event) -> None`. It blocks until done or until `stop` is set, and may raise.
- Produces: `class Speaker(engine)` with:
  - `say(text)`: a reply. It stops the current line if that is a reply, drops queued replies, then queues the new one. Empty text does nothing.
  - `alert(text)`: queued behind everything, never dropped by `say`/`stop`.
  - `stop()`: interrupts the current line and drops queued replies. Queued alerts stay.
  - `pause()`: `stop()`, then nothing plays until `resume()`.
  - `resume()`
  - `close()`: interrupts everything and ends the worker.
  - `wait_idle(timeout) -> bool`: for tests.

  The worker is one daemon thread. On the first engine exception it prints `"Speech isn't working ({error}), so replies stay on screen."` and swallows later errors silently.

- [ ] **Step 1: Write failing tests** with a fake engine that records texts, and that can block on an Event, to simulate a long line:
  - `test_say_plays_in_order`: `say("a")` → engine got `["a"]`.
  - `test_new_reply_interrupts_old_reply`: the fake engine blocks on "long" until stopped, then `say("next")` → "long" saw `stop` set, and the spoken list ends with "next".
  - `test_reply_does_not_cut_alert`: alert "Pasta timer is done." is playing (blocking), then `say("hi")` → the alert's stop is **not** set, and both play in order.
  - `test_pause_holds_alerts_until_resume`: `pause()`; `alert("x")`; `wait_idle(0.2)` → engine got nothing; `resume()` → got `["x"]`.
  - `test_stop_keeps_queued_alerts_drops_replies`.
  - `test_engine_error_prints_once_and_carries_on` (capsys: the note appears once across two failing lines, and a later good line still plays).
  - `test_close_returns_promptly_while_speaking` (`close()` with a blocking line → thread joined in under 1 s).
- [ ] **Step 2: Run, expect FAIL.** `uv run --python 3.12 --extra voice pytest tests/test_speech.py -q`
- [ ] **Step 3: Implement `Speaker`** with a `threading.Condition`, a deque of `(text, is_alert)`, a per-line `threading.Event` for the current line, a `paused` flag and a `closed` flag.
- [ ] **Step 4: Run, expect PASS**, then the full suite.
- [ ] **Step 5: Commit** `feat: Speaker plays one line at a time; replies interrupt, alerts wait, pause while recording`

---

### Task 3: Piper engine, dependency, voice download, voice checkpoint

**Files:**
- Modify: `src/kitchen/speech.py`, `pyproject.toml` (voice extra)
- Test: `tests/test_speech.py`

**Interfaces:**
- Produces: `class PiperEngine(voice_name: str, voices_dir: Path, download: Callable[[str, Path], None] | None = None)` with `speak(text, stop)`. The default `download` uses Piper's own downloader. Also `make_speaker(settings) -> Speaker | None`, which returns `None` when `settings.speak == "off"`. The voices dir is `PROJECT_ROOT / "data" / "voices"`.

- [ ] **Step 1: Check Piper on this machine before writing code.** Add `"piper-tts>=1.3,<2"` to the `voice` extra (adjust the floor to the newest version that installs). Run `uv run --python 3.12 --extra voice python -c "import piper; print(piper.__file__)"`. Find the Python download function in `piper/download_voices.py`, along with its signature. If it won't install or import, **stop and tell the owner** (spec: no engine switch without asking).
- [ ] **Step 2: Write failing tests** with a fake `download` and monkeypatched loading/playing:
  - `test_missing_voice_downloads_once`: the `.onnx` file is absent → `download` is called with `("en_GB-alba-medium", voices_dir)` and prints `"Downloading the voice (one time)…"`. A second `speak` doesn't download again.
  - `test_download_failure_raises_clear_error`: `download` raises → `speak` raises `RuntimeError` whose text contains `python -m piper.download_voices en_GB-alba-medium --data-dir`. Speaker (Task 2) turns this into the single printed note.
  - `test_make_speaker_off_is_none`.
- [ ] **Step 3: Run, expect FAIL.**
- [ ] **Step 4: Implement.** Import `piper` and `sounddevice` lazily inside methods, as `LocalVoice` does. Load `PiperVoice` once. For each `voice.synthesize(text)` chunk, open/reuse an `sd.RawOutputStream(samplerate=chunk.sample_rate, channels=chunk.sample_channels, dtype="int16")` and write `chunk.audio_int16_bytes` in slices of about 0.1 s, checking `stop` between slices, so a stop takes effect within about 0.1 s. If streaming fails on Windows, synthesise the whole line first (spec fallback).
- [ ] **Step 5: Run, expect PASS**, then the full suite.
- [ ] **Step 6: Live smoke test (manual, real audio):** `uv run --python 3.12 --extra voice python -c "from kitchen.speech import PiperEngine; from kitchen.config import PROJECT_ROOT; import threading; PiperEngine('en_GB-alba-medium', PROJECT_ROOT/'data'/'voices').speak('Pasta timer is done.', threading.Event())"`. You should hear it.
- [ ] **Step 7: Voice checkpoint with the owner.** Play the same sentence in `en_GB-alba-medium`, `en_GB-jenny_dioco-medium` and `en_GB-northern_english_male-medium` (check that the names exist with `python -m piper.download_voices`, and substitute GB voices that do). The owner picks one. Set it as the `KITCHEN_VOICE` default (and in the Task 1 config test).
- [ ] **Step 8: Commit** `feat: offline Piper voice, downloaded once into data/voices`

---

### Task 4: Wire it in: speak voice replies and alerts, stop on keys, pause while recording

**Files:**
- Modify: `src/kitchen/voice.py`, `src/kitchen/app.py`
- Test: `tests/test_voice.py`, `tests/test_app.py`

**Interfaces:**
- Consumes: `Speaker` (`say`, `alert`, `stop`, `pause`, `resume`, `close`), `spoken_line`, `alert_lines`, `make_speaker`, `Settings.speak`.
- Produces:
  - `class VoiceState` in `voice.py`, with `from_voice: bool = False`.
  - `voice_bindings(model_name="small.en", autosend=True, speaker=None, state=None) -> KeyBindings`, keeping the current positional parameters.
  - `KitchenApp.last_kind: str | None`, set by `handle()` to `command.kind` or `None` for Claude.
  - `should_speak(mode: str, from_voice: bool) -> bool`: true for `"always"`, or for `"voice"` with `from_voice`.

- [ ] **Step 1: Write failing tests.**
  - `test_voice.py`, `test_transcript_marks_state_from_voice`: a transcript is inserted → `state.from_voice is True`.
  - `test_voice.py`, `test_alt_p_pauses_speech_and_resumes_after`: a fake speaker records calls → `pause` before `transcribe_clip` runs, `resume` after, including when there is no speech.
  - `test_app.py`: `last_kind` is `"list"` after `list`, and `None` after a Claude question (fake chat).
  - `test_app.py`: `should_speak("voice", False) is False`, `should_speak("voice", True)`, `should_speak("always", False)`, `should_speak("off", True) is False`.
  - `test_app.py`, `test_timer_alert_goes_to_speaker`: drive one `_poll_timers` iteration with a fake link that returns `"pasta"` and a fake speaker → `speaker.alert("Pasta timer is done.")`, and the printed alert still contains `"\a"`. Refactor the loop body into `async def _timer_tick(app, speaker) -> None` so the test can call it once.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
  - `voice.py`: when Alt+P starts recording, call `speaker.pause()`. In `fill_draft`'s `finally`, call `speaker.resume()`. When text is inserted, set `state.from_voice = True`.
  - `app.py` `_input_loop(app, bindings, speaker, state, mode)`: set `state.from_voice = False` before each prompt. Add `session.default_buffer.on_text_changed += lambda _: speaker.stop()` (any typing stops speech). After printing a reply: `if speaker and should_speak(mode, state.from_voice): speaker.say(spoken_line(app.last_kind, reply))`.
  - `_timer_tick`: print as now, then `speaker.alert(line)` for each line in `alert_lines(finished)`.
  - `main()`: `speaker = make_speaker(settings)`. Pass it (and one `VoiceState`) to `voice_bindings` and the loops. Call `speaker.close()` in a `finally`.
- [ ] **Step 4: Run, expect PASS**, then the full suite.
- [ ] **Step 5: Commit** `feat: speak replies to voice commands and timer alerts; typing or Alt+P stops speech`

---

### Task 5: Docs and live check

**Files:**
- Modify: `README.md` (voice section), `.env.example`, `docs/next-steps.md`, `AGENT-HANDOFF.txt` (git-ignored)

- [ ] **Step 1:** In the README, add spoken replies (what's spoken, how to stop it), `KITCHEN_SPEAK`, `KITCHEN_VOICE`, the one-time voice download and the manual download command. In `.env.example`, add the commented lines `# KITCHEN_WHISPER_MODEL=small.en`, `# KITCHEN_VOICE_AUTOSEND=on`, `# KITCHEN_SPEAK=voice` and `# KITCHEN_VOICE=<chosen voice>`. In `next-steps.md`, mark spoken replies done (pending live test), add a later stage "send the full reply to the phone on request", and remove the `.env.example` known issue.
- [ ] **Step 2: Full suite.** `uv run --python 3.12 --extra voice pytest -q` → all pass (300 + new).
- [ ] **Step 3: Owner's live check** (start the app as in `docs/next-steps.md` "Running it"):
  - Alt+P "what's in my fridge" → hear the count line.
  - Alt+P a Claude question → hear one sentence and no token numbers.
  - Typed `list` → silent.
  - `timer 5 seconds test` → bell plus "Test timer is done."
  - Press a key while it talks → it stops.
  - Alt+P while it talks → it stops before "Listening…".
- [ ] **Step 4: Commit** `docs: spoken replies in README, settings in .env.example, next steps`. Append "finished" to `AGENT-HANDOFF.txt`.
