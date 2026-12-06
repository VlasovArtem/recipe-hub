"""Store approved recipe corrections locally and select examples for new drafts."""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .config import CFG
from .schema import Extracted

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Correction:
    request: str
    reviewer: str
    draft: Extracted
    corrected: Extracted

    def changes(self) -> list[str]:
        before, after = self.draft, self.corrected
        fields = (
            ("recipe details", (before.title, before.description, before.tags),
             (after.title, after.description, after.tags)),
            ("servings", before.servings, after.servings),
            ("timing", (before.prep_minutes, before.cook_minutes), (after.prep_minutes, after.cook_minutes)),
            ("ingredients or quantities", _amounts(before), _amounts(after)),
            ("steps", before.steps, after.steps),
            ("notes", before.notes, after.notes),
        )
        return [label for label, old, new in fields if old != new]


def _amounts(recipe: Extracted) -> list[tuple[str, float | None, str]]:
    return [(item.name.strip().casefold(), item.metric_quantity, item.metric_unit)
            for group in recipe.ingredient_groups for item in group.ingredients]


def _db_path() -> Path:
    return CFG.state_file.parent / "recipe-feedback.db"


def save(request_id: str, correction: Correction, recipe_path: str) -> None:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS corrections (
                request_id TEXT PRIMARY KEY, recipe_path TEXT NOT NULL, request TEXT NOT NULL,
                reviewer TEXT NOT NULL, draft TEXT NOT NULL, corrected TEXT NOT NULL,
                changes TEXT NOT NULL
            )
        """)
        con.execute("INSERT OR IGNORE INTO corrections VALUES (?, ?, ?, ?, ?, ?, ?)", (
            request_id, recipe_path, correction.request, correction.reviewer,
            correction.draft.model_dump_json(), correction.corrected.model_dump_json(),
            json.dumps(correction.changes()),
        ))


_COMMON_WORDS = set("the and with without only make cook recipe dinner lunch breakfast for minutes minute "
                    "ready please serving servings einen eine einer oder ohne und mit rezept minuten".split())


def _terms(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W\d_]{3,}", text.casefold()) if word not in _COMMON_WORDS}


def examples(request: str) -> str:
    path = _db_path()
    wanted = _terms(request)
    if not wanted or not path.is_file():
        return ""
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
            rows = con.execute(
                "SELECT request, corrected, changes FROM corrections ORDER BY rowid DESC LIMIT 100"
            ).fetchall()
    except sqlite3.Error:
        log.warning("Could not read recipe feedback", exc_info=True)
        return ""

    ranked = []
    seen = {" ".join(request.casefold().split())}
    for previous, corrected, changes in rows:
        key = " ".join(previous.casefold().split())
        terms = _terms(previous)
        overlap = wanted & terms
        if overlap and key not in seen:
            ranked.append((len(overlap) / len(wanted | terms), previous, corrected, changes))
            seen.add(key)

    examples = []
    for _, previous, corrected, changes in sorted(ranked, key=lambda row: row[0], reverse=True):
        try:
            recipe = Extracted.model_validate_json(corrected)
            changed_fields = json.loads(changes)
        except ValueError:
            log.warning("Skipped invalid recipe feedback", exc_info=True)
            continue
        example = {
            "request": previous[:350],
            "changes": changed_fields,
            "servings": recipe.servings,
            "minutes": [recipe.prep_minutes, recipe.cook_minutes],
            "ingredients": _amounts(recipe)[:14],
            "steps": [step[:180] for step in recipe.steps[:6]],
            "notes": [note[:180] for note in recipe.notes[:3]],
        }
        examples.append(example)
        if len(examples) == 2:
            break
    return json.dumps(examples, ensure_ascii=False) if examples else ""
