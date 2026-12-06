"""The note contract checks (docs/adr/0001) on small fixtures."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recipehub.validate import errors, validate_text  # noqa: E402

ORIGINAL = """# Chickpeas
chickpeas 250g, salt 1 tsp, bay leaf
Soak overnight (12 h). Cook 90 min at 95 °C with the bay leaf.
https://example.org/chickpeas ![[pot.jpg]]
"""
GOOD = """---
recipehub: 1
title: Chickpeas
servings: 4
prep_min: 5
cook_min: 90
tags: [recipe]
nutrition_per_serving: {}
source: '[[_originals/Chickpeas]]'
converted: '2026-12-05'
---

# Chickpeas

## Ingredients

- [ ] 250 g chickpeas, dried — 62.5 g per serving
- [ ] 6 g salt — 1.5 g per serving
- [ ] 1 × bay leaf — 0.25 per serving

## Steps

1. [ ] Soak the chickpeas for 12 hours.
2. [ ] Cook for 90 minutes at 95 °C with the bay leaf.

## Notes

- [Source](https://example.org/chickpeas)
- ![[pot.jpg]]
"""
QUOTES = ["Soak overnight (12 h).", "Cook 90 min at 95 °C with the bay leaf."]


def codes(text, quotes=QUOTES):
    return sorted({i.code for i in errors(validate_text(text, ORIGINAL, quotes))})


assert codes(GOOD) == [], validate_text(GOOD, ORIGINAL, QUOTES)
assert codes(GOOD, ["Soak overnight (12 h).", "Rinse twice."]) == ["V5"]                 # invented step
assert codes(GOOD.replace("- [ ] 6 g salt", "- [ ] salt - 1 tsp")) == ["V3", "V4"] or \
    "V3" in codes(GOOD.replace("- [ ] 6 g salt", "- [ ] salt - 1 tsp"))                     # non-metric line
assert codes(GOOD.replace("for 12 hours", "overnight")) == ["V7"]                          # dropped time
assert codes(GOOD.replace("at 95 °C ", "")) == ["V7"]                                       # dropped temperature
assert codes(GOOD.replace("- ![[pot.jpg]]\n", "")) == ["V8"]                                # dropped image
assert codes(GOOD.replace("- [ ] 1 × bay leaf", "- [ ] 1 × bay leaf\n- [ ] 20 g parmesan")) == ["V6"]  # invented
assert codes(GOOD.replace("## Steps", "## Method")) == ["V2"]
assert codes(GOOD.replace("servings: 4", "servings: 0")) == ["V1"]
assert errors(validate_text(GOOD)) == []                                                    # no original: format only
TIP = "2. [ ] Cook for 90 minutes at 95 °C with the bay leaf.\n   > Stir now and then."
assert codes(GOOD.replace("2. [ ] Cook for 90 minutes at 95 °C with the bay leaf.", TIP)) == []  # indented step note is allowed
assert codes(GOOD.replace("2. [ ] Cook", "> Cook")) == ["V3"] or "V3" in codes(GOOD.replace("2. [ ] Cook", "> Cook"))  # unindented quote is not
print("ALL OK")


def test_generated_tablespoons_round_trip():
    note = GOOD.replace("source: '[[_originals/Chickpeas]]'", "source: generated")
    note = note.replace("6 g salt — 1.5 g per serving", "0.125 tbsp salt — 0.03125 tbsp per serving")
    note = note.replace("with the bay leaf.", "with the bay leaf and 0.125 tbsp salt.")
    assert validate_text(note) == []
    assert "V3" in {i.code for i in errors(validate_text(note.replace("0.125 tbsp salt", "1 tbsp salt", 1)))}
