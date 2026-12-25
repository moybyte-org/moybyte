# Moybyte modifications to Lua 5.4.7

Upstream: **Lua 5.4.7**, https://www.lua.org/ftp/lua-5.4.7.tar.gz
(the `src/` directory of that tarball). Licence: MIT — see `COPYRIGHT`.

The `.c`/`.h` files here are that tarball's `src/` **minus** the standalone
driver programs and build glue (`lua.c`, `luac.c`, `lua.hpp`, `Makefile`),
which the embedded VM does not use, **plus** the changes below; `lrom.c` and
`lrom.h` are Moybyte's own (item 7). Everything else is byte-for-byte upstream.

## 0. `lobject.c`: an integral float prints without ".0"

`tostringbuff` no longer appends `.0` to a float that reads as an integer, so
`tostring(3.0)`, `3.0 .. ""` and `print(6/2)` all give `3` (moy-spec SPEC.md
4.2). The same edit is in moy-spec's `libmoy/vendor/lua`.

## 1. `#pragma GCC optimize("O2")` — 32 `.c` files

Every compiled translation unit gained this block at the top (after
`#define ..._c` / `#define LUA_CORE`, before the first include):

```c
/* Moybyte #67: the MicroPython esp32 port compiles usermod sources at -Os;
   the VM's dispatch loops want speed (S3 A/B: sakura _update ~10ms here vs the
   #6 spike's 2.69ms at -O2 on the same silicon). In-source pragma per the #77
   lesson: cmake source-file properties never reach the linked objects. */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O2")
#endif
```

Files: `lapi.c lauxlib.c lbaselib.c lcode.c lcorolib.c lctype.c ldblib.c
ldebug.c ldo.c ldump.c lfunc.c lgc.c linit.c liolib.c llex.c lmathlib.c
lmem.c loadlib.c lobject.c lopcodes.c loslib.c lparser.c lstate.c lstring.c
lstrlib.c ltable.c ltablib.c ltm.c lundump.c lutf8lib.c lvm.c lzio.c`

Compiler-flag change only — no change to Lua semantics.

## 2. `luaconf.h` — `LUA_32BITS` 0 → 1

```diff
-#define LUA_32BITS	0
+#define LUA_32BITS	1
```

with an explanatory comment above it. This selects Lua's supported 32-bit
number configuration (`int`/`float` instead of `long long`/`double`) because
both target FPUs are single-precision. It is an upstream-provided
configuration switch, not a code change, but it does change observable number
behaviour (device integers wrap at 2^31), so it is recorded here.

## 3. `lobject.c`: integers convert to decimal without `snprintf`

`tostringbuff` no longer calls `lua_integer2str` for an integer, and no longer
calls `lua_number2str` for an integral float that item 0 already prints as bare
digits. Both go through a hand-rolled `moy_int2str` instead (#66).

Why: on the S3 one `snprintf` costs 3–4 µs, and a PICO-8 port formats a number
per tile per frame — `tostr()`, and every table keyed by `x..","..y` — against
a 33 ms frame.

The output is byte-for-byte what `"%d"` produced. The digits come off the
**unsigned** negation, so `LUA_MININTEGER` converts without overflowing, and
the float side takes the fast path only for a non-zero integral value with
|x| < 1e7 — which is exactly where `%.7g` stops printing plain digits (style
`f` holds while the decimal exponent is below the precision), and below the
float32 exact-integer limit. Zero is left to `snprintf` on purpose: `-0.0`
prints `-0`, and a cast to an integer would lose the sign.

`string.format("%d", …)` is untouched and still goes through `snprintf`, which
is what lets a cart hold one against the other
(`tests/test_moycore_pool.py::test_integers_format_exactly_as_snprintf_did`).
Because the output is identical, a Lua that does not carry this patch — moy-spec's
runner copy does not — still agrees with a board that does.

## 4. `luaconf.h`, `lvm.c`, `ltable.c`, `ldo.c`: the VM's hot loop lives in IRAM on the Xtensa boards

`MOY_HOT` (luaconf.h) places `luaV_execute`, `luaV_finishOp`, the four
`luaH_get*` lookups and `luaD_precall`/`luaD_poscall` in `.iram1.moylua` when
`__XTENSA__` is defined, and is empty elsewhere. On the ESP32-S3 flash and
PSRAM share one MSPI bus, so an instruction-cache miss in the interpreter loop
waits behind the cart's own data; it buys about a tenth of a cart tick for
~11 KB of IRAM (#66). `ESP_PLATFORM` is not the guard because MicroPython
compiles usermods without it; `__XTENSA__` is the compiler's own. The P4
(RISC-V) is untouched.

## 5. `luaconf.h`: numbers are read by `moy_strtof`

`lua_str2number` (and so `lua_strx2number`, which C99 defines as it) calls
`moy_strtof`, declared there, in place of the C library's `strtof`. It is
`native/moy_lua/moy_strtof.c`, beside this tree and compiled with it by every
build that compiles the VM: a correctly rounded reader of decimal and hex
numerals, since newlib's `strtof` rounds through a double and a match's two
sides must read a cart's numerals to one float
(`native/moy_kernel/README.md`, The float functions).

## 6. `lua.h`, `lundump.[ch]`, `ldump.c`, `lobject.h`, `lfunc.c`, `ldo.c`: a code vector loaded in place

A chunk can run with its functions' code where its bytes lie, as the code
area (`native/moy_store/code_area.md`) needs: the release's chunks in mapped
flash, read by the VM in place instead of copied into its heap.

- **Dump.** `lua_dump`'s `strip` takes `LUA_DUMP_FIXED` (2, `lua.h`): it
  strips, writes the format byte `MOY_LUAC_FIXED` (1, `lundump.h`) where the
  official format writes 0, and puts a pad before each code vector: a count
  byte, then that many zeros, so the vector starts at a multiple of
  `sizeof(Instruction)` from the chunk's first byte (`ldump.c`'s `offset`).
- **Load.** `lua_load`'s `mode` takes `f` beside `b`: with it, and a
  `MOY_LUAC_FIXED` chunk whose reader handed the whole chunk in one block
  that the caller keeps for the state's life, each code vector whose address
  holds the alignment is taken where it lies (`f->code` into the block,
  `Proto.fixed` set). Anything else is copied as upstream copies: a vector
  the alignment does not hold, the official format, a load without `f`.
  `luaU_undump` takes the flag from `f_parser` (`ldo.c`). The format byte is
  checked as before, `MOY_LUAC_FIXED` read as the official format with its
  pads.
- **Free.** `Proto.fixed` (a byte in the padding after `maxstacksize`, so
  the struct keeps its size) is 0 from `luaF_newproto`; `luaF_freeproto`
  frees no code vector that has it.

Constants, nested functions and upvalue descriptions are copied as before:
a string must be interned in the state's table, and a stripped chunk carries
no debug information. Nothing in the VM writes a proto's code after it is
loaded. A binary chunk is no safer than its source of bytes (lundump verifies
nothing), so the console loads only a chunk the release signed
(`native/moy_store/moy_code.h`, the Lua kind), and its source carts load in
mode `t`. `tests/test_lua_fixed.py` runs this tree's loader under
AddressSanitizer over all of it.

## 7. `lrom.[ch]` (new), `lstate.[ch]`, `lstring.c`, `lgc.[ch]`, `llex.[ch]`: a chunk's functions whole in read-only memory

An item-6 chunk that lies where it stays can run with its functions' Protos,
constants, nested-function lists, upvalue descriptions and string constants
out of the state's heap too: an IMAGE of them, built beside the chunk, which
the code area's writer makes (`native/moy_store/code_area.md` section 5).

- **Build.** `lrom.c` (Moybyte's own file, every function of it new, at the
  port's `-Os`: it runs at an install and a state's making, so item 1's
  pragma buys it nothing) reads a
  `MOY_LUAC_FIXED` stripped chunk twice: `lua_romsize` measures its image
  through a reader a piece at a time, and `lua_rombuild` writes it, given the
  address it will lie at, through a writer, as the VM's own objects with
  absolute pointers: Protos (each function before those nested in it), then
  constant arrays, nested lists, upvalue descriptions, every distinct string
  (sorted by hash, length, bytes) and an index of the short ones. A code
  pointer is the chunk's vector in place. A header carries a stamp of the
  shapes it bakes in (`sizeof`s, offsets, the version, the seed), the
  address it was built for, the images it was built after (below) and a sum
  over itself and its body; `lua_romcheck` refuses an image whose stamp,
  address or sum is not this VM's. Anything the chunk format does not hold exactly (not stripped, an
  unknown tag, bytes past its end, a code vector the alignment does not
  hold) gives no image.
- **The rule the collector keeps.** An image's objects carry `ROMBIT`
  (`lgc.h`: the test bit, `ltests.c` not being built) and `G_OLD` in
  `marked`, and no colour: gray and old, as a fixed object is, but in no
  list. Nothing marks, sweeps, links or ages an object that is not white or
  in a list, and a barrier writes only into the object stored into (an
  image's are never stored into), so no write reaches one; `luaC_fix` returns
  for one, and `luaX_init` gives a reserved word its `extra` only where the
  string is not an image's (the build sets it, `luaX_reservedextra`). An
  image's objects point at nothing outside it but the chunk's code. The
  harness (`tests/test_lua_fixed.py`) runs a state holding images made
  read-only under AddressSanitizer through full and stepped collections in
  both modes, weak tables and coroutines.
- **One string of its bytes.** Short strings compare by address, so an
  image's must be the state's only copy: `lua_newstaterom` holds images
  before the state makes its first string, an image any of whose short
  strings another held image has is not held (it loads as item 6 does), and
  `internshrstr` looks a string up in the held images when the string table
  has none. A state holding an image hashes with `LUA_ROMSEED`, the seed its
  strings' hashes were made with (a long string's too: its hash is made).
- **Images that share their strings.** An image can be built AFTER others
  (`lua_romsize` and `lua_rombuild` take them, up to `LUAI_MAXROM - 1`):
  a short string one of those has is that one's copy, referred to where it
  lies, and is not in its own section or index, so the images a state holds
  in that order have one copy of each string between them. Its header names
  each earlier image's address and sum; `lua_newstaterom` holds it only when
  it has already held every one of them, each as it was (the same address,
  the same sum), and `lua_romfits` answers the same for a caller that keeps
  images (the code area's `moy_code_image`). An earlier image gone, moved or
  rewritten, and the later one is not held and its chunk loads as item 6
  has it. The harness runs one image built after another, and each of those
  three cases with the earlier image's pages unmapped or rewritten.
- **Load.** `lua_loadrom` pushes an image's main function as `lua_load`
  pushes a chunk's, its first upvalue the global table. `lua_newstate` is
  `lua_newstaterom` with none.

## 8. `lstate.c` — every state hashes its strings with one seed

`luai_makeseed` is `LUA_ROMSEED` (item 7's), where Lua makes one from the clock
and two addresses. The seed decides how a table's string keys share its slots,
so a cart's speed was drawn at each start, by up to a quarter for one with many
globals, and `pairs` over string keys went in another order each time, on
each console of a match too. What Lua's random seed is for, a table filled with
keys chosen to collide, slows the run that filled it alone.

## Verifying

```bash
curl -O https://www.lua.org/ftp/lua-5.4.7.tar.gz && tar xzf lua-5.4.7.tar.gz
diff -u lua-5.4.7/src/lvm.c ./lvm.c        # the pragma block, plus item 4
diff -u lua-5.4.7/src/luaconf.h ./luaconf.h # LUA_32BITS, plus items 4 and 5
diff -u lua-5.4.7/src/lobject.c ./lobject.c # the pragma, plus items 0 and 3
diff -u lua-5.4.7/src/lundump.c ./lundump.c # the pragma, plus item 6
diff -u lua-5.4.7/src/lstring.c ./lstring.c # the pragma, plus item 7
```

## The pin

Every file's hash: `native/moy_lua/lua_vendor.json` (re-stamped by `tools/vendor_stamp.py`).
