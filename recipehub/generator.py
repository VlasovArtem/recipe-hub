"""Recipe generation from your ingredient list.

Small models struggle when asked to invent a whole recipe in one go, so this
splits the job: (1) propose a few dishes that fit the list, (2) write the one
you pick, using similar recipes from your own vault as style examples, then
(3) run the same metric/nutrition pipeline as conversions.
"""
from __future__ import annotations

import re

from .llm import chat_json
from .pipeline import RULES, _lang, build_recipe
from .schema import Extracted, Idea, Ideas, Recipe
from .units import fmt
from .vault import list_recipes

STAPLES = "salt, black pepper, neutral oil, water"

IDEAS_SYSTEM = """You are a practical home cook. Propose dishes that can really be made from the user's list.
Prefer dishes where the listed ingredients are the main components. Each idea may need at most 3 extra
ingredients beyond the list and basic staples; list them in extra_needed. Make the ideas clearly different
from each other (e.g. a soup, a pan dish, a bake). Be realistic about time."""

RECIPE_SYSTEM = f"""You write reliable, tested-style home recipes.
Use ingredients from the user's list plus the staples; only use extras that were listed for the chosen idea.
Give exact amounts. Steps must be concrete: heat level, pan size, times in minutes, temperatures in °C,
doneness cues ("until golden, about 5 min"). 5-10 steps.
Since this is a new recipe, set original_quantity/original_unit equal to metric_quantity/metric_unit.
{RULES}
"""


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-ZäöüÄÖÜß]{3,}", s.lower())}


def _similar(items: list[str], k: int = 2) -> list[Recipe]:
    want = set().union(*(_words(i) for i in items)) if items else set()
    recipes, _ = list_recipes()
    scored = []
    for r in recipes:
        have = set().union(*(_words(i.name) for g in r.groups for i in g.items)) if r.groups else set()
        score = len(want & have)
        if score:
            scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:k]]


def _compact(r: Recipe) -> str:
    ings = "; ".join(f"{fmt(i.quantity)} {i.unit} {i.name}".strip() for g in r.groups for i in g.items)
    steps = " | ".join(r.steps)
    return f"### {r.title} (serves {r.servings})\nIngredients: {ings}\nSteps: {steps}"


def ideas(items: list[str], servings: int, max_minutes: int | None, wishes: str) -> list[Idea]:
    user = (
        f"{_lang()} (use the language of the list).\nMy ingredients:\n" + "\n".join(f"- {i}" for i in items)
        + f"\nStaples always available: {STAPLES}\nServings: {servings}\n"
        + (f"Max total time: {max_minutes} min\n" if max_minutes else "")
        + (f"Wishes: {wishes}\n" if wishes else "")
        + "Give 3 ideas."
    )
    return chat_json(Ideas, IDEAS_SYSTEM, user, temperature=0.7).ideas[:4]


def generate(items: list[str], idea: Idea, servings: int, wishes: str) -> Recipe:
    examples = _similar(items)
    ex_text = ("\n\nRecipes from my collection, match their style and level of detail:\n"
               + "\n\n".join(_compact(r) for r in examples)) if examples else ""
    user = (
        f"{_lang()} (use the language of the list).\nWrite the full recipe for: {idea.title} — {idea.summary}\n"
        f"Use these from my list: {', '.join(idea.uses)}\nAllowed extras: {', '.join(idea.extra_needed) or 'none'}\n"
        f"Staples: {STAPLES}\nMy whole list: {', '.join(items)}\nServings: exactly {servings}\n"
        + (f"Wishes: {wishes}\n" if wishes else "") + ex_text
    )
    ex: Extracted = chat_json(Extracted, RECIPE_SYSTEM, user, temperature=0.3)
    ex.servings = servings
    r = build_recipe(ex, source="generated")
    r.tags = list(dict.fromkeys(r.tags + ["generated"]))
    return r
