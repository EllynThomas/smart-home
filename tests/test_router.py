"""The router must never steal a question meant for Claude.

Later the input will come from speech-to-text, which often has no
punctuation, so routing must not depend on '?' or other punctuation.
"""

import pytest

from kitchen.router import Command, route

MATCHES = [
    ("add milk, eggs and bread", Command("add", {"items": ["milk", "eggs", "bread"]})),
    ("Add milk eggs and bread.", Command("add", {"items": ["milk eggs", "bread"]})),
    ("add some flour", Command("add", {"items": ["flour"]})),
    ("remove milk", Command("remove", {"item": "milk"})),
    ("used the eggs", Command("tell", {"text": "used the eggs"})),
    ("used the milk", Command("tell", {"text": "used the milk"})),
    ("got chicken and two peppers", Command("tell", {"text": "got chicken and two peppers"})),
    ("I just bought milk, eggs.", Command("tell", {"text": "I just bought milk, eggs."})),
    ("we've run out of bread", Command("tell", {"text": "we've run out of bread"})),
    ("used up the last of the milk", Command("tell", {"text": "used up the last of the milk"})),
    ("Picked up some chicken from the shop", Command("tell", {"text": "Picked up some chicken from the shop"})),
    ("ate the yoghurt", Command("tell", {"text": "ate the yoghurt"})),
    ("threw out the old spinach", Command("tell", {"text": "threw out the old spinach"})),
    ("out of eggs", Command("tell", {"text": "out of eggs"})),
    ("list", Command("list", {})),
    ("fridge", Command("list", {})),
    ("what's in my fridge?", Command("list", {})),
    ("whats in my fridge", Command("list", {})),
    ("timer 10 min pasta", Command("timer", {"amount": "10", "unit": "min", "name": "pasta"})),
    ("set a 5 minute timer for rice", Command("timer", {"amount": "5", "unit": "minute", "name": "rice"})),
    ("set a timer for 10 minutes", Command("timer", {"amount": "10", "unit": "minutes", "name": None})),
    ("timer 90 sec", Command("timer", {"amount": "90", "unit": "sec", "name": None})),
    ("timer 1.5 min", Command("timer", {"amount": "1.5", "unit": "min", "name": None})),
    ("timers", Command("timers", {})),
    ("cancel pasta", Command("cancel", {"name": "pasta"})),
    ("cancel the pasta timer", Command("cancel", {"name": "pasta"})),
    ("cancel timer 1", Command("cancel", {"name": "timer 1"})),
    ("recipes", Command("recipes", {})),
    ("what can I make?", Command("recipes", {})),
    ("what can I make", Command("recipes", {})),
    ("recipe 2", Command("recipe", {"n": 2})),
    ("new", Command("new", {})),
    ("help", Command("help", {})),
    ("quit", Command("quit", {})),
    ("exit", Command("quit", {})),
    ("book", Command("book", {})),
    ("recipe book", Command("book", {})),
    ("my recipes", Command("book", {})),
    ("save 3", Command("save", {"n": 3})),
    ("save recipe 3", Command("save", {"n": 3})),
    ("made 2", Command("made", {"n": 2})),
    ("I made 2", Command("made", {"n": 2})),
    ("I made number 2.", Command("made", {"n": 2})),
    ("delete recipe 4", Command("delete_recipe", {"n": 4})),
    ("remove recipe 4", Command("delete_recipe", {"n": 4})),
    ("staples", Command("staples", {})),
    ("add staple rice", Command("staple_add", {"items": ["rice"]})),
    ("add staples rice and pasta", Command("staple_add", {"items": ["rice", "pasta"]})),
    ("remove staple soy sauce", Command("staple_remove", {"item": "soy sauce"})),
    ("made1", Command("made", {"n": 1})),
    ("save2", Command("save", {"n": 2})),
    ("recipe3", Command("recipe", {"n": 3})),
]

GOES_TO_CLAUDE = [
    "add salt to soup, is that ok?",
    "add salt to soup is that ok",
    "add a pinch of salt to the soup",
    "what can I make with tofu?",
    "what can I make with tofu",
    "how long do I boil an egg",
    "remove the skin from salmon how?",
    "remove the skin from salmon how",
    "cancel my order how do I do that",
    "timer",
    "list the planets",
    "save me some time",
    "i made a cake what now",
    "remove recipe from my book how",
    "add staple foods to my diet",
    "remove recipe lasagne",
    "remove the lasagne recipe",
    "add lasagne recipe",
    "add recipe for lasagne",
    "add staples",
    "used up the staples",
    "used the milk?",
    "got any ideas for dinner",
    "what is baking soda used for",
    "out of curiosity how do ovens work",
    "finished",
    "got",
    # contractions lose their apostrophe in routing ("what's" -> "whats")
    "bought chicken, what's for dinner",
    "out of interest what's a good dinner",
    # a request alongside the update goes to chat, which can do both
    "got chicken set a timer for 10 minutes",
    "used the milk and set a timer",
    "got milk and eggs and i want pancakes",
    "i got home late so make me something quick",
    # idioms that aren't fridge updates
    "used to make bread every week",
    "i used to bake a lot",
    "im out of ideas for dinner",
    "threw out my back",
    "got 10 minutes to cook something",
    "",
    "   ",
]


@pytest.mark.parametrize("line, expected", MATCHES)
def test_commands_match(line, expected):
    assert route(line) == expected


@pytest.mark.parametrize("line", GOES_TO_CLAUDE)
def test_questions_go_to_claude(line):
    assert route(line) is None


def test_timer_name_drops_article_so_cancel_matches():
    # Final review I1: "the pasta" timer couldn't be cancelled with "cancel the pasta".
    assert route("timer 5 min for the pasta").args["name"] == "pasta"
    assert route("set a timer for 10 minutes for the rice").args["name"] == "rice"
    assert route("cancel the pasta").args["name"] == "pasta"


def test_repeat_phrases():
    for line in ["repeat", "Repeat that.", "say that again", "What did you say?", "pardon",
                 "Pardon?", "come again", "sorry?", "What?", "what", "can you repeat that",
                 "repeat that please"]:
        command = route(line)
        assert command is not None and command.kind == "repeat", line


def test_what_questions_still_go_to_claude():
    assert route("what can I cook with eggs") is None
    assert route("sorry, how long for pasta") is None


def test_tell_me_more_phrases():
    for line in ["Tell me more.", "tell me more", "go on", "more details", "more info",
                 "expand on that", "explain that", "tell me more about number 2",
                 "Tell me more about the curry?"]:
        command = route(line)
        assert command is not None and command.kind == "more", line
        assert command.args["text"] == line.strip()


def test_more_is_not_stolen_from_other_lines():
    assert route("what else can I make") is None
    assert route("explain how to poach an egg") is None
