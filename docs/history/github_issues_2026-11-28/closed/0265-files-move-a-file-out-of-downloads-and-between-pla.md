# #265 — Files: move a file out of Downloads (and between places)

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, build:host
- **Author:** nikola-j
- **Created:** 2026-11-19
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/265

## Description

A file beamed from another console lands in `files/Downloads/` under a safe name (`docs/netplay_v1.md` §7). Files can OPEN it, open it WITH an app, SEND it and DELete it, and nothing else: there is no way to move it to the place it belongs (a drawing to Drawings, a text to Notes), so Downloads is where every arrival stays.

**Wanted**
- A MOVE verb on a file's row in Files: pick the destination place, the file goes there under its name, with the same safe-name and collision rules an arrival gets.
- A destination only takes what its kind can hold (`native/moy_store/moy_ufiles.c`'s kinds): moving a file somewhere its app cannot read it is refused with a reason, never a silent rename.
- Works by keyboard, by gamepad and by touch (#242).

**To decide**
- Whether this is a Files-only action or a call apps get too (`files.move` in the OS call table, `docs/app_api_v1.md`). The call table is public, so adding to it is an owner call.
- Whether rename comes with it; a move is a rename across places.

Follows the beam work in #7.

## Comments (1)

### nikola-j — 2026-11-27

Folded into #353, the one checklist of small fixes (owner, 2026-11-27). What's left of this issue is its item there.
