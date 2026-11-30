# #103 — [tracker] Dev tooling & pipeline — build/test automation, repo tooling

- **State:** CLOSED
- **Labels:** tracker, maturity:idea, area:tooling
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/103

## Description

**Living tracker** for developer tooling: the issue mirror / status dashboard, build/test automation, and the automated development pipeline.

**Maturity:** ① idea for the automated pipeline. The issue taxonomy and the generated `docs/issues/STATUS.md` dashboard exist (`make sync-issues`, see `docs/issue_taxonomy.md`).

**Known gaps / wishlist** (add freely):
- [ ] An automated issue → Claude → build/test loop with a clean human hand-off for hardware testing (#34)
- [x] Colorize the label taxonomy in the GitHub UI and delete the superseded loose labels. The colors are applied (`docs/issue_taxonomy.md`, Housekeeping) and the loose labels are gone.

**Member issues:** #34 · #161 (nested below).

## Comments (2)

### nikola-j — 2026-07-20

Label housekeeping done: taxonomy colors verified against docs/issue_taxonomy.md (area:* blue, maturity:* green gradient, status:* warm escalation, tracker purple), descriptions added to all 27 taxonomy labels, and the 12 superseded pre-taxonomy labels deleted (each verified to have zero OPEN issues first; GitHub defaults left untouched).

### nikola-j — 2026-11-11

Closing: both members are closed (#34, #161), and the remaining checkbox pointed at #34. Nothing left to track.
