# #203 — Chrome tap targets: a PPI floor independent of font scale (chrome_scale)

- **State:** CLOSED
- **Labels:** maturity:spec, area:input, area:wm
- **Author:** nikola-j
- **Created:** 2026-08-18
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/203

## Description

**Owner calls, 2026-08-19 (from the Guition font_scale A/B, #202):** at 1× the 3.5″ glass was untappable, and 2× — built, shipped, and reverted the same day — "looks bad": text at 1× reads *fine*, the actual problem is **tap-target size**. The direction that replaces magnification: *"a smallest icon size, especially in the top bar: it shouldn't follow font size … the menus don't shrink under some PPI."* **Deferred until after the UI refactor** (owner call), and **relevant to the P4 too**, which is why this is its own issue rather than a #202 tail item.

## The problem in numbers

480×320 @ 3.5″ ≈ 165 PPI → a 16px bar icon is **2.46mm**, the 18px bar **2.77mm** — physically smaller than the T-Deck's (143 PPI) on a board that is touch-ONLY. The P4 at fs 2 already sits at ~4.8mm icons, so a ~4.5mm floor changes nothing there today — but the floor *formalizes* why the P4 is fine, and protects any denser future glass.

## The shape of the fix (seam map from the 2026-08-19 audit)

- **`chrome.Layout` is the single place the geometry lives** — `status_h`/`bar_icon`/`bar_stride` and every bar button rect, plus `set_row_h` (Settings rows), all scale with `fs` today. Add a second scale beside it: `chrome_scale` (cs ≥ fs, **default = fs** so every existing tier and the frozen `(320,240,1)` `_base` branch stay byte-identical). GEOMETRY reads cs; TEXT stays fs and centers in the taller elements. A board opts in by declaring its panel diagonal; cs derives from a minimum physical icon size (~4.5mm on a 16px icon puts the Guition at cs 2, leaves the P4 and T-Deck unchanged).
- **The bar has THREE draw arms** in `bar_layer.py` (frozen 320×240 module-constant rects, the `_ZONE_*` variants, and the responsive `lay.*` arm) — the first two are baseline-frozen and must not move; only the `lay.*` arm follows cs. Bar text (clock/title) draws at hand-tuned `y=3`-style offsets that need centering against a cs-tall bar.
- **The Library shelf already models the answer**: resolution-driven with fs-only-as-floors since the 2026-07-12 owner call ("everything is 1x; two resolutions"), and its footer scroll arrows already carry explicit touch-target floors — which is why the launcher was the one surface that felt right at 1× on the Guition.
- Hit-testing shares the layout rects, so tap targets grow with the geometry for free. Surfaces in scope: the bar, the ≡ system menu, the Settings rows. Candidate second pass: the editor symbol palette (the Guition has no keyboard).
- One operational note: `font_scale` is a persisted user setting (Settings cycles it) — a constructor-default change alone does not move a board whose store disagrees.

Full A/B record and verdicts: #202 (comments of 2026-08-19).

## Comments (2)

### nikola-j — 2026-08-20

**The gate is satisfied: the UI refactor landed on `dev` 2026-08-19** (ten commits, `bc2586a…3b22d5a`; `docs/ui_refactor_2026-08.md` is the record). `chrome.Layout` is still the single place the geometry lives, and the shell now has 87 pixel goldens + 300 sub-surface hashes across five configs — which is exactly the net a `chrome_scale` defaulting to `fs` needs in order to prove it moved nothing.

### nikola-j — 2026-09-18

Shipped on `dev` (`0079eb2`). Geometry follows `chrome_scale`, text stays on the font scale, and `cs` derives from a physical tap-target floor off the board's declared panel diagonal — exactly the shape in the body, defaulting to `fs` so every existing tier and the frozen `(320,240,1)` `_base` branch stay byte-identical. `4cd8eab`/`5864916` declared the 7" P4's glass and recorded the T-Deck's decline as a decision.

Guards: `tests/test_chrome_tap_floor.py` pins the floor; `tests/test_board_toml.py` pins the declarations; the 87 shell goldens across five configs pin that the default moved nothing. `61063a5` fixed the one tool that had baked a row height (`p4_autotest`'s settings swipe now starts inside the view whatever the row height).
