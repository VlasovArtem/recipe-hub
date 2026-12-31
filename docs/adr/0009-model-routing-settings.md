# 0009. Pick the model backend from saved settings, with three modes

Status: Accepted
Date: 2026-12-31
Feature: 1_configuration-page
Supersedes: - | Superseded by: -

## Context
Backends come from `.env`, read once into `CFG` (recipehub/config.py:78-128). Drafts hard-code Ollama
(recipehub/generator.py:230-244) and ADR 0004 defaults translation to Ollama. The developer wants to
choose the mode and provider on a page (issue #1). The app has no login.

## Decision
We will store `{mode, provider}` in `STATE_DIR/settings.json` and resolve every model task's backends
from it in one function, once when the task starts. Modes: `local` (Ollama only), `local_verify`
(Ollama works, the provider checks recipe requests and improvements), `remote` (the provider does
everything, drafts included). With saved settings no unselected provider is called; an explicit
`translate --backend` flag still wins.
Saved `local_verify` and `remote` turn the recipe check on whatever `RECIPE_REVIEW` says; in `local`,
`RECIPE_REVIEW` decides. Without saved settings `.env` behaves as before.

## Alternatives considered
- Rewrite `.env` from the page - needs a restart and risks the user's file.
- Keep drafts always local - contradicts "remote only" (developer's choice).

## Consequences
- Good: one place decides where note text goes; switching needs no restart.
- Bad / cost: anyone who can reach the app can send note text to a cloud provider; `.env` backend
  settings are ignored once a choice is saved, and there is no page control to go back (delete the file).
- Follow-ups: the Go migration must keep the file format, routes and mode rules.
