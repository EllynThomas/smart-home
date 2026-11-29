"""KitchenApp with a fake MCP link and a fake Claude chat."""

from kitchen.app import NO_KEY_MESSAGE, KitchenApp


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


RECIPES = "1. Chicken Curry (uses: chicken) [111]\n2. Fried Rice (uses: rice) [222]"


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
    assert link.calls[-1] == ("recipe_details", {"meal_id": "222"})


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
