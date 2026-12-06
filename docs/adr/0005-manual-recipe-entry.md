# ADR 0005: Recipes added by hand

- Status: Accepted; implemented 2026-12-06 (`recipehub/manual.py`, `#/add` page, `/api/recipes/manual`)
- Date: 2026-12-06
- Applies to: `recipehub/manual.py`, `recipehub/server.py`, `recipehub/static/app.js`
- Builds on: [ADR 0001](0001-recipe-note-format.md) (the note contract), [ADR 0004](0004-multilingual-recipes.md) (translations)

## Context

Notes reach the vault by being dropped in and converted by the watcher. A person who types a recipe into the
web page should get the same result (a note that satisfies ADR 0001, the typed text kept as the original,
an optional Russian translation) without creating a file first.

## Decision

1. **The typed text is the original.** It is written to `originals_dir/<course>/<title>.md` and the new note's
   `source` links to it, exactly as for a converted note. The note goes straight into the course folder the
   person chose (an existing folder; `.`/`_` folders and anything outside the recipes folder are refused).
   Nothing is written to the vault before the model's answer passes validation, so the watcher cannot pick up
   a half-made note and a rejected recipe leaves no files.
2. **Ingredients are parsed in code, never by the model.** One line is `amount unit name (note)`, for example
   `150 g All-Purpose Flour (optionally gluten-free)`, or `to taste name (note)`. Amounts accept decimals,
   `1/2`, `1 1/2` and `½`. Units are g, kg, mg, ml, l, cl, dl, tsp, tbsp, cup, oz, lb, fl oz, pcs (also clove,
   slice, sprig, leaf, can), pinch. A line that does not match is reported with its reason and the recipe
   is not saved; there is no free-form fallback. `units.finalize` converts to the metric units of ADR 0001.
   Liquid or solid is decided by a keyword list on the name (water, milk, oil, stock, wine, vinegar, juice,
   cream except cream cheese, ...); the model is not asked. Ingredients can be entered as a list or one at a
   time; both go through the same parser, and the server parses again on save.
3. **The model only tidies the rest.** It receives the fixed ingredient list and the typed method and notes,
   and returns title, description, servings, times, tags, group, steps (with `step_sources`) and notes.
   It must correct spelling, grammar, capitalization and punctuation of what it writes, and must not change
   meaning, amounts, times, temperatures, ingredients or links. This rule applies to typed recipes only;
   the converter for existing notes keeps its "never reword" stance.
4. **The ADR 0001 gate decides.** The result is rendered and checked with `validate_text` against the typed
   original (V1-V12). Errors trigger one retry with the messages, then the fallback backend, then rejection with
   the reasons. Because `step_sources` must appear in the original, a "correction" that invents or drops a
   time, temperature, link or step is rejected.
5. Nutrition is estimated as for converted notes and left empty when the estimate fails. The Russian
   translation follows `AUTO_TRANSLATE`.

## Consequences

- Typed recipes and converted notes are indistinguishable to readers.
- The model cannot drop or invent an ingredient of a typed recipe.
- The liquid/solid keyword list can be wrong for an unusual name (for example "oil-packed tuna" is read as a
  liquid); the person sees the converted amount in the preview and can fix the unit.
- A new unit or a changed grammar of the line changes this file first.
