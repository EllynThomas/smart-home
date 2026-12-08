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
    out = spoken_line(None, "word " * 80)
    assert len(out) <= MAX_SPOKEN and out.endswith("word") and "  " not in out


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
