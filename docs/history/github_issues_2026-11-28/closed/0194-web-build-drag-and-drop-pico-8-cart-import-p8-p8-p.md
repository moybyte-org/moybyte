# #194 — Web build: drag-and-drop PICO-8 cart import (.p8 / .p8.png) -> runs -> Open in editor

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, area:webview, build:host
- **Author:** nikola-j
- **Created:** 2026-08-12
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/194

## Description

# Web build: drag-and-drop PICO-8 cart import (`.p8` / `.p8.png`) → runs → Open in editor

**Status:** OPEN — spec. **Depends on #193** (an import that evaporates on refresh is worse than none).
**Relates to:** #13 + #36 (closed: the p8 compatibility and porting work this builds on), #170 (p8-parity audio, which is what makes an imported cart *sound* right), #188 (cart-declared canvas — the view hint below)

## One line

Drop a `.p8` or `.p8.png` onto the browser console and it converts, runs, and opens in the editor — no install, no CLI, no checkout.

## Why it is cheap

Almost all of it already exists:

- `tools/import_p8.py` is 938 lines importing only `json`, `os`, `sys` at module level (`struct`/`zlib` are lazy, inside the PNG path), and it already parses **both** forms — the text `.p8` and the steganographic `.p8.png` BBS cart (`_p8png_rom` / `_p8png_sections`).
- Its one non-stdlib dependency is `runtime.editors.SpriteSheet`, which the wasm build already freezes.
- The awkward half gets *easier* in a browser, not harder: no `zlib` needed. `createImageBitmap` + canvas `getImageData` hands us the pixels directly, JS reads the low bits into the ROM bytes, and we call the existing `_p8png_sections`. The PNG chunk walk in `_png_scanlines` is only needed off-browser.

So the work is plumbing (a drop target, the JS→wasm handoff, and where the result lands), not a new converter.

## Shape

- **Drop target on the page**, accepting `.p8` and `.p8.png`.
- **It runs immediately**, then offers two actions: **Open in editor** and **Save to my carts** (#193's store).
- **Default the view/zoom hint ON.** This is the one guaranteed footgun: the `view(128, 120)` hint is what makes a 128×128 p8 cart composite centered at 2× instead of letterboxing at 1×. A regeneration on 2026-08-11 dropped `--zoom` and shipped a tiny Celeste to the glass — on the web that failure fires on *every* import, so the browser path must not expose it as an option that can be forgotten.
- **Report, don't crash.** An import that silently runs wrong is the worst outcome. Produce a short compatibility summary — what the cart used, what isn't supported — and show it instead of a black screen or the crash-to-code throw. "This cart uses `X`" is a fine answer.
- **Imported carts are local and private by default.** Importing someone else's cart to play and study is fine; republishing it is not, and we already live this (`ports/celeste.moy` is gitignored on both repos over CC BY-NC-SA). Any future share/publish path (#122 family) must require a deliberate "this is mine" step rather than treating an imported cart like an authored one.

## Non-goals

- No p8 features beyond what the shim already supports; the compatibility report is how gaps surface, and each gap is its own issue.
- No server-side conversion. Entirely client-side.

## Done when

- A `.p8` and a `.p8.png` both convert and run from a drop, in a browser, with no checkout.
- The imported cart opens in the Sprites / Map / Music tabs with the cart's own assets.
- An unsupported cart produces a readable report, not a crash.
- A `pageshot.mjs` scenario covers drop → run → open in editor for both file forms.

## Comments (3)

### nikola-j — 2026-08-25

**Feasibility confirmed** while building mode-1 persistence (#193). The p8 → `.moy` converter can run client-side:

- The vendored converter (`tools/p8_import.py`, hash-pinned — **do not edit**) is pure Python, needs only `os` at import, and freezes to **~5 KB** at opt=3.
- The one gap is `.p8.png` IDAT inflate: the wasm VM ships `struct`/`io`/`binascii`/`re` but **not `zlib`**. Closable WITHOUT touching the pinned file: a ~4-line `zlib.py` shim over the built-in `deflate` — **verified inflating a real zlib blob inside the wasm VM**.
- Two traps for whoever builds it: opt=3 freezing strips the converter's assert-based PNG validation (malformed input would fail obscurely — guard it), and the cart-folder *writer* half is ours (`tools/import_p8.py`), not vendored, so it needs a wasm-side equivalent.

So this is unblocked: drag a `.p8`/`.p8.png` onto the page → convert → land in the browser store (which now persists, #193). Remaining work is the build wiring + the drop UI, not a research question.

### nikola-j — 2026-08-28

**Decision (2026-08-28): convert on import, everywhere — there is no "run a `.p8` directly" tier, and there should not be one.**

The alternative that got weighed and dropped was a p8 *runtime* tier: a `.p8.png` that plays straight off the card with no conversion step. Two things killed it.

- **Speed is no longer the argument for it.** Ports run full speed now, so "skip the conversion to go faster" buys nothing.
- **The real objection is what it does to a kid.** A cart you can play but not open is a dead end on this machine — every other cart on the launcher can be opened, changed and re-run, and one that can't is a lie about what the console is. Conversion is what makes it *ours*, so conversion is not an optional preprocessing step, it is the point.

So this issue's model — convert, run, open in the editor — is the model everywhere, and the extension is that **the device should do it too**: a `.p8` / `.p8.png` that appears in the cart store gets converted on first sight and is an ordinary editable `.moy` from then on.

**What that costs on device, from this issue's own survey:**

- Text `.p8` looks close to free: module-level imports are already only `json`/`os`/`sys`, and the text path never touches `struct`/`zlib`.
- `.p8.png` is the harder half on a board — no `createImageBitmap` to lean on, so it needs the PNG scanline walk plus inflate that the browser path gets to skip.
- The one non-stdlib dependency, `runtime.editors.SpriteSheet`, is frozen on the boards as well as in wasm.

**The constraint to respect:** `tools/p8_import.py` is vendored byte-for-byte from moy-spec and `tests/test_p8_import_vendor.py` hashes it. If it turns out not to be MicroPython-clean, **the fix is upstream and re-vendored — not a local edit and not a device-side fork.** A second converter is exactly the drift that vendoring exists to prevent.

Suggested split if this grows: text `.p8` on device first (small, and it is most of what a kid actually receives), `.p8.png` after, browser unchanged.

### nikola-j — 2026-10-03

Closing. Every "Done when" item is met in the browser:
- A dropped `.p8` or `.p8.png` converts in wasm (`tools/p8_writer.py`, `firmware/web_runner/web_p8.py`, 0d0375ff), runs under the Lua port (f3602ec3), and reaches the editor's PROJECTS (8e5621c2). Board-served pages import and export too (9e43e0bc).
- The compatibility report refuses non-carts, and imports are `safe_to_share: false`.
- `firmware/web_runner/scenarios/p8_import.json`, driven by `tests/test_web_p8_e2e.py`, covers both file forms.

The 2026-08-28 decision also named a device half: a `.p8` in a board's store converts the first time the board sees it. That half is not built.

---
_Generated by [Claude Code](https://claude.ai/code)_
