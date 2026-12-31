"""End-to-end test with a stubbed model (no Ollama needed).

Run:  python -m pytest -q tests   (or: python tests/test_e2e.py)
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp())
os.environ.update(VAULT_DIR=str(TMP), RECIPES_SUBDIR="Recipes", STATE_DIR=str(TMP / ".state"),
                  SETTLE_SECONDS="0", PANTRY_NOTE="Pantry.md")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recipehub import generator, pipeline, vault  # noqa: E402
from recipehub.markdown_io import parse, render  # noqa: E402
from recipehub.schema import Converted, Extracted, Ideas, ManualExtracted, NutriResult  # noqa: E402
from recipehub.units import finalize  # noqa: E402
from tests.auth_helpers import signup  # noqa: E402
from recipehub.schema import RawIngredient  # noqa: E402

SOURCE = """Grandma's pancakes
2 cups flour, 1 1/2 cups milk, 2 eggs, 2 tbsp sugar, 1 tsp salt, 3 tbsp melted butter, 1 tbsp oil, pepper to taste
Mix, rest 10 minutes, fry 2-3 min per side.
"""


def ing(name, oq, ou, kind, mq, mu, note=""):
    return dict(name=name, note=note, original_quantity=oq, original_unit=ou, kind=kind, metric_quantity=mq, metric_unit=mu)


EXTRACTED = {
    "is_recipe": True, "title": "Grandma's Pancakes", "description": "Fluffy weekend pancakes.",
    "servings": 4, "prep_minutes": 15, "cook_minutes": 20, "tags": ["Breakfast", "sweet"],
    "ingredient_groups": [{"title": "", "ingredients": [
        ing("flour", 2, "cups", "solid", 250, "g"),
        ing("milk", 1.5, "cups", "liquid", 360, "ml"),
        ing("eggs", 2, None, "countable", 2, "pcs"),
        ing("sugar", 2, "tbsp", "solid", 2, "pcs"),          # model mistake -> code must fix to grams
        ing("salt", 1, "tsp", "solid", 6, "g"),
        ing("butter", 3, "tbsp", "solid", 42, "g", "melted"),
        ing("oil", 1, "tbsp", "liquid", 14, "g"),            # liquid given in g -> ml
        ing("pepper", None, None, "seasoning", None, "to taste"),
    ]}],
    "steps": ["Whisk everything and rest for 10 minutes.", "Fry 2–3 min per side over medium heat."],
    "notes": ["Keep warm in a 90 °C oven."],
}
NUTRI = {"items": [{"ingredient": "x", "kcal": 400, "protein_g": 10, "fat_g": 12, "saturated_fat_g": 5,
                    "carbs_g": 60, "sugar_g": 8, "fiber_g": 2, "salt_g": 1.5}] * 4}
IDEAS = {"ideas": [{"title": "Pancakes", "summary": "Easy", "uses": ["flour", "milk"], "extra_needed": [], "minutes": 30}]}


QUOTES = ["Mix, rest 10 minutes", "fry 2-3 min per side"]
CALLS = []  # prompts sent for conversions, to check the retry
BAD_QUOTES = {"n": 0}  # how many next conversion answers quote text that is not in the note


def fake_chat(model_cls, system, user, temperature=0.2, retries=2, **kw):
    if model_cls is Converted:
        CALLS.append((kw.get("backend"), user))
        if "not a recipe" in user:
            return Converted(**{**EXTRACTED, "is_recipe": False, "ingredient_groups": [], "steps": [], "step_sources": []})
        quotes = QUOTES
        if BAD_QUOTES["n"]:
            BAD_QUOTES["n"] -= 1
            quotes = ["Whisk everything", "Fry over medium heat"]
        return Converted(**EXTRACTED, step_sources=quotes)
    if model_cls is ManualExtracted:
        CALLS.append((kw.get("backend"), user))
        quotes = ["mix everything and rest 10 minutes", "fry 2-3 min per side"] if not BAD_QUOTES["n"] else ["invented"]
        BAD_QUOTES["n"] = max(BAD_QUOTES["n"] - 1, 0)
        return ManualExtracted(title="Quick Pancakes", description="Fluffy pancakes.", servings=4, prep_minutes=15,
                               cook_minutes=10, tags=["breakfast"], group="",
                               steps=["Mix everything and rest for 10 minutes.", "Fry 2-3 min per side."],
                               step_sources=quotes, notes=[])
    if model_cls is Extracted:
        if "not a recipe" in user:
            return Extracted(**{**EXTRACTED, "is_recipe": False, "ingredient_groups": [], "steps": []})
        return Extracted(**EXTRACTED)
    if model_cls is NutriResult:
        return NutriResult(**NUTRI)
    if model_cls is Ideas:
        return Ideas(**IDEAS)
    raise AssertionError(model_cls)


pipeline.chat_json = fake_chat
generator.chat_json = fake_chat
from recipehub import manual as _manual  # noqa: E402
_manual.chat_json = fake_chat


def test_units():
    sugar = finalize(RawIngredient(**ing("sugar", 2, "tbsp", "solid", 2, "pcs")))
    assert (sugar.unit, sugar.quantity) == ("g", 26)          # 30 ml * 0.85 = 25.5
    oil = finalize(RawIngredient(**ing("oil", 1, "tbsp", "liquid", 14, "g")))
    assert (oil.unit, oil.quantity) == ("ml", 15)
    milk = finalize(RawIngredient(**ing("Milch", 250, "g", "liquid", 250, "g")))
    assert milk.unit == "ml"
    el = finalize(RawIngredient(**ing("Zucker", 2, "EL", "solid", None, "g")))
    assert (el.unit, el.quantity) == ("g", 26)
    garlic = finalize(RawIngredient(**ing("garlic", 3, "cloves", "countable", 3, "pcs")))
    assert (garlic.unit, garlic.quantity) == ("pcs", 3)


def test_convert_roundtrip_and_server():
    rdir = TMP / "Recipes"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "Pancakes.md").write_text(SOURCE)
    (rdir / "Shopping.md").write_text("not a recipe")
    (TMP / "Pantry.md").write_text("- [ ] chickpeas\n- [x] used up\n- spinach\n")

    assert vault.scan_once() == 2
    out = (rdir / "Pancakes.md").read_text()
    print(out)
    assert (rdir / "_originals" / "Pancakes.md").read_text() == SOURCE
    assert "tbsp" not in out.split("## Ingredients")[1].split("## Steps")[0]
    assert "- [ ] 480 g flour" not in out and "- [ ] 255 g flour" not in out
    r = parse(out, "Pancakes")
    assert r.servings == 4 and r.nutrition["kcal"] == 400
    items = {i.name: i for g in r.groups for i in g.items}
    assert items["milk"].quantity == 360 and items["milk"].unit == "ml"
    assert items["sugar"].unit == "g" and items["salt"].quantity == 6
    assert items["eggs"].unit == "pcs" and items["pepper"].unit == "to taste"
    assert items["butter (melted)"].quantity == 42
    assert len(r.steps) == 2 and r.notes
    assert render(r).split("## Ingredients")[1] == out.split("## Ingredients")[1]
    # second scan: nothing new (not-recipe remembered)
    assert vault.scan_once() == 1  # Shopping.md is re-checked but skipped by hash
    assert (rdir / "Shopping.md").read_text() == "not a recipe"

    from fastapi.testclient import TestClient
    from recipehub.server import app
    app.state.no_watch = True
    with TestClient(app) as c:
        signup(c)
        lst = c.get("/api/recipes").json()
        assert [x["title"] for x in lst["recipes"]] == ["Grandma's Pancakes"]
        assert lst["pending"] == ["Shopping"]
        rec = c.get("/api/recipe", params={"path": "Pancakes"}).json()
        assert rec["groups"][0]["items"][0]["unit"] == "g"
        assert c.post("/api/recipe/group", json={"path": "Pancakes", "group": "Breakfast"}).json()["group"] == "Breakfast"
        assert c.get("/api/recipes").json()["recipes"][0]["group"] == "Breakfast"
        assert parse(out, "Subfolder/Pancakes").group == "Subfolder"
        assert c.get("/api/recipe", params={"path": "../../etc/passwd"}).status_code in (400, 404)
        assert c.get("/api/pantry").json()["items"] == ["chickpeas", "spinach"]
        ideas = c.post("/api/ideas", json={"items": ["flour", "milk"], "servings": 2}).json()["ideas"]
        g = c.post("/api/generate", json={"items": ["flour", "milk"], "servings": 2, "idea": ideas[0]}).json()
        assert g["servings"] == 2 and "generated" in g["tags"]
        salt = next(item for item in g["groups"][0]["items"] if item["name"] == "salt")
        assert (salt["quantity"], salt["unit"]) == (0.333333, "tbsp")
        saved = c.post("/api/save", json={"recipe": g}).json()["path"]
        assert saved == "Grandma's Pancakes"
        assert c.post("/api/save", json={"recipe": g}).json()["path"] == "Grandma's Pancakes (2)"
        assert c.get("/").status_code == 200 and c.get("/static/app.js").status_code == 200


def test_ask_for_recipe():
    from fastapi.testclient import TestClient
    from recipehub import feedback, llm, nutrition
    from recipehub.schema import NUTRIENTS
    from recipehub.server import app

    calls = []
    draft_prompts = []
    review_started = threading.Event()
    release_review = threading.Event()
    review_fails = False
    codex_fails = False
    agy_fails = False

    def fake_ollama(schema, system, prompt, temperature, think, **options):
        assert "ingredient_groups" in schema["properties"]
        if options.get("model") == "large-local-test":
            assert options["model"] == "large-local-test" and think is True
            calls.append(("ollama review", think))
            return corrected()
        calls.append(("draft", think))
        draft_prompts.append(prompt)
        draft = Extracted.model_validate(EXTRACTED)
        pepper = draft.ingredient_groups[0].ingredients[-1]
        pepper.note = "to taste"
        pepper.metric_unit = "g"
        pepper.metric_quantity = 0
        return draft.model_dump()

    def fake_claude(schema, system, prompt, temperature, **options):
        calls.append(("review", None))
        assert "Pancakes for 4" in prompt and '"ingredient_groups"' in prompt
        assert "Approved examples" not in prompt
        review_started.set()
        assert release_review.wait(timeout=5)
        if review_fails:
            raise llm.LLMError("Test review failure")
        return corrected()

    def corrected():
        revised = Extracted.model_validate(EXTRACTED)
        revised.title = "Reviewed Pancakes"
        revised.ingredient_groups[0].ingredients[1].metric_quantity = 200
        return revised.model_dump() | {"review_notes": {
            "details": "Clarified the title.",
            "ingredients": "Reduced milk to 200 ml.",
            "steps": "Checked the cooking steps.",
            "notes": "Checked the preparation notes.",
        }}

    def fake_codex(schema, system, prompt, timeout, **kw):
        calls.append(("codex", None))
        assert '"metric_quantity":360.0' in prompt
        if codex_fails:
            raise llm.LLMError("Test Codex failure")
        return corrected()

    def fake_agy(schema, system, prompt, timeout, **kw):
        calls.append(("agy", None))
        if agy_fails:
            raise llm.LLMError("Test Antigravity failure")
        return corrected()

    def start(client, message="Pancakes for 4"):
        response = client.post("/api/ask", json={"message": message})
        assert response.status_code == 202
        return "/api/ask/" + response.json()["id"]

    def wait_for_result(client, url):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = client.get(url).json()
            if job["stage"] in ("done", "failed"):
                return job
            time.sleep(0.01)
        raise AssertionError("Recipe request did not finish")

    app.state.no_watch = True
    with (
        patch.object(generator, "chat_json", llm.chat_json),
        patch.object(pipeline, "chat_json", llm.chat_json),
        patch.object(llm, "_ollama", fake_ollama),
        patch.object(llm, "_claude", fake_claude),
        patch.object(llm, "_codex", fake_codex),
        patch.object(llm, "_agy", fake_agy),
        patch.object(llm.CFG, "llm_backend", "claude"),
        patch.object(llm.CFG, "recipe_think", True),
        patch.object(llm.CFG, "recipe_nutrition_fetch", False),
        patch.object(generator, "reviewers", return_value={"claude": "Claude", "codex": "Codex", "agy": "Antigravity"}),
        patch.object(nutrition, "DB_PATH", TMP / "test-nutrition.db"),
        TestClient(app) as client,
    ):
        signup(client)
        assert client.post("/api/ask", json={"message": "  "}).status_code == 422
        with patch.object(llm.CFG, "recipe_review", False):
            job = wait_for_result(client, start(client))
            assert job["stage"] == "done" and job["reviewer"] is None
            draft_url = "/api/drafts/" + job["draft_id"]
            unreviewed = client.get(draft_url).json()
            assert unreviewed["review_notes"] is None and not unreviewed["recipe"]["nutrition"]
            assert client.get("/api/recipes").json()["draft_count"] == 1
            assert client.post(draft_url + "/discard", json={"revision": 0}).status_code == 200
            assert client.get(draft_url).status_code == 404
            assert client.get("/api/recipes").json()["draft_count"] == 0
            assert calls == [("draft", True)]
        con = nutrition.db()
        try:
            for name in ("flour", "milk", "eggs", "sugar", "salt", "butter", "oil"):
                nutrition.put_item(con, name, {key: 100 if key == "kcal" else 0 for key in NUTRIENTS},
                                   source="manual", verified=1, density_g_ml=1, piece_g=50)
        finally:
            con.close()
        calls.clear()
        with patch.object(llm.CFG, "recipe_review", True):
            url = start(client)
            try:
                assert review_started.wait(timeout=5)
                assert client.get(url).json() == {"stage": "reviewing", "reviewer": "Claude"}
                assert client.post("/api/ask", json={"message": "Pancakes for 4"}).status_code == 409
            finally:
                release_review.set()
            job = wait_for_result(client, url)
            assert job["stage"] == "done" and job["reviewer"] == "Claude"
            assert calls == [("draft", True), ("review", None)]
            draft_url = "/api/drafts/" + job["draft_id"]
            draft = client.get(draft_url).json()
            assert draft["review_notes"]["ingredients"] == "Reduced milk to 200 ml."
            assert draft["recipe"]["title"] == "Grandma's Pancakes"
            assert draft["suggested"]["title"] == "Reviewed Pancakes"
            assert draft["pending"] == ["details", "ingredients"]
            assert len(client.get("/api/drafts").json()) == 1
            assert client.post(draft_url + "/approve", json={"revision": 0}).status_code == 409
            draft = client.post(draft_url + "/section", json={
                "section": "details", "decision": "decline", "revision": 0,
            }).json()
            assert draft["recipe"]["title"] == "Grandma's Pancakes"
            assert client.post(draft_url + "/section", json={
                "section": "ingredients", "decision": "approve", "revision": 0,
            }).status_code == 409
            draft = client.post(draft_url + "/section", json={
                "section": "ingredients", "decision": "approve", "revision": draft["revision"],
            }).json()
            draft["recipe"]["notes"] = ["Use a cast-iron pan."]
            draft = client.post(draft_url + "/section", json={
                "section": "notes", "decision": "edit", "revision": draft["revision"], "recipe": draft["recipe"],
            }).json()
            assert draft["pending"] == [] and draft["recipe"]["notes"] == ["Use a cast-iron pan."]
            assert client.get("/api/recipes").json()["draft_count"] == 1
            assert client.get(draft_url).json()["decisions"] == {
                "details": "decline", "ingredients": "approve", "notes": "edit",
            }
            assert not feedback.examples("Pancakes with apples")
            save_body = {"revision": draft["revision"], "learn": True}
            with patch.object(feedback, "save", side_effect=OSError("test write failure")):
                partial = client.post(draft_url + "/approve", json=save_body).json()
                assert partial["feedback_saved"] is False
            saved = partial["path"]
            assert client.post(draft_url + "/approve", json=save_body).json() == {"path": saved, "feedback_saved": True}
            actual = client.get("/api/recipe", params={"path": saved}).json()
            assert actual["nutrition_source"] == "ingredient_database" and actual["nutrition"]["kcal"] == 178
            assert actual["title"] == "Grandma's Pancakes" and "Use a cast-iron pan." in actual["notes"]
            salt = next(item for item in actual["groups"][0]["items"] if item["name"] == "salt")
            assert (salt["quantity"], salt["unit"]) == (0.333333, "tbsp")
            assert client.get("/api/drafts").json() == []
            assert client.get("/api/recipes").json()["draft_count"] == 0
            assert client.post(draft_url + "/discard", json=save_body).status_code == 409
            assert not feedback.examples("Pancakes for 4")
            assert not feedback.examples("Roasted broccoli")
            with patch.object(llm.CFG, "recipe_review", False):
                result = wait_for_result(client, start(client, "Pancakes with apples"))
                assert result["stage"] == "done"
                assert '["milk", 200.0, "ml"]' in draft_prompts[-1]
                assert "Recipe request:\nPancakes with apples" in draft_prompts[-1]
                assert "360.0" not in draft_prompts[-1]
            calls.clear()
            review_fails = True
            job = wait_for_result(client, start(client))
            assert job["stage"] == "done" and job["reviewer"] == "Codex"
            assert calls == [("draft", True), ("review", None), ("codex", None)]
            calls.clear()
            codex_fails = True
            job = wait_for_result(client, start(client))
            assert job["stage"] == "done" and job["reviewer"] == "Antigravity"
            assert calls == [("draft", True), ("review", None), ("codex", None), ("agy", None)]
            calls.clear()
            agy_fails = True
            job = wait_for_result(client, start(client))
            assert job["stage"] == "done" and job["reviewer"] is None
            assert "Test review failure" in client.get("/api/drafts/" + job["draft_id"]).json()["review_error"]
            assert calls == [("draft", True), ("review", None), ("codex", None), ("agy", None)]
            calls.clear()
            with (
                patch.object(generator, "reviewers", return_value={"ollama": "Ollama (large-local-test)"}),
                patch.object(llm.CFG, "recipe_review_model", "large-local-test"),
            ):
                job = wait_for_result(client, start(client))
                assert job["stage"] == "done" and job["reviewer"] == "Ollama (large-local-test)"
                assert calls == [("draft", True), ("ollama review", True)]
        with patch.object(llm.CFG, "recipe_review", False), patch.object(llm.CFG, "llm_backend", "ollama"):
            response = client.post("/api/drafts/from-idea", json={
                "items": ["flour", "milk"], "servings": 3, "idea": IDEAS["ideas"][0],
            })
            assert response.status_code == 202
            job = wait_for_result(client, "/api/ask/" + response.json()["id"])
            draft = client.get("/api/drafts/" + job["draft_id"]).json()
            assert draft["recipe"]["servings"] == 3 and draft["reviewer"] is None


def test_improve_saved_recipe():
    from fastapi.testclient import TestClient

    from recipehub import drafts
    from recipehub.schema import ImprovedRecipe, ReviewedImprovement
    from recipehub.server import app

    source = pipeline.build_recipe(Extracted(**EXTRACTED), source="fixture", include_nutrition=False)
    source.title = "Weeknight Pancakes"
    source.tags = sorted({*source.tags, "recipe"})
    source.step_notes = ["Use a whisk.", ""]
    original_path = vault.save_new(source, "Breakfast")
    original_file = vault.resolve(original_path)
    original_text = original_file.read_text()
    original = parse(original_text, original_path)
    raw_ingredients = [
        ing(item.name, item.quantity, item.unit, {"ml": "liquid", "pcs": "countable"}.get(item.unit, "solid"),
            item.quantity, item.unit)
        for item in original.groups[0].items
    ]
    proposal = {
        **EXTRACTED, "title": original.title, "tags": original.tags,
        "ingredient_groups": [{"title": "", "ingredients": raw_ingredients}],
        "steps": [*original.steps, "Rest the cooked pancakes for 1 minute."],
        "step_notes": [*original.step_notes, ""],
        "notes": [*original.notes, "Serve immediately."],
    }

    def fake_improvement(schema, system, prompt, **kwargs):
        assert "Use a whisk." in prompt
        assert "Keep unrelated details" in system
        if schema is ImprovedRecipe:
            assert "Add a resting step" in prompt
            return schema(**proposal)
        assert schema is ReviewedImprovement and "Draft recipe (JSON)" in prompt
        return schema(**{**proposal, "review_notes": dict.fromkeys(drafts.SECTIONS, "Checked.")})

    def submit(client):
        response = client.post("/api/drafts/from-recipe", json={
            "path": original_path, "message": "Add a resting step",
        })
        assert response.status_code == 202
        draft_id = response.json()["id"]
        for _ in range(100):
            job = client.get("/api/ask/" + draft_id).json()
            if job["stage"] in ("done", "failed"):
                return draft_id, job
            time.sleep(0.01)
        raise AssertionError("Improvement job did not finish")

    app.state.no_watch = True
    with TestClient(app) as client, patch.object(generator, "chat_json", side_effect=fake_improvement):
        signup(client)
        with (
            patch.object(generator.CFG, "recipe_review", True),
            patch.object(generator, "reviewers", return_value={"ollama": "Local reviewer"}),
        ):
            draft_id, job = submit(client)
        assert job["stage"] == "done", job
        url = "/api/drafts/" + draft_id
        draft = client.get(url).json()
        assert draft["reviewer"] == "Local reviewer"
        assert draft["original"]["path"] == original_path
        assert draft["original"]["steps"] == original.steps
        assert draft["suggested"]["steps"][-1] == proposal["steps"][-1]
        assert draft["pending"] == ["steps", "notes"]
        assert client.post(url + "/approve", json={"revision": 0}).status_code == 409
        for section, decision in (("steps", "approve"), ("notes", "decline")):
            response = client.post(url + "/section", json={
                "section": section, "decision": decision, "revision": draft["revision"],
            })
            assert response.status_code == 200
            draft = response.json()
        with patch.object(drafts, "calculate_nutrition"), patch.object(drafts.CFG, "auto_translate", False):
            response = client.post(url + "/approve", json={"revision": draft["revision"]})
        assert response.status_code == 200, response.text
        improved_path = response.json()["path"]
        assert improved_path.startswith("Breakfast/") and improved_path != original_path
        assert original_file.read_text() == original_text
        improved = parse(vault.resolve(improved_path).read_text())
        assert improved.steps == proposal["steps"] and improved.step_notes[0] == "Use a whisk."
        assert improved.notes == original.notes

        with patch.object(generator.CFG, "recipe_review", False):
            proposal["step_notes"] = ["Misaligned note."]
            invalid_id, job = submit(client)
        assert job["stage"] == "failed" and "matching step-note entry" in job["error"]
        assert client.get("/api/drafts/" + invalid_id).status_code == 404


def test_codex_review_schema():
    import json

    from recipehub import llm
    from recipehub.schema import ReviewedRecipe

    def run(cmd, **kwargs):
        assert cmd[cmd.index("--model") + 1] == "test-codex-model"
        assert 'model_reasoning_effort="low"' in cmd
        schema_path = Path(cmd[cmd.index("--output-schema") + 1])
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        for obj in (schema, schema["properties"]["review_notes"],
                    schema["properties"]["ingredient_groups"]["items"]):
            assert obj["required"] == list(obj["properties"])
            assert obj["additionalProperties"] is False
        assert "group" in schema["required"]
        assert schema["properties"]["group"]["type"] == "string"
        assert "default" not in schema["properties"]["group"]
        assert {"type": "null"} in schema["properties"]["prep_minutes"]["anyOf"]

        result_path = Path(cmd[cmd.index("--output-last-message") + 1])
        result_path.write_text(json.dumps(EXTRACTED | {
            "group": "Breakfast",
            "review_notes": dict.fromkeys(("details", "ingredients", "steps", "notes"), "Checked."),
        }), encoding="utf-8")
        return llm.subprocess.CompletedProcess(cmd, 0)

    with patch.object(llm.CFG, "codex_model", "test-codex-model"), \
            patch.object(llm.CFG, "codex_reasoning_effort", "low"), \
            patch.object(llm.subprocess, "run", side_effect=run):
        reviewed = llm.chat_json(ReviewedRecipe, "Review this recipe", "Pancakes", backend="codex", retries=0)
    assert reviewed.group == "Breakfast"
    assert reviewed.review_notes.steps == "Checked."
    assert "group" not in ReviewedRecipe.model_json_schema()["required"]


def test_local_evaluation():
    from recipehub import evaluation

    draft = Extracted(**EXTRACTED)
    draft.servings = 1
    draft.prep_minutes, draft.cook_minutes = 5, 10
    draft.ingredient_groups[0].ingredients = [
        RawIngredient(**ing("spinach", 100, "g", "solid", 100, "g")),
        RawIngredient(**ing("eggs", 2, "pcs", "countable", 2, "pcs")),
        RawIngredient(**ing("paprika", 0.125, "tbsp", "solid", 0.125, "tbsp")),
    ]
    draft.steps.append("Add 0.125 tbsp paprika.")
    assert all(evaluation.check_draft("quick-eggs", draft).values())
    draft.steps.append("Add 150 g spinach. Serve with toast and 1 tbsp oil.")
    checks = evaluation.check_draft("quick-eggs", draft)
    assert not checks["excluded_ingredients"] and not checks["metric_steps"]
    assert not checks["step_amounts_within_listed_totals"]
    with patch.object(evaluation, "draft_recipe", return_value=draft) as generate:
        assert evaluation.main(["--case", "quick-eggs"]) == 1
        assert generate.call_args.kwargs["use_examples"] is False
        assert evaluation.main(["--case", "quick-eggs", "--examples"]) == 1
        assert generate.call_args.kwargs["use_examples"] is True


def test_validation_gate():
    """A conversion that breaks the contract is retried once with its errors, then the fallback runs,
    and when everything fails the original stays untouched."""
    from recipehub import index
    from recipehub.config import CFG
    rdir = TMP / "Recipes"
    object.__setattr__(CFG, "llm_backend", "ollama")
    object.__setattr__(CFG, "convert_fallback", "claude")

    # first answer invents steps, the retry is told why and fixes it
    (rdir / "Retry.md").write_text(SOURCE)
    CALLS.clear(); BAD_QUOTES["n"] = 1
    vault.scan_once()
    assert "recipehub: 1" in (rdir / "Retry.md").read_text()
    assert len(CALLS) == 2 and CALLS[0][0] == "ollama" and CALLS[1][0] == "ollama"
    assert "broke these rules" in CALLS[1][1] and "not in the original" in CALLS[1][1]

    # local model fails twice, the fallback converts it
    (rdir / "Fallback.md").write_text(SOURCE)
    CALLS.clear(); BAD_QUOTES["n"] = 2
    vault.scan_once()
    assert "recipehub: 1" in (rdir / "Fallback.md").read_text()
    assert [b for b, _ in CALLS] == ["ollama", "ollama", "claude"]

    # everything fails: the original is kept, the state says why, and the next scan does not retry
    (rdir / "Rejected.md").write_text(SOURCE)
    CALLS.clear(); BAD_QUOTES["n"] = 99
    vault.scan_once()
    assert (rdir / "Rejected.md").read_text() == SOURCE
    assert not (rdir / "_originals" / "Rejected.md").exists()
    state = index.get_conversion_state("Rejected")
    assert state["status"] == "rejected" and "V5" in state["error"], state
    assert len(CALLS) == 4
    CALLS.clear(); vault.scan_once()
    assert CALLS == []
    BAD_QUOTES["n"] = 0
    object.__setattr__(CFG, "convert_fallback", "")


def test_manual_recipe():
    from fastapi.testclient import TestClient
    from recipehub import manual
    from recipehub.config import CFG
    from recipehub.server import app
    rdir = TMP / "Recipes"
    (rdir / "Breakfast").mkdir(parents=True, exist_ok=True)
    object.__setattr__(CFG, "convert_fallback", "")

    ok = manual.parse_line("150 g All-Purpose Flour (optionally gluten-free)")
    assert ok.ok and (ok.ing.quantity, ok.ing.unit) == (150, "g") and ok.ing.name == "All-Purpose Flour (optionally gluten-free)"
    cup = manual.parse_line("1 1/2 cups milk").ing
    assert (cup.quantity, cup.unit) == (360, "ml")
    assert manual.parse_line("½ tsp salt").ing.unit == "g"
    assert manual.parse_line("to taste Salt").ing.unit == "to taste"
    assert manual.parse_line("3 cloves garlic").ing.unit == "pcs"
    for bad in ("2 Eggs", "flour", "1 cup flour (a) (b)", "1 cup [[flour]]", "0 g flour", "5 parsecs flour"):
        assert not manual.parse_line(bad).ok, bad

    def add(c, **over):
        body = {"title": "quick pancakes", "course": "Breakfast", "servings": 4,
                "ingredients": ["250 g flour", "2 pcs eggs", "300 ml milk"],
                "method": "mix everything and rest 10 minutes, fry 2-3 min per side"} | over
        r = c.post("/api/recipes/manual", json=body)
        if r.status_code != 202:
            return r
        for _ in range(100):
            job = c.get("/api/recipes/manual/" + r.json()["id"]).json()
            if job["stage"] in ("done", "failed"):
                return job
            time.sleep(0.05)
        raise AssertionError("manual job did not finish")

    app.state.no_watch = True
    with TestClient(app) as c:
        signup(c)
        assert "Breakfast" in c.get("/api/courses").json()["courses"]
        parsed = c.post("/api/ingredients/parse", json={"text": "250 g flour\n- 2 pcs eggs\nsome salt"}).json()["items"]
        assert [p["ok"] for p in parsed] == [True, True, False]
        job = add(c)
        assert job["stage"] == "done", job
        assert job["path"] == "Breakfast/Quick Pancakes", job
        note = (rdir / "Breakfast" / "Quick Pancakes.md").read_text()
        r = parse(note, "Breakfast/Quick Pancakes")
        assert r.title == "Quick Pancakes" and r.servings == 4 and r.group == "Breakfast"
        assert [(i.name, i.quantity, i.unit) for g in r.groups for i in g.items] == [
            ("flour", 250, "g"), ("eggs", 2, "pcs"), ("milk", 300, "ml")]
        original = (rdir / "_originals" / "Breakfast" / "Quick Pancakes.md").read_text()
        assert "250 g flour" in original and "mix everything" in original
        from recipehub.validate import errors, validate_text
        assert not errors(validate_text(note, original))
        assert "spelling, grammar" in manual.MANUAL_SYSTEM and "Never change the meaning" in manual.MANUAL_SYSTEM
        assert "spelling, grammar" not in pipeline.EXTRACT_SYSTEM  # grammar rule is for typed recipes only
        # same title again gets a new name, nothing is overwritten
        assert add(c)["path"] == "Breakfast/Quick Pancakes (2)"
        # bad inputs never reach the model
        CALLS.clear()
        assert add(c, ingredients=["2 Eggs"]).status_code == 422
        assert add(c, ingredients=[]).status_code == 422
        assert add(c, course="../etc").status_code == 422
        assert add(c, course="_originals").status_code == 422
        assert add(c, course="Nope").status_code == 422
        assert CALLS == []
        # the model's steps do not match the typed method: retried once, then rejected, nothing written
        BAD_QUOTES["n"] = 9
        failed = add(c, title="Rejected one")
        assert failed["stage"] == "failed" and "V5" not in failed["error"] and "format" in failed["error"], failed
        assert not (rdir / "Breakfast" / "Rejected one.md").exists()
        assert not (rdir / "_originals" / "Breakfast" / "Rejected one.md").exists()
        BAD_QUOTES["n"] = 0


if __name__ == "__main__":
    test_units()
    test_convert_roundtrip_and_server()
    test_validation_gate()
    test_manual_recipe()
    test_ask_for_recipe()
    test_codex_review_schema()
    test_local_evaluation()
    print("ALL OK")
