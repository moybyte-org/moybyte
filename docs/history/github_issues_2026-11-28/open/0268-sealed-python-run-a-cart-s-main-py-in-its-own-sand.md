# #268 — Sealed Python: run a cart's main.py in its own sandboxed MicroPython (wasm on the S3s, U-mode ELF on the P4s)

- **State:** OPEN
- **Labels:** maturity:idea, area:carts
- **Author:** nikola-j
- **Created:** 2026-11-20
- **Updated:** 2026-11-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/268

## Description

**Logged 2026-11-20 (owner):** moved out of #261, which closed with this as its one unchecked item. A spike, not scheduled.

## Why

#261's decision (owner, 2026-11-18):

> **Python carts: trust comes from review.** A Python cart shares the shell's MicroPython, and no scan or restriction inside it is sound: a cart can read the VM's memory from plain Python (viper pointers, `uctypes`, a `memoryview` over a grown `bytearray`, `fn.__globals__`; probed 2026-11-18). Moving a secret into C alone does not hide it from a memory read.

So today an unreviewed Python cart installs only behind the warning that it "can do anything on the console". Lua and wasm carts are sandboxed and install from any store (landed in cbd79cd86).

#261 named the way out:

> Later: a spike of sealed Python, our MicroPython built once as wasm and as a P4 U-mode ELF, running a cart's `main.py` as data. It is the only sound boundary, and it would retire the warning.

## The spike

Build our MicroPython as a **wasm module under WAMR on an S3** and answer:

- **setjmp/longjmp:** MicroPython's NLR (exceptions) depends on them. How does a WAMR build carry them (wasm exception handling, or Asyncify-style unwinding), and at what cost?
- **GC root scan:** MicroPython scans the C stack for roots, and wasm's shadow stack is not the native stack. Does the conservative scan find every root?
- **Speed:** per-frame cost against the shell's own MicroPython on the same cart. #158 measured interpreted wasm at 1.09× Lua, so a VM *inside* the interpreter needs AOT to be usable. Measure the AOT build.
- **Memory:** the sealed VM's heap plus WAMR's, in the cart's PSRAM share on an S3.

The P4 half is the same VM as a U-mode ELF under `moy_elf`, confined by PMP like any native module there, which may be the cheaper of the two.

## Done when

A verdict for each board family, with numbers in this issue's comments: sealed Python retires the unreviewed-cart warning there, or it is declined with the reason recorded.

## Relates to

#261 (the trust decision and the work this was left from), #158 (the compiled tier and its interpreter/AOT measurements), #267 (a dev-loop compiler on the console).
