"""Turn model output into a finished Recipe (units in code, nutrition summed in code)."""
from __future__ import annotations

import datetime as dt
import logging
import sqlite3

from . import nutrition, settings
from .config import CFG
from .llm import chat_json
from .llm import LLMError
from .markdown_io import render
from .settings import Routing
from .schema import NUTRIENTS, Converted, Extracted, IngGroup, NutriResult, Recipe
from .validate import Issue, errors, validate_text
from .units import finalize, fmt

RULES = """Measurement rules (strict):
- Liquids (water, milk, oil, stock, wine, vinegar, soy sauce, juice, cream): metric_unit "ml".
- Solids (flour, sugar, butter, rice, cheese, spices, herbs, nuts, chopped vegetables): metric_unit "g". Never spoons or cups for solids, even for 1 tsp of salt or spice (1 tsp salt = 6 g, 1 tsp ground spice = 2 g).
- Whole items (eggs, onions, garlic cloves, lemons, cans you do not weigh): metric_unit "pcs".
- "Salt and pepper to taste": kind seasoning, metric_unit "to taste", quantities null.
- Copy original_quantity and original_unit exactly from the source so they can be checked.
- Temperatures in °C. Keep every time (minutes/hours) in the steps.
- In the steps, write amounts in the same metric units as the ingredient list ("6 g salt", never "1 tsp salt").
- Do not add or drop ingredients. If the source gives no amount, leave the quantities null; never invent one."""


def _lang() -> str:
    if CFG.output_language:
        return f"Write all text in {CFG.output_language}."
    return "Write all text in the same language as the source."


EXTRACT_SYSTEM = f"""You convert recipe notes into structured data.
If the note is not a recipe, return is_recipe=false with empty lists.
A note that lists ingredients but gives no method is still a recipe: return its ingredients and leave steps empty.
Steps come only from the note: split and tidy what it says, but never write a step, time or temperature it does not give.
If servings are not stated, estimate a sensible number.
prep_minutes and cook_minutes are hands-on preparation and cooking time only. Soaking, resting, proofing,
fermenting, marinating and chilling are not prep or cook time: keep them in the steps, and add one note
such as "Plan ahead: soak 12 hours".
Keep everything else the note says in notes: tips, variations, every link written as a markdown link [text](url), every [[wikilink]] and every image embed such as ![[photo.jpg]] exactly as written.
Split steps so each has one main action. Tags: 2-5 short lowercase words (cuisine, meal type, main ingredient).
Group: one short category like Breakfast, Mains, Soups, Salads, Sides, Desserts, Baking, Snacks, or Drinks.
For every step, put in step_sources the exact words of the note it comes from (copy them, do not reword).
{RULES}

Example. Note:
    Chickpeas
    chickpeas 250g, salt 1 tsp, bay leaf
    Soak overnight (12 h). Cook 90 min with the bay leaf, salt at the end. Tip: keep the lid ajar.
    https://example.org/chickpeas
Good output (abridged): ingredients 250 g chickpeas, dried; 6 g salt; 1 pcs bay leaf. prep_minutes 5,
cook_minutes 90 (the soak is not prep). steps: ["Soak the chickpeas for 12 hours.", "Cook for 90 minutes
with the bay leaf.", "Add 6 g salt at the end."], step_sources: ["Soak overnight (12 h).",
"Cook 90 min with the bay leaf", "salt at the end"], notes: ["Plan ahead: soak 12 hours.",
"Keep the lid ajar.", "[Source](https://example.org/chickpeas)"].
"""

NUTRI_SYSTEM = """You are a nutrition estimator. For each ingredient line give the nutrients for the FULL amount listed
(not per 100 g), using typical values from food composition tables (USDA/BLS). For 'pcs' estimate a typical weight first.
Skip nothing; for 'to taste' items give zeros except salt (assume 0.5 g salt for the whole recipe)."""


def build_recipe(ex: Extracted, source: str, *, include_nutrition: bool = True, route: Routing | None = None) -> Recipe:
    groups = [
        IngGroup(title=g.title.strip(), items=[
            finalize(item, small_solids_in_tbsp=source == "generated") for item in g.ingredients
        ])
        for g in ex.ingredient_groups
    ]
    r = Recipe(
        title=ex.title.strip(),
        group=ex.group.strip(),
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
    if not include_nutrition:
        return r
    if source == "generated":
        calculate_nutrition(r)
    else:
        r.nutrition = estimate_nutrition(r, route)
    return r


def calculate_nutrition(r: Recipe) -> None:
    items = [(i.name, i.quantity, i.unit) for g in r.groups for i in g.items]
    if not any(unit != "to taste" for _, _, unit in items):
        return
    try:
        result = nutrition.calculate(items, r.servings, fetch=CFG.recipe_nutrition_fetch)
    except (OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("Nutrition database unavailable")
        r.notes.append("Nutrition unavailable because the ingredient database could not be opened.")
        return
    if result.missing:
        names = ", ".join(dict.fromkeys(line.name for line in result.missing))
        r.notes.append(f"Nutrition unavailable. Ingredient data or unit weights needed for {names}.")
        return
    r.nutrition = result.per_serving
    r.nutrition_source = "ingredient_database"
    if result.unverified:
        r.notes.append("Nutrition uses unverified ingredient matches: " + "; ".join(result.unverified) + ".")
    if any(unit == "to taste" for _, _, unit in items):
        r.notes.append("Nutrition excludes ingredients added to taste.")


def estimate_nutrition(r: Recipe, route: Routing | None = None) -> dict[str, float]:
    items = [i for g in r.groups for i in g.items]
    if any(i.quantity is None and i.unit not in ("to taste", "pinch") for i in items):
        return {}  # an amount is missing: any total would be made up
    lines = []
    for g in r.groups:
        for i in g.items:
            amount = f"{fmt(i.quantity)} {i.unit}" if i.quantity is not None else (i.unit or "some")
            lines.append(f"- {amount} {i.name}")
    if not lines:
        return {}
    prompt = f"Recipe: {r.title}\nIngredients:\n" + "\n".join(lines)
    route = route or settings.routing()
    res = chat_json(NutriResult, NUTRI_SYSTEM, prompt, temperature=0, backend=route.nutrition,
                   model=route.model_for(route.nutrition))
    totals = {k: sum(max(getattr(it, k), 0) for it in res.items) for k in NUTRIENTS}
    per = {k: v / r.servings for k, v in totals.items()}
    return {k: (round(v) if k == "kcal" else round(v, 1)) for k, v in per.items()}


class ConversionRejected(LLMError):
    """Every attempt broke the note contract; the original must stay as it is."""

    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(str(i) for i in errors(issues))[:600])


def _check(ex: Converted, text: str) -> tuple[Recipe, list[Issue]]:
    r = build_recipe(ex, source="", include_nutrition=False)
    r.source = "[[original]]"
    return r, validate_text(render(r), original=text, step_quotes=ex.step_sources)


def convert_text(text: str, filename: str, route: Routing | None = None) -> Recipe | None:
    """Extract, check against the contract, retry once with the errors, then try the fallback backend."""
    user = f"{_lang()}\nFile name: {filename}\n\n--- NOTE START ---\n{text}\n--- NOTE END ---"
    route = route or settings.routing()
    issues: list[Issue] = []
    backend_error: LLMError | None = None
    for backend in route.conversion:
        prompt = user
        for attempt in (1, 2):
            try:
                ex = chat_json(Converted, EXTRACT_SYSTEM, prompt, temperature=0, backend=backend,
                               model=route.model_for(backend))
            except LLMError as e:
                backend_error = e
                issues = [Issue("LLM", "error", str(e))]
                break
            if not ex.is_recipe or not ex.ingredient_groups:
                return None  # steps may be empty: an ingredients-only note is kept as one, never given made-up steps
            r, issues = _check(ex, text)
            if not errors(issues):
                for i in issues:
                    logging.getLogger(__name__).info("%s: %s", filename, i)
                r.source = ""
                if r.groups:
                    r.nutrition = estimate_nutrition(r, route)
                return r
            logging.getLogger(__name__).warning("%s: %s attempt %d failed: %s", filename, backend, attempt,
                                                "; ".join(str(i) for i in errors(issues)))
            prompt = (user + "\n\nYour previous answer broke these rules. Fix exactly these and change nothing else:\n"
                      + "\n".join(f"- {i.message}" for i in errors(issues)))
    if backend_error is not None:
        raise backend_error  # a backend failure is not a verdict on the note: it stays retryable
    raise ConversionRejected(issues)
