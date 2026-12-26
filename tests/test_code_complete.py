"""The Code tab's completion engine (runtime/editors/code_complete.py, #263):
its candidates, their ranking, the scopes it reads, members after a dot,
the verb table's signatures and words, and the call the caret is in, for
Python and Lua alike; and the same answers on the boards' MicroPython."""

import array
import json
import subprocess

import pytest

from runtime import code_complete as C
from runtime.cart_verbs import CART_VERBS

PY = """BW = 44
score = 0
import math


def _spawn(s, speed):
    count = 3
    s[0] = rnd(W - 8)
    @


def _draw():
    cls(1)
    lives = 3
    spr(1, x, 2)


class Ball:
    def __init__(self):
        self.vx = 0
        self.vy = 0

    def bounce(self, k):
        self.vx = -self.vx
"""

LUA = """local speed = 3
score = 0

function update(dt)
  local px = 0
  for i, v in ipairs(things) do
    @
  end
end

function other(amount)
  local zz = 1
end

function player.jump(height)
end
"""


def _doc(src):
    """`src`'s lines and the caret where its `@` is (the `@` taken out)."""
    lines = src.split("\n")
    for r, ln in enumerate(lines):
        c = ln.find("@")
        if c >= 0:
            lines[r] = ln[:c] + ln[c + 1:]
            return lines, r, c
    raise AssertionError("no caret")


def _at(src, word, lang="python", **kw):
    """The candidates where `word` is typed at the caret."""
    lines, r, c = _doc(src)
    lines[r] = lines[r][:c] + word + lines[r][c:]
    e = kw.pop("engine", None) or C.Engine(CART_VERBS)
    return e.complete(lines, r, c + len(word), lang, **kw)


def _names(got):
    return [n for n, _k in got]


# -- candidates and their kinds -------------------------------------------------

def test_the_caret_functions_names_come_first_then_the_files_then_the_api():
    got = _at(PY, "s", explicit=True, most=30)
    names = _names(got)
    assert names[:2] == ["s", "speed"]
    kinds = dict(got)
    assert kinds["speed"] == C.PARAM and kinds["score"] == C.VAR
    assert names.index("speed") < names.index("score") and names.index("speed") < names.index("spr")


def test_another_functions_locals_are_words_below_the_scope():
    got = dict(_at(PY, "li", most=20))
    assert got["lives"] == C.WORD                # _draw's, not _spawn's


def test_a_local_beats_a_verb_and_a_verb_a_keyword():
    names = _names(_at(PY, "co", most=20))
    assert names[0] == "count"
    assert names.index("col") < names.index("continue")


def test_fuzzy_matching_word_starts_then_any_order_kept_chars():
    assert _names(_at(PY, "mkl"))[0] == "make_layer"
    assert "music_stop" in _names(_at(PY, "ms", most=20))
    assert "btnp" in _names(_at(PY, "btp", most=20))
    lines = ["drawPlayer = 1", "dP"]
    assert C.Engine(CART_VERBS).complete(lines, 1, 2, "python")[0][0] == "drawPlayer"
    # the first character on a word start: "ayer" is no match for make_layer
    assert "make_layer" not in _names(_at(PY, "ayer", most=50))


def test_a_prefix_ranks_over_a_fuzzy_match_and_its_case_over_another():
    names = _names(_at(PY, "spr", most=20, explicit=True))
    assert names[0] == "spr"
    assert names.index("spr") < names.index("sspr")


def test_a_name_taken_ranks_higher_the_next_time():
    e = C.Engine(CART_VERBS)
    first = _names(_at(PY, "c", engine=e, most=20))
    assert first.index("circ") > first.index("cls")
    e.accepted("circ")
    e.end()
    assert _names(_at(PY, "c", engine=e, most=20))[0] == "circ"


def test_no_list_in_a_string_a_comment_a_number_or_a_name_being_made():
    for line in ('    x = "sp', "    # sp", "    x = 1", "def sp", "class Sp", "for sp"):
        lines = [line]
        assert C.Engine(CART_VERBS).complete(lines, 0, len(line), "python") == [], line
    for line in ("local sp", "function sp", "-- sp", "for k, sp"):
        assert C.Engine(CART_VERBS).complete([line], 0, len(line), "lua") == [], line


def test_a_word_that_is_a_name_already_lists_nothing_until_asked():
    assert _at(PY, "score") == []
    assert _names(_at(PY, "score", explicit=True))[0] == "score"


def test_asked_on_an_empty_line_it_lists_every_name_in_scope():
    names = _names(_at(PY, "", explicit=True, most=200))
    assert names[:4] == ["count", "s", "speed", "BW"] or set(names[:3]) == {"count", "s", "speed"}
    assert "spr" in names and "while" in names
    assert _at(PY, "") == []                        # unasked, an empty word lists nothing


# -- Lua -------------------------------------------------------------------------

def test_lua_blocks_scope_locals_and_params():
    got = dict(_at(LUA, "", lang="lua", explicit=True, most=300))
    for n in ("px", "i", "v", "dt", "speed"):
        assert got[n] in (C.LOCAL, C.PARAM), n
    assert got["score"] == C.VAR and got["update"] == C.DEF and got["other"] == C.DEF
    assert got["zz"] == C.WORD and got["amount"] == C.WORD   # other()'s
    assert got["ipairs"] == C.BUILTIN and got["math"] == C.MODULE
    assert got["function"] == C.KEYWORD


def test_lua_and_python_libraries_after_a_dot():
    lua = C.Engine(CART_VERBS).complete(["math.fl"], 0, 7, "lua")
    assert lua[0] == ("floor", C.METHOD)
    assert "format" in _names(C.Engine(CART_VERBS).complete(["string.f"], 0, 8, "lua"))
    py = C.Engine(CART_VERBS).complete(["math.sq"], 0, 7, "python")
    assert py[0] == ("sqrt", C.METHOD)


def test_a_dotted_verbs_members_and_the_files_fields():
    e = C.Engine(CART_VERBS)
    assert set(_names(e.complete(["prefs."], 0, 6, "python"))) >= {"get", "set", "clear"}
    lines = PY.replace("@", "").split("\n") + ["        self."]
    got = dict(C.Engine(CART_VERBS).complete(lines, len(lines) - 1, 13, "python"))
    assert got["vx"] == C.FIELD and got["vy"] == C.FIELD
    assert got["bounce"] == C.METHOD
    lines = ["player.hp = 3", "enemy.speed = 1", "player."]
    names = _names(C.Engine(CART_VERBS).complete(lines, 2, 7, "python"))
    assert names[0] == "hp" and names.index("hp") < names.index("speed")


def test_a_lua_method_and_colon_members():
    lines = LUA.replace("@", "").split("\n") + ["player:"]
    got = dict(C.Engine(CART_VERBS).complete(lines, len(lines) - 1, 7, "lua"))
    assert got["jump"] == C.METHOD


# -- what a name is --------------------------------------------------------------

def test_a_verbs_signature_and_words_are_the_verb_tables_in_both_languages():
    e = C.Engine(CART_VERBS)
    sig, words = e.info("spr", C.VERB, "python")
    assert sig.startswith("spr(n, x, y")
    assert words and words[0].isupper()
    assert e.info("spr", C.VERB, "lua") == (sig, words)


def test_the_carts_own_function_shows_its_def():
    lines, r, c = _doc(PY)
    e = C.Engine(CART_VERBS)
    lines[r] = lines[r][:c] + "_sp" + lines[r][c:]
    e.complete(lines, r, c + 3, "python")
    assert e.info("_spawn", C.DEF, "python") == ("_spawn(s, speed)", "line 6")


def test_taking_a_function_writes_a_call_and_a_value_does_not():
    e = C.Engine(CART_VERBS)
    assert e.callable("spr", C.VERB, "python")
    assert not e.callable("W", C.VERB, "python")
    assert e.callable("range", C.BUILTIN, "python")
    assert not e.callable("while", C.KEYWORD, "python")
    assert not e.callable("score", C.VAR, "python")


# -- the call the caret is in -------------------------------------------------------

def test_the_argument_under_the_caret_of_a_verb():
    e = C.Engine(CART_VERBS)
    assert e.call(["spr("], 0, 4, "python")[1:3] == (0, "n")
    assert e.call(["spr(1, x"], 0, 8, "python")[1:3] == (1, "x")
    assert e.call(["spr(1, f(a, b), "], 0, 16, "python")[1:3] == (2, "y")
    assert e.call(["spr(1, f(a, "], 0, 12, "python") is None      # f is no name it knows
    assert e.call(['print("a, b", '], 0, 14, "python")[1:3] == (1, "x")
    assert e.call(["x = 1"], 0, 5, "python") is None
    assert e.call(["spr(1)"], 0, 6, "python") is None              # past its close


def test_a_cart_functions_and_a_librarys_arguments():
    lines = ["def hit(target, power=1):", "    pass", "hit(a, "]
    got = C.Engine(CART_VERBS).call(lines, 2, 7, "python")
    assert got[0] == "hit(target, power=1)" and got[1:3] == (1, "power")
    got = C.Engine(CART_VERBS).call(["table.insert(t, "], 0, 16, "lua")
    assert got[0] == "table.insert(t, pos, value)" and got[2] == "pos"
    got = C.Engine(CART_VERBS).call(["prefs.get("], 0, 10, "python")
    assert got[0] == "prefs.get(key)" and got[2] == "key"


def test_an_optional_arguments_words_come_from_the_verb_table():
    got = C.Engine(CART_VERBS).call(["cls("], 0, 4, "lua")
    assert got[2] == "c" and got[3]


# -- the scan is cached, the session its names --------------------------------------

def test_a_keystroke_filters_the_sessions_names_and_a_new_word_gathers_again():
    e = C.Engine(CART_VERBS)
    lines, r, c = _doc(PY)
    calls = []
    real = e._gather
    e._gather = lambda *a: calls.append(a[2:4]) or real(*a)
    for word in ("s", "sp", "spr"):
        lines[r] = "    " + word
        e.complete(lines, r, 4 + len(word), "python")
    assert len(calls) == 1
    lines[r] = "    x = sp"
    e.complete(lines, r, len(lines[r]), "python")
    assert len(calls) == 2


def test_a_document_is_read_by_its_lines_hashes_and_an_edit_reads_its_run_again():
    """A document's lines are keyed by their hashes (`lines.hashes()`, no
    line made a string); an edit elsewhere reads again the lines it changed
    and the run (a line at the left margin to the next) they are in, alone."""
    from runtime.host.moy_uitree_binding import Doc
    lines, r, c = _doc(PY)
    d = Doc("\n".join(lines))
    h = d.lines.hashes()
    assert len(h) == len(lines) and len(set(h)) > len(lines) // 2
    assert d.lines.hashes() == h
    e = C.Engine(CART_VERBS)
    want = e.complete(lines, r, c, "python", 8, True)
    e = C.Engine(CART_VERBS)
    assert e.complete(d.lines, r, c, "python", 8, True) == want
    e.end()
    scanned = []
    real = C.scan_python
    C.SCAN["python"] = lambda t: scanned.append(t) or real(t)
    runs = []
    real_seg = C._py_seg
    C._py_seg = lambda *a: runs.append(a[1:3]) or real_seg(*a)
    try:
        d.lines[0] = "BW = 45"
        assert e.complete(d.lines, r, c, "python", 8, True) == want
    finally:
        C.SCAN["python"] = real
        C._py_seg = real_seg
    assert scanned == [lines[r][:c] + lines[r][c:], "BW = 45"]     # the caret row, then the line edited
    assert runs == [(0, 1)]                 # row 0's run alone: the caret's own is kept


@pytest.mark.parametrize("doc", (True, False), ids=("doc", "list"))
def test_the_lines_that_moved_are_found_without_a_copy_of_the_file(doc):
    """`_diff` (a document's C `lines.diff`, a list's texts): the rows that
    differ where the count of lines held, the lines alike at the start and
    the end where it did not, the kept keys brought to the lines either way."""
    from runtime.host.moy_uitree_binding import Doc

    def of(text):
        return Doc(text).lines if doc else text.split("\n")

    def keys(lines):
        return list(C._keys_of(lines))
    rows = array.array("i", [0] * 4)
    a = of("a\nb\nc\nd\ne")
    buf, fresh = C._room(a, None, 5)
    assert fresh and len(buf) >= 5
    assert C._diff(a, buf, -1, rows) == -2 and list(rows[:2]) == [0, 0]
    assert list(buf[:5]) == keys(a)
    assert C._diff(a, buf, 5, rows) == 0
    b = of("a\nB\nc\nD\ne")
    assert C._diff(b, buf, 5, rows) == 2 and list(rows[:2]) == [1, 3] and list(buf[:5]) == keys(b)
    c = of("x\ny\nz\nv\nw")
    assert C._diff(c, buf, 5, rows) == -2 and list(rows[:2]) == [0, 0]   # more than rows holds
    d = of("x\ny\nNEW\nz\nv\nw")
    assert C._diff(d, buf, 5, rows) == -2 and list(rows[:2]) == [2, 3] and list(buf[:6]) == keys(d)
    e = of("x\nv\nw")
    assert C._diff(e, buf, 6, rows) == -2 and list(rows[:2]) == [1, 2] and list(buf[:3]) == keys(e)
    assert C._room(e, buf, 3) == (buf, False)


def test_an_edit_read_by_a_member_list_still_reaches_the_next_list():
    """The lines a `name.` list reads join the ones the next list reads its
    runs for: a definition made elsewhere meanwhile is the file's, not a
    word, on the same row."""
    lines = ["def tick():", "    pass", "", "x = 1", "", "def draw():", "    k = 0"]
    e = C.Engine(())
    e._handbook = lambda: None
    r = len(lines) - 1
    lines[r] = "    k"
    e.complete(lines, r, 5, "python")
    lines[3] = "knot = 1"
    lines[r] = "    math."
    e.complete(lines, r, 9, "python")
    lines[r] = "    kn"
    assert ("knot", C.VAR) in e.complete(lines, r, 6, "python")
    e.end()                     # the word left: the edits below come before the next
    lines[0] = "def kneel():"
    lines[2] = "kite = 2"
    lines[r] = "    k"
    got = e.complete(lines, r, 5, "python", 20)
    assert ("kneel", C.DEF) in got and ("kite", C.VAR) in got and ("knot", C.VAR) in got


def test_a_list_while_a_long_file_warms_reads_no_line_the_warm_has_not():
    """A list asked before the warm-up ends is made at once from the lines
    read so far, the others left to the warm; its end puts the whole file in
    the lists after."""
    lines = []
    for i in range(400):
        lines += ["def fruit%d():" % i, "    pass"]
    lines.append("")
    r = len(lines) - 1
    e = C.Engine(())
    e._handbook = lambda: None
    e.rewarm()
    while not e._warm_at:
        e.warm(lines, "python", 0)          # a slice or two: the first lines
    scanned = []
    real = C.scan_python
    C.SCAN["python"] = lambda t: scanned.append(t) or real(t)
    try:
        lines[r] = "fru"
        got = e.complete(lines, r, 3, "python", 400)
    finally:
        C.SCAN["python"] = real
    assert scanned == [""]                  # the caret row's, the word left out: no other line
    assert ("fruit0", C.DEF) in got and ("fruit399", C.DEF) not in got
    while not e.warm(lines, "python", 50):
        pass
    e.end()
    got = e.complete(lines, r, 3, "python", 400)
    assert ("fruit0", C.DEF) in got and ("fruit399", C.DEF) in got


def test_word_starts_after_underscores_capitals_and_digits():
    assert C.starts("music_stop") == ("ms", [0, 6])
    assert C.starts("_base_speed") == ("_bs", [0, 1, 6])
    assert C.starts("drawPlayer") == ("dp", [0, 4])
    assert C.starts("SPR_SCALE") == ("ss", [0, 4])
    assert C.starts("atan2") == ("a2", [0, 4])
    assert C.starts("__init__") == ("_i", [0, 2])


def test_a_word_the_file_lost_or_the_warm_read_half_typed_is_not_listed():
    """The words' index keeps every word read: the list shows those the file
    holds, whatever a warm read before the lines moved."""
    e = C.Engine(CART_VERBS)
    while not e.warm(["foo(zebra.lion)", "zomb", ""], "lua", 1000):
        pass
    assert "zomb" in e._words_have
    assert [n for n in _names(e.complete(["foo(zebra.lion)", "", "zo"], 2, 2, "lua"))
            if n.startswith("zo")] == []
    assert "lion" in _names(e.complete(["", "zombie(lion, li)"], 1, 15, "lua"))     # the caret's own line's


def test_the_words_counted_are_the_files_through_any_edit():
    """What `_stands` asks is a count kept by the lines each list read, never
    the file read again: after any edits it is the count of the file as read."""
    import random
    rnd = random.Random(7)
    lines = ["call.%s(%s)" % (rnd.choice("ab") * 3, rnd.choice("cde") * 4) for _ in range(60)]
    e = C.Engine(CART_VERBS)
    while not e.warm(lines, "python", 1000):
        pass
    kept = e._times
    for _ in range(300):
        at = rnd.randrange(len(lines))
        n = rnd.randrange(4)
        lines[at:at + rnd.randrange(4)] = ["%s = obj.%s" % (rnd.choice("xyz") * 2, rnd.choice("ab") * 3)
                                           for _ in range(n)] or ["    pass"]
        row = rnd.randrange(len(lines))
        lines[row] = "aa"
        e.complete(lines, row, 2, "python")
        e.end()
        want = {}
        for sc in e._fscans:
            for w in sc[2]:
                if len(w) > 1:
                    want[w] = want.get(w, 0) + 1
        assert e._times is kept and {w: k for w, k in kept.items() if k} == want
    e.rewarm()
    for i in range(400):            # a warm of small slices, the file edited under it
        if e.warm(lines, "python", 0):
            break
        if i % 9 == 8 and i < 60:
            lines.insert(3, "zz = %d" % i)
            e.complete(lines, 0, 0, "python", 8, True)
            e.end()
    lines.append("")
    e.complete(lines, len(lines) - 1, 0, "python", 8, True)
    assert e.warmed() and e._stands("zz")
    want = {}
    C._count(want, e._fscans, 1)
    assert {w: k for w, k in e._times.items() if k} == want


def test_warming_scans_every_line_ahead_of_the_first_list():
    lines = PY.replace("@", "").split("\n")
    e = C.Engine(CART_VERBS)
    steps = 0
    while not e.warm(lines, "python", 1000):
        steps += 1
        assert steps < 10
    assert all(ln in e._scans for ln in lines)
    calls = []
    real = C.scan_python
    C.SCAN["python"] = lambda t: calls.append(t) or real(t)
    try:
        lines[8] = "    sp"
        e.complete(lines, 8, 6, "python")
    finally:
        C.SCAN["python"] = real
    assert calls == ["    "]                  # the caret row alone, its word left out
    assert C.Engine(CART_VERBS).warm(lines, "json", 1)


# -- the boards' MicroPython --------------------------------------------------------

DRIVER = r'''
import sys, json
sys.path.insert(0, @TREE@)
import code_complete as C
from cart_verbs import CART_VERBS
cases = json.loads(@CASES@)
out = []
for src, word, lang in cases:
    e = C.Engine(CART_VERBS)
    e._book = False
    lines = src.split("\n")
    for r in range(len(lines)):
        c = lines[r].find("@")
        if c >= 0:
            lines[r] = lines[r][:c] + word + lines[r][c + 1:]
            break
    got = e.complete(lines, r, c + len(word), lang, 8, True)
    call = e.call(lines, r, c + len(word), lang)
    out.append([[list(g) for g in got], list(call) if call else None])
print(json.dumps(out))
'''


def test_the_boards_micropython_gives_the_same_answers():
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_ui")
    cases = [(PY, "s", "python"), (PY, "mkl", "python"), (PY, "spr(1, ", "python"),
             (LUA, "p", "lua"), (LUA, "math.", "lua"), (LUA, "", "lua"),
             (PY.replace("    @", '    x = "a, b" + spr(@'), "", "python")]
    src = DRIVER.replace("@TREE@", repr(runtime_tree())).replace("@CASES@", repr(json.dumps(cases)))
    r = subprocess.run([exe, "-c", src], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr + r.stdout
    got = json.loads(r.stdout.strip().splitlines()[-1])
    want = []
    for s, word, lang in cases:
        e = C.Engine(CART_VERBS)
        e._book = False
        lines, row, col = _doc(s)
        lines[row] = lines[row][:col] + word + lines[row][col:]
        g = e.complete(lines, row, col + len(word), lang, 8, True)
        call = e.call(lines, row, col + len(word), lang)
        want.append([[list(x) for x in g], list(call) if call else None])
    assert got == want


# -- the fuzzy walk: best bound first, ended where the list is full of better ---------

def _typed_twice(e, lines, row, word, most):
    """The list after `word`'s keys typed one at a time on `row`, as the
    Code tab asks for it."""
    e.end()
    got = []
    for k in range(1, len(word) + 1):
        lines[row] = "    " + word[:k]
        got = e.complete(lines, row, 4 + k, "python", most)
    return got


@pytest.mark.parametrize("cart", ["letter_blitz", "star_catcher"])
def test_the_list_is_the_same_whether_the_walk_ends_early_or_not(cart):
    """Every two-letter word and a spread of longer ones, in a real cart:
    the eight rows are the first eight of the list that scored every
    candidate, names taken lately lifted in both."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    lines = (root / "system_carts" / ("moybyte.%s.moy" % cart) / "main.py").read_text().split("\n")
    row = next(i for i, ln in enumerate(lines) if ln.startswith("def _draw")) + 1
    lines.insert(row, "    ")
    e = C.Engine(CART_VERBS)
    e._book = False
    abc = "abcdefghijklmnopqrstuvwxyz_"
    words = [a + b for a in abc for b in abc] + [a + b + c for a in "bdlpst" for b in "aeort_" for c in "celrtx"]
    for n, w in enumerate(words):
        if n % 97 == 0:
            got = _typed_twice(e, lines, row, w[:1], 8)
            if got:
                e.accepted(got[-1][0])          # a lift moves the bounds
        assert _typed_twice(e, lines, row, w, 8) == _typed_twice(e, lines, row, w, 10 ** 6)[:8], w


def test_a_full_list_ends_the_walk_before_the_files_other_words(monkeypatch):
    """Eight of the caret's own names match the word's letters, and forty
    words of another function do too: the walk scores the scope's and
    stops, where a word of the file could no longer reach the list."""
    mine = ["t%s_e%d" % (c, i) for i, c in enumerate("abcdefghij")]
    others = ["tq_e%02d" % i for i in range(40)]
    src = ("def other():\n" + "".join("    %s = 0\n" % n for n in others)
           + "def here():\n" + "".join("    %s = 1\n" % n for n in mine) + "    \n")
    lines = src.split("\n")
    row = len(lines) - 2
    e = C.Engine(CART_VERBS)
    e._book = False
    walks = []
    real = C.walk
    monkeypatch.setattr(C, "walk", lambda nl, bat, qc: walks.append(nl) or real(nl, bat, qc))
    got = _typed_twice(e, lines, row, "te", 8)
    assert len(got) == 8 and set(_names(got)) <= set(mine) | {"text", "textmode"}, got
    assert len(walks) <= len(mine) + 2, len(walks)
    assert got == _typed_twice(e, lines, row, "te", 10 ** 6)[:8]
