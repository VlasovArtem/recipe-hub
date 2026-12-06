---
name: nutrition-facts
description: Calculate per-serving nutrition facts for a Recipe Hub recipe note (or a list of ingredients with amounts) from per-ingredient values kept in a local database, filling gaps from USDA FoodData Central and, when USDA has nothing usable, from the web, and storing every value found for reuse. Use when asked to add, fix, recalculate or check nutrition facts of a recipe, a folder of recipes, or an ingredient.
---

# Nutrition facts

Nutrition is stored **per ingredient, per 100 g**, never per recipe, in `~/.recipehub/nutrition.db`.
A recipe's values are summed in code from its amounts and divided by its servings. Your job is to make
sure every ingredient has a correct entry, then let the script do the arithmetic. Never write numbers
into a note yourself.

All commands run from the repo root: `.venv/bin/python -m recipehub nutrition <cmd>`
(below: `nut <cmd>`).

| Command | Does |
|---|---|
| `nut recipe NOTE.md [--servings N]` | Calculates the note; fetches unknown ingredients from USDA and stores them **unverified** |
| `nut recipe NOTE.md --write` | Writes the result into the note; refused while anything is missing or unverified |
| `nut item "200 g flour" "2 pcs egg" "15 ml olive oil" --servings 4` | Same for a free list of ingredients (units: g, ml, pcs, pinch) |
| `nut candidates NAME` | USDA matches, best first, with kcal/100 g |
| `nut pick NAME FDC_ID` | Store that USDA food for NAME (verified) |
| `nut confirm NAME` | Mark the stored match as correct |
| `nut set NAME --kcal … --protein … --fat … --saturated-fat … --carbs … --sugar … --fiber … --salt … --source URL [--density G_PER_ML] [--piece-g G]` | Store values per 100 g found on the web (verified) |
| `nut unit NAME [--density G_PER_ML] [--piece-g G] [--source URL]` | Add how to convert ml or pieces to grams |
| `nut alias ALIAS NAME` | Reuse an entry under another name, e.g. `alias "garlic cloves" garlic` |
| `nut show [NAME]` | What is stored (✓ verified, ? unverified) |
| `nut delete NAME` | Remove a wrong entry (and aliases to it); the next lookup fetches it again |

## For each recipe

1. Run `nut recipe NOTE.md`. Read every line of the output.
2. **Unverified matches.** For each one, judge whether the USDA food is the ingredient as used in the
   recipe: same food, same state (dry vs cooked or canned, raw vs roasted, whole egg vs white, cow's
   milk vs sheep's, white sugar vs turbinado). If right, `nut confirm`. If wrong, run `nut candidates`
   (try a plainer or more specific name too) and `nut pick` the right one. If several names mean the
   same food, store one and `alias` the others.
3. **Not found in USDA** (regional products, branded items, e.g. "tahini paste", "ricotta salata",
   "nutritional yeast"): search the web for nutrition per 100 g from a reliable source: a national food
   database (e.g. USDA, CIQUAL, McCance & Widdowson, the Swiss or Danish food composition tables) or the
   manufacturer's label. Store it with `nut set … --source <URL>`. Sodium on a label is converted:
   salt g = sodium mg × 2.5 / 1000. Missing sugars or fibre on the source: use 0 only if the food
   clearly has none (oils, meat, salt), otherwise find another source.
4. **No density / no piece weight.** For ml, look for the weight of a cup or tablespoon (USDA portions
   via `nut candidates` + `nut pick` often carry it) and store `--density` = grams ÷ ml. For pieces,
   store a typical medium item's weight with `--piece-g` (egg 50 g without shell, garlic clove 5 g,
   medium onion 150 g, lemon 100 g) and give the source.
5. **No amount in the recipe.** Do not guess an amount. Leave the recipe without nutrition and report
   which ingredient has no amount. Only the user, or the recipe's source linked in the note, can supply
   it. An ingredient marked "to taste" is not counted; that is fine.
6. Re-run `nut recipe NOTE.md`. When it prints `Complete.` and no unverified matches, run it with
   `--write`.
7. Sanity check the per-serving result against the dish (a slice of bread 150–300 kcal, a pasta main
   500–900 kcal, a spoon of sauce well under 100). A wildly off value usually means a wrong match or a
   wrong density; fix the entry, not the result.

## For a folder

Loop the steps over every converted note (`recipehub: 1` in its frontmatter) in the folder. Entries
are shared, so later recipes need fewer lookups. Afterwards rewrite the folder's
`_Missing nutrition.md` with only the recipes still incomplete and why.

## Report

Per recipe: written or not; per-serving kcal; entries you added, picked or set (with source);
ingredients still blocking (with why).

## Rules

- The USDA key is in `.env` (`FDC_API_KEY`). Without it the shared demo key allows ~30 lookups an
  hour; on "rate limit reached" stop and say so instead of guessing.
- Only ingredient names are sent to USDA or web searches, never the note's text.
- Never edit `## Nutrition` or `nutrition_per_serving` by hand; `--write` does it and changes nothing else.
