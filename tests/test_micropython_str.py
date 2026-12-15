"""Code the boards and the browser run never calls a str method MicroPython
lacks, nor `Exception.__init__`. CPython has them, so every host test passes
and the first call on a board or in the browser is an AttributeError: Files'
`kind.capitalize()` crashed the browser console on open (2026-10-18), and
the editor handle's refusal of a too-big file, `Exception.__init__(self,
name)`, crashed the T-Deck when Notes opened a 600 KB download (#353)."""

import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# str methods CPython has and MicroPython's str does not, unambiguous enough
# to grep for (`title` is left out: the shell names its own `title()` verbs).
MISSING = ("capitalize", "swapcase", "casefold", "zfill", "expandtabs")
CALL = re.compile(r"\.(%s)\(" % "|".join(MISSING))
# An exception's own __init__ reached through its class: MicroPython's
# exception types carry none (`super().__init__(...)` is the form that runs).
EXC_INIT = re.compile(r"\b(Base)?Exception\.__init__\(")


def _shipped_lines():
    for top in ("runtime", "device", "system_carts"):
        for path in sorted(glob.glob(os.path.join(ROOT, top, "**", "*.py"),
                                     recursive=True)):
            if "%shost%s" % (os.sep, os.sep) in path:
                continue                  # the host's own: never shipped
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    yield os.path.relpath(path, ROOT), n, line.split("#", 1)[0], line.strip()


def test_shipped_code_calls_no_str_method_micropython_lacks():
    hits = ["%s:%d: %s" % (p, n, whole) for p, n, code, whole in _shipped_lines()
            if CALL.search(code)]
    assert not hits, "\n".join(hits)


def test_shipped_code_calls_no_exception_init_micropython_lacks():
    hits = ["%s:%d: %s" % (p, n, whole) for p, n, code, whole in _shipped_lines()
            if EXC_INIT.search(code)]
    assert not hits, "\n".join(hits)
