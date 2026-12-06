"""Checks a recipe note against the format contract (docs/adr/0001-recipe-note-format.md).

Errors block a converted note from being written; warnings are listed for review. With the original
note, it also checks that nothing was invented or dropped: steps quote the original, every time,
temperature and link of the original survives, and every ingredient name comes from the original.

    python -m recipehub validate NOTE.md [--original ORIGINAL.md]   exit 0 = no errors
    python -m recipehub validate --all [--folder F] [--write]         whole vault; --write makes _Review.md
"""
from __future__ import annotations

import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .markdown_io import ING_RE, STEP_RE, parse, render, split_frontmatter
from .schema import NUTRIENTS

HEADINGS = ["Ingredients", "Steps", "Nutrition", "Notes"]
REQUIRED_HEADINGS = ["Ingredients", "Steps"]
FORBIDDEN_UNIT = re.compile(r"[¼½¾⅓⅔⅛]|\b(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|oz|ounces?|lbs?|pounds?|EL|TL)\b", re.I)
SMALL_TBSP_AMOUNT = re.compile(r"(?<![\w/.,-])0[.,]\d*[1-9]\d*\s+tbsp\b", re.I)
SOFT_UNIT = re.compile(r"^\s*[-*+]\s+(?:\[[ xX]\]\s+)?\d+(?:[.,]\d+)?\s+(cloves?|slices?|sprigs?|handfuls?|leaves|leaf)\s", re.I)
TIME_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)(?:\s*(?:[-–]|to)\s*(\d+(?:[.,]\d+)?))?\s*[- ]?"
    r"(hours?|hrs?|h|minutes?|mins?|min|m|seconds?|secs?|s|days?|d|nights?)\b", re.I)
CELSIUS_RE = re.compile(r"(\d{2,3})(?:\s*[-–]\s*(\d{2,3}))?\s*°?\s*C\b")
LINK_RE = re.compile(r"!?\[\[[^\]]+\]\]|https?://[^\s)>\]]+")
STOP = {"and", "or", "of", "the", "a", "an", "for", "to", "with", "fresh", "dried", "ground", "whole",
        "large", "small", "medium", "chopped", "about", "optional", "plus", "more", "cooking", "raw"}
STEP_NOTE_RE = re.compile(r"^\s+>\s?\S")  # an indented "> tip" under a step (ADR 0001)
KCAL_RANGE = (5, 1600)


@dataclass
class Issue:
    code: str
    level: str  # error | warning
    message: str

    def __str__(self) -> str:
        return f"{self.code} {self.level}: {self.message}"


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w°.%/-]+", " ", s)).strip()


def _sections(body: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    cur = None
    for line in body.splitlines():
        h = re.match(r"^##\s+(.*?)\s*$", line)
        if h:
            cur = h.group(1)
            out.setdefault(cur, [])
            continue
        if cur:
            out[cur].append(line)
    return out


def _strip_links(text: str) -> str:
    return LINK_RE.sub(" ", text)


def _times(text: str) -> set[tuple[float, str]]:
    text = _strip_links(text)
    found = set()
    for m in TIME_RE.finditer(text):
        unit = m.group(3).lower()
        unit = "h" if unit.startswith("h") else "d" if unit[0] in "dn" else "s" if unit.startswith("s") else "min"
        if unit == "min" and m.group(3).lower() == "m" and not re.search(r"\d\s*m\b(?!l)", m.group(0)):
            continue
        for g in (m.group(1), m.group(2)):
            if g:
                found.add((float(g.replace(",", ".")), unit))
    return found


def _celsius(text: str) -> set[int]:
    text = _strip_links(text)
    return {int(g) for m in CELSIUS_RE.finditer(text) for g in m.groups() if g}


def validate_text(text: str, original: str | None = None, step_quotes: list[str] | None = None) -> list[Issue]:
    issues: list[Issue] = []

    def err(code, msg):
        issues.append(Issue(code, "error", msg))

    def warn(code, msg):
        issues.append(Issue(code, "warning", msg))

    fm, body = split_frontmatter(text)
    # V1 frontmatter
    if not fm:
        err("V1", "no YAML frontmatter")
        return issues
    if fm.get("recipehub") not in (1, 2):
        err("V1", f"recipehub must be 1 or 2, is {fm.get('recipehub')!r}")
    if not str(fm.get("title") or "").strip():
        err("V1", "title is missing")
    if not isinstance(fm.get("servings"), int) or fm["servings"] < 1:
        err("V1", f"servings must be an integer ≥ 1, is {fm.get('servings')!r}")
    for k in ("prep_min", "cook_min"):
        if k not in fm:
            err("V1", f"{k} is missing (use null when unknown)")
        elif fm[k] is not None and (not isinstance(fm[k], int) or fm[k] < 0):
            err("V1", f"{k} must be whole minutes or null, is {fm[k]!r}")
    v1 = fm.get("recipehub") == 1  # version 2 (bread and pizza formulas) may leave out nutrition and source
    nut = fm.get("nutrition_per_serving", None if v1 else {})
    if nut is None or not isinstance(nut, dict):
        err("V1", "nutrition_per_serving is missing (use {} when unknown)")
    elif nut and set(nut) != set(NUTRIENTS):
        err("V1", "nutrition_per_serving must have all eight nutrients or none: missing "
            + ", ".join(sorted(set(NUTRIENTS) - set(nut))))
    if v1 and not str(fm.get("source") or "").strip():
        warn("V1", "source link to the original is missing")

    # V2 headings
    secs = _sections(body)
    order = [h for h in secs if h in HEADINGS]
    for h in REQUIRED_HEADINGS:
        if h not in secs:
            err("V2", f"heading '## {h}' is missing")
    if order != sorted(order, key=HEADINGS.index):
        err("V2", "headings out of order: " + ", ".join(order) + " (expected Ingredients, Steps, Nutrition, Notes)")
    unknown = [h for h in secs if h not in HEADINGS]
    if unknown:
        err("V2", "unknown section(s): " + ", ".join(f"'## {h}'" for h in unknown))

    # V3 ingredient lines
    generated = fm.get("source") == "generated"
    ing_lines = [l for l in secs.get("Ingredients", []) if l.strip() and not l.startswith("###")]
    for l in ing_lines:
        match = ING_RE.match(l)
        if not re.match(r"^\s*[-*+]\s", l) or not match:
            err("V3", f"not an ingredient line: {l.strip()!r}")
            continue
        name_part = match.group("name")
        if generated and not fm.get("pizza") and match.group("u") == "tbsp" and not 0 < float(match.group("q").replace(",", ".")) < 1:
            err("V3", f"tbsp is for amounts below 1: {l.strip()!r}")
        if FORBIDDEN_UNIT.search(re.sub(r"\([^)]*\)", "", name_part)):
            err("V3", f"non-metric amount: {l.strip()!r} (use g, ml, × or pinch)")
        elif SOFT_UNIT.match(l):
            warn("V3", f"count unit outside the contract: {l.strip()!r} (use × or g)")
    if not ing_lines:
        err("V3", "no ingredients")
    for l in secs.get("Steps", []):
        if l.strip() and not STEP_RE.match(l) and not STEP_NOTE_RE.match(l):
            err("V3", f"not a numbered step: {l.strip()!r}")

    # V4 round trip
    try:
        r = parse(text)
        again = parse(render(r))
        a = [(i.name, i.quantity, i.unit) for g in r.groups for i in g.items]
        b = [(i.name, i.quantity, i.unit) for g in again.groups for i in g.items]
        if a != b or r.steps != again.steps or r.servings != again.servings:
            err("V4", "the note does not read back the same after rendering")
    except Exception as e:  # noqa: BLE001
        err("V4", f"the note cannot be parsed: {e}")
        return issues

    # V10 step amounts against the list
    steps_text = "\n".join(r.steps)
    totals: dict[tuple[str, str], float] = {}
    for g in r.groups:
        for i in g.items:
            if i.quantity is not None and (i.unit in ("g", "ml") or (generated and i.unit == "tbsp")):
                base = re.sub(r"\s*\(.*", "", i.name).split(",")[0].strip().lower()
                totals[(base, i.unit)] = totals.get((base, i.unit), 0) + i.quantity
    for (base, unit), total in totals.items():
        for amt in re.findall(rf"(?<![\w/.,-])(\d+(?:[.,]\d+)?)\s*{unit}\s+(?:of\s+)?(?:the\s+)?{re.escape(base)}\b", steps_text, re.I):
            limit = total * 1.1 if unit == "tbsp" else max(total * 1.1, total + 1)
            if float(amt.replace(",", ".")) > limit:
                warn("V10", f"a step uses {amt} {unit} {base}, more than the list's total {total:g} {unit}")
    # a metric amount followed by the original in brackets, "22 ml (1.5 tablespoon)", is fine
    units_text = re.sub(r"\([^)]*\)", "", steps_text)
    if generated and any(unit == "tbsp" for _, unit in totals):
        units_text = SMALL_TBSP_AMOUNT.sub("", units_text)
    if re.search(r"\b\d+(?:[.,]\d+)?\s*(cups?|tbsp|tsp|tablespoons?|teaspoons?|oz|lbs?)\b", units_text, re.I):
        warn("V10", "a step uses a non-metric amount")

    # V12 plausible nutrition
    if r.nutrition.get("kcal") is not None and not KCAL_RANGE[0] <= r.nutrition["kcal"] <= KCAL_RANGE[1]:
        warn("V12", f"{r.nutrition['kcal']:g} kcal per serving looks implausible")

    if original is None:
        return issues

    o = _fold(original)
    note_all = _fold(text)
    # V5 steps come from the original
    if step_quotes is not None:
        if len(step_quotes) != len(r.steps):
            err("V5", f"{len(r.steps)} steps but {len(step_quotes)} source quotes")
        for n, q in enumerate(step_quotes, 1):
            if not q.strip():
                err("V5", f"step {n} has no source quote")
            elif _fold(q) not in o:
                err("V5", f"step {n} quotes text that is not in the original: {q[:80]!r}")
    elif r.steps:
        _, obody = split_frontmatter(original)
        if not re.search(r"(?m)^\s*(\d+[.)]|[-*+]|#+)\s|\.\s", obody):
            warn("V5", "steps exist but the original shows no method; check they are not invented")

    # V6 every ingredient comes from the original
    for g in r.groups:
        for i in g.items:
            words = [w for w in re.findall(r"[a-zà-ÿ]{3,}", _fold(re.sub(r"\(.*?\)", "", i.name))) if w not in STOP]
            initials = "".join(w[0] for w in re.findall(r"[a-z]+", _fold(re.sub(r"\(.*?\)", "", i.name))))
            abbrev = re.findall(r"\(([a-z]{2,6})\)", i.name.lower())
            if words and not any(w[:4] in o for w in words) and not (len(initials) > 2 and re.search(rf"\b{initials}\b", o)) \
                    and not any(re.search(rf"\b{a}\b", o) for a in abbrev):
                err("V6", f"ingredient not found in the original: {i.name!r}")

    # V7 times and Celsius temperatures survive
    missing_t = _times(original) - _times(text)
    # "1.5 hours" may become "90 minutes": accept a converted equivalent
    have = {(v * 60 if u == "h" else v, "min" if u == "h" else u) for v, u in _times(text)}
    missing_t = {(v, u) for v, u in missing_t if (v * 60 if u == "h" else v, "min" if u == "h" else u) not in have}
    if missing_t:
        err("V7", "time(s) of the original missing: " + ", ".join(f"{v:g} {u}" for v, u in sorted(missing_t)))
    missing_c = _celsius(original) - _celsius(text)
    if missing_c:
        err("V7", "temperature(s) of the original missing: " + ", ".join(f"{c} °C" for c in sorted(missing_c)))

    # V8 links and embeds survive
    for link in dict.fromkeys(LINK_RE.findall(original)):
        if link.rstrip(".,;") not in text:
            err("V8", f"link or embed of the original missing: {link[:80]}")

    # V9 prep/cook time plausibility
    total = (r.prep_min or 0) + (r.cook_min or 0)
    if total:
        longest = max((v * 60 if u == "h" else v * 1440 if u == "d" else v for v, u in _times(original) if u != "s"), default=0)
        if longest >= 240 and total >= longest * 0.9:
            warn("V9", f"prep + cook is {total} min, close to the {longest:g} min soak/rest/proof time of the original")
    del note_all
    return issues


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.level == "error"]


def original_of(note: Path, text: str, vault: Path) -> str | None:
    src = re.search(r"\[\[(.+?)\]\]", str(split_frontmatter(text)[0].get("source") or ""))
    if not src:
        return None
    p = vault / (src.group(1) + ".md")
    return p.read_text(encoding="utf-8") if p.exists() else None


def main(argv: list[str]) -> int:
    import argparse
    from .config import CFG
    from .markdown_io import is_canonical

    ap = argparse.ArgumentParser(prog="python -m recipehub validate", description=__doc__.split("\n\n")[0])
    ap.add_argument("note", nargs="?")
    ap.add_argument("--original")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--folder")
    ap.add_argument("--write", action="store_true", help="with --all: write _Review.md into each top-level folder")
    a = ap.parse_args(argv)

    if a.note and not a.all:
        p = Path(a.note)
        text = p.read_text(encoding="utf-8")
        orig = Path(a.original).read_text(encoding="utf-8") if a.original else original_of(p, text, CFG.vault_dir)
        found = validate_text(text, orig)
        for i in found:
            print(i)
        print("valid" if not errors(found) else f"INVALID: {len(errors(found))} error(s)")
        return 1 if errors(found) else 0

    root = CFG.recipes_dir / a.folder if a.folder else CFG.recipes_dir
    per_folder: dict[str, list[tuple[str, list[Issue]]]] = {}
    n_err = n_notes = 0
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(CFG.recipes_dir)
        if any(x.startswith((".", "_")) for x in rel.parts):
            continue
        text = p.read_text(encoding="utf-8")
        if not is_canonical(text):
            continue
        n_notes += 1
        found = validate_text(text, original_of(p, text, CFG.vault_dir))
        if found:
            per_folder.setdefault(rel.parts[0], []).append((rel.with_suffix("").as_posix(), found))
            n_err += bool(errors(found))
    for folder, items in per_folder.items():
        print(f"## {folder}")
        for name, found in items:
            print(f"  {name}")
            for i in found:
                print(f"    {i}")
        if a.write:
            lines = ["# Notes to review", "", "Written by `python -m recipehub validate --all --write`. "
                     "Errors break the format contract (docs/adr/0001); warnings need a look.", ""]
            for name, found in items:
                lines.append(f"## [[{Path(name).name}]]")
                lines += [f"- **{i.code} {i.level}:** {i.message}" for i in found] + [""]
            (CFG.recipes_dir / folder / "_Review.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{n_notes} note(s) checked, {n_err} with errors, "
          f"{sum(len(v) for v in per_folder.values()) - n_err} with warnings only")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
