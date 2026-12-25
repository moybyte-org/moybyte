#!/usr/bin/env python3
"""The VM's per-thread state is a thread-local variable, not a FreeRTOS TLS slot.

    python3 tools/patch_thread_state_tls.py <micropython checkout>

Every `MP_STATE_THREAD` access -- each bytecode call's globals swap
(`mp_globals_set`), `mp_load_global`, the C stack check, every nlr push and
pop, `gc_alloc` -- goes through the esp32 port's `mp_thread_get_state`, which
asks FreeRTOS for TLS slot 1 of the running task:
`pvTaskGetThreadLocalStoragePointer(NULL, 1)`. On a multi-core build that
resolves the running task with `xTaskGetCurrentTaskHandle`, which masks
interrupts around its read of the core's current TCB. A PC profile of the
Waveshare P4 switching Editor tabs back to back (2026-10-27, moy_prof with the
interruptee's `ra`) put ~5% of every frame on that path:
`pvTaskGetThreadLocalStoragePointer` and `mp_thread_get_state` themselves, and
the samples the timer interrupt lands on as the mask comes off
(`vPortClearInterruptMaskFromISR`, whose caller is
`xTaskGetCurrentTaskHandle`).

On a Guition S3 opening a console app (2026-12-25) the same path held 8% of
the time from the press to the picture.

The patch keeps the state pointer in a `__thread` variable as well: the port
gives each task its own thread-local block (the RISC-V port's `tp`, Xtensa's
THREADPTR, set per task at creation and switched with its context), and
`MP_STATE_THREAD` reads it where it stands, with no call. The TLS slot is
still written, so anything that reads it keeps working.

Applied by `moybyte_patch_thread_state_tls` in tools/esp32_build_lib.sh, to
`ports/esp32/mpthreadport.c` and `.h` and `py/mpstate.h`. All-or-nothing: each
stock text must match exactly once or nothing is written and the exit is
non-zero. A tree already
carrying the marker is left as it is.
"""

from __future__ import annotations

import os
import sys

MARKER = "Moybyte: the thread state is a __thread variable"
FILE = "ports/esp32/mpthreadport.c"

STOCK = (
    "mp_state_thread_t *mp_thread_get_state(void) {\n"
    "    return pvTaskGetThreadLocalStoragePointer(NULL, 1);\n"
    "}\n"
    "\n"
    "void mp_thread_set_state(mp_state_thread_t *state) {\n"
    "    vTaskSetThreadLocalStoragePointer(NULL, 1, state);\n"
    "}\n"
)

PATCHED = (
    "// %s (tools/patch_thread_state_tls.py):\n"
    "// one load, where the TLS slot's lookup masks interrupts to find the task.\n"
    "__thread mp_state_thread_t *moy_thread_state;\n"
    "\n"
    "mp_state_thread_t *mp_thread_get_state(void) {\n"
    "    return moy_thread_state;\n"
    "}\n"
    "\n"
    "void mp_thread_set_state(mp_state_thread_t *state) {\n"
    "    moy_thread_state = state;\n"
    "    vTaskSetThreadLocalStoragePointer(NULL, 1, state);\n"
    "}\n" % MARKER
)


HUNKS = (
    (FILE, STOCK, PATCHED),
    ("ports/esp32/mpthreadport.h",
     "void mp_thread_init(void *stack, uint32_t stack_len);\n",
     "// %s\n"
     "// (tools/patch_thread_state_tls.py), read in place by MP_STATE_THREAD.\n"
     "struct _mp_state_thread_t;\n"
     "extern __thread struct _mp_state_thread_t *moy_thread_state __attribute__((tls_model(\"local-exec\")));\n"
     "#define MOY_THREAD_STATE (moy_thread_state)\n"
     "\n"
     "void mp_thread_init(void *stack, uint32_t stack_len);\n" % MARKER),
    ("py/mpstate.h",
     "#define MP_STATE_THREAD(x) (mp_thread_get_state()->x)\n",
     "#ifndef MOY_THREAD_STATE // the port's, read in place\n"
     "#define MOY_THREAD_STATE (mp_thread_get_state())\n"
     "#endif\n"
     "#define MP_STATE_THREAD(x) (MOY_THREAD_STATE->x)\n"),
)


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched", "already", or
    raises SystemExit when a stock text does not match exactly once."""
    texts = {}
    for name, _stock, _patched in HUNKS:
        with open(os.path.join(mpy_dir, name), encoding="utf-8") as fh:
            texts[name] = fh.read()
    if MARKER in texts[FILE] and MARKER in texts["ports/esp32/mpthreadport.h"]:
        return "already"
    for name, stock, patched in HUNKS:
        n = texts[name].count(stock)
        if n != 1:
            sys.exit("!! thread-state patch did not apply -- %s's stock lines match %d "
                     "times (they changed shape); nothing written" % (name, n))
        texts[name] = texts[name].replace(stock, patched)
    for name, text in texts.items():
        with open(os.path.join(mpy_dir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir")
    a = ap.parse_args(argv)
    print("== thread-state TLS: %s" % apply(a.mpy_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
