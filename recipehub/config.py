"""Settings, read from recipe-hub/.env (KEY=value lines) and the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


_load_env_file(ROOT / ".env")


def _bool_or_none(value: str | None):
    if value is None or value.strip() == "":
        return None
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    vault_dir: Path
    recipes_dir: Path
    originals_dir: Path
    pantry_note: Path | None
    ollama_url: str
    model: str
    think: bool | None
    num_ctx: int
    timeout: float
    host: str
    port: int
    poll_seconds: int
    settle_seconds: int
    output_language: str
    state_file: Path


def load() -> Config:
    vault = Path(os.path.expanduser(os.environ.get("VAULT_DIR", "~/Obsidian"))).resolve()
    recipes = vault / os.environ.get("RECIPES_SUBDIR", "Recipes")
    pantry = os.environ.get("PANTRY_NOTE", "Pantry.md").strip()
    state_dir = Path(os.path.expanduser(os.environ.get("STATE_DIR", "~/.recipehub")))
    return Config(
        vault_dir=vault,
        recipes_dir=recipes,
        originals_dir=recipes / os.environ.get("ORIGINALS_SUBDIR", "_originals"),
        pantry_note=(vault / pantry) if pantry else None,
        ollama_url=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
        model=os.environ.get("MODEL", "qwen3.6:27b"),
        think=_bool_or_none(os.environ.get("OLLAMA_THINK", "false")),
        num_ctx=int(os.environ.get("NUM_CTX", "12288")),
        timeout=float(os.environ.get("LLM_TIMEOUT", "900")),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8765")),
        poll_seconds=int(os.environ.get("POLL_SECONDS", "30")),
        settle_seconds=int(os.environ.get("SETTLE_SECONDS", "20")),
        output_language=os.environ.get("OUTPUT_LANGUAGE", "").strip(),
        state_file=state_dir / "state.json",
    )


CFG = load()
