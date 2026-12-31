"""Tests for the SQLite recipe index, FTS5 search, incremental sync, and state migration.

Run:  .venv/bin/python tests/test_index.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp())
os.environ.update(
    VAULT_DIR=str(TMP),
    RECIPES_SUBDIR="Recipes",
    STATE_DIR=str(TMP / ".state"),
    SETTLE_SECONDS="0",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recipehub import generator, index, vault  # noqa: E402
from recipehub.config import CFG  # noqa: E402
from recipehub.markdown_io import render  # noqa: E402
from recipehub.schema import Ing, IngGroup, Recipe  # noqa: E402
from tests.auth_helpers import signup  # noqa: E402


def _make_recipe(
    title: str,
    *,
    group: str = "Mains",
    tags: list[str] | None = None,
    prep_min: int = 10,
    cook_min: int = 20,
    kcal: float = 450,
    ingredients: list[str] | None = None,
    description: str = "",
) -> Recipe:
    ing_items = [Ing(name=n, quantity=100, unit="g") for n in (ingredients or ["salt", "olive oil"])]
    return Recipe(
        title=title,
        group=group,
        description=description or f"Tasty {title}.",
        servings=2,
        prep_min=prep_min,
        cook_min=cook_min,
        tags=tags or ["recipe"],
        groups=[IngGroup(title="", items=ing_items)],
        steps=["Combine ingredients and cook for 15 min."],
        notes=[],
        nutrition={"kcal": kcal, "protein_g": 20.0},
    )


def _write_recipe(rel_name: str, recipe: Recipe) -> Path:
    p = CFG.recipes_dir / f"{rel_name}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render(recipe), encoding="utf-8")
    return p


def test_legacy_state_json_migration():
    CFG.state_file.parent.mkdir(parents=True, exist_ok=True)
    CFG.state_file.write_text(
        json.dumps({
            "OldNote": {"hash": "abc123", "status": "not_recipe"},
            "Broken": {"hash": "def456", "status": "failed", "fails": 3, "error": "boom"},
        }),
        encoding="utf-8",
    )
    index.reset_init_cache()
    s1 = index.get_conversion_state("OldNote")
    assert s1 == {"hash": "abc123", "status": "not_recipe", "fails": 0, "error": ""}
    s2 = index.get_conversion_state("Broken")
    assert s2 == {"hash": "def456", "status": "failed", "fails": 3, "error": "boom"}
    # Updating and clearing state works cleanly
    index.set_conversion_state("Broken", None)
    assert index.get_conversion_state("Broken") is None


def test_incremental_sync_and_external_edits():
    rdir = CFG.recipes_dir
    rdir.mkdir(parents=True, exist_ok=True)

    p1 = _write_recipe("Curry", _make_recipe(
        "Chickpea Curry", group="Mains", tags=["vegan", "curry"],
        prep_min=10, cook_min=20, kcal=420, ingredients=["chickpeas", "coconut milk", "spinach"],
    ))
    p2 = _write_recipe("Soup", _make_recipe(
        "Käsesuppe", group="Soups", tags=["quick", "vegetarian"],
        prep_min=5, cook_min=15, kcal=310, ingredients=["cheese", "leek", "vegetable stock"],
    ))
    pending = rdir / "RawNote.md"
    pending.write_text("Just a raw note without frontmatter", encoding="utf-8")

    # Initial sync parses all 3 files
    st1 = index.sync()
    assert st1 == {"added_or_updated": 3, "deleted": 0, "total": 3}

    # Second sync with no disk changes parses 0 files
    with patch.object(index, "_parse_file", wraps=index._parse_file) as spy:
        st2 = index.sync()
        assert st2 == {"added_or_updated": 0, "deleted": 0, "total": 3}
        assert spy.call_count == 0

    # External edit (size & mtime change) re-parses only the edited file
    time.sleep(0.02)
    _write_recipe("Curry", _make_recipe(
        "Spicy Chickpea Curry", group="Mains", tags=["vegan", "spicy"],
        prep_min=10, cook_min=25, kcal=460, ingredients=["chickpeas", "coconut milk", "chili"],
    ))
    with patch.object(index, "_parse_file", wraps=index._parse_file) as spy:
        st3 = index.sync()
        assert st3 == {"added_or_updated": 1, "deleted": 0, "total": 3}
        assert spy.call_count == 1

    # scan_once skips already-indexed canonical recipes without reading them
    read_paths = []
    orig_read_text = Path.read_text

    def tracking_read(self, *args, **kwargs):
        read_paths.append(self.name)
        return orig_read_text(self, *args, **kwargs)

    index.set_conversion_state("RawNote", {"hash": "x", "status": "not_recipe"})
    with patch.object(Path, "read_text", tracking_read):
        with patch.object(vault, "convert_text", return_value=None):
            vault.scan_once()
    assert "Curry.md" not in read_paths
    assert "Soup.md" not in read_paths
    assert "RawNote.md" in read_paths

    # Deleting a file prunes it from the index
    p2.unlink()
    st4 = index.sync()
    assert st4["deleted"] == 1
    assert index.query_recipes(q="kase")["total"] == 0
    assert index.query_recipes(q="spicy")["total"] == 1
    p1.unlink()
    pending.unlink()
    index.sync()


def test_scale_350_recipes_search_filters_and_similar():
    groups = ["Breakfast", "Mains", "Soups", "Salads", "Desserts"]
    for i in range(350):
        g = groups[i % len(groups)]
        tags = ["recipe", g.lower()]
        if i % 3 == 0:
            tags.append("vegan")
        if i % 5 == 0:
            tags.append("quick")
        ings = [f"ingredient{i % 20}", "garlic" if i % 4 == 0 else "onion"]
        if i == 123:
            title = "Crème Brûlée Special"
            ings = ["heavy cream", "vanilla bean", "egg yolks", "sugar"]
            tags = ["recipe", "desserts", "french"]
        else:
            title = f"Recipe Number {i:03d} ({g})"
        _write_recipe(
            f"{g}/recipe_{i:03d}",
            _make_recipe(
                title,
                group=g,
                tags=tags,
                prep_min=5 + (i % 15),
                cook_min=10 + (i % 40),
                kcal=200 + (i % 6) * 100,
                ingredients=ings,
            ),
        )

    t0 = time.perf_counter()
    st = index.sync()
    t_initial = time.perf_counter() - t0
    assert st["added_or_updated"] == 350
    assert st["total"] == 350

    # Warm incremental sync should be very fast and parse 0 files
    t1 = time.perf_counter()
    st_warm = index.sync()
    t_warm = time.perf_counter() - t1
    assert st_warm["added_or_updated"] == 0
    print(f"350 recipes: initial index={t_initial:.3f}s, warm sync={t_warm*1000:.1f}ms")

    # Diacritic-insensitive FTS5 search + prefix match
    res = index.query_recipes(q="creme brul", sync_first=False)
    assert res["total"] == 1
    assert res["recipes"][0]["title"] == "Crème Brûlée Special"

    # Punctuation-heavy query should never throw FTS5 syntax errors
    assert index.query_recipes(q='C++ "quoted" -- (test!)', sync_first=False)["total"] == 0
    assert index.query_recipes(q="---", sync_first=False)["total"] == 0

    # Filters: group, tag, max_min, max_kcal, sort, pagination
    res_group = index.query_recipes(group="Soups", sync_first=False)
    assert res_group["total"] == 70

    res_tag = index.query_recipes(tag="french", sync_first=False)
    assert res_tag["total"] == 1

    res_quick = index.query_recipes(max_min=20, sort="quick", sync_first=False)
    assert res_quick["total"] > 0
    assert all(r["total_min"] <= 20 for r in res_quick["recipes"])
    mins = [r["total_min"] for r in res_quick["recipes"]]
    assert mins == sorted(mins)

    res_kcal = index.query_recipes(max_kcal=300, sort="kcal", limit=10, offset=5, sync_first=False)
    assert len(res_kcal["recipes"]) == 10
    assert res_kcal["total"] > 10
    assert all(r["kcal"] <= 300 for r in res_kcal["recipes"])

    # Fast similar-recipe lookup via FTS5
    sim = generator._similar(["vanilla bean", "heavy cream"], k=2)
    assert sim and sim[0].title == "Crème Brûlée Special"

    # FastAPI endpoint test with query params
    from fastapi.testclient import TestClient
    from recipehub.server import app
    app.state.no_watch = True
    with TestClient(app) as client:
        signup(client)
        r = client.get("/api/recipes", params={"q": "vanilla", "tag": "french"}).json()
        assert r["total"] == 1
        assert r["recipes"][0]["title"] == "Crème Brûlée Special"
        r_page = client.get("/api/recipes", params={"group": "Mains", "limit": 5, "offset": 0}).json()
        assert r_page["total"] == 70
        assert len(r_page["recipes"]) == 5


def test_pizza_v2_format_and_units():
    from fastapi.testclient import TestClient
    from recipehub.markdown_io import parse
    from recipehub.server import app

    md = """---
recipehub: 2
title: Margherita Test
group: Pizza
servings: 1
prep_min: 5
cook_min: 7
tags:
- classic
- pizza
- recipe
pizza:
  style: classic
  base_diameter_in: 12
  dough: Pizza/Dough/Pizza Dough Recipe
converted: '2026-12-05'
---

# Margherita Test

> Classic tomato, fresh mozzarella, and basil.

## Ingredients

### Before baking

- [ ] 0.5 cup crushed San Marzano tomatoes
- [ ] 12 slices spicy salami
- [ ] 2 cloves garlic (thinly sliced)
- [ ] 1 pinch sea salt

### After baking

- [ ] 8 leaves fresh basil
- [ ] 1 tbsp extra-virgin olive oil
- [ ] 1 handful fresh rocket
- [ ] black pepper — to taste

## Steps

1. [ ] Spread the sauce and bake for 7 minutes.

## Notes

- Dough: [[Pizza/Dough/Pizza Dough Recipe]]
"""
    p = CFG.recipes_dir / "Pizza" / "Margherita Test.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(md, encoding="utf-8")

    r = parse(md, "Pizza/Margherita Test")
    assert r.pizza is not None
    assert r.pizza.style == "classic"
    assert r.pizza.base_diameter_in == 12
    assert r.pizza.dough == "Pizza/Dough/Pizza Dough Recipe"
    units = {(i.name, i.unit, i.quantity) for g in r.groups for i in g.items}
    assert ("crushed San Marzano tomatoes", "cup", 0.5) in units
    assert ("spicy salami", "slice", 12.0) in units
    assert ("garlic (thinly sliced)", "clove", 2.0) in units
    assert ("fresh basil", "leaf", 8.0) in units
    assert ("extra-virgin olive oil", "tbsp", 1.0) in units
    assert ("fresh rocket", "handful", 1.0) in units
    assert ("black pepper", "to taste", None) in units

    # Roundtrip through render -> parse preserves pizza spec and units
    r2 = parse(render(r), "Pizza/Margherita Test")
    assert r2.pizza == r.pizza
    assert len(r2.groups) == 2

    index.sync()
    app.state.no_watch = True
    with TestClient(app) as client:
        signup(client)
        data = client.get("/api/recipe", params={"path": "Pizza/Margherita Test"}).json()
        assert data["pizza"]["base_diameter_in"] == 12
        assert data["pizza"]["dough"] == "Pizza/Dough/Pizza Dough Recipe"
    p.unlink()
    index.sync()


if __name__ == "__main__":
    test_legacy_state_json_migration()
    test_incremental_sync_and_external_edits()
    test_scale_350_recipes_search_filters_and_similar()
    test_pizza_v2_format_and_units()
    print("ALL INDEX TESTS OK")
