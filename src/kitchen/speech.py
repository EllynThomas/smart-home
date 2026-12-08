"""Spoken replies: turn a reply into one short line, and say it out loud."""

import re

MAX_SPOKEN = 200  # characters: one breath, not a recipe

_NUMBERED = re.compile(r"^\s*\d+\.\s+(.*)$")
_ID = re.compile(r"\s*\[[\w:]+\]\s*$")
_SENTENCE_END = re.compile(r"[.!?](?=\s)")
_FRIDGE = "On your fridge list: "


def _lines(reply: str) -> list[str]:
    """The reply's lines, minus blanks and the token meter."""
    return [
        line.strip()
        for line in reply.splitlines()
        if line.strip() and not line.strip().startswith("[tokens")
    ]


def _cap(text: str) -> str:
    """At most MAX_SPOKEN characters: cut at a sentence end, else a word."""
    text = " ".join(text.split())
    if len(text) <= MAX_SPOKEN:
        return text
    head = text[: MAX_SPOKEN + 1]
    ends = [m.end() for m in _SENTENCE_END.finditer(head)]
    if ends:
        return head[: ends[-1]]
    return head[: head.rfind(" ")].rstrip() if " " in head else head[:MAX_SPOKEN]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _fridge(first: str) -> str:
    if not first.startswith(_FRIDGE):
        return first
    items = [i for i in first[len(_FRIDGE):].rstrip(".").split(", ") if i]
    if len(items) == 1:
        return f"Your fridge has 1 thing: {items[0]}."
    named = items[:3]
    listed = ", ".join(named[:-1]) + f" and {named[-1]}"
    return f"Your fridge has {len(items)} things, starting with {listed}."


def _listing(lines: list[str], word: str) -> str:
    names = [m.group(1) for line in lines if (m := _NUMBERED.match(line))]
    if not names:
        return lines[0]
    first = re.split(r" \(| \[", names[0])[0].strip()
    return f"{_plural(len(names), word)}. The first is {first}."


def spoken_line(kind: str | None, reply: str) -> str:
    """One short line to say for a reply. kind is the router's command kind,
    or None for a Claude answer (Claude puts a spoken line first). '' means
    say nothing."""
    lines = _lines(reply)
    if not lines:
        return ""
    match kind:
        case "help":
            line = "The commands are on the screen."
        case "list":
            line = _fridge(lines[0])
        case "recipes":
            line = _listing(lines, "idea")
        case "book":
            line = _listing(lines, "recipe")
        case "recipe":
            line = f"Here's {_ID.sub('', lines[0])}. It's on the screen."
        case "timers":
            line = ", ".join(lines)
        case _:
            line = lines[0]
    return _cap(line)


def alert_lines(finished: str) -> list[str]:
    """'pasta, timer 2' -> ['Pasta timer is done.', 'Timer 2 is done.']"""
    out = []
    for name in (n.strip() for n in finished.split(",")):
        if not name:
            continue
        said = name if name.lower().startswith("timer") else f"{name} timer"
        out.append(f"{said[0].upper()}{said[1:]} is done.")
    return out
