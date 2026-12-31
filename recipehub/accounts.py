"""Accounts, sessions and favorites in STATE_DIR/users.db.

The file is never dropped, renamed or recreated over existing data. Passwords are stored
as scrypt hashes; session tokens only as SHA-256 digests. Nothing here logs secrets.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .config import CFG

SESSION_SECONDS = 90 * 24 * 3600
SCHEMA_VERSION = 1
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
USERNAME_RE = re.compile(r"[A-Za-z0-9._-]{3,32}")

_init_lock = threading.Lock()
_INIT: set[str] = set()


class UsernameTaken(Exception):
    pass


class AccountsUnavailable(Exception):
    pass


_now = time.time


def db_path() -> Path:
    return CFG.state_file.parent / "users.db"


def reset() -> None:
    _INIT.clear()


def _create_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass


def _connect() -> sqlite3.Connection:
    path = db_path()
    key = str(path)
    with _init_lock:
        if key not in _INIT or not path.exists():
            _create_file(path)
            con = sqlite3.connect(path, timeout=10, isolation_level=None)
            try:
                con.execute("BEGIN IMMEDIATE")
                version = con.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    if con.execute("SELECT 1 FROM sqlite_master WHERE type IN ('table','index','view','trigger') "
                                   "AND name NOT LIKE 'sqlite_%' LIMIT 1").fetchone():
                        raise AccountsUnavailable("unrecognized schema")
                    con.execute("""CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY,
                        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                        pw_hash BLOB NOT NULL, salt BLOB NOT NULL,
                        n INTEGER NOT NULL, r INTEGER NOT NULL, p INTEGER NOT NULL,
                        created_at REAL NOT NULL)""")
                    con.execute("""CREATE TABLE IF NOT EXISTS sessions (
                        token_hash TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        created_at REAL NOT NULL, expires_at REAL NOT NULL)""")
                    con.execute("""CREATE TABLE IF NOT EXISTS favorites (
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        path TEXT NOT NULL, added_at REAL NOT NULL,
                        PRIMARY KEY(user_id, path))""")
                    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                con.execute("COMMIT")
            except BaseException:
                con.close()
                raise
            _INIT.add(key)
            return con
    return sqlite3.connect(path, timeout=10, isolation_level=None)


@contextmanager
def _db():
    """A connection; storage errors become AccountsUnavailable, IntegrityError passes through."""
    con = None
    try:
        con = _connect()
        yield con
    except sqlite3.IntegrityError:
        raise
    except (sqlite3.DatabaseError, OSError) as error:
        raise AccountsUnavailable(type(error).__name__) from None
    finally:
        if con is not None:
            con.close()


def valid_credentials(username: object, password: object) -> bool:
    if not (isinstance(username, str) and isinstance(password, str)
            and USERNAME_RE.fullmatch(username) is not None and 8 <= len(password) <= 128):
        return False
    try:
        password.encode()
    except UnicodeEncodeError:
        return False
    return True


def _hash(password: str, salt: bytes, n: int = SCRYPT_N, r: int = SCRYPT_R, p: int = SCRYPT_P) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=64)


_DUMMY_SALT = secrets.token_bytes(16)
_DUMMY_HASH = _hash("dummy password", _DUMMY_SALT)


def _insert_user(con: sqlite3.Connection, username: str, password: str) -> int:
    salt = secrets.token_bytes(16)
    digest = _hash(password, salt)
    cur = con.execute(
        "INSERT INTO users(username, pw_hash, salt, n, r, p, created_at) VALUES (?,?,?,?,?,?,?)",
        (username, digest, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, _now()))
    return int(cur.lastrowid)


def _insert_session(con: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    con.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    con.execute("INSERT INTO sessions(token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                (_token_hash(token), user_id, now, now + SESSION_SECONDS))
    return token


def create_user(username: str, password: str) -> int:
    try:
        with _db() as con:
            return _insert_user(con, username, password)
    except sqlite3.IntegrityError:
        raise UsernameTaken() from None


def create_user_with_session(username: str, password: str) -> tuple[int, str]:
    """Insert the user and the first session in one transaction: a failed session write rolls back signup."""
    try:
        with _db() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                user_id = _insert_user(con, username, password)
                token = _insert_session(con, user_id)
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
            return user_id, token
    except sqlite3.IntegrityError:
        raise UsernameTaken() from None


def verify_login(username: object, password: object) -> tuple[int, str] | None:
    row = None
    if valid_credentials(username, password):
        with _db() as con:
            row = con.execute(
                "SELECT id, username, pw_hash, salt, n, r, p FROM users WHERE username = ?",
                (username,)).fetchone()
    if row is None:
        candidate = password if isinstance(password, str) else ""
        try:
            candidate.encode()
        except UnicodeEncodeError:
            candidate = ""
        _hash(candidate, _DUMMY_SALT)
        return None
    candidate = _hash(password, bytes(row[3]), row[4], row[5], row[6])
    if hmac.compare_digest(candidate, bytes(row[2])):
        return row[0], row[1]
    return None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: int) -> str:
    with _db() as con:
        return _insert_session(con, user_id)


def session_user(token: str | None) -> tuple[int, str] | None:
    if not token:
        return None
    with _db() as con:
        row = con.execute(
            "SELECT u.id, u.username, s.expires_at FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ?", (_token_hash(token),)).fetchone()
    if row is None or row[2] <= _now():
        return None
    return row[0], row[1]


def delete_session(token: str | None) -> None:
    if not token:
        return
    with _db() as con:
        con.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def list_favorites(user_id: int) -> list[str]:
    with _db() as con:
        rows = con.execute("SELECT path FROM favorites WHERE user_id = ? ORDER BY path", (user_id,)).fetchall()
    return [r[0] for r in rows]


def set_favorite(user_id: int, path: str, on: bool) -> None:
    with _db() as con:
        if on:
            con.execute("INSERT OR IGNORE INTO favorites(user_id, path, added_at) VALUES (?,?,?)",
                        (user_id, path, _now()))
        else:
            con.execute("DELETE FROM favorites WHERE user_id = ? AND path = ?", (user_id, path))


def import_favorites(user_id: int, paths: list[str]) -> None:
    now = _now()
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            con.executemany("INSERT OR IGNORE INTO favorites(user_id, path, added_at) VALUES (?,?,?)",
                            [(user_id, p, now) for p in paths])
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
