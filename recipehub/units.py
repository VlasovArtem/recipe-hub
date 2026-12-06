"""Metric rules, done in code so they hold no matter what the model says.

* Liquids always in ml.
* Solids in g, except generated amounts below 1 tbsp.
* Whole items in pcs.
Exact conversions (cups, spoons, oz, lb) are computed here from the source
amount; the model's guess is used only for things like "1 cup chopped nuts"
where a weight needs food knowledge.
"""
from __future__ import annotations

import math
from decimal import Decimal

from .schema import Ing, RawIngredient

VOLUME_ML = {
    "ml": 1, "cl": 10, "dl": 100, "l": 1000,
    "tsp": 5, "tbsp": 15, "cup": 240, "tasse": 200,
    "floz": 29.57, "pint": 473, "quart": 946, "gallon": 3785,
}
MASS_G = {"mg": 0.001, "g": 1, "kg": 1000, "oz": 28.35, "lb": 453.6}

ALIASES = {
    "milliliter": "ml", "millilitre": "ml", "mls": "ml",
    "liter": "l", "litre": "l", "liters": "l", "litres": "l",
    "teaspoon": "tsp", "teaspoons": "tsp", "tsps": "tsp", "t": "tsp", "tl": "tsp", "teelöffel": "tsp",
    "tablespoon": "tbsp", "tablespoons": "tbsp", "tbsps": "tbsp", "tbs": "tbsp", "tbl": "tbsp",
    "el": "tbsp", "esslöffel": "tbsp",
    "cups": "cup", "c": "cup", "tassen": "tasse",
    "fl oz": "floz", "fl. oz": "floz", "fluid ounce": "floz", "fluid ounces": "floz",
    "pints": "pint", "quarts": "quart", "gallons": "gallon",
    "gram": "g", "grams": "g", "gramm": "g", "gr": "g",
    "kilogram": "kg", "kilograms": "kg", "kilo": "kg",
    "ounce": "oz", "ounces": "oz", "pound": "lb", "pounds": "lb", "lbs": "lb", "pfund": "lb",
    "prise": "pinch", "pinches": "pinch", "messerspitze": "pinch", "dash": "pinch",
}

# grams per ml, first matching keyword wins (put specific words first)
DENSITY = [
    ("powdered sugar", 0.56), ("icing sugar", 0.56), ("puderzucker", 0.56),
    ("brown sugar", 0.83), ("sugar", 0.85), ("zucker", 0.85),
    ("flour", 0.53), ("mehl", 0.53), ("cornstarch", 0.6), ("starch", 0.6), ("stärke", 0.6),
    ("baking soda", 1.1), ("natron", 1.1), ("baking powder", 0.9), ("backpulver", 0.9),
    ("salt", 1.2), ("salz", 1.2), ("butter", 0.96), ("honey", 1.42), ("honig", 1.42),
    ("syrup", 1.33), ("sirup", 1.33), ("oil", 0.92), ("öl", 0.92),
    ("milk", 1.03), ("milch", 1.03), ("yogurt", 1.03), ("yoghurt", 1.03), ("joghurt", 1.03),
    ("cream", 1.0), ("sahne", 1.0), ("rice", 0.85), ("reis", 0.85),
    ("oats", 0.4), ("haferflocken", 0.4), ("cocoa", 0.42), ("kakao", 0.42),
    ("breadcrumbs", 0.45), ("semmelbrösel", 0.45), ("parmesan", 0.4), ("grated", 0.4),
    ("cinnamon", 0.56), ("zimt", 0.56), ("paprika", 0.46), ("cumin", 0.4), ("pepper", 0.5),
    ("pfeffer", 0.5), ("lentil", 0.8), ("linsen", 0.8), ("nuts", 0.55), ("nüsse", 0.55),
]
DEFAULT_SOLID_DENSITY = 0.6


def norm_unit(unit: str | None) -> str | None:
    if not unit:
        return None
    u = unit.strip().lower().rstrip(".")
    u = ALIASES.get(u, u)
    return u


def density(name: str) -> float:
    n = name.lower()
    for key, d in DENSITY:
        if key in n:
            return d
    return 1.0 if any(w in n for w in ("water", "wasser", "stock", "brühe", "broth", "wine", "wein", "juice", "saft", "vinegar", "essig", "sauce")) else DEFAULT_SOLID_DENSITY


def round_metric(x: float | None) -> float | None:
    if x is None:
        return None
    if x <= 0:
        return 0
    if x < 1:
        return max(round(x, 1), 0.1)
    half_up = lambda v: math.floor(v + 0.5)  # same rounding as the web page
    if x < 10:
        return half_up(x * 2) / 2
    if x < 100:
        return float(half_up(x))
    if x < 1000:
        return float(half_up(x / 5) * 5)
    return float(half_up(x / 10) * 10)


def round_count(x: float | None) -> float | None:
    if x is None:
        return None
    return max(math.floor(x * 4 + 0.5) / 4, 0.25)


def fmt(x: float | None, *, unit: str = "") -> str:
    if x is None:
        return ""
    if unit == "tbsp":
        return format(Decimal(str(x)).normalize(), "f")
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.2f}".rstrip("0").rstrip(".")


def finalize(r: RawIngredient, *, small_solids_in_tbsp: bool = False) -> Ing:
    name = r.name.strip()
    if r.note and r.note.strip():
        name = f"{name} ({r.note.strip()})"
    ou = norm_unit(r.original_unit)
    oq = r.original_quantity
    mq = r.metric_quantity

    if r.metric_unit == "to taste" or (r.kind == "seasoning" and oq is None and mq is None):
        return Ing(name=name, quantity=None, unit="to taste")
    if ou == "pinch" or r.metric_unit == "pinch":
        return Ing(name=name, quantity=round_count(oq or mq or 1), unit="pinch")

    kind = "solid" if r.kind == "seasoning" else r.kind
    measured = ou in MASS_G or ou in VOLUME_ML
    if kind == "countable" and measured:
        kind = "solid"
    if (kind == "countable" or r.metric_unit == "pcs") and not measured:
        q = oq if oq is not None else mq
        return Ing(name=name, quantity=round_count(q), unit="pcs" if q is not None else "")

    if kind == "liquid":
        if oq is not None and ou in VOLUME_ML:
            ml = oq * VOLUME_ML[ou]
        elif oq is not None and ou in MASS_G:
            ml = oq * MASS_G[ou] / density(name)
        elif mq is not None:
            ml = mq / density(name) if r.metric_unit == "g" else mq * VOLUME_ML.get(r.metric_unit, 1)
        else:
            return Ing(name=name)
        return Ing(name=name, quantity=round_metric(ml), unit="ml")

    # solid: exact weight > model's weight > density table
    if oq is not None and ou in MASS_G:
        g = oq * MASS_G[ou]
    elif mq is not None and r.metric_unit == "g":
        g = mq
    elif oq is not None and ou in VOLUME_ML:
        g = oq * VOLUME_ML[ou] * density(name)
    elif mq is not None and r.metric_unit in VOLUME_ML:
        g = mq * VOLUME_ML[r.metric_unit] * density(name)
    else:
        return Ing(name=name)

    if small_solids_in_tbsp:
        # A supplied volume is more reliable for this threshold than an estimated weight.
        if oq is not None and ou in VOLUME_ML:
            ml = oq * VOLUME_ML[ou]
        elif oq is None and mq is not None and r.metric_unit in VOLUME_ML:
            ml = mq * VOLUME_ML[r.metric_unit]
        else:
            ml = g / density(name)
        if 0 < ml < VOLUME_ML["tbsp"]:
            if oq is not None and ou == "tbsp":
                return Ing(name=name, quantity=oq, unit="tbsp")
            tbsp = ml / VOLUME_ML["tbsp"]
            rounded = float(f"{tbsp:.6g}")
            return Ing(name=name, quantity=rounded if rounded < 1 else tbsp, unit="tbsp")
    return Ing(name=name, quantity=round_metric(g), unit="g")


LIQUID_WORDS = ("water", "wasser", "milk", "milch", "oil", "öl", "stock", "brühe", "broth", "wine", "wein",
                "juice", "saft", "vinegar", "essig", "cream", "sahne", "sauce", "beer", "bier")


def to_metric(item: Ing, *, small_solids_in_tbsp: bool = False) -> Ing:
    """Normalize a hand-typed spoon, cup or imperial amount."""
    unit = norm_unit(item.unit)
    known = unit in VOLUME_ML or unit in MASS_G
    if item.quantity is None or not known or unit in ("g", "ml"):
        return item
    liquid = any(w in item.name.lower() for w in LIQUID_WORDS)
    return finalize(RawIngredient(
        name=item.name, note="", original_quantity=item.quantity, original_unit=unit,
        kind="liquid" if liquid else "solid", metric_quantity=None, metric_unit="ml" if liquid else "g"),
        small_solids_in_tbsp=small_solids_in_tbsp)
