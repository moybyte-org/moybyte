# #241 — Look: restyle the Editor's Config, Blocks, Map, Scene and Music tabs

- **State:** OPEN
- **Labels:** maturity:idea, area:editor
- **Author:** nikola-j
- **Created:** 2026-10-20
- **Updated:** 2026-10-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/241

## Description

The Editor's Config, Blocks, Map, Scene and Music tabs never got the 2026-10 look. Only Code and Sprites have targets in `docs/look_2026-10.md`; step 26a's notes say the others are "none of them a target".

Config is the first screen of every Make pick. It still draws all-capital headings ("MAKE IT MINE"), an orange INFO tag and a grey focus plate, and it has no hint strip (design review round 5, R5-06).

On 2026-10-20 the owner decided this is not part of the current look phase. It comes after the perf pass, in this order:
- Draw targets for each tab first, as the other steps did.
- Restyle Config first, then Blocks, Map, Scene and Music.
- Each tab lays out through its `*Layout` formula on every canvas, the T-Deck's 320×240 included.
