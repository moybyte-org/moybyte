#!/usr/bin/env python3
"""Port a PICO-8 `.p8` cart to a `"runtime": "lua"` `.moy` cartridge.

`p8_import.py` beside this file converts the ASSETS. Because a moy cart is Lua
(SPEC.md 4), a PICO-8 cart's own code can very nearly RUN too, so this tool
emits a complete Lua cart as a LIST of scripts (SPEC.md 4's `sources`) --

  p8.lua   =  [__gff__ flag table]  fget/map-layer masks (import_p8 defers gff)
            + [full 128x64 map]     __map__ rows 0-31 PLUS the rows 32-63 that
                                    PICO-8 stores in the BOTTOM half of __gfx__
                                    (low-nibble-first bytes -- the shared-RAM
                                    quirk), normalized to big-endian hex here
            + [PICO-8 compat shim]  the p8 API written over the moy cart API

  main.lua =  [localized p8 API]    `local spr = spr` for the names the cart
                                    does not redefine, so the game code binds
                                    them as upvalues rather than _ENV hashes
            + [the cart's own Lua]  mechanically converted p8-Lua -> Lua 5.4
                                    (`!=` -> `~=`, `x += e` -> `x = x + (e)`,
                                    one-line `if (c) s` -> `if c then s end`,
                                    `_init/_update/_draw` renamed to `p8_*` so
                                    the shim can give them PICO-8's button
                                    semantics; the host paces them, SPEC.md 5)

and, when the cart has PICO-8 TABS, one more file per tab after main.lua --
tab 0 IS main.lua, and the rest take the name the author titled them with
(`--board` -> `board.lua`) or the number PICO-8 shows. `tab_files` below owns
that decision, including the three shapes where the tabs have to stay in one
file; the comment above it is the whole argument.

THE SPLIT IS FOR THE PERSON WHO OPENS THE CART. main.lua is now the cart and
nothing else: its line 1 is the author's line 1, a crash names a line they can
find, and an editor that opens `main` shows a game rather than 1,300 lines of
generated stdlib they must scroll past and must not edit. The data tables sit
WITH the shim because the shim captures them as upvalues when its chunk loads,
and the localization block sits WITH the game because its `local`s must be in
the same chunk as the code that reads them -- each file is its own chunk
(SPEC.md 4), so nothing else would work. That same rule is why the tabs can be
files at all, and why they sometimes cannot.

plus sprites.moygfx / sounds.json via import_p8's converters and a lua-runtime
manifest that declares `"canvas": "128x128"` (SPEC.md 1/3.1) -- the cart draws
REAL p8 pixels 1:1 on its own raster and the HOST owns all scaling (the old
draw-2x-yourself shim is gone; a native-res cart fills a quarter of the pixels).
Text is the PICO-8 system font itself (3x5, 4px advance -- Lexaloffle, CC0),
drawn by the shim through pix(), because SPEC.md 6's 8px `print` glyphs are
twice the size p8 meant on a 128px raster. p8 `sin`/`cos` turn-and-flip
semantics, table verbs (`add/del/foreach/all/count`), and flag-masked `map()`
are implemented in the shim over the ordinary cart verbs, so the port exercises
the whole Lua bridge.

Usage:
    python3 p8_lua_port.py cart.p8 out_dir [--title "Name"]

The emitted cart is only as faithful as doubles-instead-of-16.16-fixed-point
allows (fine for most carts; Celeste Classic community ports do the same).
LICENSING NOTE: PICO-8 BBS carts default to CC BY-NC-SA 4.0 -- ported carts are
dev/test material unless the license says otherwise; keep them out of
system_carts/ and ship an attribution note next to the cart.

THIS FILE RUNS ON MICROPYTHON, and that is a CONSTRAINT rather than an
observation: a console can port a dropped cart in the browser (or on a board) by
running THIS code inside its own VM, which is the only arrangement in which the
desktop and the console cannot disagree about what a `.p8` becomes. So: no
`os.path`, no `os.makedirs`, no f-strings, no `json` `indent=`, no `str.isalnum`,
and NOTHING in `re` beyond MicroPython's subset -- no lookarounds, no `(?:...)`,
no inline `(?m)` flags, which its engine rejects at COMPILE time with "regex too
complex". `port_sections()` exists for the same reason: a caller that was handed
the bytes should not have to find them on a filesystem again.
"""

import json
import re
import os
import sys

from p8_import import (  # the asset converters, vendored beside this file
    read_p8, _title_from, gfx_to_kgfx, icon_tile, sfx_music_to_sounds,
    music_start_map, label_cover, P8_COLOURS)


# --------------------------------------------------------------------------
# p8-Lua -> Lua 5.4: ONE LEXER, then transforms over its tokens
# --------------------------------------------------------------------------
# Every bug this porter has had was a boundary question -- is this character
# inside a string, a comment, a long string; where does this number end; where
# does this statement start. Five separate hand-written scanners each answered
# those independently, and they drifted: `+=` was expanded inside a cart's
# binary data blob, a `--[[ ]]` comment body was parsed as code, `0or` was read
# as one number, `n[o]phase` as one lvalue. Each fix taught one scanner
# something the others still did not know.
#
# So the line is LEXED once, and the transforms below work on tokens. They
# cannot re-ask the question differently, because they cannot see characters.
#
# MicroPython runs this file (the browser imports carts): no f-strings, no
# regex on the hot path, no str.isalnum, and one line's tokens at a time.

_LIFECYCLE = ("_init", "_update", "_update60", "_draw")
# Words that CLOSE a block, so a `?`'s arguments stop before them.
_BLOCK_ENDS = ("end", "else", "elseif", "until")

_GLYPH_BTN = {
    "\x8b": "0", "\x91": "1", "\x94": "2",
    "\x83": "3", "\x8e": "4", "\x97": "5",
    "\u2b05": "0", "\u27a1": "1", "\u2b06": "2",
    "\u2b07": "3", "\U0001f17e": "4", "\u274e": "5",
}
_VARIATION = "\ufe0f"

# The P8SCII code each button spelling stands for, so a `.p8.png` byte and a
# text `.p8`'s emoji land on the same generated name.
_GLYPH_CODE = {
    "\x8b": 0x8b, "\x91": 0x91, "\x94": 0x94,
    "\x83": 0x83, "\x8e": 0x8e, "\x97": 0x97,
    "\u2b05": 0x8b, "\u27a1": 0x91, "\u2b06": 0x94,
    "\u2b07": 0x83, "\U0001f17e": 0x8e, "\u274e": 0x97,
}

# The same glyphs INSIDE a string, where a cart is not asking for a button
# number but printing an icon: `"press <x> to start"`, `"<left><up><right>
# <down>"`. The console's font is petme128, ASCII 0x20..0x7f and nothing else,
# so every one of these drew as blank -- the cart's own control legend, gone.
#
# The two BUTTON glyphs deliberately become "A" and "B" rather than any
# attempt at PICO-8's own badges: this console's buttons ARE named A and B
# (the shim maps p8 button 4 to `a` and 5 to `b`), so an O/X icon here would
# be a faithful copy of the wrong instruction. The arrows are the d-pad and
# read as one on any font.
_GLYPH_TEXT = {
    "\x8b": "<", "\x91": ">", "\x94": "^", "\x83": "v",
    "\x8e": "A", "\x97": "B",
    "\u2b05": "<", "\u27a1": ">", "\u2b06": "^", "\u2b07": "v",
    "\U0001f17e": "A", "\u274e": "B",
}

# The PICTURE glyphs, 128..153, drawn rather than transliterated -- P8SCII's
# double-wide set, 7x5 on an 8px advance, beside the shim's 3x5 ASCII on 4px.
# These are OUR bitmaps, not PICO-8's font: the shapes are generic (a heart, a
# star, a block) and the font itself is Lexaloffle's, so it is not ours to
# ship. The six BUTTONS are deliberately absent -- they become "A"/"B" and the
# arrows above, because this console's buttons ARE named A and B and a
# pixel-perfect (x) badge would be a faithful copy of the wrong instruction.
_P8_WIDE_ART = {
    0x80: ("#######", "#######", "#######", "#######", "#######"),  # block
    0x81: ("#.#.#.#", ".#.#.#.", "#.#.#.#", ".#.#.#.", "#.#.#.#"),  # checker
    0x82: ("#.....#", "###.###", "#######", "#.#.#.#", ".#####."),  # cat
    0x84: ("#...#..", "..#...#", "#...#..", "..#...#", "#...#.."),  # shade
    0x85: ("...#...", "#..#..#", ".#####.", "#..#..#", "...#..."),  # burst
    0x86: ("..###..", ".#####.", "#######", ".#####.", "..###.."),  # dot
    0x87: (".##.##.", "#######", "#######", ".#####.", "...#..."),  # heart
    0x88: ("..###..", ".#...#.", "#..#..#", ".#...#.", "..###.."),  # sun
    0x89: ("..###..", "..###..", "#######", "...#...", "..#.#.."),  # person
    0x8A: ("...#...", ".#####.", "#######", "#.....#", "#.###.#"),  # house
    0x8C: (".#####.", "#.....#", "#.#.#.#", "#.###.#", ".#####."),  # face
    0x8D: ("...####", "...#..#", "...#...", ".###...", ".###..."),  # note
    0x8F: ("...#...", "..###..", ".#####.", "..###..", "...#..."),  # diamond
    0x90: (".......", ".......", ".......", ".......", "#..#..#"),  # ellipsis
    0x92: ("...#...", "..###..", "#######", ".#####.", ".##.##."),  # star
    0x93: ("#######", ".#####.", "...#...", ".#####.", "#######"),  # hourglass
    0x95: (".......", ".#####.", "#.....#", ".......", "......."),  # arc
    0x96: ("...#...", "..#.#..", ".#...#.", "#.....#", "......."),  # chevron
    0x98: ("#######", ".......", "#######", ".......", "#######"),  # h-lines
    0x99: ("#.#.#.#", "#.#.#.#", "#.#.#.#", "#.#.#.#", "#.#.#.#"),  # v-lines
}


def _wide_glyph_hex():
    """The art above as 5 bytes per code, bit c = column c (bit 0 leftmost) --
    the same bit order the 3x5 set uses. Codes with no art pack as zero so the
    table indexes straight off the byte."""
    out = []
    for code in range(0x80, 0x9A):
        rows = _P8_WIDE_ART.get(code)
        for r in range(5):
            v = 0
            if rows:
                for c in range(7):
                    if rows[r][c] == "#":
                        v |= 1 << c
            out.append("%02x" % v)
    return "".join(out)

T_WS = 0
T_NAME = 1
T_NUM = 2
T_STR = 3
T_LONG = 4
T_COMMENT = 5
T_OP = 6

_KIND_NAME = {0: "ws", 1: "name", 2: "num", 3: "str", 4: "long",
              5: "comment", 6: "op"}

_LUA_ESCAPES = "abfnrtvxzu\\'\"\n"
# p8's OWN string escapes, and the P8SCII control byte each stands for
# (Appendix A). Lua knows none of these spellings -- `"\^c1"` is an invalid
# escape and the cart refuses to load -- and escaping the BACKSLASH instead
# makes the cart PRINT the command rather than obey it, which is how `\^c`
# (clear the screen) and `\#` (solid background) came out as text. The other
# eight are Lua escapes already and carry the same byte: \a is 7, \b 8, \t 9,
# \n 10, \v 11, \f 12, \r 13, \0 0.
#
# THREE DIGITS, always: Lua reads up to three after a backslash, so `"\6"`
# followed by the character `1` is byte 61, not byte 6 then "1" -- and `\^1`
# (skip a frame) is exactly that string.
_P8_ESCAPES = {"*": "\\001", "#": "\\002", "-": "\\003",
               "|": "\\004", "+": "\\005", "^": "\\006"}



def _isword(ch):
    return ch.isalpha() or ch.isdigit()


def _ident(ch):
    return ch == "_" or _isword(ch)


def _p8_ident(ch):
    """p8's lexer reads a high byte as a LETTER, so a glyph joins a name.

    That is how `loop` writes `p1<right>` and how `hwd elite dock` writes
    `<x>_down` -- one identifier each, which a lexer that stops at 0x7f
    splits into two and hands Lua as two names with a space between them.
    """
    return ch != _VARIATION and (_ident(ch) or ch > "\x7f")


def _glyph_token(ch):
    """A P8SCII character standing ALONE: the value it means.

    Codepoint-keyed, so a `.p8.png` byte and a text `.p8`'s emoji spelling
    land on the same generated name.
    """
    if ch in _GLYPH_CODE:
        return (T_NAME, "_p8g%d" % _GLYPH_CODE[ch])
    cp = ord(ch)
    return (T_NAME, "_p8g%d" % cp) if cp <= 0xff else (T_NUM, str(cp))


def _glyph_in_name(ch):
    """The same character INSIDE an identifier -- a name, never a number.

    The shim predefines `_p8gNNN` at module scope, so the spelling is shared
    with the standalone form and a cart that uses a glyph both ways keeps one
    name for it.
    """
    return "_p8g%d" % _GLYPH_CODE.get(ch, ord(ch))


# The name the rest of this file has always used for it.
_ident_char = _ident


def _long_open(s, i):
    """Level of a long bracket opening at `i` (`[[` is 0, `[=[` is 1), else -1."""
    if i >= len(s) or s[i] != "[":
        return -1
    j = i + 1
    while j < len(s) and s[j] == "=":
        j += 1
    if j < len(s) and s[j] == "[":
        return j - i - 1
    return -1


def _read_number(s, i):
    """One p8 numeric literal at `i` -> (end, Lua spelling).

    p8 ends a number at the first char that cannot continue one, so `0or 1` is
    three tokens; Lua reads on and calls `0o` malformed. And `0b1010.1` is a
    binary literal with a binary FRACTION, which Lua cannot spell at all.
    """
    n = len(s)
    j = i
    if s[j] == "0" and j + 1 < n and s[j + 1] in "bB":
        j += 2
        st = j
        while j < n and s[j] in "01":
            j += 1
        whole = s[st:j]
        frac = ""
        if j < n and s[j] == "." and j + 1 < n and s[j + 1] in "01":
            j += 1
            st = j
            while j < n and s[j] in "01":
                j += 1
            frac = s[st:j]
        if not whole and not frac:
            return i + 1, s[i]
        val = int(whole or "0", 2)
        if frac:
            return j, str(val + int(frac, 2) / float(1 << len(frac)))
        return j, str(val)
    if s[j] == "0" and j + 1 < n and s[j + 1] in "xX":
        j += 2
        while j < n and s[j] in "0123456789abcdefABCDEF.":
            j += 1
        if j < n and s[j] in "pP":
            k = j + 1
            if k < n and s[k] in "+-":
                k += 1
            if k < n and s[k].isdigit():
                while k < n and s[k].isdigit():
                    k += 1
                j = k
        return j, _hex_literal(s[i:j])
    while j < n and s[j].isdigit():
        j += 1
    if j < n and s[j] == ".":
        j += 1
        while j < n and s[j].isdigit():
            j += 1
    # NO EXPONENT FORM. Lua reads `12e4` as a number and p8 does not -- its
    # numbers are 16.16 fixed point, where an exponent has nowhere to go. A
    # minified cart leans on that: `... or 12e4({n,e,o,t},d)` is the number 12
    # and then a CALL to a function named e4, and reading it as 1.2e5 swallowed
    # the call and left the line unterminated.
    return j, s[i:j]


def _hex_literal(text):
    """A p8 hex literal as the Lua spelling of the NUMBER it names.

    p8 reads `0xIIII.FFFF` as a 32-bit 16.16 bit pattern, sign and all:
    `0xffff` is -1, `0x8000` is -32768, `0xffff.fffe` is -2/65536 and
    `0x0.0001` is 1/65536. Lua reads the same text as 65535, 32768, a float
    that a 24-bit mantissa rounds to 65536, and 0.0000152587890625 -- close
    enough to print, wrong for every mask a cart builds from them. So the
    pattern is spelled as the exact number: an integer where there is no
    fraction, `(N/65536)` where there is -- exact on float32 whenever the
    pattern has 24 significant bits or fewer, which fraction-packed flags and
    masks do (dank tomb, dungeons & diagrams). Small non-negative integers
    keep their text: they are what addresses and colours are written in."""
    body = text[2:]
    if "p" in body.lower() or not body:
        return text
    whole, _, frac = body.partition(".")
    try:
        w = int(whole or "0", 16)
        f = int((frac + "0000")[:4], 16) if frac else 0
    except ValueError:
        return text
    if not frac and 0 <= w < 0x8000:
        return text
    fixed = ((w << 16) | f) & 0xFFFFFFFF
    if fixed >= 0x80000000:
        fixed -= 0x100000000
    if f == 0:
        return "(%d)" % (fixed >> 16)
    return "(%d/65536)" % fixed


def expand_idiv(toks):
    """`a \\ b` -> `flr(a / b)`.

    _OP_MAP already spells p8's integer division as Lua's `//`, and the two
    floor alike -- but Lua's `//` on a float is a FLOAT: `24 // 8` is 3 and
    `24.0 // 8` is 3.0, which concatenates as "3.0" where p8 prints "3".
    mossmoss keys its wall registry by `celx..":"..cely`, built once from
    integer loops and looked up from `x // 8` -- and no wall ever matched, so
    no moss ever grew. `flr` returns an integer whenever the value has one.
    p8 has no `//` of its own, so every one here came from a `\\`.

    PRECEDENCE, and it is the same argument the bit operators lost once: `\\`
    is a MULTIPLICATIVE operator in p8, left-associative beside `*`, `/` and
    `%` -- not something that takes the primary on either side of it. Taking
    primaries read `a*b\\c` as `a*(b\\c)` and `v\\26^i` as `(v\\26)^i`, and
    that second one is `crimson_night`'s base-26 unpacker, which decoded its
    strings to something else and never said so. So the operands come off the
    same walk the bit operators use: to the LEFT, everything of multiplicative
    precedence or tighter (`prec - 1`, because left-associative), and to the
    RIGHT only what binds tighter than multiplication -- a unary prefix and
    `^`. `#snd\\4` is `(#snd)\\4` by the same walk (poom), where wrapping the
    primary alone had left `#flr(snd/4)`: a string divided by a number.
    """
    guard = 0
    while guard < 200:
        guard += 1
        done = True
        for i in range(len(toks)):
            if toks[i][0] != T_OP or toks[i][1] != "//":
                continue
            lo = _bit_operand_start(toks, i, _PREC["//"] - 1)
            hi = _bit_operand_end(toks, i + 1, _PREC["//"])
            if lo < 0 or hi < 0:
                continue
            le = _skip_ws_back(toks, i)
            rs = _skip_ws(toks, i + 1)
            toks = (toks[:lo] + [(T_NAME, "flr"), (T_OP, "(")] + toks[lo:le]
                    + [(T_OP, "/")] + toks[rs:hi] + [(T_OP, ")")] + toks[hi:])
            done = False
            break
        if done:
            return toks
    return toks


def _long_to_quoted(text):
    """A single-line `[[...]]` holding P8SCII bytes, respelled as a quoted
    string with escapes -- or None to leave it alone.

    A long string takes no escapes, so its bytes go to the file as themselves;
    main.lua is written UTF-8, so byte 0x9d becomes two bytes and every index
    into the string shifts. `picooffroad` keeps its car mesh in one of these
    and unpacks it with ord(), which then read the wrong bytes and did
    arithmetic on nil. Quoted-with-escapes carries the exact bytes.
    """
    body = text
    lvl = 0
    while body[1 + lvl:2 + lvl] == "=":
        lvl += 1
    open_len = 2 + lvl
    close = "]" + "=" * lvl + "]"
    if not body.endswith(close):
        return None                      # unterminated: spans lines, leave it
    inner = body[open_len:-len(close)]
    if "\n" in inner or not any(c > "\x7f" for c in inner):
        return None
    out = ['"']
    for ch in inner:
        cp = ord(ch)
        if cp > 255:
            return None                  # not a P8SCII byte; do not guess
        if cp > 126 or cp < 32:
            out.append("\\%03d" % cp)
        elif ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _fix_string(text):
    """A p8 string literal, spelled so Lua both PARSES and RECEIVES it.

    Two different failures. `"\\^i"` is P8SCII and Lua calls it an invalid
    escape, refusing to load the cart. And a raw P8SCII byte survives parsing
    but not the FILE: main.lua is written UTF-8, so 0x87 becomes two bytes and
    the shim's print(), which reads bytes, looks up 0xC2.
    """
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in _P8_ESCAPES:
                out.append(_P8_ESCAPES[nxt])
                i += 2
                continue
            if nxt not in _LUA_ESCAPES and not nxt.isdigit():
                out.append("\\")
            out.append(ch)
            out.append(nxt)
            i += 2
            continue
        if ch in _GLYPH_TEXT:
            out.append(_GLYPH_TEXT[ch])
            i += 1
            if i < n and text[i] == _VARIATION:
                i += 1
            continue
        if ch > "\x7f":
            cp = ord(ch)
            out.append("\\%03d" % cp if cp < 256 else "?")
            i += 1
            if i < n and text[i] == _VARIATION:
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


# Multi-char operators, longest first: the scan takes the first that matches, so
# `>>>` must be tried before `>>`, and `//` before `/`.
_OPS = (
    # 4 chars, then 3, then 2 -- the scan takes the FIRST match, so a longer
    # operator that starts with a shorter one has to come first or it is never
    # seen. `>>>` before `>>`, `<<>` before `<<`, `..=` before `..`.
    ">>>=", "<<>=", ">><=",
    "...", ">>>", "<<>", ">><", "..=", "//=", ">>=", "<<=", "^^=",
    "^^", "==", "~=", "!=", "<=", ">=", "..", "::", "<<", ">>", "//",
    "+=", "-=", "*=", "/=", "\\=", "%=", "^=", "&=", "|=",
)
# p8 spellings of operators Lua spells differently. Only these: Lua 5.4 has NO
# compound assignment at all, so every `op=` is expanded by a transform rather
# than renamed here, and inventing a Lua spelling for one would be a lie the
# expander then has to undo. `\\=` and `>>>=` normalise only their operator half.
# `>>>` is NOT normalised here, though Lua's `>>` is what it becomes: the bit
# operator rewrite gives it its own machine verb (__p8_lshr), and expand_bitops
# spells any that survives it back to `>>`.
_OP_MAP = {"!=": "~=", "^^": "~", "\\": "//",
           "\\=": "//=", ">>>=": ">>="}

# `op=` -> the operator to build `x = x <op> (rhs)` with. The keys are what the
# lexer emits, so they are already normalised.
_COMPOUND = {"+=": "+", "-=": "-", "*=": "*", "/=": "/", "%=": "%",
             "^=": "^", "..=": "..", "//=": "//", "&=": "&", "|=": "|",
             "<<=": "<<", ">>=": ">>", "^^=": "~"}


def lex_line(line, state=None):
    """One source line -> ([(kind, text)], carry state).

    `state` carries an unterminated long string or `--[[ ]]` comment across
    lines, which the old per-line comment split could not do: it ended the
    comment at the newline and handed the prose inside it to the parser.
    """
    toks = []
    i = 0
    n = len(line)

    if state is not None:
        kind, level = state
        close = "]" + "=" * level + "]"
        k = line.find(close)
        if k < 0:
            toks.append((T_LONG if kind == "string" else T_COMMENT, line))
            return toks, state
        toks.append((T_LONG if kind == "string" else T_COMMENT,
                     line[:k + len(close)]))
        i = k + len(close)
        state = None

    while i < n:
        ch = line[i]

        if ch in " \t":
            j = i
            while j < n and line[j] in " \t":
                j += 1
            toks.append((T_WS, line[i:j]))
            i = j
            continue

        if ch == "-" and line[i + 1:i + 2] == "-":
            lv = _long_open(line, i + 2)
            if lv >= 0:
                close = "]" + "=" * lv + "]"
                k = line.find(close, i + 2 + lv + 2)
                if k < 0:
                    toks.append((T_COMMENT, line[i:]))
                    return toks, ("comment", lv)
                toks.append((T_COMMENT, line[i:k + len(close)]))
                i = k + len(close)
                continue
            toks.append((T_COMMENT, line[i:]))
            return toks, None

        if ch == "/" and line[i + 1:i + 2] == "/":
            # p8 takes `//` as a line comment as well as `--`, and has no `//`
            # OPERATOR to confuse it with -- integer divide there is `\`. Lua
            # 5.4 has the operator and not the comment, so every one of these
            # parsed as a division: `x=1 // trailing` came out as
            # `x=flr(1/trailing)`, which is a cart silently computing rubbish
            # rather than a cart that fails to load.
            toks.append((T_COMMENT, "--" + line[i + 2:]))
            return toks, None

        lv = _long_open(line, i)
        if lv >= 0:
            close = "]" + "=" * lv + "]"
            k = line.find(close, i + lv + 2)
            if k < 0:
                toks.append((T_LONG, line[i:]))
                return toks, ("string", lv)
            raw = line[i:k + len(close)]
            quoted = _long_to_quoted(raw)
            toks.append((T_STR, quoted) if quoted else (T_LONG, raw))
            i = k + len(close)
            continue

        if ch in "'\"":
            q = ch
            j = i + 1
            closed = False
            while j < n:
                c = line[j]
                if c == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c == q:
                    closed = True
                    j += 1
                    break
                j += 1
            body = line[i + 1:(j - 1) if closed else j]
            toks.append((T_STR, q + _fix_string(body) + (q if closed else "")))
            i = j
            continue

        if _p8_ident(ch) and not ch.isdigit():
            # ONE scan for names and P8SCII glyphs, because p8 does not
            # separate them: a high byte is a letter there, so `p1<right>` is
            # a single identifier and `<x>_down` is another.
            j, parts, letters = i, [], 0
            while j < n:
                c = line[j]
                if c == _VARIATION:          # trails a glyph; not in the name
                    j += 1
                    continue
                if not _p8_ident(c):
                    break
                if c > "\x7f":
                    parts.append(_glyph_in_name(c))
                else:
                    parts.append(c)
                    letters += 1
                j += 1
            # A glyph ALONE is not a name but a VALUE -- the character's own
            # code, which `fillp(<shade>)` wants and `btn(<right>)` reads as a
            # button number. Emitting the number directly was the first
            # attempt and it was half right: carts also use single glyphs as
            # variable names to save bytes -- `squiddy`, a 1k-jam cart,
            # assigns to three of them, and `1 = 0` is not Lua. So a lone
            # glyph becomes the NAME the shim predefines to that value, which
            # reads correctly in both positions.
            if letters == 0 and len(parts) == 1:
                toks.append(_glyph_token(line[i]))
            else:
                toks.append((T_NAME, "".join(parts)))
            i = j
            continue

        if ch.isdigit() or (ch == "." and line[i + 1:i + 2].isdigit()):
            j, text = _read_number(line, i)
            toks.append((T_NUM, text))
            i = j
            continue

        for op in _OPS:
            if line.startswith(op, i):
                toks.append((T_OP, _OP_MAP.get(op, op)))
                i += len(op)
                break
        else:
            toks.append((T_OP, _OP_MAP.get(ch, ch)))
            i += 1

    return toks, state


def _needs_space(a, b):
    """Would writing these two tokens adjacent re-lex as something else?

    This is the other half of the lexer's job and it is easy to forget: the
    scan SPLIT `0or` into a number and a word correctly, and joining them back
    with no gap produced `0or` again -- the exact input Lua calls a malformed
    number. A token stream is only worth anything if it can be written back
    out as the same tokens.
    """
    ka, ta = a
    kb, tb = b
    if ka in (T_NAME, T_NUM) and kb in (T_NAME, T_NUM):
        return True
    if ka == T_NUM and kb == T_OP and tb[0] in "._":
        return True
    if ka == T_OP and kb == T_OP:
        joined = ta[-1] + tb[0]
        if joined == "--" or joined == "[[" or joined == "]]":
            return True     # a comment, or a long bracket, out of thin air
        for op in _OPS:
            if op.startswith(joined):
                return True
    return False


def render(toks):
    out = []
    prev = None
    for t in toks:
        if prev is not None and prev[0] != T_WS and t[0] != T_WS \
                and _needs_space(prev, t):
            out.append(" ")
        out.append(t[1])
        prev = t
    return "".join(out)


_LIFECYCLE = ("_init", "_update", "_update60", "_draw")

# A term is complete after one of these; what follows can only continue the
# expression through an operator.
_TERM_KINDS = (T_NAME, T_NUM, T_STR, T_LONG)
_CONTINUES = ("and", "or", "not")
# Words that can only START a statement -- so an expression before one is over.
_STOPS = ("return", "end", "else", "elseif", "then", "do", "until", "local",
          "if", "while", "for", "function", "repeat", "break", "goto", "in")


def _skip_ws_back(toks, i):
    while i > 0 and toks[i - 1][0] in (T_WS, T_COMMENT):
        i -= 1
    return i


def _skip_ws(toks, i):
    while i < len(toks) and toks[i][0] in (T_WS, T_COMMENT):
        i += 1
    return i


def _is(tok, text):
    return tok[1] == text


def lvalue_start(toks, opi):
    """Index where the lvalue ending just before `opi` begins, or -1.

    An lvalue is a NAME plus any run of `.name`, `:name` and `[expr]`, and the
    walk has to respect that SHAPE. p8 packs statements onto one line with no
    separator, so `local _ENV=n[o] phase+=speed` arrives as `n[o]phase+=speed`
    -- a character walk ate `n[o]phase` as one lvalue and assigned to a name
    that does not exist.
    """
    i = _skip_ws_back(toks, opi)
    end = i
    while i > 0:
        prev = toks[i - 1]
        if prev[0] == T_OP and prev[1] == "]":
            depth = 0
            k = i
            while k > 0:
                t = toks[k - 1]
                if t[0] == T_OP and t[1] == "]":
                    depth += 1
                elif t[0] == T_OP and t[1] == "[":
                    depth -= 1
                    if depth == 0:
                        break
                k -= 1
            if depth != 0:
                return -1
            i = k - 1
            continue
        if prev[0] == T_NAME:
            k = i - 1
            j = _skip_ws_back(toks, k)
            if j > 0 and toks[j - 1][0] == T_OP and toks[j - 1][1] in (".", ":"):
                i = j - 1
                continue
            return k
        break
    # a postfix with no name in front of it is not an lvalue
    if i < end and toks[i][0] == T_OP and toks[i][1] == "[":
        return -1
    return i if i < end else -1


def rhs_end(toks, start):
    """Index one past the end of the expression beginning at `start`.

    p8 lets statements share a line with no separator, so `dx/=l dy/=l` is two
    of them. After a complete TERM an expression can only go on via an
    OPERATOR (symbolic, or and/or/not); a name, number, string or `{` there is
    the next statement. `;` is one of those OPERATORS to the lexer and is a
    separator here, so it stops the scan: `if (dir>0)x+=aabb.w;` otherwise
    wraps the semicolon in the parentheses it builds (`jet pig adventure`).
    """
    depth = 0
    term = False
    callable_term = False       # can a string or table literal follow as ARGS?
    i = start
    n = len(toks)
    while i < n:
        kind, text = toks[i]
        if kind in (T_WS, T_COMMENT):
            i += 1
            continue
        if kind == T_OP:
            if text == ";" and depth == 0:
                return i              # a statement separator ends the RHS
            if text in "([{":
                # `f"s"` and `f{...}` are CALLS in Lua, so a literal after a
                # callable term continues the expression. After a NUMBER it
                # cannot, and that is the case this rule exists for
                # (`x+=1 y+=2` is two statements).
                if depth == 0 and term and text == "{" and not callable_term:
                    return i
                depth += 1
            elif text in ")]}":
                if depth == 0:
                    return i          # closes something we are inside
                depth -= 1
                if depth == 0:
                    term = True
                    callable_term = True
            else:
                term = False          # an operator: the expression goes on
                callable_term = False
            i += 1
            continue
        if depth > 0:
            i += 1
            continue
        if kind == T_NAME:
            if text in _STOPS:
                return i
            if term and text not in _CONTINUES:
                return i
            term = text not in _CONTINUES
            callable_term = term
            i += 1
            continue
        # number / string / long string
        if term and not (callable_term and kind in (T_STR, T_LONG)):
            return i
        term = True
        callable_term = kind in (T_STR, T_LONG)
        i += 1
    return n


def expand_compound(toks):
    """`X op= RHS` -> `X = X op (RHS)`, as many times as a line holds.

    NOT a fixed budget: a minified cart puts its whole draw loop on one line,
    and an eight-per-line cap left the ninth `-=` unexpanded as a syntax error
    700 columns from its cause.
    """
    guard = 0
    while guard < len(toks) + 4:
        guard += 1
        at = -1
        for i in range(len(toks)):
            if toks[i][0] == T_OP and toks[i][1] in _COMPOUND:
                at = i
                break
        if at < 0:
            return toks
        lo = lvalue_start(toks, at)
        if lo < 0:
            # not an assignment we can rewrite; leave the line alone rather
            # than emit something that parses as nonsense
            return toks
        op = _COMPOUND[toks[at][1]]
        end = rhs_end(toks, at + 1)
        lhs = toks[lo:_skip_ws_back(toks, at)]
        rhs = toks[at + 1:end]
        while rhs and rhs[0][0] == T_WS:
            rhs = rhs[1:]
        # A trailing COMMENT belongs after the closing paren, not inside it:
        # `x += d[i] -- why` wrapped the comment in the parens, so the `)`
        # itself was commented out and the paren never closed.
        trail = []
        while rhs and rhs[-1][0] in (T_WS, T_COMMENT):
            trail.insert(0, rhs.pop())
        trail = [t for t in trail if t[0] == T_COMMENT]
        new = (toks[:lo] + lhs + [(T_WS, " "), (T_OP, "="), (T_WS, " ")] + lhs
               + [(T_WS, " "), (T_OP, op), (T_WS, " "), (T_OP, "(")]
               + rhs + [(T_OP, ")")])
        if end < len(toks):
            new = new + [(T_WS, " ")] + toks[end:]
        new = new + trail
        toks = new
    return toks


# p8's memory sigils: `@a` is peek(a), `%a` is peek2(a), `$a` is peek4(a).
_SIGIL = {"@": "peek", "%": "peek2", "$": "peek4"}
# Words that cannot END an expression, so what follows them is in prefix
# position. Everything else that is a name -- including nil/true/false -- is.
_NOT_TERM = _STOPS + _CONTINUES
_TERM_ENDERS = (")", "]", "}")


def _primary_end(toks, i):
    """End of the PRIMARY expression at `i`, or -1.

    A sigil binds tighter than arithmetic -- `@a+1` is `peek(a)+1`, not
    `peek(a+1)` -- so it takes a primary: a parenthesised expression, or a name
    or number plus any run of `.name`, `[expr]` and `(args)`.
    """
    i = _skip_ws(toks, i)
    if i >= len(toks):
        return -1
    kind, text = toks[i]
    if kind == T_OP and text == "(":
        depth = 0
        for k in range(i, len(toks)):
            if toks[k][0] != T_OP:
                continue
            if toks[k][1] in "([{":
                depth += 1
            elif toks[k][1] in ")]}":
                depth -= 1
                if depth == 0:
                    return k + 1
        return -1
    if kind not in (T_NAME, T_NUM):
        return -1
    i += 1
    while True:
        j = _skip_ws(toks, i)
        if j >= len(toks) or toks[j][0] != T_OP:
            return i
        if toks[j][1] in (".", ":"):
            k = _skip_ws(toks, j + 1)
            if k >= len(toks) or toks[k][0] != T_NAME:
                return i
            i = k + 1
            continue
        if toks[j][1] in ("[", "("):
            depth = 0
            for k in range(j, len(toks)):
                if toks[k][0] != T_OP:
                    continue
                if toks[k][1] in "([{":
                    depth += 1
                elif toks[k][1] in ")]}":
                    depth -= 1
                    if depth == 0:
                        break
            else:
                return i
            i = k + 1
            continue
        return i


def expand_memory_sigils(toks):
    """`@a` -> `peek(a)`, `%a` -> `peek2(a)`, `$a` -> `peek4(a)`.

    `%` is also modulo, and telling the two apart is the whole difficulty: it
    is peek2 in PREFIX position and modulo after a term. On characters that is
    guesswork; on tokens it is just "what was the last significant token".

    Runs to a FIXED POINT, because a sigil's operand can hold another one:
    `@(bs|@ls)` copies its operand through verbatim, so a single pass expanded
    the outer and left the inner as a bare `@` for Lua to choke on.
    """
    for _ in range(8):
        new_toks = _expand_sigils_once(toks)
        if new_toks == toks:
            return toks
        toks = new_toks
    return toks


def _expand_sigils_once(toks):
    out = []
    i = 0
    prev_term = False
    while i < len(toks):
        kind, text = toks[i]
        if kind == T_OP and text in _SIGIL and not prev_term:
            end = _primary_end(toks, i + 1)
            if end > 0:
                out.append((T_NAME, _SIGIL[text]))
                out.append((T_OP, "("))
                out.extend(toks[_skip_ws(toks, i + 1):end])
                out.append((T_OP, ")"))
                i = end
                prev_term = True
                continue
        if kind in (T_NAME, T_NUM, T_STR, T_LONG):
            # A KEYWORD is not a term, and that is the whole disambiguation
            # here: `return@a` is a peek, and reading `return` as a term made
            # the `@` look like it followed a value -- so it was left alone and
            # Lua could not lex it. `nil`/`true`/`false` ARE terms.
            prev_term = (text not in _NOT_TERM) if kind == T_NAME else True
        elif kind == T_OP:
            prev_term = text in _TERM_ENDERS
        out.append(toks[i])
        i += 1
    return out


# The bitwise operators. p8 spells NINE of them; Lua 5.4 has six, refuses every
# one on a non-integral number, and has no rotate at all. ONE call per operator
# carries them -- `__p8_bor(a, b)` and the rest -- and the shim binds those
# names to the nine VERBS, which work on p8's whole 16.16 image. One lane: a
# cart may write `x >> 1` or `shr(x, 1)` and they cannot answer differently.
#
# The price is that a CALL has to know precedence, where a wrapper around each
# operand does not: `a & b * 2` is `a & (b*2)`, and `__p8_band(a, b) * 2` is a
# different expression. _PREC is that knowledge, and it is also what keeps
# `a + 1 & b` taking both sides of the `+` and `#t & 3` from becoming
# `__p8_band(#flr(t), 3)`.
_BITOPS = ("<<", ">>", ">>>", "<<>", ">><", "&", "~", "|")
# The operators whose answer for two INTEGERS is Lua's own, so a provably
# integral pair keeps the bare VM instruction. It is a short list because p8's
# operators run on the 16.16 IMAGE: `&`, `|` and `^^` never touch the
# fractional half when both halves start clear, so they are exact. The other
# five move bits across the point or off the end of the image -- `3 >> 1` is
# 1.5, `~3` is -3.0000153, `1 << 15` is -32768 -- and Lua's integer operator
# cannot say any of that, so they are always a call, integers or not. (The two
# rotates were already always a call, having no Lua operator at all.)
_BARE_OPS = ("&", "|", "~")
_BIT_VERB = {"|": "__p8_bor", "&": "__p8_band", "~": "__p8_bxor",
             "<<": "__p8_shl", ">>": "__p8_shr", ">>>": "__p8_lshr",
             "<<>": "__p8_rotl", ">><": "__p8_rotr"}
_BNOT_VERB = "__p8_bnot"

# Lua 5.4's binary precedences. Only the relation to a bit operator's own is
# read off these, so `or`/`and` are here to STOP an operand and `^`'s
# right-associativity does not matter -- an operand takes the whole run of
# tighter operators either way. A token that is not here ends the operand,
# which is what stops one at a `,`, an `=` or a `then`.
_PREC = {
    "or": 1, "and": 2,
    "<": 3, ">": 3, "<=": 3, ">=": 3, "~=": 3, "==": 3,
    "|": 4, "~": 5, "&": 6,
    "<<": 7, ">>": 7, ">>>": 7, "<<>": 7, ">><": 7,
    "..": 8, "+": 9, "-": 9,
    "*": 10, "/": 10, "//": 10, "%": 10, "^": 12,
}
_UNARY_PREC = 11                  # `-x`, `not x`, `#x`, `~x`; only `^` is tighter
_PREFIX_OPS = ("-", "#", "~")

# Verbs whose answer is a Lua INTEGER for every argument a cart can pass, so
# an operand that is one needs no floor at all and the bare VM instruction
# stands. NO bit verb is here, in either spelling: they all answer off the
# 16.16 image, so `band(x, 0.5)` is 0.5 and `shr(3, 1)` is 1.5. `peek4` reads
# a 16.16 word and is out for the same reason, and `fget` only counts with ONE
# argument -- with two it answers a boolean.
_INT_VERBS = ("peek", "peek2", "mget", "flr", "ceil")
# The names above are only integers while they are still the SHIM'S. A cart
# that defines or assigns one of them shadows it, and the rule is off for that
# name for the whole cart (_shadowed_verbs).
_SHADOWABLE = _INT_VERBS + ("fget",)


def _already_floored(toks, lo, hi):
    """Is toks[lo:hi] a literal, or already `flr(...)`?"""
    core = [t for t in toks[lo:hi] if t[0] != T_WS]
    if not core:
        return True
    if len(core) == 1 and core[0][0] == T_NUM:
        return _int_literal(core[0])
    return core[0] == (T_NAME, "flr") and core[1:2] == [(T_OP, "(")]


def _int_literal(tok):
    """A NUMBER token that is a whole integer.

    The lexer has already turned a p8 hex literal into the 16.16 value it
    names, so `0xffff` arrives as the one token `(-1)` and `0x0.0001` as
    `(1/65536)`. The second is FRACTIONAL and still needs its floor, which a
    test for `.` alone cannot see -- and that is where p8's masks live."""
    if tok[0] != T_NUM:
        return False
    return "." not in tok[1] and "/" not in tok[1]


def _ends_term(tok):
    """Can an expression END on this token? A keyword cannot."""
    kind, text = tok
    if kind == T_NAME:
        return text not in _NOT_TERM
    if kind in (T_NUM, T_STR, T_LONG):
        return True
    return kind == T_OP and text in _TERM_ENDERS


def _is_prefix(toks, i):
    """Is toks[i] a UNARY operator here -- nothing terminable in front of it?"""
    kind, text = toks[i]
    if kind == T_NAME:
        return text == "not"
    if kind != T_OP or text not in _PREFIX_OPS:
        return False
    j = _skip_ws_back(toks, i)
    return j == 0 or not _ends_term(toks[j - 1])


def _binop_at(toks, i):
    """The BINARY operator at toks[i], or None."""
    kind, text = toks[i]
    if kind == T_NAME:
        return text if text in ("and", "or") else None
    if kind != T_OP or text not in _PREC:
        return None
    return None if _is_prefix(toks, i) else text


def _bit_operand_end(toks, i, prec):
    """One past the end of the operand an operator of `prec` takes to its
    RIGHT, or -1. Everything binding tighter comes along."""
    n = len(toks)
    i = _skip_ws(toks, i)
    while i < n and _is_prefix(toks, i):
        i = _skip_ws(toks, i + 1)
    e = _primary_end(toks, i)
    if e <= i:
        return -1
    while True:
        j = _skip_ws(toks, e)
        if j >= n:
            return e
        op = _binop_at(toks, j)
        if op is None or _PREC[op] <= prec:
            return e
        k = _skip_ws(toks, j + 1)
        while k < n and _is_prefix(toks, k):
            k = _skip_ws(toks, k + 1)
        nxt = _primary_end(toks, k)
        if nxt <= k:
            return -1
        e = nxt


def _bit_unit_start(toks, at):
    """Where the primary ending just before `at` begins, unary prefixes and
    all, or -1."""
    s = _primary_start(toks, at)
    if s < 0:
        return -1
    while True:
        j = _skip_ws_back(toks, s)
        if j <= 0 or not _is_prefix(toks, j - 1):
            return s
        s = j - 1


def _bit_operand_start(toks, opi, prec):
    """Where the operand an operator of `prec` takes to its LEFT begins, or
    -1. The mirror of _bit_operand_end."""
    i = opi
    while True:
        s = _bit_unit_start(toks, i)
        if s < 0:
            return -1
        j = _skip_ws_back(toks, s)
        if j <= 0:
            return s
        op = _binop_at(toks, j - 1)
        if op is None or _PREC[op] <= prec:
            return s
        i = j - 1


def _split_bitops(toks, lo, hi):
    """toks[lo:hi] cut at its TOP-LEVEL bit operators, or None if it has
    none. A unary `~` leaves an empty piece in front of itself."""
    out = []
    depth = 0
    start = lo
    for k in range(lo, hi):
        kind, text = toks[k]
        if kind != T_OP:
            continue
        if text in "([{":
            depth += 1
        elif text in ")]}":
            depth -= 1
        elif depth == 0 and text in _BITOPS:
            out.append((start, k))
            start = k + 1
    if not out:
        return None
    out.append((start, hi))
    return out


def _whole_call(toks, lo, hi):
    """toks[lo:hi] read as exactly `NAME ( ... )` -> (name, argument count),
    or (None, 0)."""
    if hi - lo < 3 or toks[lo][0] != T_NAME or toks[lo][1] in _NOT_TERM:
        return None, 0
    op = _skip_ws(toks, lo + 1)
    if op >= hi or toks[op] != (T_OP, "(") or _lut_close(toks, op) != hi - 1:
        return None, 0
    args = 0 if _skip_ws(toks, op + 1) >= hi - 1 else 1
    depth = 0
    for k in range(op + 1, hi - 1):
        if toks[k][0] != T_OP:
            continue
        if toks[k][1] in "([{":
            depth += 1
        elif toks[k][1] in ")]}":
            depth -= 1
        elif depth == 0 and toks[k][1] == ",":
            args += 1
    return toks[lo][1], args


def _provably_int(toks, lo, hi, shadow):
    """Is toks[lo:hi] an INTEGER however it evaluates, with no flr() at all?

    Conservative by construction: anything this cannot NAME refuses, and the
    operand keeps its coercion. A wrong yes costs a cart the error the
    flooring exists to prevent -- "number has no integer representation" --
    so nothing goes in here that is integral only for the arguments a cart
    happens to pass."""
    lo, hi = _lut_bare(toks, lo, hi, False)
    if hi <= lo:
        return False
    parts = _split_bitops(toks, lo, hi)
    if parts is not None:
        # A bit operator's own answer is an integer only while it IS the bare
        # Lua operator: one of _BARE_OPS, binary, with both operands integral.
        # A `>>` or a `<<` in the chain answers off the 16.16 image and can be
        # a fraction, and so can a `__p8_band(x, 0.5)` -- which is why no
        # `__p8_*` name is on the integer list either.
        for a, b in parts[:-1]:
            op = toks[b][1]
            if op not in _BARE_OPS or (op == "~" and a >= b):
                return False
        for a, b in parts:
            if a < b and not _provably_int(toks, a, b, shadow):
                return False
        return True
    core = [t for t in toks[lo:hi] if t[0] not in (T_WS, T_COMMENT)]
    while core and core[0] == (T_OP, "-"):
        core = core[1:]                      # a negated literal is a literal
    if len(core) == 1:
        return _int_literal(core[0])
    if not core:
        return False
    if core[0] == (T_OP, "#"):               # Lua's length is an integer
        return _primary_end(toks, _skip_ws(toks, lo + 1)) == hi
    name, args = _whole_call(toks, lo, hi)
    if name is None or name in shadow:
        return False
    if name == "fget":
        return args == 1
    return name in _INT_VERBS


def _floor_operands(toks, i):
    """The ORIGINAL rule: `flr()` around each operand's PRIMARY, the operator
    left exactly where it is.

    Still here because it is the one rewrite that cannot move an expression,
    so it is what an operator whose extents cannot be read falls back to --
    a string or a table constructor beside a bit operator, which is a cart
    error either way and not one this should turn into a syntax error."""
    lo = _primary_start(toks, i)
    hi = _primary_end(toks, i + 1)
    rs = _skip_ws(toks, i + 1)
    wrap_r = hi > 0 and not _already_floored(toks, rs, hi)
    wrap_l = lo >= 0 and not _already_floored(toks, lo, _skip_ws_back(toks, i))
    if not wrap_r and not wrap_l:
        return None
    out = list(toks[:hi]) if hi > 0 else list(toks)
    if wrap_r:
        out = (toks[:rs] + [(T_NAME, "flr"), (T_OP, "(")]
               + toks[rs:hi] + [(T_OP, ")")])
    if wrap_l:
        le = _skip_ws_back(toks, i)
        out = (out[:lo] + [(T_NAME, "flr"), (T_OP, "(")]
               + out[lo:le] + [(T_OP, ")")] + out[le:])
    return (out + toks[hi:]) if hi > 0 else out


def _rewrite_bitop(toks, i, shadow):
    """The bit operator at `i` as ONE machine call, or None when the bare Lua
    operator already does exactly what p8 meant."""
    op = toks[i][1]
    unary = op == "~" and _is_prefix(toks, i)
    hi = _bit_operand_end(toks, i + 1, _UNARY_PREC if unary else _PREC[op])
    lo = -1 if unary else _bit_operand_start(toks, i, _PREC[op])
    if hi < 0 or (not unary and lo < 0):
        return _floor_operands(toks, i)
    rs = _skip_ws(toks, i + 1)
    ok = _provably_int(toks, rs, hi, shadow)
    if ok and not unary:
        ok = _provably_int(toks, lo, _skip_ws_back(toks, i), shadow)
    if ok and not unary and op in _BARE_OPS:
        return None
    if unary:
        return (toks[:i] + [(T_NAME, _BNOT_VERB), (T_OP, "(")]
                + toks[rs:hi] + [(T_OP, ")")] + toks[hi:])
    le = _skip_ws_back(toks, i)
    return (toks[:lo] + [(T_NAME, _BIT_VERB[op]), (T_OP, "(")]
            + toks[lo:le] + [(T_OP, ","), (T_WS, " ")]
            + toks[rs:hi] + [(T_OP, ")")] + toks[hi:])


def expand_bitops(toks, shadow=()):
    """`a & b` -> `__p8_band(a, b)`, unless both operands are already
    integers and the bare Lua operator will do.

    Lua 5.4 raises "number has no integer representation" for a bitwise
    operator on a non-integral float; p8's numbers are 16.16 fixed point and
    it allows them. `picooffroad` computes `(((i>>4)+time()*2)*4) & 7` for a
    dither index and stopped on its title screen.

    The operand that needs NOTHING is the one worth finding: a byte out of
    `peek`, a cell out of `mget`, a literal. Both operands provable is the
    bare VM instruction with no call at all, which is what dank tomb's
    `peek(...) & 0xf0` comes out as."""
    guard = 0
    while guard < 200:
        guard += 1
        done = True
        for i in range(len(toks)):
            if toks[i][0] != T_OP or toks[i][1] not in _BITOPS:
                continue
            out = _rewrite_bitop(toks, i, shadow)
            if out is None:
                continue
            toks = out
            done = False
            break
        if done:
            break
    # p8's `>>>` is Lua's `>>` (already logical); it is lexed apart only so
    # the emitted call can carry its own name.
    if (T_OP, ">>>") in toks:
        return [(T_OP, ">>") if t == (T_OP, ">>>") else t for t in toks]
    return toks


def _shadowed_verbs(code):
    """The integer-answering verb names this cart has taken for itself.

    `_provably_int` drops an operand's floor because it knows what `peek`
    returns -- which it does not, if the cart defined its own. Hand-walked
    (this file runs on MicroPython): a name is the cart's if it is defined as
    a function, declared local, assigned, bound by a `for`, or named in a
    parameter list. One false positive costs that name's speedup and nothing
    else, so the scan leans that way."""
    shadow = set()
    for name in _SHADOWABLE:
        n = len(name)
        i = 0
        while True:
            j = code.find(name, i)
            if j < 0:
                break
            i = j + n
            if j > 0 and (_ident_char(code[j - 1]) or code[j - 1] in "._:"):
                continue
            if j + n < len(code) and _ident_char(code[j + n]):
                continue
            k = j
            while k > 0 and code[k - 1] in " \t\r\n":
                k -= 1
            e = k
            while e > 0 and _ident_char(code[e - 1]):
                e -= 1
            if code[e:k] in ("function", "local", "for"):
                shadow.add(name)
                break
            k = j + n
            while k < len(code) and code[k] in " \t\r\n":
                k += 1
            if code[k:k + 1] == "=" and code[k + 1:k + 2] != "=":
                shadow.add(name)
                break
        if name in shadow:
            continue
        if _in_parameter_list(code, name):
            shadow.add(name)
    return shadow


def _in_parameter_list(code, name):
    """Is `name` a PARAMETER of some function in `code`?"""
    i = 0
    while True:
        j = code.find("function", i)
        if j < 0:
            return False
        i = j + 8
        if j > 0 and (_ident_char(code[j - 1]) or code[j - 1] in "._:"):
            continue
        k = code.find("(", i)
        if k < 0:
            return False
        e = code.find(")", k)
        if e < 0:
            return False
        for part in code[k + 1:e].split(","):
            if part.strip() == name:
                return True
        i = e


def _group_start(toks, at):
    """Index of the bracket matching the closer at `at - 1`, or -1."""
    depth = 0
    k = at
    while k > 0:
        t = toks[k - 1]
        if t[0] == T_OP and t[1] in (")", "]"):
            depth += 1
        elif t[0] == T_OP and t[1] in ("(", "["):
            depth -= 1
            if depth == 0:
                return k - 1
        k -= 1
    return -1


def _primary_start(toks, opi):
    """Start of the PRIMARY ending just before `opi`, or -1.

    The mirror of _primary_end. Read backwards a primary is a BASE -- a name,
    or a parenthesised expression -- carrying any run of suffixes: `.name`,
    `[expr]`, `(args)`. Each one is taken in turn, and taking them one at a
    time is what brings a MIXED chain back whole. A walk that knew `a.b.c` and
    `a[1]` but not the two together stopped at the last field of
    `T[2].ready << 1` and let the rewrite land its call inside the expression
    -- `T[2].__p8_shl(ready, 1)`, which parses, runs, and is not the cart's
    code (`libryinth`).
    """
    i = _skip_ws_back(toks, opi)
    if i <= 0:
        return -1
    end = i
    while True:
        j = _skip_ws_back(toks, i)
        if j <= 0:
            break
        kind, text = toks[j - 1]
        if kind == T_OP and text in (")", "]"):
            k = _group_start(toks, j)
            if k < 0:
                return -1
            # A call or an index has its subject in front of it -- but a
            # KEYWORD is not a callee. `return (a) & 1` looks exactly like a
            # call to something named `return`, and taking it produced
            # `band(return (a), 1)`.
            m = _skip_ws_back(toks, k)
            i = k
            if m > 0 and ((toks[m - 1][0] == T_NAME
                           and toks[m - 1][1] not in _NOT_TERM)
                          or (toks[m - 1][0] == T_OP
                              and toks[m - 1][1] in (")", "]"))):
                continue                    # a subject, or `f(1)(2)`/`t[1][2]`
            break                           # `(a + b)`: the base itself
        if kind in (T_NAME, T_NUM):
            if kind == T_NAME and text in _NOT_TERM:
                break                       # a keyword ends the expression
            i = j - 1
            m = _skip_ws_back(toks, i)
            if m > 1 and toks[m - 1][0] == T_OP and toks[m - 1][1] in (".", ":"):
                i = m - 1                   # a field: its subject follows
                continue
            break
        break
    # a unary minus belongs to the primary
    j = _skip_ws_back(toks, i)
    if j > 0 and toks[j - 1][0] == T_OP and toks[j - 1][1] == "-":
        k = _skip_ws_back(toks, j - 1)
        if k == 0 or (toks[k - 1][0] == T_OP and toks[k - 1][1] not in (")", "]")):
            i = j - 1
    return i if i < end else -1


def if_do_to_then(toks):
    """p8 accepts `do` wherever Lua wants `then`.

    Not one cart's typo: `moss moss` writes `if cond do` twenty-two times and
    the word `then` zero times.

    `_STOPS` is the whole guard and a bracket depth was never part of it. The
    only `do` that is not an `if`'s belongs to a `for` or a `while`, and both
    words are stops, so `pending` is already off by the time their `do`
    arrives. Counting brackets on top of that was wrong in BOTH directions,
    because the count starts at zero on every line: a minified cart's line
    that opens on `end)end)` -- closing parens from the line above -- ran the
    rest of itself at a negative depth and converted nothing (`libryinth`),
    and a callback written on one line (`f(function() if x do y end end)`) sat
    at depth 1 and was missed the same way.
    """
    pending = False
    out = list(toks)
    for i in range(len(out)):
        kind, text = out[i]
        if kind != T_NAME:
            continue
        if text == "if" or text == "elseif":
            pending = True
        elif pending and text == "do":
            out[i] = (T_NAME, "then")
            pending = False
        elif pending and (text == "then" or text in _STOPS):
            pending = False
    return out


def expand_print_shorthand(toks, open_string=False):
    """p8's `?x` -> `print(x)`, wherever it appears.

    `?` has no other meaning in p8, so the only real question is where the
    closing paren goes: `?` prints the rest of the LINE, but a line can end
    with block keywords that must stay OUTSIDE the call. Firing blindly turned
    `if a then ?x end` into `if a then print(x end)`.

    So the arguments run to the end of the line minus any trailing `end` /
    `else` / `elseif` / `until` and any comment. That is what lets this fire
    mid-line, which the earlier statement-start-only rule could not: `squiddy`
    minifies to `y=-y?"text",108,60` and its print was left as a bare `?`.

    `open_string` says the line ENDS inside a long string, which is a line the
    arguments outlive: `gift guardian` writes `?[[bY nERDY` and closes the
    string with the rest of its arguments on the line below. The paren is
    owed to `close_print_shorthand` then, because writing it here writes it
    into the string.
    """
    i = _print_shorthand_at(toks)
    if i < 0:
        return toks
    rest = toks[i + 1:]
    head = [] if (i and toks[i - 1][0] == T_WS) else [(T_WS, " ")]
    opened = toks[:i] + head + [(T_NAME, "print"), (T_OP, "(")]
    if open_string:
        return opened + rest
    rest, tail = _peel_tail(rest)
    while rest and rest[0][0] == T_WS:
        rest = rest[1:]
    return opened + rest + [(T_OP, ")")] + tail


def _print_shorthand_at(toks):
    """Index of a `?` that has arguments after it, or -1."""
    for i, tok in enumerate(toks):
        if tok[0] == T_OP and tok[1] == "?":
            if [t for t in toks[i + 1:] if t[0] not in (T_WS, T_COMMENT)]:
                return i
            return -1                    # a `?` with nothing after it
    return -1


def _peel_tail(rest):
    """(arguments, tail) -- the block keywords and comments a call ends before.

    Firing blindly turned `if a then ?x end` into `if a then print(x end)`.
    """
    tail = []
    while rest:
        last = None
        for k in range(len(rest) - 1, -1, -1):
            if rest[k][0] not in (T_WS, T_COMMENT):
                last = k
                break
        if last is None:
            break
        if rest[last][0] == T_NAME and rest[last][1] in _BLOCK_ENDS:
            tail = rest[last:] + tail
            rest = rest[:last]
            continue
        break
    while rest and rest[-1][0] == T_COMMENT:
        tail.insert(0, rest.pop())
    while rest and rest[-1][0] == T_WS:
        rest.pop()
    if tail and tail[0][0] != T_WS:
        tail = [(T_WS, " ")] + tail
    return rest, tail


def close_print_shorthand(toks):
    """The paren `expand_print_shorthand` owed, on the line the string closed."""
    rest, tail = _peel_tail(list(toks))
    return rest + [(T_OP, ")")] + tail


# p8's one-line block forms and the word that opens their body in Lua. `while`
# is not a bonus: `nimudazus` writes `while(n<=#e and e[n].o>o.o)n+=1`, and
# treating only `if` this way left that as a syntax error.
_ONELINE = {"if": "then", "while": "do"}


def _oneline_if_at(toks, start):
    """Index of a p8 short-`if`/short-`while` at or after `start`, or -1.

    NOT just the start of the line: p8 lets statements share a line, and
    `key=mget(e,n) if(key==9)mset(...)` is one line of a real cart.
    """
    for i in range(start, len(toks)):
        if toks[i][0] != T_NAME or toks[i][1] not in _ONELINE:
            continue
        j = _skip_ws(toks, i + 1)
        if j < len(toks) and toks[j][0] == T_OP and toks[j][1] == "(":
            return i
    return -1


def expand_oneline_if(toks, start=0):
    """p8's `if (cond) stmt` -> `if cond then stmt end`, and the same for
    `while (cond) stmt` -> `while cond do stmt end`.

    Tries EVERY candidate on the line: `if(a or b)and c then` opens with an
    `if(` that is not a short-if -- the parens are a sub-expression and the
    condition goes on -- and stopping there left the real one unexpanded.
    """
    at = _oneline_if_at(toks, start)
    if at < 0:
        return toks
    word = toks[at][1]
    opener = _ONELINE[word]
    p = _skip_ws(toks, at + 1)
    depth = 0
    close = -1
    for k in range(p, len(toks)):
        if toks[k][0] != T_OP:
            continue
        if toks[k][1] in "([{":
            depth += 1
        elif toks[k][1] in ")]}":
            depth -= 1
            if depth == 0:
                close = k
                break
    if close < 0:
        return expand_oneline_if(toks, at + 1)
    cond = toks[p + 1:close]
    rest = toks[close + 1:]
    head = _skip_ws(rest, 0)
    if head >= len(rest):
        return expand_oneline_if(toks, at + 1)
    kind, text = rest[head]
    if kind == T_COMMENT:
        return expand_oneline_if(toks, at + 1)
    if kind == T_NAME and text in ("then", "do", "and", "or", "not"):
        return expand_oneline_if(toks, at + 1)   # a normal block, or a
                                                 # condition that goes on
    if kind == T_OP and text in ("+", "-", "*", "/", "%", "<", ">", "=", "~",
                                 ".", "(", "[", "{", "^", "..", "==", "<=",
                                 ">=", "~=", "and", "or"):
        return expand_oneline_if(toks, at + 1)
    body = expand_oneline_if(expand_print_shorthand(rest[head:]))
    tail = []
    while body and body[-1][0] == T_COMMENT:
        tail.insert(0, body.pop())
    return (toks[:at] + [(T_NAME, word), (T_WS, " ")] + cond
            + [(T_WS, " "), (T_NAME, opener), (T_WS, " ")] + body
            + [(T_WS, " "), (T_NAME, "end")] + tail)


def rename_lifecycle(toks):
    """`_update` -> `p8_update`, wherever the cart says it as a GLOBAL.

    Not just `function _update(`. A cart may write `_update = function() ...`
    instead, and `poom` does exactly that for both of its lifecycle hooks --
    the rename missed them, so the console's driver found nothing to call and
    the cart drew its first frame and stopped. Renaming the NAME rather than
    the definition form catches every spelling, and renames uses along with
    definitions so they still agree.

    A field access is left alone: `t._draw` is the cart's own table, not the
    lifecycle hook.
    """
    out = list(toks)
    for i in range(len(out)):
        if out[i][0] != T_NAME or out[i][1] not in _LIFECYCLE:
            continue
        j = _skip_ws_back(out, i)
        if j > 0 and out[j - 1][0] == T_OP and out[j - 1][1] in (".", ":"):
            continue
        out[i] = (T_NAME, "p8" + out[i][1])
    return out


def _is_empty_music_stub(toks):
    """`function music(...) end` and nothing else -- the cart silencing itself.

    The celeste-maker mirror ships one. The port imports __music__ as real
    tracks, so the stub is dropped and the shim's music() plays them; a
    NON-empty override is real cart behaviour and is kept.
    """
    core = [t for t in toks if t[0] not in (T_WS, T_COMMENT)]
    if len(core) < 5:
        return False
    if core[0] != (T_NAME, "function") or core[1] != (T_NAME, "music"):
        return False
    if core[2] != (T_OP, "("):
        return False
    k = 3
    while k < len(core) and core[k] != (T_OP, ")"):
        if core[k][0] not in (T_NAME, T_OP):
            return False
        k += 1
    return k + 1 < len(core) and core[k + 1] == (T_NAME, "end") \
        and len(core) == k + 2


def _compound_wants_more(toks):
    """Does this line end on an `op=` with nothing after it?

    p8 lets an expression continue onto the next line, and a compound assign is
    where that bites: `peephole +=` on one line with its value on the next
    expanded to `peephole = peephole + ()` -- an empty pair of parens.
    `PICO-BALL` writes it that way, and a line-at-a-time pipeline cannot see
    the value from here.
    """
    for i in range(len(toks)):
        if toks[i][0] == T_OP and toks[i][1] in _COMPOUND:
            if not [t for t in toks[i + 1:] if t[0] not in (T_WS, T_COMMENT)]:
                return True
    # A line ending on a BIT OPERATOR wants its other operand for the same
    # reason: no Lua statement ends on one, and the operand a line-at-a-time
    # rewrite cannot see is one it has to leave a flr() around. dank tomb
    # breaks its lighting line exactly there.
    core = [t for t in toks if t[0] not in (T_WS, T_COMMENT)]
    return bool(core) and core[-1][0] == T_OP and core[-1][1] in _BITOPS


# --------------------------------------------------------------------------
# The lookup-table span: one statement shape, folded into one call
# --------------------------------------------------------------------------
# `for a = i, j do poke(a, peek(lut | peek(a))) end` is how a p8 cart recolours
# a run of screen memory through a table -- a light level, a fade, a tinted
# room. dank tomb lights every visible row of every frame with it: 8,192 bytes
# a frame at three to five binding calls each, which is its whole render.
#
# The fold is `__p8_lut_span(i, j, lut)`, and the shim's Lua body for that name
# IS this loop, so a host with no C behind it runs exactly what it ran before.
# A WHOLE-FILE pass rather than a per-line one, because a p8 cart writes the
# two halves on two lines (dank tomb does) -- and the line COUNT survives: the
# newlines the match swallowed are put back after the call.
#
# ONE shape, matched exactly, and everything else left alone. The fold hoists
# `lut` out of the loop, so it may only take an expression that cannot change
# inside one: no call, no literal, no keyword, no mention of the loop variable.
#
# The one divergence left, and it is deliberate: over an EMPTY range the loop
# never evaluates `lut` and the call does, so a `lut` that would RAISE (`t.x`
# with a nil `t`) raises where the loop would have skipped it. A field access
# is worth more than that case is: `lut` is a plain local in every cart seen.

_NL = (T_WS, "\n")

# What a hoisted argument may be built from: names, numbers, fields, indexes
# and arithmetic. No `:` (a method call), no comparison, no `and`/`or`.
_LUT_ARG_OPS = ("(", ")", "[", "]", ".", "+", "-", "*", "/", "%", "^", "#")


def _lut_arg_ok(toks, lo, hi, var):
    """May toks[lo:hi] be evaluated ONCE where the loop evaluated it every
    iteration? A NAME followed by `(`, `{` or a string is a call and refuses;
    so does the loop variable, whose value is the thing that changes."""
    depth = 0
    seen = False
    for k in range(lo, hi):
        kind, text = toks[k]
        if kind == T_WS:
            continue
        seen = True
        if kind == T_NUM:
            continue
        if kind == T_NAME:
            if text == var or text in _NOT_TERM:
                return False
            j = _skip_ws(toks, k + 1)
            if j < hi and (toks[j][0] in (T_STR, T_LONG)
                           or (toks[j][0] == T_OP and toks[j][1] in ("(", "{"))):
                return False
            continue
        if kind != T_OP or text not in _LUT_ARG_OPS:
            return False
        if text in ("(", "["):
            depth += 1
        elif text in (")", "]"):
            depth -= 1
            if depth < 0:
                return False
    return seen and depth == 0


def _lut_close(toks, i):
    """Index of the bracket closing the one at `i`, or -1."""
    depth = 0
    for k in range(i, len(toks)):
        if toks[k][0] != T_OP:
            continue
        if toks[k][1] in "([{":
            depth += 1
        elif toks[k][1] in ")]}":
            depth -= 1
            if depth == 0:
                return k
    return -1


def _lut_bare(toks, lo, hi, strip_flr):
    """toks[lo:hi] with its outermost redundant parens -- and, when asked, one
    whole-span `flr(...)` -- taken off.

    Both wrappers are the PORTER'S OWN: `@(bs|@ls)` arrives here as
    `peek((flr(bs)|flr(peek(ls))))` once the sigils and the bitop operands have
    been expanded. A cart that wrote neither is the same statement, so the
    wrappers are stripped rather than the shape spelled out four times."""
    while True:
        lo = _skip_ws(toks, lo)
        hi = _skip_ws_back(toks, hi)
        if hi - lo >= 2 and toks[lo] == (T_OP, "(") \
                and _lut_close(toks, lo) == hi - 1:
            lo, hi = lo + 1, hi - 1
            continue
        if strip_flr and hi - lo >= 3 and toks[lo] == (T_NAME, "flr"):
            op = _skip_ws(toks, lo + 1)
            if op < hi and toks[op] == (T_OP, "(") \
                    and _lut_close(toks, op) == hi - 1:
                lo, hi = op + 1, hi - 1
                continue
        return lo, hi


def _lut_only(toks, lo, hi, text):
    """Index of the ONE top-level `text` in toks[lo:hi], or -1 -- also -1 when
    there is more than one, because then this is not the shape."""
    depth = 0
    at = -1
    for k in range(lo, hi):
        if toks[k][0] != T_OP:
            continue
        if toks[k][1] in "([{":
            depth += 1
        elif toks[k][1] in ")]}":
            depth -= 1
        elif depth == 0 and toks[k][1] == text:
            if at >= 0:
                return -1
            at = k
    return at


def _lut_args(toks, lo, hi, name):
    """toks[lo:hi] read as exactly `name ( ... )` -> the argument span, or
    None."""
    if hi - lo < 3 or toks[lo] != (T_NAME, name):
        return None
    op = _skip_ws(toks, lo + 1)
    if op >= hi or toks[op] != (T_OP, "(") or _lut_close(toks, op) != hi - 1:
        return None
    return op + 1, hi - 1


def _lut_is_var(toks, lo, hi, var):
    """toks[lo:hi] is the loop variable and nothing else."""
    lo, hi = _lut_bare(toks, lo, hi, False)
    return hi - lo == 1 and toks[lo] == (T_NAME, var)


def _lut_span_at(toks, i):
    """`for V = A, B do poke(V, peek(C | peek(V))) end` at `i`, which is a
    `for` token -> (index past `end`, A, B, C), or None."""
    n = len(toks)
    j = _skip_ws(toks, i + 1)
    if j >= n or toks[j][0] != T_NAME or toks[j][1] in _NOT_TERM:
        return None
    var = toks[j][1]
    j = _skip_ws(toks, j + 1)
    if j >= n or toks[j] != (T_OP, "="):
        return None

    # `A , B do`, with the comma and the `do` at depth 0. A third `,step` is
    # a different statement and is left alone.
    head = j + 1
    comma = do = -1
    depth = 0
    for k in range(head, n):
        kind, text = toks[k]
        if kind == T_OP:
            if text in "([{":
                depth += 1
            elif text in ")]}":
                depth -= 1
                if depth < 0:
                    return None
            elif text == "," and depth == 0:
                if comma >= 0:
                    return None
                comma = k
        elif kind == T_NAME and depth == 0 and text in _NOT_TERM:
            if text != "do":
                return None
            do = k
            break
    if comma < 0 or do < 0:
        return None

    # `poke ( V , <value> )`
    j = _skip_ws(toks, do + 1)
    if j >= n or toks[j] != (T_NAME, "poke"):
        return None
    op = _skip_ws(toks, j + 1)
    if op >= n or toks[op] != (T_OP, "("):
        return None
    close = _lut_close(toks, op)
    if close < 0:
        return None
    at = _lut_only(toks, op + 1, close, ",")
    if at < 0 or not _lut_is_var(toks, op + 1, at, var):
        return None

    # `peek ( C | peek ( V ) )` -- or `peek ( __p8_bor ( C , peek ( V ) ) )`,
    # which is the same statement: the porter emits the native `|` as a call
    # unless both its operands are already integers, and `C` here is a cart
    # variable that never is.
    lo, hi = _lut_bare(toks, at + 1, close, False)
    got = _lut_args(toks, lo, hi, "peek")
    if got is None:
        return None
    lo, hi = _lut_bare(toks, got[0], got[1], False)
    bar = _lut_only(toks, lo, hi, "|")
    if bar < 0:
        got = _lut_args(toks, lo, hi, _BIT_VERB["|"])
        if got is None:
            return None
        lo, hi = got
        bar = _lut_only(toks, lo, hi, ",")
        if bar < 0:
            return None
    c_lo, c_hi = _lut_bare(toks, lo, bar, True)
    r_lo, r_hi = _lut_bare(toks, bar + 1, hi, True)
    got = _lut_args(toks, r_lo, r_hi, "peek")
    if got is None or not _lut_is_var(toks, got[0], got[1], var):
        return None

    j = _skip_ws(toks, close + 1)
    if j >= n or toks[j] != (T_NAME, "end"):
        return None
    a_lo, a_hi = _skip_ws(toks, head), _skip_ws_back(toks, comma)
    b_lo, b_hi = _skip_ws(toks, comma + 1), _skip_ws_back(toks, do)
    if not _lut_arg_ok(toks, a_lo, a_hi, var) \
            or not _lut_arg_ok(toks, b_lo, b_hi, var) \
            or not _lut_arg_ok(toks, c_lo, c_hi, var):
        return None
    for tok in toks[i:j + 1]:
        if tok[0] == T_COMMENT:
            return None            # a comment inside it would be dropped
    return (j + 1, toks[a_lo:a_hi], toks[b_lo:b_hi], toks[c_lo:c_hi])


def fold_lut_span(tok_lines):
    """Every `for V=A,B do poke(V,peek(C|peek(V))) end` in the cart, as a call
    to `__p8_lut_span(A, B, C)`. Lines in, lines out, one for one."""
    flat = []
    for k, toks in enumerate(tok_lines):
        if k:
            flat.append(_NL)
        flat.extend(toks)
    out = []
    i = 0
    hit = False
    while i < len(flat):
        if flat[i] == (T_NAME, "for"):
            found = _lut_span_at(flat, i)
            if found is not None:
                end, a, b, c = found
                out.append((T_NAME, "__p8_lut_span"))
                out.append((T_OP, "("))
                out.extend([t for t in a if t != _NL])
                out.append((T_OP, ","))
                out.extend([t for t in b if t != _NL])
                out.append((T_OP, ","))
                out.extend([t for t in c if t != _NL])
                out.append((T_OP, ")"))
                out.extend([t for t in flat[i:end] if t == _NL])
                i = end
                hit = True
                continue
        out.append(flat[i])
        i += 1
    if not hit:
        return tok_lines
    lines = [[]]
    for tok in out:
        if tok == _NL:
            lines.append([])
        else:
            lines[-1].append(tok)
    return lines


def p8_lua_to_lua54(lines):
    # Which integer-answering verbs this cart has taken for itself, decided
    # once over the whole source: expand_bitops drops an operand's floor on
    # what `peek` and `mget` return, and a cart with its own is not that cart.
    shadow = _shadowed_verbs(_strip_lua("\n".join(lines)))
    out = []
    state = None
    pending = ""
    # A `?` whose arguments ran into a long string that the line did not
    # close: the paren it owes belongs on the line that does.
    owed_print = False
    for line in lines:
        line = line.replace("\t", "  ").rstrip()
        if pending:
            line = pending + " " + line.lstrip()
            pending = ""
        toks, state = lex_line(line, state)
        if owed_print:
            if state is None:
                toks = close_print_shorthand(toks)
                owed_print = False
            out.append(toks)
            continue
        # Hold a line that ends on an `op=` and glue the next one to it. The
        # blank keeps the line COUNT, so a later error still points where the
        # cart's author would look.
        if state is None and _compound_wants_more(toks):
            pending = line
            out.append([])
            continue
        if _is_empty_music_stub(toks):
            out.append([(T_COMMENT,
                         "-- [port] dropped the cart's empty music() stub "
                         "(imported __music__ plays instead)")])
            continue
        if state is not None and _print_shorthand_at(toks) >= 0:
            out.append(expand_print_shorthand(toks, open_string=True))
            owed_print = True
            continue
        toks = expand_print_shorthand(toks)
        toks = expand_memory_sigils(toks)
        toks = expand_bitops(toks, shadow)
        toks = expand_idiv(toks)
        toks = if_do_to_then(toks)
        toks = expand_oneline_if(toks)
        toks = expand_compound(toks)
        # AGAIN, because expand_compound writes bit operators of its own:
        # `x &= y` becomes `x = x & (y)`, and that `&` needs the same floor
        # every other one gets. Idempotent -- a second pass over an operator
        # already decided leaves it alone.
        toks = expand_bitops(toks, shadow)
        toks = rename_lifecycle(toks)
        out.append(toks)
    # The one transform that reads WHOLE STATEMENTS, so it runs over the
    # converted lines together rather than one at a time.
    out = fold_lut_span(out)
    return "\n".join(render(toks) for toks in out) + "\n"


# --------------------------------------------------------------------------
# __map__ + the __gfx__-shared bottom half -> 64 rows of big-endian hex
# --------------------------------------------------------------------------

def full_map_rows(sections):
    """The full 128x64 cell map as 64 strings of 256 hex chars (big-endian
    cell bytes). Rows 0-31 come from __map__ verbatim; rows 32-63 live in the
    BOTTOM half of __gfx__ (PICO-8 shared RAM), where the byte order is
    low-nibble-first -- normalized here so the Lua reader has ONE format."""
    map_lines = [ln.strip().lower() for ln in sections.get("map", [])]
    gfx_lines = [ln.strip().lower() for ln in sections.get("gfx", [])]
    rows = []
    for y in range(32):
        row = map_lines[y] if y < len(map_lines) else ""
        row = "".join(ch if ch in "0123456789abcdef" else "0" for ch in row)
        rows.append((row + "0" * 256)[:256])
    for k in range(32):
        cells = []
        for half in range(2):                # two 128-nibble gfx lines per map row
            gi = 64 + 2 * k + half
            g = gfx_lines[gi] if gi < len(gfx_lines) else ""
            g = "".join(ch if ch in "0123456789abcdef" else "0" for ch in g)
            g = (g + "0" * 128)[:128]
            for i in range(64):
                lo, hi = g[2 * i], g[2 * i + 1]   # low nibble is the LEFT pixel
                cells.append(hi + lo)             # -> big-endian text byte
        rows.append("".join(cells))
    return rows


def gff_hex(sections):
    """The 256 per-sprite flag bytes as one 512-char hex string."""
    text = "".join(ln.strip().lower() for ln in sections.get("gff", []))
    text = "".join(ch if ch in "0123456789abcdef" else "0" for ch in text)
    return (text + "0" * 512)[:512]


# --------------------------------------------------------------------------
# the PICO-8 compat shim (pure Lua over the ordinary moy cart verbs)
# --------------------------------------------------------------------------

SHIM = r'''-- ============================================================
-- PICO-8 compatibility shim (generated by tools/p8_lua_port.py)
-- The p8 API written over the moy cart API; the ported cart below
-- calls PICO-8 verbs and never knows it moved.
-- ============================================================
-- NATIVE RES: the manifest declares "canvas": "128x128" (SPEC.md 1/3.1), so
-- this cart draws REAL p8 pixels 1:1 and the HOST owns all scaling. Drawing 2x
-- in the shim instead would quadruple the pixels, which on an
-- interpreter-bound board is the largest cost a port can carry.
-- ZOOM (--zoom): nothing is cropped from the raster -- all 128 rows draw, and
-- pset/pget/camera stay p8-true. The flag became the `view` hint
-- below: a host with room composites the CENTERED 128x120 at the biggest
-- integer scale that fits (2x fills a 4:3 screen's 240px height exactly; 5x
-- fills 600px), and one that presents pixel-for-pixel draws it unscaled. view
-- is core (SPEC.md 6) and cannot mislead a cart, so no guard -- lossy only at
-- PRESENTATION.
-- The viewport the writer chose, and whether this cart flips: two facts about
-- THIS cart that the shim needs and cannot read off it. They arrive as globals
-- emitted just above this chunk rather than as text substituted into it --
-- SHIM is ~77 KB and a replace() holds it twice, which is the allocation the
-- browser's MicroPython refuses.
local P8_VH = __p8_vh
if P8_VH < 128 then view(128, P8_VH) end
do
  local m_spr, m_btn, m_btnp = spr, btn, btnp
  local m_camera = camera
  local m_rect, m_rectb = rect, rectb
  local m_circ, m_circb = circ, circb
  -- Core verbs a host may predate: nil there, and every use below is guarded
  -- so the cart still runs.
  local m_oval, m_ovalb, m_fillp = oval, ovalb, fillp
  local m_sget, m_sset, m_palt = sget, sset, palt
  local m_fget, m_fset, m_map = fget, fset, map
  local m_sfx = sfx
  local m_menuitem = menuitem
  local m_touch = touch
  -- p8's MOUSE (stat 32/33/34).
  --
  -- WHERE THE MOUSE IS WHEN THERE IS NONE. p8's stat(32)/(33) have no absent
  -- value for a cart to read -- the machine always has a mouse somewhere -- so
  -- "there is no pointer" has to be spelled as a POSITION, and the honest
  -- spelling is OFF THE SCREEN. That is what PICO-8 reports when the pointer
  -- leaves the cart's 128x128 window, and it is what a cart's own bounds guard
  -- is already written for. A whole sprite clear of the corner, so a cart that
  -- draws its cursor unconditionally draws it out of sight rather than clipped
  -- into it.
  --
  -- Getting this wrong in the other direction is not theoretical. Parking the
  -- mouse mid-screen reads to a cart as one hovering there forever: `dungeons
  -- & diagrams` takes `x > 8 and y > 8` for "the cursor is over the board" and
  -- then re-asserts the board cursor from it every frame, AFTER its own
  -- buttons have moved it -- so a phantom at 64,64 stamped over the d-pad and
  -- the cart stopped taking input on a console with no pointer at all.
  --
  -- The position holds while the console HAS a pointer and for as long as a
  -- released finger lingers (the host's POINTER_LINGER_MS), which is what
  -- makes a touch panel feel like a mouse: hold, drag, let go, and the cursor
  -- is still where you left it. When the linger runs out the pointer is
  -- genuinely gone, and the cart is told so the only way p8 can say it. A
  -- source that HOVERS -- a desktop or browser mouse -- never expires and so
  -- never parks.
  local P8_MOUSE_AWAY = -8
  local p8_mx, p8_my, p8_mb = P8_MOUSE_AWAY, P8_MOUSE_AWAY, 0
  local m_music, m_music_stop = music, music_stop
  -- The data tables (emitted ABOVE the shim) and the stdlib verbs, captured
  -- once as upvalues: fget hits __p8_gff on every collision probe and map()
  -- on every tile, where a global read is a hash lookup in _ENV per call --
  -- on a 240MHz interpreter those lookups were measurable frame time.
  local gff, mm = __p8_gff, __music_map
  local msin, mcos, matan, mrandom = math.sin, math.cos, math.atan, math.random
  local mrandomseed = math.randomseed
  local tremove = table.remove

  local BTN = {[0] = "left", [1] = "right", [2] = "up", [3] = "down",
               [4] = "a", [5] = "b"}
  -- btnp reads `pending`, this TICK's press edges, and nothing else. The host
  -- latches an edge until the tick that takes it and shows a second tick in
  -- the same frame nothing (SPEC.md 5 / 7.3), so one press is one edge at any
  -- pair of rates -- the shim used to keep that latch itself, across console
  -- frames, back when it also kept the clock. An edge stays visible for the
  -- whole cart frame, _draw included: PICO-8's btnp() answers the same in
  -- _draw as it did in _update, and petal quest's title starts from a btnp()
  -- inside its draw.
  --
  -- Held, btnp REPEATS: p8 fires again after a 15-tick delay, then every 4.
  -- That is what makes a menu scroll while a cart holds left, and without it
  -- the only way through a long upgrade list is to tap it item by item. The
  -- counters advance per TICK (the cart's own frames), not per console frame,
  -- so the cadence is the cart's at either rate.
  --
  -- ONE DELIBERATE DIVERGENCE from fake-08, which is otherwise the reference
  -- here. Its predicate is `held == 15 or (held >= 15 and held % 4 == 0)`,
  -- which fires on tick 15 AND tick 16 -- two edges one tick apart, which is
  -- precisely the doubled menu move this repeat was added alongside fixing.
  -- We keep its steady-state cadence (16, 20, 24 ...) and drop the adjacent
  -- 15. The delay is one tick longer; nothing can feel that.
  local pending, hold = {}, {}
  local RPT_DELAY, RPT_EVERY = 15, 4
  -- btn() with NO argument is a different verb: p8 returns a BITFIELD of every
  -- button, bit i for button i. `squiddy` reads `b=btn()` and then does
  -- arithmetic on it, so returning a boolean stopped the cart on flr(true).
  function btn(i)
    if type(i) == "string" then i = tonumber(i) end   -- p8 coerces: btn"1"
    if i == nil then
      local m = 0
      for k = 0, 5 do
        if m_btn(BTN[k]) then m = m | (1 << k) end
      end
      return m
    end
    return m_btn(BTN[i] or "a")
  end
  function btnp(i)
    if type(i) == "string" then i = tonumber(i) end
    if i == nil then
      local m = 0
      for k = 0, 5 do
        if btnp(k) then m = m | (1 << k) end
      end
      return m
    end
    if pending[i] then return true end
    local h = hold[i]
    if h and h > RPT_DELAY and (h - RPT_DELAY - 1) % RPT_EVERY == 0 then
      return true
    end
    return false
  end

  -- PICO-8 numbers are 16.16 fixed point and every API arg is implicitly
  -- FLOORED (p8 carts pass float colors/coords everywhere -- celeste's "1000"
  -- popup draws with color 7+flash%2). The moy engine takes integer indices,
  -- so this shim floors at the boundary.
  local mfloor = math.floor
  -- p8 coerces every API number argument: nil is 0, a numeric string is its
  -- number, and anything else (`pset(x, y, color)` -- the API function, a
  -- typo for a `colour` parameter, live in `picooffroad`) is 0 rather than
  -- an error.
  local function fl(v)
    if type(v) ~= "number" then v = tonumber(v) or 0 end
    return mfloor(v)
  end
  -- The console's own where it has one (moy_p8.c). fl sits on the argument of
  -- every draw verb, and in Lua it is a call, an _ENV lookup for type() and a
  -- second call into floor(). Swapped here rather than at the definitions
  -- below, which close over the VARIABLE and so follow it.
  if __moy_fl ~= nil then fl = __moy_fl end

  -- Declared HERE, above the fill verbs that read it. It was declared beside
  -- fillp() further down, which is after rectfill -- so rectfill closed over
  -- nothing and read a nil GLOBAL instead, and the transparency skip was dead
  -- code that tested green by doing nothing. A test that filled the screen
  -- and looked at it is what caught that.
  local fill_pattern, fill_transparent = 0, false
  -- p8's pen: the colour a draw verb uses when the cart passes none, and
  -- its print cursor.
  local p8_pen = 6
  local p8_cx, p8_cy = 0, 0

  -- A p8 COLOUR argument is a byte: the low nibble draws; bit 7 picks the
  -- secret palette, which this port ships at indices 16-31 (SPEC.md 2.2);
  -- and, when a fill pattern is set, the high nibble is the colour the
  -- pattern's holes take -- unless the pattern's 0x0.8 bit says they are
  -- transparent. On a host with the console's fillp that is one call per
  -- shape; the older host keeps its transparent-pattern-draws-nothing.
  -- Drawing writes four bits (PICO-8's screen memory holds a nibble), so a
  -- draw colour or a draw-palette target is its low nibble whatever else the
  -- byte carries; only the SCREEN palette can name the secret sixteen, which
  -- this port ships at 16-31 (scol).
  local function pcol(c)
    return fl(c == nil and p8_pen or c) & 15
  end
  local function scol(c)
    c = fl(c or 0)
    if c >= 128 then return 16 + (c & 15) end
    return c & 15
  end
  local function shape_col(c)
    c = fl(c == nil and p8_pen or c)
    if fill_pattern ~= 0 and m_fillp ~= nil then
      m_fillp(fill_pattern, fill_transparent and -1 or ((c >> 4) & 15))
    end
    return c & 15
  end
  local function fill_skip()
    return fill_transparent and (m_fillp == nil or fill_pattern == 0xffff)
  end
  -- p8 prints an integral number without a fraction: 3, never 3.0. Lua's
  -- tostring says "3.0" for a float, and a cart that keys a table by
  -- `x..":"..y` or prints a score computed with `/` shows the difference.
  local mtype_ = math.type
  local function p8str(v)
    if mtype_(v) == "float" and v == mfloor(v) and v > -2147483648 and v < 2147483648 then
      return tostring(mfloor(v))
    end
    return tostring(v)
  end

  -- Every P8SCII picture character, as a global holding its own code. The
  -- porter renames a glyph in the cart's code to one of these, so a cart that
  -- passes a shading glyph to fillp() gets the number and one that uses a
  -- glyph as a VARIABLE gets a variable.
  for _c = 0x80, 0xff do
    _ENV["_p8g" .. _c] = _c
  end
  -- ...except the six BUTTONS, which stand for the button they name.
  _p8g139, _p8g145, _p8g148 = 0, 1, 2      -- left, right, up
  _p8g131, _p8g142, _p8g151 = 3, 4, 5      -- down, O, X

  local p8_cam_x, p8_cam_y = 0, 0
  function camera(cx, cy)
    p8_cam_x, p8_cam_y = fl(cx), fl(cy)
    m_camera(p8_cam_x, p8_cam_y)
  end
  -- p8 math over the sandboxed Lua math lib (the moy api only registers
  -- rnd/flr; a python cart gets abs/min/max from python builtins, a lua cart
  -- gets them here). p8 angles are TURNS (0..1) and sin is flipped (+y down).
  -- The whole turns go first, exactly, as moy_p8.c's p8_turn takes them.
  local mceil = math.ceil
  local function p8turn(t)
    t = (t or 0) * 1
    if t >= 1 or t <= -1 then t = t - (t < 0 and mceil(t) or mfloor(t)) end
    return t
  end
  function sin(t) return -msin(p8turn(t) * 6.283185307179586) end
  function cos(t) return mcos(p8turn(t) * 6.283185307179586) end
  local mabs = math.abs
  function flr(v) return mfloor(v or 0) end
  function abs(v) return mabs(v or 0) end
  -- p8 coerces nil to 0 in arithmetic, so `min(nil, 5)` is 0 there and an
  -- error in Lua. `dank_tomb` stops on its first frame otherwise, and the
  -- message has no line number in it -- the error is raised inside math.min,
  -- so there is nothing in the cart to point at.
  local mmin, mmax = math.min, math.max
  function min(a, b) return mmin(a or 0, b or 0) end
  function max(a, b) return mmax(a or 0, b or 0) end
  sqrt = math.sqrt
  function atan2(dx, dy) return matan(-(dy or 0), dx or 0) / 6.283185307179586 % 1 end
  function sgn(x) if (x or 0) < 0 then return -1 end return 1 end
  function mid(a, b, c) return max(min(a, b), min(max(a, b), c)) end
  -- The console's own where it has them. sqrt and ceil are absent on purpose:
  -- they are already math.sqrt and math.ceil with no wrapper to remove, and
  -- so is rnd, which would have to carry math.random's state to move.
  if __moy_flr ~= nil then
    flr, abs = __moy_flr, __moy_abs
    min, max, mid, sgn = __moy_min, __moy_max, __moy_mid, __moy_sgn
    sin, cos, atan2 = __moy_sin, __moy_cos, __moy_atan2
  end

  function spr(n, x, y, w, h, fx, fy)
    local flip = (fx and 1 or 0) + (fy and 2 or 0)
    n = fl(n)
    x = fl(x)
    y = fl(y)
    w = w or 1
    h = h or 1
    if w == 1 and h == 1 then
      m_spr(n, x, y, -1, 1, flip)              -- transparency is palt state
    else
      for ty = 0, h - 1 do
        for tx = 0, w - 1 do
          local cx = fx and (w - 1 - tx) or tx
          local cy = fy and (h - 1 - ty) or ty
          m_spr(n + cx + cy * 16, x + tx * 8, y + ty * 8, -1, 1, flip)
        end
      end
    end
  end

  -- p8 rect/circ are OUTLINES and rectangles take the far corner
  -- PICO-8's INVERTED fills. `poke(0x5f34, 2)` arms the mode and the COLOUR
  -- asks for it with bits 0x1800.0000 (the manual, under CIRCFILL: "the circle
  -- is drawn inverted"); the verb then paints the COMPLEMENT of the shape --
  -- everything in the 128x128 screen it does NOT cover. `gift guardian` frames
  -- its snow globes with one, so drawn the ordinary way a solid disc lands on
  -- top of the house inside and the cart reads as missing its sprites.
  --
  -- The complement goes out through the same m_rect the shape would have used,
  -- so the console's camera, clip and fill pattern apply to it identically --
  -- which is why the spans are in SCREEN space plus the camera. libmoy's C
  -- does the same (moy_p8.c), and p8lib.moy holds the two to one answer.
  local function inverts(c)
    return peek(0x5f34) & 2 ~= 0 and c ~= nil and fl(c) & 0x1800 == 0x1800
  end
  local function inv_span(sx0, sy0, sx1, sy1, col)
    if sx1 < sx0 or sy1 < sy0 then return end
    m_rect(sx0 + p8_cam_x, sy0 + p8_cam_y,
           sx1 - sx0 + 1, sy1 - sy0 + 1, col)
  end
  function rectfill(x0, y0, x1, y1, c)
    if fill_skip() then return end
    x0 = fl(x0) y0 = fl(y0) x1 = fl(x1) y1 = fl(y1)
    if x1 < x0 then x0, x1 = x1, x0 end
    if y1 < y0 then y0, y1 = y1, y0 end
    if inverts(c) then
      local col = shape_col(c)
      local sx0, sy0 = x0 - p8_cam_x, y0 - p8_cam_y
      local sx1, sy1 = x1 - p8_cam_x, y1 - p8_cam_y
      inv_span(0, 0, 127, sy0 - 1, col)
      inv_span(0, sy1 + 1, 127, 127, col)
      inv_span(0, sy0, sx0 - 1, sy1, col)
      inv_span(sx1 + 1, sy0, 127, sy1, col)
      return
    end
    m_rect(x0, y0, x1 - x0 + 1, y1 - y0 + 1, shape_col(c))
  end
  function rect(x0, y0, x1, y1, c)
    if fill_skip() then return end
    x0 = fl(x0) y0 = fl(y0) x1 = fl(x1) y1 = fl(y1)
    if x1 < x0 then x0, x1 = x1, x0 end
    if y1 < y0 then y0, y1 = y1, y0 end
    m_rectb(x0, y0, x1 - x0 + 1, y1 - y0 + 1, shape_col(c))
  end
  function circfill(x, y, r, c)
    if fill_skip() then return end
    local cx, cy, r2 = fl(x), fl(y), fl(r)
    if inverts(c) then
      local col = shape_col(c)
      for sy = 0, 127 do
        local dy = sy + p8_cam_y - cy
        if r2 < 0 or dy < -r2 or dy > r2 then
          inv_span(0, sy, 127, sy, col)
        else
          -- moy_circ's own span: the largest s with s*s <= r*r - dy*dy, so
          -- the shape and its complement meet with no seam.
          local t, s = r2 * r2 - dy * dy, 0
          while (s + 1) * (s + 1) <= t do s = s + 1 end
          inv_span(0, sy, cx - s - p8_cam_x - 1, sy, col)
          inv_span(cx + s - p8_cam_x + 1, sy, 127, sy, col)
        end
      end
      return
    end
    m_circ(cx, cy, r2, shape_col(c))
  end
  function circ(x, y, r, c)
    if fill_skip() then return end
    m_circb(fl(x), fl(y), fl(r), shape_col(c))
  end
  -- SPEC.md 6 gives `print` fixed 8px glyphs -- TWICE the size p8 meant on a
  -- native 128px raster, and celeste's memorial letters its text at the p8
  -- 4px advance (8px glyphs smear into each other). So the port carries the
  -- PICO-8 system font ITSELF (Lexaloffle, released CC0; bitmaps read from
  -- fake-08's 0x5600 memory dump): chars 32..127 as 15-bit 3x5 glyphs at the
  -- true 4px advance / 6px line height, drawn through pix() -- pure spec
  -- verbs, portable to any conforming host.
  local m_pix = pix
  local P8_GLYPHS = {}
  do
    local hex = "00002092002d5f7d2f9f52a57adb000a224a292255d505d0140001c020001494"
             .. "7b6f749373e779a749ed79cf7bc949277bef49ef0410141044540e38151121a7"
             .. "636a5f787ad872783b5872f812f87a785f6874b834b85ae872485bf85b583b70"
             .. "1f7867505778387024b86b682f687f685aa879e87338324b44916926002a7000"
             .. "00225bef7aef624e7b6b72cf12cf7a4e5bed749734975aed72495b7f5b6b3b6e"
             .. "13ef676a5aef39ce24976b6d2f6d7f6d5aad79ed72a764d62492359303e07b50"
    for i = 0, 95 do
      P8_GLYPHS[i + 32] = tonumber(string.sub(hex, i * 4 + 1, i * 4 + 4), 16)
    end
  end
  local P8_WIDE = {}
  do
    local hex = "7f7f7f7f7f552a552a5541777f553e0000000000114411441108493e49081c3e"
             .. "7f3e1c367f7f3e081c2249221c1c1c7f0814083e7f415d00000000003e41555d"
             .. "3e7848080e0e0000000000081c3e1c0800000000490000000000081c7f3e367f"
             .. "3e083e7f0000000000003e410000081422410000000000007f007f007f555555"
             .. "5555"
    for i = 0, 25 do
      local rows, any = {}, false
      for r = 0, 4 do
        local v = tonumber(string.sub(hex, i * 10 + r * 2 + 1, i * 10 + r * 2 + 2), 16)
        rows[r] = v
        if v ~= 0 then any = true end
      end
      if any then P8_WIDE[128 + i] = rows end
    end
  end
  -- The button codes resolved to LETTERS at draw time, so every route agrees:
  -- a literal glyph the import rewrote, a `\151` escape it did not, chr(151),
  -- string.char, a concatenation built at runtime. The import-time rewrite is
  -- what makes the ported source readable; this is what makes it correct.
  local BTN_GLYPH = {[139] = 60, [145] = 62, [148] = 94, [131] = 118,
                     [142] = 65, [151] = 66}
  local sbyte = string.byte
  local m_p8print = __moy_p8print
  local sfind, ssub = string.find, string.sub
  function print(s, x, y, c)
    s = p8str(s)
    -- print(s) and print(s, c) take the cursor and advance it a line, as
    -- PICO-8 does (without its scrolling); the four-argument form is placed.
    if y == nil then
      c = x
      x, y = p8_cx, p8_cy
      p8_cy = p8_cy + 6
    end
    c = pcol(c)
    local lx = fl(x)
    if m_p8print ~= nil then
      -- The console draws the PICO-8 font itself (moy_p8.c): one call for the
      -- string instead of fifteen pix() calls a glyph.
      return m_p8print(s, lx, fl(y), c)
    end
    local cx, cy = lx, fl(y)
    -- P8SCII control codes, the subset carts print with (moy_p8.c has the
    -- same list): wide, tall, foreground, background, cursor nudges, repeat,
    -- tab, backspace, newline. Parameters are one base-36 character.
    local fg, bg, wide, tall, invert, tabw, rep = c, -1, 1, 1, false, 16, 1
    local ocol, obits, oonly, ofg = -1, 0, false, false
    -- THE FONT CELL, and the custom font at 0x5600 (Appendix A). The
    -- attributes reset every print, which is what makes 0x5f58..0x5f5b the
    -- place a cart sets them: bit 0 of 0x5f58 says the rest of that byte is
    -- meant, bit 7 turns the custom font on, and 0x5f59..0x5f5b carry the
    -- cell a nibble at a time (zero meaning "leave it"). The system cell is
    -- 4x6, and \014/\015 switch fonts mid-string.
    local font, fw, fw2, fh, fox, foy = false, 4, 8, 6, 0, 0
    local function font_cell()
      if not font then fw, fw2, fh, fox, foy = 4, 8, 6, 0, 0 return end
      local a0, a1, a2 = peek(0x5600), peek(0x5601), peek(0x5602)
      if a0 ~= 0 then fw = a0 end
      if a1 ~= 0 then fw2 = a1 end
      if a2 ~= 0 then fh = a2 end
      fox, foy = peek(0x5603), peek(0x5604)
      if fox > 127 then fox = fox - 256 end
      if foy > 127 then foy = foy - 256 end
    end
    -- A custom character's width adjustment, and whether it is lifted a
    -- pixel: one NIBBLE each from 0x5608 on, low nibble first, character 16 up.
    local FADJ = {[0] = 0, 1, 2, 3, -4, -3, -2, -1}
    local function font_adj(b)
      if b < 16 then return 0, 0 end
      local nib = peek(0x5608 + ((b - 16) >> 1))
      nib = ((b - 16) & 1 == 1) and (nib >> 4) or (nib & 15)
      return FADJ[nib & 7], (nib & 8 ~= 0) and 1 or 0
    end
    do
      local att = peek(0x5f58)
      if att & 1 ~= 0 then
        if att & 0x80 ~= 0 then font = true end
        if att & 0x04 ~= 0 then wide = 2 end
        if att & 0x08 ~= 0 then tall = 2 end
        if att & 0x20 ~= 0 then invert = true end
      end
      font_cell()
      local nib = peek(0x5f59)
      if nib & 15 ~= 0 then fw = nib & 15 end
      if nib >> 4 ~= 0 then fh = nib >> 4 end
      nib = peek(0x5f5a)
      if nib & 15 ~= 0 then fw2 = nib & 15 end
      nib = peek(0x5f5b)
      if nib & 15 ~= 0 then fox = nib & 15 end
      if nib >> 4 ~= 0 then foy = nib >> 4 end
    end
    local ODX = {-1, 0, 1, -1, 1, -1, 0, 1}
    local ODY = {-1, -1, -1, 0, 0, 1, 1, 1}
    local function digit(b)
      if b >= 48 and b <= 57 then return b - 48 end
      if b >= 97 and b <= 122 then return b - 87 end
      if b >= 65 and b <= 90 then return b - 55 end
      return 0
    end
    local function cell(w, h, col)
      for yy = 0, h - 1 do for xx = 0, w - 1 do m_pix(cx + xx, cy + yy, col) end end
    end
    local function dot(gx, gy, col, ox, oy)
      ox, oy = ox or 0, oy or 0
      for yy = 0, tall - 1 do for xx = 0, wide - 1 do
        m_pix(cx + ox + gx * wide + xx, cy + oy + gy * tall + yy, col)
      end end
    end
    local function walk(b, g, w, col, outline)
      local function emit(gx, gy)
        if outline then
          for i = 1, 8 do
            if (obits >> (i - 1)) & 1 == 1 then dot(gx, gy, col, ODX[i], ODY[i]) end
          end
        else
          dot(gx, gy, col)
        end
      end
      if font then
        -- 8 bytes a character from 0x5600, a row each, low bit on the left.
        -- Characters 0..15 are never drawn: their 128 bytes are the font's
        -- own attributes and the per-character adjustments.
        if b >= 16 then
          local base = 0x5600 + b * 8
          for r = 0, 7 do
            local v = peek(base + r)
            for k = 0, 7 do
              if (v >> k) & 1 == 1 then emit(k, r) end
            end
          end
        end
        return
      end
      if g and g ~= 0 then
        for p = 0, 14 do
          if (g >> p) & 1 == 1 then emit(p % 3, p // 3) end
        end
      elseif w then
        for r = 0, 4 do
          local v = w[r]
          for k = 0, 6 do
            if (v >> k) & 1 == 1 then emit(k, r) end
          end
        end
      end
    end
    local i, n = 1, #s
    while i <= n do
      local b = sbyte(s, i)
      i = i + 1
      if b >= 32 then
        b = BTN_GLYPH[b] or b
        local g = P8_GLYPHS[b]
        local w = P8_WIDE[b]
        local adv, up
        if font then
          local adj
          adj, up = font_adj(b)
          adv = ((b < 128 and fw or fw2) + adj) * wide
          if adv < 0 then adv = 0 end
        else
          adv, up = (w and 2 * fw or fw) * wide, 0
        end
        cx, cy = cx + fox, cy + foy - up
        for _ = 1, rep do
          local col = fg
          if invert then cell(adv, fh * tall, fg) col = bg < 0 and 0 or bg
          elseif bg >= 0 then cell(adv, fh * tall, bg) end
          if ocol >= 0 or ofg then walk(b, g, w, ofg and col or ocol, true) end
          if not oonly then walk(b, g, w, col, false) end
          cx = cx + adv
        end
        cx, cy = cx - fox, cy - foy + up
        rep = 1
      elseif b == 0 then
        break
      elseif b == 1 then rep = digit(sbyte(s, i) or 48) i = i + 1 if rep < 1 then rep = 1 end
      elseif b == 2 then bg = digit(sbyte(s, i) or 48) & 15 i = i + 1
      elseif b == 3 then cx = cx + digit(sbyte(s, i) or 48) - 16 i = i + 1
      elseif b == 4 then cy = cy + digit(sbyte(s, i) or 48) - 16 i = i + 1
      elseif b == 5 then
        cx = cx + digit(sbyte(s, i) or 48) - 16
        cy = cy + digit(sbyte(s, i + 1) or 48) - 16
        i = i + 2
      elseif b == 6 then
        local cmd = sbyte(s, i) or 0
        i = i + 1
        if cmd == 119 then wide = 2
        elseif cmd == 116 then tall = 2
        elseif cmd == 105 then invert = true
        elseif cmd == 45 then
          local off = sbyte(s, i) or 0
          i = i + 1
          if off == 119 then wide = 1 elseif off == 116 then tall = 1
          elseif off == 105 then invert = false
          elseif off == 111 then ocol, obits, oonly, ofg = -1, 0, false, false
          elseif off == 35 then bg = -1 end
        elseif cmd == 111 then                      -- \^o colour + two hex digits
          local oc = sbyte(s, i) or 48
          oonly, ofg = false, false
          if oc == 36 then ofg = true ocol = -1
          elseif oc == 33 then ofg = true oonly = true ocol = -1
          else ocol = digit(oc) & 15 end
          obits = (digit(sbyte(s, i + 1) or 48) << 4) | digit(sbyte(s, i + 2) or 48)
          i = i + 3
        elseif cmd == 35 then if bg < 0 then bg = 0 end
        elseif cmd == 103 then cx, cy = lx, fl(y)
        elseif cmd == 99 then cls(digit(sbyte(s, i) or 48) & 15) i = i + 1 cx, cy = lx, fl(y)
        elseif cmd == 106 then
          cx = digit(sbyte(s, i) or 48) * 4
          cy = digit(sbyte(s, i + 1) or 48) * 4
          i = i + 2
        elseif cmd == 115 then tabw = digit(sbyte(s, i) or 48) i = i + 1 if tabw < 1 then tabw = 16 end
        elseif cmd == 120 then fw = digit(sbyte(s, i) or 48) i = i + 1
        elseif cmd == 121 then fh = digit(sbyte(s, i) or 48) i = i + 1
        elseif cmd == 64 or cmd == 33 then
          -- RAW MEMORY WRITES: `\^@addrnnnn` pokes the nnnn bytes that follow
          -- to addr, `\^!addr` pokes ALL of them. A one-kilobyte cart keeps
          -- its sprite sheet in a string and unpacks it with one print
          -- (`loom valley`), and neither the bytes nor the command may reach
          -- the raster. Both parameters are four hex characters.
          local function hex4(at)
            return (digit(sbyte(s, at) or 48) & 15) << 12
                 | (digit(sbyte(s, at + 1) or 48) & 15) << 8
                 | (digit(sbyte(s, at + 2) or 48) & 15) << 4
                 | (digit(sbyte(s, at + 3) or 48) & 15)
          end
          local a, last = hex4(i), n
          i = i + 4
          if cmd == 64 then
            local cnt = hex4(i)
            i = i + 4
            if cnt < n - i + 1 then last = i + cnt - 1 end
          end
          while i <= last do
            poke(a, sbyte(s, i))
            a, i = a + 1, i + 1
          end
        elseif cmd == 100 or cmd == 114 then i = i + 1
        end
      elseif b == 7 then
        while i <= n and sbyte(s, i) ~= 32 do i = i + 1 end
      elseif b == 8 then cx = cx - fw * wide
      elseif b == 9 then cx = lx + ((cx - lx) // tabw + 1) * tabw
      elseif b == 10 then cx, cy = lx, cy + fh * tall
      elseif b == 11 then i = i + 1
      elseif b == 12 then fg = digit(sbyte(s, i) or 48) & 15 i = i + 1
      elseif b == 13 then cx = lx
      elseif b == 14 then font = true font_cell()
      elseif b == 15 then font = false font_cell()
      end
    end
    return cx
  end

  local m_pal = pal
  -- p8's pal() with no arguments resets BOTH palettes and the transparency
  -- (colour 0 transparent, the rest opaque); the console's resets one.
  local function p8_palt_default()
    m_palt()
    m_palt(0, true)
  end
  -- The SCREEN palette, pal(c0, c1, 1): p8 keeps it across frames (a cart
  -- sets its fade once and draws), the console resets draw state every
  -- frame -- so it is remembered here and re-applied at the top of _draw.
  local spal, spal_live = {}, false
  local function spal_set(c0, c1)
    spal[c0] = c1
    spal_live = true
    m_pal(c0, c1, 1)
  end
  local function spal_apply()
    if not spal_live then return end
    for i = 0, 15 do
      local v = spal[i]
      if v ~= nil and v ~= i then m_pal(i, v, 1) end
    end
  end
  function pal(a, b, p)
    if a == nil then m_pal() spal, spal_live = {}, false p8_palt_default() return end
    if type(a) == "table" then
      -- p8 0.2.0's TABLE form: a whole palette in one call. The KEY is the
      -- colour, masked to 0-15 like every colour argument -- so a plain array
      -- {a, b, c} maps colours 1, 2, 3 and a sixteenth entry wraps onto 0,
      -- which is how the manual's 16-entry example "re-colours the whole
      -- screen". It used to shift a plain array down by one (entry i onto
      -- colour i-1), a guess that no cart confirmed and two refuted: dungeons
      -- & diagrams keys its floor's 12 onto 1 and pico off road leaves 7 on
      -- 7, and both drew the wrong colour under the shift once the screen
      -- palette reached the canvas. floor()ing the key is still load-bearing.
      local screen = (b == 1)
      for k, v in pairs(a) do
        if type(k) == "number" and type(v) == "number" then
          if screen then spal_set(fl(k) & 15, scol(v))
          else m_pal(fl(k) & 15, pcol(v)) end
        end
      end
      return
    end
    if p == 1 then spal_set(fl(a) & 15, scol(b)) return end
    m_pal(fl(a) & 15, pcol(b))
  end
  -- palt(): p8's default is colour 0 transparent; palt(c, t) sets one;
  -- palt(bits) (0.2.0) sets all sixteen from a bitfield, bit 15 = colour 0.
  -- Transparency is STATE here rather than a colorkey on every spr, so
  -- `palt(0, false)` really does draw a sprite's black pixels.
  function palt(c, t)
    if c == nil then p8_palt_default() return end
    if t == nil then
      local bits = fl(c)
      m_palt()
      for i = 0, 15 do m_palt(i, (bits >> (15 - i)) & 1 == 1) end
      return
    end
    m_palt(fl(c) & 15, t and true or false)
  end
  function pset(x, y, c) m_pix(fl(x), fl(y), pcol(c)) end
  function pget(x, y) return m_pix(fl(x), fl(y)) end
  local m_line = line
  -- LINE(X0, Y0, [X1, Y1, [COL]]), and PICO-8's LINE STATE with it: the end
  -- of the last line is remembered, so LINE(X1, Y1) continues a polyline from
  -- it and LINE() with no arguments makes the next call only MARK the end
  -- without drawing. `loom valley` draws its whole terrain that way, and
  -- without the state every segment ran back to (0, 0).
  --
  -- LINE(COL) -- one argument -- is the colour, and resets the state with it.
  -- The manual documents 0, 2, 3, 4 and 5 arguments; this is the reading that
  -- makes zep's own `line(1) line(-20,20) ... line(198,20)` draw the figure
  -- his cart draws, and a lone number is a colour everywhere else here.
  local line_x, line_y, line_set = 0, 0, false
  function line(a, b, c1, d, e)
    if a == nil then line_set = false return end
    if b == nil then p8_pen = fl(a) & 0x8f line_set = false return end
    local x0, y0, x1, y1, col, draw
    if d == nil then                       -- LINE(X1, Y1, [COL]): continue
      x1, y1, col = fl(a), fl(b), c1
      x0, y0 = line_x, line_y
      draw = line_set
    else
      x0, y0, x1, y1, col = fl(a), fl(b), fl(c1), fl(d), e
      draw = true
    end
    line_x, line_y, line_set = x1, y1, true
    if draw and not fill_skip() then m_line(x0, y0, x1, y1, shape_col(col)) end
  end

  -- p8's sfx(n, channel, offset, length) is moy's argument for argument
  -- (SPEC.md 8.2): the part of an effect, n -1 stop and -2 release, and
  -- channel -2 stopping n everywhere.
  function sfx(n, ch, off, len)
    if n then
      m_sfx(fl(n), ch and fl(ch) or -1, off and fl(off) or 0, len and fl(len) or 0)
    end
  end
  local p8_song = false       -- the last music() started a song (stat 57)
  function music(n)
    -- p8 music(n) takes a PATTERN index; __music_map (baked per cart) maps the
    -- song starts to Moybyte track ids, nearest-lower for a mid-song index.
    if n then p8_song = n ~= -1 end
    if n == -1 then m_music_stop()
    elseif n then
      local t = mm and mm[n]
      if t == nil and mm then
        for k = n, 0, -1 do
          if mm[k] ~= nil then t = mm[k] break end
        end
      end
      m_music(t or 0)
    end
  end
  -- p8's pause menu, on the console's (SPEC.md 9; nil on a host before
  -- format level 5). p8's forms the console's verb does not have: bits past
  -- the index mask buttons, a label alone keeps the row's callback, and
  -- inside a callback no index means the row that was chosen.
  local menu_fn, menu_at = {}, nil
  function menuitem(i, label, fn)
    i = i and fl(i) & 0xff or menu_at
    if m_menuitem == nil or i == nil or i < 1 or i > 5 then return end
    if label == nil and fn == nil then
      menu_fn[i] = nil
      m_menuitem(i)
      return
    end
    fn = fn or menu_fn[i] or function() end
    menu_fn[i] = fn
    if label ~= nil then
      m_menuitem(i, p8str(label), function()
        menu_at = i
        menu_fn[i](112)
        menu_at = nil
      end)
    end
  end

  -- p8 table verbs. all() tolerates deleting the CURRENT item mid-loop
  -- (celeste's foreach(objects, ...) destroys objects while iterating).
  -- add takes an optional INDEX and del ANSWERS with what it removed, and a
  -- nil table is a no-op rather than an error in either -- all three are p8's
  -- and all three are load-bearing. `libryinth` calls add(et, e) before `et`
  -- exists, then builds a hand with `add(e.books, del(E, rnd(E)))`, which
  -- adds nil for as long as del answers nothing; `terra` inserts at
  -- `pos or #inventory+1`.
  function add(t, v, i)
    if t == nil then return nil end
    local n = #t
    if i == nil or i > n then t[n + 1] = v return v end
    if i < 1 then i = 1 end
    for k = n, i, -1 do t[k + 1] = t[k] end
    t[i] = v
    return v
  end
  function del(t, v)
    if t == nil then return nil end
    for i = 1, #t do
      if t[i] == v then return tremove(t, i) end
    end
    return nil
  end
  function all(t)
    -- p8's all(nil) is an empty loop, not an error. Carts lean on it for
    -- "iterate this list if there is one", and `dank_tomb` stops on its first
    -- frame without it.
    if t == nil then return function() return nil end end
    local i = 0
    local v
    return function()
      if t[i] == v then i = i + 1 end
      v = t[i]
      return v
    end
  end
  function foreach(t, f) for v in all(t) do f(v) end end
  function count(t, v)
    if t == nil then return 0 end
    if v == nil then return #t end
    local n = 0
    for i = 1, #t do if t[i] == v then n = n + 1 end end
    return n
  end
  function deli(t, i)
    if t == nil then return nil end
    if i == nil then i = #t end
    local v = t[i]
    table.remove(t, i)
    return v
  end
  -- The console's own, where it has them (moy_p8.c). all()'s iterator is the
  -- one that pays: a Lua closure costs a VM re-entry per element, and it was
  -- half of one measured cart's Lua time. Same delete tolerance, in C.
  if __moy_all ~= nil then
    all, foreach = __moy_all, __moy_foreach
    add, del, deli, count = __moy_add, __moy_del, __moy_deli, __moy_count
  end

  -- p8 INDEXES STRINGS: `s[i]` is the i-th character, and `#s` its length.
  -- Lua gives strings a metatable whose __index is the string library, so
  -- `s[1]` is nil there and a cart reading its own packed data byte by byte
  -- gets nil and stops. Two of twelve measured carts do exactly that -- one
  -- unpacking sprites from a string, one measuring text width.
  do
    local smeta = getmetatable("")
    if smeta then
      local slib = smeta.__index
      smeta.__index = function(str, k)
        if type(k) == "number" then
          if k < 0 then k = #str + k + 1 end
          return string.sub(str, k, k)
        end
        return slib[k]
      end
    end
  end
  sub = string.sub
  function tostr(v, hex)
    if hex and mtype_(v) ~= nil then
      return string.format("0x%04x.%04x", (fl(v)) & 0xffff, mfloor((v % 1) * 65536))
    end
    return p8str(v)
  end
  -- rnd(t) on a TABLE returns a random ELEMENT of it (p8 0.2.0), which is not
  -- a variant of the numeric form -- it is a different verb wearing the same
  -- name, and carts use it for exactly the kind of pick-one that appears in
  -- every update: `rnd(spawn_points)`. Without it the cart dies on arithmetic
  -- against a table the first time that line runs.
  function rnd(n)
    if type(n) == "table" then
      local c = #n
      if c == 0 then return nil end
      return n[mrandom(c)]
    end
    return mrandom() * (n or 1)
  end

  -- THE CLOCK. PICO-8 counts SECONDS since the cart started; the console's
  -- time() counts MILLISECONDS. Both p8 names, because carts use either, and
  -- `time` shadows the console's deliberately -- inside a ported cart, p8
  -- semantics are the correct ones. Getting this wrong does not crash, it runs
  -- everything time-based a thousand times too fast, which is why it was
  -- reported as "differs" rather than "missing".
  local m_time = time
  function t() return m_time() / 1000 end
  time = t

  -- STRING HELPERS. Real Lua 5.4 has every one of these under another name, so
  -- these are renames rather than implementations -- except split(), which is
  -- PICO-8's own and has no stdlib twin.
  -- The six button codes agree with what the IMPORT does to the same glyph in
  -- a literal: a cart that builds its legend with chr(151) must not get a
  -- different answer from one that typed the character.
  local BTN_CHR = {[139] = "<", [145] = ">", [148] = "^", [131] = "v",
                   [142] = "A", [151] = "B"}
  function chr(...)
    local n = select("#", ...)
    if n == 1 then
      local c = ...
      local b = BTN_CHR[c]
      if b then return b end
    end
    return string.char(...)
  end
  function ord(s, i, n)
    if s == nil or s == "" then return nil end
    if n then return string.byte(s, i or 1, (i or 1) + n - 1) end
    return string.byte(s, i or 1)
  end
  function tonum(v)
    if type(v) == "number" then return v end
    return tonumber(v)
  end
  if __moy_tonum ~= nil then tonum = __moy_tonum end
  -- split(s, [sep], [convert]) -- sep defaults to ",", a NUMBER sep cuts fixed
  -- width chunks, and numeric-looking parts become numbers unless told not to.
  function split(s, sep, num)
    local out = {}
    if s == nil then return out end
    s = tostring(s)
    if num == nil then num = true end
    local function keep(part)
      out[#out + 1] = num and (tonumber(part) or part) or part
    end
    if type(sep) == "number" then
      -- FLOORED, and bounded by the subject: a fractional or infinite width
      -- used to reach string.sub as a float and error on the first chunk,
      -- which is neither PICO-8's answer nor an answer at all. NaN is no
      -- chunks -- what the `for` already does for all but a 1-char subject.
      local step = sep < 1 and 1 or mfloor(sep)
      if step ~= step then return out end
      if #s > 0 and step > #s then step = #s end
      for i = 1, #s, step do keep(string.sub(s, i, i + step - 1)) end
      return out
    end
    sep = sep or ","
    if sep == "" then sep = "," end
    local i = 1
    while true do
      local j = string.find(s, sep, i, true)
      if j then keep(string.sub(s, i, j - 1)) else keep(string.sub(s, i)) break end
      i = j + #sep
    end
    return out
  end
  -- A cart's data tables are written in split(), and the carts that rebuild
  -- one inside the frame spend real time here: on the interpreter-bound
  -- boards the C verb is worth 15% of `moss moss`'s frame (#66, #67).
  if __moy_split ~= nil then split = __moy_split end

  -- OVAL / OVALFILL. PICO-8 draws an ellipse in a BOUNDING BOX (x0,y0 to
  -- x1,y1); the console has circles and no ellipse. Midpoint ellipse, four-way
  -- symmetric, so it is the same pixels PICO-8 draws rather than a scaled
  -- circle. Found by a cart dying on it -- and it was not even in the gap
  -- table, so the import said nothing and the crash was the first news.
  local function _oval(x0, y0, x1, y1, col, fill)
    x0, y0, x1, y1 = flr(x0), flr(y0), flr(x1), flr(y1)
    if x1 < x0 then x0, x1 = x1, x0 end
    if y1 < y0 then y0, y1 = y1, y0 end
    local a, b = (x1 - x0) / 2, (y1 - y0) / 2
    local cx, cy = x0 + a, y0 + b
    local prev
    for dy = 0, flr(b) do
      local dx = a
      if b > 0 then dx = a * sqrt(1 - (dy * dy) / (b * b)) end
      dx = flr(dx + 0.5)
      if fill then
        -- ONE SPAN PER ROW. The console's rect is (x, y, W, H) and FILLED --
        -- not PICO-8's two corners, which is what the shim's own rect() above
        -- converts for. Passing corners here drew a rectangle with a rounded
        -- top instead of an ellipse, on a cart, visibly.
        local w = dx * 2 + 1
        m_rect(flr(cx - dx), flr(cy - dy), w, 1, col)
        if dy > 0 then m_rect(flr(cx - dx), flr(cy + dy), w, 1, col) end
      else
        pset(cx - dx, cy - dy, col) pset(cx + dx, cy - dy, col)
        pset(cx - dx, cy + dy, col) pset(cx + dx, cy + dy, col)
        -- join the runs so a wide ellipse's flanks have no gaps
        if prev and prev - dx > 1 then
          for d = dx, prev do
            pset(cx - d, cy - dy, col) pset(cx + d, cy - dy, col)
            pset(cx - d, cy + dy, col) pset(cx + d, cy + dy, col)
          end
        end
      end
      prev = dx
    end
  end
  -- The console's own kernel where it has one (SPEC.md 6); the row-by-row Lua
  -- above on a host that predates it.
  local function _oval_box(x0, y0, x1, y1)
    x0, y0, x1, y1 = fl(x0), fl(y0), fl(x1), fl(y1)
    if x1 < x0 then x0, x1 = x1, x0 end
    if y1 < y0 then y0, y1 = y1, y0 end
    return x0, y0, x1 - x0 + 1, y1 - y0 + 1
  end
  function oval(x0, y0, x1, y1, col)
    if m_ovalb == nil then _oval(x0, y0, x1, y1, col, false) return end
    if fill_skip() then return end
    local x, y, w, h = _oval_box(x0, y0, x1, y1)
    m_ovalb(x, y, w, h, shape_col(col))
  end
  function ovalfill(x0, y0, x1, y1, col)
    if m_oval == nil then _oval(x0, y0, x1, y1, col, true) return end
    if fill_skip() then return end
    local x, y, w, h = _oval_box(x0, y0, x1, y1)
    m_oval(x, y, w, h, shape_col(col))
  end

  -- The rest of PICO-8's surface that is plain Lua or plain arithmetic. None
  -- of these needed a console verb; they were simply never written down, so a
  -- cart calling one crashed with nothing said at import time.
  ceil = math.ceil
  function srand(x) return mrandomseed(flr(x or 0)) end
  -- COROUTINES: p8's names for Lua's own library, which SPEC.md 4.1 admits.
  -- Guarded, because a host on an older binding still nils it, and a
  -- nil-guarded alias is a nil call at the site instead of at load.
  if coroutine ~= nil then
    cocreate, coresume, costatus, yield = coroutine.create, coroutine.resume,
                                          coroutine.status, coroutine.yield
    coclose = coroutine.close
  end
  unpack = table.unpack
  function pack(...) return {n = select("#", ...), ...} end
  -- p8's run() RESTARTS the cart. There is no reload verb here, so the
  -- closest honest thing is the cart's own _init again -- which is what a
  -- game-over `run()` is reaching for. It does NOT reset globals the way a
  -- real restart does, and unlike p8's it RETURNS, so the rest of the caller
  -- still runs. Reported as approximated, not silently substituted.
  function run()
    if p8_init then p8_init() end
  end
  -- PICO-8's numbers are 16.16 fixed point and its bit verbs work on all 32
  -- bits, fraction included: `band(x, 0xffff.fffe)` drops the lowest
  -- fractional bit, `rotl(0x0.0001, k)` is a flag mask, `shr(x, 1)` halves
  -- 12.5 to 6.25. Two integers take the plain path. Anything with a fraction
  -- is done on the 32-bit fixed image and divided back -- EXACT whenever the
  -- value fits a float32's 24 bits, which fraction-packed flags and parsed
  -- decimals do (dank tomb, dungeons & diagrams), and lossy only for a full
  -- 32-bit packed word, which is the class the importer refuses. lua_Number is
  -- SINGLE precision here (LUA_32BITS), so never check these semantics against
  -- a 64-bit Lua -- it will agree where the shipped tiers do not.
  local mtype = math.type
  local function fx(v)
    if mtype(v) == "integer" then return v << 16 end
    local r = v * 65536
    if r >= 2147483648 or r < -2147483648 then
      -- past 16.16's range, which p8 cannot reach; wrap like it would (the
      -- low bits are already lost to float32 at this size)
      r = r - 4294967296 * mfloor(r / 4294967296)
      if r >= 2147483648 then r = r - 4294967296 end
    end
    return mfloor(r)
  end
  -- Back from the 32-bit image: an INTEGER when the fraction is clear (p8
  -- has one kind of number and prints 12, not 12.0 -- a cart that keys a
  -- table or a string by the result must see the same), a float otherwise.
  local function unfx(r)
    if r & 0xffff == 0 then return r // 65536 end
    return r / 65536
  end
  local function is_int(v) return mtype(v) == "integer" end
  function band(a, b)
    a, b = a or 0, b or 0
    if is_int(a) and is_int(b) then return a & b end
    return unfx(fx(a) & fx(b))
  end
  function bor(a, b)
    a, b = a or 0, b or 0
    if is_int(a) and is_int(b) then return a | b end
    return unfx(fx(a) | fx(b))
  end
  function bxor(a, b)
    a, b = a or 0, b or 0
    if is_int(a) and is_int(b) then return a ~ b end
    return unfx(fx(a) ~ fx(b))
  end
  -- No integer fast path on bnot, shl, shr or lshr, and that omission IS the
  -- difference. A complement and a right shift move bits ACROSS the point, so
  -- p8 answers a fraction where a plain integer operator cannot -- `~3` is
  -- -3.0000153 and `shr(3, 1)` is 1.5; a left shift runs bits off the TOP of
  -- the 32-bit image, so `shl(1, 15)` is -32768 where Lua says 32768. Only
  -- band/bor/bxor keep a fast path: two integers meeting in one of those three
  -- can neither reach the fractional half nor overflow.
  function bnot(a)
    return unfx(~fx(a or 0))
  end
  function shl(a, n)
    return unfx(fx(a or 0) << flr(n or 0))
  end
  function shr(a, n)                          -- ARITHMETIC, as PICO-8's is
    return unfx(fx(a or 0) // (1 << flr(n or 0)))
  end
  function lshr(a, n)
    return unfx((fx(a or 0) & 0xffffffff) >> flr(n or 0))
  end
  function rotl(a, n)
    n = flr(n or 0) % 32
    local v = fx(a or 0) & 0xffffffff
    return unfx(((v << n) | (v >> (32 - n))) & 0xffffffff)
  end
  function rotr(a, n)
    n = flr(n or 0) % 32
    local v = fx(a or 0) & 0xffffffff
    return unfx(((v >> n) | (v << (32 - n))) & 0xffffffff)
  end
  -- The console's own where it has them (moy_p8.c): the same fx/unfx, in C,
  -- so band's four Lua calls and three C ones become one.
  if __moy_band ~= nil then
    band, bor, bxor, bnot = __moy_band, __moy_bor, __moy_bxor, __moy_bnot
    shl, shr, lshr = __moy_shl, __moy_shr, __moy_lshr
    rotl, rotr = __moy_rotl, __moy_rotr
  end

  -- THE NATIVE BIT OPERATORS -- p8's `a|b`, `a<<b`, `~a`, under the names the
  -- porter emits. They ARE the nine verbs above, and that identity is the
  -- whole point: PICO-8 spells one lane two ways (the manual's "operator
  -- versions are also available"), so `x >> 1` and `shr(x, 1)` cannot answer
  -- differently. They were a second implementation once -- `flr()` on each
  -- operand and then Lua's own integer operator -- which floored away every
  -- fraction p8 keeps, made `>>` logical where p8's is arithmetic, and left
  -- the two lanes disagreeing about `shr(3, 1)`. See PICO8.md.
  --
  -- They keep their own NAMES because a cart may take `shr` or `band` for
  -- itself; the operator is still p8's. And because the assignment happens
  -- after the rebinding above, a console with moy_p8.c behind the verbs gets
  -- it behind the operators too, in one crossing.
  __p8_bor, __p8_band, __p8_bxor, __p8_bnot = bor, band, bxor, bnot
  __p8_shl, __p8_shr, __p8_lshr = shl, shr, lshr
  __p8_rotl, __p8_rotr = rotl, rotr

  -- NO COROUTINES, and the reason is worth stating where somebody will next
  -- reach for them: this IS real Lua 5.4, but the console opens only base,
  -- math, string and table (libmoy/moy_lua.c), so `coroutine` is not a global
  -- here. A shim of `cocreate = coroutine.create` therefore does not fall back
  -- to anything -- it fails while the shim itself is loading, taking the whole
  -- cart with it, which is how this was found. Opening the library is a
  -- one-line spec decision, not a porter one.

  -- sspr: the first eight arguments agree, and then they do not. PICO-8 takes
  -- two flip BOOLEANS where the console takes a colorkey and a flip BITMASK
  -- (1=h, 2=v), so a cart asking for a mirrored blit was passing `true` as a
  -- colour. dw/dh default to the source size, as PICO-8 lets them; colour 0 is
  -- transparent, the same convention spr() uses above.
  local m_sspr = sspr
  function sspr(sx, sy, sw, sh, dx, dy, dw, dh, fx, fy)
    local f = 0
    if fx then f = f + 1 end
    if fy then f = f + 2 end
    m_sspr(sx, sy, sw, sh, dx, dy, dw or sw, dh or sh, -1, f)
  end

  -- map + flags: the map DATA now ships as map.moymap (the console's own
  -- format -- editable, native-map()-able); build the fast Lua-side lookup
  -- from it ONCE at start via the console mget (captured before the p8 mget
  -- shadows it). __gff__ stays baked below the shim (flags have no moy home).
  -- ===================== the compatibility layer =====================
  -- p8 verbs that reach for a MACHINE the console does not have on its own:
  -- raw memory, machine counters, the cart ROM. Unbound, each is a nil call
  -- that stops the cart on the first frame it runs the line.
  --
  -- The rule here is: never crash, be honest where we can be, and be a
  -- harmless no-op where we cannot. The import report says which is which, so
  -- a cart that comes out looking wrong says so on the way in.

  -- MEMORY. A host carrying PICO-8's memory map in C (`__moy_poke` and its
  -- siblings: sheet, map, flags, draw palette, camera/clip and the SCREEN
  -- behind their PICO-8 addresses) gets every memory verb routed to it, one
  -- binding call per byte -- ~0.9us on the P4, ~1.5us on the S3 boards,
  -- against 8-13us for the sparse table below. Without it: 64K of SCRATCH,
  -- sparse -- a cart's own bookkeeping works exactly, a poke at hardware is
  -- remembered and affects nothing. (Routing only 0x2000 to the real map
  -- through THIS table was tried and reverted: `picooffroad` uses the region
  -- as free memory, and two stores in two encodings is the seam that broke.)
  local _mrd, _mwr
  if __moy_poke ~= nil then
    local cpeek, cpoke = __moy_peek, __moy_poke
    _mrd, _mwr = cpeek, cpoke
    -- Straight through, no wrapper: the C takes p8's multi-byte forms
    -- (peek(a, n) returns n results, poke(a, b1, b2, ...) writes a run) and
    -- reads a missing length as 0, which is all the Lua here ever added.
    peek, poke = cpeek, cpoke
    memcpy, memset = __moy_memcpy, __moy_memset
    if __p8_map_raw ~= nil then
      -- The map region as the CART stored it: the console's map dropped
      -- every cell 255 on the way in (SPEC.md 3.3), so put those bytes back
      -- and make the ROM snapshot match, before the cart's first frame.
      local raw, sub, tonum = __p8_map_raw, string.sub, tonumber
      local fixed = 0
      for i = 0, 4095 do
        local v = tonum(sub(raw, i * 2 + 1, i * 2 + 2), 16)
        if v ~= nil and v ~= cpeek(0x2000 + i) then cpoke(0x2000 + i, v) fixed = fixed + 1 end
      end
      if fixed > 0 and __moy_cstore ~= nil then __moy_cstore(0x2000, 0x2000, 0x1000) end
    end
  else
    local p8mem = {}
    _mrd = function(a) return p8mem[a] or 0 end
    _mwr = function(a, v)
      a = a & 0xffff
      if a < 0x8000 then p8mem[a] = v & 0xff end
    end
    function peek(a, n)
      a = fl(a)
      if n == nil or n <= 1 then return _mrd(a) end
      local out = {}
      for i = 0, fl(n) - 1 do out[i + 1] = _mrd(a + i) end
      return table.unpack(out)
    end
    function poke(a, ...)
      a = fl(a)
      local n = select("#", ...)
      for i = 1, n do _mwr(a + i - 1, fl(select(i, ...) or 0)) end
    end
    function memcpy(dst, src, len)
      dst, src, len = fl(dst), fl(src), fl(len or 0)
      if dst == src or len <= 0 then return end
      if dst < src then
        for i = 0, len - 1 do _mwr(dst + i, _mrd(src + i)) end
      else
        for i = len - 1, 0, -1 do _mwr(dst + i, _mrd(src + i)) end
      end
    end
    function memset(dst, val, len)
      dst, val, len = fl(dst), fl(val or 0), fl(len or 0)
      for i = 0, len - 1 do _mwr(dst + i, val) end
    end
  end
  function peek2(a) a = fl(a) local v = _mrd(a) | (_mrd(a + 1) << 8)
    if v >= 0x8000 then v = v - 0x10000 end return v end
  function poke2(a, v) a, v = fl(a), fl(v or 0) & 0xffff
    _mwr(a, v & 0xff) _mwr(a + 1, (v >> 8) & 0xff) end
  function peek4(a) a = fl(a)
    local v = _mrd(a) | (_mrd(a+1) << 8) | (_mrd(a+2) << 16) | (_mrd(a+3) << 24)
    return v / 65536.0 end
  function poke4(a, v) a = fl(a)
    local raw = fl((v or 0) * 65536) & 0xffffffff
    _mwr(a, raw & 0xff) _mwr(a+1, (raw>>8) & 0xff)
    _mwr(a+2, (raw>>16) & 0xff) _mwr(a+3, (raw>>24) & 0xff) end
  if __moy_peek2 ~= nil then
    peek2, poke2 = __moy_peek2, __moy_poke2
    peek4, poke4 = __moy_peek4, __moy_poke4
  end

  -- A LOOKUP-TABLE SPAN: a run of memory pushed through a table, which is how
  -- a cart tints a room or fades a screen. The porter folds the statement
  -- `for a=i,j do poke(a,peek(lut|peek(a))) end` into a call to this
  -- (p8_lua_port.fold_lut_span), so a screen's worth of it is one binding call
  -- instead of 8,192 x 3.
  --
  -- The LOOP IS THE REFERENCE, and it is right here: the C answers false for
  -- anything but three plain integers -- a float bound, a nil, a string -- so
  -- p8's own coercions are never transcribed twice, and every case the C
  -- declines runs the Lua the cart was written as.
  local function lut_span_lua(from, to, lut)
    for a = from, to do poke(a, peek(flr(lut) | flr(peek(a)))) end
  end
  local lut_span = rawget(_G, "__moy_lut_span")
  function __p8_lut_span(from, to, lut)
    if lut_span ~= nil and lut_span(from, to, lut) then return end
    return lut_span_lua(from, to, lut)
  end
  -- ...and where the machine can carry the DECLINE as well as the span, it
  -- takes the whole verb and this frame goes away. A cart that lights its
  -- screen this way calls it three hundred times a frame (`dank tomb`), so
  -- the Lua frame around a C call is itself the cost: __moy_p8_lut_span is a
  -- FACTORY, handed the loop above and returning a C closure that keeps it
  -- and calls it for everything it declines. The reference does not move --
  -- it is the same function either way, still the only place p8's coercions
  -- are written down (#66, #67).
  local lut_span_c = rawget(_G, "__moy_p8_lut_span")
  if lut_span_c ~= nil then __p8_lut_span = lut_span_c(lut_span_lua) end

  -- SAVE DATA is the one that can be honest all the way down: p8's 64 cartdata
  -- slots and the console's pmem are the same shape, so a cart's progress
  -- really does survive being closed.
  local m_pmem = pmem
  function cartdata(id) return true end
  function dget(i) i = fl(i) if i < 0 or i > 63 then return 0 end
    return m_pmem(i) or 0 end
  function dset(i, v) i = fl(i) if i < 0 or i > 63 then return end
    m_pmem(i, fl(v or 0)) end

  -- MACHINE COUNTERS. The ones with a real answer here get one; the rest read
  -- 0, which is what a cart's "cpu at 12%" HUD will show.
  -- stat() reads MACHINE COUNTERS, and the TYPE of the answer matters as much
  -- as the value: p8's string stats return strings and its boolean stats
  -- return booleans. Returning 0 for everything sent `terra` into
  -- `if stat(6) ~= "" then loadplayer(stat(6))` -- 0 is not "", so it tried to
  -- load a save that was the number zero, and the cart never came back.
  function stat(n, a)
    n = fl(n)
    if n == 4 or n == 6 or n == 31 then return "" end     -- clipboard, param,
                                                          -- keypress char
    if n == 30 or n == 120 or n == 121 then return false end
    if n == 28 then return false end                      -- key held (b, key)
    if n == 57 then return p8_song end                    -- music playing: until
                                                          -- music(-1), its end unseen
    if n >= 16 and n <= 26 then return -1 end             -- sfx/music channels
    -- THE MOUSE, off the console's own pointer (touch(): the glass on a board,
    -- a mouse on a desktop or in a browser). Latched once a tick beside the
    -- buttons, so three stat() reads in one frame cannot disagree.
    if n == 32 then return p8_mx end
    if n == 33 then return p8_my end
    if n == 34 then return p8_mb end
    return 0                                              -- cpu, memory, wheel,
                                                          -- date parts, the rest
  end

  -- fillp() is a DITHER PATTERN for the shape verbs. The console has one
  -- (SPEC.md 6); on a host that does not, the pattern is remembered and shapes
  -- come out flat.
  --
  -- The pattern's fractional 0.5 bit means "colour 1 is TRANSPARENT", and that
  -- half matters more than the dithering: carts fade between scenes by setting
  -- a transparent pattern and filling the whole screen (`picooffroad` every
  -- transition), so ignoring it turns each fade into a solid black screen.
  function fillp(p)
    p = p or 0
    if type(p) ~= "number" then p = tonumber(p) or 0 end
    fill_pattern = mfloor(p) & 0xffff
    fill_transparent = (p % 1) >= 0.5
    -- The console holds the pattern as draw state; a shape re-applies a live
    -- one before it draws (shape_col), so only the RESET needs saying now.
    if fill_pattern == 0 and m_fillp ~= nil then m_fillp() end
  end

  -- The sheet is a FILE here, not memory -- but a cart that reads it back
  -- needs to read what it wrote. `__p8_sheet` is baked in (only for carts
  -- that call these), so sget sees the real art and sset is visible to sget.
  -- What sset is NOT visible to is spr(), which keeps drawing the imported
  -- sheet; that is the part the report calls an approximation.
  local sheet = __p8_sheet
  local HEXD = "0123456789abcdef"
  function sget(x, y)
    if sheet == nil then return 0 end
    x, y = fl(x), fl(y)
    if x < 0 or x > 127 or y < 0 or y > 127 then return 0 end
    return tonumber(string.sub(sheet[y + 1], x + 1, x + 1), 16) or 0
  end
  function sset(x, y, c)
    if sheet == nil then return end
    x, y = fl(x), fl(y)
    if x < 0 or x > 127 or y < 0 or y > 127 then return end
    c = fl(c or 6) % 16
    local row = sheet[y + 1]
    sheet[y + 1] = string.sub(row, 1, x) .. string.sub(HEXD, c + 1, c + 1)
                   .. string.sub(row, x + 2)
  end
  if m_sget ~= nil then
    -- The console's own sheet verbs (SPEC.md 7.1): what sset writes is what
    -- spr draws, and the baked copy above is only for older hosts.
    function sget(x, y) return m_sget(fl(x), fl(y)) end
    function sset(x, y, c) m_sset(fl(x), fl(y), fl(c == nil and p8_pen or c)) end
  end
  if __moy_poke ~= nil then
    -- The sheet IS memory here (0x0000..0x1fff, two pixels a byte), so an
    -- sset is what spr() draws next frame -- the approximation above is gone.
    local cpeek, cpoke = __moy_peek, __moy_poke
    function sget(x, y)
      x, y = fl(x), fl(y)
      if x < 0 or x > 127 or y < 0 or y > 127 then return 0 end
      local b = cpeek(y * 64 + (x >> 1))
      if x & 1 == 1 then return b >> 4 end
      return b & 15
    end
    function sset(x, y, c)
      x, y = fl(x), fl(y)
      if x < 0 or x > 127 or y < 0 or y > 127 then return end
      c = fl(c or 6) % 16
      local a = y * 64 + (x >> 1)
      local b = cpeek(a)
      if x & 1 == 1 then cpoke(a, (b & 0x0f) | (c << 4))
      else cpoke(a, (b & 0xf0) | c) end
    end
  end
  -- There is no ROM to re-read, and no terminal behind a cart.
  if __moy_reload ~= nil then
    -- The cart ROM is the seeded memory image on a host with the C map, so
    -- reload() really does bring the art, the map and the flags back (and
    -- a partial reload(dst, src, len) fetches a slice, which is how a cart
    -- streams tracks or levels out of its own map data). cstore() writes the
    -- snapshot only; nothing persists to the cart file.
    local creload, ccstore = __moy_reload, __moy_cstore
    function reload(dst, src, len) creload(dst or 0, src or 0, len) end
    function cstore(dst, src, len) ccstore(dst or 0, src or 0, len) end
  else
    function reload(...) end
    function cstore(...) end
  end
  function printh(...) end
  function extcmd(...) end
  -- PICO-8's console commands are callable from cart code, and a cart that
  -- ships with its art already in its sprite sheet keeps the `import` that
  -- put it there (`octosnatch` imports "art.png" from _init). There is no
  -- editor and no host filesystem behind a cart here, so these do what the
  -- BBS player does with them: nothing. `ls` answers with an empty listing
  -- rather than nil, because a caller indexes what it returns.
  function import(...) end
  function export(...) end
  function folder(...) end
  function info(...) end
  function ls(...) return {} end
  -- FLIP, THE CART'S OWN FRAME BOUNDARY.
  --
  -- flip() is "show what I have drawn and give me the next frame", and a cart
  -- reaches for it two ways. It defines no _update at all and simply loops
  -- (`loom valley`), or it flips from inside one -- a dialogue box typing a
  -- letter a frame, a `while not btnp(4) do flip() end` waiting for the
  -- reader (`the last drop`). The second is not cosmetic: with flip() a no-op
  -- that loop never ends and the cart hangs the console.
  --
  -- So a cart that flips runs its frame inside a COROUTINE the console
  -- resumes once per tick, and flip() is the yield. A cart that never calls
  -- flip never enters it -- the porter reads that off the source and the
  -- driver below takes the plain path -- so nothing else pays for this.
  -- Does this cart call flip() at all? The writer answers it from the source
  -- and emits the global above this chunk's shim.
  local p8_flips = __p8_flips
  local p8_co
  local m_cocreate, m_coresume, m_costatus, m_yield, m_corunning =
        coroutine.create, coroutine.resume, coroutine.status,
        coroutine.yield, coroutine.running
  function flip()
    if p8_co ~= nil and m_corunning() == p8_co then m_yield() end
  end
  -- holdframe() asks PICO-8 to hold the NEXT flip until the frame is up. The
  -- console paces the cart already (SPEC.md 5), so the hold is the frame.
  function holdframe() end
  -- The cart's top level, when the porter had to defer it: each tab hands its
  -- own chunk over here instead of running it, and p8_body below runs them in
  -- tab order inside the coroutine -- which is the order and the scope PICO-8
  -- gives them, minus the hang.
  local p8_mains = {}
  function __p8_main(f) p8_mains[#p8_mains + 1] = f end
  -- p8's persistent draw colour, and its print cursor.
  function color(c) p8_pen = fl(c or 6) & 0x8f end
  function cursor(x, y, c) p8_cx, p8_cy = fl(x or 0), fl(y or 0)
    if c ~= nil then p8_pen = fl(c) & 0x8f end end

  local m_mget, m_mset = mget, mset
  local p8map = {}
  __p8_map = p8map                     -- the global name stays for tooling
  for y = 0, 63 do
    local base = y * 128
    for x = 0, 127 do
      local v = m_mget(x, y)
      p8map[base + x + 1] = (v and v >= 0) and v or 0
    end
  end

  -- mset writes BOTH stores. The console has mset, but map() above draws from
  -- the p8map copy built just now -- so a cart that wrote a cell and expected
  -- to see it drew the old one. Silent and wrong, which is the worse kind.
  function mset(x, y, v)
    x, y, v = flr(x or 0), flr(y or 0), v or 0
    if x >= 0 and x < 128 and y >= 0 and y < 64 then
      p8map[y * 128 + x + 1] = v
    end
    m_mset(x, y, v)
  end
  function mget(x, y)
    x = mfloor(x or 0)
    y = mfloor(y or 0)
    if x < 0 or x > 127 or y < 0 or y > 63 then return 0 end
    return p8map[y * 128 + x + 1]
  end
  if __moy_poke ~= nil then
    -- Memory is the truth on a host that has it: a cell poked at 0x2000 (or
    -- 0x1000, the shared rows) is the cell mget reads and map() draws.
    local cpeek, cpoke = __moy_peek, __moy_poke
    local function maddr(x, y)
      if y < 32 then return 0x2000 + y * 128 + x end
      return 0x1000 + (y - 32) * 128 + x
    end
    function mget(x, y)
      x, y = mfloor(x or 0), mfloor(y or 0)
      if x < 0 or x > 127 or y < 0 or y > 63 then return 0 end
      return cpeek(maddr(x, y))
    end
    function mset(x, y, v)
      x, y = mfloor(x or 0), mfloor(y or 0)
      if x < 0 or x > 127 or y < 0 or y > 63 then return end
      cpoke(maddr(x, y), v or 0)
    end
    -- The same walk in C, where the host has it: mget is on every collision
    -- probe and every drawn tile.
    if __moy_mget ~= nil then mget, mset = __moy_mget, __moy_mset end
  end
  function fget(n, f)
    local v = gff[mfloor(n or 0)] or 0
    if f == nil then return v end
    return (v >> f) & 1 == 1
  end
  function fset(n, f, v)
    n = mfloor(n or 0)
    if v == nil then gff[n] = mfloor(f or 0) & 0xff return end
    local bit = 1 << (mfloor(f) & 7)
    gff[n] = v and ((gff[n] or 0) | bit) or ((gff[n] or 0) & ~bit)
  end
  if m_fget ~= nil then
    -- The console carries the flags (flags.moyflags, SPEC.md 3.5): fget and
    -- fset are its own, and what fset writes is what map(..., layers) sees.
    function fget(n, f)
      n = fl(n)
      if f == nil then return m_fget(n) end
      return m_fget(n, fl(f))
    end
    function fset(n, f, v)
      n = fl(n)
      if v == nil then m_fset(n, fl(f)) else m_fset(n, fl(f), v and true or false) end
    end
  end
  if __moy_fget ~= nil then fget, fset = __moy_fget, __moy_fset end
  -- Flag-masked map: ONE native call when the host offers the C walk
  -- (moybyte's __moy_map_masked, #66 M0 -- the flags crossed once in the
  -- __gff__ block above; the quads ride the same batch the spr fast path
  -- stamps), else the Lua cell loop. The loop was 4.5ms of celeste's render
  -- on the interpreter-bound boards, measured by difference. Args are
  -- floored up front (p8 floors every API arg), so both lanes agree.
  local native_map = __moy_map_masked
  function map(celx, cely, sx, sy, cw, ch, mask)
    celx = mfloor(celx or 0)
    cely = mfloor(cely or 0)
    sx = mfloor(sx or 0)
    sy = mfloor(sy or 0)
    -- PICO-8's defaults are the WHOLE map (128 x 64 cells): `map()` is how a
    -- room cart draws the world under a camera. (16 x 16 here leaves every
    -- room but the first black -- petal quest.) The walk is then
    -- clipped to the 128 x 128 window the camera shows, so the default costs
    -- the cells on screen and not 8,192 a frame.
    cw = mfloor(cw or 128)
    ch = mfloor(ch or 64)
    mask = mask or 0
    local i0 = (p8_cam_x - sx) // 8
    local i1 = (p8_cam_x + 127 - sx) // 8
    if i0 > 0 then celx, sx, cw = celx + i0, sx + i0 * 8, cw - i0 i1 = i1 - i0 end
    if i1 + 1 < cw then cw = i1 + 1 end
    local j0 = (p8_cam_y - sy) // 8
    local j1 = (p8_cam_y + 127 - sy) // 8
    if j0 > 0 then cely, sy, ch = cely + j0, sy + j0 * 8, ch - j0 j1 = j1 - j0 end
    if j1 + 1 < ch then ch = j1 + 1 end
    if cw <= 0 or ch <= 0 then return end
    if native_map ~= nil
        and native_map(celx, cely, sx, sy, cw, ch, mask) then
      return
    end
    if m_fget ~= nil then
      -- The console's own masked walk (SPEC.md 7.2 layers), in C on every
      -- libmoy host; the Lua loop below is for one that predates it.
      m_map(celx, cely, cw, ch, sx, sy, -1, 1, mask)
      return
    end
    for cy = 0, ch - 1 do
      local rowb = (cely + cy) * 128
      for cx = 0, cw - 1 do
        local tile = p8map[rowb + celx + cx + 1] or 0
        if tile > 0 and (mask == 0
                         or ((gff[tile] or 0) & mask) ~= 0) then
          m_spr(tile, sx + cx * 8, sy + cy * 8, -1, 1, 0)
        end
      end
    end
  end

  -- ===================== the console's own p8 verbs ==================
  -- Where the host carries the PICO-8 machine (moy_p8.c), every draw verb
  -- above is ONE binding call instead of four to six: the Lua wrapper's work
  -- was never arithmetic, it was crossings -- fl() on each coordinate, fl()
  -- again inside pcol(), a fill-pattern check, then the console verb, each
  -- with a fixed cost the board pays whatever is on the other side. The C
  -- takes the cart's raw arguments and resolves p8's semantics from the
  -- machine's own state: the pen at 0x5f25, the cursor at 0x5f26, the fill
  -- pattern at 0x5f31, the palettes at 0x5f00/0x5f10, the camera and clip the
  -- console already holds. That is also why those bytes are the STATE now
  -- rather than the locals above: peek() and poke() of them agree with the
  -- verbs, which they could not while the truth was a Lua upvalue.
  --
  -- Per verb, so a host may offer some and not others, and the Lua above
  -- stays as the fallback for one that offers none.
  -- libmoy/test/p8lib.moy holds the two lanes to one answer.
  local function p8c(name) return rawget(_G, "__moy_p8_" .. name) end
  pset, pget = p8c("pset") or pset, p8c("pget") or pget
  line = p8c("line") or line
  rect, rectfill = p8c("rect") or rect, p8c("rectfill") or rectfill
  circ, circfill = p8c("circ") or circ, p8c("circfill") or circfill
  oval, ovalfill = p8c("oval") or oval, p8c("ovalfill") or ovalfill
  spr, sspr = p8c("spr") or spr, p8c("sspr") or sspr
  print = p8c("print") or print
  -- `\^1`..`\^9` SKIPS 1,2,4,8..256 frames mid-string (Appendix A): flip()
  -- spelled as text, and how `loom valley` presents a frame -- `?"\^1\^c"` is
  -- its whole flip-and-clear, IN THAT ORDER, so a printer that drew the
  -- string and flipped afterwards would present the cleared screen and the
  -- cart would render nothing. No printer can take it either, in Lua or in C:
  -- a skip is a yield. So the string is cut at each skip and handed over a
  -- piece at a time, and only a cart that flips carries the wrapper at all.
  if p8_flips then
    local p8_print, c_owns = print, p8c("print") ~= nil
    print = function(s, x, y, c)
      s = p8str(s)
      local at = 1
      while sfind(s, "\006", at, true) do
        local k = sfind(s, "\006", at, true)
        local d = sbyte(s, k + 1)
        if d ~= nil and d >= 49 and d <= 57 then
          -- The cursor form puts the head on the line the cursor is ON, and
          -- the rest carries on from where the head ended, in the pen colour
          -- it left behind (nil colour = the pen, on both printers).
          local py = y
          if py == nil then py = c_owns and peek(0x5f27) or p8_cy end
          local nx = p8_print(ssub(s, 1, k - 1), x, y, c)
          for _ = 1, 1 << (d - 49) do flip() end
          return print(ssub(s, k + 2), nx, py, nil)
        end
        at = k + 2
      end
      return p8_print(s, x, y, c)
    end
  end
  pal, palt, fillp = p8c("pal") or pal, p8c("palt") or palt, p8c("fillp") or fillp
  color, cursor = p8c("color") or color, p8c("cursor") or cursor
  sget, sset = p8c("sget") or sget, p8c("sset") or sset
  -- rnd and srand move TOGETHER or not at all: they are ONE generator, and a
  -- C rnd drawing from the machine's state while srand reseeded lmathlib's
  -- would leave a cart seeding something nothing reads -- the same level
  -- laid out differently every run, with nothing to point at. A cart that
  -- rebuilds its world from a seed each frame spends real time here: ~600
  -- calls a frame on low mem sky, 13% of its Lua (#66, #67).
  if p8c("rnd") ~= nil and p8c("srand") ~= nil then
    rnd, srand = p8c("rnd"), p8c("srand")
  end
  -- btn/btnp and the two latch hooks are one thing: the hold counters and the
  -- pending edges live in the machine or in the tables above, never half in
  -- each. The pacing rule is unchanged -- an edge latched once a console
  -- frame, cleared by the tick that consumes it, repeating after 15 cart
  -- ticks and then every 4.
  local p8_in_frame, p8_in_tick
  if p8c("btn") ~= nil then
    btn, btnp = p8c("btn"), p8c("btnp")
    p8_in_frame, p8_in_tick = p8c("input_frame"), p8c("input_tick")
  end
  -- The per-frame restore: p8's default transparency and its screen palette,
  -- which the machine keeps at 0x5f10 rather than in the table above. Tied to
  -- pal(), because that is what decides which of the two holds the fade.
  local p8_frame = (pal == p8c("pal")) and p8c("frame") or nil
  -- THE MAP TAKES THE WHOLE VERB, on every host that has it -- including one
  -- carrying its own native masked walk. Both walks are moy_spr per cell and
  -- cost the same, so what the C removes is not the walk but the WRAPPER
  -- above it: seven floors and the camera clip, 22 calls a frame on `dank
  -- tomb` (#66, #67).
  --
  -- The camera stays the shim's, and the coupling that used to move the two
  -- together is ONE-DIRECTIONAL. A C camera() with the Lua map() in play
  -- leaves that loop clipping against p8_cam_x/p8_cam_y, a copy nothing would
  -- update any more -- that is the pairing worth refusing. The other way
  -- round needs nothing: the C map clips against the CONSOLE's camera, which
  -- is exactly what camera() writes through m_camera, and is the more current
  -- of the two (a cart that pokes 0x5f28 moves it; the Lua copy it would
  -- not). Keeping camera() here also keeps the Lua map() above HONEST rather
  -- than quietly stale, which is what makes it a fallback worth having.
  if p8c("map") ~= nil then map = p8c("map") end

  -- The DRIVER's camera, taken here instead of read off _G every frame. A
  -- cart may hold the name itself -- `deep dark` keeps its scroll position in
  -- `camera = {x = 0, y = 0}` -- and that is ordinary PICO-8, where the
  -- per-frame reset belongs to the host and never goes through a Lua global.
  -- The cart's own `camera(x, y)` calls are its business either way; this is
  -- only the one call _draw owes the console.
  local p8_camera = camera

  -- THE MOUSE LATCH, once a tick beside the buttons, so three stat() reads in
  -- one frame cannot disagree. Gated on the cart's OWN enable bit (0x5f2d bit
  -- 0), which is p8's rule and which keeps a cart that never asks for a
  -- pointer to one peek a tick -- a single crossing, and the static answer the
  -- porter could give instead is not worth a second mechanism to save it.
  --
  -- The console has no wheel and no second or third button (`mouse()` reports
  -- the same), so stat(36) and bits 1-2 of stat(34) stay 0. `touch()` reads
  -- nil once a released finger's linger runs out (widgets.POINTER_LINGER_MS),
  -- which is the pointer going away: the buttons lift, the position stays.
  local m_peek = peek
  local function p8_mouse_tick()
    if m_peek(0x5f2d) & 1 == 0 then p8_mb = 0 return end
    local x, y, tapped, held = m_touch()
    if x == nil then
      p8_mx, p8_my, p8_mb = P8_MOUSE_AWAY, P8_MOUSE_AWAY, 0
      return
    end
    p8_mx, p8_my = fl(x), fl(y)
    p8_mb = (held or tapped) and 1 or 0
  end

  -- moybyte lifecycle -> the p8 one. The HOST paces the cart (SPEC.md 5):
  -- one `_update` call is one PICO-8 tick, at the rate the manifest declares
  -- (build_manifest reads it off the cart), catch-up and all, and `_draw`
  -- never runs before the first tick. The shim kept its own accumulator for
  -- as long as it could not verify the host was doing that; the spec now
  -- requires it of every host, so what is left here is the rename and
  -- PICO-8's button semantics.
  --
  -- A cart picks its rate by which function it DEFINES: `_update60` runs
  -- the game at 60, `_update` at 30, and a cart that defines both means the
  -- 60 (so does PICO-8). The FUNCTION is looked up every tick because a cart
  -- may reassign it -- a scene machine swapping its update for the next
  -- screen is ordinary p8 -- so caching it on frame one freezes any cart
  -- that defines it later, silently.
  --
  -- FALSE to start, and the cheap guard stays: PICO-8 never draws before its
  -- first update, and a cart may rely on it -- dank tomb creates its player
  -- light in _init and positions it in the first update, so a draw with no
  -- tick behind it indexed a nil position.
  local ticked = false
  -- The console resets camera/clip/pal/palt after every cart frame; re-park
  -- the p8 camera and restore p8's default transparency (colour 0) so a cart
  -- that trusts persistent draw state gets PICO-8's. The machine does all
  -- three in one call, screen palette included -- which it keeps at 0x5f10,
  -- so a memcpy fade there survives the frame too.
  local function p8_restore()
    p8_camera()
    if p8_frame then
      p8_frame()
    else
      p8_palt_default()
      spal_apply()
    end
  end
  function _init()
    -- A cart the porter deferred has not run its top level yet, and PICO-8
    -- calls _init AFTER that -- so p8_body below owns the call.
    if p8_init and p8_mains[1] == nil then p8_init() end
  end
  -- The flipping cart's frame, resumed once a tick. It yields `true` at the
  -- end of a COMPLETE tick and (from flip) nothing part-way through, which is
  -- what tells _draw whether the cart has already drawn this frame.
  local function p8_body()
    for i = 1, #p8_mains do p8_mains[i]() end
    if p8_mains[1] ~= nil and p8_init then p8_init() end
    while true do
      local tick = p8_update60 or p8_update
      if tick == nil then m_yield(true) end
      if tick then tick() end
      m_yield(true)
    end
  end
  local p8_mid = false                   -- the tick stopped on a flip
  function _update(dt)
    if p8_in_frame then                          -- the latch and the holds, in C
      p8_in_frame()
      p8_in_tick(false)
    else
      for i = 0, 5 do
        pending[i] = m_btnp(BTN[i]) and true or false
        hold[i] = m_btn(BTN[i]) and (hold[i] or 0) + 1 or 0
      end
    end
    p8_mouse_tick()
    if p8_flips then
      -- A cart that flips may draw from anywhere inside its tick, so the
      -- per-frame restore belongs here as well as in _draw.
      p8_restore()
      if p8_co == nil then p8_co = m_cocreate(p8_body) end
      if m_costatus(p8_co) ~= "dead" then
        local ok, done = m_coresume(p8_co)
        if not ok then error(done, 0) end
        p8_mid = not done
      end
    else
      local tick = p8_update60 or p8_update
      if tick then tick() end
    end
    ticked = true
  end
  -- A cart with NO update function draws every frame, as PICO-8 does: there
  -- is no tick for it to wait for. _update always runs first, so both names
  -- are resolvable by the time this reads them.
  function _draw()
    -- A tick that stopped on a flip has ALREADY presented its frame, and
    -- PICO-8 does not call _draw for it either.
    if p8_mid then return end
    if p8_draw and (ticked or not (p8_update60 or p8_update)) then
      p8_restore()
      p8_draw()
    end
  end
end
-- ============================== end shim =============================
'''


def music_map_lua(sections):
    """The baked {p8_pattern_start: moy_track} table the shim's music() reads."""
    starts = music_start_map(sections.get("music", []))
    if not starts:
        return "__music_map = nil"
    pairs = ", ".join("[%d]=%d" % (k, v) for k, v in sorted(starts.items()))
    return "__music_map = {%s}" % pairs


def data_tables_lua(sections, want_sheet=False, want_map_raw=False):
    """The cart's baked-in data, emitted BEFORE the shim so it can close over
    it as upvalues.

    `want_sheet` bakes the 128x128 sprite sheet in as text, which costs ~16KB
    of main.lua -- so it is only done for a cart that actually calls sget or
    sset. It is not a luxury for those: `terra` UNPACKS its graphics into the
    sheet with sset at load and then reads them back to generate its world, so
    with sset dropped its "scan down for solid ground" loop never terminated.
    Sixty million mget calls in, it was still looking.
    """
    lines = [music_map_lua(sections),
             "-- __gff__ (the map itself ships as map.moymap)",
             "__p8_gff = {}",
             "do",
             '  local gff = "' + gff_hex(sections) + '"',
             "  for i = 0, 255 do",
             "    __p8_gff[i] = tonumber(string.sub(gff, i * 2 + 1, i * 2 + 2), 16)",
             "  end",
             "  -- hosts with the native masked-map walk take the flags ONCE",
             "  -- (moybyte's __moy_map_flags, #66 M0); the Lua table above",
             "  -- stays -- fget reads it either way.",
             "  if __moy_map_flags ~= nil then __moy_map_flags(gff) end",
             "  -- A host that carries the flags on the console (SPEC.md 3.5)",
             "  -- but did not read flags.moyflags for this cart gets them",
             "  -- from here, once; a host that did reads the same bytes.",
             "  if fset ~= nil then",
             "    for i = 0, 255 do",
             "      if __p8_gff[i] ~= 0 then fset(i, __p8_gff[i]) end",
             "    end",
             "  end",
             "end",
              ""]
    if want_map_raw:
        # SPEC.md 3.3's map cannot hold cell 255 (tile+1 overflows the byte),
        # so a cart that reads its level data through the memory map would
        # see those bytes as 0 -- dank tomb keeps nine of them in 4 KB and
        # could not find its levels. The raw p8 bytes travel here and the shim
        # pokes the difference in at boot, then stores it to the ROM snapshot
        # so reload() brings the same bytes back.
        raw = [(r + "0" * 256)[:256] for r in sections.get("map", [])][:32]
        while len(raw) < 32:
            raw.append("0" * 256)
        lines.append("-- __map__ rows 0-31 as PICO-8 stores them, for the memory map")
        lines.append('__p8_map_raw = "' + "".join(raw) + '"')
        lines.append("")
    if want_sheet:
        rows = (gfx_to_kgfx(sections.get("gfx", [])) or "").split("\n")
        rows = [(r + "0" * 128)[:128] for r in rows][:128]
        while len(rows) < 128:
            rows.append("0" * 128)
        lines.append("-- __gfx__ as READABLE pixels, for sget/sset. spr() still")
        lines.append("-- draws sprites.moygfx, so an sset is visible to sget and")
        lines.append("-- not to the screen.")
        lines.append("__p8_sheet = {")
        for r in rows:
            lines.append('  "%s",' % r)
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


# Every global the shim defines for the game code. Order is cosmetic; the
# emitted block groups them a line at a time.
P8_API = ("btn btnp camera sin cos flr abs min max sqrt atan2 spr rectfill "
          "rect circfill circ print pal pset pget line sfx music menuitem "
          "add del all foreach count sub tostr sgn mid rnd mget fget map "
          # The gaps that were only ever a naming difference.
          "t time chr ord tonum split mset sspr "
          "oval ovalfill ceil srand deli unpack pack run "
          "cocreate coresume costatus yield coclose "
          # The compatibility layer -- these answer rather than stopping the
          # cart, and the report calls them approximations.
          "peek peek2 peek4 poke poke2 poke4 memcpy memset "
          "cartdata dget dset stat fillp sget sset fset "
          "reload cstore printh extcmd flip holdframe color cursor "
          "import export folder info ls "
          "band bor bxor bnot shl shr lshr rotl rotr").split()
# Note tostr/print above spell integral floats the p8 way; fx() is the 16.16
# image behind the bit verbs.


# --------------------------------------------------------------------------
# The import verdict: what a cart will do here, decided from its source
# --------------------------------------------------------------------------
#
# Three answers, in order of how much a person needs to hear them:
#
#   "refused"  the cart cannot run on this console -- it loads other carts,
#              packs its data in 16.16 fixed-point bit tricks, spins on
#              flip(), or draws in a screen mode there is no screen for.
#              A host refuses the import and says why, so nothing lands on
#              a shelf that cannot start.
#   "gaps"     it runs, and something will look or sound different: a
#              pause-menu entry, a machine counter reading zero, a sound
#              synthesised by poking sfx RAM. Import it, badge it, list them.
#   "runs"     nothing the scan knows about is in the way.
#
# Everything here is a pattern over the CONVERTED code, not an execution: a
# dry run can tell you a cart errored on frame one, and this cannot -- but
# this runs in a millisecond on every tier, with the cart's own words as the
# reason. Each rule exists because a corpus cart hit it (PICO8.md's table
# says which). A rule that matches nothing in the corpus was not added.

def _strip_lua(body):
    """The code with comments and string CONTENTS gone, so a pattern never
    fires on prose. Strings keep their quotes (a call shape survives), long
    brackets and long comments are removed whole.

    Appends SLICES, never characters: this runs on MicroPython in the browser
    importer, where a list with one entry per byte of a 100 KB cart is the
    allocation that fails."""
    out = []
    i = 0
    n = len(body)
    keep = 0                              # start of the slice not yet emitted
    while i < n:
        ch = body[i]
        if ch == "-" and body.startswith("--", i):
            out.append(body[keep:i])
            j = i + 2
            k = j
            while k < n and body[k] == "=":
                k += 1
            if body[j:j + 1] == "[" and body[k:k + 1] == "[":
                close = "]" + "=" * (k - j - 1) + "]"
                e = body.find(close, k)
                i = n if e < 0 else e + len(close)
            else:
                e = body.find("\n", j)
                i = n if e < 0 else e
            keep = i
            continue
        if ch == '"' or ch == "'":
            out.append(body[keep:i])
            j = i + 1
            while j < n and body[j] != ch and body[j] != "\n":
                if body[j] == "\\":
                    j += 1
                j += 1
            out.append(ch + ch)
            i = j + 1
            keep = i
            continue
        if ch == "[" and body[i + 1:i + 2] in ("[", "="):
            k = i + 1
            while k < n and body[k] == "=":
                k += 1
            if body[k:k + 1] == "[":
                out.append(body[keep:i])
                close = "]" + "=" * (k - i - 1) + "]"
                e = body.find(close, k)
                out.append('""')
                i = n if e < 0 else e + len(close)
                keep = i
                continue
        i += 1
    out.append(body[keep:n])
    return "".join(out)


def _call_sites(code, name):
    """The index just past the `(` of every `name(` call in `code`, at a word
    boundary and not a method or field (`x:name(`, `t.name(`). Hand-walked
    like _calls_verb, and for the same reason: this file runs on MicroPython,
    whose `re` has no lookbehind and no word boundary."""
    out = []
    i = 0
    n = len(name)
    while True:
        j = code.find(name, i)
        if j < 0:
            return out
        i = j + n
        prev = code[j - 1] if j > 0 else " "
        k = j + n
        while k < len(code) and code[k] in " \t":
            k += 1
        if not (_ident_char(prev) or prev in "._:") and code[k:k + 1] == "(":
            out.append(k + 1)


def _call_args(code, at):
    """The argument list of the call whose `(` precedes `at`, split at the
    commas of its own level; the text of each, stripped."""
    depth = 0
    args = []
    start = at
    i = at
    while i < len(code):
        ch = code[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                args.append(code[start:i].strip())
                return args
            depth -= 1
        elif ch == "," and depth == 0:
            args.append(code[start:i].strip())
            start = i + 1
        i += 1
    return args


def _num(text):
    """A numeric literal's value, or None: `0x5f2c`, `24364`."""
    t = text.strip().lower()
    try:
        if t.startswith("0x"):
            return int(t[2:].split(".")[0], 16)
        if t and t.replace(".", "", 1).isdigit():
            return int(float(t))
    except ValueError:
        pass
    return None


def _hex_addr_calls(code, verb):
    """Every first argument of `verb(` that is a number, as an int."""
    out = []
    for at in _call_sites(code, verb):
        args = _call_args(code, at)
        if args:
            v = _num(args[0])
            if v is not None:
                out.append(v)
    return out


def _count_of_16(expr):
    """Whether a shift COUNT is sixteen, give or take: `16`, `16-cache_bits`,
    `bits+16`. A TERM of the sum, which is what makes it a shift by sixteen --
    dank tomb's `shl(1, lw(0x70,x,y)/16)` has a sixteen in its count and shifts
    by a sixteenth of a word, which is not this class at all."""
    depth = 0
    term = []
    for ch in expr:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if depth == 0 and ch in "+-":
            if "".join(term).strip() == "16":
                return True
            term = []
        else:
            term.append(ch)
    return "".join(term).strip() == "16"


def _shifts_by_16(code):
    """A shift whose COUNT is 16 -- `>> 16`, `shr(x, 16)`, and the counts a
    decoder writes for real, `>>> 16-cache_bits`, `__p8_lshr(v, 16 - n)`.

    The count is an EXPRESSION, and reading it as the literal `16` is how this
    stopped firing on the cart the rule was written for. celeste 2's px9 writes
    `%src >>> 16-cache_bits`; once the native bit-operator rewrite turned every
    operator into a call, there was no `>>` left to find and no argument equal
    to "16", so the cart classified as "runs" and shipped -- every level
    decompressing to zeros, drawing an empty room with its clouds in it."""
    for op in (">>", "<<"):
        i = 0
        while True:
            j = code.find(op, i)
            if j < 0:
                break
            i = j + 2
            k = i
            while k < len(code) and code[k] in " \t":
                k += 1
            if code[k:k + 2] == "16" and not (code[k + 2:k + 3].isdigit()
                                             or code[k + 2:k + 3] == "."):
                return True
    for fn in ("shr", "shl", "lshr",
               _BIT_VERB[">>"], _BIT_VERB["<<"], _BIT_VERB[">>>"]):
        for at in _call_sites(code, fn):
            args = _call_args(code, at)
            if len(args) >= 2 and _count_of_16(args[1]):
                return True
    return False




def classify_body(body):
    """-> {"verdict": "runs"|"gaps"|"refused", "reasons": [...]}, from the
    CONVERTED cart code (what p8_lua_to_lua54 emits). Reasons are the
    sentences a host shows; the refusing ones come first."""
    code = _strip_lua(body)
    lines = code.split("\n")
    refused = []
    gaps = []

    # -- will not run --------------------------------------------------------
    if any(ln.lstrip().startswith("#include") for ln in lines):
        refused.append("it #includes another file, which does not travel with the cart")
    # PICO-8's load() swaps carts; a cart's own `board:load()` is not it.
    if not _defines_function(body, "load") and _call_sites(code, "load"):
        refused.append("it loads other carts (load) -- a multi-cart game; this console "
                       "runs one cart at a time")
    # The 16.16 class. A shift by sixteen is how a cart reads the integer
    # half of a packed 32-bit value, and it is FATAL when the cart is
    # unpacking its data that way (celeste 2's px9, nimudazus's bytecode) --
    # a decoder is a peek2/peek4/ord next to the shifts. Without one it is a
    # hash or a mask that comes out wrong, which is a gap, not a death.
    shifts = _shifts_by_16(code)
    decoder = bool(_call_sites(code, "peek2") or _call_sites(code, "peek4")
                   or _call_sites(code, "ord"))
    if shifts and decoder:
        refused.append("it unpacks its data with 16.16 fixed-point shifts that this "
                       "console's float numbers cannot reproduce")
    elif shifts:
        gaps.append("it shifts numbers by 16 bits, which loses the fixed-point precision "
                    "PICO-8 has; a hash or a mask may come out wrong")
    # Fractional hex constants and the bit verbs on them are exact -- the shim
    # works on the 16.16 image and the converter spells the literal's bit
    # pattern -- so they are not a gap. What stays out of reach is a full
    # 32-bit packed word: the shift-by-16 decoder above.
    # flip() is a REAL frame boundary here -- the shim runs a flipping cart's
    # frame inside a coroutine and yields -- so neither a cart that loops on
    # it nor one that flips mid-update has anything to report.
    for at in _call_sites(code, "poke"):
        args = _call_args(code, at)
        if len(args) >= 2 and _num(args[0]) == 0x5f2c:
            v = _num(args[1])
            if v is not None and v & 7:
                refused.append("it switches to a 64x64 or rotated screen mode (poke 0x5f2c) "
                               "this console has no screen for")
                break

    # -- runs, with gaps -----------------------------------------------------
    for verb in ("import", "export"):
        if _call_sites(code, verb) and not _defines_function(body, verb):
            gaps.append("%s() does nothing; the cart's art and sound are already "
                        "in it and there is no editor behind a game here" % verb)
    stat_sites = _call_sites(code, "stat")
    stat_ids = _hex_addr_calls(code, "stat")
    if stat_sites and not _defines_function(body, "stat") and (
            len(stat_ids) < len(stat_sites) or any(not 32 <= i <= 36 for i in stat_ids)):
        gaps.append("stat() reads zero: clock, CPU and audio counters are not measured")
    regs = []
    for v in ("poke", "poke2", "poke4", "memcpy", "memset"):
        regs.extend(_hex_addr_calls(code, v))
    if any(0x3100 <= a < 0x4300 for a in regs):
        gaps.append("it writes sound data into sfx/music memory at runtime; the imported "
                    "sounds play instead")
    if any(a == 0x5f2d for a in regs) or any(32 <= i <= 36 for i in stat_ids):
        gaps.append("it reads the mouse: the console's pointer drives stat(32)-(34), "
                    "but there is no wheel and no second or third button")
    if any(a in (0x5f54, 0x5f55) for a in regs):
        gaps.append("it remaps the sheet or screen (0x5f54/0x5f55); the remap is remembered, "
                    "not applied")
    if any(a in (0x5f5e, 0x5f5f) for a in regs):
        gaps.append("it uses bitplane masks (0x5f5e); the mask is remembered, not applied")
    # A custom font at 0x5600 is DRAWN (Appendix A), attributes and all, so a
    # cart that installs one has nothing to report.
    if _call_sites(code, "cstore"):
        gaps.append("cstore() writes a copy in memory; nothing is saved back to the cart file")
    if _call_sites(code, "serial"):
        gaps.append("serial() has nothing on the other end")
    if any(len(a) >= 3 and a[2] == "2"
           for a in (_call_args(code, at) for at in _call_sites(code, "pal"))):
        gaps.append("the secondary palette (pal(..., 2)) is treated as the draw palette")

    if refused:
        return {"verdict": "refused", "reasons": refused + gaps}
    if gaps:
        return {"verdict": "gaps", "reasons": gaps}
    return {"verdict": "runs", "reasons": []}


def classify(sections):
    """The verdict for parsed cart `sections` (p8_import.read_p8), computed
    BEFORE anything is written, so a host can refuse without a trace."""
    return classify_body(p8_lua_to_lua54(sections.get("lua", [])))


def _calls_verb(body, name):
    """`name(` in the body at a word boundary."""
    i = 0
    n = len(name)
    while True:
        j = body.find(name, i)
        if j < 0:
            return False
        i = j + n
        prev = body[j - 1] if j > 0 else " "
        k = j + n
        while k < len(body) and body[k] in " \t":
            k += 1
        if not (_ident_char(prev) or prev in "._:") and body[k:k + 1] == "(":
            return True


def _frame_skips(body):
    r"""`\^1`..`\^9` in a printed string: the P8SCII spelling of a flip.

    The escape converter has already turned `\^` into the control byte's
    three-digit form (Appendix A), so this reads the CONVERTED body."""
    return re.search(r"\\006[1-9]", body) is not None


def _own_loop(body):
    """True when the cart drives its OWN frames rather than the console's.

    PICO-8 runs a cart's top level to completion and only then starts calling
    _update/_draw, so a cart that defines neither and flips is not waiting for
    a frame loop -- it IS one. That code cannot run where the porter puts it:
    main.lua's chunk would never return and the cart would hang before the
    console saw a frame (`loom valley`). The writer hands every tab's top
    level to __p8_main instead, and the shim runs them inside the coroutine
    flip() yields from."""
    if any(_defines_function(body, n)
           for n in ("p8_update", "p8_update60", "p8_draw")):
        return False
    return _calls_verb(body, "flip") or _frame_skips(body)


def _defines_function(body, name):
    """`function NAME(` anywhere in `body`, at a keyword/identifier boundary."""
    i = 0
    n = len(body)
    while True:
        j = body.find("function", i)
        if j < 0:
            return False
        i = j + 8
        if j > 0 and (_ident_char(body[j - 1]) or body[j - 1] in ".:"):
            continue                      # the tail of a longer word
        k = j + 8
        while k < n and body[k] in " \t\r\n":
            k += 1
        if k == j + 8:                    # `function` and the name must part
            continue
        if not body.startswith(name, k):
            continue
        k += len(name)
        if k < n and _ident_char(body[k]):
            continue                      # a LONGER name that starts with ours
        while k < n and body[k] in " \t\r\n":
            k += 1
        if body[k:k + 1] == "(":
            return True


def _assigns_global(body, name):
    """`NAME =` (not `==`) or `NAME,` where NAME opens a line."""
    n = len(body)
    ln = len(name)
    i = 0
    while True:
        j = body.find(name, i)
        if j < 0:
            return False
        i = j + ln
        k = j
        while k > 0 and body[k - 1] in " \t":
            k -= 1
        if k != 0 and body[k - 1] != "\n":
            continue                      # something else opened this line
        e = j + ln
        if e < n and _ident_char(body[e]):
            continue                      # a LONGER name that starts with ours
        while e < n and body[e] in " \t\r\n":
            e += 1
        if body[e:e + 1] == ",":
            return True
        if body[e:e + 1] == "=" and body[e + 1:e + 2] != "=":
            return True


# -- the cart's TABS, as its files --------------------------------------------
#
# PICO-8 keeps a cart's code in numbered TABS, separated in the file by a line
# that is exactly `-->8`, and its editor shows them as a row of numbers. That
# is where the author put the cart's structure -- dungeons_and_diagrams opens
# its four at `--menu`, `--tutorial`, `--board`, `--puzzles list` -- and a port
# that flattens them into one main.lua throws it away: five hundred lines as
# one scroll with four stray comments in it.
#
# So a tab becomes a SOURCE (SPEC.md 4): one file per tab, in tab order, tab 0
# being main.lua. It works because a PICO-8 cart's top-level names are GLOBALS
# by construction -- p8 Lua has no module scope to hide them in, and a tab
# writes `board = {}` -- so they cross a chunk boundary exactly as the shim's
# ninety-six already do.
#
# WHERE IT WOULD NOT WORK THE TABS STAY IN ONE FILE, because PICO-8 joins its
# tabs back into ONE chunk before it parses them, and three things that are
# legal there do not survive being cut:
#
#   * a top-level `local` in one tab that a later tab reads. Separate chunks
#     make that a nil -- silently, on the first frame that touches it, in code
#     the author did write. This is the one that must be CAUGHT rather than
#     reported.
#   * a top-level `goto` and its label in different tabs (Lua refuses to
#     compile it -- loud, but still a cart that does not open).
#   * a long string or long comment holding a line that reads `-->8`: PICO-8
#     splits for DISPLAY and joins to run, so the string is whole there and
#     would be halved here.
#
# `tab_files` is the whole decision and it returns the reason when it declines,
# so the import report can say which of the three it was.
P8_TAB_MARK = "-->8"

# Names a tab may not take: what the porter and the console already write into
# a cart folder. `perf.lua` is the moybyte perf wrapper (tools/gen_p8_ports.py),
# listed here because the collision would only show up when a corpus cart was
# regenerated months later.
_RESERVED_NAMES = ("main.lua", "p8.lua", "perf.lua", "manifest.json",
                   "config.json", "sprites.moygfx", "map.moymap",
                   "flags.moyflags", "sounds.json")


def _long_carry(line, carry):
    """The long-bracket closer `line` leaves us still waiting for, or None.

    Only LONG brackets can carry across a line: Lua's short strings and short
    comments end at the newline, so nothing else can put a `-->8` line inside
    a token. `carry` is what we were already waiting for when the line began."""
    i = 0
    n = len(line)
    while i < n:
        if carry is not None:
            j = line.find(carry, i)
            if j < 0:
                return carry
            i = j + len(carry)
            carry = None
            continue
        ch = line[i]
        if ch == "-" and line.startswith("--", i):
            lv = _long_open(line, i + 2)
            if lv < 0:
                return None               # a short comment: the line ends here
            carry = "]" + "=" * lv + "]"
            i = i + 2 + lv + 2
            continue
        if ch == "[":
            lv = _long_open(line, i)
            if lv >= 0:
                carry = "]" + "=" * lv + "]"
                i = i + lv + 2
                continue
        if ch == '"' or ch == "'":
            q = ch
            i += 1
            while i < n:
                if line[i] == "\\":
                    i += 1
                elif line[i] == q:
                    break
                i += 1
        i += 1
    return carry


def _tab_cuts(lines):
    """`(cuts, unsafe)` -- the indices of the `-->8` lines, and whether one of
    them sat inside a long string or long comment (see P8_TAB_MARK)."""
    cuts = []
    unsafe = False
    carry = None
    for idx in range(len(lines)):
        line = lines[idx]
        if line.strip() == P8_TAB_MARK:
            if carry is None:
                cuts.append(idx)
            else:
                unsafe = True
        carry = _long_carry(line, carry)
    return cuts, unsafe


def _words(code):
    """`(index, word)` for every identifier and keyword in `code`.

    A generator, not a list: a hundred-kilobyte cart is fifteen thousand words
    and this file runs in the browser's MicroPython, where the module header's
    rule about per-byte lists is about exactly this kind of convenience."""
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if ch == "_" or ch.isalpha():
            j = i
            while j < n and _ident_char(code[j]):
                j += 1
            yield i, code[i:j]
            i = j
            continue
        if ch.isdigit():                  # skip a number whole: `0x1f`, `1e5`
            while i < n and (_ident_char(code[i]) or code[i] == "."):
                i += 1
            continue
        i += 1


# `elseif` carries a `then` that opens nothing, which is why it is subtracted
# rather than ignored.
_BLOCK_OPEN = ("function", "do", "then", "repeat")
_BLOCK_CLOSE = ("end", "until")


def _top_level(code):
    """`(locals, labels, gotos)` at CHUNK level in `code` (comment- and
    string-stripped).

    Chunk level is the only depth a file boundary changes: inside a function or
    a block, a `local` and a `goto`'s label are already whole. Depth is counted
    over keywords, which is the reading that survives minified cart code."""
    locals_ = []
    labels = []
    gotos = []
    depth = 0
    pend = None
    for i, w in _words(code):
        if pend == "goto":
            pend = None
            gotos.append(w)
            continue
        if pend == "local":
            pend = None
            if depth == 0:
                if w == "function":
                    pend = "localfunc"
                    continue
                locals_.extend(_name_list(code, i))
            continue
        if pend == "localfunc":
            pend = None
            if depth == 0:
                locals_.append(w)
            continue
        if w in _BLOCK_OPEN:
            depth += 1
        elif w in _BLOCK_CLOSE:
            depth -= 1
            if depth < 0:
                depth = 0                 # unbalanced source: stay at the top
        elif w == "elseif":
            depth -= 1
        elif w == "local":
            pend = "local"
        elif w == "goto":
            if depth == 0:
                pend = "goto"
        elif depth == 0 and code[i - 2:i] == "::":
            labels.append(w)
    return locals_, labels, gotos


def _name_list(code, at):
    """The names a `local` declares, reading `a, b, c` from `at` up to the `=`
    or the end of the statement."""
    out = []
    i = at
    n = len(code)
    while i < n:
        if code[i] == "_" or code[i].isalpha():
            j = i
            while j < n and _ident_char(code[j]):
                j += 1
            out.append(code[i:j])
            i = j
            continue
        if code[i] in " \t,":
            i += 1
            continue
        break                             # `=`, a newline, anything else
    return out


def _tab_name(text, n, taken):
    """The file a tab becomes.

    PICO-8 shows its tabs as bare numbers, but authors TITLE them in the first
    line -- `--menu`, `--board`, `--puzzles list` -- and that is the name worth
    putting on a file the Editor lists. A first line that is not a plain
    comment, a title that does not slug to a clean name, or one already taken
    falls back to the number PICO-8 itself shows."""
    head = ""
    for line in text.split("\n"):
        if line.strip():
            head = line.strip()
            break
    slug = ""
    if head.startswith("--") and not head.startswith("--["):
        last = "_"
        for ch in head[2:].lower():
            if ch == "_" or _isword(ch):
                slug += ch
            elif last != "_":
                slug += "_"
            last = slug[-1:] or "_"
        slug = slug.strip("_")
        if slug and not slug[0].isalpha():
            slug = ""
        if len(slug) > 24:
            slug = ""
    name = slug + ".lua" if slug else ""
    if not name or name in taken or name in _RESERVED_NAMES:
        name = "tab%d.lua" % n
    return name


def tab_files(body):
    """`(files, fused)` -- `body` as one (filename, text) per PICO-8 tab.

    `files[0]` is always `("main.lua", ...)`. `fused` is None when the tabs were
    split, else the sentence saying why they were not -- which is a REPORT line
    and not a failure: a fused cart is exactly the one file the porter wrote
    before tabs were files at all.

    The split happens AFTER `p8_lua_to_lua54`, never before it: that converter
    reads a whole body, a long string may span a tab boundary (PICO-8 joins the
    tabs to parse them), and a per-tab conversion would meet an unterminated
    one. The mark survives conversion as the Lua comment it already is, so
    cutting the converted text is exact."""
    lines = body.split("\n")
    cuts, unsafe = _tab_cuts(lines)
    if not cuts:
        return [("main.lua", body)], None
    if unsafe:
        return [("main.lua", body)], (
            "a long string or comment holds a line that reads `-->8`, so the "
            "tabs cannot be cut apart -- they stay in main.lua")
    pieces = []
    at = 0
    for cut in cuts + [len(lines)]:
        pieces.append("\n".join(lines[at:cut]))
        at = cut + 1
    code = [_strip_lua(p) for p in pieces]
    tops = [_top_level(c) for c in code]
    for i in range(len(pieces)):
        names, labels, gotos = tops[i]
        for name in names:
            for j in range(i + 1, len(pieces)):
                if _reads_name(code[j], name):
                    return [("main.lua", body)], (
                        "tab %d declares `local %s` and tab %d reads it; a "
                        "chunk boundary would make that nil, so the tabs stay "
                        "in main.lua" % (i, name, j))
        for target in gotos:
            if target not in labels:
                return [("main.lua", body)], (
                    "tab %d jumps to the label `%s` in another tab, which Lua "
                    "cannot do across files -- the tabs stay in main.lua"
                    % (i, target))
    files = [("main.lua", pieces[0])]
    taken = []
    for i in range(1, len(pieces)):
        name = _tab_name(pieces[i], i, taken)
        taken.append(name)
        files.append((name, pieces[i]))
    return files, None


def _reads_name(code, name):
    """`name` used as a bare identifier in `code` (already comment- and
    string-stripped) -- not a field, not a key, not the tail of a longer
    word."""
    i = 0
    n = len(name)
    while True:
        j = code.find(name, i)
        if j < 0:
            return False
        i = j + n
        prev = code[j - 1] if j > 0 else " "
        nxt = code[j + n:j + n + 1]
        if not (_ident_char(prev) or prev in "._:") and not _ident_char(nxt):
            return True


def localization_lua(body):
    """`local NAME = NAME` aliases at file scope, between shim and game code.

    Game functions compiled after this block bind the p8 API as UPVALUES (a
    slot read) instead of _ENV lookups (a table hash on EVERY call) -- on the
    interpreter-bound boards the hashes were measurable frame time (#67).
    A name the cart itself reassigns at global scope stays global: an alias
    would freeze the pre-assignment value for every later caller. The scan is
    conservative -- a false positive only loses that one name's speedup.

    The two predicates are hand-walked rather than regexes because both of the
    regexes they replaced needed constructs MicroPython's `re` refuses to
    COMPILE -- a lookbehind, a non-capturing group, an inline `(?m)` and a
    negative lookahead -- and this file has to run there (module header)."""
    keep = []
    for name in P8_API:
        if _defines_function(body, name):
            continue                      # cart defines its own
        if _assigns_global(body, name):
            continue                      # cart assigns the global
        keep.append(name)
    if not keep:
        return ""
    lines = ["-- Localized p8 API (generated -- see localization_lua): the game",
             "-- code below binds these as upvalues, not per-call _ENV lookups."]
    for i in range(0, len(keep), 8):
        chunk = ", ".join(keep[i:i + 8])
        lines.append("local %s = %s" % (chunk, chunk))
    return "\n".join(lines) + "\n"


def _reads_mouse(code):
    """Does this cart ask for a pointer? (0x5f2d's enable bit, or a mouse stat)

    Both spellings, because a cart may enable the mouse in one tab and read it
    in another, and either one alone is enough to want the hint in the
    manifest. Same reading the verdict reports the mouse under.
    """
    if any(a == 0x5f2d for v in ("poke", "poke2", "poke4", "memcpy", "memset")
           for a in _hex_addr_calls(code, v)):
        return True
    return any(32 <= i <= 36 for i in _hex_addr_calls(code, "stat"))


def build_manifest(title, icon=None, fps=30, sources=None, mouse=False):
    # The spec manifest (SPEC.md 3.1). `fps` is the cart's LOGIC rate, and a p8
    # cart picks it by which lifecycle it defines: _update60 means 60, _update
    # means 30. The host's scheduler calls the shim's `_update` at exactly this
    # rate (SPEC.md 5), so a 60fps cart declared as 30 would run at half speed.
    # "pico8" is the tag SPEC.md 3.7 reserves for a cart converted from
    # PICO-8: the manifest's one record of the conversion.
    man = {
        "format": "moy-1",
        "title": title,
        "version": 1,
        "main": "main.lua",
        # SPEC.md 4: the p8 layer loads first -- the shim's globals and the
        # data tables have to exist before main.lua's localization block reads
        # them. main.lua is listed too; it is the AUTHORED file, not the first.
        # A cart whose tabs became files lists them after it, in tab order
        # (tab_files), because that is the order PICO-8 runs them in.
        "sources": list(sources) if sources else ["p8.lua", "main.lua"],
        "fps": fps,
        # SPEC.md 1/3.1: the p8 screen IS the raster. The cart draws native
        # 128x128 pixels and the host scales/letterboxes -- a quarter of the
        # fill the old draw-2x-yourself shim paid.
        "canvas": "128x128",
        # SPEC.md 7.3: a HINT, for surfaces that draw optional controls -- the
        # browser's virtual gamepad, a soft keyboard. A p8 cart always reads
        # buttons; one that turns p8's mouse on reads the pointer too, and
        # saying so is what stops the web view hiding the thing it needs.
        "input": ["buttons", "touch"] if mouse else ["buttons"],
        "tags": ["pico8"],
        # SPEC.md 2.2: the cart's own 64-entry table -- PICO-8's sixteen, then
        # its sixteen SECRET colours at 16-31 (pal(c, 128 + i) in the shim
        # lands there), then the base sixteen again to fill the table. A
        # ported cart never reaches past 31.
        "palette": P8_PALETTE,
    }
    if icon is not None:
        # SPEC.md 3.4: the tiles a launcher shows the cart by. p8 has no icon
        # field, so this is the sheet's first non-blank tile (see icon_tile) --
        # without it a ported cart falls back to tile 0, which the p8 convention
        # leaves EMPTY, i.e. every ported cart would show a blank square.
        man["icon"] = [icon, 1, 1]
    return man


# The order a manifest's fields are WRITTEN in. Declared rather than taken from
# the dict because MicroPython's dicts are not insertion-ordered: without this
# the same cart ported on two tiers differs by field order alone, which is both
# an unreadable diff and the end of any byte-for-byte check between them.
MANIFEST_KEYS = ("format", "title", "version", "main", "sources", "fps", "canvas",
                 "input", "tags", "palette", "icon")

# PICO-8's palette (its base sixteen are SPEC.md 2's 0-15 byte for byte) and
# its secret sixteen, as the manifest ships them: then the base sixteen twice.
P8_PALETTE = list(P8_COLOURS) + list(P8_COLOURS[:16]) * 2


def manifest_text(man):
    """`json.dump(man, indent=2)` for a `json` with no `indent=` (the header).

    A LAYOUT, not an encoder: every value still goes through `json.dumps`. The
    manifest is one flat object of scalars and scalar lists, which is the only
    shape this lays out -- anything nested would need a real pretty-printer, and
    the answer to that is to not put it in a manifest."""
    out = []
    for key in MANIFEST_KEYS:
        if key not in man:
            continue
        v = man[key]
        if isinstance(v, list):
            body = ("[\n" + ",\n".join("    " + json.dumps(x) for x in v)
                    + "\n  ]")
        else:
            body = json.dumps(v)
        out.append("  " + json.dumps(key) + ": " + body)
    return "{\n" + ",\n".join(out) + "\n}\n"


def _mkdirs(path):
    """`os.makedirs(path, exist_ok=True)` for an `os` that stops at mkdir."""
    at = "/" if path.startswith("/") else ""
    for seg in path.replace("\\", "/").split("/"):
        if not seg:
            continue
        at = at + seg if at in ("", "/") else at + "/" + seg
        try:
            os.mkdir(at)
        except OSError:
            pass                 # exists, or a parent we cannot make -- the
                                 # write below is what actually reports


def _write_bytes(out_dir, name, data):
    f = open(out_dir + "/" + name, "wb")
    try:
        f.write(data)
    finally:
        f.close()


def _write(out_dir, name, text):
    # `encoding=` is load-bearing on CPython (a non-UTF-8 locale would mangle an
    # accented title) and simply ignored by MicroPython's `open`.
    #
    # `text` may be a LIST of pieces, and on the small tiers that is the point:
    # the map is 16KB, and joining it into one string before writing needs that
    # 16KB twice at once. MicroPython ran out of heap on exactly that join.
    f = open(out_dir + "/" + name, "w", encoding="utf-8")
    try:
        if isinstance(text, list):
            for piece in text:
                f.write(piece)
        else:
            f.write(text)
    finally:
        f.close()


def port_sections(sections, out_dir, title, crop=(0, 0)):
    """Already-parsed `sections` -> a `.moy` folder at `out_dir`.

    Returns the facts only the writer knows: `{"files": [...], "sfx": n,
    "music": m, "verdict": classify_body(...)}`. Takes SECTIONS rather than a path because a console was handed
    the dropped bytes and has already had to parse them to decide the file was a
    cart at all -- reading it a second time here is 40ms of a `.p8.png` inflate
    spent to learn nothing."""
    _mkdirs(out_dir)
    written = []

    body = p8_lua_to_lua54(sections.get("lua", []))
    p8_header = ("-- %s -- the PICO-8 layer, generated by tools/p8_lua_port.py\n"
                 "-- (#11/#67): the cart's data tables and the p8 API written\n"
                 "-- over the moy cart API. main.lua is the game; this is what\n"
                 "-- it runs on. Regenerated wholesale by the porter -- edit\n"
                 "-- the porter, not this.\n" % title)
    header = ("-- %s -- ported from PICO-8 by tools/p8_lua_port.py (#11/#67).\n"
              "-- This is the cart: the original's Lua, mechanically converted\n"
              "-- to Lua 5.4. The p8 API it calls is in p8.lua, which the host\n"
              "-- runs first (SPEC.md 4).\n" % title)
    tab_header = ("-- %s -- PICO-8 tab %%d, ported by tools/p8_lua_port.py\n"
                  "-- (#11/#67). PICO-8 keeps a cart's code in numbered tabs;\n"
                  "-- each one is a script here (SPEC.md 4), run in tab order\n"
                  "-- after main.lua. They share their GLOBALS, as they did.\n"
                  % title)
    vh = 128 - int(crop[0]) - int(crop[1])
    if vh not in (120, 128):
        # The host's view crop shows the CENTERED 128x120 (SPEC.md 6) -- the
        # only crop a native-res port can ask for is 8 rows or none.
        raise SystemExit("--zoom: the view crop is 8 rows (128x120) or nothing"
                         " -- T+B must be 8 or 0, got %d,%d" % tuple(crop))
    flips = _own_loop(body) or _calls_verb(body, "flip") or _frame_skips(body)
    shim = SHIM
    want_sheet = _calls_verb(body, "sget") or _calls_verb(body, "sset")
    want_map_raw = any(_calls_verb(body, v) for v in
                       ("peek", "peek2", "peek4", "memcpy", "reload"))
    # TWO SCRIPTS (SPEC.md 4, and the module header says why). Data tables
    # BEFORE the shim and in the SAME file, because the shim captures them as
    # upvalues when its chunk loads; the localization block in the OTHER file,
    # because its `local`s only reach code in its own chunk.
    #
    # Each written as PIECES rather than joined: main.lua is ~40 KB and p8.lua
    # ~60 KB, and holding either twice is the allocation the browser's
    # MicroPython refused. That is also why the split happens HERE, at the
    # writer, and not by re-reading a whole file afterwards.
    _write(out_dir, "p8.lua",
           [p8_header, data_tables_lua(sections, want_sheet, want_map_raw), "\n",
            "__p8_vh = %d\n__p8_flips = %s\n"
            % (vh, "true" if flips else "false"), shim])
    written.append("p8.lua")
    # THE CART'S TABS, one file each (tab_files says when they cannot be).
    # The localization block is emitted into EVERY one of them: its `local`s
    # reach only their own chunk, and which names it may alias is a question
    # about the WHOLE cart (a global the cart assigns in tab 3 must not be
    # frozen by an alias in tab 0), so it is computed once over `body`.
    tabs, fused = tab_files(body)
    local_block = localization_lua(body)
    # A CART THAT IS ITS OWN FRAME LOOP has its top level handed to __p8_main
    # rather than run where it stands -- see _own_loop. Every tab is wrapped,
    # not just the one holding the loop: PICO-8 parses the tabs as one chunk,
    # so their top levels are a single sequence, and the shim runs them in
    # that order inside the coroutine.
    wrap = _own_loop(body)
    for n in range(len(tabs)):
        name, text = tabs[n]
        head = [header if n == 0 else (tab_header % n), local_block]
        body_pieces = ["__p8_main(function()\n", text, "\nend)\n"] if wrap else [text]
        _write(out_dir, name, head + body_pieces)
        written.append(name)
    sources = ["p8.lua"] + [name for name, _ in tabs]

    # map.moymap -- the console's own tilemap format (cells store tile+1,
    # 0 = empty), so the map is REAL data other tools/editors/native map()
    # consume; the shim rebuilds its fast Lua table from it at start. The p8
    # convention maps exactly: cell 0 ("sprite 0", empty by convention) -> 0,
    # id N -> N+1. Id 255 can't be stored (+1 overflows the byte) -> empty.
    rows = full_map_rows(sections)
    if any(c != "0" for r in rows for c in r):
        out_rows = []
        for r in rows:
            cells = []
            for i in range(0, len(r), 2):
                v = int(r[i:i + 2], 16)
                cells.append("%02x" % (0 if v == 255 else (v + 1) & 0xFF if v else 0))
            out_rows.append("".join(cells))
        out_rows.append("")
        _write(out_dir, "map.moymap", ["128 64\n", "\n".join(out_rows)])
        written.append("map.moymap")

    kgfx = gfx_to_kgfx(sections.get("gfx", []))
    if kgfx:
        _write(out_dir, "sprites.moygfx", kgfx)
        written.append("sprites.moygfx")

    # flags.moyflags (SPEC.md 3.5): __gff__ is its first 256 tiles, byte for
    # byte, so the console's own fget/fset/map(..., layers) read the real
    # thing; the Lua table below the shim stays for a host without them.
    gff = gff_hex(sections)
    if any(ch != "0" for ch in gff):
        gff = (gff + "0" * 1024)[:1024]
        _write(out_dir, "flags.moyflags",
               "\n".join(gff[i:i + 64] for i in range(0, 1024, 64)) + "\n")
        written.append("flags.moyflags")

    # cover.png (SPEC.md 3.6): the cart's label, which is a cover's size
    # exactly. No label, or an all-black one, and there is no cover.
    cover = label_cover(sections.get("label", []))
    if cover:
        _write_bytes(out_dir, "cover.png", cover)
        written.append("cover.png")

    sounds, n_sfx, n_music = sfx_music_to_sounds(
        sections.get("sfx", []), sections.get("music", []))
    if sounds:
        _write(out_dir, "sounds.json", json.dumps(sounds))
        written.append("sounds.json")
    else:
        n_sfx = n_music = 0          # nothing was written, so nothing counted

    _write(out_dir, "manifest.json",
           manifest_text(build_manifest(
               title, icon_tile(kgfx),
               60 if _defines_function(body, "p8_update60") else 30,
               sources, _reads_mouse(_strip_lua(body)))))
    written.append("manifest.json")
    return {"files": sorted(written), "sfx": n_sfx, "music": n_music,
            "verdict": classify_body(body),
            # What the tabs became, for the import report: how many files the
            # cart's code is in, and the sentence saying why it is one when the
            # cart HAS tabs that could not be cut apart. `sources` is beside
            # them in LOAD order, which `files` is not -- it is sorted, and a
            # report that named the tabs alphabetically would contradict the
            # sentence it is in.
            "tabs": len(tabs), "fused": fused, "sources": sources}


def port(p8_path, out_dir, title=None, crop=(0, 0), force=False):
    """Port a cart file to `out_dir`; returns the writer's summary.

    A REFUSED verdict (classify) writes nothing and raises SystemExit with
    the reasons, unless `force`: a host that lands such a cart on its shelf
    lands one that cannot start."""
    sections = read_p8(p8_path)      # text .p8 OR the BBS .p8.png
    title = title or _title_from(sections, p8_path)
    verdict = classify(sections)
    if verdict["verdict"] == "refused" and not force:
        raise SystemExit("refused: %s will not run on this console:\n  - %s\n"
                         "(--force ports it anyway)"
                         % (title, "\n  - ".join(verdict["reasons"])))
    summary = port_sections(sections, out_dir, title, crop)
    summary["out_dir"] = out_dir
    return summary


def verdict_lines(verdict):
    """The verdict as the lines a host prints or shows beside the cart."""
    v = verdict["verdict"]
    if v == "runs":
        return ["runs: nothing the importer knows about is in the way"]
    head = ("will not run:" if v == "refused" else "runs with gaps:")
    return [head] + ["  - " + r for r in verdict["reasons"]]


def parse_zoom(argv):
    """--zoom [T,B] -> (top, bottom) p8 rows the port can spare, or (0, 0).

    Bare --zoom means 4,4: the 8-row concession that lets a 4:3 host fill its
    height (view(128, 120) composites at 2x = 256x240 there). Nothing is
    cropped from the RASTER -- the rows only leave the picture on hosts that
    exploit the SPEC.md 6 view hint, and that crop is CENTERED, so T,B is CLI
    shape only: an 8,0-style edge protection does not map, and port() refuses
    any split that isn't 8 rows total (or none)."""
    if "--zoom" not in argv:
        return (0, 0)
    i = argv.index("--zoom")
    nxt = argv[i + 1] if i + 1 < len(argv) else ""
    # Only a literal T,B counts as the spec. Anything else after --zoom is
    # somebody else's argument -- `port --zoom cart.p8` puts the cart there --
    # and consuming it because it happened to follow the flag is how a stray
    # token ends up interpreted as something it is not.
    if not re.match(r"^\d+,\d+$", nxt):
        return (4, 4)
    t, b = nxt.split(",", 1)
    return (max(0, int(t)), max(0, int(b)))


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    title = None
    if "--title" in argv:
        title = argv[argv.index("--title") + 1]
        args = [a for a in args if a != title]
    crop = parse_zoom(argv)
    if crop != (0, 0):
        args = [a for a in args if "," not in a or not a.replace(",", "").isdigit()]
    if len(args) != 2:
        print("usage: p8_lua_port.py cart.p8 out_dir [--title NAME] [--zoom [T,B]]"
              " [--force]")
        return 2
    summary = port(args[0], args[1], title, crop, force="--force" in argv)
    out = summary["out_dir"]
    vh = 128 - crop[0] - crop[1]
    for line in verdict_lines(summary["verdict"]):
        print("  " + line)
    print("ported ->", out)
    print("  canvas: 128x128 (native p8 pixels -- the host scales)")
    if crop != (0, 0):
        print("  zoom: view(128, %d) -- a host with room shows the centered"
              " rows at its best integer scale (2x fills 240px, 5x fills"
              " 600px); one that presents pixel-for-pixel draws them"
              " unscaled" % vh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
