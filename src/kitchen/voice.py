"""Record and transcribe a short clip, then offer it as editable input."""

import asyncio
import io
import wave

from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings


class LocalVoice:
    def __init__(self) -> None:
        self.model = None

    def transcribe_clip(self) -> str:
        import sounddevice as sd
        from faster_whisper import WhisperModel

        if self.model is None:
            print("Loading the local speech model. The first run may download it.", flush=True)
            self.model = WhisperModel("small.en", device="cpu", compute_type="int8")

        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16") as mic:
            print("Speak now. Recording for five seconds.", flush=True)
            audio, overflowed = mic.read(rate * 5)
        if overflowed:
            raise RuntimeError("The microphone dropped audio. Press Alt+P to try again.")

        print("Transcribing locally…", flush=True)
        with io.BytesIO() as audio_file:
            with wave.open(audio_file, "wb") as clip:
                clip.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                clip.writeframes(bytes(audio))
            audio_file.seek(0)
            segments, _ = self.model.transcribe(audio_file, language="en", vad_filter=True)
            return " ".join(" ".join(segment.text for segment in segments).split())


def voice_bindings() -> KeyBindings:
    bindings = KeyBindings()
    voice = LocalVoice()
    busy = False

    @bindings.add("enter", filter=Condition(lambda: busy))
    def wait_for_transcript(event) -> None:
        print("Wait for the transcript before pressing Enter.")

    @bindings.add("escape", "p", filter=Condition(lambda: not busy))
    def transcribe(event):
        nonlocal busy
        buffer = event.current_buffer
        if buffer.text:
            print("Clear the input line before recording.")
            return

        busy = True
        return fill_draft(buffer)

    async def fill_draft(buffer) -> None:
        nonlocal busy
        try:
            text = await asyncio.to_thread(voice.transcribe_clip)
            if not text:
                print("No speech recognised. Press Alt+P to try again.")
            elif not buffer.text:
                buffer.insert_text(text)
            else:
                print("Voice transcript discarded because the input line was edited.")
        except ModuleNotFoundError:
            print("Voice needs the optional packages. Start with 'uv run --python 3.12 --extra voice kitchen'.")
        except Exception as error:
            print(f"Voice recording or transcription failed: {error}")
        finally:
            busy = False

    return bindings
