# #229 — moy_wasm: a P4 AOT module that converts f32 to i64 fails to load — the rv32f symbol table lacks __fixsfdi / __fixunssfdi

- **State:** CLOSED
- **Labels:** area:carts, area:p4, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/229

## Description

## What is wrong

On the P4 boards (rv32imafc, ilp32f) a compiled module whose code converts an `f32` to a 64-bit integer cannot be loaded. The AOT loader stops with `resolve symbol __fixsfdi failed` (or `__fixunssfdi` for unsigned).

`native/moy_wasm/wamr/core/iwasm/aot/arch/aot_reloc_riscv.c:134-140`: with `__riscv_flen == 32`, `NEED_SOFT_FP` is undefined, so `target_sym_map` takes the `#elif __riscv_xlen == 32` branch. That branch registers only the two **int64 → float** helpers (`__floatundisf`, `__floatdisf`). The **float → int64** pair is registered only under `NEED_SOFT_FP`, i.e. on a chip with no FPU at all. The double-precision side is complete because `NEED_SOFT_DP` is defined on rv32f and registers every `df` helper, including `__fixdfdi` and `__fixunsdfdi`.

## The compiler does emit those calls

RV32F has no `fcvt.l.s` (that instruction is RV64-only), so LLVM lowers f32 → i64 to a libcall:

```
$ cat f2i.c
long long s(float x){return (long long)x;}
unsigned long long u(float x){return (unsigned long long)x;}
long long d(double x){return (long long)x;}
$ clang --target=riscv32 -march=rv32imafc -mabi=ilp32f -O2 -S -o - f2i.c | grep call
	call	__fixsfdi
	call	__fixunssfdi
	call	__fixdfdi
```

`wamrc` with the P4 flags (`--target=riscv32 --target-abi=ilp32f --cpu-features=+m,+a,+f,+c`) runs into the same lowering. The Doom build doesn't hit it because it never converts f32 to i64. Code that does: C `(int64_t)f`, `llrintf`/`llroundf`, Rust `f as i64` / `f as u64`, and float-based timing maths.

## What a player sees

The session fails with `load: resolve symbol __fixsfdi failed`. That is not tamper evidence, so `WasmRun` (`device/moycore_glue.py`, `_open`) silently retries the cart on the interpreter and sets `interp_cause = "missing"`. The Player then says the cart "needs an update" (`runtime/player.py`). The cart runs roughly 18× slower than its AOT module (the ratio in #158), and the notice blames the wrong thing. The S3 is unaffected; Xtensa has its own reloc table.

## Fix

Register `__fixsfdi` and `__fixunssfdi` in the rv32f branch, next to `__floatundisf` / `__floatdisf`. Make the change in the fork (`moybyte-org/wasm-micro-runtime`, branch `moybyte-2.4.5`) and re-vendor with `make vendor-wamr`. Never edit the vendored copy (`native/moy_wasm/README.md`). The upstream file has the same branch, so the change could also go upstream.

## Guard

The libcall set is a property of the compiler, not of WAMR, so check it with the compiler:
- **Host:** compile a set of float↔int conversions (f32/f64 ↔ i32/u32/i64/u64) with the P4 flags. Collect every `__*` symbol the output calls and assert each one is a `REG_SYM` reachable in `aot_reloc_riscv.c` under rv32f. This would also have caught the `__umodsi3` case noted in `experiments/wasm_aot/README.md`.
- **On glass:** a tiny cart that runs `i64.trunc_f32_s` and `i64.trunc_f32_u` must open AOT on both P4 boards (`interp == False`).

## Comments (2)

### nikola-j — 2026-10-03

## Fixed on `rv32f-fix` (not pushed)

**Root cause.** RV32F converts between float and 32-bit integers only (`fcvt.l.s`/`fcvt.lu.s` are RV64), so LLVM lowers `i64.trunc_f32_s/u` and `i64.trunc_sat_f32_s/u` to `__fixsfdi`/`__fixunssfdi`. With `__riscv_flen == 32` the reloc table takes the `#elif __riscv_xlen == 32` branch, which registered only `__floatundisf`/`__floatdisf`. Read off a Waveshare P4 on the old image: `load: AOT module load failed: resolve symbol __fixsfdi failed`, then the cart ran with `interp == True`, `interp_cause == "missing"` and the notice "RUNNING SLOWLY / needs an update".

**Fix.**
- Fork: `3e3909d8` on branch `rv32f-fixsfdi`, one commit on `moybyte-2.4.5`'s `a03cce7e`. It registers `__fixsfdi` and `__fixunssfdi` in the rv32f branch.
- moybyte: `416494ca` on `rv32f-fix` re-vendors from it (`wamr_pin.h`, `wamr_vendor.json`, the spike's `build.sh` pin).
- The format version stays **2**. No module or compiler changed, only what the loader resolves, so every module that loaded before still loads. The format stamp is re-written because `aot_reloc_riscv.c` is one of its covered files.
- **Those two are the only symbols missing.** A module of every wasm numeric instruction, compiled by the pinned wamrc with the P4 flags, needs nothing else the rv32f table lacks. The S3's Xtensa table resolves every call the same module makes.

**Guard.** `tests/test_aot_symbols.py`:
- Builds that module (every numeric instruction, every load/store width, memory/table ops, an import call, `call_indirect`) and compiles it with the pinned wamrc for `esp32p4` and `esp32s3`, using each chip's key flags.
- Reads every symbol the AOT relocations name. Each must resolve either by the loader's own rules or in `target_sym_map` as that chip's build compiles it. That table comes from the reloc file run through a host C preprocessor with `micropython.cmake`'s definitions, `config.h`'s defaults and the cross compiler's predefined macros. This evaluation equals what the real `riscv32-esp-elf-gcc`/`xtensa-esp32s3-elf-gcc` preprocess on all four console builds.
- Against the old table it failed on exactly `__fixsfdi` and `__fixunssfdi`.
- CI and `tools/preflight.sh` now fetch the pinned wamrc (cached by its pins). Under CI the guard fails rather than skips without it.
- On glass, `tests/fixtures/wasm/conversions.c` (every suite) now also converts to 64 bits, both saturating and in-range trapping, so a missing helper fails the load on every board.

**Notice.** A load that stops on `resolve symbol` is now cause `"firmware"`, and the notice reads "console needs an update" instead of blaming the cart.

**On glass (2026-10-03).** All four boards were flashed with images built from the branch.
- A compiled cart running `i64.trunc_f32_s/u`, `i64.trunc_f64_s/u` and two saturating forms opened **AOT with `interp == False`** on both the Waveshare P4 and the Guition P4. All 33 result cells matched V8's.
- Suites from a fresh boot: Waveshare P4 57 passed, Guition P4 48 passed, T-Deck 40 passed, Guition S3 42 passed. The only skips were Doom fixtures.

**Before pushing.** Fast-forward the fork's `moybyte-2.4.5` to `3e3909d8` and push it first. CI's host wasm binding fetches WAMR at the pin from GitHub, and `test_wasm_cart.py` fails while the commit is not there.

**Upstream.** `bytecodealliance/wasm-micro-runtime` main has the same rv32f gap. Its rv32d branch also misses `__fixunsdfdi` and `__floatdidf`: an `ilp32d` compile of the same module calls both. No board here builds rv32d, so the fork leaves that branch alone.

### nikola-j — 2026-10-03

Fixed in the fork (moybyte-org/wasm-micro-runtime, branch `moybyte-2.4.5`, 3e3909d8): the rv32f branch of `target_sym_map` now registers `__fixsfdi` and `__fixunssfdi` alongside the existing `__floatundisf`/`__floatdisf`. Re-vendored into moybyte at e2f3c839.

Guard: `tests/test_aot_symbols.py` runs in CI with the pinned compiler, compiling the float↔int conversion set with the P4 flags and asserting every libcall symbol resolves in `aot_reloc_riscv.c`.

On glass: both P4 boards open an f32→i64 cart natively (`interp` False), with all 33 values matching node.
