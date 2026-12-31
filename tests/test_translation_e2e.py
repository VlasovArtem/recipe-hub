"""End-to-end tests for EN/RU multilingual recipes, bilingual generation, and CLI translate.

Run:  .venv/bin/python tests/test_translation_e2e.py
"""
from __future__ import annotations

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
    PANTRY_NOTE="Pantry.md",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from recipehub import drafts, generator, index, translations  # noqa: E402
from tests.auth_helpers import signup  # noqa: E402
from recipehub.__main__ import run_translate  # noqa: E402
from recipehub.markdown_io import parse, render  # noqa: E402
from recipehub.schema import (  # noqa: E402
    Converted,
    Extracted,
    Ing,
    IngGroup,
    NutriResult,
    PizzaSpec,
    Recipe,
    ReviewedRecipe,
)
from recipehub.server import app  # noqa: E402
from recipehub.translations import TranslatedBatch, TranslatedRecipeFields  # noqa: E402

CALL_LOG: list[tuple[str, str]] = []


def _make_pizza_recipe() -> Recipe:
    return Recipe(
        title="Margherita",
        group="Pizza",
        description="Classic Neapolitan pizza.",
        servings=2,
        prep_min=30,
        cook_min=12,
        tags=["pizza", "classic"],
        groups=[
            IngGroup(
                title="Before baking",
                items=[
                    Ing(name="tomato sauce", quantity=120, unit="g"),
                    Ing(name="mozzarella", quantity=150, unit="g"),
                ],
            ),
            IngGroup(
                title="After baking",
                items=[Ing(name="fresh basil", quantity=5, unit="g")],
            ),
        ],
        steps=["Stretch the dough and bake at 450 °C for 90 seconds."],
        notes=["Use San Marzano tomatoes."],
        pizza=PizzaSpec(
            dough_balls=2,
            ball_weight_g=250,
            hydration_pct=65,
            style="classic",
            oven_temp_c=450,
            bake_seconds=90,
        ),
        nutrition={
            "kcal": 620,
            "protein_g": 24,
            "fat_g": 22,
            "saturated_fat_g": 10,
            "carbs_g": 78,
            "sugar_g": 4,
            "fiber_g": 3,
            "salt_g": 2.1,
        },
    )


def _fake_chat_json(model_cls, system, user, **kwargs):
    CALL_LOG.append((model_cls.__name__, user[:120]))

    if model_cls is TranslatedRecipeFields:
        payload = json.loads(user)
        if "Margherita" in payload.get("title", ""):
            return TranslatedRecipeFields(
                title="Маргарита",
                description="Классическая неаполитанская пицца.",
                tags=["тег"] * len(payload.get("tags", [])),
                group_titles=["секция"] * len(payload.get("group_titles", [])),
                ingredient_names=["томатный соус", "моцарелла", "свежий базилик"][
                    : len(payload.get("ingredient_names", []))
                ],
                steps=["Растяните тесто и выпекайте при 450 °C 90 секунд."],
                notes=["Используйте томаты Сан-Марцано."],
            )
        if "Быстрый ужин" in payload.get("title", ""):
            return TranslatedRecipeFields(
                title="Quick Chicken and Spinach",
                description="Fast weeknight skillet for two.",
                tags=["tag"] * len(payload.get("tags", [])),
                group_titles=[""] * len(payload.get("group_titles", [])),
                ingredient_names=["chicken breast", "spinach"],
                steps=["Sear chicken for 6 minutes and wilt spinach."],
                notes=["Serve immediately."],
            )
        return TranslatedRecipeFields(
            title="Переведённый рецепт",
            description="Описание.",
            tags=[],
            group_titles=[""] * len(payload.get("group_titles", [])),
            ingredient_names=["ингредиент"] * len(payload.get("ingredient_names", [])),
            steps=["Шаг 1."] * len(payload.get("steps", [])),
            notes=["Заметка."] * len(payload.get("notes", [])),
        )

    if model_cls is TranslatedBatch:
        items_in = json.loads(user)["items"]
        out = []
        for item in items_in:
            if "Margherita" in item.get("title", ""):
                out.append(
                    TranslatedRecipeFields(
                        title="Маргарита",
                        description="Классическая неаполитанская пицца.",
                        tags=["тег"] * len(item.get("tags", [])),
                        group_titles=["секция"] * len(item.get("group_titles", [])),
                        ingredient_names=["томатный соус", "моцарелла", "свежий базилик"][
                            : len(item.get("ingredient_names", []))
                        ],
                        steps=["Растяните тесто и выпекайте при 450 °C 90 секунд."],
                        notes=["Используйте томаты Сан-Марцано."],
                    )
                )
            else:
                out.append(
                    TranslatedRecipeFields(
                        title=f"RU: {item.get('title', '')}",
                        description="Описание.",
                        tags=["тег"] * len(item.get("tags", [])),
                        group_titles=[""] * len(item.get("group_titles", [])),
                        ingredient_names=["ингредиент"] * len(item.get("ingredient_names", [])),
                        steps=["Шаг 1."] * len(item.get("steps", [])),
                        notes=["Заметка."] * len(item.get("notes", [])),
                    )
                )
        return TranslatedBatch(items=out)

    if model_cls is Extracted:
        return Extracted.model_validate(
            {
                "is_recipe": True,
                "title": "Быстрый ужин с курицей и шпинатом",
                "description": "Быстрый ужин на сковороде на двоих.",
                "servings": 2,
                "prep_minutes": 10,
                "cook_minutes": 12,
                "tags": ["быстро", "ужин"],
                "ingredient_groups": [
                    {
                        "title": "",
                        "ingredients": [
                            {
                                "name": "куриная грудка",
                                "note": "",
                                "original_quantity": 300,
                                "original_unit": "g",
                                "kind": "solid",
                                "metric_quantity": 300,
                                "metric_unit": "g",
                            },
                            {
                                "name": "шпинат",
                                "note": "",
                                "original_quantity": 100,
                                "original_unit": "g",
                                "kind": "solid",
                                "metric_quantity": 100,
                                "metric_unit": "g",
                            },
                        ],
                    }
                ],
                "steps": ["Обжарьте курицу 6 минут и добавьте шпинат."],
                "notes": ["Подавайте сразу."],
            }
        )

    if model_cls is Converted:
        return Converted(
            title="Быстрый ужин с курицей и шпинатом",
            group="Mains",
            description="Быстрый ужин на сковороде на двоих.",
            servings=2,
            prep_min=10,
            cook_min=12,
            tags=["быстро", "ужин"],
            groups=[
                IngGroup(
                    title="",
                    items=[
                        Ing(name="куриная грудка", quantity=300, unit="g"),
                        Ing(name="шпинат", quantity=100, unit="g"),
                    ],
                )
            ],
            steps=["Обжарьте курицу 6 минут и добавьте шпинат."],
            notes=["Подавайте сразу."],
        )

    if model_cls is ReviewedRecipe:
        return ReviewedRecipe(ok=True, notes="Выглядит отлично.", recipe=None)

    if model_cls is NutriResult:
        return NutriResult.model_validate(
            {
                "items": [
                    {
                        "ingredient": "chicken breast",
                        "kcal": 330,
                        "protein_g": 62,
                        "fat_g": 7,
                        "saturated_fat_g": 2,
                        "carbs_g": 0,
                        "sugar_g": 0,
                        "fiber_g": 0,
                        "salt_g": 0.4,
                    },
                    {
                        "ingredient": "spinach",
                        "kcal": 23,
                        "protein_g": 3,
                        "fat_g": 0.4,
                        "saturated_fat_g": 0,
                        "carbs_g": 3.6,
                        "sugar_g": 0.4,
                        "fiber_g": 2.2,
                        "salt_g": 0.1,
                    },
                ]
            }
        )

    raise AssertionError(f"Unexpected model_cls: {model_cls}")


def main() -> None:
    recipes_dir = TMP / "Recipes" / "Pizza"
    recipes_dir.mkdir(parents=True, exist_ok=True)
    margherita_path = recipes_dir / "Margherita.md"
    margherita_path.write_text(render(_make_pizza_recipe()), encoding="utf-8")
    rel_path = "Pizza/Margherita.md"

    translations.reset_init_cache()
    index.rebuild()

    client = TestClient(app)
    signup(client)

    with (
        patch("recipehub.translations.chat_json", side_effect=_fake_chat_json),
        patch("recipehub.generator.chat_json", side_effect=_fake_chat_json),
        patch("recipehub.generator.review_draft", side_effect=lambda raw, *a, **kw: (raw, "stub", None)),
        patch("recipehub.llm.chat_json", side_effect=_fake_chat_json),
        patch("recipehub.drafts.chat_json", side_effect=_fake_chat_json, create=True),
    ):
        # 1. GET /api/recipes?lang=ru when untranslated
        r = client.get("/api/recipes?lang=ru")
        assert r.status_code == 200, r.text
        items = r.json()["recipes"]
        assert len(items) == 1
        assert items[0]["translation_status"] == "missing"
        assert items[0]["title"] == "Margherita"
        assert items[0]["group"] == "Pizza"
        rel_path = items[0]["path"]

        # 4. POST /api/recipe/translate (400/404 + on-demand translation)
        r_bad = client.post("/api/recipe/translate", json={"path": "../etc/passwd", "lang": "ru"})
        assert r_bad.status_code == 400, r_bad.text
        r_404 = client.post("/api/recipe/translate", json={"path": "Pizza/Nope.md", "lang": "ru"})
        assert r_404.status_code == 404, r_404.text

        r_tr = client.post("/api/recipe/translate", json={"path": rel_path, "lang": "ru"})
        assert r_tr.status_code == 200, r_tr.text
        assert r_tr.json()["translation_status"] == "ok"
        assert r_tr.json()["title"] == "Маргарита"

        # 1b. GET /api/recipes?lang=ru after translation
        r2 = client.get("/api/recipes?lang=ru")
        assert r2.status_code == 200, r2.text
        item = r2.json()["recipes"][0]
        assert item["translation_status"] == "ok"
        assert item["title"] == "Маргарита"
        assert item["description"] == "Классическая неаполитанская пицца."
        assert "пицца" in item["tags"] and "классика" in item["tags"], item["tags"]
        assert item["group"] == "Pizza"

        # 2. Russian FTS5 search
        r_fts = client.get("/api/recipes?lang=ru&q=маргар")
        assert r_fts.status_code == 200, r_fts.text
        fts_items = r_fts.json()["recipes"]
        assert len(fts_items) == 1
        assert fts_items[0]["path"] == rel_path

        # 3. GET /api/recipe?path=...&lang=ru preserves numeric/structural fields
        r_one = client.get(f"/api/recipe?path={rel_path}&lang=ru")
        assert r_one.status_code == 200, r_one.text
        rec = r_one.json()
        assert rec["translation_status"] == "ok"
        assert rec["title"] == "Маргарита"
        assert rec["groups"][0]["title"] == "До выпечки"
        assert rec["groups"][0]["items"][0]["quantity"] == 120
        assert rec["groups"][0]["items"][0]["unit"] == "g"
        assert rec["nutrition"]["kcal"] == 620
        assert rec["pizza"]["style"] == "classic"

        # 5. Option 1 bilingual generation: Russian prompt -> draft(language="ru") -> approve
        r_ask = client.post(
            "/api/ask",
            json={"message": "Быстрый ужин с курицей и шпинатом на двоих"},
        )
        assert r_ask.status_code == 202, r_ask.text
        req_id = r_ask.json()["id"]

        draft_id = None
        for _ in range(50):
            st = client.get(f"/api/ask/{req_id}").json()
            if st.get("draft_id"):
                draft_id = st["draft_id"]
                break
            if st.get("state") == "error":
                raise AssertionError(f"Ask failed: {st}")
            time.sleep(0.05)
        assert draft_id is not None

        d_json = client.get(f"/api/drafts/{draft_id}").json()
        assert d_json["language"] == "ru"

        r_app = client.post(f"/api/drafts/{draft_id}/approve", json={"revision": d_json["revision"]})
        assert r_app.status_code == 200, r_app.text
        saved_rel = r_app.json()["path"]
        saved_md = TMP / "Recipes" / (saved_rel if saved_rel.endswith(".md") else f"{saved_rel}.md")
        assert saved_md.exists(), f"Missing canonical English file: {saved_md}"
        parsed_en = parse(saved_md.read_text(encoding="utf-8"))
        assert parsed_en.title == "Quick Chicken and Spinach"

        # Russian text stored directly in recipe-translations.db with status == "ok"
        status, tr_data = translations.get_translation(saved_rel, "ru")
        assert status == "ok", f"Expected ok, got {status}"
        assert tr_data is not None
        assert "Быстрый ужин" in tr_data["title"]

        # 6. Resumable bulk translate CLI: second run skips all (0 LLM calls), --force re-translates
        CALL_LOG.clear()
        rc1 = run_translate(["--to", "ru", "--batch", "2"])
        assert rc1 == 0
        assert len(CALL_LOG) == 0, f"Expected 0 LLM calls on already-translated vault, got {CALL_LOG}"

        rc2 = run_translate(["--to", "ru", "--batch", "2", "--force"])
        assert rc2 == 0
        assert len(CALL_LOG) >= 1, "Expected --force to invoke LLM translation"

    print("OK: all translation E2E checks passed!")


if __name__ == "__main__":
    main()
