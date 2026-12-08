"""Voice input offers a draft and preserves text typed while it works."""

import asyncio
import struct
import threading
from types import SimpleNamespace

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.keys import Keys

from kitchen.voice import EndOfSpeech, LocalVoice, chunk_level, listen, voice_bindings


def alt_p(bindings):
    """The Alt+P binding active now: start when idle, stop while recording."""
    (binding,) = [b for b in bindings.get_bindings_for_keys((Keys.Escape, "p")) if b.filter()]
    return binding


async def test_voice_inserts_editable_draft(monkeypatch):
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: "got chicken")
    bindings = voice_bindings(autosend=False)
    record = alt_p(bindings)
    assert not bindings.get_bindings_for_keys(("p",))
    submitted = []
    buffer = Buffer(accept_handler=lambda draft: submitted.append(draft.text))
    await record.handler(SimpleNamespace(current_buffer=buffer))
    assert buffer.text == "got chicken"
    assert submitted == []
    buffer.insert_text(" and peppers")
    buffer.validate_and_handle()
    assert submitted == ["got chicken and peppers"]


async def test_voice_preserves_text_entered_during_recording(monkeypatch):
    bindings = voice_bindings(autosend=False)
    record = alt_p(bindings)
    (wait_for_transcript,) = bindings.get_bindings_for_keys((Keys.ControlM,))
    buffer = Buffer()
    loop = asyncio.get_running_loop()

    def transcribe(self, stop):
        loop.call_soon_threadsafe(buffer.insert_text, "list")
        return "got chicken"

    monkeypatch.setattr(LocalVoice, "transcribe_clip", transcribe)
    recording = record.handler(SimpleNamespace(current_buffer=buffer))
    assert wait_for_transcript.filter()
    await recording
    assert buffer.text == "list"
    assert not wait_for_transcript.filter()


# -- deciding when the owner has stopped talking (no microphone needed) ------

def run(levels, chunk_seconds=0.03):
    """Feed loudness levels until EndOfSpeech says stop: (index it stopped at, heard)."""
    end = EndOfSpeech(chunk_seconds)
    for i, level in enumerate(levels):
        if end.feed(level):
            return i, end.heard_speech
    return None, end.heard_speech


def test_chunk_level_rms():
    assert chunk_level(b"") == 0.0
    assert chunk_level(struct.pack("<4h", 1000, -1000, 1000, -1000)) == 1000.0


def test_ends_after_one_second_of_quiet():
    levels = [50] * 10 + [5000] * 30 + [50] * 100  # 0.3 s room, 0.9 s speech
    stop, heard = run(levels)
    assert heard and stop == 10 + 30 + 33 - 1  # round(1.0 / 0.03) = 33 chunks of quiet


def test_short_pause_does_not_end():
    levels = [50] * 10 + [5000] * 20 + [50] * 16 + [5000] * 20 + [50] * 100
    stop, _ = run(levels)
    assert stop > 10 + 20 + 16 + 20


def test_fan_noise_is_not_speech():
    stop, heard = run([2000] * 10 + [2100] * 200)  # steady fan, nobody talks
    assert not heard and stop == round(5.0 / 0.03) - 1


def test_speech_over_fan_still_ends():
    stop, heard = run([2000] * 10 + [9000] * 30 + [2000] * 100)
    assert heard and stop < 10 + 30 + 40


def test_talking_straight_away_still_ends():
    stop, heard = run([50] * 2 + [5000] * 40 + [50] * 100)  # speech during calibration
    assert heard and stop is not None and stop < 42 + 40


def test_cap_at_fifteen_seconds():
    stop, heard = run([50] * 10 + [5000] * 1000)
    assert heard and stop == round(15.0 / 0.03) - 1


# -- listening until silence or Alt+P ----------------------------------------

QUIET = struct.pack("<3h", 50, -50, 50)
LOUD = struct.pack("<3h", 5000, -5000, 5000)


def test_listen_stops_on_silence_and_returns_audio():
    chunks = iter([QUIET] * 10 + [LOUD] * 30 + [QUIET] * 200)
    audio = listen(lambda: next(chunks), EndOfSpeech(0.03), threading.Event())
    assert audio is not None and len(audio) == len(QUIET) * (10 + 30 + 33)


def test_listen_returns_none_without_speech():
    assert listen(lambda: QUIET, EndOfSpeech(0.03), threading.Event()) is None


def test_listen_stop_event_ends_early():
    stop = threading.Event()
    reads = []

    def read():
        reads.append(1)
        if len(reads) == 20:
            stop.set()
        return LOUD if len(reads) > 10 else QUIET

    assert listen(read, EndOfSpeech(0.03), stop) is not None and len(reads) == 20


async def test_alt_p_while_recording_stops_not_restarts(monkeypatch):
    calls = []

    def transcribe(self, stop):
        calls.append(1)
        self.listening.set()  # model loaded, mic open
        return "got eggs" if stop.wait(timeout=2) else "timed out"

    monkeypatch.setattr(LocalVoice, "transcribe_clip", transcribe)
    bindings = voice_bindings(autosend=False)
    buffer = Buffer()
    event = SimpleNamespace(current_buffer=buffer)
    recording = asyncio.ensure_future(alt_p(bindings).handler(event))
    await asyncio.sleep(0.05)
    alt_p(bindings).handler(event)  # the stop binding now
    await recording
    assert calls == [1] and buffer.text == "got eggs"


# -- hands-free send ---------------------------------------------------------

import kitchen.voice as voice_module  # noqa: E402


def recorder(monkeypatch, transcript="got chicken", autosend=True, during_countdown=None):
    """Alt+P handler, its buffer and the submitted lines, with a fake mic and
    a countdown that runs `during_countdown(buffer)` instead of waiting."""
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: transcript)
    submitted = []
    buffer = Buffer(accept_handler=lambda b: submitted.append(b.text))

    async def countdown(seconds):
        assert seconds == voice_module.AUTOSEND_S
        if during_countdown:
            during_countdown(buffer)

    monkeypatch.setattr(voice_module, "_countdown", countdown)
    handler = alt_p(voice_bindings(autosend=autosend)).handler
    return (lambda: handler(SimpleNamespace(current_buffer=buffer))), buffer, submitted


async def test_autosend_submits_after_countdown(monkeypatch):
    press, buffer, submitted = recorder(monkeypatch)
    await press()
    assert submitted == ["got chicken"]


async def test_edit_during_countdown_cancels(monkeypatch):
    press, buffer, submitted = recorder(monkeypatch, during_countdown=lambda b: b.insert_text("s"))
    await press()
    assert submitted == [] and buffer.text == "got chickens"


async def test_cursor_move_during_countdown_cancels(monkeypatch):
    press, buffer, submitted = recorder(monkeypatch, during_countdown=lambda b: b.cursor_left())
    await press()
    assert submitted == [] and buffer.text == "got chicken"


async def test_autosend_off_leaves_draft(monkeypatch):
    press, buffer, submitted = recorder(monkeypatch, autosend=False)
    await press()
    assert submitted == [] and buffer.text == "got chicken"


async def test_no_speech_sends_nothing(monkeypatch):
    press, buffer, submitted = recorder(monkeypatch, transcript="")
    await press()
    assert submitted == [] and buffer.text == ""


async def test_enter_works_during_countdown(monkeypatch):
    seen = {}
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: "got chicken")
    bindings = voice_bindings()
    (wait_for_transcript,) = bindings.get_bindings_for_keys((Keys.ControlM,))

    async def countdown(seconds):
        seen["enter_blocked"] = wait_for_transcript.filter()

    monkeypatch.setattr(voice_module, "_countdown", countdown)
    await alt_p(bindings).handler(SimpleNamespace(current_buffer=Buffer()))
    assert seen == {"enter_blocked": False}


# -- review fixes ------------------------------------------------------------


def test_one_quiet_calibration_chunk_keeps_fan_protection():
    stop, heard = run([0] + [2000] * 9 + [2100] * 200)  # zero-filled first buffer, then fan
    assert not heard and stop == round(5.0 / 0.03) - 1


def test_single_clatter_is_not_speech():
    stop, heard = run([50] * 10 + [9000] + [50] * 200)  # a pan set down, then silence
    assert not heard and stop == round(5.0 / 0.03) - 1


def test_alt_p_stop_keeps_audio_even_if_quiet():
    stop = threading.Event()
    reads = []

    def read():
        reads.append(1)
        if len(reads) == 20:
            stop.set()
        return QUIET

    assert listen(read, EndOfSpeech(0.03), stop) == QUIET * 20


def test_stop_before_listening_returns_nothing():
    stop = threading.Event()
    stop.set()
    assert listen(lambda: LOUD, EndOfSpeech(0.03), stop) is None


async def test_alt_p_during_countdown_cancels_and_records_again(monkeypatch):
    transcripts = iter(["got chikken", "got chicken"])
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: next(transcripts))
    bindings = voice_bindings()
    submitted = []
    buffer = Buffer(accept_handler=lambda b: submitted.append(b.text))
    event = SimpleNamespace(current_buffer=buffer)
    redo = {}

    async def countdown(seconds):
        if not redo:  # first countdown: owner presses Alt+P to redo
            redo["task"] = asyncio.ensure_future(alt_p(bindings).handler(event))
            await asyncio.sleep(0)

    monkeypatch.setattr(voice_module, "_countdown", countdown)
    await alt_p(bindings).handler(event)
    await redo["task"]
    assert submitted == ["got chicken"]


async def test_type_then_backspace_during_countdown_cancels(monkeypatch):
    def type_and_undo(b):
        b.insert_text("x")
        b.delete_before_cursor()

    press, buffer, submitted = recorder(monkeypatch, during_countdown=type_and_undo)
    await press()
    assert submitted == [] and buffer.text == "got chicken"


async def test_quitting_while_recording_stops_the_microphone(monkeypatch):
    seen = {}

    def transcribe(self, stop):
        seen["stop"] = stop
        stop.wait(timeout=2)
        return "too late"

    monkeypatch.setattr(LocalVoice, "transcribe_clip", transcribe)
    bindings = voice_bindings()
    task = asyncio.ensure_future(alt_p(bindings).handler(SimpleNamespace(current_buffer=Buffer())))
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.sleep(0.05)
    assert seen["stop"].is_set()


async def test_alt_p_while_model_loads_says_so_and_keeps_recording(monkeypatch, capsys):
    loading_done = threading.Event()
    seen = {}

    def transcribe(self, stop):
        loading_done.wait(timeout=2)  # model still loading: not listening yet
        seen["stopped_early"] = stop.is_set()
        return "got eggs"

    monkeypatch.setattr(LocalVoice, "transcribe_clip", transcribe)
    bindings = voice_bindings(autosend=False)
    buffer = Buffer()
    event = SimpleNamespace(current_buffer=buffer)
    recording = asyncio.ensure_future(alt_p(bindings).handler(event))
    await asyncio.sleep(0.05)
    alt_p(bindings).handler(event)  # impatient second press while loading
    loading_done.set()
    await recording
    assert "Still getting ready" in capsys.readouterr().out
    assert seen == {"stopped_early": False} and buffer.text == "got eggs"


# -- spoken replies ------------------------------------------------------------

from kitchen.voice import VoiceState  # noqa: E402


class FakeSpeaker:
    def __init__(self):
        self.calls = []

    def pause(self):
        self.calls.append("pause")

    def resume(self):
        self.calls.append("resume")


async def test_transcript_marks_state_from_voice(monkeypatch):
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: "got chicken")
    state = VoiceState()
    assert state.from_voice is False
    bindings = voice_bindings(autosend=False, state=state)
    await alt_p(bindings).handler(SimpleNamespace(current_buffer=Buffer()))
    assert state.from_voice is True


async def test_no_transcript_leaves_state_typed(monkeypatch):
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: "")
    state = VoiceState()
    await alt_p(voice_bindings(autosend=False, state=state)).handler(SimpleNamespace(current_buffer=Buffer()))
    assert state.from_voice is False


async def test_alt_p_pauses_speech_until_transcribed(monkeypatch):
    speaker = FakeSpeaker()

    def transcribe(self, stop):
        speaker.calls.append("transcribe")
        return "got chicken"

    monkeypatch.setattr(LocalVoice, "transcribe_clip", transcribe)
    bindings = voice_bindings(autosend=False, speaker=speaker)
    await alt_p(bindings).handler(SimpleNamespace(current_buffer=Buffer()))
    assert speaker.calls == ["pause", "transcribe", "resume"]


async def test_speech_resumes_even_when_nothing_heard(monkeypatch):
    speaker = FakeSpeaker()
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: "")
    await alt_p(voice_bindings(autosend=False, speaker=speaker)).handler(SimpleNamespace(current_buffer=Buffer()))
    assert speaker.calls == ["pause", "resume"]


async def test_speech_resumes_only_after_the_draft_is_in(monkeypatch):
    """The draft's own insertion hushes speech (it's a text change); resuming
    after it means a held timer alert isn't cut off by it."""
    speaker = FakeSpeaker()
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self, stop: "got chicken")
    buffer = Buffer()
    buffer.on_text_changed += lambda _: speaker.calls.append("text changed")
    await alt_p(voice_bindings(autosend=False, speaker=speaker)).handler(SimpleNamespace(current_buffer=buffer))
    assert speaker.calls == ["pause", "text changed", "resume"]
