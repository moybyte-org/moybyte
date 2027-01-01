"""The kernel spine's native twin beyond the interface suite: the part of
native checks (tools/native_check.py --component spine) CI runs.

  * tests/test_moy_spine.py itself, run on the boards' VM -- the desktop
    MicroPython, both object models -- over the native module and over the
    Python twin, under a stand-in for the little of pytest it uses
    (tests/vm_suite.py);
  * the native module's own properties on that VM: the frame path's calls
    (top, has, index) allocate nothing, and what an object holds in C goes back
    when the collector drops it;
  * a seeded random walk of the whole API against the Python twin, every answer
    and every exception compared, for each native binding on the host;
  * the settings scanner against CPython's json: generated and corrupted text,
    accepted and refused as json.loads does, up to the three limits the store
    sets (an empty key, a lone surrogate in a key, 31 nested containers);
  * the API-sequence fuzz (native/moy_spine/fuzz_spine.c) under AddressSanitizer
    and UndefinedBehaviorSanitizer: #224's containment;
  * the placement rule of native/moy_kernel/moy_kernel.h, asserted
    in the sources: kernel data is PSRAM, and a ring a task writes is a take
    from THE SHARES' RINGS row (native/moy_play/moy_play.h).

The spine trace over the native module is tests/test_semantic_traces.py's.
"""

import json
import os
import random
import re
import subprocess

import pytest

import vm_suite
import spine_twin as moy_spine    # the oracle (tests/spine_twin.py)
from runtime import native_parts
from tools import native_check
from runtime import moy_spine_binding
from unix_mp import find_unix_mp, require_unix_mp

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NATIVE = moy_spine_binding.host_bindings()
SPINE_DIR = os.path.join(ROOT, "native", "moy_spine")

# Tests that need the host (a tmp store, the workstation), not a VM.
HOST_ONLY = ("test_the_settings_file_on_the_card_is_byte_identical",
             "test_a_legacy_system_json_reads_as_absent",
             "test_a_line_the_settings_reader_cannot_read_is_passed_over",
             "test_a_write_through_the_setter_reaches_the_card_with_no_persist_call",
             "test_the_settings_file_functions_are_the_c_rows")
# MicroPython's dict has no order, so the Python twin there reads a file's
# rows in the VM's order; the native twin keeps the file's.
# The settings file's reader and writer are C's alone: the twin has neither.
VM_NATIVE_ONLY = ("test_the_file_is_the_bytes_json_dumps_writes",
                  "test_the_settings_file_is_its_rows_sorted_one_a_line",
                  "test_a_file_view_is_the_file_in_the_c_sides_memory",
                  "test_a_write_takes_no_run_of_the_files_length_from_the_python_heap",
                  "test_the_settings_files_reader_passes_over_what_it_cannot_read",
                  "test_the_settings_file_keeps_only_keys_and_lines_it_can_read_back")


def _vm_suite(exe, tmp_path, native):
    """tests/test_moy_spine.py on `exe`: (passed, failed, output)."""
    return vm_suite.run(exe, tmp_path, "moy_spine", "test_moy_spine.py", native,
                        "moy_spine",
                        skip=HOST_ONLY + (() if native else VM_NATIVE_ONLY),
                        extra=("moy_index",))


@pytest.mark.parametrize("native", [True, False], ids=["native", "python"])
def test_the_suite_passes_on_the_vm(tmp_path, native):
    exe = require_unix_mp(
        "moy_spine",
        why="tests/test_moy_spine.py on the VM a board runs, over the native "
            "spine (sprint 2's twin).")
    passed, failed, text = _vm_suite(exe, tmp_path, native)
    assert failed == 0 and passed >= 20, text
    board = find_unix_mp("moy_spine", board_model=True)
    if board is not None:
        passed, failed, text = _vm_suite(board, tmp_path / "r32", native)
        assert failed == 0 and passed >= 20, text


# What the frame loop calls per frame, on the VM: nothing here may allocate.
FRAME_PATH = '''
import gc, sys
sys.path[:] = []
import moy_spine as sp
assert not hasattr(sp, "__file__"), "no native moy_spine in this binary"
st = sp.BackStack()
st.goto("menu")
st.goto("desktop")
for _ in range(3):
    st.top(); st.has("menu"); st.has("nope"); st.index("desktop"); st.depth()
gc.collect()
before = gc.mem_alloc()
for _ in range(300):
    st.top()
    st.has("menu")
    st.has("nope")
    st.index("desktop")
    st.depth()
    st.has(None)
print("ALLOC", gc.mem_alloc() - before)
'''

# Make and drop objects that hold C memory; the process must not grow.
FINALISERS = '''
import gc, sys
sys.path[:] = []
import moy_spine as sp
assert not hasattr(sp, "__file__"), "no native moy_spine in this binary"
TEXT = "{" + ", ".join('"key%d": "%s"' % (i, "v" * 90) for i in range(20)) + "}"


def pages():
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1])


def round_():
    s = sp.Settings()
    s.load(TEXT)
    reg = sp.AppRegistry()
    for i in range(8):
        reg.register("app%d" % i, "App %d" % i, (i, i))
    rt = sp.Returns(reg)
    rt.run("app1")
    t = sp.Table(1, "x", 256)
    for i in range(100):
        t.new(i)
    st = sp.BackStack()
    st.goto("menu")


for _ in range(300):
    round_()
gc.collect()
base = pages()
for i in range(3000):
    round_()
    if i % 50 == 0:
        gc.collect()
gc.collect()
print("GROWTH", (pages() - base) * 4096)
'''


def _vm_script(exe, tmp_path, name, source):
    script = tmp_path / (name + ".py")
    script.write_text(source)
    # The sanitizer run preloads libasan into pytest; the VM is not built with
    # it, and ASan's delayed frees would read as growth.
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    out = subprocess.run([exe, str(script)], capture_output=True, text=True,
                         timeout=300, env=env)
    assert out.returncode == 0, out.stderr or out.stdout
    return out.stdout


def _exes():
    exe = require_unix_mp(
        "moy_spine",
        why="The native spine on the VM a board runs: what its frame-path "
            "calls allocate and what its objects give back.")
    out = [("64-bit", exe)]
    board = find_unix_mp("moy_spine", board_model=True)
    if board is not None:
        out.append(("boards' model", board))
    return out


def test_the_frame_path_allocates_nothing(tmp_path):
    """top(), has() and index() hand out interned strs and ints: no object is
    made per call, so a frame that asks where it is costs the collector
    nothing (tests/test_frame_alloc.py is the same rule over the shell)."""
    for tag, exe in _exes():
        out = _vm_script(exe, tmp_path, "frame_" + tag[:2], FRAME_PATH)
        assert "ALLOC 0" in out, "%s: %s" % (tag, out)


def test_what_an_object_holds_in_c_goes_back_when_it_is_dropped(tmp_path):
    if not os.path.exists("/proc/self/statm"):
        pytest.skip("no /proc to read the process's size from")
    for tag, exe in _exes():
        out = _vm_script(exe, tmp_path, "final_" + tag[:2], FINALISERS)
        growth = int(re.search(r"GROWTH (-?\d+)", out).group(1))
        # 3000 rounds hold about 5 KB each in C: a missing finaliser is 15 MB
        assert growth < 3 << 20, "%s: grew %d bytes\n%s" % (tag, growth, out)


# -- a random walk against the Python twin -----------------------------------------

def _outcome(fn, *a):
    try:
        return ("ok", fn(*a))
    except TypeError:
        return ("type",)
    except OSError as e:
        return ("oserror", e.args[0])
    except MemoryError:
        return ("memory",)
    except ValueError as e:
        # StaleHandle is a ValueError in each module; JSON's decode error
        # is one too, and the twin says "value" for both of those.
        return ("stale",) if type(e).__name__ == "StaleHandle" else ("value",)


KINDS = ["launcher", "menu", "desk", "desktop", "settings", "files", "artwork",
         "calc"] + ["k%d" % i for i in range(40)] + ["", "x" * 16, "éé",
                                                       "x" * 15, None, 3]
KEYS = ["a", "b", "theme", "fs", "app_guard", 'q"q', "b\\s", "n\nl", "é",
        "\U0001f600", "k\x7f", "x y", "", None, 5]
VALUES = ["1", "-0", "0.5e+3", "true", "null", "NaN", '"s"', '"\\u00e9\\n"',
          "[]", "{}", '[1, 2, {"a": null}]', " 7 ", "01", "[1,]", "", "'x'",
          "[" * 31 + "]" * 31, "[" * 32 + "]" * 32, 7, None]
PYVALUES = [1, -3, 2 ** 40, "x", "caf\u00e9\n\"", None, True, False, [1, 2],
            {"a": [True, None]}, 1.5, [], {}, [[[]]], "", object(), (1, 2)]


def _canon(settings):
    """A settings store's file as JSON would read it, for comparing twins whose
    key escapes differ in spelling."""
    return json.loads(settings.dump())


@pytest.mark.parametrize("name", sorted(NATIVE))
def test_a_random_walk_agrees_with_the_python_twin(name):
    """Tens of thousands of calls in a seeded order across every component,
    with kinds that repeat, handles live, released and forged, tables filled to
    the brim and drained, and text the store refuses: the native twin answers
    each exactly as the oracle, tests/spine_twin.py, does."""
    rnd = random.Random(1)
    nat = NATIVE[name]
    ref = moy_spine

    def pair(make):
        return make(ref), make(nat)

    tables = []

    def new_table():
        kind, slots = rnd.choice([(1, 4), (2, 256), (3, 1), (15, 8), (7, 3)])
        tables.append(pair(lambda m: m.Table(kind, "t%d" % kind, slots)))

    new_table()
    apps = pair(lambda m: m.AppRegistry())
    back = pair(lambda m: m.BackStack())
    returns = (ref.Returns(apps[0]), nat.Returns(apps[1]))
    saved = ([], [])                # the rows at each write, in order
    landing = [True]                # whether a write lands: the hooks' answer

    def hook(i):
        def save():
            saved[i].append(json.loads(sets[i].dump()))
            return landing[0]
        return save

    sets = (ref.Settings(hook(0)), nat.Settings(hook(1)))
    seen = [0, -1, 1 << 40, None, "7", 2.0, 1 << 30, (1 << 30) - 1]

    def both(objs, op, *args):
        got = (_outcome(getattr(objs[0], op), *args),
               _outcome(getattr(objs[1], op), *args))
        return got

    def agree(got, step):
        assert got[0] == got[1], (step, got)

    for step in range(40000):
        k = rnd.random()
        if k < 0.17:                                     # the handle tables
            if rnd.random() < 0.01:
                new_table()
            objs = rnd.choice(tables)
            hs = objs[0].handles()
            h = (rnd.choice(hs) if hs and rnd.random() < 0.6
                 else rnd.choice(seen))
            op = rnd.choice(("new", "new", "get", "valid", "release", "put"))
            args = ({"new": (step,), "put": (h, step)}).get(op, (h,))
            got = both(objs, op, *args)
            if op == "new" and got[0][0] == "ok":
                got = tuple(("ok", None) if g[0] == "ok" else g for g in got)
                # the two tables handed out the same handle
                assert objs[0].handles() == objs[1].handles(), step
            if op == "release" and got[0][0] == "ok":
                seen.append(h)
            agree(got, step)
            if got[0][0] == "ok" and isinstance(got[0][1], int) \
                    and op != "get":
                seen.append(got[0][1])
        elif k < 0.30:                                   # the registry
            op = rnd.choice(("register", "register", "find", "get"))
            if op == "register":
                i = rnd.randrange(80)
                aid = rnd.choice(["app%d" % i] * 3 + KINDS[:6] + [None, "", 3])
                title = rnd.choice(["T%d" % i, "é", "", 42, None])
                size = rnd.choice([None, (i, i + 1), [3, 4], (-2, 1 << 31),
                                   (1 << 31, 0)])
                got = both(apps, "register", aid, title, size)
                if got[0][0] == "ok":
                    assert got[0] == got[1], (step, got)
            elif op == "find":
                got = both(apps, "find", rnd.choice(["app%d" % rnd.randrange(80),
                                                     "menu", "", None, 7]))
            else:
                hs = apps[0].handles()
                h = (rnd.choice(hs) if hs and rnd.random() < 0.7
                     else rnd.choice(seen))
                for meth in ("app_id", "title", "min_size",
                             "valid"):
                    agree(both(apps, meth, h), (step, meth))
                continue
            agree(got, step)
            assert apps[0].handles() == apps[1].handles()
        elif k < 0.50:                                   # the back-stack
            op = rnd.choice(("goto", "goto", "goto", "remove", "has", "index"))
            kind = rnd.choice(KINDS)
            if rnd.random() < 0.02:
                for i in range(40):
                    agree(both(back, "goto", "z%d" % i), (step, i))
            if rnd.random() < 0.05:                      # the restore op
                n = rnd.choice((0, 1, 2, 3, 5, 31, 32))
                ks = [rnd.choice(KINDS[1:12] if rnd.random() < 0.9 else KINDS)
                      for _ in range(n)]
                if n > 5 and rnd.random() < 0.8:
                    ks = ["r%d" % i for i in range(n)]
                agree(both(back, "restore", ks), (step, "restore", ks))
            agree(both(back, op, kind), step)
            if step % 7 == 0:
                assert back[0].kinds() == back[1].kinds(), step
                assert both(back, "top")[0] == both(back, "top")[1]
                assert back[0].depth() == back[1].depth()
        elif k < 0.62:                                   # the return records
            op = rnd.choice(("run", "spend", "route", "note", "take_back",
                             "caller", "back"))
            if op == "run":
                a = rnd.choice(KINDS + ["app%d" % rnd.randrange(80)] + [None])
                agree((_outcome(returns[0].run, a), _outcome(returns[1].run, a)),
                      step)
            elif op in ("route", "note"):
                a = (rnd.random() < 0.5,) if op == "route" else (
                    rnd.choice(KINDS + ["app%d" % rnd.randrange(80)]),)
                agree(both(returns, op, *a), step)
            else:
                agree(both(returns, op), step)
            agree(both(returns, "caller"), (step, "caller"))
            agree(both(returns, "back"), (step, "back"))
        else:                                            # the settings rows
            op = rnd.choice(("set", "set", "set_text", "set_text", "get", "text",
                             "delete", "load", "adopt", "flush", "unlanded", "land", "stamp"))
            key = rnd.choice(KEYS)
            persist = rnd.random() < 0.7
            if op == "set":
                got = both(sets, "set", key, rnd.choice(PYVALUES), persist)
            elif op == "set_text":
                v = rnd.choice(VALUES)
                if isinstance(v, str) and rnd.random() < 0.3:
                    v = bytearray(v.encode())       # its UTF-8 bytes, as a caller edits them
                got = both(sets, "set_text", key, v, persist)
            elif op == "get":
                got = both(sets, "get", key, rnd.choice([None, 0, "d"]))
            elif op == "delete":
                got = both(sets, "delete", key, persist)
            elif op in ("flush", "unlanded"):
                got = both(sets, op)
            elif op == "land":                       # the writes start or stop landing
                landing[0] = rnd.random() < 0.5
                got = (("ok", None), ("ok", None))
            elif op == "load":
                members = {rnd.choice(KEYS[:12]): rnd.choice(
                    [1, "x", None, [1, 2], {"a": [True]}, 1.5, "é"])
                    for _ in range(rnd.randrange(5))}
                got = both(sets, "load", json.dumps(members))
            elif op == "adopt":
                members = {rnd.choice(KEYS[:12]): rnd.choice(
                    [1, "x", None, [1, 2], {"a": [True]}, 1.5, "é"])
                    for _ in range(rnd.randrange(5))}
                got = both(sets, "adopt", members)
            else:
                got = both(sets, op, key)
            assert repr(got[0]) == repr(got[1]), (step, op, got)    # NaN is not NaN
            assert sets[0].keys() == sets[1].keys(), step
            assert _canon(sets[0]) == _canon(sets[1]), step
            assert sets[0].dirty() == sets[1].dirty(), step
            assert saved[0] == saved[1], step
            for kk in sets[0].keys():
                assert sets[0].text(kk) == sets[1].text(kk), (step, kk)
                assert repr(sets[0].get(kk)) == repr(sets[1].get(kk)), (step, kk)
    for objs in tables:
        assert objs[0].handles() == objs[1].handles()
    assert apps[0].handles() == apps[1].handles()
    assert back[0].kinds() == back[1].kinds()


# -- the settings scanner against CPython's json ---------------------------------

def _json_values(rnd, depth=0):
    k = rnd.random()
    if depth > 6 or k < 0.3:
        return rnd.choice([
            None, True, False, 0, -1, 7, 2 ** 70, 1.5, -0.0, 1e300, float("nan"),
            float("inf"), "", "a", "café", "q\"uote", "back\\slash",
            "nl\nx", "\x00\x1f", "\U0001f600", " ", "\ud800", "\x7f"])
    if k < 0.65:
        return [_json_values(rnd, depth + 1) for _ in range(rnd.randrange(4))]
    return {rnd.choice(["a", "b", "k", "café", "q\"", "\U0001f600", "n\n",
                        "\x01", "x" * rnd.randrange(1, 6)]):
            _json_values(rnd, depth + 1) for _ in range(rnd.randrange(4))}


def _depth(v):
    if isinstance(v, dict):
        v = list(v.values())
    elif not isinstance(v, list):
        return 0
    return 1 + max([_depth(x) for x in v] or [0])


def _whitespaced(rnd, text):
    """`text` with spaces, tabs and newlines between its tokens, outside strings."""
    out, in_str, esc = [], False, False
    for ch in text:
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{}[],:" and rnd.random() < 0.3:
            out.append(rnd.choice([" ", "\t", "\n", "\r", "  "]))
        out.append(ch)
    return "".join(out)


def _corrupt(rnd, text):
    if not text:
        return text
    at = rnd.randrange(len(text))
    how = rnd.randrange(5)
    if how == 0:
        return text[:at]
    if how == 1:
        return text[:at] + text[at + 1:]
    if how == 2:
        return text[:at] + rnd.choice('{}[]",:\\ \t-+.eE0x') + text[at:]
    if how == 3:
        return text[:at] + rnd.choice('{}[]",:\\ae0\n\x01') + text[at + 1:]
    return text + rnd.choice(["x", " ", ",", "}", "{}", "\x00"])


def _expected(text):
    """What the store must do with `text`: the rows (key, value) it holds, or
    None for a refusal -- json.loads, less the three limits."""
    if any(0xD800 <= ord(c) <= 0xDFFF for c in text):
        return None             # a str with a surrogate in it has no UTF-8
    try:
        d = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(d, dict):
        return None
    for k, v in d.items():
        if not k or any(0xD800 <= ord(c) <= 0xDFFF for c in k):
            return None
        if _depth(v) > 31:
            return None
    return d


@pytest.mark.parametrize("name", sorted(NATIVE))
def test_the_scanner_agrees_with_cpythons_json(name):
    """Generated objects, written every way json.dumps can and with whitespace
    in every gap, and the same text with a byte broken: the scanner takes
    exactly what json.loads takes (less an empty key, a lone surrogate in a
    key and a value nested past 31 containers, and a str that has no UTF-8), holds each value as text that
    parses to what json.loads made of it, and a refusal changes nothing."""
    rnd = random.Random(2)
    sp = NATIVE[name]
    accepted = refused = 0
    for case in range(4000):
        members = {rnd.choice(["a", "b", "theme", "café", "q\"", "n\n",
                               "\U0001f600", "\x01", "k%d" % rnd.randrange(30)]):
                   _json_values(rnd) for _ in range(rnd.randrange(6))}
        if rnd.random() < 0.05:
            members[rnd.choice(["", "\ud800", "\udc00"])] = 1
        if rnd.random() < 0.05:
            members["deep"] = _nest(rnd.randrange(28, 36))
        text = json.dumps(members, ensure_ascii=rnd.random() < 0.5,
                          indent=rnd.choice([None, None, 1, "\t"]),
                          separators=rnd.choice([None, (",", ":"), (" , ", " : ")]))
        if rnd.random() < 0.4:
            text = _whitespaced(rnd, text)
        if rnd.random() < 0.5:
            text = _corrupt(rnd, text)
        want = _expected(text)
        s = sp.Settings()
        s.set("before", 1)
        got = _outcome(s.load, text)
        if want is None:
            assert got[0] in ("value", "type"), (case, text, got)
            assert s.keys() == ["before"] and s.get("before") == 1, (case, text)
            refused += 1
            continue
        accepted += 1
        assert got == ("ok", len(want)), (case, text, got)
        assert s.keys() == list(want), (case, text)
        for k, v in want.items():
            assert json.dumps(json.loads(s.text(k))) == json.dumps(v), (case, k)
        # the file it writes is the same object, and loads to itself
        assert json.dumps(json.loads(s.dump())) == json.dumps(want)
        again = sp.Settings()
        assert again.load(s.dump()) == len(want)
        assert again.dump() == s.dump()
    assert accepted > 800 and refused > 800, (accepted, refused)


def _nest(n):
    return json.loads("[" * n + "]" * n)


# -- the fuzz, under the sanitizers ------------------------------------------------

def test_the_api_fuzz_runs_clean_under_the_sanitizers():
    """fuzz_spine's seeded programs, built with ASan and UBSan: every answer
    checked against its model, every byte returned."""
    got = native_check.fuzz_seeded("c", seed=1, runs=150,
                                   comp=native_parts.SPINE)
    if got is None:
        if os.environ.get("CI"):
            pytest.fail("no C compiler with AddressSanitizer here")
        pytest.skip("no C compiler with AddressSanitizer here")
    ok, secs, out = got
    assert ok, out[-4000:]
    assert "150 programs" in out, out


# -- the placement rule --------------------------------------------------------------

def _code(path):
    """A C file's code with comments and string literals blanked."""
    with open(path) as f:
        text = f.read()
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return re.sub(r'"(\\.|[^"\\])*"', '""', text)


ALLOC_CALLS = re.compile(r"\b(malloc|calloc|realloc|free|heap_caps_\w+|m_malloc"
                         r"\w*|m_new\w*|m_del\w*|m_realloc\w*)\s*\(")


def test_kernel_data_is_allocated_from_psram():
    """native/moy_kernel/moy_kernel.h: kernel data is PSRAM unless it is
    latency-bound. The components allocate only through the table's
    allocator; the binding's allocator is one moy_kalloc (moy_kmem.h) asking
    for PSRAM first and the default heap only on a board with none; and the
    one thing the binding keeps on the VM's heap is a Table's row objects,
    which the collector must see."""
    for name in ("moy_htab.c", "moy_route.c", "moy_settings.c", "moy_ledger.c",
                 "moy_json.c"):
        hits = ALLOC_CALLS.findall(_code(os.path.join(SPINE_DIR, name)))
        assert not hits, "%s allocates by itself: %s" % (name, hits)
    binding = _code(os.path.join(SPINE_DIR, "modmoy_spine.c"))
    m = re.search(r"static void \*spine_alloc\(size_t n\) \{.*?\n\}", binding, re.S)
    assert m, "no allocator in modmoy_spine.c"
    alloc = m.group(0)
    assert "moy_kalloc(" in alloc
    for flag in ("MOY_KMEM_PSRAM", "MOY_KMEM_INTERNAL_IF_NONE", "MOY_KMEM_ZERO"):
        assert flag in alloc, flag
    assert "MOY_KMEM_INTERNAL_OK" not in alloc
    # The flag's meaning is the allocator's: internal SRAM only where the
    # board has no PSRAM at all.
    kmem = _code(os.path.join(os.path.dirname(SPINE_DIR), "moy_kernel", "moy_kmem.c"))
    assert re.search(r"MOY_KMEM_INTERNAL_IF_NONE\)\s*&&\s*heap_caps_get_total_size\("
                     r"MALLOC_CAP_SPIRAM\) == 0", kmem)
    # One platform header decides the board (an #ifdef ESP_PLATFORM here would
    # build calloc into every board and spend internal SRAM).
    raw = open(os.path.join(SPINE_DIR, "modmoy_spine.c")).read()
    assert "esp_heap_caps.h" not in raw and "ESP_PLATFORM" not in raw
    outside = ALLOC_CALLS.findall(binding.replace(alloc, " "))
    assert sorted(outside) == ["m_new0"], outside


def test_the_shares_rows_hold_what_the_kernel_places_in_psram():
    """THE SHARES' ROWS (native/moy_play/moy_play.h) are caps the PSRAM ledger
    (native/moy_kernel/moy_mem.h) holds its takers to: the lines allocate
    nothing of their own, and a ring a task writes -- PSRAM by the rule above
    (native/moy_input/moy_input.c) -- is a take from the ledger's RINGS row and
    a give back to it, while an ISR's internal ring stays under the kernel's
    internal cap and takes nothing."""
    play = os.path.join(ROOT, "native", "moy_play")
    shares = _code(os.path.join(play, "moy_shares.c"))
    assert not ALLOC_CALLS.findall(shares), "the lines allocate"
    code = _code(os.path.join(ROOT, "native", "moy_input", "moy_input.c"))
    new = re.search(r"static moy_input_ring_t \*ring_new\(.*?\n\}", code, re.S).group(0)
    assert "!internal && moy_mem_take" in new
    assert "moy_mem_kind_row(RINGS_KIND)" in new
    drop = re.search(r"static void ring_drop\(.*?\n\}", code, re.S).group(0)
    assert "!g->internal && moy_mem_give" in drop
    # every ring the input table frees goes through the drop
    outside = code.replace(new, " ").replace(drop, " ")
    assert re.findall(r"\bring_free\(", outside) == ["ring_free("]   # the definition


def test_the_cpython_host_runs_the_c_spine():
    """The host's console runs the C spine as every image does: the `runtime`
    package registers native/moy_spine's ctypes binding as `moy_spine`, and
    the Python twin is only the suites' oracle (tests/spine_twin.py)."""
    import sys
    import runtime
    from runtime import console_spine  # noqa: F401  (imports the spine)
    assert sys.modules["moy_spine"] is runtime.moy_spine
    assert runtime.moy_spine.IMPL == "c"
    assert runtime.moy_spine is not moy_spine     # this file's oracle


def test_a_service_is_forgotten_as_the_reference_forgets_it():
    import moy_spine
    import spine_twin
    rnd = random.Random(23)
    names = ["a.b", "k\u00e9n.jet", "kenny.a_long_name_for_a_jet", "kenny.a_long_name_for_a_jar", 'q"q.x']
    guards = ["service:" + n[:23] for n in names] + ["front:a.b"]
    odd = [None, 7, "a.b", ["a.b"], {}, []]
    for step in range(400):
        sets = [mod.Settings(lambda: True) for mod in (spine_twin, moy_spine)]
        for key in ("service_run", "service_restart", "service_need", "autorun_guard", "autorun_off", "consent"):
            mine = guards if key.startswith("autorun") else names
            some = rnd.sample(mine, rnd.randrange(len(mine)))
            v = rnd.choice(odd) if rnd.random() < 0.15 else \
                some + rnd.choice([[], [3, {"x": some}]]) if key == "autorun_off" else \
                {n: rnd.choice([True, "\u00e9", [1, "x"], {"a": 1.5}]) for n in some}
            for s in sets:
                s.set(key, v, False)
        name = rnd.choice(names)
        consent = rnd.random() < 0.5
        got = [s.forget_service(name, consent) for s in sets]
        assert got[0] is got[1], (step, name, got)
        assert _canon(sets[0]) == _canon(sets[1]), (step, name)


def test_a_board_s_classes_have_the_host_binding_s_names():
    """The console's host tests run on the binding's classes and a board on the module's: a name
    only one has fails on the board alone. (CrashGuard's are tests/test_ledger_twin.py's.)"""
    from runtime import moy_spine as bound
    src = open(os.path.join(HERE, "..", "native", "moy_spine", "modmoy_spine.c")).read()
    tables = {"table": "Table", "apps": "AppRegistry", "back": "BackStack", "returns": "Returns",
              "settings": "Settings", "prefs": "Prefs"}
    for table, name in tables.items():
        rows = re.search(r"%s_locals_table\[\] = \{(.*?)\n\};" % table, src, re.S).group(1)
        board = {n for n in re.findall(r"MP_QSTR_(\w+)\)", rows) if n[0] != "_"}
        host = {n for n in dir(getattr(bound, name)) if n[0] != "_"}
        assert board == host, (name, board ^ host)
