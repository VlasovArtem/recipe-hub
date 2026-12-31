"""Saved settings (mode and provider) decide the backend of every model task.

Run:  python -m pytest -q tests/test_settings.py   (or: python tests/test_settings.py)
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp())
os.environ.update(VAULT_DIR=str(TMP), RECIPES_SUBDIR="Recipes", STATE_DIR=str(TMP / ".state"),
                  SETTLE_SECONDS="0", PANTRY_NOTE="Pantry.md")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from recipehub import evaluation, generator, index, llm, manual, nutrition, pipeline, settings, translations, vault  # noqa: E402
from recipehub.__main__ import run_translate  # noqa: E402
from recipehub.config import CFG  # noqa: E402
from recipehub.schema import Extracted, Idea, Ing, IngGroup, Recipe  # noqa: E402

SOURCE = """Grandma's pancakes
2 cups flour, 1 1/2 cups milk, 2 eggs, 2 tbsp sugar, 1 tsp salt, 3 tbsp melted butter, 1 tbsp oil, pepper to taste
Mix, rest 10 minutes, fry 2-3 min per side.
"""


def _settings_file() -> Path:
    return CFG.state_file.parent / "settings.json"


@contextmanager
def isolated():
    """Point CFG at a temporary vault and state dir: another test module may have imported CFG first, with
    the user's real paths, and changing os.environ later does not reload it."""
    root = Path(tempfile.mkdtemp(dir=TMP))
    recipes = root / "vault" / "Recipes"
    paths = dict(vault_dir=root / "vault", recipes_dir=recipes, originals_dir=recipes / "_originals",
                 pantry_note=root / "vault" / "Pantry.md", state_file=root / "state" / "state.json")
    with ExitStack() as stack:
        for key, value in paths.items():
            stack.enter_context(patch.object(CFG, key, value))
        index.reset_init_cache()
        try:
            yield root
        finally:
            index.reset_init_cache()
BACKENDS = ("ollama", "claude", "codex", "agy")


def _ing(name, oq, ou, kind, mq, mu, note=""):
    return dict(name=name, note=note, original_quantity=oq, original_unit=ou, kind=kind,
                metric_quantity=mq, metric_unit=mu)


EXTRACTED = {
    "is_recipe": True, "title": "Grandma's Pancakes", "description": "Fluffy weekend pancakes.",
    "servings": 4, "prep_minutes": 15, "cook_minutes": 20, "tags": ["Breakfast", "sweet"],
    "ingredient_groups": [{"title": "", "ingredients": [
        _ing("flour", 2, "cups", "solid", 250, "g"),
        _ing("milk", 1.5, "cups", "liquid", 360, "ml"),
        _ing("eggs", 2, None, "countable", 2, "pcs"),
        _ing("salt", 1, "tsp", "solid", 6, "g"),
        _ing("butter", 3, "tbsp", "solid", 42, "g", "melted"),
        _ing("pepper", None, None, "seasoning", None, "to taste"),
    ]}],
    "steps": ["Whisk everything and rest for 10 minutes.", "Fry 2–3 min per side over medium heat."],
    "notes": ["Keep warm in a 90 °C oven."],
}
NOTES = {"details": "d", "ingredients": "i", "steps": "s", "notes": "n"}
NUTRI = {"items": [{"ingredient": "x", "kcal": 400, "protein_g": 10, "fat_g": 12, "saturated_fat_g": 5,
                    "carbs_g": 60, "sugar_g": 8, "fiber_g": 2, "salt_g": 1.5}] * 4}
IDEAS = {"ideas": [{"title": "Pancakes", "summary": "Easy", "uses": ["flour", "milk"],
                    "extra_needed": [], "minutes": 30}]}
IDEA = Idea(**IDEAS["ideas"][0])
RECIPE = Recipe(title="Pancakes", path="Breakfast/Pancakes.md", servings=2, steps=["Mix.", "Fry."],
                groups=[IngGroup(title="", items=[Ing(name="flour", quantity=250, unit="g")])])
ALL_TASKS = {"Converted", "NutriResult", "ManualExtracted", "Ideas", "Extracted", "TranslatedRecipeFields",
             "ReviewedRecipe", "ImprovedRecipe", "ReviewedImprovement"}


def _answer(title: str, user: str) -> dict:
    if title == "Converted":
        return EXTRACTED | {"step_sources": ["Mix, rest 10 minutes", "fry 2-3 min per side"]}
    if title == "ManualExtracted":
        return {"title": "Quick Pancakes", "description": "Fluffy pancakes.", "servings": 4, "prep_minutes": 15,
                "cook_minutes": 10, "tags": ["breakfast"], "group": "",
                "steps": ["Mix everything and rest for 10 minutes.", "Fry 2-3 min per side."],
                "step_sources": ["mix everything and rest 10 minutes", "fry 2-3 min per side"], "notes": []}
    if title == "Extracted":
        return EXTRACTED
    if title == "ReviewedRecipe":
        return EXTRACTED | {"review_notes": NOTES}
    if title == "ImprovedRecipe":
        return EXTRACTED | {"step_notes": []}
    if title == "ReviewedImprovement":
        return EXTRACTED | {"step_notes": [], "review_notes": NOTES}
    if title == "NutriResult":
        return NUTRI
    if title == "Ideas":
        return IDEAS
    if title == "TranslatedRecipeFields":
        data = json.loads(user)
        return {key: data[key] for key in ("title", "description", "tags", "group_titles",
                                           "ingredient_names", "steps", "notes")}
    raise AssertionError(title)


@contextmanager
def sandbox(fail=None, **cfg):
    """Stubbed model backends that record (backend, schema title); CFG fields set to a neutral base."""
    base = dict(llm_backend="ollama", convert_fallback="", translate_backend="ollama", translate_model="",
                recipe_review=False, recipe_review_backends=("claude", "codex", "agy", "ollama"),
                recipe_review_model="", recipe_think=False, recipe_nutrition_fetch=False, auto_translate=False)
    base.update(cfg)
    fail = fail or {}
    calls: list[tuple[str, str]] = []

    def stub(name):
        def call(schema, system, user, *args, **kwargs):
            calls.append((name, schema["title"]))
            if name in fail:
                error = fail[name]
                raise error() if callable(error) else error
            return _answer(schema["title"], user)
        return call

    with ExitStack() as stack:
        stack.enter_context(isolated())
        for key, value in base.items():
            stack.enter_context(patch.object(CFG, key, value))
        for module in (generator, pipeline, manual, translations):
            stack.enter_context(patch.object(module, "chat_json", llm.chat_json))
        for name in BACKENDS:
            stack.enter_context(patch.object(llm, "_" + name, stub(name)))
        stack.enter_context(patch.object(settings, "available", lambda provider: True))
        stack.enter_context(patch.object(nutrition, "DB_PATH", TMP / "test-nutrition.db"))
        yield calls


def _try(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception:  # noqa: BLE001 - the tests look at which backends were called
        return None


def _stage(name, label=None):
    pass


def _backends(calls):
    return {backend for backend, _ in calls}


def _manual_args():
    lines = ["250 g flour"]
    method = "mix everything and rest 10 minutes\nfry 2-3 min per side"
    items = [parsed.ing for parsed in manual.parse_lines(lines)]
    return "Quick Pancakes", 4, items, manual.original_text("Quick Pancakes", 4, lines, method, ""), ""


def test_no_settings_uses_env():
    with sandbox(llm_backend="claude", convert_fallback="codex", translate_backend="agy", recipe_review=True):
        route = settings.routing()
        assert route.source == "env"
        assert route.mode is None and route.provider is None
        assert route.drafts == "ollama"
        assert route.ideas == "claude" and route.nutrition == "claude"
        assert tuple(route.conversion) == ("claude", "codex")
        assert route.translation == "agy"
        assert route.check_enabled is True
    with sandbox(llm_backend="local", convert_fallback="ollama", translate_backend="local", recipe_review=False):
        route = settings.routing()
        assert route.source == "env"
        assert route.ideas == "ollama" and route.nutrition == "ollama"
        assert tuple(route.conversion) == ("ollama",)
        assert route.translation == "ollama"
        assert route.check_enabled is False


def test_local_mode_calls_only_ollama():
    with sandbox(llm_backend="claude", convert_fallback="claude", translate_backend="agy", recipe_review=True) as calls:
        settings.save("local", "codex")
        assert _try(pipeline.convert_text, SOURCE, "Pancakes") is not None
        _try(generator.ideas, ["flour", "milk"], 2, None, "")
        _try(generator.pantry_draft, ["flour", "milk"], IDEA, 2, "")
        _try(translations.translate_recipe, RECIPE, "ru")
        _try(generator.ask, "Pancakes for 4", _stage)
        titles = {title for _, title in calls}
        assert {"Converted", "Ideas", "TranslatedRecipeFields", "Extracted"} <= titles, calls
        assert _backends(calls) == {"ollama"}, calls
        assert {"Converted", "Ideas", "TranslatedRecipeFields", "Extracted"} <= titles


def test_local_without_review_model():
    with sandbox(recipe_review=True, recipe_review_model="") as calls:
        settings.save("local", "claude")
        draft = Extracted.model_validate(EXTRACTED)
        with patch.object(generator, "reviewers", return_value={}):
            try:
                reviewed, reviewer, notes = generator.review_draft(draft, "Pancakes for 4", _stage)
            except llm.LLMError as error:
                raise AssertionError(f"an unchecked local draft must not raise: {error}")
        assert reviewer is None and notes is None
        assert reviewed == draft
        assert calls == []


def test_local_verify_checks_with_provider():
    with sandbox(recipe_review=False) as calls:
        settings.save("local_verify", "codex")
        recipe, reviewer = generator.ask("Pancakes for 4", _stage)
        assert reviewer and reviewer.startswith("Codex"), reviewer
        assert calls == [("ollama", "Extracted"), ("codex", "ReviewedRecipe")], calls


def test_remote_mode_never_calls_ollama():
    with sandbox(llm_backend="ollama", translate_backend="ollama") as calls:
        settings.save("remote", "claude")
        assert _try(pipeline.convert_text, SOURCE, "Pancakes") is not None
        _try(manual.convert, *_manual_args())
        _try(generator.ideas, ["flour", "milk"], 2, None, "")
        _try(generator.pantry_draft, ["flour", "milk"], IDEA, 2, "")
        _try(translations.translate_recipe, RECIPE, "ru")
        _try(generator.ask, "Pancakes for 4", _stage)
        improved = generator.draft_improvement("Make it lighter")
        _try(generator.review_draft, improved, "Make it lighter", _stage)
        assert _backends(calls) == {"claude"}, calls
        assert ALL_TASKS <= {title for _, title in calls}, calls


def test_no_unselected_provider():
    fail = {"agy": llm.LLMError("agy is down")}
    with sandbox(fail=fail, llm_backend="claude", convert_fallback="codex", translate_backend="claude",
                 recipe_review=True, recipe_review_backends=("claude", "codex", "ollama", "agy"),
                 recipe_review_model="large-local") as calls:
        settings.save("remote", "agy")
        _try(pipeline.convert_text, SOURCE, "Pancakes")
        _try(manual.convert, *_manual_args())
        _try(generator.ideas, ["flour", "milk"], 2, None, "")
        _try(translations.translate_recipe, RECIPE, "ru")
        _try(generator.ask, "Pancakes for 4", _stage)
        assert calls and _backends(calls) == {"agy"}, calls


def test_cli_backend_flag_wins():
    with sandbox(translate_backend="ollama") as calls:
        settings.save("local", "claude")
        with patch.object(index, "list_all_recipes", return_value=([RECIPE], [])):
            with contextlib.redirect_stdout(io.StringIO()):
                code = run_translate(["--to", "ru", "--backend", "claude"])
        assert code == 0
        assert _backends(calls) == {"claude"}, calls


def test_saved_mode_forces_check():
    with sandbox(recipe_review=False):
        settings.save("remote", "claude")
        assert settings.routing().check_enabled is True
        settings.save("local", "claude")
        assert settings.routing().check_enabled is False
    with sandbox(recipe_review=True):
        settings.save("local", "claude")
        assert settings.routing().check_enabled is True


def test_evaluate_stays_ollama():
    with sandbox(llm_backend="claude") as calls:
        settings.save("remote", "claude")
        case = next(iter(evaluation.CASES))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            evaluation.main(["--case", case])
        assert calls and _backends(calls) == {"ollama"}, calls


def test_unreadable_settings_falls_back():
    with sandbox():
        _settings_file().parent.mkdir(parents=True, exist_ok=True)
        for text in ("{not json", "", "[]", '{"mode":"x","provider":"claude"}',
                     '{"mode":"remote","provider":"gpt"}', '{"mode":"remote"}', '{"mode":1,"provider":"claude"}'):
            _settings_file().write_text(text, encoding="utf-8")
            route = settings.routing()
            assert route.source == "env", text
            assert route.mode is None and route.provider is None, text


def test_provider_failure_no_switch():
    timeout = subprocess.TimeoutExpired(cmd=["claude", "-p", "--system-prompt", "SECRET-ARGV"], timeout=5)
    with sandbox(fail={"claude": timeout}, llm_backend="ollama") as calls:
        settings.save("remote", "claude")
        try:
            llm.chat_json(generator.Ideas, "system", "user", backend="claude", retries=0)
        except llm.LLMError as error:
            assert str(error).startswith("Claude"), str(error)
            assert "SECRET-ARGV" not in str(error)
        else:
            raise AssertionError("a provider timeout must raise LLMError")
        try:
            generator.ideas(["flour"], 2, None, "")
        except llm.LLMError as error:
            assert str(error).startswith("Claude"), str(error)
        else:
            raise AssertionError("the task must fail naming the provider")
        assert _backends(calls) == {"claude"}, calls


def _seed_note():
    note = CFG.recipes_dir / "Retry Pancakes.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(SOURCE, encoding="utf-8")
    return note, vault.rel(note)


def test_backend_failure_keeps_note_retryable():
    with sandbox(fail={"claude": llm.LLMError("Claude: not signed in")}):
        note, key = _seed_note()
        settings.save("remote", "claude")
        vault.convert_file(note)
        state = index.get_conversion_state(key)
        assert state and state["status"] == "failed" and state["fails"] == 1, state
        assert note.read_text(encoding="utf-8") == SOURCE

    def save_then_fail():
        settings.save("remote", "claude")  # the developer saves settings while the call is running
        return llm.LLMError("Claude: not signed in")

    with sandbox(fail={"claude": save_then_fail}):
        note, key = _seed_note()
        settings.save("remote", "claude")
        vault.convert_file(note)
        state = index.get_conversion_state(key)
        assert state and state["status"] == "failed" and state["fails"] == 1, state


def test_save_during_third_failure_restarts_count():
    import hashlib
    with sandbox(fail={"claude": llm.LLMError("Claude: not signed in")}):
        note, key = _seed_note()
        digest = hashlib.sha256(SOURCE.encode()).hexdigest()
        index.set_conversion_state(key, {"hash": digest, "status": "failed", "fails": 2, "error": "x"})
        real = index.get_conversion_state

        def stale_read(path):  # the settings are saved after the failing call read its state
            state = real(path)
            settings.save("remote", "claude")
            return state

        with patch.object(index, "get_conversion_state", stale_read):
            vault.convert_file(note)
        state = real(key)
        assert state and state["status"] == "failed" and state["fails"] == 1, state


def test_manual_backend_failure_is_llm_error():
    with sandbox(fail={"claude": llm.LLMError("Claude: not signed in")}) as calls:
        settings.save("remote", "claude")
        try:
            manual.convert(*_manual_args())
        except pipeline.ConversionRejected:
            raise AssertionError("a backend failure is not a format rejection")
        except llm.LLMError as error:
            assert str(error).startswith("Claude"), str(error)
        else:
            raise AssertionError("manual entry must fail when the provider fails")
        assert _backends(calls) == {"claude"}, calls


def test_deeply_nested_settings_fall_back():
    with sandbox():
        _settings_file().parent.mkdir(parents=True, exist_ok=True)
        _settings_file().write_text("[" * 200000, encoding="utf-8")
        assert settings.routing().source == "env"


def test_explicit_backend_checks_saved_mode_model():
    with sandbox(translate_backend="claude", translate_model="haiku"):
        settings.save("local", "claude")
        assert translations.resolve_backend("ollama", None)[1] is None
        assert translations.resolve_backend("claude", None)[1] == "haiku"
        assert translations.resolve_backend("ollama", "m")[1] == "m"


def test_draft_action_maps_provider_failure_to_502():
    from fastapi import HTTPException
    from recipehub import server

    def fail():
        raise llm.LLMError("Claude: timed out")

    try:
        server._draft_action(fail)
    except HTTPException as error:
        assert error.status_code == 502 and "Claude" in str(error.detail), (error.status_code, error.detail)
    else:
        raise AssertionError("a provider failure on approval must not be a generic 500")


def test_adr_status_accepted():
    adr = ROOT / "docs" / "adr" / "0009-model-routing-settings.md"
    assert adr.exists(), "ADR 0009 is missing"
    assert "Status: Accepted" in adr.read_text(encoding="utf-8")


if __name__ == "__main__":
    failed = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print("ok  ", name)
            except Exception as error:  # noqa: BLE001
                failed += 1
                print("FAIL", name, type(error).__name__, error)
    sys.exit(1 if failed else 0)
