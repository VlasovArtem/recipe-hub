"""Nutrition facts per ingredient, from a local database first and USDA FoodData Central second.

Values are stored once per ingredient, per 100 g, with what is needed to turn a recipe amount into grams:
density (g per ml) for liquids and the weight of one piece for countable items. A recipe's nutrition is
then summed in code and divided by its servings. Nothing here guesses: an ingredient the database cannot
answer is reported as missing, and the nutrition-facts skill finds it (on the web if need be) and stores it.

    python -m recipehub nutrition recipe NOTE.md [--servings N] [--write] [--json]
    python -m recipehub nutrition item "200 g flour" ["2 pcs egg" ...] [--servings N] [--json]
    python -m recipehub nutrition lookup NAME            local database, else USDA (stored, unverified)
    python -m recipehub nutrition candidates NAME        USDA matches to choose from
    python -m recipehub nutrition pick NAME FDC_ID       store that USDA food for NAME (verified)
    python -m recipehub nutrition confirm NAME           mark the stored match as checked
    python -m recipehub nutrition set NAME --kcal K --protein P --fat F --saturated-fat S --carbs C
                                      --sugar SU --fiber FI --salt SA --source URL     values per 100 g
    python -m recipehub nutrition unit NAME [--density G_PER_ML] [--piece-g G] [--source URL]
    python -m recipehub nutrition alias ALIAS NAME       e.g. alias "garlic cloves" garlic
    python -m recipehub nutrition show [NAME]            stored items (all, or one)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import yaml

from .config import CFG
from .markdown_io import split_frontmatter
from .schema import NUTRIENTS
from .units import fmt

DB_PATH = Path(os.environ.get("NUTRITION_DB") or CFG.state_file.parent / "nutrition.db")
FDC_URL = "https://api.nal.usda.gov/fdc/v1"
FDC_KEY = os.environ.get("FDC_API_KEY", "").strip() or "DEMO_KEY"  # DEMO_KEY: ~30 requests/hour
LABELS = {"kcal": ("Energy", "kcal"), "protein_g": ("Protein", "g"), "fat_g": ("Fat", "g"),
          "saturated_fat_g": ("– saturated", "g"), "carbs_g": ("Carbohydrates", "g"),
          "sugar_g": ("– sugars", "g"), "fiber_g": ("Fibre", "g"), "salt_g": ("Salt", "g")}
# USDA nutrient numbers. Energy: 208 (kcal) in SR Legacy, 957/958 (Atwater) in Foundation foods.
FDC_NUMBERS = {"protein_g": ["203"], "fat_g": ["204"], "saturated_fat_g": ["606"], "carbs_g": ["205"],
               "sugar_g": ["269", "269.3"], "fiber_g": ["291"]}
PINCH_G = 0.4
VOLUME_UNITS = {"cup": 240.0, "cups": 240.0, "tbsp": 15.0, "tsp": 5.0}
COUNT_UNITS = {"clove", "cloves", "leaf", "leaves", "sprig", "sprigs", "slice", "slices", "handful", "handfuls"}
# Words that describe a processed form; a match carrying one the query does not ask for is a worse match.
FORM_WORDS = {"puffed", "flour", "powder", "dehydrated", "canned", "frozen", "fried", "cooked", "boiled",
              "roasted", "dried", "sweetened", "juice", "oil", "sauce", "baby", "infant", "pre-gelatinized",
              "with", "candied", "breaded", "imitation", "substitute", "low", "reduced", "nonfat", "fat-free",
              "white", "yolk", "and", "blend", "mixed", "spread", "dressing", "formulated", "prepared"}


# ---------------------------------------------------------------- database

def db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS items (
            name TEXT PRIMARY KEY,            -- normalized ingredient name
            kcal REAL, protein_g REAL, fat_g REAL, saturated_fat_g REAL,
            carbs_g REAL, sugar_g REAL, fiber_g REAL, salt_g REAL,   -- all per 100 g
            density_g_ml REAL,                -- grams per ml, for amounts in ml
            piece_g REAL,                     -- grams per piece, for amounts in pcs
            source TEXT NOT NULL,             -- usda | web | manual
            source_ref TEXT,                  -- FDC id or URL
            description TEXT,                 -- what the values describe, e.g. the USDA food name
            verified INTEGER NOT NULL DEFAULT 0,
            updated TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS aliases (alias TEXT PRIMARY KEY, name TEXT NOT NULL);
    """)
    return con


def norm(name: str) -> str:
    """'Chickpeas, dried (soaked 12 h)' -> 'chickpeas, dried'. Lower case, no brackets or extra spaces."""
    name = name.lower()
    while True:  # innermost brackets first, so "eggplant (cubes (2 medium))" loses all of them
        stripped = re.sub(r"\([^()]*\)|\[[^\[\]]*\]", " ", name)
        if stripped == name:
            break
        name = stripped
    name = re.sub(r"[()\[\]]", " ", name)
    name = re.sub(r"\*+", "", name)
    return re.sub(r"\s+", " ", name).strip(" ,.-")


def resolve(con: sqlite3.Connection, name: str) -> str:
    n = norm(name)
    row = con.execute("SELECT name FROM aliases WHERE alias = ?", (n,)).fetchone()
    return row["name"] if row else n


def get_item(con: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM items WHERE name = ?", (resolve(con, name),)).fetchone()


def put_item(con: sqlite3.Connection, name: str, values: dict, **meta) -> None:
    row = {k: values.get(k) for k in NUTRIENTS}
    row.update(meta)
    row["name"] = resolve(con, name)
    row["updated"] = dt.datetime.now().isoformat(timespec="seconds")
    old = get_item(con, name)
    if old:  # keep unit data the new source does not bring
        for k in ("density_g_ml", "piece_g"):
            if row.get(k) is None:
                row[k] = old[k]
    cols = ", ".join(row)
    con.execute(f"INSERT OR REPLACE INTO items ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
    con.commit()


# ---------------------------------------------------------------- USDA FoodData Central

def fdc_search(query: str, n: int = 10) -> list[dict]:
    r = httpx.get(f"{FDC_URL}/foods/search", timeout=30, params={
        "query": query, "dataType": "Foundation,SR Legacy", "pageSize": n, "api_key": FDC_KEY})
    if r.status_code == 429:
        raise httpx.HTTPError("USDA rate limit reached (DEMO_KEY allows ~30 requests/hour); set FDC_API_KEY in .env")
    r.raise_for_status()
    return r.json().get("foods", [])


def fdc_food(fdc_id: int) -> dict:
    r = httpx.get(f"{FDC_URL}/food/{fdc_id}", timeout=30, params={"api_key": FDC_KEY})
    r.raise_for_status()
    return r.json()


def _number(n: dict) -> str:
    return str(n.get("nutrientNumber") or (n.get("nutrient") or {}).get("number") or "")


def complete(food: dict) -> bool:
    """Lists sugars and fibre too, so nothing is silently counted as 0."""
    nums = {_number(n) for n in food.get("foodNutrients", [])}
    return bool({"269", "269.3"} & nums) and "291" in nums


def fdc_values(food: dict) -> dict | None:
    """Per-100 g values in our nutrient keys, or None when the core ones are missing."""
    by = {}
    for n in food.get("foodNutrients", []):
        v = n.get("value", n.get("amount"))
        unit = (n.get("unitName") or (n.get("nutrient") or {}).get("unitName") or "").upper()
        if v is not None:
            by[_number(n)] = (float(v), unit)
    vals = {}
    for num in ("208", "957", "958"):
        if num in by and by[num][1] == "KCAL":
            vals["kcal"] = by[num][0]
            break
    for key, nums in FDC_NUMBERS.items():
        for num in nums:
            if num in by:
                vals[key] = by[num][0]
                break
    if "307" in by:  # sodium mg -> salt g
        vals["salt_g"] = round(by["307"][0] * 2.5 / 1000, 3)
    if not all(k in vals for k in ("kcal", "protein_g", "fat_g", "carbs_g")):
        return None
    for k in NUTRIENTS:
        vals.setdefault(k, 0.0)  # a nutrient USDA does not list for a food is taken as 0
    return vals


def score(query: str, description: str, data_type: str) -> float:
    q = set(re.findall(r"[a-z]+", query.lower()))
    d = re.findall(r"[a-z]+", description.lower())
    ds = set(d)
    s = 3.0 * len(q & ds) / max(len(q), 1)
    if d and d[0] in q or (d and d[0].rstrip("s") in {w.rstrip("s") for w in q}):
        s += 2
    if "raw" in ds and "raw" not in q and not ({"cooked", "boiled", "roasted", "baked"} & q):
        s += 1
    s -= 1.5 * len((ds & FORM_WORDS) - q)
    s -= 0.05 * len(d)  # shorter, plainer descriptions first
    if data_type == "SR Legacy":
        s += 0.3  # lists sugars more often than Foundation foods
    return s


def ranked(query: str) -> list[dict]:
    foods = [f for f in fdc_search(query) if fdc_values(f)]
    # Relevance first; listing sugars and fibre is a bonus, never enough to beat a better name match.
    return sorted(foods, key=lambda f: -(score(query, f["description"], f.get("dataType", "")) + (1.0 if complete(f) else 0.0)))


def store_fdc(con: sqlite3.Connection, name: str, food: dict, verified: bool) -> None:
    detail = fdc_food(food["fdcId"])
    density, piece = portions(detail)
    put_item(con, name, fdc_values(food) or fdc_values(detail) or {}, source="usda",
             source_ref=str(food["fdcId"]), description=food["description"], verified=int(verified),
             density_g_ml=density, piece_g=piece)


def portions(detail: dict) -> tuple[float | None, float | None]:
    """Density from a cup/tbsp/tsp portion, piece weight from a whole-item portion."""
    ml = {"cup": 236.6, "tbsp": 14.79, "tablespoon": 14.79, "tsp": 4.93, "teaspoon": 4.93, "fl oz": 29.57}
    density = piece = None
    for p in detail.get("foodPortions", []):
        g = p.get("gramWeight")
        amount = p.get("amount") or 1
        text = " ".join(str(p.get(k) or "") for k in ("modifier", "portionDescription")).lower()
        unit = ((p.get("measureUnit") or {}).get("name") or "").lower()
        if not g:
            continue
        for word, vol in ml.items():
            if density is None and (unit == word or re.search(rf"\b{word}\b", text)) and "chopped" not in text and "sliced" not in text:
                d = round(g / (amount * vol), 3)
                if 0.02 <= d <= 2.5:  # anything else is a mislabelled portion, not a density
                    density = d
        part = re.search(r"\b(slices?|rings?|strips?|sticks?|chopped|sliced|diced|leaf|leaves|sprigs?|stalks?|spears?|florets?|pieces? of|cup|tbsp|tsp|oz|lb)\b", text + " " + unit)
        if not part and re.search(r"\b(medium|large|small|whole|clove|egg|fruit|each|item)\b", text + " " + unit):
            rank = 0 if "medium" in text else (1 if re.search(r"\b(whole|each|clove|egg|fruit|item)\b", text) else 2)
            if piece is None or rank < piece[0]:
                piece = (rank, round(g / amount, 1))
    return density, (piece[1] if piece else None)


# ---------------------------------------------------------------- calculation

@dataclass
class Line:
    name: str
    quantity: float | None
    unit: str
    grams: float | None = None
    item: str = ""            # database item used
    problem: str = ""         # why this line could not be counted
    note: str = ""            # what was assumed


@dataclass
class Result:
    servings: int
    lines: list[Line] = field(default_factory=list)
    total: dict = field(default_factory=dict)
    per_serving: dict = field(default_factory=dict)
    unverified: list[str] = field(default_factory=list)

    @property
    def missing(self) -> list[Line]:
        return [l for l in self.lines if l.problem]


def calculate(items: list[tuple[str, float | None, str]], servings: int, fetch: bool = True) -> Result:
    """items: (name, quantity, unit) with unit g | ml | pcs | pinch | to taste | ''."""
    with closing(db()) as con:
        return _calculate(con, items, servings, fetch)


def _calculate(con: sqlite3.Connection, items: list[tuple[str, float | None, str]],
               servings: int, fetch: bool) -> Result:
    res = Result(servings=max(int(servings or 1), 1))
    total = {k: 0.0 for k in NUTRIENTS}
    for name, q, unit in items:
        line = Line(name, q, unit)
        res.lines.append(line)
        if re.search(r"\bsee [^)]*section", name, re.I):
            line.note = "counted in the section it points to"
            continue
        if unit == "to taste":
            line.note = "to taste, not counted"
            continue
        if q is None and unit != "pinch":
            line.problem = "no amount in the recipe"
            continue
        row = get_item(con, name)
        if row is None and fetch:
            try:
                found = ranked(resolve(con, name))
                if found:
                    store_fdc(con, name, found[0], verified=False)
                    row = get_item(con, name)
            except httpx.HTTPError:
                line.problem = "USDA lookup failed"
                continue
        if row is None:
            line.problem = "not in the database or USDA"
            continue
        line.item = row["name"]
        if not row["verified"]:
            res.unverified.append(f"{row['name']} → {row['description']} ({row['source']} {row['source_ref']})")
        if unit in VOLUME_UNITS:  # older and format-2 notes: cups and spoons are volumes
            q, unit = q * VOLUME_UNITS[unit], "ml"
        elif unit in COUNT_UNITS:  # a clove, leaf, sprig or slice is one piece of the item
            unit = "pcs"
        if unit == "g":
            line.grams = q
        elif unit == "pinch":
            line.grams = PINCH_G * (q or 1)
        elif unit == "ml":
            if row["density_g_ml"]:
                line.grams = q * row["density_g_ml"]
            else:
                line.problem = "no density (g/ml) for this item"
        elif unit in ("pcs", "×", "x"):
            if row["piece_g"]:
                line.grams = q * row["piece_g"]
            else:
                line.problem = "no piece weight for this item"
        else:
            line.problem = f"unknown unit {unit!r}"
        if line.grams is not None and not line.problem:
            for k in NUTRIENTS:
                total[k] += (row[k] or 0) * line.grams / 100
    res.unverified = sorted(set(res.unverified))
    res.total = {k: round(v, 1) for k, v in total.items()}
    res.per_serving = {k: (round(v / res.servings) if k == "kcal" else round(v / res.servings, 1)) for k, v in total.items()}
    return res


def recipe_items(text: str) -> tuple[list[tuple[str, float | None, str]], int]:
    from .markdown_io import parse
    r = parse(text)
    return [(i.name, i.quantity, i.unit) for g in r.groups for i in g.items], r.servings


ITEM_RE = re.compile(r"^\s*(?P<q>\d+(?:[.,]\d+)?)\s*(?P<u>g|ml|pcs|pc|×|x|pinch)\s+(?P<name>.+?)\s*$", re.I)


def parse_item(s: str) -> tuple[str, float | None, str]:
    m = ITEM_RE.match(s)
    if not m:
        return (s.strip(), None, "")
    u = m.group("u").lower()
    return (m.group("name"), float(m.group("q").replace(",", ".")), "pcs" if u in ("pc", "×", "x") else u)


# ---------------------------------------------------------------- write back into a note

def set_nutrition(text: str, per_serving: dict, servings: int) -> str:
    """Replace nutrition_per_serving in the frontmatter and the ## Nutrition section; nothing else changes."""
    fm, body = split_frontmatter(text)
    fm["nutrition_per_serving"] = {k: per_serving[k] for k in NUTRIENTS if k in per_serving}
    fm["nutrition_source"] = "ingredient_database"
    fm["nutrition_source"] = "ingredient_database"
    head = "---\n" + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip() + "\n---\n"
    table = ["## Nutrition", "", f"Calculated from per-ingredient values (USDA FoodData Central and other sources). "
             f"Total is for {servings} servings.", "", "| Nutrient | Per serving | Total |", "|---|---:|---:|"]
    for k in NUTRIENTS:
        label, unit = LABELS[k]
        v = per_serving[k]
        table.append(f"| {label} | {fmt(v)} {unit} | {fmt(round(v * servings, 1))} {unit} |")
    section = "\n".join(table) + "\n"
    if re.search(r"^## Nutrition\s*$", body, re.M):
        body = re.sub(r"^## Nutrition\s*$.*?(?=^## |\Z)", section + "\n", body, count=1, flags=re.M | re.S)
    elif re.search(r"^## Notes\s*$", body, re.M):
        body = re.sub(r"^(## Notes\s*)$", section + "\n" + r"\1", body, count=1, flags=re.M)
    else:
        body = body.rstrip("\n") + "\n\n" + section
    return head + body


# ---------------------------------------------------------------- CLI

def report(res: Result, as_json: bool) -> None:
    if as_json:
        print(json.dumps({"servings": res.servings, "per_serving": res.per_serving, "total": res.total,
                          "complete": not res.missing, "unverified": res.unverified,
                          "lines": [l.__dict__ for l in res.lines]}, ensure_ascii=False, indent=1))
        return
    print(f"Servings: {res.servings}")
    for l in res.lines:
        amount = f"{fmt(l.quantity)} {l.unit}" if l.quantity is not None else (l.unit or "-")
        state = f"✗ {l.problem}" if l.problem else (l.note or f"{fmt(round(l.grams, 1))} g as “{l.item}”")
        print(f"  {amount:>10}  {l.name:<40} {state}")
    print("Per serving: " + ", ".join(f"{LABELS[k][0].strip('– ')} {fmt(v)} {LABELS[k][1]}" for k, v in res.per_serving.items()))
    if res.unverified:
        print("Unverified matches (check them, then confirm, pick another or set values):")
        for u in res.unverified:
            print("  " + u)
    print("Complete." if not res.missing else f"INCOMPLETE: {len(res.missing)} ingredient(s) not counted.")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m recipehub nutrition", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("recipe"); p.add_argument("note"); p.add_argument("--servings", type=int)
    p.add_argument("--write", action="store_true", help="write the result into the note (only when complete)")
    p.add_argument("--json", action="store_true"); p.add_argument("--offline", action="store_true")
    p = sub.add_parser("item"); p.add_argument("items", nargs="+"); p.add_argument("--servings", type=int, default=1)
    p.add_argument("--json", action="store_true"); p.add_argument("--offline", action="store_true")
    p = sub.add_parser("lookup"); p.add_argument("name")
    p = sub.add_parser("candidates"); p.add_argument("name")
    p = sub.add_parser("pick"); p.add_argument("name"); p.add_argument("fdc_id", type=int)
    p = sub.add_parser("confirm"); p.add_argument("name")
    p = sub.add_parser("set"); p.add_argument("name")
    for k, flag in [("kcal", "--kcal"), ("protein_g", "--protein"), ("fat_g", "--fat"), ("saturated_fat_g", "--saturated-fat"),
                    ("carbs_g", "--carbs"), ("sugar_g", "--sugar"), ("fiber_g", "--fiber"), ("salt_g", "--salt")]:
        p.add_argument(flag, dest=k, type=float, required=True)
    p.add_argument("--source", required=True, help="URL the values come from"); p.add_argument("--description", default="")
    p.add_argument("--density", type=float); p.add_argument("--piece-g", type=float)
    p = sub.add_parser("unit"); p.add_argument("name"); p.add_argument("--density", type=float)
    p.add_argument("--piece-g", type=float); p.add_argument("--source", default="")
    p = sub.add_parser("alias"); p.add_argument("alias"); p.add_argument("name")
    p = sub.add_parser("show"); p.add_argument("name", nargs="?")
    p = sub.add_parser("delete", help="remove a stored entry (and aliases pointing to it)"); p.add_argument("name")
    a = ap.parse_args(argv)
    con = db()

    if a.cmd == "recipe":
        path = Path(a.note)
        text = path.read_text(encoding="utf-8")
        items, servings = recipe_items(text)
        res = calculate(items, a.servings or servings, fetch=not a.offline)
        report(res, a.json)
        if a.write:
            if res.missing:
                print("Not written: the result is incomplete.", file=sys.stderr)
                return 1
            if res.unverified:
                print("Not written: confirm or replace the unverified matches first.", file=sys.stderr)
                return 1
            path.write_text(set_nutrition(text, res.per_serving, res.servings), encoding="utf-8")
            print(f"Written to {path}")
        return 0 if not res.missing else 2
    if a.cmd == "item":
        res = calculate([parse_item(s) for s in a.items], a.servings, fetch=not a.offline)
        report(res, a.json)
        return 0 if not res.missing else 2
    if a.cmd == "lookup":
        row = get_item(con, a.name)
        if row is None:
            found = ranked(resolve(con, a.name))
            if not found:
                print(f"No USDA match for {a.name!r}. Find the values on the web and use: set")
                return 2
            store_fdc(con, a.name, found[0], verified=False)
            row = get_item(con, a.name)
        print(json.dumps(dict(row), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "candidates":
        for f in ranked(norm(a.name)):
            v = fdc_values(f)
            print(f"{f['fdcId']:>8}  {f.get('dataType',''):<10} {f['description']}  ({fmt(v['kcal'])} kcal/100 g)")
        return 0
    if a.cmd == "pick":
        food = fdc_food(a.fdc_id)
        food.setdefault("fdcId", a.fdc_id)
        if not fdc_values(food):
            print("That USDA food lacks core values; pick another or use: set")
            return 2
        store_fdc(con, a.name, {"fdcId": a.fdc_id, "description": food.get("description", ""), **food}, verified=True)
        print(json.dumps(dict(get_item(con, a.name)), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "confirm":
        if not get_item(con, a.name):
            print(f"{a.name!r} is not stored."); return 2
        con.execute("UPDATE items SET verified = 1 WHERE name = ?", (resolve(con, a.name),)); con.commit()
        print("confirmed"); return 0
    if a.cmd == "set":
        put_item(con, a.name, {k: getattr(a, k) for k in NUTRIENTS}, source="web", source_ref=a.source,
                 description=a.description or a.name, verified=1, density_g_ml=a.density, piece_g=a.piece_g)
        print(json.dumps(dict(get_item(con, a.name)), ensure_ascii=False, indent=1)); return 0
    if a.cmd == "unit" and a.density is not None and not 0.02 <= a.density <= 2.5:
        print("A density must be between 0.02 and 2.5 g/ml."); return 2
    if a.cmd == "unit":
        if not get_item(con, a.name):
            print(f"{a.name!r} is not stored; look it up or set it first."); return 2
        if a.density is not None:
            con.execute("UPDATE items SET density_g_ml = ? WHERE name = ?", (a.density, resolve(con, a.name)))
        if a.piece_g is not None:
            con.execute("UPDATE items SET piece_g = ? WHERE name = ?", (a.piece_g, resolve(con, a.name)))
        con.commit(); print(json.dumps(dict(get_item(con, a.name)), ensure_ascii=False, indent=1)); return 0
    if a.cmd == "alias":
        con.execute("INSERT OR REPLACE INTO aliases VALUES (?, ?)", (norm(a.alias), norm(a.name))); con.commit()
        print(f"{norm(a.alias)} → {norm(a.name)}"); return 0
    if a.cmd == "delete":
        name = resolve(con, a.name)
        if not con.execute("SELECT 1 FROM items WHERE name = ?", (name,)).fetchone():
            print(f"{a.name!r} is not stored."); return 2
        con.execute("DELETE FROM items WHERE name = ?", (name,))
        con.execute("DELETE FROM aliases WHERE name = ? OR alias = ?", (name, norm(a.name))); con.commit()
        print(f"deleted {name}"); return 0
    if a.cmd == "show":
        rows = [get_item(con, a.name)] if a.name else con.execute("SELECT * FROM items ORDER BY name").fetchall()
        for r in rows:
            if r:
                print(f"{r['name']:<30} {fmt(r['kcal'])} kcal/100 g  density {r['density_g_ml'] or '-'}  piece {r['piece_g'] or '-'} g  "
                      f"{'✓' if r['verified'] else '?'} {r['source']} {r['source_ref'] or ''}  {r['description'] or ''}")
        return 0
    return 1
