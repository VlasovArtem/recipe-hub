"""The settings API and the page that uses it.

Run:  python -m pytest -q tests/test_settings_api.py
"""
import json
import os
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp())
os.environ.update(VAULT_DIR=str(TMP), RECIPES_SUBDIR="Recipes", STATE_DIR=str(TMP / ".state"),
                  SETTLE_SECONDS="0", PANTRY_NOTE="Pantry.md")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from recipehub import generator, index, llm, server, settings  # noqa: E402
from recipehub.config import CFG  # noqa: E402
from tests.auth_helpers import login, signup  # noqa: E402

KEYS = {"mode", "provider", "source", "providers", "effective", "check_enabled", "models"}
EFFECTIVE = {"drafts", "conversion", "translation", "check"}


def _file() -> Path:
    return CFG.state_file.parent / "settings.json"


@contextmanager
def env(available=True, **cfg):
    """A temporary state dir with no settings file; `available` is a bool or a set of available providers."""
    root = Path(tempfile.mkdtemp(dir=TMP))
    base = dict(vault_dir=root / "vault", recipes_dir=root / "vault" / "Recipes",
                originals_dir=root / "vault" / "Recipes" / "_originals",
                pantry_note=root / "vault" / "Pantry.md", state_file=root / "state" / "state.json",
                llm_backend="ollama", convert_fallback="", translate_backend="ollama", recipe_review=False,
                recipe_review_model="", recipe_think=False, model="local-model")
    base.update(cfg)
    check = (lambda p: p in available) if isinstance(available, (set, frozenset)) else (lambda p: available)
    with ExitStack() as stack:
        for key, value in base.items():
            stack.enter_context(patch.object(CFG, key, value))
        stack.enter_context(patch.object(settings, "available", check))
        index.reset_init_cache()
        _file().unlink(missing_ok=True)
        try:
            yield signup(TestClient(server.app))
        finally:
            index.reset_init_cache()


def _post(client, mode, provider, **extra):
    return client.post("/api/settings", json={"mode": mode, "provider": provider, **extra})


def test_settings_api_get_and_unavailable_provider():
    with env(available={"claude", "agy"}) as client:
        response = _post(client, "remote", "codex")
        assert response.status_code == 422
        assert not _file().exists()
        assert client.get("/api/settings").json()["source"] == "env"

        response = _post(client, "local", "codex")
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "local" and body["provider"] == "codex" and body["source"] == "saved"
        assert client.get("/api/settings").json() == body

        # AC-11: the shape recorded in the migration spec
        assert set(body) == KEYS
        assert set(body["effective"]) == EFFECTIVE
        assert isinstance(body["effective"]["check"], list)
        assert {p["id"]: p["available"] for p in body["providers"]} == {
            "claude": True, "codex": False, "agy": True}
        assert isinstance(body["check_enabled"], bool)


def test_settings_api_env_source():
    with env(recipe_review=True) as client:
        response = client.get("/api/settings")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == KEYS
        assert body["source"] == "env" and body["mode"] is None and body["provider"] is None
        assert set(body["effective"]) == EFFECTIVE
        assert body["effective"]["drafts"] == "ollama"
        assert body["check_enabled"] is True
        assert [p["id"] for p in body["providers"]] == ["claude", "codex", "agy"]


def test_settings_saved_applies_without_restart():
    with env() as client:
        assert _post(client, "local_verify", "claude").status_code == 200
        route = settings.routing()
        assert route.source == "saved" and route.mode == "local_verify" and route.provider == "claude"
        assert route.check_enabled is True
        body = login(TestClient(server.app)).get("/api/settings").json()
        assert body["source"] == "saved" and body["mode"] == "local_verify" and body["provider"] == "claude"
        assert body["check_enabled"] is True
        assert body["effective"]["drafts"] == "ollama"
        assert body["effective"]["check"] == ["claude"]


def test_settings_write_failure():
    with env() as client:
        assert _post(client, "local", "claude").status_code == 200
        before = _file().read_text()
        with patch("recipehub.settings.os.replace", side_effect=OSError("disk full")):
            response = _post(client, "remote", "claude")
        assert response.status_code == 500
        assert response.json()["detail"]
        assert _file().read_text() == before
        route = settings.routing()
        assert route.mode == "local" and route.provider == "claude"
        assert client.get("/api/settings").json()["mode"] == "local"


def test_settings_api_rejects_bad_bodies():
    with env() as client:
        assert _post(client, "local", "claude").status_code == 200
        before = _file().read_text()
        json_header = {"Content-Type": "application/json"}
        bad_json = [b"", b"{not json", b"[]", b'{"mode": "local"}', b'{"provider": "claude"}',
                    b'{"mode": 1, "provider": "claude"}', b'{"mode": "local", "provider": ["claude"]}',
                    b'{"mode": "cloud", "provider": "claude"}', b'{"mode": "local", "provider": "gpt"}',
                    b'{"mode": null, "provider": null}']
        for models in ("a" * 101, "-x", "a b", "é", "a;b", "a\\n"):
            body = {"mode": "remote", "provider": "claude", "models": {"claude": models}}
            response = client.post("/api/settings", json=body)
            assert response.status_code == 422, models
            assert _file().read_text() == before, models
        for models in ({"claude": 5}, {"gpt": "x"}, []):
            body = {"mode": "remote", "provider": "claude", "models": models}
            response = client.post("/api/settings", json=body)
            assert response.status_code == 422, models
            assert _file().read_text() == before, models
        for raw in bad_json:
            response = client.post("/api/settings", content=raw, headers=json_header)
            assert response.status_code == 422, raw
            assert _file().read_text() == before, raw
        valid = b'{"mode": "remote", "provider": "claude"}'
        for headers in ({"Content-Type": "text/plain"}, {"Content-Type": "application/x-www-form-urlencoded"}):
            response = client.post("/api/settings", content=valid, headers=headers)
            assert response.status_code in (415, 422), headers
            assert _file().read_text() == before
        response = client.post("/api/settings", content=valid)  # no Content-Type at all
        assert response.status_code in (415, 422)
        assert _file().read_text() == before
        assert settings.routing().mode == "local"


def test_empty_model_removes_absent_keeps():
    with env() as client:
        assert _post(client, "remote", "claude", models={"claude": " opus "}).status_code == 200
        assert json.loads(_file().read_text()).get("models") == {"claude": "opus"}
        assert settings.routing().model_for("claude") == "opus"
        assert client.get("/api/settings").json().get("models") == {"claude": "opus"}

        assert _post(client, "remote", "claude").status_code == 200  # no models field: kept
        assert json.loads(_file().read_text()).get("models") == {"claude": "opus"}
        assert client.get("/api/settings").json().get("models") == {"claude": "opus"}

        response = _post(client, "remote", "claude", models={"claude": ""})
        assert response.status_code == 200
        assert "claude" not in response.json().get("models", {"claude": 1})
        assert "claude" not in client.get("/api/settings").json().get("models", {"claude": 1})
        assert "claude" not in json.loads(_file().read_text()).get("models", {})
        assert settings.routing().model_for("claude") == CFG.claude_model


def test_settings_page_linked():
    with env() as client:
        js = client.get("/static/app.js").text
        assert "#/settings" in js
        assert "/api/settings" in js


def _wait(client, request_id):
    for _ in range(200):
        job = client.get(f"/api/ask/{request_id}").json()
        if job["stage"] in ("done", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("request did not finish")


def test_job_error_names_provider():
    def broken(*args, **kwargs):
        raise llm.LLMError("Claude: not signed in")

    with env() as client, patch.object(generator, "chat_json", llm.chat_json), \
            patch.object(llm, "_claude", broken):
        settings.save("remote", "claude")
        response = client.post("/api/ask", json={"message": "a simple pancake recipe"})
        assert response.status_code == 202
        job = _wait(client, response.json()["id"])
        assert job["stage"] == "failed"
        assert "could not draft the recipe" in job["error"]
        assert "Claude" in job["error"]
        assert "Ollama" not in job["error"]


def test_status_reports_backend():
    with env() as client:
        assert client.get("/api/status").json()["model"] == "local-model"
        assert _post(client, "remote", "claude").status_code == 200
        status = client.get("/api/status").json()
        assert status["model"] == f"Claude ({CFG.claude_model})"
        ask = client.get("/api/ask").json()
        assert ask["drafting"] == "Claude"
        assert _post(client, "local", "claude").status_code == 200
        assert client.get("/api/ask").json()["drafting"] == "Ollama"


def test_settings_api_rejects_stale_cli_path():
    with env(codex_bin=str(TMP / "removed-codex")) as client:
        assert _post(client, "remote", "codex").status_code == 422
        assert not _file().exists()
        codex = {p["id"]: p["available"] for p in client.get("/api/settings").json()["providers"]}["codex"]
        assert codex is False


def test_settings_api_rejects_nonstandard_json_constants():
    with env() as client:
        assert _post(client, "remote", "claude").status_code == 200
        before = _file().read_text()
        response = client.post("/api/settings", content='{"mode":"local","provider":"claude","extra":NaN}',
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 422
        assert _file().read_text() == before

