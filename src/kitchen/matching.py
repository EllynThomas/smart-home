"""Does what's in the kitchen cover a recipe ingredient? Plain word rules, 0 tokens.

Two names match when one's words are all in the other's, after simple
plurals are dropped: fridge "potato" covers "floury potatoes". This is
deliberately loose ("milk" also covers "coconut milk"): the owner sees the
full ingredient list, so a wrong "you can make this" is cheap.

Before comparing, names are put in one standard form: accents dropped
("crème fraîche" -> "creme fraiche"), and alternative spellings and names
mapped to one ("eggplant" -> "aubergine", "beef broth" -> "beef stock",
"sunflower oil" -> "vegetable oil").
"""

import re
import unicodedata

from kitchen.pantry import normalise

# Alternative names -> the one used for matching. Keys are in singular form
# (after _singular), so "scallions" and "chillies" are covered too.
ALIASES = {
    # spellings
    "chilly": "chilli", "chili": "chilli", "chily": "chilli", "chile": "chilli",
    "yoghurt": "yogurt",
    # US and UK names
    "eggplant": "aubergine", "zucchini": "courgette", "cilantro": "coriander",
    "arugula": "rocket", "shrimp": "prawn", "scallion": "spring onion",
    "green onion": "spring onion", "garbanzo bean": "chickpea", "garbanzo": "chickpea",
    "ground beef": "beef mince", "minced beef": "beef mince",
    "heavy cream": "double cream", "all purpose flour": "plain flour",
    "cornstarch": "cornflour", "capsicum": "bell pepper",  # (all flours: see standard_name)
    "powdered sugar": "icing sugar", "confectioner sugar": "icing sugar",
    "tomato paste": "tomato puree",
    # stock in any form is stock
    "stock cube": "stock", "bouillon cube": "stock", "bouillon": "stock", "broth": "stock",
    # neutral oils are interchangeable (sesame, peanut, olive etc. are not)
    "sunflower oil": "vegetable oil", "canola oil": "vegetable oil",
    "rapeseed oil": "vegetable oil", "corn oil": "vegetable oil",
    "neutral oil": "vegetable oil", "cooking oil": "vegetable oil",
}
# Longest first, so "bouillon cube" wins over "bouillon".
_ALIAS_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(ALIASES, key=len, reverse=True)) + r")\b"
)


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


def plain_words(name: str) -> str:
    """'Crème Fraîches' -> 'creme fraiche': accents dropped, lower case,
    singular, but no alternative names applied."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(_singular(w) for w in re.findall(r"[a-z]+", plain.lower()))


def standard_name(name: str) -> str:
    """'Crème Fraîche' -> 'creme fraiche'; 'Scallions' -> 'spring onion'."""
    words = plain_words(name)
    words = _ALIAS_RE.sub(lambda m: ALIASES[m.group(1)], words)
    if words == "oil":
        return "vegetable oil"
    # Every flour is the same flour ("gf flour", "cornflour", "self raising
    # flour"), but not "flour tortilla", where flour isn't the last word.
    if words.endswith(("flour", " flour")):
        return "flour"
    return words


def ingredient_words(name: str) -> frozenset[str]:
    return frozenset(standard_name(name).split())


def uses_any(ingredients: list[str], fridge: list[str]) -> bool:
    """Does at least one ingredient come from the fridge list?"""
    return any(covers(i, f) for i in ingredients for f in fridge)


def covers(a: str, b: str) -> bool:
    wa, wb = ingredient_words(a), ingredient_words(b)
    return bool(wa and wb) and (wa <= wb or wb <= wa)


def contains(staple: str, ingredient: str) -> bool:
    """One-way: every word of the staple is in the ingredient. Staple
    "garlic" covers "garlic clove", but "tomato puree" never covers "tomatoes"."""
    if standard_name(staple) == "flour":
        # Flour covers any flour, but not things made from it ("flour tortilla").
        return standard_name(ingredient) == "flour"
    ws = ingredient_words(staple)
    return bool(ws) and ws <= ingredient_words(ingredient)


def missing_for(
    ingredients: list[str], available: list[str], staples: list[str] = ()
) -> list[str]:
    """Ingredient names (as given, stripped) that no fridge item covers (either
    way) and no staple covers (one way only)."""
    missing: dict[str, str] = {}
    for name in ingredients:
        name = name.strip()
        key = normalise(name)
        if not key or key in missing:
            continue
        if any(covers(name, a) for a in available) or any(contains(s, name) for s in staples):
            continue
        missing[key] = name
    return list(missing.values())
