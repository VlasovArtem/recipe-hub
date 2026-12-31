"""The deny-by-default gate, the login view and the files that go with it.

Run:  python -m pytest -q tests/test_auth_gate.py
"""
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

TMP = Path(tempfile.mkdtemp())
os.environ.update(VAULT_DIR=str(TMP), RECIPES_SUBDIR="Recipes", STATE_DIR=str(TMP / ".state"),
                  SETTLE_SECONDS="0", PANTRY_NOTE="Pantry.md")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from recipehub import accounts, server, vault  # noqa: E402
from recipehub import index as recipe_index  # noqa: E402
from recipehub.config import CFG  # noqa: E402
from tests.auth_helpers import signup  # noqa: E402

server.app.state.no_watch = True

APP_JS = ROOT / "recipehub" / "static" / "app.js"
OPEN_ROUTES = {("GET", "/"), ("HEAD", "/"), ("GET", "/manifest.webmanifest"), ("GET", "/api/health"),
               ("POST", "/api/auth/signup"), ("POST", "/api/auth/login"), ("POST", "/api/auth/logout")}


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
    return TestClient(server.app, raise_server_exceptions=False)


def _snapshot():
    out = {}
    for base in (TMP, CFG.state_file.parent):
        for p in base.rglob("*"):
            if p.is_file():
                st = p.stat()
                out[str(p)] = (st.st_size, st.st_mtime_ns)
    return out


def _open(method, path):
    return (method, path) in OPEN_ROUTES or (path.startswith("/static/") and method in ("GET", "HEAD"))


def test_every_route_requires_session():
    targets = [("GET", "/docs"), ("GET", "/redoc"), ("GET", "/openapi.json"), ("GET", "/no/such/path")]
    for route in server.app.routes:
        if isinstance(route, APIRoute):
            path = re.sub(r"\{[^}]+\}", "x", route.path)
            targets += [(m, path) for m in route.methods if m != "OPTIONS"]
    assert len(targets) > 20
    client = _client()
    before = _snapshot()
    scan, thread = MagicMock(), MagicMock()
    with patch.object(vault, "scan_once", scan), patch.object(server.threading, "Thread", thread):
        for method, path in targets:
            if _open(method, path):
                continue
            res = client.request(method, path, json={} if method in ("POST", "PUT", "PATCH", "DELETE") else None)
            assert res.status_code == 401, (method, path, res.status_code)
    assert not scan.called and not thread.called
    assert _snapshot() == before


def test_health_open():
    client = _client()
    res = client.get("/api/health")
    assert res.status_code == 200 and res.json() == {"status": "ok"}
    signup(client)
    accounts.db_path().write_bytes(b"this is not a sqlite database" * 50)
    accounts.reset()
    assert client.get("/api/recipes").status_code == 500
    assert accounts.db_path().read_bytes().startswith(b"this is not")
    assert client.get("/api/health").json() == {"status": "ok"}


def test_foreign_fetch_site_403():
    client = _client()
    signup(client)
    for value in ("cross-site", "same-site"):
        for path in ("/api/auth/logout", "/api/scan"):
            res = client.post(path, headers={"Sec-Fetch-Site": value})
            assert res.status_code == 403, (path, value)
    assert client.get("/api/auth/me").status_code == 200
    with patch.object(vault, "scan_once"):
        for headers in ({"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}, {}):
            assert client.post("/api/scan", headers=headers).status_code == 200
    res = client.post("/api/auth/logout", headers={"Sec-Fetch-Site": "same-origin"})
    assert res.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_static_and_manifest_open():
    client = _client()
    assert client.get("/").status_code == 200
    html = client.get("/").text
    assert "/static/app.js?v=3" in html and "/static/style.css?v=3" in html
    for path in ("/static/app.js", "/static/style.css"):
        res = client.get(path)
        assert res.status_code == 200, path
        assert res.headers.get("cache-control") == "no-cache", path
    assert client.get("/manifest.webmanifest").status_code == 200


def test_hub_uses_health():
    line = next(x for x in (ROOT / "hub").read_text().splitlines() if x.startswith("answering()"))
    assert "/api/health" in line and "/api/status" not in line


def test_app_js_handles_401():
    js = APP_JS.read_text()
    body = js[js.index("async function api("):]
    body = body[:body.index("\n}\n")]
    assert "session.epoch" in body
    assert "res.status === 401" in body and "/api/auth/" in body
    assert "showLogin()" in body
    assert "new Promise(() => {})" in body
    assert "error.status = res.status;" in body


def test_login_view_present():
    js = APP_JS.read_text()
    assert re.search(r"function showLogin\(", js)
    assert "/api/auth/signup" in js and "/api/auth/login" in js
    assert "/api/auth/me" in js
    route = js[js.index("function route("):]
    route = route[:route.index("\n}\n")]
    assert "!session.user" in route and "showLogin" in route


def test_me_returns_username():
    client = _client()
    signup(client, "Anna")
    assert client.get("/api/auth/me").json() == {"username": "Anna"}
    js = APP_JS.read_text()
    assert "t('logout', session.user)" in js
    assert "/api/auth/logout" in js


def _keys(js, lang, nxt):
    start = js.index(f"  {lang}: {{", js.index("const I18N"))
    end = js.index(nxt, start) if nxt else js.index("\n};\n", start)
    return set(re.findall(r"^    (\w+):", js[start:end], re.M))


def test_i18n_keys_in_both_languages():
    js = APP_JS.read_text()
    en, ru = _keys(js, "en", "  ru: {"), _keys(js, "ru", None)
    assert en == ru
    need = {"login_title", "signup", "login", "logout", "username", "password",
            "err_401", "err_409", "err_422", "err_generic",
            "fav_failed", "favorites_import_failed"}
    assert need <= en


def test_readme_no_login_removed():
    text = (ROOT / "README.md").read_text()
    assert "The app has no login" not in text
    assert "/api/health" in text and "users.db" in text


def test_head_on_get_only_open_routes_is_401():
    for path in ("/api/health", "/manifest.webmanifest"):
        assert _client().head(path).status_code == 401, path


def test_logout_waits_for_confirmation():
    js = APP_JS.read_text()
    assert "function doLogout(" in js and "logoutState" in js and "logout-retry" in js
    assert "authBusy" in js
