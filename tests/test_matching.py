import pytest

from kitchen.matching import covers, ingredient_words, missing_for


@pytest.mark.parametrize("a, b, expected", [
    ("potato", "floury potatoes", True),
    ("garlic", "garlic clove", True),
    ("chicken", "beef", False),
    ("egg", "eggs", True),
    ("berry", "berries", True),
    ("tomato", "tomatoes", True),
    ("milk", "coconut milk", True),        # accepted looseness
    ("black pepper", "pepper", True),      # accepted looseness
    ("", "salt", False),
])
def test_covers(a, b, expected):
    assert covers(a, b) is expected


def test_singularise_rules():
    assert ingredient_words("Dishes boxes glass gas peas") == frozenset(
        {"dish", "box", "glass", "gas", "pea"}
    )


def test_messy_names_match():
    assert missing_for(["  Eggs ", "TOMATOES"], ["egg", "tomato"]) == []


def test_missing_keeps_order_and_dedupes():
    assert missing_for(["Cabbage", "salt", "cabbage", "Spring Onions"], ["salt"]) == [
        "Cabbage",
        "Spring Onions",
    ]


def test_staples_cover_one_way_only():
    assert missing_for(["Tomatoes", "Garlic clove"], [], staples=["tomato puree", "garlic"]) == ["Tomatoes"]
