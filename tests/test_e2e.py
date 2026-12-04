"""End-to-end test with a stubbed model (no Ollama needed).

Run:  python -m pytest -q tests   (or: python tests/test_e2e.py)
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update(VAULT_DIR=str(TMP), RECIPES_SUBDIR="Recipes", STATE_DIR=str(TMP / ".state"),
                  SETTLE_SECONDS="0", PANTRY_NOTE="Pantry.md")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recipehub import generator, pipeline, vault  # noqa: E402
from recipehub.markdown_io import parse, render  # noqa: E402
from recipehub.schema import Extracted, Ideas, NutriResult  # noqa: E402
from recipehub.units import finalize  # noqa: E402
from recipehub.schema import RawIngredient  # noqa: E402

SOURCE = """Grandma's pancakes
2 cups flour, 1 1/2 cups milk, 2 eggs, 2 tbsp sugar, 1 tsp salt, 3 tbsp melted butter, 1 tbsp oil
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


def fake_chat(model_cls, system, user, temperature=0.2, retries=2):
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
        lst = c.get("/api/recipes").json()
        assert [x["title"] for x in lst["recipes"]] == ["Grandma's Pancakes"]
        assert lst["pending"] == ["Shopping"]
        rec = c.get("/api/recipe", params={"path": "Pancakes"}).json()
        assert rec["groups"][0]["items"][0]["unit"] == "g"
        assert c.get("/api/recipe", params={"path": "../../etc/passwd"}).status_code in (400, 404)
        assert c.get("/api/pantry").json()["items"] == ["chickpeas", "spinach"]
        ideas = c.post("/api/ideas", json={"items": ["flour", "milk"], "servings": 2}).json()["ideas"]
        g = c.post("/api/generate", json={"items": ["flour", "milk"], "servings": 2, "idea": ideas[0]}).json()
        assert g["servings"] == 2 and "generated" in g["tags"]
        saved = c.post("/api/save", json={"recipe": g}).json()["path"]
        assert saved == "Grandma's Pancakes"
        assert c.post("/api/save", json={"recipe": g}).json()["path"] == "Grandma's Pancakes (2)"
        assert c.get("/").status_code == 200 and c.get("/static/app.js").status_code == 200


if __name__ == "__main__":
    test_units()
    test_convert_roundtrip_and_server()
    print("ALL OK")
