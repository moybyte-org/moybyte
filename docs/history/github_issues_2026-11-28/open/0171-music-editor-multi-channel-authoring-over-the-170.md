# #171 — Music editor: multi-channel authoring over the #170 model

- **State:** OPEN
- **Labels:** maturity:idea, area:editor, area:audio
- **Author:** nikola-j
- **Created:** 2026-07-29
- **Updated:** 2026-07-29
- **URL:** https://github.com/moybyte-org/moybyte/issues/171

## Description

#170 gave the MODEL multi-channel music (rows as lists of up to 4 SFX ids, per-row `row_secs`, SFX loop ranges) — imported p8 songs use all of it. The on-device MusicEditor stays single-channel by design: it safely edits **channel 0** of a list row (showing `SFX n+2ch`), keeps `row_secs` aligned through add/del/move/undo, and cycles all 8 waves — but a kid cannot yet *author* harmony, per-note effects, loop ranges, or per-row lengths.

Scope when picked up:
- a channel selector (or a 4-lane song view) so every row channel is editable
- an effect column in the SFX step view (the model's optional 4th field)
- loop-range editing (loop_start + the loop flag)
- optional: per-row length editing (`row_secs`) — or keep that import-only

Constraints: `_base`-verbatim byte-identical rule for the frozen tiers, and the #111 op-history model (snapshot tuples already carry `row_secs`).
