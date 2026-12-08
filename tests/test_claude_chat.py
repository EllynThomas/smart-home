"""ClaudeChat against a fake Claude client — no network, no API key, no cost."""

import copy
from types import SimpleNamespace as NS

from kitchen.claude_chat import SYSTEM_PROMPT, ClaudeChat, TokenMeter, plain_text

TOOLS = [
    {"name": "pantry_list", "description": "Show the list.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "pantry_add", "description": "Add items.", "input_schema": {"type": "object", "properties": {}}},
]


def text(t):
    return NS(type="text", text=t)


def reply(content, stop="end_turn", inp=100, out=5):
    usage = NS(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    return NS(content=content, stop_reason=stop, usage=usage)


class FakeClient:
    """Mimics client.messages.create: returns scripted replies, records requests."""

    def __init__(self, replies):
        self._replies = list(replies)
        self.requests = []
        self.messages = self

    async def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return self._replies.pop(0)


class FakeTools:
    def __init__(self, result="eggs, milk"):
        self.calls = []
        self.result = result

    async def __call__(self, name, args):
        self.calls.append((name, args))
        return self.result


def make_chat(replies, **kw):
    client = FakeClient(replies)
    tools = FakeTools()
    chat = ClaudeChat(client, "claude-haiku-5-5", TOOLS, tools, **kw)
    return chat, client, tools


async def test_simple_answer_and_meter():
    chat, _, _ = make_chat([reply([text("Hi")], inp=100, out=5)])
    answer, meter = await chat.ask("hello")
    assert answer == "Hi"
    assert "in 100" in meter and "out 5" in meter


async def test_tool_loop_calls_mcp():
    chat, client, tools = make_chat([
        reply([NS(type="tool_use", id="t1", name="pantry_list", input={})], stop="tool_use", inp=100, out=10),
        reply([text("You have eggs")], inp=150, out=5),
    ])
    answer, meter = await chat.ask("what's in my fridge")
    assert tools.calls == [("pantry_list", {})]
    assert answer == "You have eggs"
    # The second request carries the tool result back to Claude.
    last = client.requests[1]["messages"][-1]
    assert last["content"][0] == {"type": "tool_result", "tool_use_id": "t1", "content": "eggs, milk"}
    assert "session 265" in meter


async def test_thinking_blocks_passed_back_unchanged():
    thinking = NS(type="thinking", thinking="", signature="sig123")
    tool_use = NS(type="tool_use", id="t1", name="pantry_list", input={})
    chat, client, _ = make_chat([
        reply([thinking, tool_use], stop="tool_use"),
        reply([text("Done")]),
    ])
    await chat.ask("check the fridge")
    assistant_turn = client.requests[1]["messages"][-2]
    assert assistant_turn["role"] == "assistant"
    assert assistant_turn["content"][0].signature == "sig123"


async def test_history_trimmed():
    chat, client, _ = make_chat([reply([text(f"a{i}")]) for i in range(3)], history_turns=2)
    for i in range(3):
        await chat.ask(f"q{i}")
    messages = client.requests[2]["messages"]
    assert len(messages) == 5  # 2 earlier exchanges + the new question
    assert messages[0] == {"role": "user", "content": "q0"}
    assert messages[-1] == {"role": "user", "content": "q2"}


async def test_history_trimmed_to_limit():
    chat, client, _ = make_chat([reply([text(f"a{i}")]) for i in range(4)], history_turns=2)
    for i in range(4):
        await chat.ask(f"q{i}")
    messages = client.requests[3]["messages"]
    assert messages[0] == {"role": "user", "content": "q1"}  # q0 dropped
    assert len(messages) == 5


async def test_request_uses_defaults():
    chat, client, _ = make_chat([reply([text("ok")])])
    await chat.ask("hi")
    req = client.requests[0]
    assert req["model"] == "claude-haiku-5-5"
    assert req["max_tokens"] == 1500
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert req["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in TOOLS[-1]  # caller's list not modified
    assert req["output_config"] == {"effort": "low"}


async def test_reset_clears_history():
    chat, client, _ = make_chat([reply([text("a")]), reply([text("b")])])
    await chat.ask("first")
    chat.reset()
    await chat.ask("second")
    assert client.requests[1]["messages"] == [{"role": "user", "content": "second"}]


async def test_cut_off_answer_gives_friendly_message():
    thinking = NS(type="thinking", thinking="", signature="s")
    chat, _, _ = make_chat([reply([thinking], stop="max_tokens")])
    answer, _ = await chat.ask("explain bread")
    assert "ran out of room" in answer


async def test_refusal_gives_friendly_message():
    chat, _, _ = make_chat([reply([], stop="refusal")])
    answer, _ = await chat.ask("something")
    assert "can't help" in answer


def test_meter_counts_cache_and_missing_fields():
    meter = TokenMeter()
    line = meter.record(NS(input_tokens=50, output_tokens=10, cache_read_input_tokens=200, cache_creation_input_tokens=None))
    assert line == "[tokens in 250 (cached 200) · out 10 · session 260]"
    line = meter.record(NS(input_tokens=10, output_tokens=5))
    assert line.endswith("session 275]")


async def test_zero_history_turns_remembers_nothing():
    chat, client, _ = make_chat([reply([text("a")]), reply([text("b")])], history_turns=0)
    await chat.ask("first")
    await chat.ask("second")
    assert client.requests[1]["messages"] == [{"role": "user", "content": "second"}]


async def test_other_anthropic_errors_give_friendly_message():
    import anthropic

    class ExplodingClient(FakeClient):
        async def create(self, **kwargs):
            raise anthropic.AnthropicError("unexpected response")

    chat = ClaudeChat(ExplodingClient([]), "claude-haiku-5-5", TOOLS, FakeTools())
    answer, meter = await chat.ask("hi")
    assert "went wrong" in answer and meter == ""


def test_system_prompt_mentions_recipe_book():
    assert "book_add" in SYSTEM_PROMPT and "book_update" in SYSTEM_PROMPT
    assert "book_find" in SYSTEM_PROMPT


def test_plain_text_strips_bold_and_headings():
    assert plain_text("## Pancakes\n**Mix** the flour\n- eggs") == "Pancakes\nMix the flour\n- eggs"


def test_plain_text_leaves_other_marks():
    assert plain_text("Call __init__ at gas mark #4") == "Call __init__ at gas mark #4"


async def test_answer_is_plain_text():
    chat, _, _ = make_chat([reply([text("# Tip\n**Salt** the water")])])
    answer, _ = await chat.ask("tip?")
    assert answer == "Tip\nSalt the water"


def test_system_prompt_asks_for_plain_text():
    assert "plain text" in SYSTEM_PROMPT and "markdown" in SYSTEM_PROMPT


def test_system_prompt_asks_for_a_spoken_first_line():
    assert "read aloud" in SYSTEM_PROMPT and "own line" in SYSTEM_PROMPT


def test_plain_text_keeps_maths_and_kwargs():
    assert plain_text("2**10 = 1024, def f(**kwargs)") == "2**10 = 1024, def f(**kwargs)"


def test_system_prompt_offers_long_details_instead_of_sending_them():
    assert "Want the full list?" in SYSTEM_PROMPT
    assert "only if the owner says yes" in SYSTEM_PROMPT
    assert "at most 3 short sentences" not in SYSTEM_PROMPT


def test_system_prompt_says_lists_change_between_messages():
    assert "change between messages" in SYSTEM_PROMPT
