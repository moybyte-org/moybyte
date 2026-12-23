#!/usr/bin/env python3
"""A socket's waits are seen by the console: named, and off the watchdog.

    python3 tools/patch_socket_wait.py <micropython checkout>

The esp32 port's `socket` waits with the GIL given up. This raises
`moy_socket_waits` around each such wait, so that the runaway watch
(native/moy_play/moy_play.h) can say a cart it stopped was waiting for the
network. And a name's lookup is one call into lwIP that nothing interrupts,
about 7 s for each server that does not answer and up to three of them: it
runs off the task watchdog (moy_kernel_watch_off, where the image has the
kernel), or a dead name server restarted the console under any script that
looked a name up, and an exception scheduled meanwhile is raised as it returns.

Applied by `moybyte_patch_socket_wait` in tools/esp32_build_lib.sh, to
`ports/esp32/modsocket.c`. All-or-nothing: each hunk must match exactly once
or nothing is written and the exit is non-zero, naming it. A tree already
carrying this version is left as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: a socket's waits are seen"

HUNKS = [
    ("ports/esp32/modsocket.c", "waits",
     "static const char *TAG = \"modsocket\";\n",
     "static const char *TAG = \"modsocket\";\n"
     "\n"
     "// %s (tools/patch_socket_wait.py): every wait\n"
     "// here gives the GIL up, and is one while it does.\n"
     "volatile uint8_t moy_socket_waits;\n"
     "bool moy_kernel_watch_off(void);\n"
     "void moy_kernel_watch_on(void);\n"
     "#pragma weak moy_kernel_watch_off\n"
     "#pragma weak moy_kernel_watch_on\n"
     "\n"
     "static inline void socket_wait_begin(void) {\n"
     "    moy_socket_waits = 1;\n"
     "    MP_THREAD_GIL_EXIT();\n"
     "}\n"
     "static inline void socket_wait_end(void) {\n"
     "    MP_THREAD_GIL_ENTER();\n"
     "    moy_socket_waits = 0;\n"
     "}\n"
     "#undef MP_THREAD_GIL_EXIT\n"
     "#undef MP_THREAD_GIL_ENTER\n"
     "#define MP_THREAD_GIL_EXIT() socket_wait_begin()\n"
     "#define MP_THREAD_GIL_ENTER() socket_wait_end()\n" % MARKER),
    ("ports/esp32/modsocket.c", "lookup begins",
     "    MP_THREAD_GIL_EXIT();\n"
     "\n"
     "    // The ai_canonname field is used below, so set the hint.\n",
     "    bool off = moy_kernel_watch_off != NULL && moy_kernel_watch_off();\n"
     "    MP_THREAD_GIL_EXIT();\n"
     "\n"
     "    // The ai_canonname field is used below, so set the hint.\n"),
    ("ports/esp32/modsocket.c", "lookup ends",
     "    MP_THREAD_GIL_ENTER();\n"
     "\n"
     "    // Per docs: instead of raising gaierror",
     "    MP_THREAD_GIL_ENTER();\n"
     "    if (off) {\n"
     "        moy_kernel_watch_on();\n"
     "    }\n"
     "    if (MP_STATE_THREAD(mp_pending_exception) != MP_OBJ_NULL) {\n"
     "        // what came while it ran is the answer, not the lookup's own\n"
     "        if (*res != NULL) {\n"
     "            lwip_freeaddrinfo(*res);\n"
     "            *res = NULL;\n"
     "        }\n"
     "        check_for_exceptions();\n"
     "    }\n"
     "\n"
     "    // Per docs: instead of raising gaierror"),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the reset a
    tree carrying another version needs."""
    rel = HUNKS[0][0]
    path = os.path.join(mpy_dir, rel)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state({rel: text}, MARKER, k, mpy_dir, os.path.basename(__file__)) == "applied":
        return "already"
    for _, name, old, new in hunks:
        n = text.count(old)
        if n != 1:
            sys.exit("!! socket wait patch did not apply -- %s hunk %r matches %d times "
                     "(the stock lines changed shape); nothing written" % (rel, name, n))
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its esp32 port)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched ports/esp32/modsocket.c: a socket's waits are seen, a lookup "
              "is off the watchdog")


if __name__ == "__main__":
    main()
