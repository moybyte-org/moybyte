"""A FreeRTOS wait in native/ is never shorter than one tick (moy_platform.h,
THE TICKS).

`pdMS_TO_TICKS` rounds down, and the boards run FreeRTOS at
CONFIG_FREERTOS_HZ=100, so a wait of 1-9 ms is 0 ticks: a take that returns
at once, a delay that is a bare yield. The bounce worker's 5 ms waits spun it
above the VM on the VM's core for as long as the engine ran (#248), and the
LoRa radio's stop waited 50 yields where it meant 100 ms. So in our own C a
constant handed to `pdMS_TO_TICKS` is a tick or more, and a computed one goes
through `moy_ticks` (at least `ms`, rounded up) or `moy_ticks_by` (a pace, by
`ms`, never 0 ticks). Vendored files (every `*_vendor.json`
under native/ names its files) are as upstream wrote them.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native"

# The boards' FreeRTOS tick: ESP-IDF's default, which no sdkconfig.board
# changes (test_the_boards_keep_the_tick_this_guard_reads).
TICK_HZ = 100
TICK_MS = 1000 // TICK_HZ

CALL = re.compile(r"pdMS_TO_TICKS\(")
LITERAL = re.compile(r"^\(?\s*(\d+)[uUlL]*\s*\)?$")
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def vendored():
    out = set()
    for pin in NATIVE.rglob("*_vendor.json"):
        if ".staged" in pin.parts:
            continue
        files = json.loads(pin.read_text()).get("files") or {}
        out.update(ROOT / f for f in files)
    return out


def sources():
    skip = vendored()
    for p in sorted(NATIVE.rglob("*")):
        if p.suffix in (".c", ".h") and ".staged" not in p.parts and ".build" not in p.parts \
                and p not in skip:
            yield p


def defines():
    """{NAME: value text} of every #define in our native sources."""
    out = {}
    for p in sources():
        for m in re.finditer(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)[ \t]+([^\n/]+)",
                             p.read_text(errors="replace"), re.M):
            out.setdefault(m.group(1), m.group(2).strip())
    return out


def code(text):
    """`text` with its comments blanked, newlines kept."""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    return re.sub(r"/\*.*?\*/|//[^\n]*", blank, text, flags=re.S)


def calls(text):
    """The argument text of every pdMS_TO_TICKS( call, with its line."""
    for m in CALL.finditer(code(text)):
        i = m.end()
        depth = 1
        j = i
        while j < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        yield text.count("\n", 0, m.start()) + 1, text[i:j - 1].strip()


def value(arg, defs, seen=()):
    """The constant `arg` stands for, in ms, or None when it is computed."""
    m = LITERAL.match(arg)
    if m:
        return int(m.group(1))
    if NAME.match(arg) and arg in defs and arg not in seen:
        return value(defs[arg], defs, seen + (arg,))
    return None


def test_no_wait_in_our_c_is_shorter_than_a_tick():
    defs = defines()
    bad = []
    for p in sources():
        text = p.read_text(errors="replace")
        if "pdMS_TO_TICKS(" not in text:
            continue
        for line, arg in calls(text):
            if "#define" in text.splitlines()[line - 1]:
                continue                    # moy_ticks' own definition
            ms = value(arg, defs)
            rel = p.relative_to(ROOT)
            if ms is None:
                bad.append("%s:%d pdMS_TO_TICKS(%s) is computed: moy_ticks or moy_ticks_by"
                           % (rel, line, arg))
            elif 0 < ms < TICK_MS:
                bad.append("%s:%d pdMS_TO_TICKS(%s) is %d ms, 0 ticks at %d Hz: a tick, "
                           "or taskYIELD() where a yield is meant" % (rel, line, arg, ms, TICK_HZ))
    assert not bad, "\n".join(bad)


def test_the_boards_keep_the_tick_this_guard_reads():
    frags = sorted((ROOT / "firmware").glob("*/boards/*/sdkconfig.board"))
    frags.append(NATIVE / "moy_installer" / "app" / "sdkconfig.installer")
    assert len(frags) > 2
    for frag in frags:
        assert "CONFIG_FREERTOS_HZ" not in frag.read_text(), \
            "%s sets the tick: TICK_HZ here follows it" % frag.relative_to(ROOT)


def _helper(name):
    """`name`'s body from moy_platform.h, as a Python function of ms at the
    boards' tick."""
    text = (NATIVE / "moy_kernel" / "moy_platform.h").read_text()
    m = re.search(r"static inline TickType_t %s\(uint32_t ms\) \{(.*?)\n\}" % name, text, re.S)
    assert m, "%s is in moy_platform.h" % name
    body = m.group(1).replace("(TickType_t)", "").replace("TickType_t ", "")
    body = re.sub(r"(\d+)u\b", r"\1", body).replace("configTICK_RATE_HZ", str(TICK_HZ))
    body = body.replace("/", "//").replace("||", " or ").replace(";", "")
    body = re.sub(r"return (.+) \? (.+) : (.+)", r"return (\2) if (\1) else (\3)", body)
    lines = [ln.strip() for ln in body.strip().splitlines()]
    src = "def f(ms):\n" + "".join("    %s\n" % ln for ln in lines)
    scope = {}
    exec(src, scope)
    return scope["f"]


MS = (0, 1, 2, 5, 9, 10, 11, 15, 19, 20, 100, 1999)


def test_moy_ticks_rounds_a_wait_up_to_a_whole_tick():
    """moy_ticks, the wait of at least `ms`: its formula, read from the
    header, evaluated at the boards' tick."""
    f = _helper("moy_ticks")
    assert [f(ms) for ms in MS] == [0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 10, 200]


def test_moy_ticks_by_rounds_a_pace_down_and_never_to_nothing():
    """moy_ticks_by, the pace: by `ms`, a tick where none fits."""
    f = _helper("moy_ticks_by")
    assert [f(ms) for ms in MS] == [0, 1, 1, 1, 1, 1, 1, 1, 1, 2, 10, 199]
