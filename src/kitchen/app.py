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
from kitchen.speech import alert_lines, make_speaker, spoken_line
from kitchen.tell import NO_ITEMS, FridgeTeller
from kitchen.voice import VoiceState, voice_bindings

NO_KEY_MESSAGE = "No ANTHROPIC_API_KEY set — plain commands still work. Type 'help'."
NOTHING_TO_REPEAT = "Nothing to repeat yet."

HELP_TEXT = """\
Plain commands (free, no AI):
  add milk, eggs and bread     remove milk
  list / fridge                what's in my fridge
  timer 10 min pasta           set a timer for 5 minutes
  timers                       cancel pasta
  recipes / what can I make    recipe 2   (details for result 2)
  book  (your recipe book)     save 2     made 2     remove recipe 2
  staples                      add staple rice       remove staple rice
  repeat / what?  (say the last reply again)
  tell me more (about 2) / go on   (Claude expands the last reply)
  new   (forget the chat)      help       quit / exit
Tell it what changed (uses Claude, a fraction of a chat):
  got chicken and peppers      used the milk / ran out of eggs
Ask Claude to add or change your own recipes.
Anything else is a question for Claude (shows a token count)."""

# Plain commands that change something Claude might be asked about.
_CHANGES = {
    "add", "remove", "tell", "timer", "cancel", "save", "made",
    "delete_recipe", "staple_add", "staple_remove",
}
MAX_CHANGE_NOTES = 10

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
        self.last_kind: str | None = None  # what the last line was, for its spoken summary
        self.last_finished = ""  # timer names from the last check, for spoken alerts
        self.changes: list[str] = []  # plain-command changes Claude hasn't been told about
        self.last_reply = ""  # what was said last, for "repeat that"
        self.last_reply_kind: str | None = None
        self.quitting = False

    async def handle_safely(self, line: str) -> str:
        """handle(), but one failed command never ends the app. If the MCP
        server itself has died, the timer poller notices and exits."""
        try:
            return await self.handle(line)
        except Exception as error:
            return f"Sorry, that went wrong: {error}"

    async def handle(self, line: str) -> str:
        reply = await self._dispatch(line)
        if self.last_kind == "repeat":
            if not self.last_reply:
                self.last_kind = None
                return NOTHING_TO_REPEAT
            self.last_kind = self.last_reply_kind  # so it's spoken as it was
            return self.last_reply
        if reply:
            self.remember(reply, self.last_kind)
        if self.last_kind in _CHANGES and reply:
            # Claude doesn't see plain commands: remember what changed for it.
            self.changes = (self.changes + [reply.splitlines()[0]])[-MAX_CHANGE_NOTES:]
        return reply

    def remember(self, reply: str, kind: str | None) -> None:
        """The last thing said (a reply or a timer alert), for 'repeat that'."""
        self.last_reply, self.last_reply_kind = reply, kind

    def _with_changes(self, line: str) -> str:
        """The question for Claude, led by any plain-command changes since its last reply."""
        if not self.changes:
            return line
        note = f"(Since your last reply, changed outside this chat: {'; '.join(self.changes)})"
        self.changes = []
        return f"{note}\n{line}"

    async def _dispatch(self, line: str) -> str:
        self.last_kind = None
        if not line.strip():
            return ""
        command = route(line)
        if command is not None:
            self.last_kind = command.kind
        if command is None:
            if self.chat is None:
                return NO_KEY_MESSAGE
            answer, meter = await self.chat.ask(self._with_changes(line))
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
                self.changes = []
                if self.chat:
                    self.chat.reset()
                return "Started a fresh conversation."
            case "help":
                return HELP_TEXT
            case "repeat":
                return ""  # handle() gives the last reply again
            case "more":
                return await self._more(args["text"])
            case "quit":
                self.quitting = True
                return "Bye!"
        return HELP_TEXT

    async def _more(self, text: str) -> str:
        """'tell me more': Claude expands the last reply. If that came from a
        plain command (or alert), Claude never saw it, so show it first."""
        self.last_kind = None  # the answer is Claude's
        if self.chat is None:
            return NO_KEY_MESSAGE
        question = text
        plain = self.last_reply and self.last_reply_kind is not None
        if plain and self.last_reply_kind not in _CHANGES:  # changes are already noted
            question = f"(Your last reply came from a plain command, not this chat:\n{self.last_reply})\n{text}"
        answer, meter = await self.chat.ask(self._with_changes(question))
        return f"{answer}\n{meter}"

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
        self.last_finished = finished
        return f"⏰ Time's up: {finished}" if finished else None


def should_speak(mode: str, from_voice: bool) -> bool:
    """KITCHEN_SPEAK: 'always', or 'voice' for lines that came from Alt+P."""
    return mode == "always" or (mode == "voice" and from_voice)


async def _input_loop(app: KitchenApp, bindings, speaker=None, state=None, mode: str = "off") -> None:
    state = state if state is not None else VoiceState()
    session = PromptSession("kitchen> ", key_bindings=bindings)
    if speaker:
        # Typing anything hushes the assistant (timer alerts still play after).
        session.default_buffer.on_text_changed += lambda _: speaker.stop()
    while not app.quitting:
        state.from_voice = False
        try:
            line = await session.prompt_async()
        except (EOFError, KeyboardInterrupt):  # Ctrl+D / Ctrl+C
            return
        reply = await app.handle_safely(line)
        if reply:
            print(reply)
            if speaker and should_speak(mode, state.from_voice):
                speaker.say(spoken_line(app.last_kind, reply))


async def _timer_tick(app: KitchenApp, speaker) -> None:
    """One check: print (with the bell) and speak any timers that finished."""
    if alert := await app.check_timers():
        print(alert + "\a")  # \a rings the terminal bell
        app.remember(alert, "alert")
        if speaker:
            for line in alert_lines(app.last_finished):
                speaker.alert(line)


async def _poll_timers(app: KitchenApp, speaker=None) -> None:
    while True:
        await asyncio.sleep(1)
        await _timer_tick(app, speaker)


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
            speaker = make_speaker(settings)
            state = VoiceState()
            bindings = voice_bindings(settings.whisper_model, settings.voice_autosend, speaker, state)
            try:
                with patch_stdout():  # lets alerts print above the prompt line
                    ui = asyncio.create_task(_input_loop(app, bindings, speaker, state, settings.speak))
                    poller = asyncio.create_task(_poll_timers(app, speaker))
                    done, pending = await asyncio.wait({ui, poller}, return_when=asyncio.FIRST_COMPLETED)
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    for task in done:
                        if error := task.exception():
                            raise error
            finally:
                if speaker:
                    speaker.close()
    except Exception as error:
        print(f"Kitchen tools stopped unexpectedly — exiting. ({type(error).__name__}: {error})")
        return 1
    return 0


def run() -> None:
    sys.exit(asyncio.run(main()))
