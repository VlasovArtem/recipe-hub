"""Accounts store, sessions and auth routes.

Run:  python -m pytest -q tests/test_accounts.py
"""
import hashlib
import logging
import os
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

TMP = Path(tempfile.mkdtemp())
os.environ.update(VAULT_DIR=str(TMP), RECIPES_SUBDIR="Recipes", STATE_DIR=str(TMP / ".state"),
                  SETTLE_SECONDS="0", PANTRY_NOTE="Pantry.md")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from recipehub import accounts, server  # noqa: E402
from recipehub import index as recipe_index  # noqa: E402
from recipehub.config import CFG  # noqa: E402
from tests.auth_helpers import login, signup  # noqa: E402

server.app.state.no_watch = True
PW = "correct horse"
DETAIL_422 = "Username must be 3-32 letters, digits, . _ -; password 8-128 characters."
DETAIL_401 = "Wrong username or password."


@pytest.fixture(autouse=True)
def fresh_state():
    root = Path(tempfile.mkdtemp(dir=TMP))
    with patch.object(CFG, "state_file", root / "state.json"):
        recipe_index.reset_init_cache()
        accounts.reset()
        yield root
        recipe_index.reset_init_cache()
        accounts.reset()


def _client() -> TestClient:
    return TestClient(server.app)


def _rows(table="users"):
    con = sqlite3.connect(accounts.db_path())
    con.row_factory = sqlite3.Row
    try:
        return con.execute(f"SELECT * FROM {table}").fetchall()
    finally:
        con.close()


def _count_users() -> int:
    return len(_rows()) if accounts.db_path().exists() else 0


def test_signup_creates_session():
    client = _client()
    response = client.post("/api/auth/signup", json={"username": "anna", "password": PW})
    assert response.status_code == 200
    assert response.json() == {"username": "anna"}
    assert "rh_session" in response.cookies
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"username": "anna"}
    assert len(_rows()) == 1


def test_signup_validation():
    client = _client()
    bad_json = [
        {"username": "ab", "password": PW},
        {"username": "a" * 33, "password": PW},
        {"username": "an na", "password": PW},
        {"username": "anna!", "password": PW},
        {"username": "аня", "password": PW},
        {"username": "anna", "password": "a" * 7},
        {"username": "anna", "password": "a" * 129},
        {},
        [],
        {"username": 1, "password": 2},
    ]
    for body in bad_json:
        response = client.post("/api/auth/signup", json=body)
        assert response.status_code == 422, body
        assert response.json() == {"detail": DETAIL_422}, body
    response = client.post("/api/auth/signup", content=b"not json", headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert response.json() == {"detail": DETAIL_422}
    assert _count_users() == 0

    ok = client.post("/api/auth/signup", json={"username": "anna.b_c-1", "password": "12345678"})
    assert ok.status_code == 200
    assert _count_users() == 1


def _everything(response) -> str:
    return response.text + repr(dict(response.headers))


def test_no_4xx_echoes_password():
    client = _client()
    secret = "secretXYZ1"
    r422 = client.post("/api/auth/signup", json={"username": "ab", "password": secret})
    assert r422.status_code == 422
    assert client.post("/api/auth/signup", json={"username": "carol", "password": secret}).status_code == 200
    r409 = _client().post("/api/auth/signup", json={"username": "carol", "password": secret})
    assert r409.status_code == 409
    r401 = _client().post("/api/auth/login", json={"username": "carol", "password": "wrongXYZ99"})
    assert r401.status_code == 401
    for response in (r422, r409, r401):
        blob = _everything(response)
        assert secret not in blob and "wrongXYZ99" not in blob
    assert "carol" not in _everything(r409)
    assert "carol" not in _everything(r401)
    assert '"ab"' not in _everything(r422)


def test_signup_duplicate_case():
    client = _client()
    assert client.post("/api/auth/signup", json={"username": "Anna", "password": PW}).status_code == 200
    second = _client().post("/api/auth/signup", json={"username": "anna", "password": PW})
    assert second.status_code == 409
    assert len(_rows()) == 1


def test_signup_concurrent():
    barrier = threading.Barrier(8)
    results, errors = [], []

    def work():
        barrier.wait()
        try:
            results.append(accounts.create_user("bob", PW))
        except accounts.UsernameTaken:
            errors.append("taken")
        except BaseException as exc:  # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 1
    assert errors == ["taken"] * 7


def test_password_stored_as_scrypt(caplog):
    caplog.set_level(logging.DEBUG)
    responses = []
    pw = "shared password 1"
    for name in ("anna", "bella"):
        responses.append(_client().post("/api/auth/signup", json={"username": name, "password": pw}))
    responses.append(_client().post("/api/auth/login", json={"username": "anna", "password": pw}))
    assert [r.status_code for r in responses] == [200, 200, 200]
    rows = _rows()
    assert len(rows) == 2
    for row in rows:
        assert bytes(row["pw_hash"]) != pw.encode()
        assert len(bytes(row["salt"])) == 16
        assert (row["n"], row["r"], row["p"]) == (16384, 8, 1)
        assert accounts._hash(pw, bytes(row["salt"]), row["n"], row["r"], row["p"]) == bytes(row["pw_hash"])
    assert rows[0]["salt"] != rows[1]["salt"]
    assert rows[0]["pw_hash"] != rows[1]["pw_hash"]
    assert accounts.verify_login("anna", pw) is not None
    assert accounts.verify_login("anna", "other password") is None
    secrets_ = [pw] + [bytes(r["pw_hash"]).hex() for r in rows]
    for response in responses:
        blob = _everything(response)
        assert all(s not in blob for s in secrets_)
    log_text = "\n".join(rec.getMessage() for rec in caplog.records)
    assert all(s not in log_text for s in secrets_)


def test_login_cookie_flags():
    assert _client().post("/api/auth/signup", json={"username": "Anna", "password": PW}).status_code == 200
    plain = _client().post("/api/auth/login", json={"username": "anna", "password": PW})
    secure = _client().post("/api/auth/login", json={"username": "anna", "password": PW},
                            headers={"X-Forwarded-Proto": "https"})
    assert plain.status_code == 200 and secure.status_code == 200
    assert plain.json() == {"username": "Anna"}
    for response, expect_secure in ((plain, False), (secure, True)):
        cookie = response.headers["set-cookie"]
        low = cookie.lower()
        assert cookie.startswith("rh_session=")
        assert "httponly" in low
        assert "samesite=lax" in low
        assert f"max-age={90 * 24 * 3600}" in low
        assert ("secure" in [part.strip().lower() for part in cookie.split(";")]) is expect_secure


def test_login_wrong_credentials():
    assert _client().post("/api/auth/signup", json={"username": "anna", "password": PW}).status_code == 200
    real = hashlib.scrypt
    calls = []

    def spy(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    client = _client()
    bodies = []
    with patch.object(hashlib, "scrypt", spy):
        wrong = client.post("/api/auth/login", json={"username": "anna", "password": "wrong password"})
        unknown = client.post("/api/auth/login", json={"username": "nobody", "password": PW})
        assert len(calls) >= 2
        for kwargs in ({"json": {"username": "a", "password": PW}},
                       {"content": b"", "headers": {"content-type": "application/json"}},
                       {"json": {"username": "anna", "password": "x" * 200}}):
            before = len(calls)
            response = client.post("/api/auth/login", **kwargs)
            bodies.append(response)
            assert len(calls) == before + 1, kwargs
        calls.clear()
        client.post("/api/auth/login", json={"username": "nobody", "password": PW})
        assert len(calls) == 1
    for response in [wrong, unknown, *bodies]:
        assert response.status_code == 401
        assert response.json() == {"detail": DETAIL_401}


def test_session_survives_reopen_and_expires():
    user_id = accounts.create_user("anna", PW)
    token = accounts.create_session(user_id)
    start = accounts._now()
    accounts.reset()
    with patch.object(accounts, "_now", lambda: start):
        assert accounts.session_user(token) == (user_id, "anna")
    with patch.object(accounts, "_now", lambda: start + 89 * 86400):
        assert accounts.session_user(token) == (user_id, "anna")
        assert accounts.session_user(token) == (user_id, "anna")  # reading does not renew
    with patch.object(accounts, "_now", lambda: start + 90 * 86400 + 1):
        assert accounts.session_user(token) is None
    assert accounts.session_user(None) is None
    assert accounts.session_user("nonsense") is None
    # the stored value is a hash of the token, not the token
    assert all(token not in str(tuple(row)) for row in _rows("sessions"))


def test_logout():
    signup(_client())
    c1, c2 = _client(), _client()
    login(c1)
    login(c2)
    old = c1.cookies.get("rh_session")
    assert old
    out = c1.post("/api/auth/logout")
    assert out.status_code == 200
    assert out.json() == {"ok": True}
    assert "rh_session=" in out.headers["set-cookie"]
    replay = _client()
    replay.cookies.set("rh_session", old)
    assert replay.get("/api/auth/me").status_code == 401
    assert c2.get("/api/auth/me").status_code == 200
    again = replay.post("/api/auth/logout")
    nocookie = _client().post("/api/auth/logout")
    for response in (again, nocookie):
        assert response.status_code == 200
        assert response.json() == {"ok": True}
        assert "rh_session=" in response.headers["set-cookie"]
        assert "max-age=0" in response.headers["set-cookie"].lower()


def test_db_mode_and_no_recreate():
    client = _client()
    assert client.post("/api/auth/signup", json={"username": "anna", "password": PW}).status_code == 200
    path = accounts.db_path()
    assert path.stat().st_mode & 0o777 == 0o600

    recipe_index.sync()
    con = sqlite3.connect(recipe_index.db_path())
    con.execute("PRAGMA user_version = 0")
    con.commit()
    con.close()
    recipe_index.reset_init_cache()
    recipe_index.sync()
    assert [row["username"] for row in _rows()] == ["anna"]

    garbage = b"this is not a sqlite database" * 20
    path.write_bytes(garbage)
    accounts.reset()
    with pytest.raises(accounts.AccountsUnavailable):
        accounts.session_user("sometoken")
    response = _client().post("/api/auth/signup", json={"username": "bella", "password": PW})
    assert response.status_code == 500
    assert path.read_bytes() == garbage


def test_unencodable_password_rejected():
    client = _client()
    for body in ('{"username":"anna","password":"\\ud800aaaaaaa"}', '{"username":"anna","password":"1234567\\ud800"}'):
        r = client.post("/api/auth/signup", content=body, headers={"content-type": "application/json"})
        assert r.status_code == 422
        r = client.post("/api/auth/login", content=body, headers={"content-type": "application/json"})
        assert r.status_code == 401 and r.json() == {"detail": DETAIL_401}
    assert _count_users() == 0


def test_existing_unrecognized_schema_rejected():
    path = accounts.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
    con.commit()
    con.close()
    before = path.read_bytes()
    with pytest.raises(accounts.AccountsUnavailable):
        accounts.create_user("anna", PW)
    assert path.read_bytes() == before


def test_signup_session_failure_rolls_back_user():
    client = _client()
    with patch.object(accounts, "_token_hash", side_effect=sqlite3.OperationalError("disk full")):
        r = client.post("/api/auth/signup", json={"username": "anna", "password": PW})
    assert r.status_code == 500
    assert _count_users() == 0
    r = client.post("/api/auth/signup", json={"username": "anna", "password": PW})
    assert r.status_code == 200
