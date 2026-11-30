# #266 — Notes fails with a MemoryError on a multi-megabyte file

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, build:device
- **Author:** nikola-j
- **Created:** 2026-11-19
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/266

## Description

Opening a 3 MB text file in Notes on a console raises MemoryError: Notes reads the whole file into the heap. Before beaming (#7) a file that size could not reach a console's Files; now any file can arrive in Downloads and be opened WITH Notes.

**Seen** on glass during the beam's file tests, with a 3 MB file sent from another console and opened from Files.

**Wanted**
- Opening a file too large for the editor never raises: the person is told the file is too large to edit, and the app stays up.
- Better: a read-only view that pages the file from the store through `ui.text_view`, so a large log or text can at least be read.
- The limit comes from what the board's heap can hold at the time, not a constant shared across boards.

The same question applies to any app that takes a file through OPEN WITH; Notes is the one that was hit.

## Comments (1)

### nikola-j — 2026-11-27

Folded into #353, the one checklist of small fixes (owner, 2026-11-27). What's left of this issue is its item there.
