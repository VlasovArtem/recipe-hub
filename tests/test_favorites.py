"""Per-account favorites and import of browser favorites.

Run:  python -m pytest -q tests/test_favorites.py
"""
import os
import re
import sqlite3
import sys
import tempfile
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
APP_JS = Path(__file__).resolve().parent.parent / "recipehub" / "static" / "app.js"
NOTE = """Borscht
2 cups beets, 1 cup cabbage, 1 tbsp salt
Boil everything for 40 minutes.
"""
BORSCHT = "Soup/Borscht"
DOUGH = "Pizza/Dough/Pizza Dough Recipe"


@pytest.fixture(autouse=True)
def fresh_state():
    root = Path(tempfile.mkdtemp(dir=TMP))
    with patch.object(CFG, "state_file", root / "state.json"):
        recipe_index.reset_init_cache()
        accounts.reset()
        for rel in (f"{BORSCHT}.md", f"{DOUGH}.md"):
            p = CFG.recipes_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(NOTE)
        yield root
        recipe_index.reset_init_cache()
        accounts.reset()


def _client(name="anna") -> TestClient:
    return signup(TestClient(server.app), name)


def _post(client, path, favorite):
    return client.post("/api/favorites", json={"path": path, "favorite": favorite})


def test_favorites_add_remove():
    client = _client()
    for _ in range(2):
        res = _post(client, BORSCHT, True)
        assert res.status_code == 200
        assert res.json() == {"paths": [BORSCHT]}
    assert client.get("/api/favorites").json() == {"paths": [BORSCHT]}
    res = _post(client, BORSCHT, False)
    assert res.status_code == 200
    assert res.json() == {"paths": []}
    assert client.get("/api/favorites").json() == {"paths": []}
    for body in ({}, {"path": 5, "favorite": True}, {"path": "../x", "favorite": True}):
        res = client.post("/api/favorites", json=body)
        assert res.status_code == 422
        assert "../x" not in res.text
    assert client.get("/api/favorites").json() == {"paths": []}


def test_recipe_page_has_fav_button():
    js = APP_JS.read_text()

    def body(name):
        m = re.search(rf"(?:async\s+)?function {name}\b|const {name}\s*=", js)
        assert m, name
        nxt = re.search(r"^(?:async\s+)?function \w+|^const \w+\s*=\s*(?:async\s*)?\(", js[m.end():], re.M)
        return js[m.start(): m.end() + (nxt.start() if nxt else len(js))]

    for name in ("renderRecipe", "renderPizzaRecipe", "renderPizzaDough"):
        assert "fav-btn" in body(name), name
    for name in ("importLocalFavs", "dropLocalFav"):
        assert "store.get('rh:favs'" in body(name), name
    assert js.count("store.get('rh:favs'") == 2
    toggle = body("drainFavs") + body("toggleFav")
    assert "catch" in toggle or ".catch" in toggle
    assert "fav_failed" in toggle


def test_favorites_per_user():
    a = _client("anna")
    assert _post(a, BORSCHT, True).status_code == 200
    b = _client("boris")
    res = b.get("/api/favorites")
    assert res.status_code == 200
    assert res.json() == {"paths": []}
    a2 = login(TestClient(server.app), "anna")
    assert a2.get("/api/favorites").json() == {"paths": [BORSCHT]}


def test_favorites_import():
    client = _client()
    assert _post(client, BORSCHT, True).status_code == 200
    res = client.post("/api/favorites/import", json={
        "paths": [BORSCHT, "/pizza/dough", "Gone/Note", "../etc/passwd", 5]})
    assert res.status_code == 200
    paths = res.json()["paths"]
    assert sorted(paths) == sorted([BORSCHT, DOUGH])
    assert client.get("/api/favorites").json()["paths"].count(DOUGH) == 1


def test_import_unreadable_vault_503():
    client = _client()
    with patch.object(CFG, "recipes_dir", TMP / "missing-dir"):
        res = client.post("/api/favorites/import", json={"paths": [BORSCHT]})
    assert res.status_code == 503
    assert client.get("/api/favorites").json() == {"paths": []}
    con = sqlite3.connect(accounts.db_path())
    try:
        assert con.execute("SELECT COUNT(*) FROM favorites").fetchone()[0] == 0
    finally:
        con.close()


def test_favorites_survive_reindex(fresh_state):
    client = _client()
    assert _post(client, BORSCHT, True).status_code == 200
    recipe_index.sync()
    con = sqlite3.connect(recipe_index.db_path())
    con.execute("PRAGMA user_version = 0")
    con.commit()
    con.close()
    recipe_index.reset_init_cache()
    recipe_index.sync()
    assert client.get("/api/favorites").json() == {"paths": [BORSCHT]}


def test_noncanonical_paths_rejected_and_import_non_list():
    client = _client()
    for bad in ("Soup/../Soup/Borscht", "Soup//Borscht", "/Soup/Borscht"):
        assert _post(client, bad, True).status_code == 422
    assert client.post("/api/favorites/import", json={"paths": "x"}).status_code == 422
    res = client.post("/api/favorites/import", json={"paths": ["Soup//Borscht", "Soup/Borscht"]})
    assert res.json() == {"paths": [BORSCHT]}


def test_import_io_error_is_503_not_partial():
    client = _client()
    real = os.stat

    def boom(p, *a, **k):
        if str(p).endswith("Borscht.md"):
            raise PermissionError(13, "denied")
        return real(p, *a, **k)

    with patch("recipehub.server.os.stat", boom):
        res = client.post("/api/favorites/import", json={"paths": [DOUGH, BORSCHT]})
    assert res.status_code == 503
    assert client.get("/api/favorites").json() == {"paths": []}
