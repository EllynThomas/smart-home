# Stage 3 Voice: Stop on Silence + Hands-free Send Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Voice recordings end when the owner stops talking (or on Alt+P), and the transcript sends itself after 2 s unless they touch the keyboard.

**Architecture:** A pure `EndOfSpeech` class decides from chunk loudness when to stop; a `listen()` loop feeds it mic chunks and honours a stop event. `voice_bindings()` gains a second Alt+P binding (stop while recording) and an auto-send countdown. Two new settings come from `config.py`.

**Tech Stack:** Python 3.12 voice extra (faster-whisper, sounddevice), prompt_toolkit, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-stage3-voice-hands-free-design.md`

## Global Constraints

- Button-only: Alt+P (`Keys.Escape, "p"`). No wake words.
- Values: calibration 0.3 s, silence end 1.0 s, no-speech give-up 5.0 s, cap 15.0 s, auto-send 2.0 s — named constants.
- Copy: `"Listening… (Alt+P to stop)"`, `"Sending in 2 s — press any key to edit."`; keep existing "No speech recognised. Press Alt+P to try again."
- Settings: `KITCHEN_WHISPER_MODEL` (default `small.en`), `KITCHEN_VOICE_AUTOSEND` (default on; `0`, `off`, `false`, `no` → off, case-insensitive).
- Heavy imports (`sounddevice`, `faster_whisper`) stay lazy inside functions; tests never need a mic.
- Commit messages: no co-author / Claude attribution lines.

## Review Focus

- Owner starts talking the instant "Listening…" appears (calibration hears speech) → still detects the end of speech. Test in Task 1.
- Loud steady background (extractor fan) → fan alone never counts as speech; real speech still ends on silence. Test in Task 1.
- Short mid-sentence pause (0.5 s) → recording continues. Test in Task 1.
- Owner edits or moves the cursor during the countdown → nothing is sent. Test in Task 3.
- Alt+P pressed while recording → stops and transcribes what was heard, never starts a second recording. Test in Task 2.

---

### Task 1: `EndOfSpeech` and chunk loudness

**Files:**
- Modify: `src/kitchen/voice.py`
- Test: `tests/test_voice.py`

**Interfaces:**
- Produces: `chunk_level(chunk: bytes) -> float` (RMS of little-endian int16 samples; `0.0` for empty); `class EndOfSpeech(chunk_seconds: float = 0.03)` with `feed(level: float) -> bool` (True = stop now) and attribute `heard_speech: bool`. Constants `CALIBRATE_S = 0.3`, `SILENCE_END_S = 1.0`, `NO_SPEECH_S = 5.0`, `MAX_S = 15.0`, `SPEECH_RATIO = 3.0`, `SPEECH_FLOOR = 300.0`.

- [ ] **Step 1: Write failing tests** (helper `run(levels) -> (stopped_at_index | None, heard)` feeding `EndOfSpeech(0.03)` until `feed` returns True):

```python
def test_chunk_level_rms():
    assert chunk_level(b"") == 0.0
    assert chunk_level(struct.pack("<4h", 1000, -1000, 1000, -1000)) == 1000.0

def test_ends_after_one_second_of_quiet():
    levels = [50] * 10 + [5000] * 30 + [50] * 100     # 0.3 s room, 0.9 s speech
    stop, heard = run(levels)
    assert heard and stop == 10 + 30 + 33 - 1          # round(1.0 / 0.03) = 33 chunks of quiet

def test_short_pause_does_not_end():
    levels = [50] * 10 + [5000] * 20 + [50] * 16 + [5000] * 20 + [50] * 100
    stop, _ = run(levels)
    assert stop > 10 + 20 + 16 + 20

def test_fan_noise_is_not_speech():
    stop, heard = run([2000] * 10 + [2100] * 200)      # steady fan, nobody talks
    assert not heard and stop == round(5.0 / 0.03) - 1

def test_speech_over_fan_still_ends():
    stop, heard = run([2000] * 10 + [9000] * 30 + [2000] * 100)
    assert heard and stop < 10 + 30 + 40

def test_talking_straight_away_still_ends():
    stop, heard = run([50] * 2 + [5000] * 40 + [50] * 100)   # speech during calibration
    assert heard and stop is not None and stop < 42 + 40

def test_cap_at_fifteen_seconds():
    stop, heard = run([50] * 10 + [5000] * 1000)
    assert heard and stop == round(15.0 / 0.03) - 1
```

Assert exact chunk counts using `round(seconds / chunk_seconds)`; adjust the literal in `test_ends_after_one_second_of_quiet` to that rule if it differs by one, and ledger it.

- [ ] **Step 2: Run** `uv run pytest tests/test_voice.py -q` — Expected: ImportError for `chunk_level`/`EndOfSpeech`.

- [ ] **Step 3: Implement.** Calibration chunks (first `round(CALIBRATE_S/chunk)`) set `background = min(levels seen)` (min, so speech during calibration doesn't inflate it); threshold `max(SPEECH_FLOOR, SPEECH_RATIO * background)`. Calibration chunks are never speech. Stop when: speech heard and `round(SILENCE_END_S/chunk)` consecutive non-speech chunks; or no speech by `round(NO_SPEECH_S/chunk)` chunks; or `round(MAX_S/chunk)` chunks total. Use `audioop`-free maths (`array("h")` + `math.sqrt`).

- [ ] **Step 4: Run** `uv run pytest tests/test_voice.py -q` — Expected: PASS.

- [ ] **Step 5: Commit** `git commit -am "feat: decide from loudness when the owner has stopped talking"`

---

### Task 2: Listen until silence or Alt+P; swappable model

**Files:**
- Modify: `src/kitchen/voice.py`, `src/kitchen/config.py`, `src/kitchen/app.py` (`_input_loop`, `main`)
- Test: `tests/test_voice.py`, `tests/test_config.py`

**Interfaces:**
- Consumes: Task 1 `EndOfSpeech`, `chunk_level`.
- Produces: `listen(read_chunk: Callable[[], bytes], end: EndOfSpeech, stop: threading.Event) -> bytes | None` (all audio read, or `None` when no speech was heard); `LocalVoice(model_name: str = "small.en")` with `transcribe_clip(self, stop: threading.Event) -> str`; `voice_bindings(model_name: str = "small.en", autosend: bool = True) -> KeyBindings`; `Settings.whisper_model: str`, `Settings.voice_autosend: bool`; `_input_loop(app, bindings)`.

- [ ] **Step 1: Write failing tests**

```python
def test_listen_stops_on_silence_and_returns_audio():
    chunks = iter([quiet] * 10 + [loud] * 30 + [quiet] * 200)   # 0.03 s int16 chunks
    audio = listen(lambda: next(chunks), EndOfSpeech(0.03), threading.Event())
    assert audio is not None and len(audio) == len(quiet) * (10 + 30 + 33)

def test_listen_returns_none_without_speech():
    assert listen(lambda: quiet, EndOfSpeech(0.03), threading.Event()) is None

def test_listen_stop_event_ends_early():
    stop = threading.Event()
    def read():
        reads.append(1)
        if len(reads) == 20: stop.set()
        return loud if len(reads) > 10 else quiet
    reads = []
    assert listen(read, EndOfSpeech(0.03), stop) is not None and len(reads) == 20

async def test_alt_p_while_recording_stops_not_restarts(monkeypatch):
    # transcribe_clip(self, stop) waits until stop.is_set(), then returns "got eggs"
    # press Alt+P (start), then Alt+P again while busy: the second press sets stop;
    # exactly one transcription ran and the draft is "got eggs".

def test_voice_settings(monkeypatch):
    monkeypatch.delenv("KITCHEN_WHISPER_MODEL", raising=False)
    monkeypatch.delenv("KITCHEN_VOICE_AUTOSEND", raising=False)
    s = load_settings()
    assert s.whisper_model == "small.en" and s.voice_autosend is True
    for off in ("0", "off", "False", "no"):
        monkeypatch.setenv("KITCHEN_VOICE_AUTOSEND", off)
        assert load_settings().voice_autosend is False
    monkeypatch.setenv("KITCHEN_WHISPER_MODEL", "base.en")
    assert load_settings().whisper_model == "base.en"
```

Update Codex's two existing tests: they unpack exactly one `(Escape, "p")` binding — pick the start binding by its filter (`b.filter()` true when idle) and call `voice_bindings(autosend=False)` so they keep testing the draft-only path. Fake `transcribe_clip` now takes `(self, stop)`.

- [ ] **Step 2: Run** `uv run pytest tests/test_voice.py tests/test_config.py -q` — Expected: new tests FAIL.

- [ ] **Step 3: Implement.**
- `listen`: loop `read_chunk()`, append, `end.feed(chunk_level(chunk))`; break on True or `stop.is_set()`; return `None` if `not end.heard_speech`.
- `LocalVoice.transcribe_clip(stop)`: open `RawInputStream(samplerate=rate, channels=1, dtype="int16", blocksize=frames)` with `frames = int(rate * 0.03)`; `read_chunk` reads `frames` and raises the existing overflow error; print `"Listening… (Alt+P to stop)"`; `None` → return `""` without transcribing; else transcribe as now using `WhisperModel(self.model_name, ...)`.
- `voice_bindings`: one `threading.Event` per recording; second `("escape", "p")` binding with `filter=Condition(lambda: busy)` that sets it. Keep the busy-Enter binding.
- `config.py`: two fields as in Global Constraints. `app.py`: `main` builds `voice_bindings(settings.whisper_model, settings.voice_autosend)` and passes it to `_input_loop(app, bindings)`.

- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all PASS.

- [ ] **Step 5: Commit** `git commit -am "feat: recording ends on silence or Alt+P; model is a setting"`

---

### Task 3: Hands-free send after 2 s

**Files:**
- Modify: `src/kitchen/voice.py`, `README.md`
- Test: `tests/test_voice.py`

**Interfaces:**
- Consumes: Task 2 `voice_bindings(model_name, autosend)`.
- Produces: module constant `AUTOSEND_S = 2.0` (tests monkeypatch it small).

- [ ] **Step 1: Write failing tests** (monkeypatch `voice.AUTOSEND_S` to `0.01`; fake `transcribe_clip` returns `"got chicken"`; buffer with an `accept_handler` recording submissions):

```python
async def test_autosend_submits_after_countdown(...):
    await record.handler(event)
    assert submitted == ["got chicken"]

async def test_edit_during_countdown_cancels(...):
    # monkeypatch asyncio.sleep in kitchen.voice (or AUTOSEND_S) so that during the
    # wait the test calls buffer.insert_text("s")
    assert submitted == [] and buffer.text == "got chickens"

async def test_cursor_move_during_countdown_cancels(...):
    # during the wait: buffer.cursor_left()
    assert submitted == []

async def test_autosend_off_leaves_draft(...):   # voice_bindings(autosend=False)
    assert submitted == [] and buffer.text == "got chicken"

async def test_no_speech_sends_nothing(...):     # transcribe returns ""
    assert submitted == [] and buffer.text == ""
```

- [ ] **Step 2: Run** `uv run pytest tests/test_voice.py -q` — Expected: autosend tests FAIL.

- [ ] **Step 3: Implement** in `fill_draft`, after inserting: if `autosend`, print `"Sending in 2 s — press any key to edit."`, `await asyncio.sleep(AUTOSEND_S)`, then call `buffer.validate_and_handle()` only if `buffer.text == text` and `buffer.cursor_position == len(text)`. "Any key" is detected as any edit or cursor move — keys that change neither (e.g. Shift alone) can't be seen and don't matter. README: replace the five-second description with the new behaviour and both settings.

- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all PASS.

- [ ] **Step 5: Commit** `git commit -am "feat: voice drafts send themselves after 2 s unless you touch the keyboard"`

---

### Task 4: Live check (owner)

Not automatable here (needs the owner's mic). After merge-ready, ask the owner to run the voice app (Codex's command in `AGENT-HANDOFF.txt` or `uv run --python 3.12 --extra voice kitchen`) and try: a long sentence, a short one, a mid-sentence pause, Alt+P to stop early, and pressing a key during "Sending in 2 s". Tune the constants only if the owner reports a problem.
