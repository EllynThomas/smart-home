"""Does what's in the kitchen cover a recipe ingredient? Plain word rules, 0 tokens.

Two names match when one's words are all in the other's, after simple
plurals are dropped: fridge "potato" covers "floury potatoes". This is
deliberately loose ("milk" also covers "coconut milk"): the owner sees the
full ingredient list, so a wrong "you can make this" is cheap.
"""

import re

from kitchen.pantry import normalise


def _singular(word: str) -> str:
    if len(word) <= 3:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("oes"):
        return word[:-2]
    if word.endswith("es") and word[:-2].endswith(("s", "x", "ch", "sh")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def ingredient_words(name: str) -> frozenset[str]:
    return frozenset(_singular(w) for w in re.findall(r"[a-z]+", name.lower()))


def covers(a: str, b: str) -> bool:
    wa, wb = ingredient_words(a), ingredient_words(b)
    return bool(wa and wb) and (wa <= wb or wb <= wa)


def missing_for(ingredients: list[str], available: list[str]) -> list[str]:
    """Ingredient names (as given, stripped) that nothing available covers."""
    missing: dict[str, str] = {}
    for name in ingredients:
        name = name.strip()
        key = normalise(name)
        if key and key not in missing and not any(covers(name, a) for a in available):
            missing[key] = name
    return list(missing.values())
