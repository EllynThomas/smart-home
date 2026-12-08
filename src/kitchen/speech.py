"""Spoken replies: turn a reply into one short line, and say it out loud."""

import importlib.util
import re
import threading
from collections import deque
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

from kitchen.config import PROJECT_ROOT, Settings

VOICES_DIR = PROJECT_ROOT / "data" / "voices"
SLICE_S = 0.1  # audio is written in slices this long, so a stop is near-instant

MAX_SPOKEN = 200  # characters: one breath, not a recipe
MAX_SENTENCE = 400  # safety net for one runaway sentence

_NUMBERED = re.compile(r"^\s*\d+\.\s+(.*)$")
_ID = re.compile(r"\s*\[[\w:]+\]\s*$")
_SENTENCE_END = re.compile(r"[.!?](?=\s)")
_FRIDGE = "On your fridge list: "


def _lines(reply: str) -> list[str]:
    """The reply's lines, minus blanks and the token meter."""
    return [
        line.strip()
        for line in reply.splitlines()
        if line.strip() and not line.strip().startswith("[tokens")
    ]


def _cap(text: str) -> str:
    """Whole sentences only: further sentences stop at MAX_SPOKEN characters,
    but the first is never cut, unless it runs past MAX_SENTENCE (then at a word)."""
    text = " ".join(text.split())
    if len(text) <= MAX_SPOKEN:
        return text
    ends = [m.end() for m in _SENTENCE_END.finditer(text)]
    within = [e for e in ends if e <= MAX_SPOKEN]
    end = within[-1] if within else (ends[0] if ends else len(text))
    if end <= MAX_SENTENCE:
        return text[:end]
    head = text[: MAX_SENTENCE + 1]
    return head[: head.rfind(" ")].rstrip() if " " in head else head[:MAX_SENTENCE]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _fridge(first: str) -> str:
    if not first.startswith(_FRIDGE):
        return first
    items = [i for i in first[len(_FRIDGE):].rstrip(".").split(", ") if i]
    if len(items) == 1:
        return f"Your fridge has 1 thing: {items[0]}."
    named = items[:3]
    listed = ", ".join(named[:-1]) + f" and {named[-1]}"
    return f"Your fridge has {len(items)} things, starting with {listed}."


def _listing(lines: list[str], word: str) -> str:
    names = [m.group(1) for line in lines if (m := _NUMBERED.match(line))]
    if not names:
        return lines[0]
    first = re.split(r" \(| \[", names[0])[0].strip()
    return f"{_plural(len(names), word)}. The first is {first}."


def spoken_line(kind: str | None, reply: str) -> str:
    """One short line to say for a reply. kind is the router's command kind,
    or None for a Claude answer (Claude puts a spoken line first). '' means
    say nothing."""
    lines = _lines(reply)
    if not lines:
        return ""
    match kind:
        case "help":
            line = "The commands are on the screen."
        case "list":
            line = _fridge(lines[0])
        case "recipes":
            line = _listing(lines, "idea")
        case "book":
            line = _listing(lines, "recipe")
        case "recipe" if len(lines) > 1:  # a one-line reply is an error: say it
            line = f"Here's {_ID.sub('', lines[0])}. It's on the screen."
        case "timers":
            line = ", ".join(lines)
        case "alert":  # "⏰ Time's up: pasta" said again by 'repeat that'
            line = " ".join(alert_lines(lines[0].split(": ", 1)[-1]))
        case None if len(lines) > 1 and lines[-1].endswith("?"):
            # Claude's closing offer ("Want the full method?") must be heard,
            # or there's nothing to say "yes" to.
            return f"{_cap(lines[0])} {_cap(lines[-1])}"
        case _:
            line = lines[0]
    return _cap(line)


def alert_lines(finished: str) -> list[str]:
    """'pasta, timer 2' -> ['Pasta timer is done.', 'Timer 2 is done.']"""
    out = []
    for name in (n.strip() for n in finished.split(",")):
        if not name:
            continue
        said = name if name.lower().startswith("timer") else f"{name} timer"
        out.append(f"{said[0].upper()}{said[1:]} is done.")
    return out


class Engine(Protocol):
    def speak(self, text: str, stop: threading.Event) -> None:
        """Say text; return early once stop is set. May raise."""


class Speaker:
    """Says one line at a time on a background thread.

    A new reply cuts off the reply being spoken (it's stale now); timer alerts
    queue behind everything and are never dropped by a reply. A keypress
    (stop) hushes whatever is playing, but waiting alerts still play.
    pause() holds everything while the microphone is open, so the assistant
    never records its own voice."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._cond = threading.Condition()
        self._queue: deque[tuple[str, bool]] = deque()  # (text, is_alert)
        self._current: tuple[bool, threading.Event] | None = None  # (is_alert, stop)
        self._paused = self._closed = self._warned = False
        self._thread = threading.Thread(target=self._run, name="speaker", daemon=True)
        self._thread.start()

    def say(self, text: str) -> None:
        """A reply: replaces any reply being said or waiting."""
        if not text:
            return
        with self._cond:
            if self._current and not self._current[0]:
                self._current[1].set()
            self._drop_replies()
            self._queue.append((text, False))
            self._cond.notify_all()

    def alert(self, text: str) -> None:
        with self._cond:
            self._queue.append((text, True))
            self._cond.notify_all()

    def stop(self) -> None:
        """Hush now (a key was pressed). Waiting alerts still play."""
        with self._cond:
            self._stop_locked()

    def pause(self) -> None:
        """The mic is opening: hush, and hold everything until resume()."""
        with self._cond:
            self._stop_locked()
            self._paused = True

    def resume(self) -> None:
        with self._cond:
            self._paused = False
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._queue.clear()
            if self._current:
                self._current[1].set()
            self._cond.notify_all()
        self._thread.join(timeout=1)

    def wait_idle(self, timeout: float) -> bool:
        """True once nothing is playing or waiting (for tests)."""
        with self._cond:
            return self._cond.wait_for(lambda: not self._queue and self._current is None, timeout)

    def _stop_locked(self) -> None:
        if self._current:
            self._current[1].set()
        self._drop_replies()

    def _drop_replies(self) -> None:
        alerts = [item for item in self._queue if item[1]]
        self._queue.clear()
        self._queue.extend(alerts)

    def _run(self) -> None:
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._closed or (self._queue and not self._paused))
                if self._closed:
                    return
                text, is_alert = self._queue.popleft()
                stop = threading.Event()
                self._current = (is_alert, stop)
            try:
                self._engine.speak(text, stop)
            except Exception as error:
                if not self._warned:
                    self._warned = True
                    print(f"Speech isn't working ({error}), so replies stay on screen.", flush=True)
            finally:
                with self._cond:
                    self._current = None
                    self._cond.notify_all()


def _piper_download(name: str, folder: Path) -> None:
    from piper_tts.download_voices import download_voice

    download_voice(name, folder)


class PiperEngine:
    """Offline Piper voice, downloaded once into data/voices, played with sounddevice."""

    def __init__(
        self,
        voice_name: str,
        voices_dir: Path = VOICES_DIR,
        download: Callable[[str, Path], None] | None = None,
    ) -> None:
        self.voice_name = voice_name
        self.voices_dir = voices_dir
        self._download = download or _piper_download
        self._voice = None
        self._failed: str | None = None  # a failed download isn't retried every reply

    def speak(self, text: str, stop: threading.Event) -> None:
        voice = self._ready_voice()
        self._play(voice.synthesize(text), stop)

    def _ready_voice(self):
        if self._voice is not None:
            return self._voice
        if self._failed:
            raise RuntimeError(self._failed)
        model = self.voices_dir / f"{self.voice_name}.onnx"
        if not model.exists():
            print("Downloading the voice (one time)…", flush=True)
            try:
                self.voices_dir.mkdir(parents=True, exist_ok=True)
                self._download(self.voice_name, self.voices_dir)
            except Exception as error:
                self._failed = (
                    f"couldn't download the voice {self.voice_name}: {error}. To fetch it by hand: "
                    f"python -m piper_tts.download_voices {self.voice_name} --data-dir {self.voices_dir}"
                )
                raise RuntimeError(self._failed) from error
        self._voice = self._load(model)
        return self._voice

    @staticmethod
    def _load(model: Path):
        from piper_tts import PiperVoice

        return PiperVoice.load(str(model))

    @staticmethod
    def _play(chunks: Iterable, stop: threading.Event) -> None:
        import sounddevice as sd

        stream = None
        try:
            for chunk in chunks:
                if stop.is_set():
                    return
                if stream is None:
                    stream = sd.RawOutputStream(
                        samplerate=chunk.sample_rate, channels=chunk.sample_channels, dtype="int16"
                    )
                    stream.start()
                audio = chunk.audio_int16_bytes
                step = int(chunk.sample_rate * SLICE_S) * chunk.sample_width * chunk.sample_channels
                for start in range(0, len(audio), step):
                    if stop.is_set():
                        return
                    stream.write(audio[start : start + step])
        finally:
            if stream is not None:
                if stop.is_set():
                    stream.abort()  # drop what's buffered: stop means now
                else:
                    stream.stop()  # let the last slice finish playing
                stream.close()


def make_speaker(settings: Settings) -> Speaker | None:
    """None when speech is off (KITCHEN_SPEAK=off) or the voice packages
    aren't installed (started without --extra voice): stay quietly silent."""
    if settings.speak == "off":
        return None
    if any(importlib.util.find_spec(name) is None for name in ("piper_tts", "sounddevice")):
        return None
    return Speaker(PiperEngine(settings.voice_name))
