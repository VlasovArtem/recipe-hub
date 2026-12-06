# ADR 0004 — Multilingual recipe translations (EN / RU) and bilingual generation

- Status: Accepted
- Date: 2026-12-05
- Extends [ADR 0001](0001-recipe-note-format.md), [ADR 0002](0002-bread-formulas.md), [ADR 0003](0003-pizza-recipes.md)

## Context

Recipe Hub keeps canonical Markdown recipe notes in the Obsidian vault in English so that `nutrition.db`, USDA FoodData Central lookups, Obsidian wikilinks, and iCloud sync remain single-source and uncluttered. Users want to browse, search, cook, and generate recipes in **Russian** as well as **English**, without duplicating Markdown files in Obsidian or paying high API costs to translate ~300 recipes.

## Decision

1. **Canonical vault stays English.** Existing Markdown notes in `Recipes/` remain the source of truth.
2. **Persistent SQLite translation store (`recipe-translations.db`).** Stored under `STATE_DIR` (separate from the disposable `recipes-index.db` so `reindex` never wipes translations):
   - `recipe_translations`:
     - `path TEXT NOT NULL`
     - `lang TEXT NOT NULL` (`"ru"`, etc.)
     - `source_hash TEXT NOT NULL`
     - `title TEXT NOT NULL`
     - `group_name TEXT NOT NULL`
     - `description TEXT NOT NULL`
     - `tags_json TEXT NOT NULL`
     - `groups_json TEXT NOT NULL` (JSON list of `{"title": str, "items": [str, ...]}` matching source `groups` 1:1)
     - `steps_json TEXT NOT NULL`
     - `notes_json TEXT NOT NULL`
     - `updated_at REAL NOT NULL`
     - `PRIMARY KEY (path, lang)`
   - `recipe_translations_fts`: FTS5 virtual table (`path UNINDEXED, lang UNINDEXED, title, group_name, description, tags, ingredients`, `tokenize='unicode61 remove_diacritics 2'`) for fast Cyrillic and prefix search.
   - `translation_glossary`: `PRIMARY KEY (source_text, lang, kind)` caching normalized translations of ingredient names, tags, group names, and section headings (`Before baking` → `До выпечки`, `After baking` → `После выпечки`, etc.) to cut token usage and enforce consistent culinary terminology.
3. **Translate text only — preserve all numbers, units, nutrition, and structure in code.**
   - `source_hash(recipe)` hashes only translatable text fields (`title`, `group`, `description`, `tags`, ingredient group titles, ingredient names, `steps`, `notes`).
   - Quantities (`quantity`, `unit`), `servings`, `prep_min`, `cook_min`, `nutrition`, `bread`, and `pizza` specs always come from the canonical source recipe.
   - Unit display names, pluralization (Russian 3-form plurals), UI chrome, and Russian step timer parsing (`ч/час/часа/часов`, `мин/минут/минуты/минуту`, `сек/секунд/секунды/секунду`) are handled in the frontend (`app.js`).
4. **API contract:**
   - `GET /api/recipes?lang=en|ru&...`: When `lang=ru`, overlays translated fields for translated recipes, routes `q` through `recipe_translations_fts` (falling back to English matches for untranslated notes), and includes `translation_status` (`"ok" | "stale" | "missing"`) on each item.
   - `GET /api/recipe?path=...&lang=en|ru`: When `lang=ru`, overlays translated text via `apply_translation` while preserving all numeric/structural fields, and includes `translation_status`.
   - `POST /api/recipe/translate`: Accepts `{"path": str, "lang": "ru"}` to translate a single recipe on demand and persist it.
   - `POST /api/ask`, `POST /api/ideas`, `POST /api/drafts/from-idea`: Accept optional `language: "en" | "ru" | null` (auto-detected from Cyrillic characters when omitted).
5. **Bilingual generation (Option 1):**
   - Draft and review in the user's requested/detected language (`en` or `ru`) while keeping metric schema units (`g`, `ml`, `pcs`, `to taste`).
   - On `drafts.approve()`:
     - `en` draft: calculate nutrition, save canonical English `.md` to the vault, and optionally trigger background EN→RU translation when `AUTO_TRANSLATE=true`.
     - `ru` draft: translate the approved Russian recipe to English, calculate nutrition on the English recipe, save canonical English `.md` to the vault, and store the already-approved Russian text directly in `recipe-translations.db` keyed by the saved English `source_hash`.
6. **Cost-efficient bulk translation CLI:**
   - `python -m recipehub translate --to ru [--backend ollama|claude|agy] [--model M] [--batch 5] [--workers 1] [--limit N] [--force]`
   - Defaults to local Ollama (`TRANSLATE_BACKEND=ollama`, $0), packs multiple recipes per prompt, pre-resolves known glossary terms, validates exact 1:1 array lengths with Pydantic, and is fully resumable via `source_hash`.
