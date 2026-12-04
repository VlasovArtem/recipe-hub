"""Turn model output into a finished Recipe (units in code, nutrition summed in code)."""
from __future__ import annotations

import datetime as dt

from .config import CFG
from .llm import chat_json
from .schema import NUTRIENTS, Extracted, IngGroup, NutriResult, Recipe
from .units import finalize, fmt

RULES = """Measurement rules (strict):
- Liquids (water, milk, oil, stock, wine, vinegar, soy sauce, juice, cream): metric_unit "ml".
- Solids (flour, sugar, butter, rice, cheese, spices, herbs, nuts, chopped vegetables): metric_unit "g". Never spoons or cups for solids, even for 1 tsp of salt or spice (1 tsp salt = 6 g, 1 tsp ground spice = 2 g).
- Whole items (eggs, onions, garlic cloves, lemons, cans you do not weigh): metric_unit "pcs".
- "Salt and pepper to taste": kind seasoning, metric_unit "to taste", quantities null.
- Copy original_quantity and original_unit exactly from the source so they can be checked.
- Temperatures in °C. Keep every time (minutes/hours) in the steps.
- Do not add or drop ingredients."""


def _lang() -> str:
    if CFG.output_language:
        return f"Write all text in {CFG.output_language}."
    return "Write all text in the same language as the source."


EXTRACT_SYSTEM = f"""You convert recipe notes into structured data.
If the note is not a recipe, return is_recipe=false with empty lists.
If servings are not stated, estimate a sensible number.
Split steps so each has one main action. Tags: 2-5 short lowercase words (cuisine, meal type, main ingredient).
{RULES}
"""

NUTRI_SYSTEM = """You are a nutrition estimator. For each ingredient line give the nutrients for the FULL amount listed
(not per 100 g), using typical values from food composition tables (USDA/BLS). For 'pcs' estimate a typical weight first.
Skip nothing; for 'to taste' items give zeros except salt (assume 0.5 g salt for the whole recipe)."""


def build_recipe(ex: Extracted, source: str) -> Recipe:
    groups = [IngGroup(title=g.title.strip(), items=[finalize(i) for i in g.ingredients]) for g in ex.ingredient_groups]
    r = Recipe(
        title=ex.title.strip(),
        description=ex.description.strip(),
        servings=max(int(ex.servings or 1), 1),
        prep_min=ex.prep_minutes or None,
        cook_min=ex.cook_minutes or None,
        tags=list(dict.fromkeys(t.strip().lower().lstrip("#").replace(" ", "-") for t in ex.tags if t.strip())),
        groups=[g for g in groups if g.items],
        steps=[s.strip() for s in ex.steps if s.strip()],
        notes=[n.strip() for n in ex.notes if n.strip()],
        source=source,
        converted=dt.date.today().isoformat(),
    )
    r.nutrition = estimate_nutrition(r)
    return r


def estimate_nutrition(r: Recipe) -> dict[str, float]:
    lines = []
    for g in r.groups:
        for i in g.items:
            amount = f"{fmt(i.quantity)} {i.unit}" if i.quantity is not None else (i.unit or "some")
            lines.append(f"- {amount} {i.name}")
    if not lines:
        return {}
    res = chat_json(NutriResult, NUTRI_SYSTEM, f"Recipe: {r.title}\nIngredients:\n" + "\n".join(lines), temperature=0)
    totals = {k: sum(max(getattr(it, k), 0) for it in res.items) for k in NUTRIENTS}
    per = {k: v / r.servings for k, v in totals.items()}
    return {k: (round(v) if k == "kcal" else round(v, 1)) for k, v in per.items()}


def convert_text(text: str, filename: str) -> Recipe | None:
    user = f"{_lang()}\nFile name: {filename}\n\n--- NOTE START ---\n{text}\n--- NOTE END ---"
    ex = chat_json(Extracted, EXTRACT_SYSTEM, user, temperature=0)
    if not ex.is_recipe or not ex.ingredient_groups or not ex.steps:
        return None
    return build_recipe(ex, source="")
