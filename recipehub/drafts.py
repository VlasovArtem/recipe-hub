"""Persistent recipe drafts and section decisions."""
from __future__ import annotations

import logging
import math
import sqlite3
import threading
from contextlib import closing, contextmanager
from typing import Literal

from pydantic import BaseModel, Field

from . import feedback, settings, units, vault
from .config import CFG
from .markdown_io import render
from .pipeline import build_recipe, calculate_nutrition
from .schema import Extracted, ImprovedRecipe, RawGroup, RawIngredient, Recipe, ReviewNotes
from .validate import errors, validate_text

log = logging.getLogger(__name__)

Section = Literal["details", "ingredients", "steps", "notes"]
Decision = Literal["approve", "decline", "edit"]
SECTIONS: dict[Section, tuple[str, ...]] = {
    "details": ("title", "description", "servings", "prep_min", "cook_min", "tags"),
    "ingredients": ("groups",),
    "steps": ("steps", "step_notes"),
    "notes": ("notes",),
}


class Draft(BaseModel):
    id: str
    request: str
    original_raw: Extracted
    original: Recipe
    recipe: Recipe
    suggested: Recipe | None = None
    reviewer: str | None = None
    review_notes: ReviewNotes | None = None
    review_error: str | None = None
    decisions: dict[Section, Decision] = Field(default_factory=dict)
    revision: int = 0
    language: Literal["en", "ru"] = "en"

    def pending(self) -> list[Section]:
        if self.suggested is None:
            return []
        return [section for section, fields in SECTIONS.items() if section not in self.decisions
                and any(getattr(self.original, field) != getattr(self.suggested, field) for field in fields)]

    def public(self) -> dict:
        return self.model_dump(exclude={"original_raw"}) | {"pending": self.pending()}


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


@contextmanager
def _db(*, write: bool = False):
    path = CFG.state_file.parent / "recipe-drafts.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, approved_path TEXT
            )
        """)
        if write:
            con.execute("BEGIN IMMEDIATE")
        yield con


def create(draft: Draft) -> None:
    with _db(write=True) as con:
        con.execute("INSERT INTO drafts (id, payload) VALUES (?, ?)", (draft.id, draft.model_dump_json()))


def count_open() -> int:
    with _db() as con:
        return con.execute("SELECT COUNT(*) FROM drafts WHERE approved_path IS NULL").fetchone()[0]


def list_open() -> list[dict]:
    with _db() as con:
        rows = con.execute("SELECT payload FROM drafts WHERE approved_path IS NULL ORDER BY rowid DESC").fetchall()
    drafts = [Draft.model_validate_json(data) for (data,) in rows]
    return [{"id": draft.id, "title": draft.recipe.title, "reviewer": draft.reviewer,
             "improvement": bool(draft.original.path),
             "pending": len(draft.pending())} for draft in drafts]


def _get(con: sqlite3.Connection, draft_id: str) -> tuple[Draft, str | None]:
    row = con.execute("SELECT payload, approved_path FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    if row is None:
        raise Missing("Draft not found.")
    return Draft.model_validate_json(row[0]), row[1]


def get(draft_id: str) -> tuple[Draft, str | None]:
    with _db() as con:
        return _get(con, draft_id)


def _check_open(draft: Draft, path: str | None, revision: int) -> None:
    if path:
        raise Conflict("This draft has already been approved.")
    if revision != draft.revision:
        raise Conflict("This draft changed. Reload it to see the latest version.")


def decide(draft_id: str, revision: int, section: Section, decision: Decision, edited: Recipe | None) -> Draft:
    with _db(write=True) as con:
        draft, path = _get(con, draft_id)
        _check_open(draft, path, revision)
        if decision == "edit":
            if edited is None:
                raise ValueError("Provide the corrected section.")
            version = edited.model_copy(deep=True)
            for group in version.groups:
                group.items = [units.to_metric(item, small_solids_in_tbsp=True) for item in group.items]
        elif decision == "approve":
            version = draft.suggested or draft.recipe
        else:
            version = draft.original
        for field in SECTIONS[section]:
            setattr(draft.recipe, field, getattr(version, field))
        draft.decisions[section] = decision
        draft.revision += 1
        con.execute("UPDATE drafts SET payload = ? WHERE id = ?", (draft.model_dump_json(), draft_id))
    return draft


def discard(draft_id: str, revision: int) -> None:
    with _db(write=True) as con:
        draft, path = _get(con, draft_id)
        _check_open(draft, path, revision)
        con.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))


def _validate(recipe: Recipe, *, original: Recipe | None = None) -> None:
    if not recipe.title.strip() or recipe.servings < 1:
        raise ValueError("Enter a title and at least one serving.")
    if any(value is not None and value < 0 for value in (recipe.prep_min, recipe.cook_min)):
        raise ValueError("Prep and cooking times must be zero or more.")
    recipe.step_notes = ([note.strip() for note in recipe.step_notes] + [""] * len(recipe.steps))[:len(recipe.steps)]
    if not any(recipe.step_notes):
        recipe.step_notes = []
    if not any(step.strip() for step in recipe.steps):
        raise ValueError("The recipe needs at least one cooking step.")
    items = [item for group in recipe.groups for item in group.items]
    if not items:
        raise ValueError("Add at least one ingredient.")
    original_items = {
        (item.name, item.quantity, item.unit) for group in original.groups for item in group.items
    } if original else set()
    for item in items:
        if (item.name, item.quantity, item.unit) in original_items:
            continue
        if not item.name.strip() or item.unit not in ("g", "ml", "pcs", "pinch", "tbsp", "to taste"):
            raise ValueError("Each ingredient needs a name and a valid unit.")
        if item.unit == "to taste":
            item.quantity = None
        elif item.quantity is None or not math.isfinite(item.quantity) or item.quantity <= 0:
            raise ValueError(f"Enter a positive amount for {item.name}.")
        elif item.unit == "tbsp" and item.quantity >= 1:
            raise ValueError(f"Use grams for {item.name}; tbsp is for amounts below 1.")
    if original:
        if recipe.bread:
            existing = {group.title for group in recipe.groups}
            required = set(recipe.bread.mix_groups)
            if recipe.bread.levain_group:
                required.add(recipe.bread.levain_group)
            if missing := required - existing:
                raise ValueError("Keep the ingredient groups referenced by the bread formula: " + ", ".join(sorted(missing)))
        if issues := errors(validate_text(render(recipe))):
            raise ValueError("Recipe validation failed. " + " ".join(issue.message for issue in issues))


def build_improvement(raw: ImprovedRecipe, original: Recipe) -> Recipe:
    recipe = build_recipe(raw, source="generated", include_nutrition=False)
    recipe.group = original.group
    recipe.bread = original.bread
    recipe.pizza = original.pizza
    if raw.step_notes and len(raw.step_notes) != len(raw.steps):
        raise ValueError("Each cooking step needs a matching step-note entry.")
    recipe.step_notes = [note for step, note in zip(raw.steps, raw.step_notes) if step.strip()]
    # Keep amounts that the model copied as-is, even if a generated amount would be normalized differently.
    original_items = {(item.name, item.quantity, item.unit) for group in original.groups for item in group.items}
    for group, raw_group in zip(recipe.groups, (g for g in raw.ingredient_groups if g.ingredients)):
        for i, (item, raw_item) in enumerate(zip(group.items, raw_group.ingredients)):
            amount = (item.name, raw_item.metric_quantity, raw_item.metric_unit)
            if amount in original_items:
                group.items[i] = item.model_copy(update={"quantity": amount[1], "unit": amount[2]})
    _validate(recipe, original=original)
    return recipe


def _final_extract(draft: Draft) -> Extracted:
    recipe = draft.recipe
    kinds = {"g": "solid", "tbsp": "solid", "ml": "liquid", "pcs": "countable",
             "pinch": "seasoning", "to taste": "seasoning"}
    return Extracted(
        is_recipe=True, title=recipe.title, description=recipe.description, servings=recipe.servings,
        prep_minutes=recipe.prep_min, cook_minutes=recipe.cook_min, tags=recipe.tags,
        ingredient_groups=[RawGroup(title=group.title, ingredients=[
            RawIngredient(name=item.name, note="", original_quantity=item.quantity, original_unit=item.unit,
                          kind=kinds.get(item.unit, "solid"), metric_quantity=item.quantity,
                          metric_unit=item.unit if item.unit in kinds else "g")
            for item in group.items
        ]) for group in recipe.groups], steps=recipe.steps, notes=recipe.notes,
    )


def _background_translate(recipe: Recipe, target_lang: str, route: settings.Routing | None = None) -> None:
    try:
        from . import translations

        translations.translate_and_save(recipe, target_lang=target_lang, route=route or settings.routing())
    except Exception:
        log.exception("Background translation failed for %s", recipe.path)


def approve(draft_id: str, revision: int, learn: bool = False) -> dict:
    draft, path = get(draft_id)
    if path is None:
        route = settings.routing()  # one route for everything this approval translates
        _check_open(draft, path, revision)
        if draft.pending():
            raise Conflict("Resolve the review suggestions before approving the recipe.")
        original = draft.original if draft.original.path else None
        final = draft.recipe.model_copy(deep=True)
        if original:
            final.source = "generated"
        _validate(final, original=original)
        ru_recipe: Recipe | None = None
        if draft.language == "ru":
            from . import translations

            ru_recipe = final.model_copy(deep=True)
            en_data = translations.translate_recipe(final, target_lang="en", route=route)
            to_save = translations.apply_translation(final, en_data)
        else:
            to_save = final
        calculate_nutrition(to_save)
        saved_now = False
        with _db(write=True) as con:
            current, path = _get(con, draft_id)
            if path is None:
                _check_open(current, path, revision)
                subfolder = original.path.rpartition("/")[0] if original else ""
                path = vault.save_new(to_save, subfolder)
                con.execute("UPDATE drafts SET approved_path = ? WHERE id = ?", (path, draft_id))
                vault.event(f"Approved draft “{path}”")
                saved_now = True
            draft = current
        if saved_now and path is not None:
            if ru_recipe is not None:
                from . import translations

                en_hash = translations.source_hash(to_save)
                translations.save_translation(
                    path, "ru", en_hash, translations.recipe_to_translation_dict(ru_recipe)
                )
            elif CFG.auto_translate:
                final_with_path = to_save.model_copy(update={"path": path})
                threading.Thread(
                    target=_background_translate,
                    args=(final_with_path, "ru", route),
                    daemon=True,
                ).start()
    result = {"path": path}
    if learn and any(getattr(draft.recipe, field) != getattr(draft.original, field)
                     for fields in SECTIONS.values() for field in fields):
        correction = feedback.Correction(draft.request, draft.reviewer or "Author", draft.original_raw, _final_extract(draft))
        if correction.changes():
            try:
                feedback.save(draft.id, correction, path)
            except (OSError, sqlite3.Error):
                result["feedback_saved"] = False
            else:
                result["feedback_saved"] = True
    return result
