# #136 — Version time machine: kid-facing history browser over the op-history journal

- **State:** OPEN
- **Labels:** maturity:idea, area:editor, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/136

## Description

# Version time machine: kid-facing history browser over the op-history journal

**Status:** OPEN — idea.
**Relates to:** #111 (the unified journal/snapshot store this reads — closed, shipped), #112 (cart-facing history — a sibling consumer of the same core), #88 (editors tracker)

## One line

The #111 journal already records every commit with snapshots and op batches per file — but the only kid-facing doors into it are linear UNDO/REDO and duplicate-as-backup. A visual **time machine** (scrub a timeline, see thumbnails of how the sprite/code/map looked, restore any point) turns the history that already exists into something a kid can *see* — and makes fearless experimentation explicit: "you can always go back."

## Shape

- **Entry**: a HISTORY action beside UNDO/REDO in the Editor bar zone (and in the picker's card menu for whole-project view).
- **Timeline UI**: a scrubbable strip of commits for the **active tab's file** (the #111 per-file cursor scoping already defines this) — each point shows a preview: sprites/map/scene render straight from the snapshot blobs; code shows a diff-ish "lines changed" glance; commits get relative labels ("today", "3 days ago").
- **Restore semantics — never rewrite**: restoring an old point is a NEW commit whose content is that snapshot (exactly how #111's undo-past-a-commit already works), so the timeline only ever grows and nothing is destroyed. "Restore as copy" (a new project from a point) rides `duplicate` for the whole-project case.
- **The graduation moment** (#111's blocks→code) appears as a labeled milestone on the timeline — kids should *see* the day they graduated.
- Journal growth is already pruned/size-managed by #111; the browser is read-only over it, so this is UI work, not storage work.

## Non-goals (v1)

- No branching/forking timelines (restore-as-copy covers it), no cross-file combined timeline, no diff *editor* — previews are for recognition, not merging.
