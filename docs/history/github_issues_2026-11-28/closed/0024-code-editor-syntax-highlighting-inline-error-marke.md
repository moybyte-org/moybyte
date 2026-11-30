# #24 — Code editor: syntax highlighting + inline error markers (not just a panel)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/24

## Description

## Two code-editor UX upgrades

The on-device/host code editor (`CodeEditor` in `runtime/editors.py`, rendered in the full-screen code view in `runtime/console.py`, `menu_view == "code"`) currently renders source as flat single-color text and surfaces errors only as a separate panel. Two improvements, both in the shared console so host **and** device get them (per the v0.4 portability contract — indexed `KID64` canvas, petme128 8×8 font, `print(s, x, y, color, scale)`).

### 1. Syntax highlighting

Color the source as it's drawn: keywords, strings, numbers, comments, and maybe the cart-API builtins (`cls`/`spr`/`btn`/`print`/`col`/`cfg`/…) in distinct palette indices, instead of one flat color.

- Needs a tiny, **MicroPython-safe** tokenizer — hand-rolled char scanner, not a heavy `re`/`tokenize` dependency (keep it cheap; it runs every frame on the device). Tokenize per visible line, respect the existing horizontal scroll (`CodeEditor.left`) and the scrolloff window.
- Map token classes → `KID64` indices (e.g. keyword=blue, string=green, number=orange, comment=dark-grey, builtin=pink). Caret/selection must stay legible over the colors.
- Pure drawing change in `console.py`'s code-line render path; `CodeEditor` already exposes `lines`/`row`/`col`/`left`.

### 2. Inline errors instead of a panel

Today a bad cart shows the `#14` error **panel** (`_draw_error_panel` / `Workstation.cart_error`). For *editing*, show the error **on the offending line** like an IDE — a marked line (gutter mark / highlight / underline) plus a short message anchored to that line — rather than a full-screen panel that hides the code.

- The data is already there: `kid_carts.compile_check` (`runtime/kid_carts.py`) returns `"line N: <msg>"` from `SyntaxError.lineno`. Surface that line number to the editor so it can mark line N and show the message near it (and scroll/keep it visible).
- Keep it kid-friendly and short; the squiggle/marker is the primary cue, text is secondary.
- Runtime errors (a cart that raises in `_update`/`_draw`) can keep the panel for now, or later map the traceback's cart-line to the same inline marker. Compile/syntax errors are the main win here since they happen while editing.

### Acceptance
- Editing a cart shows colored syntax and, on a syntax error, a marker + message **on the bad line** with the code still visible (no full-screen panel for syntax errors).
- Works identically on host (`tools/simulate_desktop.py`) and on device; MicroPython-safe (no per-frame allocation storms, no unsupported stdlib).

Related: #14 (error reporting / panel), #3 (on-device code editor).

## Comments (2)

### nikola-j — 2026-06-26

**Implemented + on master.** Code editor now has syntax highlighting (MicroPython-safe tokenizer) + inline syntax-*and*-runtime error markers (red gutter/underline on the offending line, caret jumps there) instead of only a panel. Host-tested (tests/test_code_highlight.py; full suite green).

_Status by the autonomous build loop — left OPEN intentionally; close only after on-device testing._

### nikola-j — 2026-06-26

✅ **Verified.** Syntax highlighting + inline error markers in the code editor work as intended (owner: "all fine"). Closing.
