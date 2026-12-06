"""Voice input offers a draft and preserves text typed while it works."""

import asyncio
from types import SimpleNamespace

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.keys import Keys

from kitchen.voice import LocalVoice, voice_bindings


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
