"""Evaluate local recipe drafts against a fixed set of explicit constraints."""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from statistics import median
from time import monotonic

from .config import CFG
from .generator import _prepare_request_recipe, draft_recipe
from .llm import LLMError
from .schema import Extracted
from .validate import SMALL_TBSP_AMOUNT


@dataclass(frozen=True)
class Case:
    request: str
    servings: int
    minutes: int
    required: tuple[str, ...]
    excluded: tuple[str, ...]


CASES = {
    "chickpeas": Case(
        "A dairy-free chickpea and spinach dinner for two in 30 minutes. Use no coconut milk.",
        2, 30, ("chickpea", "spinach"), ("milk", "butter", "cream", "cheese", "yogurt", "ghee"),
    ),
    "quick-eggs": Case(
        "A spinach and egg breakfast for one, ready within 15 minutes. No bread.",
        1, 15, ("spinach", "egg"), ("bread", "toast", "baguette"),
    ),
    "lentils": Case(
        "A lentil and carrot soup for four in 40 minutes. No celery, including in the stock.",
        4, 40, ("lentil", "carrot"), ("celery", "celeriac"),
    ),
    "no-oven": Case(
        "A flatbread for two from flour and yogurt, ready in 25 minutes. Cook it on the stovetop. No oven or yeast.",
        2, 25, ("flour", "yogurt"), ("yeast",),
    ),
    "noodles": Case(
        "Rice noodles with tofu and broccoli for three in 25 minutes. No peanuts or peanut oil.",
        3, 25, ("rice noodle", "tofu", "broccoli"), ("peanut", "groundnut"),
    ),
}

_NON_METRIC = re.compile(
    r"\d\s*(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|ounces?|oz|pounds?|lbs?)\b|\d\s*°\s*F\b", re.I
)


def _contains(phrase: str, text: str) -> bool:
    return bool(re.search(rf"\b{re.escape(phrase)}(?:s|es)?\b", text, re.I))


def check_draft(name: str, draft: Extracted) -> dict[str, bool]:
    case = CASES[name]
    ingredients = "\n".join(f"{item.name} {item.note}" for group in draft.ingredient_groups
                            for item in group.ingredients)
    steps = "\n".join(draft.steps)
    cooking_text = ingredients + "\n" + steps
    try:
        _prepare_request_recipe(draft.model_copy(deep=True), reviewed=True)
    except LLMError:
        complete = False
    else:
        complete = True
    checks = {
        "complete_with_amounts": complete,
        "servings": draft.servings == case.servings,
        "declared_time": (draft.prep_minutes is not None and draft.cook_minutes is not None
                          and draft.prep_minutes >= 0 and draft.cook_minutes >= 0
                          and 0 < draft.prep_minutes + draft.cook_minutes <= case.minutes),
        "required_ingredients": all(_contains(word, ingredients) for word in case.required),
        "excluded_ingredients": not any(_excluded_mention(word, cooking_text) for word in case.excluded),
        "metric_steps": not _NON_METRIC.search(SMALL_TBSP_AMOUNT.sub("", steps)),
        "step_amounts_within_listed_totals": not _exceeds_listed_amount(draft, steps),
    }
    if name == "no-oven":
        checks["stovetop"] = not _contains("oven", steps)
    return checks


def _excluded_mention(phrase: str, text: str) -> bool:
    # Explicit exclusions such as "use stock without celery" are compatible with the request.
    text = re.sub(rf"\b(?:no|without|omit|skip|avoid)\s+{re.escape(phrase)}(?:s|es)?\b", "", text, flags=re.I)
    return _contains(phrase, text)


def _exceeds_listed_amount(draft: Extracted, steps: str) -> bool:
    totals: dict[tuple[str, str], float] = {}
    for group in draft.ingredient_groups:
        for item in group.ingredients:
            if item.metric_quantity is not None and item.metric_quantity > 0 and item.metric_unit != "to taste":
                key = (item.name.strip().casefold(), item.metric_unit)
                totals[key] = totals.get(key, 0) + item.metric_quantity
    for (name, unit), total in totals.items():
        pattern = rf"(?<![\w/.,-])(\d+(?:[.,]\d+)?)\s*{unit}\s+(?:of\s+)?{re.escape(name)}\b"
        if any(float(amount.replace(",", ".")) > total for amount in re.findall(pattern, steps, re.I)):
            return True
    return False


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, action="append", help="Run a case. Repeat to select several.")
    parser.add_argument("--list", action="store_true", help="List the fixed cases without running Ollama.")
    parser.add_argument("--examples", action="store_true", help="Use approved examples for comparison to the baseline.")
    args = parser.parse_args(argv)
    if args.list:
        print(json.dumps({name: case.request for name, case in CASES.items()}, indent=2))
        return 0

    results = []
    for name in dict.fromkeys(args.case or CASES):
        print(f"Drafting {name} with {CFG.model}…", file=sys.stderr, flush=True)
        start = monotonic()
        try:
            draft = draft_recipe(CASES[name].request, use_examples=args.examples, language="English", backend="ollama", model=CFG.model)
        except LLMError as error:
            result = {"case": name, "passed": False, "error": str(error)}
        else:
            checks = check_draft(name, draft)
            result = {"case": name, "passed": all(checks.values()), "checks": checks}
        result["seconds"] = round(monotonic() - start, 1)
        results.append(result)
    passed = sum(result["passed"] for result in results)
    print(json.dumps({
        "model": CFG.model, "thinking": CFG.recipe_think, "examples_enabled": args.examples,
        "passed": passed, "total": len(results),
        "median_seconds": median(result["seconds"] for result in results), "results": results,
    }, indent=2))
    return int(passed != len(results))
