"""Vault access: list recipes, and the background job that converts new notes."""
from __future__ import annotations

import collections
import datetime as dt
import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from .config import CFG
from .markdown_io import is_canonical, parse, render
from .pipeline import convert_text
from .schema import Recipe

log = logging.getLogger("recipehub.vault")
EVENTS: collections.deque = collections.deque(maxlen=50)
_lock = threading.Lock()
_cache: dict[str, tuple[float, Recipe]] = {}


def event(msg: str) -> None:
    log.info(msg)
    EVENTS.appendleft({"time": dt.datetime.now().strftime("%H:%M:%S"), "msg": msg})


def _skip_dir(p: Path) -> bool:
    rel = p.relative_to(CFG.recipes_dir)
    return any(part.startswith((".", "_")) for part in rel.parts[:-1])


def iter_notes():
    if not CFG.recipes_dir.exists():
        return
    for p in sorted(CFG.recipes_dir.rglob("*.md")):
        if not _skip_dir(p) and not p.name.startswith(("_", ".")):
            yield p


def rel(p: Path) -> str:
    return p.relative_to(CFG.recipes_dir).with_suffix("").as_posix()


def resolve(relpath: str) -> Path:
    p = (CFG.recipes_dir / f"{relpath}.md").resolve()
    if CFG.recipes_dir.resolve() not in p.parents:
        raise ValueError("bad path")
    return p


def load_recipe(p: Path) -> Recipe | None:
    try:
        mtime = p.stat().st_mtime
        key = str(p)
        if key in _cache and _cache[key][0] == mtime:
            return _cache[key][1]
        text = p.read_text(encoding="utf-8")
        if not is_canonical(text):
            return None
        r = parse(text, rel(p))
        _cache[key] = (mtime, r)
        return r
    except (OSError, ValueError) as e:
        log.warning("cannot read %s: %s", p, e)
        return None


def list_recipes() -> tuple[list[Recipe], list[str]]:
    done, pending = [], []
    for p in iter_notes():
        r = load_recipe(p)
        if r:
            done.append(r)
        else:
            pending.append(rel(p))
    return done, pending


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
    p, n = folder / f"{base}.md", 2
    while p.exists():
        p, n = folder / f"{base} ({n}).md", n + 1
    write_atomic(p, render(r))
    return rel(p)


# ------------------------------------------------------------------ background job

def _load_state() -> dict:
    try:
        return json.loads(CFG.state_file.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    CFG.state_file.parent.mkdir(parents=True, exist_ok=True)
    CFG.state_file.write_text(json.dumps(state, indent=1))


def convert_file(p: Path, state: dict) -> None:
    text = p.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()
    key = rel(p)
    prev = state.get(key, {})
    if prev.get("hash") == digest and (prev.get("status") == "not_recipe" or prev.get("fails", 0) >= 3):
        return
    event(f"Converting “{key}”…")
    t0 = time.time()
    try:
        recipe = convert_text(text, p.stem)
    except Exception as e:  # keep the loop alive
        fails = prev.get("fails", 0) + 1 if prev.get("hash") == digest else 1
        state[key] = {"hash": digest, "status": "failed", "fails": fails, "error": str(e)[:300]}
        event(f"Failed “{key}” ({fails}/3): {str(e)[:120]}")
        return
    if recipe is None:
        state[key] = {"hash": digest, "status": "not_recipe"}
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
    state.pop(key, None)
    event(f"Converted “{key}” in {time.time() - t0:.0f}s")


def scan_once() -> int:
    if not _lock.acquire(blocking=False):
        return 0
    try:
        state = _load_state()
        count = 0
        now = time.time()
        for p in iter_notes():
            try:
                if now - p.stat().st_mtime < CFG.settle_seconds:
                    continue  # still being edited or synced
                if is_canonical(p.read_text(encoding="utf-8")):
                    continue
            except OSError:
                continue
            convert_file(p, state)
            count += 1
            _save_state(state)
        return count
    finally:
        _lock.release()


def watch_forever(stop: threading.Event) -> None:
    event(f"Watching {CFG.recipes_dir} with model {CFG.model}")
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
