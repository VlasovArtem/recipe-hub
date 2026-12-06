"""Tests for recipehub.translations."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from recipehub import translations
from recipehub.config import CFG
from recipehub.llm import LLMError
from recipehub.schema import BreadFormula, Ing, IngGroup, PizzaSpec, Recipe


def _sample_recipe(
    *,
    path: str = "Mains/Pasta.md",
    title: str = "Garlic Pasta",
    group: str = "Mains",
    description: str = "Simple garlic pasta.",
    tags: list[str] | None = None,
    groups: list[IngGroup] | None = None,
    steps: list[str] | None = None,
    notes: list[str] | None = None,
) -> Recipe:
    return Recipe(
        path=path,
        title=title,
        group=group,
        description=description,
        servings=2,
        prep_min=10,
        cook_min=15,
        tags=tags if tags is not None else ["classic", "quick", "garlicky"],
        groups=groups
        if groups is not None
        else [
            IngGroup(
                title="Sauce",
                items=[
                    Ing(name="garlic", quantity=3.0, unit="pcs"),
                    Ing(name="olive oil", quantity=30.0, unit="ml"),
                ],
            )
        ],
        bread=BreadFormula(kind="dough", mix_groups=["Dough"]),
        pizza=PizzaSpec(style="classic", base_diameter_in=12, dough="Pizza/Dough/Pizza Dough Recipe"),
        steps=steps if steps is not None else ["Boil pasta for 10 min.", "Saute garlic in oil."],
        notes=notes if notes is not None else ["Serve with [[Parmesan]] and [tips](https://example.com)."],
        nutrition={"kcal": 450.0, "protein_g": 12.0},
    )


class TranslationsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_state_file = CFG.state_file
        CFG.state_file = Path(self._tmp.name) / "state.json"
        translations.reset_init_cache()

    def tearDown(self) -> None:
        CFG.state_file = self._orig_state_file
        translations.reset_init_cache()
        self._tmp.cleanup()

    def test_source_hash_stability(self) -> None:
        r1 = _sample_recipe()
        r2 = r1.model_copy(deep=True)
        r2.servings = 6
        r2.prep_min = 99
        r2.groups[0].items[0].quantity = 10.0
        r2.groups[0].items[0].unit = "g"
        r2.nutrition = {"kcal": 999.0}
        self.assertEqual(translations.source_hash(r1), translations.source_hash(r2))

        r3 = r1.model_copy(deep=True)
        r3.title = "Spicy Garlic Pasta"
        self.assertNotEqual(translations.source_hash(r1), translations.source_hash(r3))

    def test_static_dict_and_glossary_caching(self) -> None:
        # Static EN -> RU and RU -> EN
        ru_grp = translations.lookup_glossary(["Mains", "Breakfast"], "ru", "group")
        self.assertEqual(ru_grp["mains"], "Основные блюда")
        self.assertEqual(ru_grp["breakfast"], "Завтраки")

        en_grp = translations.lookup_glossary(["Основные блюда"], "en", "group")
        self.assertEqual(en_grp["основные блюда"], "Mains")

        seen_inputs: list[dict] = []

        def fake_chat_json(model_cls, system, user, **kwargs):
            payload = json.loads(user)
            seen_inputs.append(payload)
            return model_cls(
                title="Чесночная паста",
                description="Простая паста с чесноком.",
                tags=["чесночное"],
                group_titles=[],
                ingredient_names=["чеснок", "оливковое масло"],
                steps=["Варите пасту 10 мин.", "Обжарьте чеснок в масле."],
                notes=["Подавайте с [[Parmesan]] и [tips](https://example.com)."],
            )

        r1 = _sample_recipe()
        with patch.object(translations, "chat_json", side_effect=fake_chat_json):
            translations.translate_recipe(r1, "ru")

        # First call: "classic" & "quick" resolved statically, "Sauce" resolved statically
        self.assertEqual(seen_inputs[0]["tags"], ["garlicky"])
        self.assertEqual(seen_inputs[0]["group_titles"], [])
        self.assertEqual(seen_inputs[0]["ingredient_names"], ["garlic", "olive oil"])

        # Second recipe reuses "garlic" and "olive oil" from glossary, only "basil" is unseen
        r2 = _sample_recipe(
            path="Mains/Pasta2.md",
            title="Basil Garlic Pasta",
            tags=["classic", "garlicky"],
            groups=[
                IngGroup(
                    title="Sauce",
                    items=[
                        Ing(name="Garlic", quantity=2.0, unit="pcs"),
                        Ing(name="olive oil", quantity=20.0, unit="ml"),
                        Ing(name="basil", quantity=10.0, unit="g"),
                    ],
                )
            ],
        )

        def fake_chat_json_2(model_cls, system, user, **kwargs):
            payload = json.loads(user)
            seen_inputs.append(payload)
            return model_cls(
                title="Паста с базиликом и чесноком",
                description="Простая паста.",
                tags=[],
                group_titles=[],
                ingredient_names=["базилик"],
                steps=["Варите пасту 10 мин.", "Обжарьте чеснок в масле."],
                notes=["Подавайте с [[Parmesan]]."],
            )

        with patch.object(translations, "chat_json", side_effect=fake_chat_json_2):
            res2 = translations.translate_recipe(r2, "ru")

        self.assertEqual(seen_inputs[1]["tags"], [])
        self.assertEqual(seen_inputs[1]["ingredient_names"], ["basil"])
        self.assertEqual(res2["groups"][0]["items"], ["чеснок", "оливковое масло", "базилик"])

    def test_translate_save_and_get_status(self) -> None:
        r = _sample_recipe()
        self.assertEqual(translations.get_translation(r.path, "ru"), ("missing", None))

        def fake_chat_json(model_cls, system, user, **kwargs):
            return model_cls(
                title="Чесночная паста",
                description="Простая паста с чесноком.",
                tags=["чесночное"],
                group_titles=[],
                ingredient_names=["чеснок", "оливковое масло"],
                steps=["Варите пасту 10 мин.", "Обжарьте чеснок в масле."],
                notes=["Подавайте с [[Parmesan]] и [tips](https://example.com)."],
            )

        with patch.object(translations, "chat_json", side_effect=fake_chat_json):
            data = translations.translate_and_save(r, "ru")

        h = translations.source_hash(r)
        status, loaded = translations.get_translation(r.path, "ru", h)
        self.assertEqual(status, "ok")
        self.assertEqual(loaded, data)

        status_stale, _ = translations.get_translation(r.path, "ru", "different-hash")
        self.assertEqual(status_stale, "stale")

        bulk = translations.get_translations_map([r.path, "Missing.md"], "ru", {r.path: h})
        self.assertIn(r.path, bulk)
        self.assertEqual(bulk[r.path][0], "ok")
        self.assertNotIn("Missing.md", bulk)

    def test_apply_translation_preserves_numbers_and_specs(self) -> None:
        r = _sample_recipe()
        data = {
            "title": "Чесночная паста",
            "group_name": "Основные блюда",
            "description": "Простая паста.",
            "tags": ["классика", "быстро", "чесночное"],
            "groups": [{"title": "Соус", "items": ["чеснок", "оливковое масло"]}],
            "steps": ["Шаг 1.", "Шаг 2."],
            "notes": ["Заметка 1."],
        }
        tr = translations.apply_translation(r, data)
        self.assertEqual(tr.title, "Чесночная паста")
        self.assertEqual(tr.group, "Основные блюда")
        self.assertEqual(tr.groups[0].items[0].name, "чеснок")
        self.assertEqual(tr.groups[0].items[0].quantity, 3.0)
        self.assertEqual(tr.groups[0].items[0].unit, "pcs")
        self.assertEqual(tr.servings, 2)
        self.assertEqual(tr.prep_min, 10)
        self.assertEqual(tr.cook_min, 15)
        self.assertEqual(tr.nutrition, {"kcal": 450.0, "protein_g": 12.0})
        self.assertEqual(tr.bread, r.bread)
        self.assertEqual(tr.pizza, r.pizza)
        self.assertEqual(tr.path, r.path)

    def test_translate_batch_happy_and_fallback(self) -> None:
        r1 = _sample_recipe(path="Mains/One.md", title="One", tags=["classic"], groups=[IngGroup(title="", items=[Ing(name="salt", quantity=1, unit="g")])], steps=["S1"], notes=[])
        r2 = _sample_recipe(path="Mains/Two.md", title="Two", tags=["quick"], groups=[IngGroup(title="", items=[Ing(name="pepper", quantity=1, unit="g")])], steps=["S2"], notes=[])

        def fake_batch_ok(model_cls, system, user, **kwargs):
            return model_cls(
                items=[
                    translations.TranslatedRecipeFields(
                        title="Один", description="Д1", tags=[], group_titles=[], ingredient_names=["соль"], steps=["Ш1"], notes=[]
                    ),
                    translations.TranslatedRecipeFields(
                        title="Два", description="Д2", tags=[], group_titles=[], ingredient_names=["перец"], steps=["Ш2"], notes=[]
                    ),
                ]
            )

        with patch.object(translations, "chat_json", side_effect=fake_batch_ok):
            out = translations.translate_batch([r1, r2], "ru", batch_size=5)
        self.assertEqual([d["title"] for _, d in out], ["Один", "Два"])

        # Fallback to single-recipe when batch raises LLMError
        call_count = {"n": 0}

        def fake_batch_fail_then_single(model_cls, system, user, **kwargs):
            call_count["n"] += 1
            if model_cls is translations.TranslatedBatch:
                raise LLMError("batch failed")
            payload = json.loads(user)
            return model_cls(
                title=f"TR:{payload['title']}",
                description="Д",
                tags=[],
                group_titles=[],
                ingredient_names=[],
                steps=["Ш"],
                notes=[],
            )

        with patch.object(translations, "chat_json", side_effect=fake_batch_fail_then_single):
            out2 = translations.translate_batch([r1, r2], "ru", batch_size=5)
        self.assertEqual(call_count["n"], 3)
        self.assertEqual([d["title"] for _, d in out2], ["TR:One", "TR:Two"])

    def test_search_paths_cyrillic_and_punctuation(self) -> None:
        r = _sample_recipe(path="Mains/Borscht.md")
        data = {
            "title": "Борщ классический",
            "group_name": "Супы",
            "description": "Насыщенный свекольный суп.",
            "tags": ["классика", "суп"],
            "groups": [{"title": "Основа", "items": ["свёкла", "капуста"]}],
            "steps": ["Варите."],
            "notes": [],
        }
        translations.save_translation(r.path, "ru", translations.source_hash(r), data)

        self.assertEqual(translations.search_paths("ru", "Борщ"), ["Mains/Borscht.md"])
        self.assertEqual(translations.search_paths("ru", "свёкл"), ["Mains/Borscht.md"])
        self.assertEqual(translations.search_paths("ru", "Борщ! (клас*)"), ["Mains/Borscht.md"])
        self.assertEqual(translations.search_paths("ru", "!!!"), [])

    def test_recipe_to_translation_dict_roundtrip(self) -> None:
        r = _sample_recipe(
            path="Soups/Borscht.md",
            title="Борщ",
            group="Супы",
            description="Вкусный борщ.",
            tags=["суп"],
            groups=[IngGroup(title="Основа", items=[Ing(name="свёкла", quantity=200.0, unit="g")])],
            steps=["Варить."],
            notes=["Подавать со сметаной."],
        )
        d = translations.recipe_to_translation_dict(r)
        translations.save_translation(r.path, "ru", translations.source_hash(r), d)
        status, loaded = translations.get_translation(r.path, "ru", translations.source_hash(r))
        self.assertEqual(status, "ok")
        self.assertEqual(loaded, d)


if __name__ == "__main__":
    unittest.main()
