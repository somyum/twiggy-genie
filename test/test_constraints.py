from app.constraints import dish_violations, normalise_allergens

RAVA_UPMA = {"veg_type": "veg", "jain_friendly": True,
             "allergens": ["gluten", "tree_nut"]}   # D0003
IDLI_SAMBAR = {"veg_type": "veg", "jain_friendly": True,
               "allergens": []}                      # D0005
PEANUT_RICE = {"veg_type": "veg", "jain_friendly": True,
               "allergens": ["peanut"]}              # D0010


def test_jain_gluten_free_blocks_rava_upma():
    v = dish_violations(RAVA_UPMA, "jain", normalise_allergens(["gluten"]))
    assert v == ["allergen:gluten"]


def test_jain_allows_plain_idli():
    assert dish_violations(IDLI_SAMBAR, "jain", frozenset()) == []


def test_nuts_alias_blocks_peanut():
    v = dish_violations(PEANUT_RICE, "veg", normalise_allergens(["nuts"]))
    assert v == ["allergen:peanut"]