"""Questions the router doesn't recognise go to Claude, with the kitchen MCP
tools offered so Claude can read the fridge list, start timers, etc."""

import re
from collections.abc import Awaitable, Callable

import anthropic

SYSTEM_PROMPT = (
    "You are a friendly kitchen assistant. Any topic is welcome, but you mostly "
    "help with cooking. "
    "Answer with one short sentence (under about 20 words), on its own line, that "
    "makes sense read aloud by itself: replies are spoken. When the full answer "
    "would be long (a full recipe, a list of recipes or items, step-by-step "
    "instructions), don't include it: end with a short offer such as "
    "'Want the full list?' and give the details only if the owner says yes, "
    "still starting with a short spoken sentence on its own line. "
    "Use your tools for the fridge list, kitchen timers and recipe ideas. "
    "The fridge list, timers and recipe book can change between messages, so "
    "check them with your tools instead of relying on earlier messages. "
    "The owner has a recipe book. To save their own recipe, split each "
    "ingredient into name and amount and call book_add. When the owner names "
    "a book recipe, look it up with book_find. To change one, read it with "
    "book_find, then call book_update. "
    "Replies show in a plain terminal: use plain text, no markdown."
)

MAX_TOOL_ROUNDS = 5
_CACHE = {"type": "ephemeral"}


def plain_text(text: str) -> str:
    """Safety net for the odd markdown slip: drop **bold** marks and leading
    # heading marks. Only paired bold around text is touched, so 2**10 and
    # **kwargs survive; '__' is left alone so __init__ survives."""
    text = re.sub(r"(?<![\w*])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![\w*])", r"\1", text)
    return re.sub(r"^#+\s*", "", text, flags=re.MULTILINE)


class TokenMeter:
    """Running count of tokens used this session."""

    def __init__(self) -> None:
        self.session_total = 0

    def record(self, usage) -> str:
        fresh = getattr(usage, "input_tokens", 0) or 0
        cached = getattr(usage, "cache_read_input_tokens", 0) or 0
        written = getattr(usage, "cache_creation_input_tokens", 0) or 0
        out = getattr(usage, "output_tokens", 0) or 0
        total_in = fresh + cached + written
        self.session_total += total_in + out
        return f"[tokens in {total_in} (cached {cached}) · out {out} · session {self.session_total}]"


class _Usage:
    """Adds up usage across the several requests one question can take."""

    def __init__(self) -> None:
        self.input_tokens = self.output_tokens = 0
        self.cache_read_input_tokens = self.cache_creation_input_tokens = 0

    def add(self, usage) -> None:
        for field in vars(self):
            setattr(self, field, getattr(self, field) + (getattr(usage, field, 0) or 0))


class ClaudeChat:
    def __init__(
        self,
        client,
        model: str,
        tools: list[dict],
        call_tool: Callable[[str, dict], Awaitable[str]],
        history_turns: int = 3,
        max_tokens: int = 1500,  # room for a whole recipe sent to book_add
    ) -> None:
        self.client = client
        self.model = model
        # Copy so we don't change the caller's list. Marking the LAST tool
        # caches everything before it too (tools come first in the prompt).
        self.tools = [dict(t) for t in tools]
        if self.tools:
            self.tools[-1]["cache_control"] = _CACHE
        self.call_tool = call_tool
        self.history_turns = history_turns
        self.max_tokens = max_tokens
        self.meter = TokenMeter()
        self.history: list[dict] = []

    def reset(self) -> None:
        self.history = []

    async def ask(self, text: str) -> tuple[str, str]:
        messages = self.history + [{"role": "user", "content": text}]
        usage = _Usage()
        answer = None
        try:
            for _ in range(MAX_TOOL_ROUNDS + 1):
                # Note: prompt caching only kicks in above the model's minimum
                # cacheable length, so "cached 0" is expected while our system
                # prompt + tools are small.
                response = await self.client.messages.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    # Haiku 5.5 thinks by default and thinking counts toward
                    # max_tokens; low effort keeps short chat answers cheap.
                    output_config={"effort": "low"},
                    system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": _CACHE}],
                    tools=self.tools,
                    messages=messages,
                )
                usage.add(response.usage)
                if response.stop_reason != "tool_use":
                    answer = self._final_text(response)
                    break
                # Send the assistant turn back unchanged (thinking blocks
                # included), then one user turn with every tool result.
                messages = messages + [
                    {"role": "assistant", "content": response.content},
                    {"role": "user", "content": await self._run_tools(response.content)},
                ]
            else:
                answer = "That took too many steps — try asking a simpler way."
        except anthropic.APIConnectionError:
            return "I couldn't reach Claude — check the internet connection.", ""
        except anthropic.APIStatusError as e:
            return f"Claude returned an error ({e.status_code}). Try again in a moment.", ""
        except anthropic.AnthropicError as e:
            return f"Something went wrong talking to Claude ({e}).", ""

        # Only the question and final answer are remembered; tool chatter is dropped.
        keep = 2 * max(self.history_turns, 0)  # careful: list[-0:] keeps everything
        self.history = (self.history + [
            {"role": "user", "content": text},
            {"role": "assistant", "content": answer},
        ])[-keep:] if keep else []
        return answer, self.meter.record(usage)

    async def _run_tools(self, content) -> list[dict]:
        results = []
        for block in content:
            if block.type == "tool_use":
                output = await self.call_tool(block.name, block.input)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
        return results

    @staticmethod
    def _final_text(response) -> str:
        if response.stop_reason == "refusal":
            return "Sorry, I can't help with that one."
        answer = plain_text("".join(b.text for b in response.content if b.type == "text")).strip()
        if answer:
            return answer
        if response.stop_reason == "max_tokens":
            return "I ran out of room before answering — try asking for a shorter answer."
        return "I don't have an answer for that."
