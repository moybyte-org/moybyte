# #173 — Config tab wastes ~60% of the panel at desktop window sizes

- **State:** CLOSED
- **Labels:** maturity:idea, area:editor
- **Author:** nikola-j
- **Created:** 2026-07-29
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/173

## Description

Found while recording the README GIFs on the windowed desktop tier.

In a default-sized Editor window on the 1024×600 desk (~758×380 of panel), the
Config tab draws its four cards in a band at the top and leaves roughly **60% of
the panel empty** below them. It is the first thing on screen when the Editor
opens, so it is also the first impression of the tier — and it sits on screen
for ~1.3s at the head of two of the three README GIFs.

This is a gap in the responsive Config layout (`cards_layer` / `CardsLayout`) at
desktop sizes, not a recording artifact. It is verbatim-correct at 320×240 per
the #39 step-3 contract; it simply has no idea what to do with the extra room.

Options worth weighing:

- flow the cards into 2 columns past some width threshold
- grow card height / type so four cards fill the panel
- keep one column but centre the band vertically — cheapest, and probably the
  worst-looking

Reproduce:

```
.venv/bin/python tools/simulate_desktop.py --size 1024x600 --windowed
```

then open any cart in the Editor — it lands on Config.
