# #36 — Guided PICO-8 → KidCode porting (cart conversion as a learn-to-port activity)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/36

## Description

## Guided PICO-8 → KidCode porting (turn cart conversion into a learning activity)

We're Python-first (#6), so a PICO-8 cart can't "just run" — the kid has to **port** it. That's not a limitation; it's the lesson. Lean into it: the `.p8` importer (#13, `tools/import_p8.py`) already brings the **art + sound across automatically** and drops the original **PICO-8 Lua in as a commented reference** + a runnable Python stub. This issue makes that port **guided** instead of "here's some Lua, good luck" — so a kid learns *how two consoles' APIs differ* by porting a real cart.

### Why this is a nice fit
- **On-mission**: a kids' console where importing a favorite PICO-8 cart becomes a hands-on "port it to make it run here" exercise — assets free, logic ported.
- **Synergy with the runtime decision (#6)**: precisely *because* we chose Python over Lua, conversion requires porting → the teaching moment exists. (Lua-first would've made carts "just run" and removed the lesson.)
- Builds directly on the already-reviewed `.p8` importer branch; no new runtime work.

### What to add
1. **Inline `# PORT NOTE:` annotations** in the generated `main.py`, next to the Lua reference, for the known PICO-8 → KidCode gotchas (from the #13 analysis):
   - **Inverted draw verbs**: PICO-8 `rect` = outline → KidCode `rectb`; PICO-8 `rectfill` = filled → KidCode `rect`. Same for `circ`/`circfill` ↔ `circ`/`circb`.
   - **Arg-shape change**: `rectfill(x,y,x1,y1,c)` uses corners → KidCode `rect(x,y,w,h,c)` uses extent.
   - **Buttons**: PICO-8 `btn(0..5)` numeric → KidCode `btn("left"/"right"/"up"/"down"/"a"/"b")`.
   - **Renames**: `pset/pget` → `pix`; `circfill` → `circ`; etc.
   - **Not here (yet) → adapt/skip**: `map`/`mget`/`mset` (until #32 lands), `pal`/`palt`, `camera`, `peek`/`poke`, `sspr`, `fget`/`fset`.
2. **A PICO-8 → KidCode cheatsheet** (a short `docs/porting_pico8.md`): a verb-by-verb table + the 3 "gotcha" rules above, so the kid (or a parent) has the map in one place. The importer's main.py can link to it.
3. *(Stretch)* a tiny **port checklist** header comment the kid ticks off (e.g. "[ ] swapped rect/rectb  [ ] btn names  [ ] removed peek/poke").

### Acceptance
- Importing a real `.p8` produces a `main.py` whose Lua-reference block is annotated with accurate `# PORT NOTE:` lines for the verbs that cart actually uses, plus a pointer to the cheatsheet.
- The cheatsheet exists and is correct against the current v0.4 API.
- Still offline/tools-only (no runtime changes); tests cover that the right notes are emitted for sample carts.

### Notes
- Keep it honest about the lossy bits the importer already flags (audio fold, deferred `__map__`/`.p8.png`).
- This is education scaffolding, not auto-transpilation — we deliberately make the kid do the port.

Related: #13 (PICO-8 importer — the base), #6 (Python-first — *why* porting is the lesson), #11 (TIC-80 API verbs), #32 (map() — needed by map-using carts), #3 (on-device code editor — where the kid edits the port).

## Comments (2)

### nikola-j — 2026-06-26

**Implemented + on master.** Guided-port layer in `import_p8.py`: inline `# PORT NOTE:` annotations (only for the verbs a cart actually uses) + a kid-readable `docs/porting_pico8.md` cheatsheet. Turns a `.p8` import into a learn-to-port exercise. Host-tested.

_Status by the autonomous build loop — left OPEN intentionally; close only after on-device testing._

### nikola-j — 2026-06-26

✅ Verified — the guided `# PORT NOTE:` annotations + `docs/porting_pico8.md` ship with the importer, which the owner exercised ("pico import works"). Closing.
