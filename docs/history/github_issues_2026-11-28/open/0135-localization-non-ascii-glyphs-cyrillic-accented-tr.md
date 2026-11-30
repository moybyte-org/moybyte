# #135 — Localization: non-ASCII glyphs (Cyrillic/accented) + translatable shell strings

- **State:** OPEN
- **Labels:** maturity:idea, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/135

## Description

# Localization: non-ASCII glyphs (Cyrillic / accented Latin) + translatable shell strings

**Status:** OPEN — idea.
**Relates to:** #62 (the native text kernel that consumes the one glyph blob), #15 (pre-literate icons-first UX — which already shrinks the translatable surface), #39 (settings-resizable system font)

## One line

petme128 is ASCII-only, so a kid who reads Serbian/Cyrillic (or French, or German) meets a console that can neither *display* their language nor let them *type their own name* into their game. Two separable layers: **glyph coverage** in the one font, and a **string table** for shell text.

## Layer 1 — glyphs (the enabler; useful even with English UI)

- `runtime/font.py` is the ONE glyph source both backends rasterize (#62) — exactly the right architecture for this: extend the blob once, host + `moy_gfx.text` both gain the glyphs.
- Approach to decide: full contiguous Unicode ranges (Latin-1 supplement + Latin Extended-A + Cyrillic ≈ 450 glyphs ≈ +3.5KB blob — likely fine) vs a build-time-selected codepage. The device kernel indexes by byte today; a UTF-8 subset needs a small codepoint→glyph-index map in the kernel (or a pragmatic 8-bit internal codepage with UTF-8 translation at the string boundary).
- Payoff before any translation: kids can WRITE their language — cart names, Writer docs, `print()` in their games.

## Layer 2 — shell strings (the actual localization)

- A tiny string table (`strings_<lang>.py`, staged/frozen like everything else; Settings → LANGUAGE row) covering the shell chrome: Settings rows, picker labels, toasts, the Help app (#128) once it exists.
- The icons-first UX (#15) means the surface is genuinely small — audit says dozens of strings, not thousands.
- **The cart API stays English** (`spr`, `rectfill` — like every programming language), and seed-cart content is out of scope v1.

## Non-goals (v1)

- No RTL, no CJK (8×8 can't), no per-cart translations, no input-method work beyond what the existing keyboards type.
