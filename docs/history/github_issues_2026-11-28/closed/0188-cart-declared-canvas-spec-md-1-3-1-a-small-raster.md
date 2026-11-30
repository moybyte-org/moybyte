# #188 — Cart-declared canvas (SPEC.md 1/3.1): a small raster is real, and the console scales it

- **State:** CLOSED
- **Labels:** area:carts, maturity:host, area:wm, area:player
- **Author:** nikola-j
- **Created:** 2026-08-10
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/188

## Description

The manifest \`"canvas"\` field was write-only round-trip metadata; the console now implements it. A cart declaring \`"canvas": "160x120"\` or \`"128x128"\` plays on a genuinely smaller game canvas — \`W\`/\`H\` report it, every verb clips to it — and the WM's existing \`viewport()\`/composite machinery integer-scales it up centered, exactly like a cart-declared \`view\`. The closed set is refused-out-of-set by name at \`Player.start\` (the unknown-\`runtime\` pattern). Landed on \`p8-native-canvas\` (off \`celeste-tdeck-fixes\`).

**The design decision, recorded** (owner call, 2026-08-10): celeste's zoomed port wants a 128x120 viewport, and the first plan was a FOURTH canvas size \`"128x120"\`. Rejected — the spec's closed set stays three sizes, the cart declares the in-set \`128x128\`, and the 8-row concession rides the **already-specified §10 \`view(128,120)\` hint**, guarded, so a host without the extension letterboxes the full square and nothing is cropped without consent. The porter states crop tolerance once (\`--zoom\`); each host picks its scaler. moy-spec's converter now emits exactly that (native 1x shim + manifest canvas + the PICO-8 system font drawn soft through \`pix()\` — 8px \`print\` glyphs are twice p8's intent on a 128px raster and celeste's memorial letters at the 4px advance).

**Mechanism**: \`Workstation.bind_run_canvas/release_run_canvas\` (per-run, released in \`release_world\` beside view/palette/audio); on shared-canvas tiers (T-Deck) the boot canvas is promoted to system canvas for the run, so \`sc is gc\` stops short-circuiting and \`wm.composite_game\` runs — via the new \`DeviceCanvas.blit_game\` (bezel bands + the P4's scratch-layer view crop + \`blit565_scale\`, the kernel the S3 build always compiled and nobody called). Backends inject \`ws.make_game_canvas\`; the wallpaper never follows a cart's private raster (stock bracket). Legacy dict-form \`canvas\` manifests (\`{"width": 320, ...}\`) normalize — a stale cart on the P4 refused the hour the gate shipped without that.

**On glass (P4, 2026-08-10)**: celeste at canvas 128x128, fullscreen play world viewport \`(192, 0, 5)\` — 5x fills all 600 rows (vs 4x letterboxed without the view hint) — **56–62fps, busy 10–13ms**, PPA composite. Host: full pytest green (2058), new \`tests/test_cart_canvas.py\` covers normalize/bind/composite/touch-mapping/refusal/crash-on-small-canvas.

**Open tails**:
- [ ] T-Deck on-glass confirm (build ready; owner flashes — trackball strap)
- [ ] Web runner factory: \`web_boot\` injects no \`make_game_canvas\`, so a canvas-declaring cart currently REFUSES on the wasm runner (regenerated celeste included) — wire \`ViewCanvas(rec, w, h)\` + verify the #175 command-only view bracket, pageshot it
- [ ] T-Deck web-view Tee doesn't wrap a per-run small canvas (mirror degrades during such runs)
- [ ] Windowed desk: the player window default size is computed from the boot canvas, so a small-canvas dev window sits at 320x240 proportions (cosmetic)
- [ ] The indexed-SRAM canvas re-opens at quarter size (16KB) — the #66/#77 lever the 77KB census killed

## Comments (3)

### nikola-j — 2026-08-10

**T-Deck on-glass (owner, 2026-08-10, firmware from `p8-native-canvas`):** the native-canvas celeste runs correctly — 256x240 filling the height, p8 soft font, audio seam still 1.0001. Gameplay **22–26fps no-skip** (was 19–23 at the old baked-1x letterbox). The draw diet landed but ~half of it was eaten by the new composite: `CHROMEBRK cmp=7–8ms` for the crop + 2x `blit565_scale` into the PSRAM framebuffer.

Owner verdict on frameskip: **worse for celeste now** (30-cap + paint-every-2nd = 15fps motion vs 22–26 without) — keep OFF for this cart.

Ranked next lever: **fold the scale into the flush bounce** — the flush already walks the framebuffer PSRAM→SRAM in bands; scaling during that pass reads the 30KB cart canvas instead of writing a 245KB scaled intermediate, making the composite ~free (≈ +7–8ms back → high-20s fps). Smaller: skip the scratch-layer crop when the negative-offset clamp suffices (the celeste geometry) — saves one 30KB copy per frame.

### nikola-j — 2026-09-20

## The web-runner tail is done (2026-09-20)

`firmware/web_runner/web_boot.py:304` injects `ws.make_game_canvas` (a `web_canvas.WebSystemCanvas`), so a canvas-declaring cart no longer refuses on the wasm runner. Ticking that box in the open-tails list; the remaining tails are unverified this pass and stand as written.

### nikola-j — 2026-10-03

Closing. A cart-declared canvas is real, and the console scales it:
- `Workstation.bind_run_canvas` / `release_run_canvas` (`runtime/console.py`), the Player refusing sizes outside the closed set (`runtime/player.py`), `make_game_canvas` in `runtime/host_app.py`, and the web runner's injection (`firmware/web_runner/web_boot.py`).
- `tests/test_cart_canvas.py` covers normalize, the closed set, bind / composite, touch mapping, refusal, crash, and cache reuse.
- The P4 and T-Deck on-glass numbers are in the comments above.

Left as cosmetic: the windowed desk's dev-window default size still comes from `ws.canvas` (`_win_size` in `runtime/wm_windowed.py`). A quarter-size indexed canvas is a perf lever, so it belongs to #66 / #77.

---
_Generated by [Claude Code](https://claude.ai/code)_
