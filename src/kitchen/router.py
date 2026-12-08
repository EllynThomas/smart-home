"""Rule-based router: plain kitchen commands are handled for free; anything
else returns None and goes to Claude.

When in doubt, send it to Claude. A missed command costs a few tokens (Claude
can still use the kitchen tools); a stolen question does the wrong thing.
Routing never needs punctuation, because voice input often has none; a "?"
can only send a line to Claude, never away from it.
"""

import re
from dataclasses import dataclass, field


@dataclass
class Command:
    kind: str
    args: dict = field(default_factory=dict)


# Words that show up in sentences/questions but not in fridge items or timer
# names. If the rest of an add/remove/cancel line has one, it goes to Claude.
SENTENCE_WORDS = {
    "to", "into", "from", "in", "on", "with", "is", "are", "it", "ok", "okay",
    "should", "can", "could", "would", "will", "how", "why", "what", "when",
    "where", "does", "do", "did", "i", "that", "this", "if", "my",
}

# An add/remove line about the recipe book or staples isn't a fridge item;
# the exact commands are matched earlier, so anything else goes to Claude.
BOOK_WORDS = {"recipe", "recipes", "staple", "staples"}


# "got chicken and two peppers", "we've run out of bread": the owner telling us
# what changed. Claude turns the rest into list changes (see tell.py).
_TELL = re.compile(
    r"(?:(?:i|we|ive|weve|were|im|just) )*"
    r"(?:got|bought|picked up|used up|used|finished|ran out of|run out of|out of"
    r"|ate|threw out|threw away) (.+)"
)
# A trigger line with one of these is a question ("got any ideas for dinner").
# Apostrophes are gone by now, so "what's" arrives as "whats".
QUESTION_WORDS = {
    "any", "how", "why", "what", "when", "where", "which", "who",
    "whats", "hows", "whys", "whens", "wheres", "whos",
    "should", "shall", "will", "can", "could", "would", "does", "do", "did", "is", "are",
}
# ...and with one of these it asks for something else too ("got chicken set a
# timer") or is an idiom ("used to bake", "threw out my back", "out of ideas").
# Chat still has the fridge tools, so a miss here only costs tokens.
REQUEST_WORDS = {
    "to", "it", "i", "me", "my", "that", "this", "if", "so",
    "set", "timer", "minutes", "make", "cook", "tell", "give", "suggest",
    "want", "need", "help", "idea", "ideas",
}


def _about_book(text: str) -> bool:
    return any(word in BOOK_WORDS for word in re.findall(r"[a-z]+", text))

_UNIT = r"s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?"
_NUM = r"\d+(?:\.\d+)?"

_FIXED = {
    "list": "list", "fridge": "list", "whats in my fridge": "list",
    "whats in the fridge": "list",
    "timers": "timers",
    "recipes": "recipes", "what can i make": "recipes",
    "new": "new", "help": "help", "quit": "quit", "exit": "quit",
    "book": "book", "recipe book": "book", "my recipes": "book",
    "staples": "staples",
    # Say the last reply again (no Claude: it never saw plain commands or alerts).
    # Only whole lines: "what can I cook" is still a question for Claude.
    "repeat": "repeat", "repeat that": "repeat", "repeat that please": "repeat",
    "can you repeat that": "repeat", "say that again": "repeat", "say again": "repeat",
    "what did you say": "repeat", "pardon": "repeat", "pardon me": "repeat",
    "come again": "repeat", "sorry": "repeat", "what": "repeat",
}

_MORE = re.compile(
    r"tell me more(?: about .+)?|go on|more details?|more info(?:rmation)?|expand on that|explain that"
)

# "save 3", "i made number 2", "remove recipe 4": act on line N of the last list.
_NUMBERED = [
    # The space before the number is optional: "made1" is a typo, not a question.
    (re.compile(r"save ?(?:recipe )?(?:number )?(\d+)"), "save"),
    (re.compile(r"(?:i )?made ?(?:recipe )?(?:number )?(\d+)"), "made"),
    (re.compile(r"(?:delete|remove) recipe ?(?:number )?(\d+)"), "delete_recipe"),
]

_TIMER_PATTERNS = [
    # timer 10 min pasta
    re.compile(rf"timer (?P<amount>{_NUM}) ?(?P<unit>{_UNIT})(?: (?:for )?(?P<name>.+))?"),
    # set a 5 minute timer for rice
    re.compile(rf"(?:set )?(?:a )?(?P<amount>{_NUM}) ?(?P<unit>{_UNIT}) timer(?: for (?P<name>.+))?"),
    # set a timer for 10 minutes (for pasta)
    re.compile(rf"(?:set )?(?:a )?timer for (?P<amount>{_NUM}) ?(?P<unit>{_UNIT})(?: for (?P<name>.+))?"),
]


def _normalise(line: str) -> str:
    line = line.lower().replace("’", "").replace("'", "")
    line = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", line)  # keep 1.5, drop full stops
    line = re.sub(r"[?!;:\"()]", " ", line)
    line = re.sub(r"\s*,\s*", ", ", line)
    return " ".join(line.split()).strip(" ,")


def _looks_like_sentence(text: str) -> bool:
    return any(word in SENTENCE_WORDS for word in re.findall(r"[a-z]+", text))


def _strip_article(text: str) -> str:
    return re.sub(r"^(?:the|some|a|an) ", "", text).strip()


def _split_items(text: str) -> list[str]:
    parts = re.split(r",|\band\b", text)
    return [item for item in (_strip_article(p.strip()) for p in parts) if item]


def route(line: str) -> Command | None:
    text = _normalise(line)
    if not text:
        return None

    if text in _FIXED:
        return Command(_FIXED[text], {})

    # "tell me more": still Claude, but the app adds the last plain reply.
    if _MORE.fullmatch(text):
        return Command("more", {"text": line.strip()})

    if m := re.fullmatch(r"recipe ?(?:number )?(\d+)", text):
        return Command("recipe", {"n": int(m.group(1))})

    for pattern, kind in _NUMBERED:
        if m := pattern.fullmatch(text):
            return Command(kind, {"n": int(m.group(1))})

    # Before the fridge-list add/remove, which would otherwise take these.
    if m := re.fullmatch(r"add staples? (.+)", text):
        if _looks_like_sentence(m.group(1)):
            return None
        items = _split_items(m.group(1))
        return Command("staple_add", {"items": items}) if items else None

    if m := re.fullmatch(r"remove staples? (.+)", text):
        item = _strip_article(m.group(1))
        if not item or _looks_like_sentence(item):
            return None
        return Command("staple_remove", {"item": item})

    for pattern in _TIMER_PATTERNS:
        if m := pattern.fullmatch(text):
            name = m.group("name")
            if name:
                name = _strip_article(name)  # so "cancel the pasta" finds it
                if not name or _looks_like_sentence(name):
                    return None
            return Command("timer", {"amount": m.group("amount"), "unit": m.group("unit"), "name": name})

    if m := _TELL.fullmatch(text):
        if "?" in line:
            return None
        rest = m.group(1)
        words = set(re.findall(r"[a-z]+", rest))
        if words & (QUESTION_WORDS | REQUEST_WORDS) or rest.endswith(" for") or _about_book(rest):
            return None
        return Command("tell", {"text": line.strip()})

    if m := re.fullmatch(r"add (.+)", text):
        if _looks_like_sentence(m.group(1)) or _about_book(m.group(1)):
            return None
        items = _split_items(m.group(1))
        return Command("add", {"items": items}) if items else None

    if m := re.fullmatch(r"remove (.+)", text):
        item = _strip_article(m.group(1))
        if not item or _looks_like_sentence(item) or _about_book(item):
            return None
        return Command("remove", {"item": item})

    if m := re.fullmatch(r"cancel (.+)", text):
        name = _strip_article(m.group(1))
        if not re.fullmatch(r"timer \d+", name):
            name = re.sub(r" timer$", "", name)
        if not name or _looks_like_sentence(name):
            return None
        return Command("cancel", {"name": name})

    return None
