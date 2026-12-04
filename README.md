# Recipe Hub

This runs on your Mac with your Obsidian recipes and a local model in Ollama.

- **Background conversion.** Any new note in your recipes folder becomes a standard metric recipe note. The original note is kept in `_originals/`.
- **Cooking page for iPhone and iPad.** Change the servings and every amount rescales. Ingredients and steps have checkboxes. Times in the steps ("10 minutes", "2–3 min", "1 Std") become tap-to-start timers, and the screen stays on while you cook.
- **Cook from my list.** Type what you have, or keep it in `Pantry.md`. You get 3 dish ideas, pick one, and it writes the full recipe. You can then save it to the vault.
- Everything stays on your Mac. Tailscale makes the page reachable only from your own devices.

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

## Which model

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
   - Nutrition is estimated per ingredient and summed in code. Small models get totals wrong when they add up themselves.
   - Generation runs in two steps: ideas first, then the full recipe. Two similar recipes from your vault are sent along as style examples.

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

**Notes that get converted:** any `.md` file under the recipes folder without `recipehub: 1` in its frontmatter. Exceptions are files in folders starting with `_` or `.`, and files whose names start with `_`. Notes that aren't recipes are left alone and remembered. A note that fails 3 times is skipped until you edit it.

## Commands

```bash
.venv/bin/python -m recipehub scan              # convert pending notes now
.venv/bin/python -m recipehub convert note.md   # preview a conversion, changes nothing
tail -f ~/Library/Logs/recipehub.log
launchctl kickstart -k gui/$(id -u)/com.recipehub.server   # restart after editing .env
```

## Limits

- **Timers on iPhone.** Safari pauses web pages in the background. Timers keep correct time and show "Done!" when you come back, but the beep only plays while the page is open. The screen-awake feature helps with this.
- **Nutrition values** are model estimates, good to about ±15%. They aren't lab values.
- **First conversion of a big vault** takes a while, about 30–90 s per recipe on a 27B model. Leave the Mac awake overnight, or run `scan`.
