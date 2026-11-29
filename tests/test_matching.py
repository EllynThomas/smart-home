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


@pytest.mark.parametrize("fridge, ingredient", [
    ("creme fraiche", "Crème Fraîche"),
    ("jalapeno", "Jalapeño"),
    ("chilli", "Red Chillies"),
    ("chili", "chillies"),
    ("aubergine", "Eggplant"),
    ("courgettes", "zucchini"),
    ("coriander", "fresh cilantro"),
    ("spring onions", "Scallions"),
    ("spring onion", "green onions"),
    ("prawns", "shrimp"),
    ("rocket", "arugula"),
    ("chickpeas", "garbanzo beans"),
    ("beef mince", "ground beef"),
    ("yogurt", "Greek yoghurt"),
    ("double cream", "heavy cream"),
    ("plain flour", "all-purpose flour"),
    ("cornflour", "cornstarch"),
])
def test_accents_and_alternate_names_match(fridge, ingredient):
    assert missing_for([ingredient], [fridge]) == []


@pytest.mark.parametrize("ingredient", ["Chicken stock", "beef broth", "stock cube", "vegetable bouillon"])
def test_stock_staple_covers_any_stock(ingredient):
    assert missing_for([ingredient], [], staples=["stock cubes"]) == []


@pytest.mark.parametrize("ingredient", [
    "sunflower oil", "Canola Oil", "rapeseed oil", "corn oil", "oil", "cooking oil", "neutral oil",
])
def test_neutral_oils_are_one_staple(ingredient):
    assert missing_for([ingredient], [], staples=["vegetable oil"]) == []


@pytest.mark.parametrize("ingredient", ["sesame oil", "peanut oil", "olive oil", "chilli oil"])
def test_flavoured_oils_are_not_neutral(ingredient):
    assert missing_for([ingredient], [], staples=["vegetable oil"]) == [ingredient]


@pytest.mark.parametrize("ingredient", [
    "corn flour", "Cornflour", "cornstarch", "GF flour", "gluten-free flour", "self-raising flour",
    "all-purpose flour", "strong white bread flour", "wholemeal flour", "flour", "00 flour",
])
def test_all_flours_are_one_staple(ingredient):
    assert missing_for([ingredient], [], staples=["plain flour"]) == []


def test_flour_tortillas_are_not_flour():
    assert missing_for(["flour tortillas"], [], staples=["plain flour"]) == ["flour tortillas"]
