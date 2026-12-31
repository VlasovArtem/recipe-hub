# Recipe Hub

This runs on your Mac with your Obsidian recipes and a local model in Ollama.

- **Background conversion.** Any new note in your recipes folder becomes a standard metric recipe note. The original note is kept in `_originals/`.
- **Cooking page for iPhone and iPad.** Change the servings and every amount rescales. Ingredients and steps have checkboxes. Times in the steps ("10 minutes", "2–3 min", "1 Std") become tap-to-start timers, and the screen stays on while you cook.
- **Cook from my list.** Type what you have, or keep it in `Pantry.md`. Pick an idea and RecipeHub writes a recipe for your Drafts.
- **Ask for a recipe.** Describe the dish and any constraints in one message. Ollama drafts it, an optional reviewer can correct it, and you decide whether to save it to the vault.
- With a local Ollama model and cloud review off, the request and draft stay on your Mac. With `LLM_BACKEND=claude`, the conversion and pantry flows send their prompts to Anthropic. Tailscale makes the page reachable only from your own devices.

## Setup (about 10 minutes)

```bash
# 1. Ollama + a model (pick one for your RAM, see below)
brew install ollama            # or the app from ollama.com
ollama pull qwen3.6:27b

# 2. Recipe Hub
cd recipe-hub
./install.sh                   # first run creates .env
open -e .env                   # set VAULT_DIR, RECIPES_SUBDIR, MODEL
./install.sh                   # installs and starts it (also at every login)

# 3. Tailscale (Mac and iPhone/iPad signed in to the same tailnet)
tailscale serve --bg 8765
```

Next, open `https://<mac-name>.<tailnet>.ts.net` in Safari, tap Share and choose **Add to Home Screen**. It now opens full screen like an app.

You need HTTPS from `tailscale serve` for the screen-awake feature. Plain `http://100.x.y.z:8765` won't work for it.

## Login

The login page offers sign-up and log-in. Sign-up is open to anyone who can reach the page, so keep the
server on your tailnet. Every page and API route needs a login, except the login page itself, its static
files and `/api/health` (which returns only `{"status":"ok"}`). Accounts and sessions are stored in
`~/.recipehub/users.db`; passwords are kept only as scrypt hashes, and a session lasts 90 days.
There is no password reset. The plain-HTTP LAN bind (`HOST=0.0.0.0`) sends passwords unencrypted;
use Tailscale Serve (HTTPS) for anything beyond a trusted network. The CLI (`python -m recipehub …`)
works without an account.

## Add a recipe by hand

Open **Add a recipe** from the menu. Enter a title, pick the course folder, then add ingredients either as a pasted list (one per line) or one at a time. The line format is `amount unit name (note)`, for example `150 g All-Purpose Flour (optionally gluten-free)`; use `to taste Salt` for seasoning and `pcs` for whole items. A line that does not match is refused with the reason. Ingredients are converted to metric in code. The model only corrects spelling and grammar and splits the method into steps.

The typed text is kept in the originals folder, the note is checked against the note format ([ADR 0001](docs/adr/0001-recipe-note-format.md), `python -m recipehub validate`) before it is written, and it is translated if `AUTO_TRANSLATE` is on. See [ADR 0005](docs/adr/0005-manual-recipe-entry.md).

## Ask for a recipe

Open **Ask for a recipe** from the recipe list. Try “A dairy-free chickpea and spinach dinner for four, ready in 30 minutes.” The page shows progress while the selected backend (Ollama unless you chose remote) drafts and a reviewer checks the recipe if enabled. Recipes written by **Ask for a recipe** and **Cook from my list** appear under **Drafts**.

Without saved settings (`.env` mode), the message box uses the local model set in `MODEL`. Thinking and review both default to off. Enable review in `.env` and restart Recipe Hub with `hub restart` or the launchctl command below.

```dotenv
RECIPE_REVIEW=true
CLAUDE_MODEL=haiku
RECIPE_REVIEW_BACKENDS=claude,codex,agy,ollama
CODEX_MODEL=gpt-6-luna
CODEX_REASONING_EFFORT=low
AGY_MODEL=gemini-4-hydrogen-low
# Optional. Set this to an installed Ollama model tag for local fallback.
RECIPE_REVIEW_MODEL=
```

RecipeHub tries reviewers in the configured order. It skips missing CLIs and continues after errors such as authentication, quota, timeout, or invalid structured output. Each attempt receives the original request and the same draft. Install and sign in to the CLIs you want to use. `CLAUDE_BIN`, `CODEX_BIN`, and `AGY_BIN` override path discovery. `RECIPE_REVIEW_TIMEOUT` sets the per-attempt limit in seconds for cloud reviewers. The local reviewer uses `LLM_TIMEOUT`. The draft names the reviewer that succeeded. If every reviewer fails, the draft shows the error and is available for manual review.

RecipeHub passes the configured model to each cloud CLI. Codex defaults to GPT-6 Luna with low reasoning effort. Antigravity defaults to Gemini 4 Hydrogen Low. Run `agy models` to see the model slugs available to your account.

Cloud review sends the request and draft to each attempted provider until one succeeds. Use `RECIPE_REVIEW_BACKENDS=ollama` and set `RECIPE_REVIEW_MODEL` for local-only review. The reviewer checks servings, dietary restrictions, quantities, units, timing, ingredient use, and cooking instructions. [Claude Code CLI](https://code.claude.com/docs/en/cli-reference) · [Codex CLI](https://learn.chatgpt.com/docs/non-interactive-mode) · [Antigravity CLI](https://antigravity.google/docs/cli/headless/)

Put one-off preferences in the message box. To make a requirement apply to future runs, update `REQUEST_RULES`, which the drafting model and each reviewer receive. [Shared recipe instructions](recipehub/generator.py)

### Review draft recipes

Open a recipe under **Drafts** to see a reviewer note under **Recipe details**, **Ingredients**, **Steps**, and **Notes**. For each section, **Approve section** adopts the suggested version, **Decline change** keeps the original, and **Write correction** lets you save your own version. Section decisions survive reloads and service restarts.

After you resolve suggested changes, **Approve recipe** calculates nutrition from your final ingredients and writes the recipe to the vault. **Discard draft** removes the draft. Draft data is stored in `recipe-drafts.db` under `STATE_DIR` (default `~/.recipehub`).

To revise a saved recipe, open **Improve this recipe** and describe what you want to change. RecipeHub checks the proposed recipe and runs the configured review when enabled. The improvement draft shows the original and proposed text for each changed section. Apply, decline, or edit the changes, then use **Save as new recipe** to save a separate version alongside the original.

### Try the local model

From the RecipeHub checkout, run the same request with thinking off, then on. The command prints a Markdown preview to stdout. It can use the local nutrition database and never saves a recipe to the vault.

```bash
ollama list
request='A dairy-free chickpea and spinach dinner for two, ready in 30 minutes.'
time env MODEL=qwen3:14b RECIPE_REVIEW=false RECIPE_NUTRITION_FETCH=false RECIPE_THINK=false .venv/bin/python -m recipehub ask "$request"
time env MODEL=qwen3:14b RECIPE_REVIEW=false RECIPE_NUTRITION_FETCH=false RECIPE_THINK=true .venv/bin/python -m recipehub ask "$request"
```

Compare whether the recipe meets the serving count, ingredients, time limit, and other constraints, along with the wall-clock time. `RECIPE_THINK` applies to the drafting model. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

### Learn from reviewer corrections

In a draft, click **Generate local improvement report** to compare the original recipe with the sections you accepted or edited. The report lists specific before-and-after changes and suggested checks for a local model evaluation. Pending, declined, and superseded reviewer suggestions appear separately. Copy the report to use as evidence when updating `REQUEST_RULES` or creating an evaluation case. RecipeHub builds the report in your browser from the draft already on screen.

Check **Use my final version in future local drafts** before approving if your final recipe is a good example. When the draft and final version differ, RecipeHub stores the request, original draft, reviewer, final version, and changed fields in `recipe-feedback.db` under `STATE_DIR` (default `~/.recipehub`).

On future requests, the Ollama draft prompt can include up to two approved examples from similar requests. Reviewers receive the current request and draft. For a recurring issue, update `REQUEST_RULES` or add a check and compare the results before and after the change.

### Evaluate local drafts

Run the fixed English cases, then repeat with approved examples enabled. Both commands stop after the draft and print per-case checks and timings as JSON. Use `--list` to see case names or `--case chickpeas` for a quicker run.

```bash
RECIPE_THINK=false .venv/bin/python -m recipehub evaluate
RECIPE_THINK=false .venv/bin/python -m recipehub evaluate --examples
```

Keep the benchmark requests separate from your approved examples. The checks cover servings, declared time, ingredient names, metric units in steps, and explicit step quantities that exceed the amount listed. Read the draft to assess cooking quality and instructions.

### Nutrition for generated recipes

Both generation flows use `recipehub/nutrition.py` to calculate totals from the final quantities and the local ingredient database. If any ingredient lacks data, a density, or a piece weight, the preview lists what’s missing and omits the total. `RECIPE_NUTRITION_FETCH=true` enables lookup of missing ingredient names in USDA FoodData Central. USDA matches are cached and marked unverified until checked. Use the nutrition CLI to fill gaps or update a saved recipe.

```bash
.venv/bin/python -m recipehub nutrition --help
.venv/bin/python -m recipehub nutrition recipe "/path/to/recipe.md" --offline --write
```

## Which model

### Configuration page

Open **Settings** in the home menu (`#/settings`) to pick a mode and a provider (Claude, Codex or Gemini via `agy`):

- **Local**: every model task runs on Ollama; nothing is sent to a cloud service.
- **Local + verify**: Ollama drafts; the selected provider checks recipe requests and improvements.
- **Remote**: the selected provider does all model work, drafts included. Note text is sent to its cloud service.

Saved settings are stored in `STATE_DIR/settings.json` and override the backend lines of `.env`
(`LLM_BACKEND`, `CONVERT_FALLBACK`, `TRANSLATE_BACKEND`, `RECIPE_REVIEW_BACKENDS`) until you delete that file.
They apply to the next task without a restart. If the selected provider fails on an answer the task needs,
the task fails with an error naming it; it never switches to another provider. A failed optional check (the
recipe review) leaves the draft usable and shows the error instead. Changing the settings needs a login (see below).

**Fastest: Claude Haiku through Claude Code.** If the `claude` CLI is installed and signed in, set
`LLM_BACKEND=claude`, `CLAUDE_MODEL=haiku` and `WORKERS=4` in `.env`. A note takes about 10 s instead of
1–2 min, and it uses your Claude subscription (no API key). The text of each note is sent to Anthropic.

**Fully local: Ollama.** The rest of this section is about local models.

Llama 3.1 8B does poorly at this job. It mixes up units, invents amounts and writes vague steps. Two things fix most of that:

1. **A newer, larger model.** In 2026 lists, the Qwen 3.6 family is the top pick for structured output on a Mac, and Gemma 4 is the choice for smaller machines.

   | Mac memory | MODEL |
   |---|---|
   | 16 GB | `gemma4:26b-a4b` or `qwen3.6:14b` |
   | 24–32 GB | `qwen3.6:27b` |
   | 32 GB+ | `qwen3.6:35b` (MoE, fast) |
   | 64 GB+ | `llama3.3:70b` also works |

   Check the exact tags at ollama.com/library. Keep `OLLAMA_THINK=false` so the model doesn't spend minutes reasoning before it writes the JSON.

2. **Less work for the model.** Recipe Hub already does this:
   - Output is forced into a JSON schema, so the model can't drift.
   - Cups, spoons, oz and lb are converted in code. The model only guesses weights that need food knowledge ("1 cup chopped walnuts").
   - During note conversion, nutrition is estimated per ingredient and summed in code. Generated recipes use the ingredient database.
   - **Cook from my list** generates ideas first, then the full recipe. Two similar recipes from your vault are sent along as style examples.

## The note format

```markdown
---
recipehub: 1
title: Chickpea Curry
servings: 4
prep_min: 15
cook_min: 30
tags: [curry, recipe, vegan]
nutrition_per_serving: {kcal: 420, protein_g: 15, fat_g: 18, ...}
source: "[[Recipes/_originals/Chickpea Curry]]"
---
# Chickpea Curry

## Ingredients
### Sauce
- [ ] 400 ml coconut milk — 100 ml per serving
- [ ] 6 g salt — 1.5 g per serving
- [ ] 2 × onions — 0.5 per serving
- [ ] black pepper — to taste

## Steps
1. [ ] Simmer for 20 min, stirring now and then.

## Nutrition
| Nutrient | Per serving | Total | ...
```

The rules are enforced in code, whatever the model returns:
- Liquids are always in ml.
- Solids are always in g, even 1 tsp of salt. Spoons and cups never appear.
- Whole items are counts (×).
- Temperatures are in °C.

You can edit converted notes in Obsidian, and the web page reads your changes. Keep the `- [ ] <number> <g|ml|×> <name>` line shape and the `## Ingredients` / `## Steps` headings.

Bread formula notes use `recipehub: 2` with a `bread` block. See [the Bread format ADR](docs/adr/0002-bread-formulas.md) for baker’s percentages and levain builds.

**Notes that get converted:** any `.md` file under the recipes folder without a `recipehub` format marker in its frontmatter. Exceptions are files in folders starting with `_` or `.`, and files whose names start with `_`. Notes that aren't recipes are left alone and remembered. A note that fails 3 times is skipped until you edit it.

## Commands

```bash
.venv/bin/python -m recipehub scan              # convert pending notes now
.venv/bin/python -m recipehub convert note.md   # preview a conversion, changes nothing
tail -f ~/Library/Logs/recipehub.log
launchctl kickstart -k gui/$(id -u)/com.recipehub.server   # restart after editing .env
```

## Limits

- **Timers on iPhone.** Safari pauses web pages in the background. Timers keep correct time and show "Done!" when you come back, but the beep only plays while the page is open. The screen-awake feature helps with this.
- **Nutrition values** depend on ingredient matches, quantities, and serving sizes. Older and converted recipes can contain model estimates.
- **First conversion of a big vault** takes a while, about 30–90 s per recipe on a 27B model. Leave the Mac awake overnight, or run `scan`.
