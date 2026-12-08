"""KitchenApp with a fake MCP link and a fake Claude chat."""

from kitchen.app import NO_KEY_MESSAGE, KitchenApp
from kitchen.tell import NO_ITEMS, FridgeUpdate


class FakeLink:
    def __init__(self, replies=None):
        self.calls = []
        self.replies = replies or {}

    async def call(self, tool, args=None):
        self.calls.append((tool, args or {}))
        return self.replies.get(tool, f"ok:{tool}")


class FakeChat:
    def __init__(self):
        self.asked = []
        self.reset_called = False

    async def ask(self, text):
        self.asked.append(text)
        return "Boil it for 7 minutes.", "[tokens in 300 (cached 0) · out 20 · session 320]"

    def reset(self):
        self.reset_called = True


RECIPES = "1. Chicken Curry (uses: chicken) [meal:111]\n2. Fried Rice (uses: rice) [meal:222]"
MIXED = (
    "From your recipe book:\n"
    "1. Mum's lasagne [book:7]\n"
    "2. Colcannon (missing: cabbage) [book:3]\n"
    "New ideas:\n"
    "3. Mustard champ (uses: butter) [meal:52]"
)
BOOK = "1. Colcannon [book:3]\n2. Mum's lasagne [book:7]"


async def test_plain_command_skips_claude():
    link, chat = FakeLink(), FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("add milk")
    assert link.calls == [("pantry_add", {"items": ["milk"]})]
    assert chat.asked == []


async def test_question_goes_to_claude():
    link, chat = FakeLink(), FakeChat()
    app = KitchenApp(link, chat)
    out = await app.handle("how long to boil an egg")
    assert chat.asked == ["how long to boil an egg"]
    assert "Boil it" in out and "[tokens in 300" in out
    assert link.calls == []


async def test_no_api_key_message():
    app = KitchenApp(FakeLink(), None)
    assert await app.handle("how long to boil an egg") == NO_KEY_MESSAGE


async def test_recipe_number_flow():
    link = FakeLink({"recipes_from_pantry": RECIPES})
    app = KitchenApp(link, None)
    shown = await app.handle("recipes")
    assert "Fried Rice" in shown
    await app.handle("recipe 2")
    assert link.calls[-1] == ("recipe_details", {"recipe_id": "meal:222"})


async def test_recipe_number_out_of_range():
    link = FakeLink({"recipes_from_pantry": RECIPES})
    app = KitchenApp(link, None)
    before = await app.handle("recipe 1")
    assert "recipes" in before.lower()
    await app.handle("recipes")
    after = await app.handle("recipe 7")
    assert "No recipe 7" in after
    after_zero = await app.handle("recipe 0")
    assert "No recipe 0" in after_zero
    assert not any(tool == "recipe_details" for tool, _ in link.calls)


async def test_timer_command_maps_args():
    link = FakeLink()
    app = KitchenApp(link, None)
    await app.handle("timer 10 min pasta")
    assert link.calls == [("timer_start", {"amount": 10.0, "unit": "min", "name": "pasta"})]


async def test_timer_without_name_omits_it():
    link = FakeLink()
    app = KitchenApp(link, None)
    await app.handle("timer 90 sec")
    assert link.calls == [("timer_start", {"amount": 90.0, "unit": "sec"})]


async def test_simple_commands_map_to_tools():
    link = FakeLink()
    app = KitchenApp(link, None)
    for line in ["remove milk", "list", "timers", "cancel pasta"]:
        await app.handle(line)
    assert link.calls == [
        ("pantry_remove", {"item": "milk"}),
        ("pantry_list", {}),
        ("timer_list", {}),
        ("timer_cancel", {"name": "pasta"}),
    ]


async def test_new_resets_chat_and_help_is_local():
    link, chat = FakeLink(), FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("new")
    assert chat.reset_called
    assert "recipes" in await app.handle("help")
    assert link.calls == []


async def test_check_timers():
    link = FakeLink({"timer_check_expired": "pasta"})
    app = KitchenApp(link, None)
    assert await app.check_timers() == "⏰ Time's up: pasta"
    link.replies["timer_check_expired"] = ""
    assert await app.check_timers() is None


async def test_blank_line_does_nothing():
    link, chat = FakeLink(), FakeChat()
    app = KitchenApp(link, chat)
    assert await app.handle("   ") == ""
    assert chat.asked == [] and link.calls == []


class BrokenLink(FakeLink):
    async def call(self, tool, args=None):
        raise RuntimeError("tool hiccup")


async def test_one_failing_command_does_not_crash():
    # Final review I3: an unexpected error used to end the whole app.
    app = KitchenApp(BrokenLink(), None)
    out = await app.handle_safely("list")
    assert "went wrong" in out and "tool hiccup" in out


async def test_headers_kept_ids_hidden():
    app = KitchenApp(FakeLink({"recipes_from_pantry": MIXED}), None)
    shown = await app.handle("recipes")
    assert shown == (
        "From your recipe book:\n"
        "1. Mum's lasagne\n"
        "2. Colcannon (missing: cabbage)\n"
        "New ideas:\n"
        "3. Mustard champ (uses: butter)\n"
        "Type 'recipe <number>' for the full recipe, 'save <number>' to keep one."
    )


async def test_save_made_delete_use_numbers():
    link = FakeLink({"recipes_from_pantry": MIXED})
    app = KitchenApp(link, None)
    await app.handle("recipes")
    await app.handle("save 3")
    await app.handle("I made 1")
    await app.handle("remove recipe 2")
    await app.handle("recipe 1")
    assert link.calls[1:] == [
        ("book_save", {"recipe_id": "meal:52"}),
        ("book_made", {"recipe_id": "book:7"}),
        ("book_delete", {"recipe_id": "book:3"}),
        ("recipe_details", {"recipe_id": "book:7"}),
    ]


async def test_save_without_list():
    link = FakeLink()
    app = KitchenApp(link, None)
    for line in ("save 1", "made 1", "remove recipe 1", "recipe 1"):
        assert await app.handle(line) == "No recipe list yet — type 'recipes' or 'book' first."
    assert link.calls == []


async def test_save_out_of_range():
    link = FakeLink({"recipes_from_pantry": MIXED})
    app = KitchenApp(link, None)
    await app.handle("recipes")
    assert await app.handle("save 9") == "No recipe 9 — pick 1 to 3, or run 'recipes' again."
    assert len(link.calls) == 1


async def test_book_listing_sets_numbers():
    link = FakeLink({"book_list": BOOK})
    app = KitchenApp(link, None)
    shown = await app.handle("book")
    assert shown == "1. Colcannon\n2. Mum's lasagne\nType 'recipe <number>' for the full recipe."
    await app.handle("recipe 2")
    assert link.calls[-1] == ("recipe_details", {"recipe_id": "book:7"})


async def test_empty_book_passes_through():
    empty = "Your recipe book is empty — type 'save <number>' after 'recipes', or ask me to add your own."
    app = KitchenApp(FakeLink({"book_list": empty}), None)
    assert await app.handle("book") == empty


async def test_staple_commands_map_args():
    link = FakeLink()
    app = KitchenApp(link, None)
    await app.handle("staples")
    await app.handle("add staple rice and pasta")
    await app.handle("remove staple rice")
    assert link.calls == [
        ("staples_list", {}),
        ("staples_add", {"items": ["rice", "pasta"]}),
        ("staples_remove", {"item": "rice"}),
    ]


async def test_help_mentions_recipe_book():
    app = KitchenApp(FakeLink(), None)
    text = await app.handle("help")
    assert "save 2" in text and "add staple rice" in text and "your own recipes" in text


class FakeTeller:
    def __init__(self, result):
        self.result = result
        self.seen = []

    async def parse(self, text, fridge):
        self.seen.append((text, fridge))
        return self.result


async def test_tell_applies_adds_and_removes():
    link = FakeLink({"pantry_list": "On your fridge list: milk.", "pantry_add": "Added: chicken, peppers.",
                     "pantry_remove": "Removed milk."})
    teller = FakeTeller((FridgeUpdate(["chicken", "peppers"], ["milk"]), "[meter]"))
    out = await KitchenApp(link, FakeChat(), teller).handle("got chicken and peppers, used the milk")
    assert teller.seen == [("got chicken and peppers, used the milk", "On your fridge list: milk.")]
    assert link.calls == [("pantry_list", {}), ("pantry_add", {"items": ["chicken", "peppers"]}),
                          ("pantry_remove", {"item": "milk"})]
    assert out == "Added: chicken, peppers. Removed milk.\n[meter]"


async def test_tell_remove_missing_item_still_reports():
    link = FakeLink({"pantry_remove": "cheese isn't on your fridge list."})
    teller = FakeTeller((FridgeUpdate([], ["cheese"]), "[m]"))
    out = await KitchenApp(link, FakeChat(), teller).handle("ate the cheese")
    assert out == "cheese isn't on your fridge list.\n[m]"


async def test_tell_nothing_found():
    out = await KitchenApp(FakeLink(), FakeChat(), FakeTeller((FridgeUpdate([], []), "[m]"))).handle("got back from the shop")
    assert out == f"{NO_ITEMS}\n[m]"


async def test_tell_error_passes_through_without_changes():
    link = FakeLink()
    out = await KitchenApp(link, FakeChat(), FakeTeller(("I couldn't reach Claude.", ""))).handle("got eggs")
    assert out == "I couldn't reach Claude."
    assert [c[0] for c in link.calls] == ["pantry_list"]


async def test_tell_without_key():
    link = FakeLink()
    assert await KitchenApp(link, None).handle("got eggs") == NO_KEY_MESSAGE
    assert link.calls == []


async def test_help_mentions_tell():
    assert "got chicken and peppers" in await KitchenApp(FakeLink(), None).handle("help")


# -- spoken replies ------------------------------------------------------------

from kitchen.app import _timer_tick, should_speak  # noqa: E402


async def test_last_kind_tracks_the_command():
    app = KitchenApp(FakeLink(), FakeChat())
    await app.handle("list")
    assert app.last_kind == "list"
    await app.handle("how long to boil an egg")
    assert app.last_kind is None


def test_should_speak():
    assert should_speak("voice", True) is True
    assert should_speak("voice", False) is False
    assert should_speak("always", False) is True
    assert should_speak("off", True) is False


class AlertSpeaker:
    def __init__(self):
        self.alerts = []

    def alert(self, text):
        self.alerts.append(text)


async def test_timer_alert_goes_to_speaker(capsys):
    app = KitchenApp(FakeLink({"timer_check_expired": "pasta, timer 2"}), None)
    speaker = AlertSpeaker()
    await _timer_tick(app, speaker)
    out = capsys.readouterr().out
    assert "Time's up: pasta, timer 2" in out and "\a" in out
    assert speaker.alerts == ["Pasta timer is done.", "Timer 2 is done."]


async def test_timer_tick_without_speaker_or_alert(capsys):
    app = KitchenApp(FakeLink({"timer_check_expired": ""}), None)
    await _timer_tick(app, None)
    assert capsys.readouterr().out == ""
    app = KitchenApp(FakeLink({"timer_check_expired": "eggs"}), None)
    await _timer_tick(app, None)
    assert "eggs" in capsys.readouterr().out


# -- Claude hears about plain-command changes ----------------------------------

NOTE = "(Since your last reply, changed outside this chat: "


async def test_plain_change_is_told_to_claude_once():
    link, chat = FakeLink({"pantry_remove": "Removed eggs."}), FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("remove eggs")
    await app.handle("did you remove the eggs")
    assert chat.asked[-1] == f"{NOTE}Removed eggs.)\ndid you remove the eggs"
    await app.handle("and the milk")
    assert chat.asked[-1] == "and the milk"


async def test_several_changes_join_and_lookups_are_not_changes():
    link = FakeLink({"pantry_add": "Added: pasta.", "timer_start": "Started pasta for 10 min."})
    chat = FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("add pasta")
    await app.handle("list")
    await app.handle("timer 10 min pasta")
    await app.handle("what's for tea")
    assert chat.asked[-1] == f"{NOTE}Added: pasta.; Started pasta for 10 min.)\nwhat's for tea"


async def test_only_the_last_ten_changes_are_kept():
    link, chat = FakeLink({"pantry_add": "Added."}), FakeChat()
    app = KitchenApp(link, chat)
    for _ in range(12):
        await app.handle("add milk")
    await app.handle("what's for tea")
    assert chat.asked[-1].count("Added.") == 10


async def test_new_forgets_change_notes():
    link, chat = FakeLink({"pantry_remove": "Removed eggs."}), FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("remove eggs")
    await app.handle("new")
    await app.handle("what's for tea")
    assert chat.asked[-1] == "what's for tea"


# -- "repeat that" ---------------------------------------------------------------


async def test_repeat_gives_the_last_reply_again_as_it_was():
    link = FakeLink({"pantry_add": "Added: eggs."})
    app = KitchenApp(link, FakeChat())
    await app.handle("add eggs")
    assert await app.handle("what?") == "Added: eggs."
    assert app.last_kind == "add"  # spoken the same way as the first time
    assert await app.handle("repeat that") == "Added: eggs."  # repeating a repeat


async def test_repeat_after_claude_does_not_ask_claude():
    chat = FakeChat()
    app = KitchenApp(FakeLink(), chat)
    first = await app.handle("how long to boil an egg")
    assert await app.handle("pardon") == first
    assert app.last_kind is None and chat.asked == ["how long to boil an egg"]


async def test_repeat_with_nothing_said_yet():
    app = KitchenApp(FakeLink(), None)
    assert await app.handle("repeat") == "Nothing to repeat yet."


async def test_repeat_after_a_timer_alert_repeats_the_alert():
    app = KitchenApp(FakeLink({"pantry_add": "Added: eggs.", "timer_check_expired": "pasta"}), None)
    await app.handle("add eggs")
    await _timer_tick(app, None)
    assert await app.handle("what?") == "⏰ Time's up: pasta"
    assert app.last_kind == "alert"


async def test_repeat_does_not_count_as_a_change_for_claude():
    link, chat = FakeLink({"pantry_remove": "Removed eggs."}), FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("remove eggs")
    await app.handle("repeat")
    await app.handle("what's for tea")
    assert chat.asked[-1].count("Removed eggs.") == 1


# -- "tell me more" ----------------------------------------------------------------


async def test_more_after_a_plain_command_shows_claude_that_reply():
    chat = FakeChat()
    app = KitchenApp(FakeLink({"recipes_from_pantry": RECIPES}), chat)
    shown = await app.handle("recipes")
    await app.handle("tell me more about number 2")
    assert chat.asked[-1] == (
        f"(Your last reply came from a plain command, not this chat:\n{shown})\ntell me more about number 2"
    )
    assert app.last_kind is None  # Claude's answer: spoken as one


async def test_more_after_claude_just_asks_claude():
    chat = FakeChat()
    app = KitchenApp(FakeLink(), chat)
    await app.handle("how long to boil an egg")
    await app.handle("go on")
    assert chat.asked[-1] == "go on"


async def test_more_after_a_change_is_not_told_twice():
    link, chat = FakeLink({"pantry_remove": "Removed eggs."}), FakeChat()
    app = KitchenApp(link, chat)
    await app.handle("remove eggs")
    await app.handle("tell me more")
    assert chat.asked[-1].count("Removed eggs.") == 1


async def test_more_without_a_key():
    app = KitchenApp(FakeLink(), None)
    assert await app.handle("tell me more") == NO_KEY_MESSAGE
