# #125 — Device: publish flow — upload your cart from the console

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/125

## Description

# Device: publish flow — upload your cart from the console

**Status:** OPEN — idea. Sub-issue of the cart-sharing parent.
**Relates to:** #38 (wifi + permission/parent-gate spirit), #47 (versioning — a re-publish bumps the cart version)

## One line

A kid taps PUBLISH on their project, a parent approves, the cart uploads to the gallery's pending queue.

## Shape

- **Entry point**: the Editor project picker's card menu (beside Copy/Delete) — publish is a project-management verb, so it lives where project management lives.
- **Pack + upload**: zip the cart folder (excluding `journal.jsonl`/`thumbs/` — history stays private), POST it with a publish token over the wifi service; chunked/resumable is nice-to-have, carts are small.
- **Parent gate**: publishing is off until enabled behind the parental gate; the gate can be as simple as a settings toggle + hold-to-confirm in v1, real PIN later.
- **Author handle** chosen once (profile-adjacent — coordinate with the multi-kid profiles issue so a handle belongs to a profile).
- **Host CLI fallback**: `tools/gallery_publish.py <cart>` so publishing works before the on-device flow ships — and forever after for the PC-first SDK crowd.

## Non-goals (v1)

- No edit-after-publish/unpublish self-service (ask the moderator), no publish of wallpapers/Desk-Lab docs (games first).
