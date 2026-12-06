# ADR 0001: Recipe note format and how a note is verified when it is generated

- Status: Accepted; steps 1 and 2 implemented 2026-12-05 (`recipehub/validate.py`, conversion gate in `pipeline.convert_text`)
- Date: 2026-12-05
- Applies to: `recipehub/pipeline.py`, `recipehub/markdown_io.py`, `recipehub/units.py`,
  `recipehub/nutrition.py`, the `nutrition-facts` skill, and any agent or model that writes or edits a
  recipe note.

## Context

Recipe notes in the Obsidian vault are read by several readers: the Recipe Hub web app (cooking page,
servings scaling, timers, search), the converter, the nutrition script, folder agents (Sonnet, Haiku),
and the user in Obsidian. They are written by a model (Haiku, earlier qwen3), by agents fixing them, and
by hand.

The format so far lived only in code: the regexes in `markdown_io.py` and the prompt in `pipeline.py`.
A writer that did not know it produced notes that look right in Obsidian but that readers silently
misread. Problems seen on 2026-12-04/05:

| Problem | Cause | Effect |
|---|---|---|
| Steps invented for ingredient-only notes (Eggplant Korma 23 steps, Moutabel 13) | Converter rejected notes without steps, so the model made some up | Wrong recipes that look authoritative |
| `- [ ] olive oil - 1 tbsp` | Model kept the source line instead of a metric amount | Line not scaled; nutrition cannot count it |
| `12 min` prep for a 12-hour soak | Soaking counted as prep | Wrong times |
| `1 tsp salt` in a step while the list says `6 g` | Steps not normalized | Two amounts for one ingredient |
| Broccoli added twice (Vegan Broccoli Soup) | Model repeated an amount across steps | Steps disagree with the list |
| Links and images dropped | Model summarized notes | Lost source information |
| Nutrition invented for ingredients without an amount | Model estimated totals per recipe | Meaningless numbers |
| Nutrition table stale after an amount was fixed | Nutrition written once, by the model | Header and table disagree with the list |

There was no check between "the model returned something" and "the note is written", so each of these
reached the vault and was found only by reading notes afterwards.

## Decision

1. The note format below is a **contract**. Every writer produces it and every reader relies only on it.
   This file is the reference; the code must match it, and a change to the format changes this file
   first (new ADR or an amendment, plus `recipehub: 2`).
2. **Facts come from the source, arithmetic from code.** A model only *extracts* what the original note
   says. Unit conversion, per-serving amounts, scaling and nutrition sums are done in code. A model never
   fills a gap with a guess; a gap stays visible.
3. **Every generated note passes a validator before it is written.** A note that fails is not written:
   the original stays as it is and the failure is logged and listed, so nothing half-correct replaces a
   note.

### 1. The format (version `recipehub: 1`)

A note is UTF-8 Markdown with YAML frontmatter:

```markdown
---
recipehub: 1
title: Mung Curry
group: Mains
servings: 4
prep_min: 15
cook_min: 40
tags: [curry, indian, recipe]
nutrition_per_serving:
  kcal: 372
  protein_g: 21.4
  fat_g: 9.8
  saturated_fat_g: 1.2
  carbs_g: 49.1
  sugar_g: 5.0
  fiber_g: 12.3
  salt_g: 1.1
nutrition_source: ingredients
source: '[[Recipes/_originals/Beans & Grains/Mung Curry]]'
converted: '2026-12-04'
---

# Mung Curry

> One sentence describing the dish.

**Servings:** 4 · **Prep:** 15 min · **Cook:** 40 min · **Total:** 55 min

## Ingredients

### Curry
- [ ] 200 g mung beans, dried — 50 g per serving
- [ ] 400 ml water — 100 ml per serving
- [ ] 1 × onion (finely chopped) — 0.25 per serving
- [ ] 1 pinch asafoetida
- [ ] salt — to taste
- [ ] fresh coriander

## Steps

1. [ ] Soak 200 g mung beans for 8 hours, then drain.
2. [ ] Simmer with 400 ml water for 30 minutes.

## Nutrition

Calculated from per-ingredient values. Total is for 4 servings.

| Nutrient | Per serving | Total |
|---|---:|---:|
| Energy | 372 kcal | 1488 kcal |
| … | | |

## Notes

- Plan ahead: soak 8 hours.
- [Original video](https://example.org/…)
- ![[mung-curry.jpg]]
```

**Frontmatter**

| Key | Required | Rule |
|---|---|---|
| `recipehub` | yes | Integer format version. Its presence is what marks a note as converted; nothing re-converts such a note. Deleting it asks for re-conversion. |
| `title` | yes | Plain text. |
| `group` | no | One short category (Breakfast, Mains, Soups, Salads, Sides, Desserts, Baking, Snacks, Drinks). |
| `servings` | yes | Integer ≥ 1. Every per-serving value is relative to it. If the source gives none, a sensible estimate, and a note under `## Notes` saying so. |
| `prep_min`, `cook_min` | yes, may be null | Integer minutes of hands-on preparation and of cooking. Soaking, resting, proofing, fermenting, marinating and chilling are **never** counted; they stay in the steps and get a "Plan ahead: …" note. |
| `tags` | yes | Lower-case, hyphenated, always includes `recipe`. |
| `nutrition_per_serving` | yes, may be `{}` | Keys exactly `kcal, protein_g, fat_g, saturated_fat_g, carbs_g, sugar_g, fiber_g, salt_g`. All eight or none (`{}`). Only written by the nutrition script. |
| `nutrition_source` | when nutrition is set | `ingredients` (per-ingredient database) or `model` (legacy estimate, to be replaced). |
| `source` | yes | Wikilink to the original in `Recipes/_originals/…`. |
| `converted` | yes | ISO date. |

**Body.** Headings appear in this order, spelled exactly: `# <title>`, `## Ingredients`, `## Steps`,
`## Nutrition` (optional), `## Notes` (optional). Only `###` sub-headings (ingredient groups) are allowed
inside `## Ingredients`. Readers find sections by these headings only.

**Ingredient line.** One line per ingredient, one of exactly these shapes:

```
- [ ] <amount> <unit> <name>[ (<prep note>)] — <per-serving amount>
- [ ] <name>[ (<prep note>)] — to taste
- [ ] <name>[ (<prep note>)]                      ← amount not given in the source
```

- `<amount>` is a decimal number with `.` (no fractions, ranges or words). A range in the source becomes
  its midpoint, and the range is kept in the prep note: `1750 g pumpkin (1.5–2 kg)`.
- `<unit>` is one of `g` (anything weighed: flour, butter, spices, chopped vegetables, herbs), `ml`
  (anything poured: water, milk, oil, stock, vinegar, wine, sauces), `×` (whole items: eggs, onions,
  cloves of garlic, lemons) or `pinch`. Generated recipes also use `tbsp` for small solid amounts.
- `<name>` is the food as it is bought, in the singular or the source's wording, with its state when it
  matters for nutrition: `chickpeas, dried` vs `chickpeas, cooked`; `butter, unsalted`. Preparation goes
  in brackets: `(finely chopped)`. Size goes in brackets too: `1 × onion (medium, about 150 g)`.
- The per-serving tail after ` — ` is computed by code; writers don't write it by hand.
- An ingredient appears once per group. "Plus more for frying" becomes its own line without an amount.

**Steps.** A numbered list `N. [ ] <text>`. Each step is one action from the source, in the source's
order, with every time and temperature it gives (°C). Amounts in steps use the same amount and unit as the
ingredient list, including decimal `tbsp` for small solids in generated recipes, or none ("add the flour").
A step that the source does not contain is never written.
`## Steps` may be empty when the source has no method.

**Generated ingredient amounts (amendment 2026-12-06).** In generated recipes, express a solid or
measured seasoning with a volume greater than zero and below one tablespoon as a decimal number
of tablespoons, for example `0.5 tbsp ground cumin`. One tablespoon is 15 ml. Use a supplied
volume when available and estimate it from weight using the ingredient density otherwise. Use grams
for solids at or above one tablespoon, millilitres for liquids, and counts for whole items.
Explicit pinches and seasonings added to taste retain their existing forms. Source note conversions
continue to use grams for measured solids. The existing note parser already reads decimal `tbsp`
amounts, and generated notes identify themselves with `source: generated`.

**Step note (amendment 2026-12-06).** A step may be followed by one indented blockquote line with a short
note about that step (a tip, a warning, a doneness cue):

```
3. [ ] Simmer for 10 minutes.
   > Stir now and then so it does not stick.
```

The note belongs to the step above it, is optional, and is never a source of times, temperatures or
amounts. Readers that do not know it ignore the line. The recipe-wide `## Notes` section is unchanged.

**Nutrition.** Written only by `python -m recipehub nutrition recipe NOTE --write`, from per-ingredient
values (see the `nutrition-facts` skill). Absent when any ingredient lacks an amount. Never edited by hand
or by a model.

**Notes.** A bullet list. Everything else the source says: tips, variations, history, "Plan ahead",
estimates the converter made ("Servings estimated at 2"), every link as `[text](url)`, every
`[[wikilink]]` and `![[image]]` exactly as written. Nothing from the source is dropped.

**One recipe per note.** A source with several versions ("Original" / "My version", "Recipe 1/2") is
split into one note per version, `Title` and `Title (Variant)`, each linking the others under Notes.

**Not converted.** Files and folders starting with `_` (`_originals`, `_Ideas`, `_Logs`, `_Reference`,
`_attachments`, `_Missing nutrition.md`) are never converted or validated as recipes.

### 2. Verification during generation

Conversion becomes four stages, each with a gate. The model is involved only in stage A.

```
original note ─► A. extract (model, JSON schema) ─► B. normalize (code) ─► C. validate (code) ─► D. write
                     │                                  │                       │ fail
                     └─ facts only, with quotes          └─ units, per serving   └─► keep original, log, list
```

**A. Extract.** The model returns the JSON schema in `schema.py`. To make the output checkable, each
ingredient carries `original_quantity` and `original_unit` exactly as in the source (already the case),
and each step carries `source_quote`: the shortest span of the original it comes from. Prompt rules are
the "Facts" rules of section 1. The model never returns metric amounts it computed itself for
spoons/cups; code does that.

**B. Normalize (code).** `units.finalize` converts every amount to g/ml/× using the conversion tables and
ingredient densities, computes per-serving tails, and renders through `markdown_io.render`. Nothing
written by a model reaches the note without passing through `render`.

**C. Validate (code, new `recipehub/validate.py`).** Runs on the rendered note *and* the original. Errors
block the write; warnings are written into the folder's `_Review.md` list and the log.

| # | Check | Level |
|---|---|---|
| V1 | Frontmatter parses; required keys present with the right types; `servings ≥ 1`; `nutrition_per_serving` has all eight keys or none | error |
| V2 | Headings present, spelled exactly, in order | error |
| V3 | Every line under `## Ingredients` matches one of the three ingredient shapes. Decimal `tbsp` below 1 is allowed for measured solids in generated recipes. | error |
| V4 | `parse(render(parse(note)))` equals `parse(note)` (round trip: what readers see is what was written) | error |
| V5 | Every step's `source_quote` occurs in the original (whitespace and case normalized); no step without one | error |
| V6 | Every number+unit in the original's ingredient section maps to an ingredient: count of source ingredients = count of converted ingredients ± lines split by "plus more" | error |
| V7 | Every time ("12 hours", "30 min") and temperature in the original appears in some step or note | error |
| V8 | Every URL, `[[wikilink]]` and `![[embed]]` in the original appears in the note | error |
| V9 | `prep_min + cook_min` ≤ the sum of hands-on times in the steps + 30; no soak/rest/proof time counted | warning |
| V10 | No amount in a step differs from the same ingredient's amount in the list, and no step adds more of an ingredient than the list has in total | warning |
| V11 | Metric amount within 10 % of `original_quantity × table factor` (catches a model's own arithmetic) | warning |
| V12 | Per-serving kcal, when nutrition is set, inside a plausible range for the `group` (e.g. 50–1500) | warning |

**D. Write.** Only after C passes: original moved to `_originals`, note written, state updated. On error
the state records `failed` with the check numbers, the converter retries the model once with the
failures quoted back to it ("V5: step 3 has no source quote"), and otherwise leaves the original
untouched.

**Agents that edit notes** (folder agents, the `nutrition-facts` skill) run the same validator after
their edits: `python -m recipehub validate NOTE.md` (exit 0 = valid). An agent never leaves a note that
fails it. The nutrition script runs V1–V4 before `--write` and refuses on failure.

**Existing notes.** `python -m recipehub validate --all` checks the vault, writes `_Review.md` per folder,
and changes nothing. Notes failing an error check are listed for re-conversion (delete `recipehub: 1`).

## Consequences

- Any model or agent can read and write a recipe from this file alone, without reading the code.
- Generation becomes stricter: notes that used to come out with invented steps or unparseable lines now
  fail and stay unconverted until fixed. More notes will be listed for review at first; that is the
  intended trade.
- The model's job is smaller (extract and quote), so a small, fast model such as Haiku is enough; a
  better model mostly lowers the failure rate, not the correctness of what gets written.
- `source_quote` adds output tokens per step (roughly 20–30 % more per note).
- Notes with `nutrition_source: model` or no `nutrition_source` are legacy and will be recalculated by
  the `nutrition-facts` skill; the converter stops asking the model for nutrition
  (`include_nutrition=False`) and calls `recipehub.nutrition` instead.
- Format changes need a version bump and a migration, since agents and the app rely on exact shapes.

## Alternatives considered

- **Store recipes as JSON/YAML files and render Markdown for Obsidian.** Easiest to validate, but the
  user edits recipes in Obsidian; two sources of truth would drift. Rejected.
- **A second model reviews the first model's output.** Catches some errors but repeats the same blind
  spots and costs another call per note; the folder-agent review on 2026-12-04 still missed invented
  steps in several notes. Kept only as an optional extra after the code checks, not instead of them.
- **Loose parsing that accepts any line shape.** Hides errors instead of surfacing them (the
  `olive oil - 1 tbsp` line was "accepted" and silently not scaled). Rejected.

## Implementation steps

1. Add `recipehub/validate.py` (V1–V12) and the `validate` CLI command; tests with the failures above as
   fixtures.
2. Add `source_quote` to steps in `schema.py`, update the prompt, add the retry-with-failures loop to
   `vault.convert_one`.
3. Converter: drop model nutrition; call `nutrition.calculate` and write only complete results.
4. Run `validate --all`, review `_Review.md` lists with the user, re-convert failing notes.
