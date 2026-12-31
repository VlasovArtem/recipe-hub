"""SQLite-backed multilingual recipe translations, glossary cache, and LLM translation engine."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel

from . import settings
from .config import CFG
from .llm import LLMError, chat_json
from .schema import Ing, IngGroup, Recipe

log = logging.getLogger("recipehub.translations")

SCHEMA_VERSION = 1
_initialized_dbs: set[str] = set()
_init_lock = threading.Lock()

# ------------------------------------------------------------------ static EN <-> RU dictionaries

GROUP_TRANSLATIONS: dict[str, str] = {
    "Breakfast": "Завтраки",
    "Mains": "Основные блюда",
    "Soups": "Супы",
    "Salads": "Салаты",
    "Sides": "Гарниры",
    "Desserts": "Десерты",
    "Baking": "Выпечка",
    "Bread": "Хлеб",
    "Pizza": "Пицца",
    "Snacks": "Закуски",
    "Drinks": "Напитки",
}

SECTION_TRANSLATIONS: dict[str, str] = {
    "Before baking": "До выпечки",
    "After baking": "После выпечки",
    "Dough": "Тесто",
    "Levain": "Закваска",
    "Sauce": "Соус",
    "Filling": "Начинка",
    "Topping": "Топпинг",
    "Dressing": "Заправка",
    "Marinade": "Маринад",
    "Garnish": "Украшение",
}

TAG_TRANSLATIONS: dict[str, str] = {
    "recipe": "рецепт",
    "pizza": "пицца",
    "classic": "классика",
    "vegan": "веган",
    "vegetarian": "вегетарианское",
    "quick": "быстро",
    "spicy": "острое",
    "white": "белая",
    "sweet-salty": "сладко-солёное",
    "bold": "яркое",
    "italian": "итальянская",
    "german": "немецкая",
    "seafood": "морепродукты",
    "dairy-free": "без молочного",
    "generated": "сгенерировано",
    "bread": "хлеб",
    "sourdough": "на закваске",
    "dough": "тесто",
    "breakfast": "завтрак",
    "sweet": "сладкое",
    "veggie": "овощное",
}


def _build_lookup(mapping: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    fwd = {k.strip().casefold(): v for k, v in mapping.items()}
    rev = {v.strip().casefold(): k for k, v in mapping.items()}
    return fwd, rev


_STATIC_MAPS: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "group": _build_lookup(GROUP_TRANSLATIONS),
    "section": _build_lookup(SECTION_TRANSLATIONS),
    "tag": _build_lookup(TAG_TRANSLATIONS),
}


def _static_lookup(norm_key: str, lang: str, kind: str) -> str | None:
    pair = _STATIC_MAPS.get(kind)
    if pair is None:
        return None
    fwd, rev = pair
    if lang == "ru":
        return fwd.get(norm_key)
    if lang == "en":
        return rev.get(norm_key)
    return None


# ------------------------------------------------------------------ database

def db_path() -> Path:
    return CFG.state_file.parent / "recipe-translations.db"


def reset_init_cache() -> None:
    """Clear schema-init cache (useful in tests that swap STATE_DIR)."""
    with _init_lock:
        _initialized_dbs.clear()


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    con = sqlite3.connect(path, timeout=30.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 5000")
    return con


def _create_tables(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS recipe_translations (
            path TEXT NOT NULL,
            lang TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            title TEXT NOT NULL,
            group_name TEXT NOT NULL,
            description TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            groups_json TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            notes_json TEXT NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (path, lang)
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS recipe_translations_fts USING fts5(
            path UNINDEXED,
            lang UNINDEXED,
            title,
            group_name,
            description,
            tags,
            ingredients,
            tokenize='unicode61 remove_diacritics 2'
        );

        CREATE TABLE IF NOT EXISTS translation_glossary (
            source_text TEXT NOT NULL,
            lang TEXT NOT NULL,
            kind TEXT NOT NULL,
            translated_text TEXT NOT NULL,
            PRIMARY KEY (source_text, lang, kind)
        );
    """)


def _ensure_schema(con: sqlite3.Connection) -> None:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        _create_tables(con)
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    else:
        _create_tables(con)


@contextmanager
def _open(write: bool = False):
    con = _connect()
    try:
        path_key = str(db_path())
        with _init_lock:
            if path_key not in _initialized_dbs:
                _ensure_schema(con)
                con.commit()
                _initialized_dbs.add(path_key)
        if write:
            con.execute("BEGIN IMMEDIATE")
        yield con
        if write:
            con.commit()
    except Exception:
        if write and con.in_transaction:
            con.rollback()
        raise
    finally:
        con.close()


# ------------------------------------------------------------------ hashing & glossary

def source_hash(recipe: Recipe) -> str:
    """Deterministic SHA-256 hex digest of translatable text fields only."""
    payload = {
        "title": recipe.title,
        "group": recipe.group,
        "description": recipe.description,
        "tags": list(recipe.tags),
        "groups": [
            {"title": g.title, "items": [i.name for i in g.items]}
            for g in recipe.groups
        ],
        "steps": list(recipe.steps),
        "notes": list(recipe.notes),
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def lookup_glossary(texts: list[str], lang: str, kind: str) -> dict[str, str]:
    """Look up normalized keys (text.strip().casefold()) in static dicts then translation_glossary."""
    result: dict[str, str] = {}
    remaining: list[str] = []
    seen: set[str] = set()

    for t in texts:
        key = t.strip().casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        static_hit = _static_lookup(key, lang, kind)
        if static_hit is not None:
            result[key] = static_hit
        else:
            remaining.append(key)

    if not remaining:
        return result

    placeholders = ",".join("?" for _ in remaining)
    with _open(write=False) as con:
        rows = con.execute(
            f"SELECT source_text, translated_text FROM translation_glossary "
            f"WHERE lang = ? AND kind = ? AND source_text IN ({placeholders})",
            [lang, kind, *remaining],
        ).fetchall()
    for row in rows:
        result[row["source_text"]] = row["translated_text"]
    return result


def save_glossary(entries: list[tuple[str, str, str, str]]) -> None:
    """Upsert (source_text, lang, kind, translated_text) entries into translation_glossary."""
    cleaned: list[tuple[str, str, str, str]] = []
    for src, lang, kind, dst in entries:
        src_norm = src.strip().casefold()
        dst_clean = dst.strip()
        if src_norm and dst_clean:
            cleaned.append((src_norm, lang, kind, dst_clean))
    if not cleaned:
        return
    with _open(write=True) as con:
        con.executemany(
            """
            INSERT INTO translation_glossary (source_text, lang, kind, translated_text)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(source_text, lang, kind) DO UPDATE SET
                translated_text = excluded.translated_text
            """,
            cleaned,
        )


# ------------------------------------------------------------------ LLM translation

class TranslatedRecipeFields(BaseModel):
    title: str
    description: str
    tags: list[str]
    group_titles: list[str]
    ingredient_names: list[str]
    steps: list[str]
    notes: list[str]


class TranslatedBatch(BaseModel):
    items: list[TranslatedRecipeFields]


_LANG_NAMES = {
    "ru": "Russian",
    "en": "English",
}


def _system_prompt(target_lang: str, is_batch: bool = False) -> str:
    lang_name = _LANG_NAMES.get(target_lang, target_lang)
    batch_note = (
        "You will receive a JSON array of recipes under `items`. "
        "Return `items` with the exact same length and order.\n"
        if is_batch
        else ""
    )
    return (
        f"You are a professional culinary translator translating recipes into {lang_name}.\n"
        f"{batch_note}"
        "Rules:\n"
        "1. Translate naturally using authentic culinary terminology.\n"
        "2. Preserve exact array lengths and order for `tags`, `group_titles`, `ingredient_names`, `steps`, and `notes`.\n"
        "3. Preserve all numbers, temperatures, and units inside `steps` and `notes`.\n"
        "4. Preserve Obsidian wikilinks `[[...]]`, embeds `![[...]]`, and markdown links `[text](url)` in `notes`.\n"
        "5. Return only valid JSON matching the schema."
    )


def _prepare_recipe_payload(recipe: Recipe, target_lang: str) -> dict:
    """Pre-resolve known group, tags, group_titles, and ingredient_names from static dicts + glossary."""
    group_name = ""
    if recipe.group.strip():
        grp_map = lookup_glossary([recipe.group], target_lang, "group")
        group_name = grp_map.get(recipe.group.strip().casefold(), recipe.group)

    tag_map = lookup_glossary(recipe.tags, target_lang, "tag")
    unseen_tags = [t for t in recipe.tags if t.strip().casefold() not in tag_map]

    raw_group_titles = [g.title for g in recipe.groups if g.title.strip()]
    section_map = lookup_glossary(raw_group_titles, target_lang, "section")
    unseen_group_titles = [
        t for t in raw_group_titles if t.strip().casefold() not in section_map
    ]

    all_ing_names = [item.name for g in recipe.groups for item in g.items]
    ing_map = lookup_glossary(all_ing_names, target_lang, "ingredient")
    unseen_ings = [n for n in all_ing_names if n.strip().casefold() not in ing_map]

    return {
        "group_name": group_name,
        "tag_map": tag_map,
        "unseen_tags": unseen_tags,
        "section_map": section_map,
        "unseen_group_titles": unseen_group_titles,
        "ing_map": ing_map,
        "unseen_ings": unseen_ings,
        "llm_input": {
            "title": recipe.title,
            "description": recipe.description,
            "tags": unseen_tags,
            "group_titles": unseen_group_titles,
            "ingredient_names": unseen_ings,
            "steps": list(recipe.steps),
            "notes": list(recipe.notes),
        },
    }


def _validate_and_assemble(
    recipe: Recipe,
    prep: dict,
    translated: TranslatedRecipeFields,
    target_lang: str,
) -> dict:
    """Validate 1:1 array lengths, update glossary with new terms, and build the translation dict."""
    if len(translated.tags) != len(prep["unseen_tags"]):
        raise ValueError(
            f"tags length mismatch: expected {len(prep['unseen_tags'])}, got {len(translated.tags)}"
        )
    if len(translated.group_titles) != len(prep["unseen_group_titles"]):
        raise ValueError(
            f"group_titles length mismatch: expected {len(prep['unseen_group_titles'])}, got {len(translated.group_titles)}"
        )
    if len(translated.ingredient_names) != len(prep["unseen_ings"]):
        raise ValueError(
            f"ingredient_names length mismatch: expected {len(prep['unseen_ings'])}, got {len(translated.ingredient_names)}"
        )
    if len(translated.steps) != len(recipe.steps):
        raise ValueError(
            f"steps length mismatch: expected {len(recipe.steps)}, got {len(translated.steps)}"
        )
    if len(translated.notes) != len(recipe.notes):
        raise ValueError(
            f"notes length mismatch: expected {len(recipe.notes)}, got {len(translated.notes)}"
        )

    glossary_updates: list[tuple[str, str, str, str]] = []

    tag_map = dict(prep["tag_map"])
    for src, dst in zip(prep["unseen_tags"], translated.tags):
        key = src.strip().casefold()
        tag_map[key] = dst
        glossary_updates.append((src, target_lang, "tag", dst))

    section_map = dict(prep["section_map"])
    for src, dst in zip(prep["unseen_group_titles"], translated.group_titles):
        key = src.strip().casefold()
        section_map[key] = dst
        glossary_updates.append((src, target_lang, "section", dst))

    ing_map = dict(prep["ing_map"])
    for src, dst in zip(prep["unseen_ings"], translated.ingredient_names):
        key = src.strip().casefold()
        ing_map[key] = dst
        glossary_updates.append((src, target_lang, "ingredient", dst))

    if glossary_updates:
        save_glossary(glossary_updates)

    final_tags = [tag_map.get(t.strip().casefold(), t) for t in recipe.tags]
    final_groups = []
    for g in recipe.groups:
        g_title = section_map.get(g.title.strip().casefold(), g.title) if g.title.strip() else ""
        g_items = [ing_map.get(i.name.strip().casefold(), i.name) for i in g.items]
        final_groups.append({"title": g_title, "items": g_items})

    return {
        "title": translated.title,
        "group_name": prep["group_name"],
        "description": translated.description,
        "tags": final_tags,
        "groups": final_groups,
        "steps": list(translated.steps),
        "notes": list(translated.notes),
    }


def resolve_backend(backend: str | None, model: str | None, route: settings.Routing | None = None) -> tuple[str, str | None]:
    """An explicit backend wins. Otherwise the route decides; in a saved mode TRANSLATE_MODEL belongs to
    the backend `.env` names, so it only applies when that is the routed one."""
    route = route or settings.routing()
    effective = backend or route.translation
    if model:
        return effective, model
    saved_ollama = any(name == "ollama" for name, _ in route.models)
    if (effective == "ollama" and CFG.translate_model and not saved_ollama
            and (route.source == "env" or CFG.translate_backend == "ollama")):
        return effective, CFG.translate_model
    return effective, route.model_for(effective)


def translate_recipe(
    recipe: Recipe,
    target_lang: str = "ru",
    *,
    backend: str | None = None,
    model: str | None = None,
    route: settings.Routing | None = None,
) -> dict:
    """Translate a single recipe, pre-resolving known glossary terms and validating 1:1 lengths."""
    used_backend, used_model = resolve_backend(backend, model, route)
    return _translate_one(recipe, target_lang, used_backend, used_model)


def _translate_one(recipe: Recipe, target_lang: str, used_backend: str, used_model: str | None) -> dict:
    prep = _prepare_recipe_payload(recipe, target_lang)
    system = _system_prompt(target_lang, is_batch=False)
    user = json.dumps(prep["llm_input"], ensure_ascii=False)

    last_err: Exception | None = None
    for _attempt in range(2):
        res = chat_json(
            TranslatedRecipeFields,
            system,
            user,
            backend=used_backend,
            model=used_model,
            timeout=CFG.translate_timeout,
        )
        try:
            return _validate_and_assemble(recipe, prep, res, target_lang)
        except ValueError as e:
            last_err = e
            log.warning("Translation validation failed for %s: %s", recipe.path or recipe.title, e)
    raise ValueError(f"Translation validation failed after retry: {last_err}")


def translate_batch(
    recipes: list[Recipe],
    target_lang: str = "ru",
    *,
    backend: str | None = None,
    model: str | None = None,
    batch_size: int = 5,
    route: settings.Routing | None = None,
) -> list[tuple[Recipe, dict]]:
    """Translate recipes in batches, falling back to single-recipe translation on batch failure."""
    if not recipes:
        return []
    used_backend, used_model = resolve_backend(backend, model, route)
    system = _system_prompt(target_lang, is_batch=True)
    results: list[tuple[Recipe, dict]] = []

    for start in range(0, len(recipes), max(1, batch_size)):
        chunk = recipes[start : start + max(1, batch_size)]
        if len(chunk) == 1:
            results.append((chunk[0], _translate_one(chunk[0], target_lang, used_backend, used_model)))
            continue

        preps = [_prepare_recipe_payload(r, target_lang) for r in chunk]
        user = json.dumps({"items": [p["llm_input"] for p in preps]}, ensure_ascii=False)
        try:
            batch_res = chat_json(
                TranslatedBatch,
                system,
                user,
                backend=used_backend,
                model=used_model,
                timeout=CFG.translate_timeout,
            )
            if len(batch_res.items) != len(chunk):
                raise ValueError(
                    f"batch length mismatch: expected {len(chunk)}, got {len(batch_res.items)}"
                )
            chunk_out: list[tuple[Recipe, dict]] = []
            for r, p, item in zip(chunk, preps, batch_res.items):
                chunk_out.append((r, _validate_and_assemble(r, p, item, target_lang)))
            results.extend(chunk_out)
        except (LLMError, ValueError) as e:
            log.warning("Batch translation failed (%s); falling back to single-recipe mode", e)
            for r in chunk:
                results.append((r, _translate_one(r, target_lang, used_backend, used_model)))

    return results


# ------------------------------------------------------------------ persistence & application

def _row_to_data(row: sqlite3.Row) -> dict:
    return {
        "title": row["title"],
        "group_name": row["group_name"],
        "description": row["description"],
        "tags": json.loads(row["tags_json"]),
        "groups": json.loads(row["groups_json"]),
        "steps": json.loads(row["steps_json"]),
        "notes": json.loads(row["notes_json"]),
    }


def save_translation(path: str, lang: str, src_hash: str, data: dict) -> None:
    """Upsert recipe_translations and update recipe_translations_fts in one transaction."""
    tags = data.get("tags", [])
    groups = data.get("groups", [])
    steps = data.get("steps", [])
    notes = data.get("notes", [])
    title = data.get("title", "")
    group_name = data.get("group_name", "")
    description = data.get("description", "")

    tags_text = " ".join(str(t) for t in tags)
    ingredients_text = " ".join(
        str(item)
        for g in groups
        for item in g.get("items", [])
    )

    with _open(write=True) as con:
        con.execute(
            """
            INSERT INTO recipe_translations
                (path, lang, source_hash, title, group_name, description,
                 tags_json, groups_json, steps_json, notes_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path, lang) DO UPDATE SET
                source_hash = excluded.source_hash,
                title = excluded.title,
                group_name = excluded.group_name,
                description = excluded.description,
                tags_json = excluded.tags_json,
                groups_json = excluded.groups_json,
                steps_json = excluded.steps_json,
                notes_json = excluded.notes_json,
                updated_at = excluded.updated_at
            """,
            (
                path,
                lang,
                src_hash,
                title,
                group_name,
                description,
                json.dumps(tags, ensure_ascii=False),
                json.dumps(groups, ensure_ascii=False),
                json.dumps(steps, ensure_ascii=False),
                json.dumps(notes, ensure_ascii=False),
                time.time(),
            ),
        )
        con.execute(
            "DELETE FROM recipe_translations_fts WHERE path = ? AND lang = ?",
            (path, lang),
        )
        con.execute(
            """
            INSERT INTO recipe_translations_fts
                (path, lang, title, group_name, description, tags, ingredients)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (path, lang, title, group_name, description, tags_text, ingredients_text),
        )


def get_translation(
    path: str, lang: str, current_hash: str | None = None
) -> tuple[str, dict | None]:
    """Return ('missing', None), ('stale', data), or ('ok', data)."""
    with _open(write=False) as con:
        row = con.execute(
            "SELECT * FROM recipe_translations WHERE path = ? AND lang = ?",
            (path, lang),
        ).fetchone()
    if row is None:
        return ("missing", None)
    data = _row_to_data(row)
    if current_hash is not None and row["source_hash"] != current_hash:
        return ("stale", data)
    return ("ok", data)


def get_translations_map(
    paths: list[str], lang: str, hashes: dict[str, str] | None = None
) -> dict[str, tuple[str, dict]]:
    """Bulk fetch translations for a list of paths in a single SQL query."""
    if not paths:
        return {}
    placeholders = ",".join("?" for _ in paths)
    with _open(write=False) as con:
        rows = con.execute(
            f"SELECT * FROM recipe_translations WHERE lang = ? AND path IN ({placeholders})",
            [lang, *paths],
        ).fetchall()
    out: dict[str, tuple[str, dict]] = {}
    for row in rows:
        p = row["path"]
        data = _row_to_data(row)
        if hashes is not None and p in hashes and row["source_hash"] != hashes[p]:
            out[p] = ("stale", data)
        else:
            out[p] = ("ok", data)
    return out


def apply_translation(recipe: Recipe, data: dict) -> Recipe:
    """Return a copy of recipe with translated text overlaid, preserving all numbers/units/specs."""
    copy = recipe.model_copy(deep=True)
    if data.get("title"):
        copy.title = data["title"]
    if "group_name" in data and data["group_name"]:
        copy.group = data["group_name"]
    if "description" in data:
        copy.description = data["description"]
    if isinstance(data.get("tags"), list) and len(data["tags"]) == len(copy.tags):
        copy.tags = list(data["tags"])

    tr_groups = data.get("groups")
    if isinstance(tr_groups, list):
        new_groups: list[IngGroup] = []
        for idx, g in enumerate(copy.groups):
            tr_g = tr_groups[idx] if idx < len(tr_groups) and isinstance(tr_groups[idx], dict) else {}
            new_title = tr_g.get("title", g.title) if tr_g else g.title
            tr_items = tr_g.get("items") if isinstance(tr_g.get("items"), list) else []
            new_items: list[Ing] = []
            for jdx, item in enumerate(g.items):
                new_name = tr_items[jdx] if jdx < len(tr_items) and isinstance(tr_items[jdx], str) else item.name
                new_items.append(Ing(name=new_name, quantity=item.quantity, unit=item.unit))
            new_groups.append(IngGroup(title=new_title, items=new_items))
        copy.groups = new_groups
        if copy.bread:
            headings = {old.title: new.title for old, new in zip(recipe.groups, new_groups)}
            copy.bread.mix_groups = [headings.get(title, title) for title in copy.bread.mix_groups]
            if copy.bread.levain_group is not None:
                copy.bread.levain_group = headings.get(copy.bread.levain_group, copy.bread.levain_group)

    if isinstance(data.get("steps"), list) and len(data["steps"]) == len(copy.steps):
        copy.steps = list(data["steps"])
    if isinstance(data.get("notes"), list) and len(data["notes"]) == len(copy.notes):
        copy.notes = list(data["notes"])

    return copy


_FTS_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _fts_query(q: str) -> str:
    tokens = _FTS_TOKEN_RE.findall(q)
    if not tokens:
        return ""
    return " ".join(f'"{t}"*' for t in tokens)


def search_paths(lang: str, q: str) -> list[str]:
    """Safe FTS5 prefix search on recipe_translations_fts ordered by bm25."""
    fts = _fts_query(q)
    if not fts:
        return []
    with _open(write=False) as con:
        rows = con.execute(
            """
            SELECT path FROM recipe_translations_fts
            WHERE recipe_translations_fts MATCH ? AND lang = ?
            ORDER BY bm25(recipe_translations_fts)
            """,
            (fts, lang),
        ).fetchall()
    return [row["path"] for row in rows]


def translate_and_save(
    recipe: Recipe,
    target_lang: str = "ru",
    *,
    backend: str | None = None,
    model: str | None = None,
    route: settings.Routing | None = None,
) -> dict:
    """Translate a recipe and persist it in recipe-translations.db."""
    data = translate_recipe(recipe, target_lang, backend=backend, model=model, route=route)
    save_translation(recipe.path, target_lang, source_hash(recipe), data)
    return data


def recipe_to_translation_dict(recipe: Recipe) -> dict:
    """Convert an already-written Recipe into the translation data dict without calling an LLM."""
    return {
        "title": recipe.title,
        "group_name": recipe.group,
        "description": recipe.description,
        "tags": list(recipe.tags),
        "groups": [
            {"title": g.title, "items": [i.name for i in g.items]}
            for g in recipe.groups
        ],
        "steps": list(recipe.steps),
        "notes": list(recipe.notes),
    }
