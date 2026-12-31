"""Saved model settings (mode and provider) and the routing they decide. Stub: the real code comes next."""
from __future__ import annotations

from dataclasses import dataclass

MODES = ("local", "local_verify", "remote")
PROVIDERS = ("claude", "codex", "agy")


@dataclass(frozen=True)
class Routing:
    source: str = ""
    mode: str | None = None
    provider: str | None = None
    drafts: str = ""
    ideas: str = ""
    conversion: tuple = ()
    nutrition: str = ""
    translation: str = ""
    check_enabled: bool = False


def load() -> dict | None:
    return None


def save(mode: str, provider: str) -> None:
    """Not implemented yet."""


def available(provider: str) -> bool:
    return False


def label(backend: str) -> str:
    return ""


def routing() -> Routing:
    return Routing()
