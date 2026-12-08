"""Spoken replies: one short line per reply, timer alerts, and the Speaker."""

from kitchen.speech import MAX_SPOKEN, alert_lines, spoken_line

METER = "[tokens in 900 (cached 0) · out 40 · session 940]"


def test_claude_answer_speaks_first_line_only():
    reply = f"Yes, about 20 minutes.\nPreheat to 200C first.\n{METER}"
    assert spoken_line(None, reply) == "Yes, about 20 minutes."


def test_token_line_alone_says_nothing():
    assert spoken_line(None, METER) == ""
    assert spoken_line(None, "") == ""


def test_long_line_cut_at_sentence_then_word():
    one = "Short start. " + "word " * 80
    assert spoken_line(None, one) == "Short start."
    out = spoken_line(None, "word " * 100)  # no sentence end at all: safety cut
    assert len(out) <= 400 and out.endswith("word") and "  " not in out


def test_one_long_sentence_is_spoken_whole():
    sentence = ("Here's what you can make now: Runner Bean Mash, Beef Sunday Roast, Cream Cheese Tart, "
                "Kaspressknodel (Cheese Dumplings), and Chicken Alfredo Primavera, plus Cheese Toast "
                "from your book if you pick up bread and cheddar.")
    assert len(sentence) > MAX_SPOKEN
    assert spoken_line(None, sentence + " Second sentence.") == sentence


def test_tell_reply_drops_meter():
    assert spoken_line("tell", f"Added chicken.\n{METER}") == "Added chicken."


def test_fridge_list_counts_and_names_first_three():
    reply = "On your fridge list: milk, eggs, peppers, cheese, ham."
    assert spoken_line("list", reply) == "Your fridge has 5 things, starting with milk, eggs and peppers."
    assert spoken_line("list", "On your fridge list: milk.") == "Your fridge has 1 thing: milk."
    assert spoken_line("list", "Your fridge list is empty.") == "Your fridge list is empty."


def test_recipe_listing_counts_and_names_first():
    reply = "1. Chicken Curry (uses: chicken) \n2. Omelette\n3. Soup\nType 'recipe <number>' for the full recipe."
    assert spoken_line("recipes", reply) == "3 ideas. The first is Chicken Curry."
    book = "1. Pancakes\nType 'recipe <number>' for the full recipe."
    assert spoken_line("book", book) == "1 recipe. The first is Pancakes."
    assert spoken_line("recipes", "Nothing found with what's in your fridge.") == (
        "Nothing found with what's in your fridge."
    )


def test_recipe_details_and_help_point_to_screen():
    assert spoken_line("recipe", "Chicken Curry [book:3]\nIngredients: ...") == "Here's Chicken Curry. It's on the screen."
    assert spoken_line("help", "Plain commands ...") == "The commands are on the screen."


def test_timers_list_joined():
    assert spoken_line("timers", "pasta: 4 min left\neggs: 30 s left") == "pasta: 4 min left, eggs: 30 s left"


def test_alert_lines():
    assert alert_lines("pasta, timer 2") == ["Pasta timer is done.", "Timer 2 is done."]
    assert alert_lines("") == []


# --- Speaker -----------------------------------------------------------------

import threading  # noqa: E402
import time  # noqa: E402

from kitchen.speech import Speaker  # noqa: E402


class FakeEngine:
    """Records what was said. Lines in `long` keep talking until stopped."""

    def __init__(self, long=(), fail=()):
        self.said, self.stopped = [], []
        self.long, self.fail = set(long), set(fail)
        self.started = {}

    def speak(self, text, stop):
        self.started.setdefault(text, threading.Event()).set()
        if text in self.fail:
            raise RuntimeError("no audio device")
        if text in self.long:
            stop.wait(5)
        if stop.is_set():
            self.stopped.append(text)
        else:
            self.said.append(text)

    def wait_started(self, text):
        self.started.setdefault(text, threading.Event())
        assert self.started[text].wait(2), f"{text!r} never started"


def make(**kw):
    engine = FakeEngine(**kw)
    speaker = Speaker(engine)
    return engine, speaker


def test_say_plays_in_order():
    engine, speaker = make()
    speaker.say("a")
    assert speaker.wait_idle(2)
    assert engine.said == ["a"]
    speaker.close()


def test_empty_line_says_nothing():
    engine, speaker = make()
    speaker.say("")
    assert speaker.wait_idle(2) and engine.said == [] and engine.started == {}
    speaker.close()


def test_new_reply_interrupts_old_reply():
    engine, speaker = make(long={"long"})
    speaker.say("long")
    engine.wait_started("long")
    speaker.say("next")
    assert speaker.wait_idle(2)
    assert engine.stopped == ["long"] and engine.said == ["next"]
    speaker.close()


def test_reply_does_not_cut_alert():
    engine, speaker = make(long={"Pasta timer is done."})
    speaker.alert("Pasta timer is done.")
    engine.wait_started("Pasta timer is done.")
    speaker.say("hi")
    time.sleep(0.1)
    assert engine.stopped == [] and engine.said == []  # the alert is still talking
    speaker.close()


def test_alert_waits_for_current_reply():
    engine, speaker = make()
    speaker.say("a")
    speaker.alert("b")
    assert speaker.wait_idle(2)
    assert engine.said == ["a", "b"]
    speaker.close()


def test_pause_holds_alerts_until_resume():
    engine, speaker = make()
    speaker.pause()
    speaker.alert("x")
    assert not speaker.wait_idle(0.2)  # held, not played
    assert engine.said == []
    speaker.resume()
    assert speaker.wait_idle(2)
    assert engine.said == ["x"]
    speaker.close()


def test_pause_interrupts_current_line():
    engine, speaker = make(long={"long"})
    speaker.say("long")
    engine.wait_started("long")
    speaker.pause()
    time.sleep(0.1)
    assert engine.stopped == ["long"]
    speaker.close()


def test_stop_keeps_queued_alerts_drops_replies():
    engine, speaker = make(long={"long"})
    speaker.say("long")
    engine.wait_started("long")
    speaker.alert("alarm")
    speaker.stop()
    assert speaker.wait_idle(2)
    assert engine.stopped == ["long"] and engine.said == ["alarm"]
    speaker.close()


def test_engine_error_prints_once_and_carries_on(capsys):
    engine, speaker = make(fail={"bad1", "bad2"})
    speaker.say("bad1")
    assert speaker.wait_idle(2)
    speaker.say("bad2")
    assert speaker.wait_idle(2)
    speaker.say("good")
    assert speaker.wait_idle(2)
    out = capsys.readouterr().out
    assert out.count("Speech isn't working") == 1 and "no audio device" in out
    assert engine.said == ["good"]
    speaker.close()


def test_close_returns_promptly_while_speaking():
    engine, speaker = make(long={"long"})
    speaker.say("long")
    speaker.alert("queued")
    engine.wait_started("long")
    began = time.monotonic()
    speaker.close()
    assert time.monotonic() - began < 1
    assert "queued" not in engine.said


# --- Piper engine --------------------------------------------------------------

import pytest  # noqa: E402

from kitchen.config import Settings  # noqa: E402
from kitchen.speech import PiperEngine, make_speaker  # noqa: E402


class FakeVoice:
    def __init__(self):
        self.texts = []

    def synthesize(self, text):
        self.texts.append(text)
        yield "chunk"


def fake_engine(tmp_path, monkeypatch, download):
    engine = PiperEngine("en_GB-alba-medium", tmp_path / "voices", download=download)
    voice = FakeVoice()
    played = []
    monkeypatch.setattr(engine, "_load", lambda path: voice)
    monkeypatch.setattr(engine, "_play", lambda chunks, stop: played.extend(chunks))
    return engine, voice, played


def test_missing_voice_downloads_once(tmp_path, monkeypatch, capsys):
    calls = []

    def download(name, folder):
        calls.append((name, folder))
        (folder / f"{name}.onnx").write_bytes(b"model")

    engine, voice, played = fake_engine(tmp_path, monkeypatch, download)
    engine.speak("Pasta timer is done.", threading.Event())
    engine.speak("Again.", threading.Event())
    assert calls == [("en_GB-alba-medium", tmp_path / "voices")]
    assert "Downloading the voice (one time)" in capsys.readouterr().out
    assert voice.texts == ["Pasta timer is done.", "Again."] and played == ["chunk", "chunk"]


def test_present_voice_is_not_downloaded(tmp_path, monkeypatch):
    (tmp_path / "voices").mkdir()
    (tmp_path / "voices" / "en_GB-alba-medium.onnx").write_bytes(b"model")
    engine, voice, _ = fake_engine(tmp_path, monkeypatch, download=lambda *a: pytest.fail("downloaded"))
    engine.speak("hi", threading.Event())
    assert voice.texts == ["hi"]


def test_download_failure_raises_clear_error_and_does_not_retry(tmp_path, monkeypatch):
    calls = []

    def download(name, folder):
        calls.append(name)
        raise OSError("no internet")

    engine, _, _ = fake_engine(tmp_path, monkeypatch, download)
    for _ in range(2):
        with pytest.raises(RuntimeError) as error:
            engine.speak("hi", threading.Event())
        assert "python -m piper_tts.download_voices en_GB-alba-medium --data-dir" in str(error.value)
    assert calls == ["en_GB-alba-medium"]


def test_make_speaker_off_is_none():
    settings = Settings(api_key=None, model="m", db_path=None, history_turns=1, speak="off")
    assert make_speaker(settings) is None


def test_make_speaker_voice_gives_a_speaker():
    settings = Settings(api_key=None, model="m", db_path=None, history_turns=1, speak="voice")
    speaker = make_speaker(settings)
    assert isinstance(speaker, Speaker)
    speaker.close()


# -- final review fixes ---------------------------------------------------------


def test_recipe_error_is_spoken_plainly():
    msg = "No recipe list yet — type 'recipes' or 'book' first."
    assert spoken_line("recipe", msg) == msg
    assert spoken_line("recipe", "Sorry, that went wrong: boom") == "Sorry, that went wrong: boom"


def test_make_speaker_without_voice_packages_is_none(monkeypatch):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None if name == "piper_tts" else real(name))
    settings = Settings(api_key=None, model="m", db_path=None, history_turns=1, speak="voice")
    assert make_speaker(settings) is None


def test_claude_offer_on_its_last_line_is_spoken_too():
    reply = (
        "Beef Sunday Roast is a British roast dinner: beef, potatoes, broccoli, carrots and "
        "homemade Yorkshire puddings.\n\nWant the full method?\n" + METER
    )
    assert spoken_line(None, reply) == (
        "Beef Sunday Roast is a British roast dinner: beef, potatoes, broccoli, carrots and "
        "homemade Yorkshire puddings. Want the full method?"
    )


def test_only_a_closing_question_is_added():
    assert spoken_line(None, "Yes, about 20 minutes.\nPreheat to 200C first.") == "Yes, about 20 minutes."
    assert spoken_line("list", "On your fridge list: milk.\nAnything else?") == "Your fridge has 1 thing: milk."


def test_alert_reply_is_spoken_as_alert_lines():
    assert spoken_line("alert", "⏰ Time's up: pasta, timer 2") == "Pasta timer is done. Timer 2 is done."
