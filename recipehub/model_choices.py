"""Model choices per backend for the settings page, read live (agy, Codex cache, Ollama) plus a fixed claude list.

Each live source gets at most `LIMIT` seconds; a source that is missing, slow, failing or unreadable gives `[]`.
"""
from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from pathlib import Path

import httpx

from . import settings
from .config import CFG

log = logging.getLogger("recipehub.model_choices")

CLAUDE = ("haiku", "sonnet", "opus")
LIMIT = 10.0
CODEX_CACHE = Path.home() / ".codex" / "models_cache.json"


def _agy_lines() -> str:
    if not CFG.agy_bin:
        raise OSError("agy is not installed")
    return subprocess.run([CFG.agy_bin, "models"], capture_output=True, text=True,
                          timeout=LIMIT, check=True).stdout


def _agy() -> list[str]:
    names = []
    for line in _agy_lines().splitlines():
        if line.strip():
            names.append(line.split("\t")[0].strip())
    return names


def _codex() -> list[str]:
    data = json.loads(Path(CODEX_CACHE).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data["models"]
    return [m["slug"] for m in data if isinstance(m, dict) and m.get("visibility") == "list"]


def _ollama_tags() -> list[dict]:
    response = httpx.get(f"{CFG.ollama_url}/api/tags", timeout=LIMIT)
    response.raise_for_status()
    return response.json()["models"]


def _ollama() -> list[str]:
    return [m["name"] for m in _ollama_tags() if "embed" not in m["name"]]


def _clean(names) -> list[str]:
    out = []
    for name in names:
        if settings.valid_model(name) and name not in out:
            out.append(name)
    return out


def choices() -> dict[str, list[str]]:
    sources = {"agy": _agy, "codex": _codex, "ollama": _ollama}
    results: dict[str, list[str]] = {}
    deadline = time.monotonic() + LIMIT

    def run(key, fn):
        try:
            found = _clean(fn())
            if time.monotonic() <= deadline:
                results[key] = found
            else:
                log.warning("Model choices for %s finished after the deadline", key)
        except Exception as error:  # noqa: BLE001 - any failing source just offers no choices
            log.warning("Model choices for %s unavailable: %s", key, error)

    threads = {k: threading.Thread(target=run, args=(k, f), daemon=True) for k, f in sources.items()}
    for t in threads.values():
        t.start()
    for t in threads.values():
        t.join(max(0, deadline - time.monotonic()))
    out = {"claude": list(CLAUDE)}
    for key in sources:
        if key not in results and threads[key].is_alive():
            log.warning("Model choices for %s timed out", key)
        out[key] = list(results.get(key, []))
    return out
