# ADR 0003 — Pizza topping recipes and area-based scaling

- Status: Accepted
- Date: 2026-12-05
- Extends [ADR 0001](0001-recipe-note-format.md)

## Context

Pizza recipes split cleanly into two independent concerns:

1. **Dough** — a baker's-percentage formula (`Pizza/Dough/Pizza Dough Recipe`) scaled by pizza diameter, count, crust thickness, and gluten-free preference.
2. **Toppings** — sauce, cheese, proteins, vegetables, and post-bake garnishes scaled by pizza surface area and count.

Repeating dough ingredients or dough fermentation steps inside every pizza topping note duplicates information, drifts out of sync with the dough calculator, and clutters the cooking view. At the same time, weighing every topping in grams (e.g. "12 g rocket", "28 g pepperoni") is slower in a home kitchen than everyday measures such as cups, slices, tablespoons, cloves, sprigs, and handfuls.

## Decision

Keep one Markdown note per pizza topping recipe under `Recipes/Pizza/`. Pizza topping notes use `recipehub: 2` and a `pizza` frontmatter block. They contain **no dough ingredients and no dough preparation steps**; instead they reference the dough recipe by path.

```yaml
recipehub: 2
title: Margherita
group: Pizza
servings: 1
prep_min: 5
cook_min: 7
tags: [classic, pizza, recipe, vegetarian]
pizza:
  style: classic
  base_diameter_in: 12
  dough: Pizza/Dough/Pizza Dough Recipe
```

| Field | Meaning |
| --- | --- |
| `style` | Category for grouping and filtering: `classic`, `sweet-salty`, `white`, `veggie`, or `bold`. |
| `base_diameter_in` | Reference pizza diameter in inches (default `12`) for the ingredient quantities written in the note. |
| `dough` | Vault-relative path (without `.md`) to the dough recipe, defaulting to `Pizza/Dough/Pizza Dough Recipe`. Also include `[[Pizza/Dough/Pizza Dough Recipe]]` in `## Notes` for Obsidian backlinks. |

### Topping units and ingredient groups

- Topping notes may use practical kitchen units in addition to ADR 0001 metric units: `cup`, `tbsp`, `tsp`, `slice`, `clove`, `sprig`, `handful`, `leaf`, `×` (whole items), `pinch`, `g`, `ml`, or `to taste` / unquantified garnishes.
- Keep toppings disciplined (generally 3–4 main toppings) so the crust bakes crisp instead of soggy.
- Separate delicate post-bake ingredients (rocket/arugula, burrata, stracciatella, prosciutto, mortadella, smoked salmon, fresh basil, coriander, dill, honey drizzle) under `### After baking` so they are never placed into the oven; ingredients that bake on the pizza go under `### Before baking`.

### Area scaling and dough link

- The cooking view renders a **Pizza size** slider (`10″`–`20″`) and **Number of pizzas** slider (`1`–`10`), matching the Pizza Dough calculator.
- Topping quantities scale by pizza area:

  $$\text{factor} = \left(\frac{\text{diameter}}{\text{base\_diameter\_in}}\right)^2 \times \text{count}$$

- Selected size and pizza count are shared in browser session storage between pizza topping pages and the Pizza Dough calculator, and every topping page displays a direct link to the dough recipe without duplicating dough details.
- Existing `recipehub: 1` notes and the dedicated `Pizza/Dough/Pizza Dough Recipe` calculator remain unchanged.
