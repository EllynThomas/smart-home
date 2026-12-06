"""The terminal app: type commands or questions; timers alert while you're idle."""

import asyncio
import re
import sys

import anthropic
from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout

from kitchen.claude_chat import ClaudeChat
from kitchen.config import load_settings
from kitchen.mcp_link import KitchenLink
from kitchen.router import route
from kitchen.tell import NO_ITEMS, FridgeTeller
from kitchen.voice import voice_bindings

NO_KEY_MESSAGE = "No ANTHROPIC_API_KEY set — plain commands still work. Type 'help'."

HELP_TEXT = """\
Plain commands (free, no AI):
  add milk, eggs and bread     remove milk
  list / fridge                what's in my fridge
  timer 10 min pasta           set a timer for 5 minutes
  timers                       cancel pasta
  recipes / what can I make    recipe 2   (details for result 2)
  book  (your recipe book)     save 2     made 2     remove recipe 2
  staples                      add staple rice       remove staple rice
  new   (forget the chat)      help       quit / exit
Tell it what changed (uses Claude, a fraction of a chat):
  got chicken and peppers      used the milk / ran out of eggs
Ask Claude to add or change your own recipes.
Anything else is a question for Claude (shows a token count)."""

_RECIPE_ID = re.compile(r"\s*\[([\w:]+)\]\s*$")

# Numbered commands: the tool each one calls with the chosen recipe's id.
_RECIPE_TOOLS = {
    "recipe": "recipe_details",
    "save": "book_save",
    "made": "book_made",
    "delete_recipe": "book_delete",
}


class KitchenApp:
    def __init__(self, link, chat: ClaudeChat | None, teller: FridgeTeller | None = None) -> None:
        self.link = link
        self.chat = chat
        self.teller = teller
        self.last_results: list[str] = []
        self.quitting = False

    async def handle_safely(self, line: str) -> str:
        """handle(), but one failed command never ends the app. If the MCP
        server itself has died, the timer poller notices and exits."""
        try:
            return await self.handle(line)
        except Exception as error:
            return f"Sorry, that went wrong: {error}"

    async def handle(self, line: str) -> str:
        if not line.strip():
            return ""
        command = route(line)
        if command is None:
            if self.chat is None:
                return NO_KEY_MESSAGE
            answer, meter = await self.chat.ask(line)
            return f"{answer}\n{meter}"

        args = command.args
        match command.kind:
            case "add":
                return await self.link.call("pantry_add", {"items": args["items"]})
            case "remove":
                return await self.link.call("pantry_remove", {"item": args["item"]})
            case "list":
                return await self.link.call("pantry_list")
            case "tell":
                return await self._tell(args["text"])
            case "timer":
                timer_args = {"amount": float(args["amount"]), "unit": args["unit"]}
                if args["name"]:
                    timer_args["name"] = args["name"]
                return await self.link.call("timer_start", timer_args)
            case "timers":
                return await self.link.call("timer_list")
            case "cancel":
                return await self.link.call("timer_cancel", {"name": args["name"]})
            case "recipes":
                return await self._listing(
                    "recipes_from_pantry",
                    "Type 'recipe <number>' for the full recipe, 'save <number>' to keep one.",
                )
            case "book":
                return await self._listing("book_list", "Type 'recipe <number>' for the full recipe.")
            case "recipe" | "save" | "made" | "delete_recipe":
                return await self._numbered(_RECIPE_TOOLS[command.kind], args["n"])
            case "staples":
                return await self.link.call("staples_list")
            case "staple_add":
                return await self.link.call("staples_add", {"items": args["items"]})
            case "staple_remove":
                return await self.link.call("staples_remove", {"item": args["item"]})
            case "new":
                if self.chat:
                    self.chat.reset()
                return "Started a fresh conversation."
            case "help":
                return HELP_TEXT
            case "quit":
                self.quitting = True
                return "Bye!"
        return HELP_TEXT

    async def _tell(self, text: str) -> str:
        """'got chicken, used the milk': Claude reads the changes, we apply them."""
        if self.teller is None:
            return NO_KEY_MESSAGE
        fridge = await self.link.call("pantry_list")
        update, meter = await self.teller.parse(text, fridge)
        if isinstance(update, str):
            return update  # Claude couldn't help; the list is untouched
        replies = []
        if update.add:
            replies.append(await self.link.call("pantry_add", {"items": update.add}))
        for item in update.remove:
            replies.append(await self.link.call("pantry_remove", {"item": item}))
        return f"{' '.join(replies) or NO_ITEMS}\n{meter}"

    async def _listing(self, tool: str, footer: str) -> str:
        """Show a numbered list from a tool, remembering each line's id."""
        text = await self.link.call(tool)
        ids, shown = [], []
        for line in text.splitlines():
            if m := _RECIPE_ID.search(line):
                ids.append(m.group(1))
                line = line[: m.start()]  # the [id] is for code, not people
            shown.append(line)
        self.last_results = ids
        if ids:
            shown.append(footer)
        return "\n".join(shown)

    async def _numbered(self, tool: str, n: int) -> str:
        """Call a tool on line n of the last list."""
        if not self.last_results:
            return "No recipe list yet — type 'recipes' or 'book' first."
        if not 1 <= n <= len(self.last_results):
            return f"No recipe {n} — pick 1 to {len(self.last_results)}, or run 'recipes' again."
        return await self.link.call(tool, {"recipe_id": self.last_results[n - 1]})

    async def check_timers(self) -> str | None:
        finished = await self.link.call("timer_check_expired")
        return f"⏰ Time's up: {finished}" if finished else None


async def _input_loop(app: KitchenApp, bindings) -> None:
    session = PromptSession("kitchen> ", key_bindings=bindings)
    while not app.quitting:
        try:
            line = await session.prompt_async()
        except (EOFError, KeyboardInterrupt):  # Ctrl+D / Ctrl+C
            return
        reply = await app.handle_safely(line)
        if reply:
            print(reply)


async def _poll_timers(app: KitchenApp) -> None:
    while True:
        await asyncio.sleep(1)
        if alert := await app.check_timers():
            print(alert + "\a")  # \a rings the terminal bell


async def main() -> int:
    settings = load_settings()
    try:
        # The link is opened and closed here, in one task (MCP requires it).
        async with KitchenLink() as link:
            chat = teller = None
            if settings.api_key:
                client = anthropic.AsyncAnthropic(api_key=settings.api_key)
                tools = await link.claude_tools()
                chat = ClaudeChat(client, settings.model, tools, link.call, settings.history_turns)
                teller = FridgeTeller(client, settings.model, chat.meter)
            app = KitchenApp(link, chat, teller)
            print("Kitchen assistant ready. Type 'help' for commands.")
            if chat is None:
                print(NO_KEY_MESSAGE)
            with patch_stdout():  # lets alerts print above the prompt line
                ui = asyncio.create_task(
                    _input_loop(app, voice_bindings(settings.whisper_model, settings.voice_autosend))
                )
                poller = asyncio.create_task(_poll_timers(app))
                done, pending = await asyncio.wait({ui, poller}, return_when=asyncio.FIRST_COMPLETED)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if error := task.exception():
                        raise error
    except Exception as error:
        print(f"Kitchen tools stopped unexpectedly — exiting. ({type(error).__name__}: {error})")
        return 1
    return 0


def run() -> None:
    sys.exit(asyncio.run(main()))
