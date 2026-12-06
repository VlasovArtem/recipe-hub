"""Settings, read from recipe-hub/.env (KEY=value lines) and the environment."""
from __future__ import annotations

import os
import shutil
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
    llm_backend: str  # "ollama" (local) or "claude" (Claude Code CLI, e.g. Haiku)
    convert_fallback: str  # backend tried when a conversion fails validation twice ("" = none)
    claude_bin: str
    claude_model: str
    codex_model: str
    codex_reasoning_effort: str
    agy_model: str
    workers: int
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
    recipe_think: bool = False
    recipe_review: bool = False
    recipe_review_backends: tuple[str, ...] = ("claude", "codex", "agy", "ollama")
    recipe_review_model: str = ""
    recipe_review_timeout: float = 120
    codex_bin: str = ""
    agy_bin: str = ""
    recipe_nutrition_fetch: bool = False
    translate_backend: str = "ollama"
    translate_model: str = ""
    translate_timeout: float = 180
    auto_translate: bool = False


def _cli(name: str, *paths: str) -> str:
    configured = os.environ.get(f"{name.upper()}_BIN", "").strip()
    locations = (configured,) if configured else (name, *paths)
    return next((found for location in locations if (found := shutil.which(os.path.expanduser(location)))), "")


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
        llm_backend=os.environ.get("LLM_BACKEND", "ollama").strip().lower(),
        convert_fallback=os.environ.get("CONVERT_FALLBACK", "").strip().lower(),
        claude_bin=os.environ.get("CLAUDE_BIN", "").strip()
        or shutil.which("claude")
        or os.path.expanduser("~/.local/bin/claude"),
        claude_model=os.environ.get("CLAUDE_MODEL", "haiku").strip(),
        codex_model=os.environ.get("CODEX_MODEL", "").strip() or "gpt-6-luna",
        codex_reasoning_effort=os.environ.get("CODEX_REASONING_EFFORT", "").strip() or "low",
        agy_model=os.environ.get("AGY_MODEL", "").strip() or "gemini-4-hydrogen-low",
        workers=max(int(os.environ.get("WORKERS", "1")), 1),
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
        recipe_think=bool(_bool_or_none(os.environ.get("RECIPE_THINK"))),
        recipe_review=bool(_bool_or_none(os.environ.get("RECIPE_REVIEW"))),
        recipe_review_backends=tuple(dict.fromkeys(
            name.strip().lower() for name in os.environ.get(
                "RECIPE_REVIEW_BACKENDS", "claude,codex,agy,ollama"
            ).split(",") if name.strip()
        )),
        recipe_review_model=os.environ.get("RECIPE_REVIEW_MODEL", "").strip(),
        recipe_review_timeout=float(os.environ.get("RECIPE_REVIEW_TIMEOUT", "120")),
        codex_bin=_cli("codex", "/opt/homebrew/bin/codex", "/usr/local/bin/codex", "~/.local/bin/codex"),
        agy_bin=_cli("agy", "~/.local/bin/agy", "/opt/homebrew/bin/agy", "/usr/local/bin/agy"),
        recipe_nutrition_fetch=bool(_bool_or_none(os.environ.get("RECIPE_NUTRITION_FETCH"))),
        translate_backend=os.environ.get("TRANSLATE_BACKEND", "ollama").strip().lower() or "ollama",
        translate_model=os.environ.get("TRANSLATE_MODEL", "").strip(),
        translate_timeout=float(os.environ.get("TRANSLATE_TIMEOUT", "180")),
        auto_translate=bool(_bool_or_none(os.environ.get("AUTO_TRANSLATE"))),
    )


CFG = load()
