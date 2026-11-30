# #196 — Always-raw keyboard mode on the T-Deck? (decode shift/sym ourselves)

- **State:** CLOSED
- **Labels:** maturity:idea, status:pending-decision, area:input
- **Author:** nikola-j
- **Created:** 2026-08-14
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/196

## Description

## The question

Should the T-Deck keyboard just run in **raw-matrix mode all the time**, with the console decoding everything itself — instead of switching between raw (while a cart runs) and the C3's 1-byte ASCII (everywhere else)?

Raised by the owner while the A/B keys were being moved to K/L (`f89fd06`).

## Why it's tempting, and it isn't wrong

- **One decoder instead of two.** The two paths are two mappings of one keyboard that have to agree, and they *had already drifted* — `hjkl` was a full vim d-pad on the raw path and only partly present on the ASCII one, and an audit of the pair misread it. (That specific hazard is now closed: both resolve through one `KEY_BUTTON` table, with `decode_raw` a pure function and `tests/test_tdeck_keymap.py` checking the two agree for every key. So the *acute* reason is gone; the structural one isn't.)
- **True held-state everywhere.** ASCII mode reports each key once on the press edge with no autorepeat, so `TDeckKeyboard` fakes a hold with a `KEY_HOLD_MS` latch. Menu navigation in the launcher gets that fake; raw would give it the real thing.
- **Multi-key rollover.** Raw reports the whole matrix, so walk-and-fire works. ASCII is one byte per read and physically cannot.

## Why it is not the cheap win it looks like

1. **We would have to own shift and sym.** The C3 resolves them on-keyboard today (`keyboard[][]` and `keyboard_symbol[][]` in the vendor firmware). In raw mode we get bare bits, so always-raw means vendoring and maintaining base/shift/sym layout tables — and that is the **code editor's typing correctness**, on a keyboard that has no `= [ ] { } < > %` keys at all, which is exactly why the sym layer matters and why the editor already needs an on-screen symbol palette.
2. **The ASCII path cannot be deleted anyway.** Raw needs keyboard firmware ≥ 2025-06-12; older units ignore `0x03`, and `_read_raw_buttons` detects the stray ASCII byte and sticks the session back on the ASCII+latch path (`_raw_unsupported`). So the end state is *two paths plus three layout tables* — more code, not less.
3. **Key repeat becomes ours.** Typing wants delay-then-repeat semantics; raw gives held-state and we'd implement the timing. Doable, arguably better, but it is work with a feel component that only glass can judge.
4. **Mode transitions are the historic hazard.** An earlier attempt garbled the editor *irreversibly* by missing the `0x04` revert. Always-raw removes that class of bug — genuinely a point in its favour, and worth weighing against the three above.

## Where that leaves it

Not blocked, not scheduled. The acute problem it would have solved (two decoders drifting) is fixed more cheaply. What remains is a real but modest upside — honest held-state in menus, multi-key, no mode flips — against owning three layout tables on the path that must never mistype.

**Decide it when something needs it**, e.g.:
- a cart or app that genuinely needs two simultaneous keys outside a game,
- launcher/editor navigation where the `KEY_HOLD_MS` latch feels wrong on glass,
- another mode-transition bug.

If it is taken, the order that keeps it safe: vendor the two layout tables into one module beside `RAW_KEYS`, keep the ASCII path as the old-firmware fallback, extend `tests/test_tdeck_keymap.py` to diff raw-decoded text against ASCII-decoded text across the whole matrix × {plain, shift, sym}, and only then flip the default.

## Comments (1)

### nikola-j — 2026-11-01

Decided and built: the T-Deck has two keyboard modes, with the decoder in C (owner answers in 9acfc62a4; built in 61fb2ceed and 0d9921310; native/moy_input/moy_kbd.c).
