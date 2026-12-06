"""Record and transcribe a short clip, then offer it as editable input."""

import asyncio
import io
import math
import sys
import threading
import wave
from array import array
from collections.abc import Callable

from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings

# When to stop listening (seconds). Loudness is relative to the room, measured
# at the start, so a steady fan or fridge hum never counts as talking.
CHUNK_S = 0.03
CALIBRATE_S = 0.3
SILENCE_END_S = 1.0
NO_SPEECH_S = 5.0
MAX_S = 15.0
SPEECH_RATIO = 3.0  # speech is this many times louder than the room...
SPEECH_FLOOR = 300.0  # ...and never quieter than this (for a silent room)
AUTOSEND_S = 2.0  # hands-free: a draft sends itself unless you touch the keyboard


def chunk_level(chunk: bytes) -> float:
    """Loudness (RMS) of a chunk of 16-bit little-endian mono samples."""
    samples = array("h")
    samples.frombytes(chunk[: len(chunk) - len(chunk) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


class EndOfSpeech:
    """Fed one loudness level per chunk; says when the owner has finished."""

    def __init__(self, chunk_seconds: float = 0.03) -> None:
        def chunks(seconds: float) -> int:
            return round(seconds / chunk_seconds)

        self._calibrate = chunks(CALIBRATE_S)
        self._silence_end = chunks(SILENCE_END_S)
        self._no_speech = chunks(NO_SPEECH_S)
        self._max = chunks(MAX_S)
        self._count = 0
        self._quiet_run = 0
        self._background: float | None = None
        self.heard_speech = False

    def feed(self, level: float) -> bool:
        """True when listening should stop."""
        self._count += 1
        if self._count <= self._calibrate:
            # The quietest moment, not the average: talking straight away
            # mustn't make the room seem loud.
            self._background = level if self._background is None else min(self._background, level)
        elif level >= max(SPEECH_FLOOR, SPEECH_RATIO * (self._background or 0.0)):
            self.heard_speech = True
            self._quiet_run = 0
        else:
            self._quiet_run += 1
        if self.heard_speech and self._quiet_run >= self._silence_end:
            return True
        if not self.heard_speech and self._count >= self._no_speech:
            return True
        return self._count >= self._max


async def _countdown(seconds: float) -> None:
    await asyncio.sleep(seconds)


def listen(read_chunk: Callable[[], bytes], end: EndOfSpeech, stop: threading.Event) -> bytes | None:
    """Read chunks until the owner stops talking or presses Alt+P.
    None when nothing louder than the room was heard."""
    audio = bytearray()
    while not stop.is_set():
        chunk = read_chunk()
        audio += chunk
        if end.feed(chunk_level(chunk)):
            break
    return bytes(audio) if end.heard_speech else None


class LocalVoice:
    def __init__(self, model_name: str = "small.en") -> None:
        self.model_name = model_name
        self.model = None

    def transcribe_clip(self, stop: threading.Event) -> str:
        import sounddevice as sd
        from faster_whisper import WhisperModel

        if self.model is None:
            print("Loading the local speech model. The first run may download it.", flush=True)
            self.model = WhisperModel(self.model_name, device="cpu", compute_type="int8")

        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        frames = int(rate * CHUNK_S)
        with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16", blocksize=frames) as mic:

            def read_chunk() -> bytes:
                data, overflowed = mic.read(frames)
                if overflowed:
                    raise RuntimeError("The microphone dropped audio. Press Alt+P to try again.")
                return bytes(data)

            print("Listening… (Alt+P to stop)", flush=True)
            audio = listen(read_chunk, EndOfSpeech(CHUNK_S), stop)
        if audio is None:
            return ""

        print("Transcribing locally…", flush=True)
        with io.BytesIO() as audio_file:
            with wave.open(audio_file, "wb") as clip:
                clip.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                clip.writeframes(audio)
            audio_file.seek(0)
            segments, _ = self.model.transcribe(audio_file, language="en", vad_filter=True)
            return " ".join(" ".join(segment.text for segment in segments).split())


def voice_bindings(model_name: str = "small.en", autosend: bool = True) -> KeyBindings:
    bindings = KeyBindings()
    voice = LocalVoice(model_name)
    busy = False
    stop = threading.Event()

    @bindings.add("enter", filter=Condition(lambda: busy))
    def wait_for_transcript(event) -> None:
        print("Wait for the transcript before pressing Enter.")

    @bindings.add("escape", "p", filter=Condition(lambda: busy))
    def stop_recording(event) -> None:
        stop.set()  # listen() ends and what was heard is transcribed

    @bindings.add("escape", "p", filter=Condition(lambda: not busy))
    def transcribe(event):
        nonlocal busy, stop
        buffer = event.current_buffer
        if buffer.text:
            print("Clear the input line before recording.")
            return

        busy = True
        stop = threading.Event()
        return fill_draft(buffer, stop)

    async def fill_draft(buffer, stop_event: threading.Event) -> None:
        nonlocal busy
        try:
            text = await asyncio.to_thread(voice.transcribe_clip, stop_event)
            if not text:
                print("No speech recognised. Press Alt+P to try again.")
            elif not buffer.text:
                buffer.insert_text(text)
                if autosend:
                    busy = False  # recording is over: Enter sends now, Alt+P starts afresh
                    print(f"Sending in {AUTOSEND_S:g} s — press any key to edit.", flush=True)
                    await _countdown(AUTOSEND_S)
                    # Any edit or cursor move means "let me fix it": keep the draft.
                    if buffer.text == text and buffer.cursor_position == len(text):
                        buffer.validate_and_handle()
            else:
                print("Voice transcript discarded because the input line was edited.")
        except ModuleNotFoundError:
            print("Voice needs the optional packages. Start with 'uv run --python 3.12 --extra voice kitchen'.")
        except Exception as error:
            print(f"Voice recording or transcription failed: {error}")
        finally:
            busy = False

    return bindings
