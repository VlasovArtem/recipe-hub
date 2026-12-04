"""Write and read the canonical recipe Markdown.

The file is plain Obsidian Markdown: frontmatter for servings/times/nutrition,
task-list checkboxes for ingredients and steps. You can edit it by hand in
Obsidian; the web app re-reads it.
"""
from __future__ import annotations

import re

import yaml

from .schema import NUTRIENTS, Ing, IngGroup, Recipe
from .units import fmt, round_count, round_metric

NUTRI_LABELS = {
    "kcal": ("Energy", "kcal"), "protein_g": ("Protein", "g"), "fat_g": ("Fat", "g"),
    "saturated_fat_g": ("– saturated", "g"), "carbs_g": ("Carbohydrates", "g"),
    "sugar_g": ("– sugars", "g"), "fiber_g": ("Fibre", "g"), "salt_g": ("Salt", "g"),
}

SECTION_ALIASES = {
    "ingredients": "ingredients", "zutaten": "ingredients",
    "steps": "steps", "method": "steps", "instructions": "steps", "zubereitung": "steps", "schritte": "steps",
    "notes": "notes", "tips": "notes", "notizen": "notes", "hinweise": "notes",
    "nutrition": "nutrition", "nährwerte": "nutrition",
}

FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.S)
ING_RE = re.compile(
    r"^\s*[-*+]\s+(?:\[[ xX]\]\s+)?"
    r"(?:(?P<q>\d+(?:[.,]\d+)?)\s+(?P<u>g|ml|pcs|×|x|pinch)\s+)?"
    r"(?P<name>.+?)(?:\s+—\s+(?P<tail>.+?))?\s*$"
)
STEP_RE = re.compile(r"^\s*\d+[.)]\s+(?:\[[ xX]\]\s+)?(?P<t>.+?)\s*$")
BULLET_RE = re.compile(r"^\s*[-*+]\s+(?:\[[ xX]\]\s+)?(?P<t>.+?)\s*$")


def split_frontmatter(text: str) -> tuple[dict, str]:
    m = FM_RE.match(text)
    if not m:
        return {}, text
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        data = {}
    return (data if isinstance(data, dict) else {}), text[m.end():]


def is_canonical(text: str) -> bool:
    fm, _ = split_frontmatter(text)
    return bool(fm.get("recipehub"))


# ------------------------------------------------------------------ render

def _per_serving(i: Ing, servings: int) -> str:
    per = i.quantity / max(servings, 1)
    per = round_metric(per) if i.unit in ("g", "ml") else round_count(per)
    return f"{fmt(per)} per serving" if i.unit == "pcs" else f"{fmt(per)} {i.unit} per serving"


def ing_line(i: Ing, servings: int) -> str:
    if i.quantity is None:
        return f"- [ ] {i.name}" + (" — to taste" if i.unit == "to taste" else "")
    unit = "×" if i.unit == "pcs" else i.unit
    return f"- [ ] {fmt(i.quantity)} {unit} {i.name} — {_per_serving(i, servings)}"


def render(r: Recipe) -> str:
    tags = sorted({re.sub(r"\s+", "-", t.strip().lower().lstrip("#")) for t in r.tags if t.strip()} | {"recipe"})
    fm = {
        "recipehub": 1,
        "title": r.title,
        "servings": r.servings,
        "prep_min": r.prep_min,
        "cook_min": r.cook_min,
        "tags": tags,
        "nutrition_per_serving": {k: r.nutrition[k] for k in NUTRIENTS if k in r.nutrition},
        "source": r.source,
        "converted": r.converted,
    }
    out = ["---", yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip(), "---", "", f"# {r.title}", ""]
    if r.description:
        out += [f"> {r.description}", ""]
    meta = [f"**Servings:** {r.servings}"]
    if r.prep_min:
        meta.append(f"**Prep:** {r.prep_min} min")
    if r.cook_min:
        meta.append(f"**Cook:** {r.cook_min} min")
    if r.prep_min or r.cook_min:
        meta.append(f"**Total:** {(r.prep_min or 0) + (r.cook_min or 0)} min")
    out += [" · ".join(meta), "", "## Ingredients", ""]
    for g in r.groups:
        if g.title:
            out += [f"### {g.title}", ""]
        out += [ing_line(i, r.servings) for i in g.items]
        out.append("")
    out += ["## Steps", ""]
    out += [f"{n}. [ ] {s}" for n, s in enumerate(r.steps, 1)]
    out.append("")
    if r.nutrition:
        out += ["## Nutrition", "", f"Estimated. Total is for {r.servings} servings.", "",
                "| Nutrient | Per serving | Total |", "|---|---:|---:|"]
        for k in NUTRIENTS:
            if k in r.nutrition:
                label, unit = NUTRI_LABELS[k]
                v = r.nutrition[k]
                out.append(f"| {label} | {fmt(v)} {unit} | {fmt(round(v * r.servings, 1))} {unit} |")
        out.append("")
    if r.notes:
        out += ["## Notes", ""] + [f"- {n}" for n in r.notes] + [""]
    return "\n".join(out)


# ------------------------------------------------------------------ parse

def _num(s: str) -> float:
    return float(s.replace(",", "."))


def parse(text: str, path: str = "") -> Recipe:
    fm, body = split_frontmatter(text)
    title = str(fm.get("title") or "")
    description, section = "", None
    groups: list[IngGroup] = []
    steps: list[str] = []
    notes: list[str] = []

    for line in body.splitlines():
        h = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if h:
            level, text_ = len(h.group(1)), h.group(2)
            if level == 1:
                title = title or text_
                continue
            if level == 2:
                section = SECTION_ALIASES.get(text_.lower().split("(")[0].strip())
                continue
            if section == "ingredients":
                groups.append(IngGroup(title=text_))
            continue
        if line.startswith(">") and not description and section is None:
            description = line.lstrip("> ").strip()
            continue
        if section == "ingredients":
            m = ING_RE.match(line)
            if not m:
                continue
            if not groups:
                groups.append(IngGroup())
            tail = (m.group("tail") or "").strip()
            if m.group("q"):
                groups[-1].items.append(Ing(name=m.group("name"), quantity=_num(m.group("q")),
                                          unit="pcs" if m.group("u") in ("×", "x") else m.group("u")))
            else:
                groups[-1].items.append(Ing(name=m.group("name"), unit="to taste" if tail == "to taste" else ""))
        elif section == "steps":
            m = STEP_RE.match(line)
            if m:
                steps.append(m.group("t"))
        elif section == "notes":
            m = BULLET_RE.match(line)
            if m:
                notes.append(m.group("t"))

    nutrition = fm.get("nutrition_per_serving") or {}
    return Recipe(
        path=path,
        title=title or path.rsplit("/", 1)[-1],
        description=description,
        servings=int(fm.get("servings") or 1),
        prep_min=fm.get("prep_min"),
        cook_min=fm.get("cook_min"),
        tags=[str(t) for t in (fm.get("tags") or [])],
        groups=[g for g in groups if g.items],
        steps=steps,
        notes=notes,
        nutrition={k: float(v) for k, v in nutrition.items() if k in NUTRIENTS and v is not None},
        source=str(fm.get("source") or ""),
        converted=str(fm.get("converted") or ""),
    )
