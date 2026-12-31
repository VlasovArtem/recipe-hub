"""Recipes typed in by hand: ingredients are parsed in code, the model only fixes grammar and splits the method.

Ingredient line grammar (docs/adr/0005-manual-recipe-entry.md):

    <amount> <unit> <name> [(<note>)]      150 g All-Purpose Flour (optionally gluten-free)
    to taste <name> [(<note>)]             to taste Salt

There is no free-form fallback: a line that does not match is reported and the recipe is not saved.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import settings, translations, vault
from .config import CFG
from .llm import LLMError, chat_json
from .markdown_io import render
from .pipeline import ConversionRejected, _lang, build_recipe, estimate_nutrition
from .settings import Routing
from .schema import Converted, Ing, IngGroup, ManualExtracted, RawIngredient, Recipe
from .units import MASS_G, VOLUME_ML, finalize, fmt, norm_unit
from .validate import Issue, errors, validate_text

log = logging.getLogger("recipehub.manual")

# unit as typed -> unit the form offers; count words all mean whole items
COUNT_UNITS = {"pcs", "pc", "piece", "pieces", "clove", "cloves", "slice", "slices", "sprig", "sprigs",
               "leaf", "leaves", "can", "cans"}
FORM_UNITS = ["g", "kg", "ml", "l", "tsp", "tbsp", "cup", "oz", "lb", "pcs", "clove", "pinch", "to taste"]
LIQUID_WORDS = re.compile(r"\b(water|milk|oil|stock|broth|wine|vinegar|juice|cream|beer|coffee|tea|soy sauce|sherry|rum|brandy)\b", re.I)
FRACTIONS = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8"}
AMOUNT = r"(?:\d+\s*[¼½¾⅓⅔⅛]|[¼½¾⅓⅔⅛]|\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?)"
LINE_RE = re.compile(rf"^(?P<q>{AMOUNT})\s*(?P<rest>.+)$")
BAD_CHARS = re.compile(r"[\[\]|#^<>`*_\\\x00-\x1f]")
MAX_INGREDIENTS = 80


@dataclass
class ParsedLine:
    line: str
    ok: bool
    ing: Ing | None = None
    display: str = ""
    error: str = ""

    def public(self) -> dict:
        return {"line": self.line, "ok": self.ok, "error": self.error, "display": self.display,
                "quantity": self.ing.quantity if self.ing else None, "unit": self.ing.unit if self.ing else "",
                "name": self.ing.name if self.ing else ""}


def _amount(text: str) -> float | None:
    text = text.strip()
    for sym, frac in FRACTIONS.items():
        text = re.sub(rf"(\d)\s*{sym}", rf"\1 {frac}", text).replace(sym, frac)
    try:
        total = 0.0
        for part in text.split():
            if "/" in part:
                a, b = part.split("/")
                total += int(a) / int(b)
            else:
                total += float(part.replace(",", "."))
        return total
    except (ValueError, ZeroDivisionError):
        return None


def _unit(rest: str) -> tuple[str, str] | None:
    """Split 'g All-Purpose Flour' into ('g', 'All-Purpose Flour'); the unit must be a known one."""
    words = rest.split(None, 2)
    if not words:
        return None
    tries = [(" ".join(words[:2]), 2)] if len(words) > 2 and words[0].lower().rstrip(".") == "fl" else []
    tries.append((words[0], 1))
    for cand, n in tries:
        u = norm_unit(cand)
        if u in MASS_G or u in VOLUME_ML or u == "pinch" or u in COUNT_UNITS:
            return u, " ".join(rest.split()[n:])
    return None


def _split_note(text: str) -> tuple[str, str] | str:
    """'Flour (sifted)' -> ('Flour', 'sifted'); returns an error message for a malformed bracket."""
    text = text.strip()
    if "(" not in text and ")" not in text:
        return text, ""
    m = re.fullmatch(r"([^()]+?)\s*\(([^()]+)\)", text)
    if not m:
        return "the note goes once at the end in brackets, for example: 150 g Flour (sifted)"
    return m.group(1).strip(), m.group(2).strip()


def _build(q: float | None, unit: str, name: str, note: str) -> Ing:
    liquid = bool(LIQUID_WORDS.search(name)) and "cheese" not in name.lower()
    if unit == "to taste":
        raw = RawIngredient(name=name, note=note, original_quantity=None, original_unit=None, kind="seasoning",
                            metric_quantity=None, metric_unit="to taste")
    elif unit in COUNT_UNITS:
        raw = RawIngredient(name=name, note=note, original_quantity=q, original_unit=None, kind="countable",
                            metric_quantity=q, metric_unit="pcs")
    elif unit == "pinch":
        raw = RawIngredient(name=name, note=note, original_quantity=q, original_unit="pinch", kind="seasoning",
                            metric_quantity=q, metric_unit="pinch")
    else:
        raw = RawIngredient(name=name, note=note, original_quantity=q, original_unit=unit,
                            kind="liquid" if liquid else "solid", metric_quantity=None,
                            metric_unit="ml" if liquid else "g")
    return finalize(raw)


def parse_line(line: str) -> ParsedLine:
    text = " ".join(line.split())
    if not text:
        return ParsedLine(line, False, error="empty line")
    if BAD_CHARS.search(text):
        return ParsedLine(line, False, error="remove these characters: [ ] | # ^ < > ` * _ \\")
    if text.lower().startswith("to taste "):
        unit, q, rest = "to taste", None, text[9:]
    else:
        m = LINE_RE.match(text)
        if not m:
            return ParsedLine(line, False, error="start with an amount and a unit, for example: 150 g Flour (sifted)")
        q = _amount(m.group("q"))
        if q is None or not 0 < q < 100000:
            return ParsedLine(line, False, error=f"cannot read the amount {m.group('q')!r}")
        found = _unit(m.group("rest"))
        if not found:
            return ParsedLine(line, False, error="unknown unit after the amount; use g, kg, ml, l, tsp, tbsp, cup, oz, lb, pcs, clove or pinch")
        unit, rest = found
    split = _split_note(rest)
    if isinstance(split, str):
        return ParsedLine(line, False, error=split)
    name, note = split
    if not name or len(name) > 80 or len(note) > 120:
        return ParsedLine(line, False, error="give a name of up to 80 characters and a note of up to 120")
    ing = _build(q, unit, name, note)
    shown = ing.unit if ing.unit != "pcs" else "×"
    display = (f"{ing.name}, to taste" if ing.unit == "to taste"
               else f"{fmt(ing.quantity, unit=ing.unit)} {shown} {ing.name}".strip())
    return ParsedLine(line, True, ing, display)


def parse_lines(lines: list[str]) -> list[ParsedLine]:
    return [parse_line(l) for l in lines if l.strip()]


def split_text(text: str) -> list[str]:
    return [l.strip(" \t-*•") for l in text.splitlines() if l.strip(" \t-*•")]


# ------------------------------------------------------------------ the model's part

MANUAL_SYSTEM = """You tidy a recipe that a person typed in. The ingredient list is already final and is not yours to change.
From the typed method and notes you produce the title, a one-sentence description, servings, prep and cook minutes,
tags, group, steps and notes.
Correct spelling, grammar, capitalization and punctuation in everything you write: the title, description, steps and notes.
Fix the language only. Never change the meaning, an amount, a time, a temperature, an ingredient or a link, and never add a
step, time or temperature the person did not give. If there is no method, return no steps.
In the steps write amounts in the metric units of the ingredient list ("6 g salt"), as the list gives them. Temperatures in °C.
If servings are not stated, estimate a sensible number. Soaking, resting, proofing and chilling are not prep or cook time.
Split the method so each step has one main action. Tags: 2-5 short lowercase words. Group: one short category like
Breakfast, Mains, Soups, Salads, Sides, Desserts, Baking, Snacks or Drinks.
Keep tips, variations, every markdown link, every [[wikilink]] and every image embed exactly as written in notes.
For every step, put in step_sources the exact words of the typed method it comes from, copied character for
character with the mistakes left in (they are used to check that nothing was invented)."""


def original_text(title: str, servings: int | None, lines: list[str], method: str, notes: str) -> str:
    parts = [title.strip()]
    if servings:
        parts.append(f"Servings: {servings}")
    parts += ["", "Ingredients", *[parse_line(l).display or l for l in lines], ""]
    if method.strip():
        parts += ["Method", method.strip(), ""]
    if notes.strip():
        parts += ["Notes", notes.strip(), ""]
    return "\n".join(parts)


def _check(ex: ManualExtracted, items: list[Ing], text: str, servings: int | None) -> tuple[Recipe, list[Issue]]:
    conv = Converted(is_recipe=True, ingredient_groups=[], **ex.model_dump())
    r = build_recipe(conv, source="", include_nutrition=False)
    if servings:
        r.servings = servings
    r.groups = [IngGroup(title="", items=items)]
    r.source = "[[original]]"
    return r, validate_text(render(r), original=text, step_quotes=ex.step_sources)


def convert(title: str, servings: int | None, items: list[Ing], text: str, course: str,
            route: Routing | None = None) -> Recipe:
    user = (f"{_lang()}\nCourse folder: {course or 'none'}\n\n"
            "--- RECIPE START ---\n" + text + "\n--- RECIPE END ---")
    route = route or settings.routing()
    issues: list[Issue] = []
    backend_error: LLMError | None = None
    for backend in route.conversion:
        prompt = user
        for attempt in (1, 2):
            try:
                ex = chat_json(ManualExtracted, MANUAL_SYSTEM, prompt, temperature=0, backend=backend,
                               model=route.model_for(backend))
            except LLMError as e:
                backend_error = e
                issues = [Issue("LLM", "error", str(e))]
                break
            r, issues = _check(ex, items, text, servings)
            if not errors(issues):
                for i in issues:
                    log.info("%s: %s", title, i)
                r.source = ""
                return r
            log.warning("%s: %s attempt %d failed: %s", title, backend, attempt, "; ".join(str(i) for i in errors(issues)))
            prompt = (user + "\n\nYour previous answer broke these rules. Fix exactly these and change nothing else:\n"
                      + "\n".join(f"- {i.message}" for i in errors(issues)))
    if backend_error is not None:
        raise backend_error  # a backend failure is not a verdict on the text
    raise ConversionRejected(issues)


# ------------------------------------------------------------------ saving

def course_dir(course: str) -> Path:
    """An existing course folder inside the recipes folder; underscore and dot folders are not courses."""
    rel = Path(course.strip().strip("/")) if course.strip() else Path()
    if any(part in ("", ".", "..") or part.startswith((".", "_")) for part in rel.parts) and rel.parts:
        raise ValueError("bad course")
    p = (CFG.recipes_dir / rel).resolve()
    root = CFG.recipes_dir.resolve()
    if p != root and root not in p.parents:
        raise ValueError("bad course")
    if not p.is_dir():
        raise ValueError("this course folder does not exist")
    return p


def list_courses() -> list[str]:
    out = []
    root = CFG.recipes_dir
    for p in sorted(root.glob("*/")) if root.is_dir() else []:
        if p.is_dir() and not p.name.startswith((".", "_")):
            out.append(p.name)
            out += [f"{p.name}/{c.name}" for c in sorted(p.glob("*/")) if c.is_dir() and not c.name.startswith((".", "_"))]
    return out


def add_recipe(title: str, course: str, lines: list[str], method: str, notes: str, servings: int | None,
               stage=lambda name: None, route: Routing | None = None) -> str:
    """Convert and save; the typed text goes to the originals folder first. Returns the new note's path."""
    route = route or settings.routing()
    title = title.strip()
    if not title or len(title) > 120:
        raise ValueError("Give the recipe a title of up to 120 characters.")
    folder = course_dir(course)
    parsed = parse_lines(lines)
    if not parsed:
        raise ValueError("Add at least one ingredient.")
    if len(parsed) > MAX_INGREDIENTS:
        raise ValueError(f"At most {MAX_INGREDIENTS} ingredients.")
    bad = [p for p in parsed if not p.ok]
    if bad:
        raise ValueError("; ".join(f"{p.line!r}: {p.error}" for p in bad[:5]))
    if len(method) > 20000 or len(notes) > 5000:
        raise ValueError("The method or notes are too long.")
    items = [p.ing for p in parsed]
    text = original_text(title, servings, [p.line for p in parsed], method, notes)
    stage("converting")
    recipe = convert(title, servings, items, text, course, route)
    if not recipe.group and course:
        recipe.group = course.split("/")[0]
    stage("saving")
    try:
        recipe.nutrition = estimate_nutrition(recipe, route)
    except LLMError as e:
        log.warning("Nutrition for %s failed: %s", title, e)
    recipe.converted = dt.date.today().isoformat()
    root = CFG.recipes_dir.resolve()
    sub = "" if folder == root else folder.relative_to(root).as_posix()
    original = CFG.originals_dir / sub / f"{vault.safe_filename(recipe.title)}.md"
    n = 2
    while original.exists():
        original = original.with_name(f"{vault.safe_filename(recipe.title)} ({n}).md")
        n += 1
    vault.write_atomic(original, text)
    recipe.source = f"[[{original.relative_to(CFG.vault_dir).with_suffix('').as_posix()}]]"
    try:
        key = vault.save_new(recipe, sub)
    except OSError:
        os.remove(original)
        raise
    if CFG.auto_translate:
        stage("translating")
        saved = vault.load_recipe(vault.resolve(key))
        try:
            if saved:
                translations.translate_and_save(saved, "ru", route=route)
        except Exception as e:  # noqa: BLE001 - the recipe is saved; translation can be run later
            log.warning("Auto-translation failed for %s: %s", key, e)
    vault.event(f"Added “{key}” by hand")
    return key
