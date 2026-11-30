# #232 — Device: a .p8 that lands in a board's cart store converts to an editable .moy on first sight

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, build:device
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/232

## Description

Split from #194. The browser half of it is done: if you drop a `.p8` or `.p8.png` on the web console, it converts, runs, and opens in the editor (0d0375ff, f3602ec3, 8e5621c2).

**The decision this implements (2026-08-28, on #194):** carts convert on import, everywhere. There is no tier that runs a `.p8` directly. A cart you can play but not open is a dead end on this machine. So a `.p8` or `.p8.png` that appears in a board's cart store is converted the first time the board sees it, and from then on it is an ordinary editable `.moy`.

**What it costs on a board** (from #194's survey):
- A text `.p8` looks close to free. The converter's module-level imports are only `json`, `os` and `sys`, and the text path never touches `struct` or `zlib`.
- A `.p8.png` is the harder half. A board has no `createImageBitmap`, so it needs the PNG scanline walk plus inflate that the browser path skips.
- The one non-stdlib dependency is the sprite-sheet model (`runtime/editors_sheet.py`), and it is frozen on the boards as well.

**The constraint:** `tools/p8_import.py` (the assets) and `tools/p8_lua_port.py` (the code) are vendored from moy-spec, and `tests/test_p8_import_vendor.py` hashes them. If either one is not MicroPython-clean, the fix goes upstream and gets re-vendored. It is never a local edit or a device-side fork. `tools/p8_writer.py`, which holds the input guards and the compatibility report, is already shared between the CLI and the browser, and the device path takes it too.

**Suggested split:** text `.p8` on device first, since it is small and most of what a kid actually receives; `.p8.png` after that.
