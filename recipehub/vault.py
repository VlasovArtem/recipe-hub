"""Vault access: list recipes, and the background job that converts new notes."""
from __future__ import annotations

import collections
import datetime as dt
import hashlib
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import index, settings, translations
from .config import CFG
from .markdown_io import render
from .pipeline import ConversionRejected, convert_text
from .schema import Recipe

log = logging.getLogger("recipehub.vault")
EVENTS: collections.deque = collections.deque(maxlen=50)
_lock = threading.Lock()
_save_lock = threading.Lock()


def event(msg: str) -> None:
    log.info(msg)
    EVENTS.appendleft({"time": dt.datetime.now().strftime("%H:%M:%S"), "msg": msg})


def iter_notes():
    return index.iter_notes()


def rel(p: Path) -> str:
    return index.rel_path(p)


def resolve(relpath: str) -> Path:
    p = (CFG.recipes_dir / f"{relpath}.md").resolve()
    if CFG.recipes_dir.resolve() not in p.parents:
        raise ValueError("bad path")
    return p


def load_recipe(p: Path) -> Recipe | None:
    try:
        st = p.stat()
        key = rel(p)
        hit, cached = index.get_cached_recipe(key, st.st_mtime_ns, st.st_size)
        if hit:
            return cached
        return index.upsert_file(p)
    except (OSError, ValueError) as e:
        log.warning("cannot read %s: %s", p, e)
        return None


def list_recipes() -> tuple[list[Recipe], list[str]]:
    return index.list_all_recipes()


def safe_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|#^\[\]]', "", title).strip() or "Recipe"
    return name[:120]


def write_atomic(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)


def save_new(r: Recipe, subfolder: str = "") -> str:
    folder = CFG.recipes_dir / subfolder
    base = safe_filename(r.title)
    with _save_lock:
        p, n = folder / f"{base}.md", 2
        while p.exists():
            p, n = folder / f"{base} ({n}).md", n + 1
        write_atomic(p, render(r))
        index.upsert_file(p, r)
    return rel(p)


def set_recipe_group(relpath: str, group: str) -> Recipe | None:
    p = resolve(relpath)
    r = load_recipe(p) if p.exists() else None
    if not r:
        return None
    r.group = group.strip()
    write_atomic(p, render(r))
    index.upsert_file(p, r)
    return r


# ------------------------------------------------------------------ background job


def convert_file(p: Path) -> None:
    text = p.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()
    key = rel(p)
    prev = index.get_conversion_state(key) or {}
    if prev.get("hash") == digest and (prev.get("status") == "not_recipe" or prev.get("fails", 0) >= 3):
        return
    event(f"Converting “{key}”…")
    t0 = time.time()
    route = settings.routing()  # one route per note; saving settings meanwhile does not change this run
    try:
        recipe = convert_text(text, p.stem, route)
    except ConversionRejected as e:  # checked and refused: retrying the same text would only repeat it
        index.set_conversion_state(key, {"hash": digest, "status": "rejected", "fails": 3,
                                         "error": str(e)})
        event(f"Rejected “{key}”: {str(e)[:200]}")
        return
    except Exception as e:  # keep the loop alive
        # Saving settings clears failed notes while a call runs: count in one write, not from `prev`.
        fails = index.record_failed_conversion(key, digest, str(e))
        event(f"Failed “{key}” ({fails}/3): {str(e)[:120]}")
        return
    if recipe is None:
        index.set_conversion_state(key, {"hash": digest, "status": "not_recipe"})
        event(f"Skipped “{key}”: not a recipe")
        return
    if p.read_text(encoding="utf-8") != text:
        event(f"“{key}” changed while converting, will retry")
        return
    original = CFG.originals_dir / p.relative_to(CFG.recipes_dir)
    n = 2
    while original.exists():
        original = original.with_name(f"{p.stem} ({n}).md")
        n += 1
    original.parent.mkdir(parents=True, exist_ok=True)
    os.replace(p, original)
    recipe.source = f"[[{original.relative_to(CFG.vault_dir).with_suffix('').as_posix()}]]"
    write_atomic(p, render(recipe))
    index.upsert_file(p, recipe)
    index.set_conversion_state(key, None)
    if CFG.auto_translate:
        try:
            translations.translate_and_save(recipe, "ru", route=route)
        except Exception as e:
            log.warning("Auto-translation failed for %s: %s", key, e)
    event(f"Converted “{key}” in {time.time() - t0:.0f}s")


def scan_once(folder: str | None = None) -> int:
    """Convert pending notes; with folder, only those under that top-level folder of the recipes folder."""
    if not _lock.acquire(blocking=False):
        return 0
    try:
        index.sync()
        now = time.time()
        todo: list[Path] = []
        for key in index.list_pending_paths(folder, sync_first=False):
            try:
                p = resolve(key)
                if now - p.stat().st_mtime < CFG.settle_seconds:
                    continue  # still being edited or synced
            except (OSError, ValueError):
                continue
            todo.append(p)
        if not todo:
            return 0

        def work(p: Path) -> None:
            try:
                convert_file(p)
            except OSError as e:  # the note moved or vanished meanwhile
                event(f"Could not convert “{rel(p)}”: {e}")

        # WORKERS > 1 converts several notes at once; worth it for a cloud model, not for local Ollama.
        with ThreadPoolExecutor(max_workers=CFG.workers) as pool:
            list(pool.map(work, todo))
        return len(todo)
    finally:
        _lock.release()


def _model_text(route: settings.Routing, backend: str) -> str:
    model = route.model_for(backend)
    return model if backend == "ollama" else settings.name_label(backend, model)


def watch_forever(stop: threading.Event) -> None:
    route = settings.routing()
    first = route.conversion[0]
    event(f"Watching {CFG.recipes_dir} with {_model_text(route, first)}")
    while not stop.is_set():
        try:
            scan_once()
        except Exception as e:
            event(f"Scan error: {e}")
        stop.wait(CFG.poll_seconds)


def read_pantry() -> list[str]:
    p = CFG.pantry_note
    if not p or not p.exists():
        return []
    items = []
    for line in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*[-*+]\s+(?:\[( |x|X)\]\s+)?(.+?)\s*$", line)
        if m and m.group(1) not in ("x", "X"):
            items.append(m.group(2))
    return items
