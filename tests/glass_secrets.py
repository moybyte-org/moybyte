"""The on-glass suite prints no password and no network's name (owner).

Every reader of a saved network goes through here: `networks` and
`bench_network` give the passwords as Secret, whose repr is hidden, and
`hide` keeps each value for the report hook, which takes a failed check's
arguments out of its report and blanks the values wherever else they stand:
the assertion, the exception's text, the captured output. tests/glass/conftest.py
takes the hook, so the pass's log and its JUnit file hold neither."""

import json
import os

import pytest

_HIDDEN = {}                    # value -> what stands for it


class Secret(str):
    """A password: its characters are a str's, its repr says nothing."""

    def __repr__(self):
        return "<password>"


class SecretBytes(bytes):
    """A file that holds passwords."""

    def __repr__(self):
        return "<%d secret bytes>" % len(self)


def hide(*values, what="***"):
    """Blank `values` in every report from here on. One under four
    characters is left: it is a part of too many words."""
    for v in values:
        if v and len(v) >= 4:
            raw = v.encode()
            for form in (str(v), str.__repr__(v)[1:-1], bytes.__repr__(raw)[2:-1],
                         json.dumps(v)[1:-1], raw.hex()):
                _HIDDEN[form] = what


def networks(doc):
    """{ssid: its password, a Secret} of a wifi.json's bytes (None: none)."""
    saved = {n["ssid"]: Secret(n.get("password") or "")
             for n in json.loads(doc or b"{}").get("networks", []) if n.get("ssid")}
    hide(*saved, what="<network>")
    hide(*saved.values())
    return saved


def bench_network():
    """(ssid, password) of the bench network MOYBYTE_BENCH_WIFI's file names:
    its first, or MOYBYTE_BENCH_SSID; None where there is none."""
    path = os.environ.get("MOYBYTE_BENCH_WIFI")
    if not path:
        return None
    with open(path, "rb") as f:
        saved = networks(f.read())
    want = os.environ.get("MOYBYTE_BENCH_SSID")
    return next(((s, p) for s, p in saved.items() if not want or s == want), None)


def blank(text):
    for v in sorted(_HIDDEN, key=len, reverse=True):
        text = text.replace(v, _HIDDEN[v])
    return text


def _blank_report(rep):
    long = rep.longrepr
    if isinstance(long, str):
        rep.longrepr = blank(long)
    elif isinstance(long, tuple):               # a skip: (path, line, reason)
        rep.longrepr = long[:2] + (blank(long[2]),)
    elif long is not None:
        for tb, crash, _descr in getattr(long, "chain", None) or [(long.reprtraceback, long.reprcrash, None)]:
            if crash is not None:
                crash.message = blank(crash.message)
            for entry in tb.reprentries:
                entry.lines = [blank(ln) for ln in entry.lines]
                entry.reprfuncargs = entry.reprlocals = None
    rep.sections = [(name, blank(text)) for name, text in rep.sections]


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    _blank_report((yield).get_result())
