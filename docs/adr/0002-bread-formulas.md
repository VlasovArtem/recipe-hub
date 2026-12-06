# ADR 0002 — Bread formulas and sourdough levain in recipe notes

- Status: Accepted
- Date: 2026-12-05
- Extends [ADR 0001](0001-recipe-note-format.md)

## Context

Bread recipes scale from flour weight. A sourdough recipe can build more levain than it adds to the dough, use ripe starter directly, or allocate flour and water from a combined ingredient list. The note needs to represent those cases while keeping the existing cooking view and Obsidian links usable.

## Decision

Keep one Markdown note per recipe. Bread format notes use `recipehub: 2` and a `bread` block. The ingredients, steps, notes, nutrition, and source link retain the layout from ADR 0001. Existing version 1 notes continue to render in the standard cooking view.

```yaml
recipehub: 2
title: Basic Country Bread
group: Bread
bread:
  kind: sourdough
  mix_groups: [Dough]
  levain_group: Levain
```

| Field | Meaning |
| --- | --- |
| `kind` | `dough`, `sourdough`, `preferment`, or `preparation`. Use `preparation` with `mix_groups: []` for entries such as bread crumbs that have no flour-based mix. |
| `mix_groups` | Exact ingredient headings that contribute to the dough, batter, or preferment. `['']` selects an unnamed ingredient group. Include cooked flour mixtures such as tangzhong if they are added to the dough. Omit boiling baths, dusting flour, egg wash, and toppings. |
| `levain_group` | Exact heading for a separately measured levain build. Keep the amount of ripe levain used in the dough ingredient list. The full build may weigh more than the amount used. |
| `levain_allocation` | Use when the source already counts the build ingredients in the total formula. `ingredients` lists the measured allocations with `name`, `quantity`, and `unit`. `used_g` records how much ripe levain goes into the dough when the source gives that amount. This build is displayed separately and its amounts are counted once. |
| `starter_hydration` | Optional percentage for the starter used to seed a build or for ripe starter or levain used directly. Record it when the source supplies it. |

Choose at most one levain build field. A sourdough based on ripe starter may omit both. Keep fermentation and proofing cues, timing, shaping, and baking in the recipe steps. `servings` retains the source yield already recorded in the note, which may represent pieces or portions.

## Calculations

- Mix percentages use the flour in `mix_groups` as 100%. A separately measured levain has its own percentage base using the fresh flour in that build. Water listed in milliliters counts as the same number of grams. Other liquids, counts, pinches, and unspecified amounts display in their recorded units with no inferred mass percentage.
- For a measured levain build, calculate its flour and water, including its seed where the seed hydration is available. Attribute those amounts to the dough in proportion to the weight of prepared levain actually added. For direct starter, split its recorded weight using its stated hydration. Keep the mix percentages available when the overall plain-water hydration cannot be calculated. [Baker’s percentage reference](https://www.kingarthurbaking.com/pro/reference/bakers-percentage)
- The worksheet in Bread and Sourdough is independent of any recipe. On a recipe page, tables read the note and update their weights when the cook changes the scale. The displayed percentages stay constant.

## Migration

Migrate canonical Markdown under `Recipes/Bread`, including nested sourdough and preferment notes. Edit the existing frontmatter in place so note paths and backlinks keep working. Preserve the body and all other frontmatter values. Classify the existing ingredient groups, and record a levain allocation only where the source gives the amounts. Leave original source notes and non-recipe files in place.

Before writing, verify that each proposed note parses, all referenced groups exist, the recipe data outside `bread` is equivalent, and the original Markdown body is unchanged. Back up the pre-migration notes under `Recipes/_originals/_bread-format-v1`. The derived SQLite index is rebuilt on upgrade so cached recipe data includes the new metadata. Verify the index and recipe views against the migrated notes.
