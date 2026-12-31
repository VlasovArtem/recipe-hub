"""Model choices per backend for the settings page (stub: not implemented yet)."""
CLAUDE = ("haiku", "sonnet", "opus")
LIMIT = 10.0
CODEX_CACHE = None


def _agy_lines() -> str:
    raise NotImplementedError


def _ollama_tags() -> list[dict]:
    raise NotImplementedError


def choices() -> dict[str, list[str]]:
    return {"claude": [], "codex": [], "agy": [], "ollama": []}
