from recipehub.schema import Ing, RawIngredient
from recipehub.units import finalize, to_metric


def test_spoons_and_cups_become_metric():
    salt = to_metric(Ing(name="salt", quantity=0.25, unit="tsp"))
    assert (salt.unit, salt.quantity) == ("g", 1.5)          # 1.25 ml * 1.2
    milk = to_metric(Ing(name="milk", quantity=1.5, unit="cup"))
    assert (milk.unit, milk.quantity) == ("ml", 360)
    oil = to_metric(Ing(name="olive oil", quantity=1, unit="tbsp"))
    assert (oil.unit, oil.quantity) == ("ml", 15)


def test_metric_and_other_units_untouched():
    for item in (Ing(name="flour", quantity=200, unit="g"), Ing(name="eggs", quantity=2, unit="pcs"),
                 Ing(name="pepper", unit="to taste")):
        assert to_metric(item) == item


def test_generated_small_solids_use_tablespoons():
    cases = [
        ("salt", "solid", 0.125, "tbsp", 0.125, "tbsp"),
        ("salt", "seasoning", 1.5, "tsp", 0.5, "tbsp"),
        ("salt", "solid", 9, "g", 0.5, "tbsp"),
        ("salt", "solid", 1, "tbsp", 18, "g"),
        ("olive oil", "liquid", 0.5, "tbsp", 7.5, "ml"),
    ]
    for name, kind, original_quantity, original_unit, quantity, unit in cases:
        raw = RawIngredient(name=name, note="", kind=kind, original_quantity=original_quantity,
                            original_unit=original_unit, metric_quantity=None, metric_unit="g")
        result = finalize(raw, small_solids_in_tbsp=True)
        assert (result.quantity, result.unit) == (quantity, unit)


def test_step_notes_round_trip_and_draft_padding():
    from recipehub import drafts, markdown_io
    from recipehub.schema import Recipe

    r = Recipe(title="T", servings=2, groups=[{"items": [{"name": "salt", "quantity": 1, "unit": "g"}]}],
               steps=["Mix.", "Simmer 10 min."], step_notes=["", "Stir now and then."])
    text = markdown_io.render(r)
    assert "2. [ ] Simmer 10 min.\n   > Stir now and then." in text
    back = markdown_io.parse(text)
    assert back.steps == r.steps and back.step_notes == ["", "Stir now and then."]
    assert markdown_io.parse(markdown_io.render(r.model_copy(update={"step_notes": []}))).step_notes == []
    r.step_notes = ["only first"]
    drafts._validate(r)
    assert r.step_notes == ["only first", ""]
