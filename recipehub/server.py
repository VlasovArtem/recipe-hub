"""Web app + background converter in one process.

Run:  python -m recipehub.server
"""
from __future__ import annotations

import errno
import json
import logging
import os
import posixpath
import stat
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints, ValidationError

from . import accounts, drafts, generator, index as recipe_index, manual, model_choices, settings, translations, vault
from .config import CFG
from .llm import LLMError
from .pipeline import ConversionRejected, build_recipe
from .schema import Idea, Recipe
from .validate import errors

STATIC = Path(__file__).parent / "static"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    stats = recipe_index.sync()
    if stats["added_or_updated"] or stats["deleted"]:
        vault.event(
            f"Indexed {stats['total']} notes ({stats['added_or_updated']} updated, {stats['deleted']} removed)"
        )
    stop = threading.Event()
    t = threading.Thread(target=vault.watch_forever, args=(stop,), daemon=True)
    if not getattr(app.state, "no_watch", False):
        t.start()
    yield
    stop.set()


app = FastAPI(title="Recipe Hub", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_OPEN = {("GET", "/"), ("HEAD", "/"), ("GET", "/manifest.webmanifest"),
         ("GET", "/api/health"), ("POST", "/api/auth/signup"),
         ("POST", "/api/auth/login"), ("POST", "/api/auth/logout")}


@app.middleware("http")
async def auth_gate(request: Request, call_next):
    method, path = request.method, request.url.path
    if method == "POST":
        site = request.headers.get("sec-fetch-site")
        if site is not None and site not in ("same-origin", "none"):
            return JSONResponse({"detail": "Forbidden."}, status_code=403)
    is_static = path.startswith("/static/") and method in ("GET", "HEAD")
    if is_static or (method, path) in _OPEN:
        response = await call_next(request)
        if is_static:
            response.headers["Cache-Control"] = "no-cache"
        return response
    token = request.cookies.get("rh_session")
    if not token:
        return JSONResponse({"detail": "Login required."}, status_code=401)
    try:
        found = await run_in_threadpool(accounts.session_user, token)
    except accounts.AccountsUnavailable:
        return JSONResponse({"detail": "Account store unavailable."}, status_code=500)
    if found is None:
        return JSONResponse({"detail": "Login required."}, status_code=401)
    request.state.user = (found[0], found[1])
    return await call_next(request)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/api/recipes")
def recipes(
    q: str | None = None,
    group: str | None = None,
    tag: str | None = None,
    max_min: int | None = None,
    max_kcal: int | None = None,
    sort: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    lang: str = "en",
):
    norm_lang = (lang or "en").strip().lower()
    if norm_lang != "ru":
        result = recipe_index.query_recipes(
            q=q,
            group=group,
            tag=tag,
            max_min=max_min,
            max_kcal=max_kcal,
            sort=sort,
            limit=limit,
            offset=offset,
        )
        return {
            **result,
            "draft_count": drafts.count_open(),
        }

    base_res = recipe_index.query_recipes(
        q=None,
        group=group,
        tag=tag,
        max_min=max_min,
        max_kcal=max_kcal,
        sort=sort,
        limit=None,
        offset=0,
    )
    base_items = base_res["recipes"]
    base_by_path = {item["path"]: item for item in base_items}

    if q and q.strip():
        ru_paths = translations.search_paths("ru", q)
        en_res = recipe_index.query_recipes(
            q=q,
            group=group,
            tag=tag,
            max_min=max_min,
            max_kcal=max_kcal,
            sort=sort,
            limit=None,
            offset=0,
            sync_first=False,
        )
        seen: set[str] = set()
        items: list[dict] = []
        for p in ru_paths:
            if p in base_by_path and p not in seen:
                seen.add(p)
                items.append(base_by_path[p])
        for item in en_res["recipes"]:
            p = item["path"]
            if p not in seen:
                seen.add(p)
                items.append(item)
    else:
        items = list(base_items)

    canonical_recipes, _ = recipe_index.list_all_recipes(sync_first=False)
    hashes = {r.path: translations.source_hash(r) for r in canonical_recipes}
    tr_map = translations.get_translations_map(
        [item["path"] for item in items], "ru", hashes
    )

    out_items: list[dict] = []
    for item in items:
        entry = dict(item)
        status, tr_data = tr_map.get(entry["path"], ("missing", None))
        if tr_data is not None:
            if tr_data.get("title"):
                entry["title"] = tr_data["title"]
            if "description" in tr_data:
                entry["description"] = tr_data["description"]
            if isinstance(tr_data.get("tags"), list) and len(tr_data["tags"]) == len(entry.get("tags", [])):
                entry["tags"] = list(tr_data["tags"])
            tr_parts = [
                tr_data.get("title", ""),
                tr_data.get("description", ""),
                " ".join(tr_data.get("tags", [])),
            ]
            for g in tr_data.get("groups", []):
                if isinstance(g, dict):
                    tr_parts.append(g.get("title", ""))
                    tr_parts.extend(g.get("items", []))
            tr_search = " ".join(p for p in tr_parts if p).lower()
            orig_search = entry.get("search", "")
            entry["search"] = f"{tr_search} {orig_search}".strip()
        entry["translation_status"] = status
        out_items.append(entry)

    effective_sort = (sort or ("relevance" if (q and q.strip()) else "alpha")).strip().lower()
    if effective_sort == "alpha":
        out_items.sort(key=lambda x: x["title"].lower())

    total = len(out_items)
    if limit is not None:
        start = max(int(offset), 0)
        end = start + max(int(limit), 0)
        out_items = out_items[start:end]

    return {
        "recipes": out_items,
        "pending": base_res["pending"],
        "total": total,
        "draft_count": drafts.count_open(),
    }


@app.get("/api/recipe")
def recipe(path: str, lang: str = "en"):
    r = _load_recipe(path)
    try:
        rel_dir = CFG.recipes_dir.relative_to(CFG.vault_dir).as_posix()
    except ValueError:
        rel_dir = ""
    norm_lang = (lang or "en").strip().lower()
    if norm_lang == "ru":
        r, status = _recipe_in_russian(r)
        return {
            **r.model_dump(),
            "vault": CFG.vault_dir.name,
            "recipes_subdir": rel_dir,
            "translation_status": status,
        }
    return {**r.model_dump(), "vault": CFG.vault_dir.name, "recipes_subdir": rel_dir}


def _load_recipe(path: str) -> Recipe:
    try:
        p = vault.resolve(path)
    except ValueError:
        raise HTTPException(400, "bad path")
    r = vault.load_recipe(p) if p.exists() else None
    if not r:
        raise HTTPException(404, "not found or not converted yet")
    return r


def _recipe_in_russian(r: Recipe) -> tuple[Recipe, str]:
    status, data = translations.get_translation(r.path, "ru", translations.source_hash(r))
    if data is None:
        return r, status
    result = translations.apply_translation(r, data)
    result.group = r.group
    return result, status


class TranslateIn(BaseModel):
    path: str
    lang: str = "ru"


@app.post("/api/recipe/translate")
async def recipe_translate(body: TranslateIn):
    try:
        p = vault.resolve(body.path)
    except ValueError:
        raise HTTPException(400, "bad path")
    r = vault.load_recipe(p) if p.exists() else None
    if not r:
        raise HTTPException(404, "not found or not converted yet")
    norm_lang = (body.lang or "ru").strip().lower()
    route = settings.routing()
    try:
        tr_data = await run_in_threadpool(translations.translate_and_save, r, norm_lang, route=route)
    except (LLMError, ValueError) as e:
        raise HTTPException(502, str(e))
    canon_group = r.group
    r = translations.apply_translation(r, tr_data)
    r.group = canon_group
    try:
        rel_dir = CFG.recipes_dir.relative_to(CFG.vault_dir).as_posix()
    except ValueError:
        rel_dir = ""
    return {
        **r.model_dump(),
        "vault": CFG.vault_dir.name,
        "recipes_subdir": rel_dir,
        "translation_status": "ok",
    }


class GroupIn(BaseModel):
    path: str
    group: str = ""


@app.post("/api/recipe/group")
def recipe_group(body: GroupIn):
    try:
        r = vault.set_recipe_group(body.path, body.group)
    except ValueError:
        raise HTTPException(400, "bad path")
    if not r:
        raise HTTPException(404, "not found or not converted yet")
    return {"group": r.group}


@app.get("/api/status")
def status():
    route = settings.routing()
    first = route.conversion[0]
    model = route.model_for("ollama") if first == "ollama" else settings.name_label(first, route.model_for(first))
    return {"model": model, "recipes_dir": str(CFG.recipes_dir), "events": list(vault.EVENTS)}


def _provider_ready(provider: str) -> bool:
    """The CLI is found now: a path cached at startup must still be an executable file."""
    if not settings.available(provider):
        return False
    cached = {"codex": CFG.codex_bin, "agy": CFG.agy_bin}.get(provider)
    return not cached or (os.path.isfile(cached) and os.access(cached, os.X_OK))


def _reject_constant(name: str):
    raise ValueError(f"Invalid JSON constant {name}")


def _settings_view() -> dict:
    route = settings.routing()
    check = list(generator.reviewers_for(route)) if route.check_enabled else []
    return {
        "mode": route.mode, "provider": route.provider, "source": route.source,
        "providers": [{"id": p, "available": _provider_ready(p)} for p in settings.PROVIDERS],
        "effective": {"drafts": route.drafts, "conversion": list(route.conversion),
                      "translation": route.translation, "check": check},
        "check_enabled": route.check_enabled,
        "models": dict(route.models),
        "defaults": {b: settings.Routing().model_for(b) for b in ("ollama", *settings.PROVIDERS)},
    }


class SettingsIn(BaseModel):
    mode: Literal["local", "local_verify", "remote"]
    provider: Literal["claude", "codex", "agy"]
    models: dict[Literal["ollama", "claude", "codex", "agy"], str] | None = None


@app.get("/api/settings")
def get_settings():
    return _settings_view()


@app.get("/api/settings/models")
async def get_settings_models():
    return await run_in_threadpool(model_choices.choices)


@app.post("/api/settings")
async def post_settings(request: Request):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(415, "Content-Type must be application/json")
    try:
        raw = json.loads(await request.body(), parse_constant=_reject_constant)  # NaN, Infinity: not JSON
        body = SettingsIn.model_validate(raw)
    except (ValidationError, ValueError, RecursionError):
        raise HTTPException(422, "Send {mode, provider} with a known mode and provider.")
    for name in (body.models or {}).values():
        if name.strip() and not settings.valid_model(name.strip()):
            raise HTTPException(422, "Model names: up to 100 characters of A-Z a-z 0-9 . _ : / - , not starting with -.")
    if body.mode != "local" and not _provider_ready(body.provider):
        raise HTTPException(422, f"{settings.label(body.provider)} is not installed on this machine.")
    try:
        await run_in_threadpool(settings.save, body.mode, body.provider, body.models)
    except ValueError as error:
        raise HTTPException(422, str(error))
    except OSError as error:
        raise HTTPException(500, f"Could not save the settings: {error}")
    return _settings_view()


COOKIE = "rh_session"
_DETAIL_SIGNUP = "Username must be 3-32 letters, digits, . _ -; password 8-128 characters."
_DETAIL_LOGIN = "Wrong username or password."


def _is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return forwarded == "https" or request.url.scheme == "https"


def _set_session_cookie(response, token: str, request: Request) -> None:
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=_is_https(request),
                        max_age=accounts.SESSION_SECONDS, path="/")


def _unavailable() -> JSONResponse:
    return JSONResponse({"detail": "Account store unavailable."}, status_code=500)


async def _credentials(request: Request) -> tuple[object, object]:
    try:
        raw = json.loads(await request.body(), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(raw, dict):
        return None, None
    return raw.get("username"), raw.get("password")


async def _start_session(request: Request, user_id: int, username: str, token: str | None = None) -> JSONResponse:
    if token is None:
        token = await run_in_threadpool(accounts.create_session, user_id)
    response = JSONResponse({"username": username})
    _set_session_cookie(response, token, request)
    return response


@app.post("/api/auth/signup")
async def auth_signup(request: Request):
    username, password = await _credentials(request)
    if not accounts.valid_credentials(username, password):
        return JSONResponse({"detail": _DETAIL_SIGNUP}, status_code=422)
    try:
        user_id, token = await run_in_threadpool(accounts.create_user_with_session, username, password)
        return await _start_session(request, user_id, username, token)
    except accounts.UsernameTaken:
        return JSONResponse({"detail": "Username is taken."}, status_code=409)
    except accounts.AccountsUnavailable:
        return _unavailable()


@app.post("/api/auth/login")
async def auth_login(request: Request):
    username, password = await _credentials(request)
    try:
        found = await run_in_threadpool(accounts.verify_login, username, password)
        if found is None:
            return JSONResponse({"detail": _DETAIL_LOGIN}, status_code=401)
        return await _start_session(request, found[0], found[1])
    except accounts.AccountsUnavailable:
        return _unavailable()


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    try:
        await run_in_threadpool(accounts.delete_session, request.cookies.get(COOKIE))
    except accounts.AccountsUnavailable:
        return _unavailable()
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/api/auth/me")
async def auth_me(request: Request):
    try:
        found = await run_in_threadpool(accounts.session_user, request.cookies.get(COOKIE))
    except accounts.AccountsUnavailable:
        return _unavailable()
    if found is None:
        return JSONResponse({"detail": "Login required."}, status_code=401)
    return {"username": found[1]}


PIZZA_DOUGH_PATH = "Pizza/Dough/Pizza Dough Recipe"
_BAD_FAVORITE = {"detail": "Bad favorite."}


async def _json_object(request: Request) -> dict:
    try:
        raw = json.loads(await request.body(), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return {}
    return raw if isinstance(raw, dict) else {}


async def _favorites_reply(user_id: int) -> JSONResponse:
    return JSONResponse({"paths": await run_in_threadpool(accounts.list_favorites, user_id)})


@app.get("/api/favorites")
async def get_favorites(request: Request):
    try:
        return await _favorites_reply(request.state.user[0])
    except accounts.AccountsUnavailable:
        return _unavailable()


@app.post("/api/favorites")
async def post_favorite(request: Request):
    body = await _json_object(request)
    path, favorite = body.get("path"), body.get("favorite")
    if not isinstance(path, str) or not isinstance(favorite, bool):
        return JSONResponse(_BAD_FAVORITE, status_code=422)
    try:
        if not _canonical_fav(path):
            raise ValueError("not canonical")
        vault.resolve(path)
    except (ValueError, OSError, RuntimeError):
        return JSONResponse(_BAD_FAVORITE, status_code=422)
    try:
        await run_in_threadpool(accounts.set_favorite, request.state.user[0], path, favorite)
        return await _favorites_reply(request.state.user[0])
    except accounts.AccountsUnavailable:
        return _unavailable()


class _VaultUnreadable(Exception):
    """A note could not be checked because of an access or I/O error."""


def _canonical_fav(path: str) -> bool:
    return bool(path) and path != "." and not path.startswith("/") and posixpath.normpath(path) == path


def _importable(paths: list) -> list[str]:
    out: list[str] = []
    for p in paths:
        if not isinstance(p, str):
            continue
        if p in ("/pizza/dough", "pizza/dough"):
            p = PIZZA_DOUGH_PATH
        if not _canonical_fav(p):
            continue
        try:
            target = vault.resolve(p)
        except ValueError:
            continue
        except (OSError, RuntimeError) as e:
            if isinstance(e, OSError) and e.errno not in _MISSING_ERRNOS and not isinstance(e, FileNotFoundError):
                raise _VaultUnreadable(str(e)) from e
            continue
        try:
            ok = stat.S_ISREG(os.stat(target).st_mode)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as e:
            if e.errno in _MISSING_ERRNOS:
                continue
            raise _VaultUnreadable(str(e)) from e
        if ok and p not in out:
            out.append(p)
    return out


_MISSING_ERRNOS = {errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG}


@app.post("/api/favorites/import")
async def import_favorites(request: Request):
    body = await _json_object(request)
    paths = body.get("paths")
    if not isinstance(paths, list):
        return JSONResponse(_BAD_FAVORITE, status_code=422)
    try:
        if not CFG.recipes_dir.is_dir():
            raise OSError("missing")
        os.listdir(CFG.recipes_dir)
    except OSError:
        return JSONResponse({"detail": "Recipes folder unavailable."}, status_code=503)
    try:
        keep = await run_in_threadpool(_importable, paths)
    except _VaultUnreadable:
        return JSONResponse({"detail": "Recipes folder unavailable."}, status_code=503)
    try:
        await run_in_threadpool(accounts.import_favorites, request.state.user[0], keep)
        return await _favorites_reply(request.state.user[0])
    except accounts.AccountsUnavailable:
        return _unavailable()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/scan")
def scan():
    threading.Thread(target=vault.scan_once, daemon=True).start()
    return {"ok": True}


@app.get("/api/pantry")
def pantry():
    return {"items": vault.read_pantry()}


class IdeasIn(BaseModel):
    items: list[str]
    servings: int = 2
    max_minutes: int | None = None
    wishes: str = ""
    language: str | None = None


class GenerateIn(IdeasIn):
    idea: Idea


class SaveIn(BaseModel):
    recipe: Recipe


class DraftRevision(BaseModel):
    revision: int


class DraftDecision(DraftRevision):
    section: drafts.Section
    decision: drafts.Decision
    recipe: Recipe | None = None


class DraftApproval(DraftRevision):
    learn: bool = False


class AskIn(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    language: str | None = None


class ImproveIn(AskIn):
    path: str


# Keep recent requests available across a page reload, and run one at a time on the Mac.
_requests: dict[str, dict] = {}
_requests_lock = threading.Lock()


def _label(route: settings.Routing, backend: str) -> str:
    return settings.name_label(backend, route.model_for(backend))


def _run_request(request_id: str, message: str | AskIn | GenerateIn, original_recipe: Recipe | None = None,
                 route: settings.Routing | None = None):
    route = route or settings.routing()  # one route for the draft, the pantry call and the check
    def update(**values):
        with _requests_lock:
            job = _requests[request_id]
            job.update(values)
            if job.get("stage") != "drafting":  # the drafting backend is only shown while drafting
                job.pop("drafting", None)
                job.pop("drafting_local", None)

    try:
        if isinstance(message, ImproveIn) and original_recipe is not None:
            lang = generator.detect_language(" ".join([original_recipe.title, original_recipe.description, *original_recipe.steps]))
            prompt = generator.improvement_prompt(original_recipe, message.message, language=lang)
            raw = generator.draft_improvement(prompt, route)
            draft = drafts.Draft(
                id=request_id, request=message.message, original_raw=raw,
                original=original_recipe,
                recipe=original_recipe.model_copy(deep=True, update={"source": "generated"}),
                language=lang,
            )
            try:
                corrected, draft.reviewer, draft.review_notes = generator.review_draft(
                    raw, prompt, lambda stage, model: update(stage=stage, reviewer=model), route,
                )
            except LLMError as error:
                draft.review_error = str(error)
                corrected = raw.model_copy(deep=True)
            update(stage="validating")
            try:
                generator._prepare_request_recipe(corrected, reviewed=True)
                draft.suggested = drafts.build_improvement(corrected, original_recipe)
            except ValueError as error:
                raise LLMError(str(error)) from error
            drafts.create(draft)
            update(stage="done", draft_id=request_id, reviewer=draft.reviewer)
            return

        if isinstance(message, (str, AskIn)):
            request_text = message if isinstance(message, str) else message.message
            req_lang = None if isinstance(message, str) else message.language
            lang = (req_lang if req_lang in ("en", "ru") else None) or generator.detect_language(request_text)
            request = request_text
            prompt = generator.request_prompt(request_text, language=lang)
            raw = generator.draft_recipe(request_text, language=lang, route=route)
        else:
            req_lang = message.language
            detect_src = f"{message.idea.title} {message.wishes}".strip()
            lang = (req_lang if req_lang in ("en", "ru") else None) or generator.detect_language(detect_src)
            prompt, raw = generator.pantry_draft(
                _clean(message.items), message.idea, message.servings, message.wishes, language=lang, route=route
            )
            request = prompt
        original = raw.model_copy(deep=True)
        generator._prepare_request_recipe(original, reviewed=False)
        recipe = build_recipe(original, source="generated", include_nutrition=False)
        recipe.tags = list(dict.fromkeys(recipe.tags + ["generated"]))
        draft = drafts.Draft(
            id=request_id,
            request=request,
            original_raw=raw,
            original=recipe,
            recipe=recipe.model_copy(deep=True),
            language=lang,
        )
        try:
            corrected, draft.reviewer, draft.review_notes = generator.review_draft(
                raw, prompt, lambda stage, model: update(stage=stage, reviewer=model), route,
            )
            if draft.reviewer and corrected.is_recipe:
                draft.suggested = build_recipe(corrected, source="generated", include_nutrition=False)
                draft.suggested.tags = list(dict.fromkeys(draft.suggested.tags + ["generated"]))
            elif draft.reviewer:
                draft.review_error = "The reviewer did not recommend this recipe."
        except LLMError as error:
            draft.review_error = str(error)
        drafts.create(draft)
        update(stage="done", draft_id=request_id, reviewer=draft.reviewer)
    except LLMError as error:
        logging.getLogger(__name__).warning("Recipe request failed: %s", error)
        with _requests_lock:
            stage = _requests[request_id]["stage"]
        # Pantry drafts (from an idea) run on the ideas backend; the other requests on the drafts backend.
        drafter = _label(route, route.ideas if isinstance(message, GenerateIn) else route.drafts)
        details = {
            "drafting": f"{drafter} could not draft the recipe."
                        + (" Check that the local model is running and try again."
                         if (route.ideas if isinstance(message, GenerateIn) else route.drafts) == "ollama" else ""),
            "reviewing": "Recipe review failed.",
            "validating": "Recipe validation failed.",
            "nutrition": "Recipe nutrition lookup failed.",
        }
        message = str(error)
        # A failed model call starts with the backend's name; other errors already say what is wrong.
        if any(message.startswith(f"{settings.label(b)}:") for b in ("ollama", *settings.PROVIDERS)):
            message = f"{details.get(stage, 'Recipe generation failed.')} {message[:300]}"
        update(stage="failed", error=message)
    except Exception:
        logging.getLogger(__name__).exception("Recipe request failed")
        update(stage="failed", error="Recipe generation failed. Try again.")


@app.get("/api/ask")
def ask_settings():
    route = settings.routing()
    available = generator.reviewers_for(route) if route.check_enabled else {}
    return {"review": route.check_enabled, "reviewers": list(available.values()),
            "drafting": _label(route, route.drafts), "drafting_local": route.drafts == "ollama",
            "ideas": _label(route, route.ideas), "ideas_local": route.ideas == "ollama",
            "conversion": _label(route, route.conversion[0]),
            "translation": settings.name_label(*translations.resolve_backend(None, None, route)),
            "cloud_review": [label for backend, label in available.items() if backend != "ollama"]}


@app.post("/api/ask", status_code=202)
def ask(body: AskIn):
    return _start_request(body)


@app.post("/api/drafts/from-idea", status_code=202)
def draft_from_idea(body: GenerateIn):
    return _start_request(body)


@app.post("/api/drafts/from-recipe", status_code=202)
def improve_recipe(body: ImproveIn):
    original = _load_recipe(body.path)
    if body.language == "ru":
        original, _ = _recipe_in_russian(original)
    return _start_request(body, original)


def _start_request(message: str | AskIn | GenerateIn, original_recipe: Recipe | None = None):
    route = settings.routing()
    with _requests_lock:
        if any(job["stage"] not in ("done", "failed") for job in _requests.values()):
            raise HTTPException(409, "A recipe request is already running. Try again when it finishes.")
        if len(_requests) >= 8:
            del _requests[next(iter(_requests))]
        request_id = uuid4().hex
        drafter = route.ideas if isinstance(message, GenerateIn) else route.drafts
        _requests[request_id] = {"stage": "drafting", "drafting": _label(route, drafter),
                                 "drafting_local": drafter == "ollama"}
        try:
            threading.Thread(target=_run_request, args=(request_id, message, original_recipe, route), daemon=True).start()
        except RuntimeError:
            del _requests[request_id]
            raise
    return {"id": request_id}


@app.get("/api/ask/{request_id}")
def ask_status(request_id: str):
    with _requests_lock:
        job = _requests.get(request_id)
        if job is None:
            raise HTTPException(404, "This request has expired. Submit it again to get a new recipe.")
        return job.copy()


@app.get("/api/drafts")
def list_drafts():
    return drafts.list_open()


@app.get("/api/drafts/{draft_id}")
def get_draft(draft_id: str):
    return _draft_action(lambda: _draft_view(draft_id))


def _draft_view(draft_id: str):
    draft, path = drafts.get(draft_id)
    return draft.public() | {"approved_path": path}


def _draft_action(action):
    try:
        return action()
    except drafts.Missing as error:
        raise HTTPException(404, str(error)) from error
    except drafts.Conflict as error:
        raise HTTPException(409, str(error)) from error
    except LLMError as error:  # e.g. the provider failed while translating a Russian draft on approval
        raise HTTPException(502, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/api/drafts/{draft_id}/section")
def set_draft_section(draft_id: str, body: DraftDecision):
    return _draft_action(lambda: drafts.decide(draft_id, body.revision, body.section, body.decision, body.recipe).public())


@app.post("/api/drafts/{draft_id}/approve")
def approve_draft(draft_id: str, body: DraftApproval):
    return _draft_action(lambda: drafts.approve(draft_id, body.revision, body.learn))


@app.post("/api/drafts/{draft_id}/discard")
def discard_draft(draft_id: str, body: DraftRevision):
    _draft_action(lambda: drafts.discard(draft_id, body.revision))
    return {"ok": True}


# ------------------------------------------------------------------ add a recipe by hand

class IngredientsIn(BaseModel):
    lines: list[str] = []
    text: str = ""  # one ingredient per line


class ManualIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    course: str = ""
    ingredients: list[str]
    method: str = ""
    notes: str = ""
    servings: int | None = None


_manual_jobs: dict[str, dict] = {}


@app.get("/api/courses")
def courses():
    return {"courses": manual.list_courses(), "units": manual.FORM_UNITS}


@app.post("/api/ingredients/parse")
def parse_ingredients(body: IngredientsIn):
    lines = [*body.lines, *manual.split_text(body.text)][:manual.MAX_INGREDIENTS + 1]
    return {"items": [p.public() for p in manual.parse_lines(lines)]}


def _run_manual(job_id: str, body: ManualIn, route: settings.Routing):
    def update(**values):
        with _requests_lock:
            _manual_jobs[job_id].update(values)

    try:
        path = manual.add_recipe(body.title, body.course, body.ingredients, body.method, body.notes, body.servings,
                                 stage=lambda name: update(stage=name), route=route)
        update(stage="done", path=path)
    except ConversionRejected as error:
        update(stage="failed", error="The recipe broke the note format: " + "; ".join(i.message for i in errors(error.issues))[:500])
    except ValueError as error:
        update(stage="failed", error=str(error))
    except LLMError as error:
        logging.getLogger(__name__).warning("Manual recipe failed: %s", error)
        update(stage="failed", error=f"The model could not tidy the recipe: {str(error)[:300]}")
    except Exception:
        logging.getLogger(__name__).exception("Manual recipe failed")
        update(stage="failed", error="Saving the recipe failed. Try again.")


@app.post("/api/recipes/manual", status_code=202)
def add_manual(body: ManualIn):
    try:
        manual.course_dir(body.course)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    bad = [p for p in manual.parse_lines(body.ingredients) if not p.ok]
    if bad or not any(l.strip() for l in body.ingredients):
        raise HTTPException(422, "; ".join(f"{p.line!r}: {p.error}" for p in bad[:5]) or "Add at least one ingredient.")
    route = settings.routing()
    with _requests_lock:
        if any(job["stage"] not in ("done", "failed") for job in _manual_jobs.values()):
            raise HTTPException(409, "A recipe is already being added. Try again when it finishes.")
        if len(_manual_jobs) >= 8:
            del _manual_jobs[next(iter(_manual_jobs))]
        job_id = uuid4().hex
        _manual_jobs[job_id] = {"stage": "converting", "model": _label(route, route.conversion[0])}
    threading.Thread(target=_run_manual, args=(job_id, body, route), daemon=True).start()
    return {"id": job_id}


@app.get("/api/recipes/manual/{job_id}")
def manual_status(job_id: str):
    with _requests_lock:
        job = _manual_jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "This request has expired. Submit the recipe again.")
        return job.copy()


def _clean(items: list[str]) -> list[str]:
    out = [i.strip(" -*•\t") for i in items]
    return [i for i in out if i][:60]


@app.post("/api/ideas")
async def ideas(body: IdeasIn):
    items = _clean(body.items)
    if not items:
        raise HTTPException(400, "list is empty")
    route = settings.routing()
    try:
        return {"ideas": await run_in_threadpool(
            generator.ideas, items, body.servings, body.max_minutes, body.wishes, language=body.language, route=route
        )}
    except LLMError as e:
        raise HTTPException(502, str(e))


@app.post("/api/generate")
async def generate(body: GenerateIn):
    route = settings.routing()
    try:
        return await run_in_threadpool(
            generator.generate, _clean(body.items), body.idea, body.servings, body.wishes,
            language=body.language, route=route
        )
    except LLMError as e:
        raise HTTPException(502, str(e))


@app.post("/api/save")
def save(body: SaveIn):
    path = vault.save_new(body.recipe)
    vault.event(f"Saved generated recipe “{path}”")
    return {"path": path}


def main():
    import uvicorn
    uvicorn.run(app, host=CFG.host, port=CFG.port, log_level="info")


if __name__ == "__main__":
    main()
