# #94 — [tracker] Config editor ("Make it mine" cards) — status & gaps

- **State:** OPEN
- **Labels:** tracker, area:editor, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/94

## Description

**Living tracker** for the CONFIG tab (`CardsLayer` / `CardsLayout` in `runtime/cards_layer.py`). It is a cart-tuning surface that edits `config.json` against a cart's declared `edit` schema. It is **not** a code/asset editor. A cart with no `edit` schema opens on Code instead. Sub-tracker of #88.

**Maturity:** ③ prototype; it works for what it does.

**What works today:**
- One card per `edit` field, with -/+ stepping (tap halves / left-right).
- Visual displays: gauge slider, count-of-icons, choice-icons, sprite-tile picker, bg-thumbnail picker.
- A scroll window + drag.
- A malformed field degrades to one inline "!" card instead of crashing the tab.
- PLAY re-runs and persists; responsive.
- The header INFO button opens the CART INFO modal for title and author (2581f4a6; `tests/test_config_editor_manifest.py`).

**Known gaps / wishlist** (add freely):
- [ ] Author the `edit` schema itself. Today Config only *consumes* a schema the cart declares, so adding fields means hand-editing the cart. The design is not settled.
- [x] Cart manifest / metadata editing: title and author, through CART INFO (`moy_carts.save_manifest_meta`). Permissions are not editable here.
- [x] Validation feedback for bad/out-of-range field definitions: the inline "!" card with its reason (6cb7af0d).

## Comments (1)

### nikola-j — 2026-07-20

Implemented (local master, not yet pushed): CART INFO modal in the Config tab (title/author editing via save_manifest_meta — atomic, preserves all other manifest fields incl. graduated/runtime; blank title rejected; wifi-field typing idiom) and validation feedback for bad edit-field defs (inline '!' card instead of a crash; also guarded the adjust() stepper path which bypassed draw()'s try/except). 20 new tests. Skipped: the edit-schema authoring UI (design not settled) and permissions editing (gates privileged system-app identity — security-sensitive, needs its own decision).
