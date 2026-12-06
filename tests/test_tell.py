"""FridgeTeller against a fake Claude client — no network, no API key, no cost."""

import copy
from types import SimpleNamespace as NS

import anthropic
import httpx2

from kitchen.claude_chat import TokenMeter
from kitchen.tell import FridgeTeller, FridgeUpdate


def text(t):
    return NS(type="text", text=t)


def reply(content, stop="end_turn", inp=80, out=10):
    usage = NS(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    return NS(content=content, stop_reason=stop, usage=usage)


class FakeClient:
    def __init__(self, replies):
        self._replies = list(replies)
        self.requests = []
        self.messages = self

    async def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return self._replies.pop(0)


class ExplodingClient(FakeClient):
    def __init__(self, error):
        super().__init__([])
        self.error = error

    async def create(self, **kwargs):
        raise self.error


async def test_parse_returns_update_and_meter():
    client = FakeClient([reply([text('{"add": ["chicken", "peppers"], "remove": []}')])])
    teller = FridgeTeller(client, "claude-haiku-5-5", TokenMeter())
    update, meter = await teller.parse("got chicken and two peppers", "On your fridge list: milk.")
    assert update == FridgeUpdate(add=["chicken", "peppers"], remove=[])
    assert meter.startswith("[tokens in")


async def test_request_shape():
    client = FakeClient([reply([text('{"add": [], "remove": ["milk"]}')])])
    await FridgeTeller(client, "m", TokenMeter()).parse("used the milk", "On your fridge list: semi-skimmed milk.")
    req = client.requests[0]
    assert req["output_config"]["effort"] == "low"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert set(req["output_config"]["format"]["schema"]["required"]) == {"add", "remove"}
    assert "tools" not in req and "tool_choice" not in req
    assert len(req["messages"]) == 1
    content = req["messages"][0]["content"]
    assert "semi-skimmed milk" in content and "used the milk" in content


async def test_refusal_and_bad_json_are_friendly():
    for r in (reply([], stop="refusal"), reply([text("not json")]), reply([text('{"add": "x"}')])):
        result, meter = await FridgeTeller(FakeClient([r]), "m", TokenMeter()).parse("got x", "")
        assert isinstance(result, str) and meter == ""


async def test_connection_error_is_friendly():
    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "http://x"))
    result, meter = await FridgeTeller(ExplodingClient(error), "m", TokenMeter()).parse("got x", "")
    assert "couldn't reach Claude" in result and meter == ""


async def test_other_errors_are_friendly():
    result, meter = await FridgeTeller(ExplodingClient(anthropic.AnthropicError("boom")), "m", TokenMeter()).parse("got x", "")
    assert "went wrong" in result and meter == ""
