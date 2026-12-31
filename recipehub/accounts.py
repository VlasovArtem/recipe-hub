"""Accounts, sessions and favorites in STATE_DIR/users.db (stub: not implemented yet)."""
from __future__ import annotations

import re
import time
from pathlib import Path

from .config import CFG

USERNAME_RE = re.compile(r"[A-Za-z0-9._-]{3,32}")
SESSION_SECONDS = 90 * 24 * 3600
_now = time.time


class UsernameTaken(Exception):
    pass


class AccountsUnavailable(Exception):
    pass


def db_path() -> Path:
    return CFG.state_file.parent / "users.db"


def reset() -> None:
    """Forget the initialised-path cache (tests, new-process stand-in)."""


def valid_credentials(username: object, password: object) -> bool:
    raise NotImplementedError("accounts.valid_credentials")


def _hash(password: str, salt: bytes, n: int = 2**14, r: int = 8, p: int = 1) -> bytes:
    raise NotImplementedError("accounts._hash")


def create_user(username: str, password: str) -> int:
    raise NotImplementedError("accounts.create_user")


def verify_login(username: str, password: str) -> tuple[int, str] | None:
    raise NotImplementedError("accounts.verify_login")


def create_session(user_id: int) -> str:
    raise NotImplementedError("accounts.create_session")


def session_user(token: str | None) -> tuple[int, str] | None:
    raise NotImplementedError("accounts.session_user")


def delete_session(token: str | None) -> None:
    raise NotImplementedError("accounts.delete_session")
