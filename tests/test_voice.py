"""Voice input offers a draft and preserves text typed while it works."""

import asyncio
import struct
from types import SimpleNamespace

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.keys import Keys

from kitchen.voice import EndOfSpeech, LocalVoice, chunk_level, voice_bindings


async def test_voice_inserts_editable_draft(monkeypatch):
    monkeypatch.setattr(LocalVoice, "transcribe_clip", lambda self: "got chicken")
    bindings = voice_bindings()
    (record,) = bindings.get_bindings_for_keys((Keys.Escape, "p"))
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
    bindings = voice_bindings()
    (record,) = bindings.get_bindings_for_keys((Keys.Escape, "p"))
    (wait_for_transcript,) = bindings.get_bindings_for_keys((Keys.ControlM,))
    buffer = Buffer()
    loop = asyncio.get_running_loop()

    def transcribe(self):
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
