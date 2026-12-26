"""The UI engine's wasm rows (native/moy_uitree/moy_uitree_wasm.h): the
`uitree` rows a compiled app imports, called here as the natives they are,
with no module (a run's own pages are tests/test_uitree_conformance.py's
compiled halves).

  * the numbers sdk/include/moybyte/uitree.h (and its generated
    uitree_schema.h) give an app are the engine's;
  * a refusal is latched for the run, and its line names its code, its row
    and where on the page;
  * a prop is held to the contract's table at the row that names it, with
    the contract's code, though the module carries no check of its own;
  * a read answers the whole length, whatever the buffer held;
  * a model's write is traced as the Python and Lua layers trace a set.
"""

import ctypes as c
import os
import re

import pytest

import face_ctypes
from runtime.host import moy_log

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_P, _I, _U, _B = c.c_void_p, c.c_int32, c.c_uint32, c.c_char_p

_SIGS = (
    ("moy_uitree_wasm_end", [], None),
    ("moy_uitree_wasm_state", [_P, _B, _U, _I, _B, _U], _I),
    ("moy_uitree_wasm_model", [_P, _I, _B, _U, _B, _U, _I], _I),
    ("moy_uitree_wasm_build", [_P, _B, _U], _I),
    ("moy_uitree_wasm_node", [_P, _I, _B, _U, _I], _I),
    ("moy_uitree_wasm_prop", [_P, _I, _B, _U, _B, _U], _I),
    ("moy_uitree_wasm_open", [_P], _I),
    ("moy_uitree_wasm_frame", [_P, _I], _I),
    ("moy_uitree_wasm_set_text", [_P, _I, _B, _U], _I),
    ("moy_uitree_wasm_get_text", [_P, _I, _P, _U], _I),
    ("moy_uitree_wasm_set_model", [_P, _I, _I, _B, _U], _I),
    ("moy_uitree_wasm_error", [_P, _P, _U], _I),
    ("moy_uitree_wasm_pictures_put", [_P, _B, _U, _I, _I, _B, _U], _I),
    ("moy_uitree_wasm_pictures_drop", [_P, _B, _U], _I),
    ("moy_uitree_wasm_pictures_changed", [_P, _B, _U], _I),
)
BOOL, NUM, TEXT, MODEL = 1, 3, 4, 7
PAGE, GROUP, LABEL, BUTTON, TOGGLE, POPOVER = 1, 2, 3, 6, 7, 30
E_KIND, E_ARG, E_CHECK = -3, -5, -6


class Rows:
    """The rows, each text a Python str, on a run of their own."""

    def __init__(self):
        self.d = face_ctypes.lib(_SIGS)
        self.d.moy_uitree_wasm_end()

    def __getattr__(self, verb):
        fn = getattr(self.d, "moy_uitree_wasm_" + verb)

        def call(*args):
            out = [None]
            for a in args:
                if isinstance(a, str):
                    b = a.encode()
                    out += [b, len(b)]
                elif isinstance(a, bytes):
                    out += [a, len(a)]
                else:
                    out.append(a)
            return fn(*out)
        return call

    def read(self, verb, *args, cap=64):
        buf = c.create_string_buffer(cap)
        n = getattr(self, verb)(*args, c.cast(buf, c.c_void_p), cap)
        return n, buf.raw[:min(max(n, 0), cap)].decode()

    def close(self):
        self.d.moy_uitree_wasm_end()


def _enums(path, prefix):
    """Each enum of the header at `path` as {name without `prefix`: value}."""
    with open(os.path.join(ROOT, path)) as f:
        text = f.read()
    out = []
    for body in re.findall(r"enum\s*\{(.*?)\}", text, re.S):
        body = re.sub(r"//[^\n]*", "", body)
        n, got = 0, {}
        for item in (x.strip() for x in body.split(",")):
            m = re.match(r"(%s\w+)(?:\s*=\s*(-?\d+))?$" % prefix, item)
            if m:
                n = int(m.group(2)) if m.group(2) is not None else n
                got[m.group(1)[len(prefix):]] = n
                n += 1
        if got:
            out.append(got)
    return out


def test_the_sdk_headers_numbers_are_the_engines():
    """Each of the SDK's enums is one of the engine's, whole: the types, every
    kind, the action flags and the refusals (the off values are uit_action's)."""
    engine = _enums("native/moy_uitree/moy_uitree.h", "UIT_")
    for sdk in _enums("sdk/include/moybyte/uitree.h", "UT_") + _enums("sdk/include/moybyte/uitree_schema.h", "UT_"):
        if "OFF_NONE" in sdk:
            assert sdk == {"OFF_NONE": 0, "OFF_HIDE": 1, "OFF_GREY": 2}
            continue
        mine = next((e for e in engine if next(iter(sdk)) in e), None)
        assert mine is not None, sdk
        assert {k: v for k, v in mine.items() if k != "KINDS"} == sdk


def test_a_refusal_is_latched_and_names_its_row_and_place():
    r = Rows()
    try:
        assert r.state("note", TEXT, b"") == 0
        r.build("1 page")
        page = r.node(PAGE, "page", -1)
        group = r.node(GROUP, "group#0", page)
        assert r.node(99, "odd", group) == E_KIND
        n, line = r.read("error", cap=200)
        assert line.startswith("KIND uitree_node(page/group#0/odd): "), line
        assert n == len(line.encode())
        # every later row answers it again, a read included
        assert r.state("other", TEXT, b"") == E_KIND
        assert r.read("get_text", 0)[0] == E_KIND
    finally:
        r.close()
    r = Rows()
    try:
        assert r.state("note", TEXT, b"") == 0        # a new run starts clean
        assert r.read("error")[0] == 0
    finally:
        r.close()


def test_a_prop_is_held_to_the_contract_with_its_code_page_path_and_name():
    for name, src, line in (
            ("nope", "1", "N01 uitree_prop(page/group#0/label#0 nope=): ui.label has no prop 'nope'; fix: drop it"),
            ("tones", "x", "N01 uitree_prop(page/group#0/label#0 tones=): ui.label has no prop 'tones'; "
                           "fix: did you mean 'tone' or 'lines'?"),
            ("ink", "x", "N04 uitree_prop(page/group#0/label#0 ink=): ui.label ink= is retired; fix: tone="),
            ("wrap", "x", "N01 uitree_prop(page/group#0/label#0 wrap=): ui.label wrap='x'; fix: wrap='cut' "
                          "(expected cut, word, char)")):
        r = Rows()
        try:
            r.build("1 page")
            page = r.node(PAGE, "page", -1)
            group = r.node(GROUP, "group#0", page)
            label = r.node(LABEL, "label#0", group)
            assert r.prop(label, "text", "hi") >= 0
            assert r.prop(label, name, src) == E_CHECK
            assert r.read("error", cap=400)[1].startswith(line), (name, r.read("error", cap=400)[1])
        finally:
            r.close()


def test_a_frame_is_refused_before_a_page_and_with_a_flag():
    for flags, words in ((0, "no page is built"), (4, "flags is 0")):
        r = Rows()
        try:
            r.state("note", TEXT, b"")
            assert r.frame(flags) == E_ARG
            assert words in r.read("error", cap=200)[1]
        finally:
            r.close()


def test_a_read_answers_the_whole_length():
    r = Rows()
    try:
        s = r.state("note", TEXT, b"")
        r.set_text(s, "a longer text than the buffer")
        assert r.read("get_text", s, cap=6) == (29, "a long")
    finally:
        r.close()


def test_a_number_crosses_as_its_digits():
    """A number state is set and read as text, spelled as the trace spells
    it; text that is no number is refused."""
    r = Rows()
    try:
        n = r.state("level", NUM, b"")
        assert r.set_text(n, "2.5") == 0
        assert r.read("get_text", n) == (3, "2.5")
        r.set_text(n, "-1e3")
        assert r.read("get_text", n) == (5, "-1000")
        assert r.set_text(n, "2.5kg") == E_ARG
        assert r.read("error", cap=200)[1].startswith("ARG uitree_set_text(level): a number state takes")
    finally:
        r.close()


def test_a_model_write_is_traced_as_the_layers_trace_a_set():
    r = Rows()
    try:
        m = r.state("items", MODEL, b"")
        r.model(m, b"id\0name", bytes([TEXT, TEXT]), 0)
        seq = moy_log.next()
        r.set_model(m, 1, b"z\0Zero\0")               # before the visit: the app's start
        r.open()
        r.set_model(m, 3, b"a\0Apples\0b\0Bread\0c\0Cheese\0")
        r.set_model(m, 3, b"a\0Apples\0b\0Buns\0c\0Cheese\0")
        r.set_model(m, 3, b"c\0Cheese\0a\0Apples\0b\0Buns\0")
        r.set_model(m, 3, b"c\0Cheese\0a\0Apples\0b\0Buns\0")   # nothing moved: no line
        lines = [re.sub(r"\s+", " ", t.split("[trace] ", 1)[1][13:]).strip()
                 for t in (x[4] for x in moy_log.read(seq, 100)) if "[trace] " in t]
        assert lines == [
            "state items [3 rows] +3 -1 ~0 moved 0 (in the app)",
            'state items "b": name "Bread" -> "Buns" (in the app)',
            "state items [3 rows] +0 -0 ~0 moved 3 (in the app)",
        ]
    finally:
        r.close()


def test_a_canvas_is_drawn_by_the_app_and_hands_its_pointer_to_an_action():
    """A canvas's draw is the module's own, called inside the frame; a press
    on it, its drag and its release reach the pointer= action as down, drag
    and up in the canvas's coordinates, the press holding the canvas."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_canvas_wasm.moy")
    trace, frames = C.run_wasm(None, C.CONFIGS[0], ["swipe:20"], cart=cart)
    acts = [l for l in trace if l.startswith("action poke")]
    assert acts[0] == "action poke from pointer down on canvas 'pad'"
    assert acts[-1] == "action poke from pointer up on canvas 'pad'"
    assert "action poke from pointer drag on canvas 'pad'" in acts
    down = next(re.search(r"-> 'down (\d+),(\d+) drawn' \(in poke\)$", l) for l in trace if "-> 'down " in l)
    up = next(re.search(r"-> 'up (\d+),(\d+) drawn' \(in poke\)$", l) for l in trace if "-> 'up " in l)
    assert up.group(1) == down.group(1) and int(up.group(2)) - int(down.group(2)) == 20



def test_a_tables_canvas_hands_the_press_on_a_row_with_that_row():
    """A table's canvas child draws each row; a press on one, its drag and
    its release reach the pointer= action with the row pressed, in that
    row's coordinates, as a Python or Lua app's handler is handed ev.row."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_table_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "swipe:5"], cart=cart)
    got = [re.search(r"-> '(\w+) (-?\d+),(-?\d+)' \(in poke\)$", l) for l in trace if "(in poke)" in l]
    got = [(m.group(1), int(m.group(2)), int(m.group(3))) for m in got if m]
    assert got and got[0][0] == "down" and got[-1][0] == "up", trace
    assert len({row for _k, row, _y in got}) == 1 and got[0][1] >= 0 and 0 <= got[0][2] < 30, got


def test_a_canvas_under_an_open_dialog_takes_no_press():
    """While a dialog is up a canvas outside it takes no press (only one in
    it would), as uitree_c.py's point() routes a Python app's."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_modal_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "swipe:20"], cart=cart)
    assert not [l for l in trace if l.startswith("action poke")], trace


def test_a_page_takes_a_row_and_the_app_moves_the_focus():
    """ut_focus puts the focus on a row's part; that row's action pushes a
    page that takes the row (its cursor set first), and Back puts the focus
    back on it."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_rowpage_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "k:a", "back"], cart=cart)
    assert trace[trace.index("action open from link 'b/open' on 'Shelf'"):] == [
        "action open from link 'b/open' on 'Shelf'",
        "state sel '' -> 'b' (in open)",
        "page push page 2, opened from 'b/open'",
        "action seen from the page shown",
        "state seen_on '' -> 'b' (in seen)",
        "page back page 1, focus back to 'b/open'"]


def test_a_page_pushed_over_itself_with_another_row_gives_the_first_its_row_back():
    """ut_push_row's page keeps the row it was pushed with: the details of
    Bread pushed over by the details of Apples, Back sets the cursor to
    Bread again as it builds the page under. The page's shown= hook runs at
    each push and at the Back onto it, reading the row it shows, before the
    next action."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_rowpage_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "k:a", "k:a", "back", "back"], cart=cart)
    assert trace[trace.index("action open from link 'b/open' on 'Shelf'"):] == [
        "action open from link 'b/open' on 'Shelf'",
        "state sel '' -> 'b' (in open)",
        "page push page 2, opened from 'b/open'",
        "action seen from the page shown",
        "state seen_on '' -> 'b' (in seen)",
        "action other from link 'other' on 'Details'",
        "state sel 'b' -> 'a' (in other)",
        "page push page 3, opened from 'other'",
        "action seen from the page shown",
        "state seen_on 'b' -> 'a' (in seen)",
        "state sel 'a' -> 'b' (in the app)",
        "page back page 2, focus back to 'other'",
        "action seen from the page shown",
        "state seen_on 'a' -> 'b' (in seen)",
        "page back page 1, focus back to 'b/open'"]


def test_more_role_runs_on_the_m_key():
    """The more role's key (m) runs the page's action where no field is
    focused and the focused row's action where it hangs from a row; a field
    whose edit is open takes the letter, and one that is only focused does
    not."""
    import uitree_conf as C
    fx = os.path.join(ROOT, "tests", "fixtures")
    cart = os.path.join(fx, "uitree_more_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "t:m", "f:1", "k:down", "k:a", "f:1", "t:m"], cart=cart)
    assert [l for l in trace if l.startswith("action more")] == [
        "action more from key more on 'tools' on 'Tools'"]
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "k:down", "f:1", "t:m"], cart=cart)
    assert len([l for l in trace if l.startswith("action more")]) == 1, "a focused field's edit is closed"
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "t:m"], cart=os.path.join(fx, "uitree_morerow_wasm.moy"))
    assert [l for l in trace if l.startswith("action open from")] == [
        "action open from key more on 'b/open' on 'Shelf'"]


def test_a_secret_field_is_typed_unseen():
    """A compiled app's field with the contract's `secret` prop
    (ut_p_secret) is the engine's secret field, as a Python or Lua app's:
    what is typed into it is traced as `*`s, and what a handler writes over."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_secret_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "k:a", "t:a", "t:b", "t:\r", "k:down", "k:a", "f:2"], cart=cart)
    assert [l for l in trace if l.startswith("state pw")] == [
        "state pw '' -> '*' (typed in field 'pw')",
        "state pw '*' -> '**' (typed in field 'pw')",
        "state pw '**' -> '' (in save)"]


def test_a_buttons_arg_and_a_typed_char_reach_their_handlers():
    """A button's arg= reaches its action's handler (ut_arg), each button of
    one action keyed by its arg; a typed key an action's chars= holds owes
    that action, the key its arg, and a key no action holds owes none."""
    import uitree_conf as C
    cart = os.path.join(ROOT, "tests", "fixtures", "uitree_arg_wasm.moy")
    trace, _ = C.run_wasm(None, C.CONFIGS[0], ["f:2", "k:a", "k:down", "k:a", "t:5", "t:x"], cart=cart)
    assert [l for l in trace if l.startswith(("action", "state"))] == [
        "action key from button 'key/7' on 'Keypad'",
        "state said '' -> '7' (in key)",
        "action key from button 'key/+' on 'Keypad'",
        "state said '7' -> '+' (in key)",
        "action typed from key '5'",
        "state said '+' -> '5' (in typed)"]


def test_build_refuses_an_app_the_engine_refused_in_init(tmp_path):
    """tools/wasm_cart.build runs a UI tree app's `_init` on the host's WAMR and
    fails with the engine's refusal, naming its code; a good app builds."""
    import pytest
    from runtime import moy_wasm
    from tools import wasm_cart
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    fx = os.path.join(ROOT, "tests", "fixtures")
    wasm_cart.build(os.path.join(fx, "uitree_more_wasm.moy"), str(tmp_path / "good.moy"))
    with pytest.raises(ValueError, match=r"T02 .*no state nothing"):
        wasm_cart.build(os.path.join(fx, "uitree_bad_wasm.moy"), str(tmp_path / "bad.moy"))


@pytest.mark.parametrize("anchor, ok", [("n", True), ("nope", False), ("n.cur", False)])
def test_a_popovers_anchor_is_held_to_the_page(anchor, ok):
    r = Rows()
    try:
        r.state("n", BOOL, b"")
        r.build("1 page")
        page = r.node(PAGE, "page", -1)
        assert r.prop(r.node(TOGGLE, "n", page), "bind", "n") >= 0
        assert r.prop(r.node(POPOVER, "more", page), "anchor", anchor) >= 0
        got = r.build_end()
        assert got >= 0 if ok else got == E_CHECK and "N06" in r.read("error", cap=400)[1], got
    finally:
        r.close()


@pytest.mark.parametrize("use", ["prop", "node_action", "parent", "ended", "none"])
def test_a_node_of_another_build_is_refused(use):
    """A node's handle is its build's (M01): one kept from the build before,
    or used once its build ended, names no node of the page being built."""
    r = Rows()
    try:
        act = r.action("go", "Go", b"", b"", 0, 0, b"", b"")
        r.build("1 page")
        page = r.node(PAGE, "page", -1)
        old = r.node(BUTTON, "go", page)
        assert r.node_action(old, act) >= 0
        if use != "ended":
            assert r.build_end() >= 0
            r.build("1 page")
            again = r.node(PAGE, "page", -1)
            r.node(LABEL, "label#0", again)
        else:
            assert r.build_end() >= 0
        if use == "none":
            assert again != page and r.prop(again, "title", "P") >= 0 and r.build_end() >= 0
            return
        got = (r.node_action(old, act) if use == "node_action" else r.node(LABEL, "label#1", page)
               if use == "parent" else r.prop(old, "kind", "danger"))
        assert got == E_CHECK, got
        assert r.read("error", cap=400)[1].startswith("M01 uitree_"), r.read("error", cap=400)[1]
    finally:
        r.close()


def test_a_carousel_is_a_cards_look_the_rows_take_and_another_look_is_refused():
    """A compiled app's carousel (`ut_carousel_`, sdk/include/moybyte/uitree.h):
    cards look="carousel" lowers and draws; another word is refused at the
    row that names it, by the contract's table."""
    cards = _enums("sdk/include/moybyte/uitree_schema.h", "UT_")
    cards = next(e for e in cards if "CARDS" in e)["CARDS"]
    for look, ok in (("carousel", True), ("grid", False)):
        r = Rows()
        try:
            m = r.state("items", MODEL, b"")
            r.model(m, b"id\0name", bytes([TEXT, TEXT]), 0)
            assert r.state("at", 6, b"items") >= 0
            r.build("1 page")
            page = r.node(PAGE, "page", -1)
            node = r.node(cards, "items", page)
            assert r.prop(node, "bind", "items") >= 0 and r.prop(node, "cur", "at") >= 0
            got = r.prop(node, "look", look)
            if ok:
                assert got >= 0, r.read("error", cap=400)[1]
            else:
                assert got == E_CHECK
                assert "cards look='grid'" in r.read("error", cap=400)[1], r.read("error", cap=400)[1]
        finally:
            r.close()


def test_the_on_glass_tree_app_builds_and_draws_its_page_alike_each_run():
    """App Tree Wasm (tests/fixtures/wasm/app_tree.moy), which the boards'
    suites hold to the host's run (on_glass.wasm_app_draws_the_toolkit),
    builds, runs its frames with no row refused and draws a page of the
    look's colours, the same crc on each run of a tier."""
    import on_glass
    keys = (("moy", "dark", 0), (320, 240, False, 1, None))
    desk = (("moy", "light", 3), (1024, 600, True, 1, 7.0))      # the Waveshare P4's
    pm, crc = on_glass.app_tree_host_page(*keys)
    assert pm[on_glass._UI_FRAMES] > 0 and pm[on_glass._UI_FAIL] == 0, pm[:10]
    assert on_glass.app_tree_host_page(*keys)[1] == crc
    assert on_glass.app_tree_host_page(*desk)[1] not in (crc, 0)


def test_the_on_glass_page_crc_is_the_same_in_either_byte_order(monkeypatch):
    """The page's crc (on_glass._RUN_CRC) sums RGB565 words high byte first
    whatever order the canvas holds them in (device_canvas.WIRE_SWAPPED): a
    P4's page, held low byte first, sums as the host's does."""
    import types
    import on_glass
    from runtime.host_canvas import make_system_canvas  # noqa: F401 -- installs device_canvas
    import device_canvas
    w = 330
    hi = bytearray((7 * i + i // 640) & 0xFF for i in range(2 * w * 170))
    lo = bytearray(hi[i ^ 1] for i in range(len(hi)))

    def crc(buf, swapped):
        monkeypatch.setattr(device_canvas, "WIRE_SWAPPED", swapped)
        ws = types.SimpleNamespace(run=types.SimpleNamespace(
            canvas=types.SimpleNamespace(_buf=buf, w=w)))
        return eval(on_glass._RUN_CRC, {"ws": ws})

    assert crc(lo, False) == crc(hi, True) not in (0, crc(lo, True))


def _pics_console(tmp_path, permissions=()):
    """A console whose store holds the compiled Pics app
    (tests/fixtures/uitree_pics_wasm.moy) granted `permissions`, opened:
    (the console, its driver, a frame)."""
    import json
    import pytest
    import uitree_lua_shots as shots
    from runtime import app_perms, host_app, moy_wasm
    from tools import wasm_cart
    from ws_helpers import open_cart, quiesce
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    src = tmp_path / "pics_wasm.moy"
    import shutil
    shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "uitree_pics_wasm.moy"), str(src))
    man = json.loads((src / "manifest.json").read_text())
    man["moybyte"]["permissions"] = list(permissions)
    (src / "manifest.json").write_text(json.dumps(man))
    wasm_cart.build(str(src), os.path.join(carts, "pics_wasm.moy"))
    if permissions:
        host_app.moy_carts.save_file("drawings", "cat", host_app.moy_carts.encode_moyimg(
            32, 16, bytes([12]) * (32 * 16)), carts)
    ws = host_app.build_workstation(carts, **shots.SIZES["320"])
    ws.look.set_theme("moy", persist=False, variant="dark")
    drv = host_app.ConsoleDriver(ws)
    if permissions:
        (cart,) = [c for c in ws.carts.all if c.get("title") == "Pics"]
        ws.consent.record(app_perms.app_id(cart), list(permissions))      # the player said yes

    def frame():
        quiesce(ws)
        ws.mark_dirty()
        drv.frame(shots.DT)
    open_cart(ws, "Pics")
    return ws, drv, frame


def _pic_lines(seq):
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    return [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["image"]]


def test_a_compiled_apps_pictures_are_the_c_bodys_and_drawn_into_its_cards(tmp_path):
    """A compiled app's cards and picture show image values through the C
    picture body, as a Lua app's do (tests/test_uitree_lua.py): its own
    indexed drawing, put in its `opened` hook, decoded on a frame before the
    frame paints and drawn in its tiles; a store drawing with no files
    granted fails, traced once, and its card keeps its icon."""
    seq = moy_log.next()
    ws, drv, frame = _pics_console(tmp_path)
    for _ in range(8):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    pics = _pic_lines(seq)
    assert {p.split()[1] for p in pics if " decoded, " in p} == {"own:dots"}, pics
    failed = [p for p in pics if p.startswith("image store:drawings/cat")]
    assert len(failed) == 1 and failed[0].endswith("failed: no file drawings/cat"), pics
    shot = bytes(drv.rgb888())
    from device import device_canvas
    seen = {shot[i:i + 3] for i in range(0, len(shot), 3)}
    assert device_canvas.MOY64_RGB[3 * 8:3 * 8 + 3] in seen        # MOY64's red: the drawing's
    seq = moy_log.next()
    drv.type_char(ord("x"))                 # its drop: the drawing's pixels go, and it is owed again
    for _ in range(4):
        frame()
    gone = [p for p in _pic_lines(seq) if p.startswith("image own:dots ")]
    assert gone and all(p.endswith(" failed: no picture 'dots' put") for p in gone), gone


def test_a_compiled_app_reads_a_store_drawing_through_the_files_its_grant_holds(tmp_path):
    """image.store reads the console's store through the files the app's
    run holds (files:pictures holds drawings), as the module's own
    files.load would: the drawing decodes, where the same page with no
    files granted failed (the test above)."""
    seq = moy_log.next()
    ws, drv, frame = _pics_console(tmp_path, ["files:pictures"])
    for _ in range(8):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    pics = _pic_lines(seq)
    assert any(p.startswith("image store:drawings/cat ") and " decoded, " in p for p in pics), pics
    shot = bytes(drv.rgb888())
    from device import device_canvas
    seen = {shot[i:i + 3] for i in range(0, len(shot), 3)}
    assert device_canvas.MOY64_RGB[3 * 12:3 * 12 + 3] in seen       # the drawing's colour 12


def test_a_put_runs_in_a_handler_and_holds_its_shape():
    """A put or a drop outside a handler is S06, a put's pixels not w * h
    indices S02: each refused at its row, latched for the run, named."""
    for call, code in ((lambda r: r.pictures_put("k", 0, 0, b"\x89PNG"), "S06"),
                       (lambda r: r.pictures_drop("k"), "S06"),
                       (lambda r: r.pictures_changed("drawings"), "S02")):
        r = Rows()
        try:
            assert call(r) == E_CHECK
            line = r.read("error", cap=400)[1]
            assert line.startswith(code + " uitree_pictures_"), line
        finally:
            r.close()
