"""Web app + background converter in one process.

Run:  python -m recipehub.server
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import generator, vault
from .config import CFG
from .llm import LLMError
from .schema import Idea, Recipe

STATIC = Path(__file__).parent / "static"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = threading.Event()
    t = threading.Thread(target=vault.watch_forever, args=(stop,), daemon=True)
    if not getattr(app.state, "no_watch", False):
        t.start()
    yield
    stop.set()


app = FastAPI(title="Recipe Hub", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/api/recipes")
def recipes():
    done, pending = vault.list_recipes()
    return {
        "recipes": [
            {"path": r.path, "title": r.title, "tags": r.tags, "servings": r.servings,
             "total_min": (r.prep_min or 0) + (r.cook_min or 0) or None,
             "search": " ".join([r.title, *r.tags, *(i.name for g in r.groups for i in g.items)]).lower()}
            for r in sorted(done, key=lambda r: r.title.lower())
        ],
        "pending": pending,
    }


@app.get("/api/recipe")
def recipe(path: str):
    try:
        p = vault.resolve(path)
    except ValueError:
        raise HTTPException(400, "bad path")
    r = vault.load_recipe(p) if p.exists() else None
    if not r:
        raise HTTPException(404, "not found or not converted yet")
    return r


@app.get("/api/status")
def status():
    return {"model": CFG.model, "recipes_dir": str(CFG.recipes_dir), "events": list(vault.EVENTS)}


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


class GenerateIn(IdeasIn):
    idea: Idea


class SaveIn(BaseModel):
    recipe: Recipe


def _clean(items: list[str]) -> list[str]:
    out = [i.strip(" -*•\t") for i in items]
    return [i for i in out if i][:60]


@app.post("/api/ideas")
async def ideas(body: IdeasIn):
    items = _clean(body.items)
    if not items:
        raise HTTPException(400, "list is empty")
    try:
        return {"ideas": await run_in_threadpool(generator.ideas, items, body.servings, body.max_minutes, body.wishes)}
    except LLMError as e:
        raise HTTPException(502, str(e))


@app.post("/api/generate")
async def generate(body: GenerateIn):
    try:
        return await run_in_threadpool(generator.generate, _clean(body.items), body.idea, body.servings, body.wishes)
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
