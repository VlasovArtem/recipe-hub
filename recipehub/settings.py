"""Saved model settings (mode and provider) and the routing they decide.

`STATE_DIR/settings.json` holds `{"mode", "provider"}` and an optional `models` object per backend. Every model task asks `routing()` once when it
starts and uses the result for all its calls. Without a valid file, `.env` decides as it always did.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass

from . import index
from .config import CFG

log = logging.getLogger("recipehub.settings")

MODES = ("local", "local_verify", "remote")
PROVIDERS = ("claude", "codex", "agy")
_BACKENDS = ("ollama", *PROVIDERS)
_LABELS = {"ollama": "Ollama", "claude": "Claude", "codex": "Codex", "agy": "Antigravity"}


@dataclass(frozen=True)
class Routing:
    source: str = "env"  # "saved" or "env"
    mode: str | None = None
    provider: str | None = None
    drafts: str = "ollama"
    ideas: str = "ollama"
    conversion: tuple = ("ollama",)
    nutrition: str = "ollama"
    translation: str = "ollama"
    check_enabled: bool = False
    models: tuple = ()

    def model_for(self, backend: str) -> str:
        """The saved model of this backend, else the `.env` one."""
        for name, model in self.models:
            if name == backend:
                return model
        return {"ollama": CFG.model, "claude": CFG.claude_model,
                "codex": CFG.codex_model, "agy": CFG.agy_model}[backend]


_MODEL_RE = re.compile(r"[A-Za-z0-9._:/-]+")
_save_lock = threading.Lock()


def valid_model(name) -> bool:
    return (isinstance(name, str) and 1 <= len(name) <= 100 and not name.startswith("-")
            and _MODEL_RE.fullmatch(name) is not None)


def name_label(backend: str, model: str) -> str:
    return f"{label(backend)} ({model})"


def _path():
    return CFG.state_file.parent / "settings.json"


def _valid(mode, provider) -> bool:
    return isinstance(mode, str) and isinstance(provider, str) and mode in MODES and provider in PROVIDERS


def load(strict: bool = False) -> dict | None:
    """The saved {mode, provider}, or None when the file is missing, unreadable or invalid.

    With `strict`, a read error other than a missing file propagates (used by `save`)."""
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except OSError:
        if strict:
            raise
        return None
    except (ValueError, RecursionError):  # deeply nested JSON raises RecursionError
        return None
    if not isinstance(data, dict) or not _valid(data.get("mode"), data.get("provider")):
        return None
    models = {}
    raw = data.get("models")
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in _BACKENDS and isinstance(value, str) and valid_model(value.strip()):
                models[key] = value.strip()
    return {"mode": data["mode"], "provider": data["provider"], "models": models}


def save(mode: str, provider: str, models: dict | None = None) -> None:
    """Write the settings whole or not at all; OSError propagates with nothing changed."""
    if not _valid(mode, provider):
        raise ValueError("Unknown mode or provider.")
    changes = {}
    for key, value in (models or {}).items():
        if key not in _BACKENDS or not isinstance(value, str):
            raise ValueError("Unknown provider or model.")
        value = value.strip()
        if value and not valid_model(value):
            raise ValueError("Invalid model name.")
        changes[key] = value
    target = _path()
    directory = target.parent
    directory.mkdir(parents=True, exist_ok=True)
    with _save_lock:
        merged = dict((load(strict=True) or {}).get("models", {}))
        for key, value in changes.items():
            if value:
                merged[key] = value
            else:
                merged.pop(key, None)
        body = {"mode": mode, "provider": provider}
        if merged:
            body["models"] = merged
        tmp = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False) as handle:
                tmp = handle.name
                json.dump(body, handle)
            os.replace(tmp, target)
        except OSError:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            raise
    try:
        index.clear_failed_conversions()
    except Exception:  # noqa: BLE001 - the settings are saved; failed notes can be retried later
        log.exception("Could not reset failed conversions after saving settings")


def available(provider: str) -> bool:
    """The provider's CLI is found on this machine (sign-in is not checked)."""
    if provider == "claude":
        return bool(shutil.which(CFG.claude_bin))
    if provider == "codex":
        return bool(CFG.codex_bin)
    if provider == "agy":
        return bool(CFG.agy_bin)
    return False


def label(backend: str) -> str:
    return _LABELS.get(backend, backend)


def _env_backend(value: str, setting: str) -> str:
    value = (value or "").strip().lower()
    if value in _BACKENDS:
        return value
    log.warning("Unknown backend %r in %s: using ollama", value, setting)
    return "ollama"


def routing() -> Routing:
    saved = load()
    if saved is None:
        conversion = tuple(dict.fromkeys(
            _env_backend(b, name) for b, name in ((CFG.llm_backend, "LLM_BACKEND"),
                                                   (CFG.convert_fallback, "CONVERT_FALLBACK")) if b
        ))
        return Routing(
            source="env", drafts="ollama",
            ideas=_env_backend(CFG.llm_backend, "LLM_BACKEND"),
            conversion=conversion or ("ollama",),
            nutrition=_env_backend(CFG.llm_backend, "LLM_BACKEND"),
            translation=_env_backend(CFG.translate_backend, "TRANSLATE_BACKEND"),
            check_enabled=bool(CFG.recipe_review),
        )
    mode, provider = saved["mode"], saved["provider"]
    work = provider if mode == "remote" else "ollama"
    return Routing(
        source="saved", mode=mode, provider=provider, drafts=work, ideas=work, conversion=(work,),
        nutrition=work, translation=work,
        check_enabled=True if mode in ("local_verify", "remote") else bool(CFG.recipe_review),
        models=tuple(sorted(saved.get("models", {}).items())),
    )
