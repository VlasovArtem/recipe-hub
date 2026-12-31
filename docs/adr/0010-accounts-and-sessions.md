# 0010. Require a server-side session for every request, with accounts in a local SQLite file

Status: Accepted
Date: 2026-12-31
Feature: 2
Supersedes: - | Superseded by: -

## Context
The app has no authentication (README.md:126-127); it is published on the tailnet by `tailscale serve`, and can be bound to the LAN.
Issue #2 asks for a login with accounts in SQLite and favorites per login; recipes stay shared.
State databases live in `STATE_DIR` (recipehub/config.py:82); the index database drops only its own tables on a version bump (recipehub/index.py:61-78).

## Decision
We will keep users, sessions and favorites in `STATE_DIR/users.db` (mode 0600, `PRAGMA user_version`), never dropped on a schema change.
We will hash passwords with `hashlib.scrypt` (n=2^14, r=8, p=1, 16-byte salt per user, parameters stored per row).
We will issue a random 32-byte token in an HttpOnly, SameSite=Lax cookie and store only its SHA-256, with a 90-day absolute expiry.
We will deny every request by default in one middleware; only `/`, `/manifest.webmanifest`, `/static/*`, `/api/health` and the signup, login and logout routes are open, and reject a POST whose `Sec-Fetch-Site` header is present and is neither `same-origin` nor `none`.

## Alternatives considered
- Tailscale identity headers - no SQLite accounts as the issue asks, and absent on the LAN bind.
- Signed stateless cookies (JWT) - logout cannot revoke them; needs a secret to manage.
- HTTP Basic auth - no login page or logout, poor in a home-screen app.
- A per-route dependency - a new route is open unless someone remembers to add it.

## Consequences
- Good: no new dependency; new routes are protected by default.
- Bad / cost: sign-up is open to anyone who can reach the page; no password reset or rate limit; plain HTTP on the LAN sends passwords unencrypted.
- Follow-ups: the Go server must read the same `users.db` and cookie.
