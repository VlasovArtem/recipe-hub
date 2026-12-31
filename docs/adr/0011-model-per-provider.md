# 0011. Save a model name per provider with the model settings

Status: Accepted
Date: 2026-12-31
Feature: 14_settings-page
Supersedes: - | Superseded by: -

## Context
ADR 0009 stores `{mode, provider}` in `STATE_DIR/settings.json`. Model names come only from `.env`, read once at
start (recipehub/config.py:88-99). The developer wants to choose the model on the settings page (issue #14).

## Decision
We will add an optional `models` object `{claude?, codex?, agy?, ollama?}` to `settings.json`. `routing()` carries it,
so a task keeps the models it started with. A saved model wins over `.env`, `TRANSLATE_MODEL` included; a missing
entry means the `.env` value. `TRANSLATE_MODEL` applies to Ollama only, and with saved
settings only when `TRANSLATE_BACKEND` is Ollama, as today. An explicit `translate --model`
flag wins over everything. `RECIPE_REVIEW_MODEL` still picks the Ollama check model. Names are limited to 100
characters of `A-Z a-z 0-9 . _ : / -` and may not start with `-`, because they become CLI arguments.

## Alternatives considered
- Rewrite `.env` - needs a restart and risks the user's file (as in ADR 0009).
- One model field for the selected provider - switching providers would lose the choice.

## Consequences
- Good: models change without a restart; old files stay valid.
- Bad / cost: a mistyped or retired model fails the task until changed; no fallback to another model.
- Follow-ups: the Go migration must keep the `models` object and its rules.
