"""Turns a user profile into hard rules. Pure functions: no DB, no LLM."""

# Dish veg_type values each diet may eat. Jain is veg-only here,
# and the jain_friendly flag narrows it further.
DIET_VEG_TYPES = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}

# User-facing allergen words that map to dataset allergen names.
ALLERGEN_ALIASES = {
    "nuts": {"tree_nut", "peanut"},
}

RECONFIRM_ABOVE = 2000


def normalise_allergens(allergens):
    out = set()
    for a in allergens:
        a = a.strip().lower()
        out |= ALLERGEN_ALIASES.get(a, {a})
    return frozenset(out)


def dish_violations(dish, diet, allergens):
    """Reasons this dish breaks the profile. An empty list means it's safe."""
    reasons = []
    if dish["veg_type"] not in DIET_VEG_TYPES[diet]:
        reasons.append("diet")
    if diet == "jain" and not dish["jain_friendly"]:
        reasons.append("jain")
    hit = allergens & set(dish["allergens"])
    if hit:
        reasons.append("allergen:" + ",".join(sorted(hit)))
    return reasons


def cart_flags(cart_total, budget):
    """Budget applies to the whole cart, not to single dishes."""
    return {
        "over_budget": cart_total > budget,
        "reconfirm": cart_total > RECONFIRM_ABOVE,
    }