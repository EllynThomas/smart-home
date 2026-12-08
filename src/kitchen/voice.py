"""Record and transcribe a short clip, then offer it as editable input."""

import asyncio
import io
import math
import sys
import threading
import wave
from array import array
from collections.abc import Callable
from dataclasses import dataclass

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
SPEECH_START_CHUNKS = 3  # ~90 ms of loudness: a pan clatter is not talking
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
        self._loud_run = 0
        self._quiet_run = 0
        self._calibration: list[float] = []
        self._threshold = SPEECH_FLOOR
        self.heard_speech = False

    def feed(self, level: float) -> bool:
        """True when listening should stop."""
        self._count += 1
        if self._count <= self._calibrate:
            self._calibration.append(level)
            if self._count == self._calibrate:
                # A quiet moment, not the average: talking straight away mustn't
                # make the room seem loud. The second quietest, so one silent
                # start-up buffer doesn't make a running fan count as talking.
                quiet = sorted(self._calibration)
                background = quiet[1] if len(quiet) > 1 else quiet[0]
                self._threshold = max(SPEECH_FLOOR, SPEECH_RATIO * background)
        elif level >= self._threshold:
            self._loud_run += 1
            if self._loud_run >= SPEECH_START_CHUNKS:
                self.heard_speech = True
            if self.heard_speech:
                self._quiet_run = 0
        else:
            self._loud_run = 0
            self._quiet_run += 1
        if self.heard_speech and self._quiet_run >= self._silence_end:
            return True
        if not self.heard_speech and self._count >= self._no_speech:
            return True
        return self._count >= self._max


async def _countdown(seconds: float) -> None:
    await asyncio.sleep(seconds)


def listen(read_chunk: Callable[[], bytes], end: EndOfSpeech, stop: threading.Event) -> bytes | None:
    """Read chunks until the owner stops talking or presses Alt+P. None when
    nothing was heard; after Alt+P whatever was heard is kept (Whisper's own
    voice filter drops real silence)."""
    audio = bytearray()
    while not stop.is_set():
        chunk = read_chunk()
        audio += chunk
        if end.feed(chunk_level(chunk)):
            break
    if audio and (end.heard_speech or stop.is_set()):
        return bytes(audio)
    return None


class LocalVoice:
    def __init__(self, model_name: str = "small.en") -> None:
        self.model_name = model_name
        self.model = None
        self.abandoned = threading.Event()  # the app is quitting: skip transcription
        self.listening = threading.Event()  # the mic is open (model loaded)

    def transcribe_clip(self, stop: threading.Event) -> str:
        self.listening.clear()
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
            self.listening.set()
            try:
                audio = listen(read_chunk, EndOfSpeech(CHUNK_S), stop)
            finally:
                self.listening.clear()
        if audio is None or self.abandoned.is_set():
            return ""

        print("Transcribing locally…", flush=True)
        with io.BytesIO() as audio_file:
            with wave.open(audio_file, "wb") as clip:
                clip.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                clip.writeframes(audio)
            audio_file.seek(0)
            segments, _ = self.model.transcribe(audio_file, language="en", vad_filter=True)
            return " ".join(" ".join(segment.text for segment in segments).split())


@dataclass
class VoiceState:
    """Shared with the input loop: did the current line come from the mic?
    (Still true if the owner edited the draft before sending.)"""

    from_voice: bool = False


def voice_bindings(
    model_name: str = "small.en",
    autosend: bool = True,
    speaker=None,
    state: VoiceState | None = None,
) -> KeyBindings:
    """speaker (optional) is hushed and held while the mic is open, so the
    assistant never records its own voice."""
    state = state if state is not None else VoiceState()
    bindings = KeyBindings()
    voice = LocalVoice(model_name)
    busy = False  # recording or transcribing
    run = 0  # which recording is current, so an older one can't clear `busy`
    stop = threading.Event()
    cancel_send = None  # set while a draft is counting down to auto-send

    @bindings.add("enter", filter=Condition(lambda: busy))
    def wait_for_transcript(event) -> None:
        print("Wait for the transcript before pressing Enter.")

    @bindings.add("escape", "p", filter=Condition(lambda: busy))
    def stop_recording(event) -> None:
        if voice.listening.is_set():
            stop.set()  # listen() ends and what was heard is transcribed
        else:
            print("Still getting ready — speak when you see 'Listening…'.")

    @bindings.add("escape", "p", filter=Condition(lambda: not busy))
    def transcribe(event):
        nonlocal busy, run, stop
        buffer = event.current_buffer
        if cancel_send:
            cancel_send()  # Alt+P during the countdown: drop that draft, record again
            buffer.reset()
        elif buffer.text:
            print("Clear the input line before recording.")
            return

        busy = True
        run += 1
        stop = threading.Event()
        voice.abandoned.clear()
        if speaker:
            speaker.pause()  # before the mic opens
        return fill_draft(buffer, stop, run)

    async def fill_draft(buffer, stop_event: threading.Event, my_run: int) -> None:
        nonlocal busy, cancel_send
        resumed = False

        def resume() -> None:
            """The mic is closed: held alerts may play. Called after the draft
            goes in, since inserting it is a text change that hushes speech."""
            nonlocal resumed
            if speaker and not resumed:
                resumed = True
                speaker.resume()

        try:
            text = await asyncio.to_thread(voice.transcribe_clip, stop_event)
            if not text:
                print("No speech recognised. Press Alt+P to try again.")
            elif not buffer.text:
                buffer.insert_text(text)
                state.from_voice = True
                resume()
                if autosend:
                    busy = False  # recording is over: Enter sends now, Alt+P redoes
                    await _send_unless_touched(buffer)
            else:
                print("Voice transcript discarded because the input line was edited.")
        except asyncio.CancelledError:
            # The prompt closed (Enter, quit): free the microphone thread now.
            stop_event.set()
            voice.abandoned.set()
            raise
        except ModuleNotFoundError:
            print("Voice packages are missing. Run 'uv sync' in the project folder, then start with 'uv run kitchen'.")
        except Exception as error:
            print(f"Voice recording or transcription failed: {error}")
        finally:
            resume()
            if run == my_run:
                busy = False

    async def _send_unless_touched(buffer) -> None:
        """Any key that edits the draft or moves the cursor (even typing then
        deleting), or Alt+P, cancels the auto-send."""
        nonlocal cancel_send
        touched = False

        def touch(*_) -> None:
            nonlocal touched
            touched = True

        buffer.on_text_changed += touch
        buffer.on_cursor_position_changed += touch
        cancel_send = touch
        print(f"Sending in {AUTOSEND_S:g} s — press any key to edit.", flush=True)
        try:
            await _countdown(AUTOSEND_S)
        finally:
            buffer.on_text_changed -= touch
            buffer.on_cursor_position_changed -= touch
            if cancel_send is touch:
                cancel_send = None
        if not touched:
            buffer.validate_and_handle()

    return bindings
