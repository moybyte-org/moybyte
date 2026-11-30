# #162 — Cart identity: namespaced <author>.<title> ids instead of the title slug

- **State:** CLOSED
- **Labels:** maturity:idea, area:carts, build:host
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/162

## Description

## The idea

Give every cart a **namespaced id** — `<author>.<title>` (Pocketbyte's convention:
`crtguy.snake/`, `info.json` inside) — instead of keying it off the title slug.

Today `seed_builtins` derives the on-SD folder as `slug(cart["title"]) + ".moy"`
(`moy_carts.py:546`) while the host sim copies the *source* folder name. That
divergence is exactly what broke `AppearanceAppLayer.is_app` on device: the
device seeded `appearance.moy` from the title "Appearance", the repo folder is
`system_carts/theme_picker.moy`. It's pinned now by
`tests/test_device_seed_parity.py`'s app-identity test, but the test pins the
symptom — the identity model is still "whatever the title happens to slugify to."

Two things a stable id fixes that a title slug can't:

- **Renaming a cart changes its identity.** Title is user-editable. Rename in the
  editor and the folder/save/pmem lineage should not move, but the slug says it does.
- **Collisions between kids' carts and system carts.** Two "Snake" carts can't
  coexist. With sharing (#65 multiplayer, any future cart swapping) that stops
  being hypothetical.

## Sketch

- `manifest.json` grows `"id": "<author>.<title>"`, written at `create()` time and
  never derived from the title again.
- Folder name becomes the id; `title` becomes purely display text.
- `load`/`scan`/`seed_builtins`/`duplicate` key off id.
- Migration: a cart with no `id` gets one synthesised from its current folder name
  on first load, so existing SD cards and every `system_carts/*` folder keep working
  untouched. Same tolerant-migration shape as the #111 per-file cursor map.
- `author` needs a source. Probably a Settings field defaulting to something
  anonymous — worth deciding before building, it's the only genuinely open question.

## Why now

Came out of a Discord thread with the PURR OS and Pocketbyte authors about a common
Lua game spec. Pocketbyte already ships `<author>.<title>/` bundles, and if a shared
cart format ever happens, namespaced ids are the part of their design worth taking
regardless of whether anything else is shared.

Not urgent. Filed so the identity model is a decision rather than an accident.

## Comments (1)

### nikola-j — 2026-11-01

Done: a cart id is <author>.<name> per SPEC 3.1, with vendor fields under "moybyte" (5fa2363f3). Built-ins ship as system_carts/moybyte.<slug>.moy (61ffd6bde), and the browser side matches (643ab9743).
