"""'Got chicken and two peppers' -> {add: [chicken, peppers], remove: []}.

One small Claude request with no chat history and a fixed answer shape
(structured output), so a fridge update costs a fraction of a chat turn.
The app applies the result with the normal fridge-list tools.
"""

import json
from dataclasses import dataclass

import anthropic

from kitchen.claude_chat import TokenMeter

NO_ITEMS = "I didn't catch any items — try 'add chicken' or 'remove milk'."
_UNCLEAR = "I couldn't make sense of that — try 'add chicken' or 'remove milk'."

TELL_PROMPT = (
    "Turn the owner's message into fridge list changes. Use plain item names: "
    "drop amounts and filler ('two peppers' -> 'peppers', 'a bag of rice' -> "
    "'rice'), keep describing words ('chicken thighs'). For removals, use the "
    "name as it appears on the fridge list when one matches. If nothing "
    "changed, return empty lists."
)

_SCHEMA = {
    "type": "object",
    "properties": {
        "add": {"type": "array", "items": {"type": "string"}},
        "remove": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["add", "remove"],
    "additionalProperties": False,
}


@dataclass
class FridgeUpdate:
    add: list[str]
    remove: list[str]


class FridgeTeller:
    def __init__(self, client, model: str, meter: TokenMeter, max_tokens: int = 1024) -> None:
        self.client = client
        self.model = model
        self.meter = meter  # shared with the chat, so the session total covers both
        self.max_tokens = max_tokens

    async def parse(self, text: str, fridge: str) -> tuple[FridgeUpdate | str, str]:
        """The changes, or a friendly reply (str) if Claude couldn't help.
        The second value is the token meter line ("" when nothing came back)."""
        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": _SCHEMA}},
                system=TELL_PROMPT,
                messages=[{"role": "user", "content": f"{fridge}\n\nMessage: {text}"}],
            )
        except anthropic.APIConnectionError:
            return "I couldn't reach Claude — check the internet connection.", ""
        except anthropic.APIStatusError as e:
            return f"Claude returned an error ({e.status_code}). Try again in a moment.", ""
        except anthropic.AnthropicError as e:
            return f"Something went wrong talking to Claude ({e}).", ""

        if response.stop_reason == "refusal":
            return "Sorry, I can't help with that one.", ""
        update = _read(response)
        if update is None:
            return _UNCLEAR, ""
        return update, self.meter.record(response.usage)


def _read(response) -> FridgeUpdate | None:
    raw = "".join(b.text for b in response.content if b.type == "text")
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    lists = [data.get(key) if isinstance(data, dict) else None for key in ("add", "remove")]
    if not all(isinstance(v, list) and all(isinstance(i, str) for i in v) for v in lists):
        return None
    return FridgeUpdate(add=lists[0], remove=lists[1])
