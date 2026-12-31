"""SQLite-backed recipe index (FTS5 search, tags, ingredients) and conversion state.

Markdown files in the Obsidian vault remain the source of truth. The index tables in
``recipes-index.db`` are derived and can be rebuilt from the vault at any time.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterable

from .config import CFG
from .markdown_io import is_canonical, parse
from .schema import Recipe

log = logging.getLogger("recipehub.index")

# Version 2 refreshes cached recipe JSON so existing bread notes expose their formula metadata.
SCHEMA_VERSION = 2
_sync_lock = threading.Lock()
_initialized_dbs: set[str] = set()
_init_lock = threading.Lock()


def db_path() -> Path:
    return CFG.state_file.parent / "recipes-index.db"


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


def _ensure_schema(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("""
        CREATE TABLE IF NOT EXISTS conversion_state (
            path TEXT PRIMARY KEY,
            content_hash TEXT NOT NULL,
            status TEXT NOT NULL,
            fails INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL
        )
    """)

    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        _drop_index_tables(con)
        _create_index_tables(con)
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    else:
        _create_index_tables(con)

    _migrate_legacy_state_json(con)


def _drop_index_tables(con: sqlite3.Connection) -> None:
    con.executescript("""
        DROP TABLE IF EXISTS recipes_fts;
        DROP TABLE IF EXISTS recipe_tags;
        DROP TABLE IF EXISTS recipe_ingredients;
        DROP TABLE IF EXISTS recipes;
    """)


def _create_index_tables(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS recipes (
            path TEXT PRIMARY KEY,
            mtime_ns INTEGER NOT NULL,
            size INTEGER NOT NULL,
            is_canonical INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            group_name TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            servings INTEGER NOT NULL DEFAULT 1,
            prep_min INTEGER,
            cook_min INTEGER,
            total_min INTEGER,
            kcal INTEGER,
            tags_json TEXT NOT NULL DEFAULT '[]',
            ingredients_text TEXT NOT NULL DEFAULT '',
            search_text TEXT NOT NULL DEFAULT '',
            recipe_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_recipes_canonical ON recipes(is_canonical);
        CREATE INDEX IF NOT EXISTS idx_recipes_group ON recipes(group_name);
        CREATE INDEX IF NOT EXISTS idx_recipes_total_min ON recipes(total_min);
        CREATE INDEX IF NOT EXISTS idx_recipes_kcal ON recipes(kcal);

        CREATE TABLE IF NOT EXISTS recipe_tags (
            path TEXT NOT NULL REFERENCES recipes(path) ON DELETE CASCADE,
            tag TEXT NOT NULL,
            PRIMARY KEY (path, tag)
        );
        CREATE INDEX IF NOT EXISTS idx_recipe_tags_tag ON recipe_tags(tag);

        CREATE TABLE IF NOT EXISTS recipe_ingredients (
            path TEXT NOT NULL REFERENCES recipes(path) ON DELETE CASCADE,
            name TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_path ON recipe_ingredients(path);
        CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_name ON recipe_ingredients(name);

        CREATE VIRTUAL TABLE IF NOT EXISTS recipes_fts USING fts5(
            path UNINDEXED,
            title,
            group_name,
            description,
            tags,
            ingredients,
            tokenize='unicode61 remove_diacritics 2'
        );
    """)


def _migrate_legacy_state_json(con: sqlite3.Connection) -> None:
    row = con.execute("SELECT value FROM meta WHERE key = 'state_json_migrated'").fetchone()
    if row is not None:
        return
    state_file = CFG.state_file
    if state_file.is_file():
        try:
            legacy = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            legacy = {}
        if isinstance(legacy, dict) and legacy:
            now = time.time()
            for key, entry in legacy.items():
                if not isinstance(entry, dict):
                    continue
                con.execute(
                    """
                    INSERT OR IGNORE INTO conversion_state
                        (path, content_hash, status, fails, error, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(key),
                        str(entry.get("hash", "")),
                        str(entry.get("status", "")),
                        int(entry.get("fails", 0) or 0),
                        str(entry.get("error", ""))[:300],
                        now,
                    ),
                )
            log.info("Migrated %d entries from %s into SQLite", len(legacy), state_file)
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('state_json_migrated', '1')")


@contextmanager
def _db(*, write: bool = False):
    path_key = str(db_path())
    con = _connect()
    try:
        with _init_lock:
            if path_key not in _initialized_dbs:
                with con:
                    _ensure_schema(con)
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


def reset_init_cache() -> None:
    """Clear schema-init cache (useful in tests that swap STATE_DIR)."""
    with _init_lock:
        _initialized_dbs.clear()


# ------------------------------------------------------------------ indexing helpers


def _skip_dir(p: Path) -> bool:
    rel_p = p.relative_to(CFG.recipes_dir)
    return any(part.startswith((".", "_")) for part in rel_p.parts[:-1])


def iter_notes() -> Iterable[Path]:
    if not CFG.recipes_dir.exists():
        return
    for p in sorted(CFG.recipes_dir.rglob("*.md")):
        if not _skip_dir(p) and not p.name.startswith(("_", ".")):
            yield p


def rel_path(p: Path) -> str:
    return p.relative_to(CFG.recipes_dir).with_suffix("").as_posix()


def _upsert_row(
    con: sqlite3.Connection,
    path: str,
    mtime_ns: int,
    size: int,
    recipe: Recipe | None,
) -> None:
    con.execute("DELETE FROM recipes_fts WHERE path = ?", (path,))
    con.execute("DELETE FROM recipe_tags WHERE path = ?", (path,))
    con.execute("DELETE FROM recipe_ingredients WHERE path = ?", (path,))

    if recipe is None:
        con.execute(
            """
            INSERT INTO recipes (
                path, mtime_ns, size, is_canonical, title, group_name, description,
                servings, prep_min, cook_min, total_min, kcal,
                tags_json, ingredients_text, search_text, recipe_json
            ) VALUES (?, ?, ?, 0, '', '', '', 1, NULL, NULL, NULL, NULL, '[]', '', '', NULL)
            ON CONFLICT(path) DO UPDATE SET
                mtime_ns=excluded.mtime_ns,
                size=excluded.size,
                is_canonical=0,
                title='',
                group_name='',
                description='',
                servings=1,
                prep_min=NULL,
                cook_min=NULL,
                total_min=NULL,
                kcal=NULL,
                tags_json='[]',
                ingredients_text='',
                search_text='',
                recipe_json=NULL
            """,
            (path, mtime_ns, size),
        )
        return

    ing_names = [i.name for g in recipe.groups for i in g.items if i.name]
    ingredients_text = " ".join(ing_names)
    total_min = ((recipe.prep_min or 0) + (recipe.cook_min or 0)) or None
    kcal = round(recipe.nutrition["kcal"]) if "kcal" in recipe.nutrition else None
    search_text = " ".join(
        [recipe.title, recipe.group, recipe.description, *recipe.tags, *ing_names]
    ).lower()
    tags_json = json.dumps(recipe.tags, ensure_ascii=False)
    recipe_json = recipe.model_dump_json()

    con.execute(
        """
        INSERT INTO recipes (
            path, mtime_ns, size, is_canonical, title, group_name, description,
            servings, prep_min, cook_min, total_min, kcal,
            tags_json, ingredients_text, search_text, recipe_json
        ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
            mtime_ns=excluded.mtime_ns,
            size=excluded.size,
            is_canonical=1,
            title=excluded.title,
            group_name=excluded.group_name,
            description=excluded.description,
            servings=excluded.servings,
            prep_min=excluded.prep_min,
            cook_min=excluded.cook_min,
            total_min=excluded.total_min,
            kcal=excluded.kcal,
            tags_json=excluded.tags_json,
            ingredients_text=excluded.ingredients_text,
            search_text=excluded.search_text,
            recipe_json=excluded.recipe_json
        """,
        (
            path,
            mtime_ns,
            size,
            recipe.title,
            recipe.group,
            recipe.description,
            recipe.servings,
            recipe.prep_min,
            recipe.cook_min,
            total_min,
            kcal,
            tags_json,
            ingredients_text,
            search_text,
            recipe_json,
        ),
    )

    if recipe.tags:
        con.executemany(
            "INSERT OR IGNORE INTO recipe_tags (path, tag) VALUES (?, ?)",
            [(path, t.strip().lower()) for t in recipe.tags if t.strip()],
        )
    if ing_names:
        con.executemany(
            "INSERT INTO recipe_ingredients (path, name) VALUES (?, ?)",
            [(path, name.strip().lower()) for name in ing_names],
        )

    con.execute(
        """
        INSERT INTO recipes_fts (path, title, group_name, description, tags, ingredients)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            path,
            recipe.title,
            recipe.group,
            recipe.description,
            " ".join(recipe.tags),
            ingredients_text,
        ),
    )


def _delete_paths(con: sqlite3.Connection, paths: Iterable[str]) -> None:
    path_list = list(paths)
    if not path_list:
        return
    for p in path_list:
        con.execute("DELETE FROM recipes_fts WHERE path = ?", (p,))
        con.execute("DELETE FROM recipes WHERE path = ?", (p,))


def _parse_file(p: Path, key: str) -> Recipe | None:
    text = p.read_text(encoding="utf-8")
    if not is_canonical(text):
        return None
    return parse(text, key)


def sync() -> dict[str, int]:
    """Incrementally reconcile the SQLite index with the Markdown files on disk.

    Only files whose ``(mtime_ns, size)`` changed since the last sync are read and parsed.
    Returns counts ``{"added_or_updated": int, "deleted": int, "total": int}``.
    """
    with _sync_lock:
        on_disk: dict[str, tuple[Path, int, int]] = {}
        for p in iter_notes():
            try:
                st = p.stat()
            except OSError:
                continue
            on_disk[rel_path(p)] = (p, st.st_mtime_ns, st.st_size)

        with _db() as con:
            existing = {
                row["path"]: (row["mtime_ns"], row["size"])
                for row in con.execute("SELECT path, mtime_ns, size FROM recipes")
            }

        deleted = [k for k in existing if k not in on_disk]
        changed: list[tuple[str, Path, int, int]] = [
            (k, p, mtime_ns, size)
            for k, (p, mtime_ns, size) in on_disk.items()
            if existing.get(k) != (mtime_ns, size)
        ]

        if not deleted and not changed:
            return {"added_or_updated": 0, "deleted": 0, "total": len(on_disk)}

        parsed: list[tuple[str, int, int, Recipe | None]] = []
        for k, p, mtime_ns, size in changed:
            try:
                recipe = _parse_file(p, k)
            except (OSError, ValueError) as e:
                log.warning("cannot index %s: %s", p, e)
                continue
            parsed.append((k, mtime_ns, size, recipe))

        with _db(write=True) as con:
            _delete_paths(con, deleted)
            for k, mtime_ns, size, recipe in parsed:
                _upsert_row(con, k, mtime_ns, size, recipe)

        return {"added_or_updated": len(parsed), "deleted": len(deleted), "total": len(on_disk)}


def rebuild() -> dict[str, int]:
    """Drop and rebuild the derived recipe index from the vault."""
    with _sync_lock:
        with _db(write=True) as con:
            _drop_index_tables(con)
            _create_index_tables(con)
    return sync()


def upsert_file(p: Path, recipe: Recipe | None = None) -> Recipe | None:
    """Update a single file's index entry immediately after Recipe Hub writes it."""
    key = rel_path(p)
    try:
        st = p.stat()
    except OSError:
        with _db(write=True) as con:
            _delete_paths(con, [key])
        return None
    if recipe is None:
        try:
            recipe = _parse_file(p, key)
        except (OSError, ValueError) as e:
            log.warning("cannot index %s: %s", p, e)
            return None
    else:
        if recipe.path != key:
            recipe = recipe.model_copy(update={"path": key})
    with _db(write=True) as con:
        _upsert_row(con, key, st.st_mtime_ns, st.st_size, recipe)
    return recipe


def get_cached_recipe(key: str, mtime_ns: int, size: int) -> tuple[bool, Recipe | None]:
    """Return ``(hit, recipe_or_none)`` if the DB entry matches ``(mtime_ns, size)``."""
    with _db() as con:
        row = con.execute(
            "SELECT mtime_ns, size, is_canonical, recipe_json FROM recipes WHERE path = ?",
            (key,),
        ).fetchone()
    if row is None or row["mtime_ns"] != mtime_ns or row["size"] != size:
        return False, None
    if not row["is_canonical"] or not row["recipe_json"]:
        return True, None
    return True, Recipe.model_validate_json(row["recipe_json"])


# ------------------------------------------------------------------ queries


_FTS_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _fts_query(q: str) -> str:
    tokens = _FTS_TOKEN_RE.findall(q)
    if not tokens:
        return ""
    return " ".join(f'"{t}"*' for t in tokens)


def query_recipes(
    *,
    q: str | None = None,
    group: str | None = None,
    tag: str | None = None,
    max_min: int | None = None,
    max_kcal: int | None = None,
    sort: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    sync_first: bool = True,
) -> dict:
    """Query indexed recipes with optional FTS5 search, filters, sorting, and pagination."""
    if sync_first:
        sync()

    fts = _fts_query(q) if q else ""
    where = ["r.is_canonical = 1"]
    params: list = []
    joins = []

    if fts:
        joins.append("JOIN recipes_fts ON recipes_fts.path = r.path")
        where.append("recipes_fts MATCH ?")
        params.append(fts)
    elif q and q.strip():
        # Query had only punctuation/symbols -> no valid FTS tokens -> empty result
        return {"recipes": [], "pending": list_pending_paths(sync_first=False), "total": 0}

    if group:
        where.append("LOWER(r.group_name) = LOWER(?)")
        params.append(group.strip())

    if tag:
        joins.append("JOIN recipe_tags rt ON rt.path = r.path")
        where.append("rt.tag = ?")
        params.append(tag.strip().lower())

    if max_min is not None:
        where.append("r.total_min IS NOT NULL AND r.total_min <= ?")
        params.append(max_min)

    if max_kcal is not None:
        where.append("r.kcal IS NOT NULL AND r.kcal <= ?")
        params.append(max_kcal)

    join_sql = " ".join(joins)
    where_sql = " AND ".join(where)

    effective_sort = (sort or ("relevance" if fts else "alpha")).strip().lower()
    if effective_sort == "relevance" and fts:
        order_sql = "bm25(recipes_fts, 0.0, 5.0, 2.0, 1.5, 2.0, 3.0), LOWER(r.title)"
    elif effective_sort == "quick":
        order_sql = "CASE WHEN r.total_min IS NULL THEN 1 ELSE 0 END, r.total_min, LOWER(r.title)"
    elif effective_sort == "kcal":
        order_sql = "CASE WHEN r.kcal IS NULL THEN 1 ELSE 0 END, r.kcal, LOWER(r.title)"
    else:
        order_sql = "LOWER(r.title)"

    limit_sql = ""
    page_params: list = []
    if limit is not None:
        limit_sql = " LIMIT ? OFFSET ?"
        page_params = [max(int(limit), 0), max(int(offset), 0)]

    with _db() as con:
        total = con.execute(
            f"SELECT COUNT(*) FROM recipes r {join_sql} WHERE {where_sql}",
            params,
        ).fetchone()[0]

        rows = con.execute(
            f"""
            SELECT
                r.path, r.title, r.group_name, r.description, r.tags_json,
                r.servings, r.total_min, r.kcal, r.search_text
            FROM recipes r
            {join_sql}
            WHERE {where_sql}
            ORDER BY {order_sql}
            {limit_sql}
            """,
            params + page_params,
        ).fetchall()

        pending = [
            row["path"]
            for row in con.execute(
                "SELECT path FROM recipes WHERE is_canonical = 0 ORDER BY path"
            )
        ]

    recipes = [
        {
            "path": row["path"],
            "title": row["title"],
            "group": row["group_name"],
            "description": row["description"],
            "tags": json.loads(row["tags_json"]),
            "servings": row["servings"],
            "total_min": row["total_min"],
            "kcal": row["kcal"],
            "search": row["search_text"],
        }
        for row in rows
    ]
    return {"recipes": recipes, "pending": pending, "total": total}


def list_all_recipes(*, sync_first: bool = True) -> tuple[list[Recipe], list[str]]:
    """Return ``(canonical_recipes, pending_paths)`` from the SQLite index."""
    if sync_first:
        sync()
    with _db() as con:
        rows = con.execute(
            "SELECT path, is_canonical, recipe_json FROM recipes ORDER BY path"
        ).fetchall()
    done: list[Recipe] = []
    pending: list[str] = []
    for row in rows:
        if row["is_canonical"] and row["recipe_json"]:
            done.append(Recipe.model_validate_json(row["recipe_json"]))
        else:
            pending.append(row["path"])
    return done, pending


def list_pending_paths(folder: str | None = None, *, sync_first: bool = True) -> list[str]:
    """Return relative paths of non-canonical notes, optionally under a top-level folder."""
    if sync_first:
        sync()
    with _db() as con:
        if folder:
            prefix = folder.strip("/") + "/"
            rows = con.execute(
                "SELECT path FROM recipes WHERE is_canonical = 0 AND path LIKE ? ORDER BY path",
                (prefix + "%",),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT path FROM recipes WHERE is_canonical = 0 ORDER BY path"
            ).fetchall()
    return [row["path"] for row in rows]


def find_similar(items: list[str], k: int = 2, *, sync_first: bool = True) -> list[Recipe]:
    """Find up to ``k`` indexed recipes whose ingredients best match ``items``."""
    if not items or k <= 0:
        return []
    if sync_first:
        sync()

    tokens = list(dict.fromkeys(
        w for item in items for w in _FTS_TOKEN_RE.findall(item.lower()) if len(w) >= 3
    ))
    if not tokens:
        return []

    fts = " OR ".join(f'ingredients:"{t}"*' for t in tokens[:30])
    with _db() as con:
        rows = con.execute(
            """
            SELECT r.recipe_json
            FROM recipes_fts
            JOIN recipes r ON r.path = recipes_fts.path
            WHERE recipes_fts MATCH ? AND r.is_canonical = 1 AND r.recipe_json IS NOT NULL
            ORDER BY bm25(recipes_fts)
            LIMIT ?
            """,
            (fts, k),
        ).fetchall()
    return [Recipe.model_validate_json(row["recipe_json"]) for row in rows]


# ------------------------------------------------------------------ conversion state


def get_conversion_state(path: str) -> dict | None:
    with _db() as con:
        row = con.execute(
            "SELECT content_hash, status, fails, error FROM conversion_state WHERE path = ?",
            (path,),
        ).fetchone()
    if row is None:
        return None
    return {
        "hash": row["content_hash"],
        "status": row["status"],
        "fails": row["fails"],
        "error": row["error"],
    }


def set_conversion_state(path: str, value: dict | None) -> None:
    with _db(write=True) as con:
        if value is None:
            con.execute("DELETE FROM conversion_state WHERE path = ?", (path,))
        else:
            con.execute(
                """
                INSERT INTO conversion_state (path, content_hash, status, fails, error, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    content_hash=excluded.content_hash,
                    status=excluded.status,
                    fails=excluded.fails,
                    error=excluded.error,
                    updated_at=excluded.updated_at
                """,
                (
                    path,
                    str(value.get("hash", "")),
                    str(value.get("status", "")),
                    int(value.get("fails", 0) or 0),
                    str(value.get("error", ""))[:300],
                    time.time(),
                ),
            )


def record_failed_conversion(path: str, digest: str, error: str) -> int:
    """Count one more failure for this note text in a single write transaction; returns the new count.

    Serializes with clear_failed_conversions: a reset that lands first makes the count restart at 1.
    """
    with _db(write=True) as con:
        row = con.execute("SELECT content_hash, fails FROM conversion_state WHERE path = ?", (path,)).fetchone()
        fails = row["fails"] + 1 if row is not None and row["content_hash"] == digest else 1
        con.execute(
            """
            INSERT INTO conversion_state (path, content_hash, status, fails, error, updated_at)
            VALUES (?, ?, 'failed', ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                content_hash=excluded.content_hash, status=excluded.status, fails=excluded.fails,
                error=excluded.error, updated_at=excluded.updated_at
            """,
            (path, digest, fails, str(error)[:300], time.time()),
        )
    return fails


def clear_failed_conversions() -> None:
    """Make notes whose conversion failed eligible again (after the settings change)."""
    with _db(write=True) as con:
        con.execute("DELETE FROM conversion_state WHERE status = 'failed'")
