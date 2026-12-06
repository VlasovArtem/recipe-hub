"""Offline tests for recipehub.nutrition: no network, a throwaway database."""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["NUTRITION_DB"] = str(TMP / "n.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recipehub import nutrition as n  # noqa: E402

def nut(*args):
    return n.main(list(args))

V = dict(kcal="364", protein="10", fat="1", saturated_fat="0.2", carbs="76", sugar="0.3", fiber="2.7", salt="0")
def set_item(name, **over):
    v = {**V, **over}
    args = ["set", name, "--source", "https://example.org"]
    for k, val in v.items():
        args += [f"--{k.replace('_', '-')}", str(val)]
    assert nut(*args) == 0

# per-100 g storage, unit conversion, per-serving division
set_item("flour")
set_item("olive oil", kcal=884, protein=0, fat=100, saturated_fat=14, carbs=0, sugar=0, fiber=0)
assert nut("unit", "olive oil", "--density", "0.91") == 0
set_item("egg", kcal=143, protein=12.6, fat=9.5, saturated_fat=3.1, carbs=0.7, sugar=0.4, fiber=0, salt=0.36)
assert nut("unit", "egg", "--piece-g", "50") == 0
assert nut("alias", "Eggs (large)", "egg") == 0

r = n.calculate([("flour", 200, "g"), ("olive oil", 10, "ml"), ("eggs (large)", 2, "pcs"),
                 ("salt", None, "to taste")], servings=2, fetch=False)
assert not r.missing, r.missing
assert not r.unverified
kcal = 364 * 2 + 884 * 0.091 + 143 * 1.0
assert abs(r.total["kcal"] - kcal) < 0.2, r.total
assert r.per_serving["kcal"] == round(kcal / 2), r.per_serving

# missing amount and unknown ingredient are reported, never guessed
r = n.calculate([("flour", None, "g"), ("unobtainium", 5, "g")], servings=1, fetch=False)
assert [l.problem for l in r.missing] == ["no amount in the recipe", "not in the database or USDA"]

# write-back changes only the nutrition parts of a note
note = TMP / "Bread.md"
note.write_text("""---
recipehub: 1
title: Bread
servings: 2
nutrition_per_serving: {}
source: x
---

# Bread

## Ingredients

- [ ] 200 g flour
- [ ] 2 × eggs (large)

## Steps

1. [ ] Mix.

## Notes

- Keep me.
""", encoding="utf-8")
assert nut("recipe", str(note), "--offline", "--write") == 0
t = note.read_text(encoding="utf-8")
assert "## Nutrition" in t and "- Keep me." in t and "1. [ ] Mix." in t
assert t.index("## Nutrition") < t.index("## Notes")
from recipehub.markdown_io import parse  # noqa: E402
assert parse(t).nutrition["kcal"] == round((364 * 2 + 143) / 2)
assert nut("recipe", str(note), "--offline", "--write") == 0  # rewriting replaces, no second table
assert note.read_text(encoding="utf-8").count("## Nutrition") == 1

# an incomplete recipe is not written
bad = TMP / "Bad.md"
bad.write_text(t.replace("- [ ] 200 g flour", "- [ ] flour"), encoding="utf-8")
before = bad.read_text(encoding="utf-8")
assert nut("recipe", str(bad), "--offline", "--write") == 1
assert bad.read_text(encoding="utf-8") == before

# nested brackets, delete, density bounds
assert n.norm("Eggplant (cut into 2cm cubes (2 medium))") == "eggplant"
assert nut("delete", "eggs (large)") == 0 and n.get_item(n.db(), "egg") is None
assert nut("unit", "flour", "--density", "8.9") == 2

# cups and spoons are volumes, cloves are pieces
r = n.calculate([("olive oil", 1, "tbsp"), ("olive oil", 1, "cup")], servings=1, fetch=False)
assert not r.missing and abs(r.lines[0].grams - 15 * 0.91) < 0.01, r.lines

print("ALL OK")
