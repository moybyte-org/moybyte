"""Tests for the v0.4 block-programming model + blocks->Python compiler (issue #29,
Part 1). Covers: the schema round-trips through blocks.json; the vocabulary catalog
is well-formed; compile_blocks emits valid, MicroPython-safe Python that runs as a
cart; and every Scratch-style category has at least one compiled-and-runs case. No
editor UI is exercised here (that's Part 2)."""

import ast
from pathlib import Path
from ws_helpers import shelf, select_on_home  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

from runtime import blocks  # noqa: E402
from runtime import moy_carts  # noqa: E402


# ----------------------------------------------------------------------------
# Helpers: build programs from the model, exec generated carts against a fake API
# ----------------------------------------------------------------------------

mk = blocks.make_block


def _program(vars_, scripts):
    return {"vars": list(vars_), "scripts": scripts}


from blocks_helpers import _FakeAPI, run_cart as _run_cart  # noqa: E402


def _assert_micropython_safe(src):
    """(b) MicroPython-safe: no f-strings and no forbidden builtins, asserted via
    a source/AST scan (the same spirit as moybyte_cli/portable.py)."""
    assert "f'" not in src and 'f"' not in src, "f-string in generated source"
    tree = ast.parse(src)
    forbidden = {"eval", "exec", "getattr", "setattr", "compile", "open",
                 "__import__", "globals", "locals", "vars", "dir", "input"}
    for node in ast.walk(tree):
        # no f-strings anywhere (belt-and-braces over the textual check)
        assert not isinstance(node, ast.JoinedStr), "f-string node in generated source"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in forbidden, "forbidden call: " + node.func.id


# ----------------------------------------------------------------------------
# Catalog / schema
# ----------------------------------------------------------------------------

def test_catalog_is_wellformed():
    # every block has a category in the known set, a known shape, and the right
    # emit/expr key for its shape; every slot has a name + a known type.
    cats = set(blocks.CATEGORY_ORDER)
    # The custom-block entries (#48) are DYNAMIC: proc_def (SHAPE_DEF) and call carry
    # no static emit/expr template + no static slots (their label/slots/emit are all
    # program-aware -- see block_label/block_slots/_emit_call), so they're exempt from
    # the emit/expr requirement below.
    dynamic = (blocks.PROC_DEF, blocks.CALL)
    for tid, d in blocks.CATALOG.items():
        assert d["category"] in cats, tid
        assert d["shape"] in (blocks.SHAPE_HAT, blocks.SHAPE_STATEMENT,
                              blocks.SHAPE_CBLOCK, blocks.SHAPE_EXPR,
                              blocks.SHAPE_DEF), tid
        if tid in dynamic:
            pass
        elif d["shape"] == blocks.SHAPE_EXPR:
            assert "expr" in d, tid
        elif d["shape"] in (blocks.SHAPE_STATEMENT, blocks.SHAPE_CBLOCK):
            assert "emit" in d, tid
        for slot in d["slots"]:
            assert slot["name"] and slot["type"] in (
                blocks.SLOT_NUMBER, blocks.SLOT_TEXT, blocks.SLOT_VARIABLE,
                blocks.SLOT_LIST, blocks.SLOT_DROPDOWN, blocks.SLOT_EXPR), (tid, slot)


def test_every_category_has_blocks():
    for cat in blocks.categories():
        assert blocks.blocks_in_category(cat), cat


def test_catalog_query_api():
    assert blocks.is_expr("op_add") and not blocks.is_expr("cls")
    assert blocks.is_cblock("if") and not blocks.is_cblock("spr")
    assert blocks.block_def("spr")["category"] == blocks.CAT_DRAW
    # a dropdown slot resolves its named option set
    color_slot = blocks.block_def("cls")["slots"][0]
    assert "white" in blocks.slot_options(color_slot)


def test_make_block_fills_defaults():
    b = mk("repeat")
    assert b["t"] == "repeat" and b["p"]["times"] == 10 and b["c"] == []
    # explicit params win; unknown-to-the-block keys are ignored
    s = mk("set_var", {"var": "x", "value": 5})
    assert s["p"] == {"var": "x", "value": 5} and "c" not in s


def test_schema_roundtrips_through_blocks_json():
    prog = _program(
        ["score"],
        [mk("on_start", children=[mk("set_var", {"var": "score", "value": 0})]),
         mk("on_draw", children=[mk("cls", {"color": "black"})])],
    )
    text = blocks.dumps(prog)
    again = blocks.loads(text)
    assert again == prog                      # exact round-trip
    # and a second pass is stable
    assert blocks.loads(blocks.dumps(again)) == prog


# ----------------------------------------------------------------------------
# Compiler: structure of the generated cart
# ----------------------------------------------------------------------------

def test_empty_program_compiles_to_runnable_cart():
    src = blocks.compile_blocks(blocks.empty_program())
    _assert_micropython_safe(src)
    fake = _run_cart(src, frames=2)
    # all three lifecycle functions exist even when empty (bodies are `pass`)
    assert callable(fake["_init"]) and callable(fake["_draw"])
    assert fake["_update"].__code__.co_argcount == 1     # _update(dt)


def test_globals_hoisted_only_where_assigned():
    # x is assigned in _update -> _update gets `global x`; _draw only reads it -> none.
    prog = _program(
        ["x"],
        [mk("on_start", children=[mk("set_var", {"var": "x", "value": 0})]),
         mk("on_update", children=[
             mk("change_var", {"var": "x", "value": 2})]),
         mk("on_draw", children=[
             mk("spr", {"id": 0, "x": mk("var", {"var": "x"}), "y": 100})])],
    )
    src = blocks.compile_blocks(prog)
    assert "x = 0" in src                              # module-level init
    assert "    global x" in src                       # hoisted in _init/_update
    # _draw reads x but never assigns it -> no global there
    draw = src.split("def _draw")[1]
    assert "global" not in draw
    _assert_micropython_safe(src)
    _run_cart(src, frames=3)


# ----------------------------------------------------------------------------
# Compiler: control flow (if/else, nested repeat, forever, wait)
# ----------------------------------------------------------------------------

def test_if_else_compiles_and_branches():
    prog = _program(
        ["hit"],
        [mk("on_draw", children=[
            mk("if_else", {"cond": mk("op_gt", {"a": mk("var", {"var": "hit"}), "b": 0})},
               children=[
                   mk("cls", {"color": "red"}),
                   mk("else"),                          # boundary marker
                   mk("cls", {"color": "black"})])])],
    )
    src = blocks.compile_blocks(prog)
    assert "if hit > 0:" in src and "    else:" in src
    _assert_micropython_safe(src)
    fake = _run_cart(src)
    # hit defaults to 0, so the else branch ran: cls(col("black")) -> col -> 0
    assert ("cls", (0,), {}) in fake.calls


def test_nested_repeat_indentation():
    prog = _program(
        [],
        [mk("on_draw", children=[
            mk("repeat", {"times": 2}, children=[
                mk("repeat", {"times": 3}, children=[
                    mk("pix", {"x": 1, "y": 1, "color": "white"})])])])],
    )
    src = blocks.compile_blocks(prog)
    # distinct loop vars per nesting level, properly indented, a whole count bare
    assert "    for i in range(2):" in src
    assert "        for j in range(3):" in src
    assert "            pix(1, 1, col(" in src
    _assert_micropython_safe(src)
    fake = _run_cart(src)
    # 2 * 3 pix() calls
    assert sum(1 for c in fake.calls if c[0] == "pix") == 6


def test_forever_runs_once_a_frame_and_wait_waits_its_seconds():
    prog = _program(
        ["n"],
        [mk("on_start", children=[mk("set_var", {"var": "n", "value": 1}),
                                  mk("wait", {"secs": 1}),
                                  mk("set_var", {"var": "n", "value": 2})]),
         mk("on_draw", children=[
             mk("forever", children=[mk("cls", {"color": "black"})])])],
    )
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    fake = _run_cart(src, frames=20)                   # 2/3 of a second at 30 fps
    assert fake["n"] == 1                              # still waiting
    assert sum(1 for c in fake.calls if c[0] == "cls") == 20   # one pass a frame
    fake = _run_cart(src, frames=40)
    assert fake["n"] == 2                              # the second passed


# ----------------------------------------------------------------------------
# Compiler: expressions (operators, var refs, input readers, random)
# ----------------------------------------------------------------------------

def test_expression_tree_renders_with_precedence_parens():
    # (a + b) * c, nested expression blocks: the pair the precedence needs, and no other
    expr = mk("op_mul", {
        "a": mk("op_add", {"a": mk("var", {"var": "a"}), "b": mk("var", {"var": "b"})}),
        "b": mk("var", {"var": "c"})})
    prog = _program(["a", "b", "c", "out"],
                    [mk("on_update", children=[mk("set_var", {"var": "out", "value": expr})])])
    src = blocks.compile_blocks(prog)
    assert "out = (a + b) * c" in src
    _assert_micropython_safe(src)
    _run_cart(src)


def test_input_reader_expression_in_condition():
    prog = _program(
        ["x"],
        [mk("on_update", children=[
            mk("if", {"cond": mk("btn", {"dir": "left"})},
               children=[mk("change_var", {"var": "x", "value": -2})])])],
    )
    src = blocks.compile_blocks(prog)
    assert 'if btn("left"):' in src
    _assert_micropython_safe(src)
    # drive it with left held -> x moves
    fake = _FakeAPI()
    fake._btn = {"left": True}
    ns = _run_cart(src, frames=1, fake=fake)
    assert ns["x"] == -2


def test_touched_helper_and_random():
    prog = _program(
        ["r"],
        [mk("on_update", children=[
            mk("if", {"cond": mk("touched")}, children=[
                mk("set_var", {"var": "r", "value": mk("op_rnd", {"n": 5})})])])],
    )
    src = blocks.compile_blocks(prog)
    assert "def _touched():" in src and "rnd(5)" in src
    _assert_micropython_safe(src)
    fake = _FakeAPI()
    fake._touch = (10, 10, True)               # a tap this frame
    _run_cart(src, frames=1, fake=fake)


# ----------------------------------------------------------------------------
# Every category: at least one compiled-and-runs case (the representative game)
# ----------------------------------------------------------------------------

def _the_little_game():
    """on_start sets a var; on_update moves it on a button; on_draw cls + spr.
    Touches events, control, draw, input, variables, operators, and sound."""
    return _program(
        ["x", "score"],
        [
            mk("on_start", children=[
                mk("set_var", {"var": "x", "value": 100}),
                mk("set_var", {"var": "score", "value": 0})]),
            mk("on_update", children=[
                # control + input + variables + operators
                mk("if", {"cond": mk("btn", {"dir": "right"})}, children=[
                    mk("change_var", {"var": "x", "value": 2}),
                    mk("change_var", {"var": "score", "value": 1})]),
                mk("if", {"cond": mk("btn", {"dir": "left"})}, children=[
                    mk("change_var", {"var": "x", "value": -2})]),
                # sound on a pressed edge
                mk("if", {"cond": mk("btnp", {"dir": "a"})}, children=[
                    mk("sfx", {"n": 0}),
                    mk("beep", {"freq": 440})])]),
            mk("on_draw", children=[
                mk("cls", {"color": "black"}),
                mk("spr", {"id": 0, "x": mk("var", {"var": "x"}), "y": 120}),
                mk("print", {"text": "HI", "x": 8, "y": 8, "color": "white"})]),
        ],
    )


def test_representative_game_compiles_safe_and_runs():
    src = blocks.compile_blocks(_the_little_game())
    # (a) parses, (b) MicroPython-safe
    _assert_micropython_safe(src)
    # (c) runs headlessly as a cart, moving on input
    fake = _FakeAPI()
    fake._btn = {"right": True}
    fake._btnp = {"a": True}
    ns = _run_cart(src, frames=5, fake=fake)
    assert ns["x"] == 100 + 2 * 5              # moved right each frame
    assert ns["score"] == 5
    # sound + draw verbs actually fired
    names = {c[0] for c in fake.calls}
    assert {"cls", "spr", "print", "sfx", "beep"} <= names


def test_each_category_emits_runnable_code():
    # one block from each category, all in one program, compiled + run clean.
    samples = {
        blocks.CAT_EVENTS: None,   # the hats themselves below
        blocks.CAT_CONTROL: mk("repeat", {"times": 1}, children=[
            mk("pix", {"x": 0, "y": 0, "color": "white"})]),
        blocks.CAT_DRAW: mk("circ", {"x": 10, "y": 10, "r": 4, "color": "green"}),
        blocks.CAT_INPUT: mk("if", {"cond": mk("btnp", {"dir": "b"})}, children=[
            mk("beep", {"freq": 220})]),
        blocks.CAT_VARIABLES: mk("set_var", {"var": "v", "value": mk("var", {"var": "v"})}),
        blocks.CAT_OPERATORS: mk("set_var", {"var": "v", "value": mk("op_div", {"a": 6, "b": 2})}),
        blocks.CAT_SOUND: mk("sfx", {"n": 1}),
    }
    body = [b for b in samples.values() if b is not None]
    prog = _program(["v"], [mk("on_update", children=body)])
    src = blocks.compile_blocks(prog)
    _assert_micropython_safe(src)
    _run_cart(src, frames=2)


# ----------------------------------------------------------------------------
# Compiler: robustness / safety guards
# ----------------------------------------------------------------------------

def test_text_literal_is_escaped_not_fstring():
    prog = _program([], [mk("on_draw", children=[
        mk("print", {"text": 'he said "hi"\nbye', "x": 0, "y": 0, "color": "white"})])])
    src = blocks.compile_blocks(prog)
    assert r'\"hi\"' in src and r"\n" in src            # escaped, still a plain str
    _assert_micropython_safe(src)
    _run_cart(src)


def test_unknown_block_and_bad_var_raise_blockerror():
    import pytest
    with pytest.raises(blocks.BlockError):
        blocks.compile_blocks(_program([], [mk("on_draw", children=[{"t": "nope", "p": {}}])]))
    with pytest.raises(blocks.BlockError):
        blocks.compile_blocks(_program(["x; import os"], []))   # not an identifier
    with pytest.raises(blocks.BlockError):
        # a set_var referencing an undeclared variable
        blocks.compile_blocks(_program([], [mk("on_draw", children=[
            mk("set_var", {"var": "ghost", "value": 1})])]))


# ----------------------------------------------------------------------------
# Store glue: load_blocks / save_blocks (atomic blocks.json + compiled main.py)
# ----------------------------------------------------------------------------

def test_save_blocks_persists_tree_and_compiled_main(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Block Cart", root)
    prog = _the_little_game()
    status, msg = moy_carts.save_blocks(cart, prog)
    assert status == moy_carts.SAVE_OK, msg
    # both files landed; main.py is the compiled, runnable source
    reloaded = moy_carts.load(cart["path"])
    # blocks.json round-trips, with the digest of the code it made beside it
    made = reloaded["blocks"].pop("made")
    assert reloaded["blocks"].pop("was")
    assert made == blocks.made_digest(reloaded["src"])
    assert reloaded["blocks"] == prog
    assert reloaded["src"].startswith("# Made with Moybyte blocks")
    assert "def _draw():" in reloaded["src"]
    # load_blocks reads the tree directly too (by path or cart)
    tree = moy_carts.load_blocks(cart["path"])
    assert tree.pop("made") == made and tree.pop("was") and tree == prog
    # the compiled main.py actually runs as a cart
    _run_cart(reloaded["src"], frames=2)


def test_save_blocks_rejects_corrupt_program_without_touching_files(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Block Cart", root, src="def _draw():\n    cls(1)\n")
    good_main = moy_carts.load(cart["path"])["src"]
    status, msg = moy_carts.save_blocks(cart, _program([], [
        mk("on_draw", children=[{"t": "bogus", "p": {}}])]))
    assert status == moy_carts.SAVE_BAD_SYNTAX and msg
    # neither blocks.json nor main.py was written/truncated
    assert moy_carts.load_blocks(cart["path"]) is None
    assert moy_carts.load(cart["path"])["src"] == good_main


def test_code_authored_cart_has_no_blocks():
    # a normal cart (no blocks.json) loads with blocks == None (back-compat).
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = d + "/carts"
        moy_carts.ensure_dirs(root)
        c = moy_carts.create("Plain", root, src="def _draw():\n    cls(0)\n")
        assert moy_carts.load(c["path"])["blocks"] is None


# ----------------------------------------------------------------------------
# End-to-end: a block-compiled cart runs through the real host Workstation
# ----------------------------------------------------------------------------

def test_block_cart_runs_through_workstation(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    # author a cart from blocks, save (compiles main.py), rescan so the launcher sees it
    cart = moy_carts.create("My Block Game", str(tmp_path / "carts"), type="game")
    status, msg = moy_carts.save_blocks(cart, _the_little_game())
    assert status == moy_carts.SAVE_OK, msg
    ws.launcher.items = shelf(str(tmp_path / "carts"))
    select_on_home(ws, "My Block Game")
    ws.open()
    assert ws.cart_error is None and ws.ns is not None  # compiled cleanly + started
    for _ in range(10):
        ws.frame(1 / 30)
    assert ws.cart_error is None                        # ran 10 frames clean
    assert ws.ns["x"] == 100                            # _init set it; no input held


# ----------------------------------------------------------------------------
# Typed literals in expr slots (#29 blocking gap) + the number helpers
# ----------------------------------------------------------------------------

def test_literal_in_expr_slot_compiles_bare_and_runs():
    # an integer literal in an expr slot emits the BARE value; a kid can finally
    # `set score to 0` / `set x to 50` / compare `> 100`.
    prog = _program(["score", "x"], [mk("on_start", children=[
        mk("set_var", {"var": "score", "value": 0}),
        mk("set_var", {"var": "x", "value": 50}),
    ]), mk("on_update", children=[
        mk("if", {"cond": mk("op_gt", {"a": mk("var", {"var": "x"}), "b": 100})},
           children=[mk("change_var", {"var": "score", "value": 1})]),
    ])])
    src = blocks.compile_blocks(prog)
    assert "score = 0" in src and "x = 50" in src
    assert "if x > 100:" in src and "score += 1" in src
    _assert_micropython_safe(src)
    fake = _run_cart(src)
    assert fake["score"] == 0 and fake["x"] == 50


def test_float_literal_in_expr_slot():
    prog = _program(["g"], [mk("on_start", children=[
        mk("set_var", {"var": "g", "value": 4.5})])])
    src = blocks.compile_blocks(prog)
    assert "g = 4.5" in src
    assert _run_cart(src)["g"] == 4.5


def test_parse_number_literal_coerces_and_sanitizes():
    p = blocks.parse_number_literal
    assert p("5") == 5 and isinstance(p("5"), int)
    assert p("-3") == -3
    assert p("4.5") == 4.5
    assert p("1.2.3") == 1.23         # second dot dropped, its digits kept
    assert p("x9y") == 9              # letters dropped
    assert p("", 7) == 7 and p("-", 7) == 7 and p(".", 7) == 7   # nothing usable -> default
    # a sanitized literal can never carry code through to the compiler
    assert p("0); import os #") == 0


def test_is_literal_value():
    assert blocks.is_literal_value(0) and blocks.is_literal_value("hi")
    assert blocks.is_literal_value(None)
    assert not blocks.is_literal_value(mk("op_add", {"a": 1, "b": 2}))


def test_op_rnd_is_an_integer_and_takes_an_expression():
    # op_rnd now emits a whole number and its bound is an expr slot (so `random to W`
    # or `random to (x + 5)` works, not just a literal).
    prog = _program(["r"], [mk("on_start", children=[
        mk("set_var", {"var": "r", "value": mk("op_rnd", {"n": 10})})])])
    src = blocks.compile_blocks(prog)
    assert "int(rnd(10))" in src
    _run_cart(src)
    # an expression as the bound compiles too
    prog2 = _program(["r"], [mk("on_start", children=[
        mk("set_var", {"var": "r", "value": mk("op_rnd", {"n": mk("op_add", {"a": 100, "b": 5})})})])])
    assert "int(rnd(100 + 5))" in blocks.compile_blocks(prog2)


def test_tap_position_readers_compile_and_hit_test():
    # touch_x / touch_y let a tap game know WHERE the tap landed.
    prog = _program(["hit"], [mk("on_update", children=[
        mk("if", {"cond": mk("op_gt", {"a": mk("touch_x"), "b": 100})},
           children=[mk("set_var", {"var": "hit", "value": 1})])])])
    src = blocks.compile_blocks(prog)
    assert "_touch_x()" in src and "def _touch_x():" in src
    _assert_micropython_safe(src)
    # with a tap at x=150, the branch fires
    fake = _FakeAPI()
    fake._touch = (150, 50, True)
    fake = _run_cart(src, frames=1, fake=fake)
    assert fake["hit"] == 1
    # no tap -> _touch_x returns -100, branch does not fire
    fake2 = _FakeAPI()
    fake2._touch = None
    fake2 = _run_cart(src, frames=1, fake=fake2)
    assert fake2.get("hit", 0) == 0


# ----------------------------------------------------------------------------
# The shipped moybyte.tap_only_red.moy: its blocks.json is the source of truth,
# compiles to the shipped main.py, and the cart plays (a red scores, a lure misses).
# ----------------------------------------------------------------------------

def _tap_only_red_dir():
    return str(ROOT / "system_carts" / "moybyte.tap_only_red.moy")


def test_tap_only_red_blocks_json_compiles_to_shipped_main():
    import json
    base = _tap_only_red_dir()
    with open(base + "/blocks.json") as f:
        prog = json.loads(f.read())
    with open(base + "/main.py") as f:
        shipped = f.read()
    # the cart is block-authored: blocks.json compiles to EXACTLY the shipped main.py
    assert blocks.compile_blocks(prog) == shipped
    assert blocks.is_block_authored_source(shipped)


def test_tap_only_red_cart_loads_blocks_and_a_scene():
    base = _tap_only_red_dir()
    cart = moy_carts.load(base)
    assert cart is not None and cart["blocks"] is not None
    assert cart["blocks"]["vars"] and cart["blocks"]["objects"]
    assert cart["scenes"], "its bubbles are the scene's actors"


def _tap(ws, a):
    x, y = a.x + 16, a.y + 16                           # the middle of a 32px bubble
    ws.input.pointer.place(x, y)
    ws.input.game_pointer = (x, y, True)
    ws.frame(1 / 30)
    ws.input.game_pointer = None


def test_tap_only_red_scores_a_red_and_misses_a_lure(tmp_path):
    from runtime import host_app
    cart = moy_carts.load(_tap_only_red_dir())
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.items = [cart]
    ws.launcher.sel = 0
    ws.open()
    assert ws.cart_error is None
    ws.input.game_pointer = None
    for _ in range(3):
        ws.frame(1 / 30)
    from ws_helpers import things
    red = [a for a in things(ws, "red") if 40 <= a.y <= 180][0]
    assert red.size == 400, "a bubble is drawn, and tapped, 32px wide"
    _tap(ws, red)
    assert (ws.ns["score"], ws.ns["misses"]) == (1, 0)
    assert red.y >= 230, "a popped bubble starts again below the screen"
    lure = [a for a in things(ws, "lure") if 40 <= a.y <= 180][0]
    _tap(ws, lure)
    assert (ws.ns["score"], ws.ns["misses"]) == (1, 1)
    # a red that floats off the top is a miss too, and five misses start over
    ws.ns["misses"] = 4
    red = things(ws, "red")[0]
    red.y = -40
    ws.frame(1 / 30)
    ws.frame(1 / 30)
    assert (ws.ns["score"], ws.ns["misses"]) == (0, 0)


def test_tap_only_red_is_in_the_device_cart_bundle():
    # gen_device_carts must pick the cart up (it scans system_carts/), and carry
    # its blocks.json so the on-device block editor opens it as blocks.
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "tools"))
    import gen_device_carts
    carts = gen_device_carts.build_carts(str(ROOT / "system_carts"))
    tg = [c for c in carts if c["title"] == "Tap Only Red"]
    assert tg, "Tap Only Red not in the device bundle"
    assert tg[0].get("blocks"), "Tap Only Red must carry blocks.json into the bundle"
    # the rendered module is valid Python (repr round-trips)
    compile(gen_device_carts.render_module(carts), "<carts_data>", "exec")


def test_bumps_is_true_once_a_touch(tmp_path):
    """A bump is the overlap's edge; with a solid thing (its picture's flag
    0) edge contact counts, so a body stopped against it bumps it."""
    from blocks_helpers import blocks_run
    from ws_helpers import things
    prog = {"vars": ["n", "over"], "scripts": [], "objects": [{"tag": "coin", "scripts": [
        mk("on_update", children=[
            mk("set_var", {"var": "over", "value": mk("actor_touching", {"tag": "moy"})}),
            mk("if", {"cond": mk("actor_bumps", {"tag": "moy"})},
               children=[mk("change_var", {"var": "n", "value": 1})])])]}]}
    _assert_micropython_safe(blocks.compile_blocks(prog))
    rows = [{"tag": "coin", "tile": 5, "x": 0, "y": 0}, {"tag": "moy", "tile": 1, "x": 40, "y": 0}]
    for solid in (False, True):
        ws, frame = blocks_run(tmp_path / str(solid), prog, rows, flags={5: 1} if solid else {})
        moy = things(ws, "moy")[0]

        def frames(k, x):
            moy.x = x
            frame(k)
        frames(2, 40)
        assert ws.ns["n"] == 0
        frames(5, 4)
        assert ws.ns["n"] == 1                  # five frames touching: one bump
        frames(1, 40)
        frames(1, 4)
        assert ws.ns["n"] == 2                  # the next touch bumps again
        frames(1, 40)
        frames(1, 8)
        assert ws.ns["n"] == (3 if solid else 2)        # side by side touches a solid one alone
        assert ws.ns["over"] is False                   # and "touching?" is the overlap


def test_bounce_turns_at_the_carts_own_canvas_edge(tmp_path):
    from blocks_helpers import blocks_run
    from ws_helpers import things
    prog = {"vars": [], "scripts": [], "objects": [{"tag": "ball", "scripts": [
        mk("on_start", children=[mk("point_dir", {"d": 90})]),
        mk("on_update", children=[mk("bounce_edge")])]}]}
    src = blocks.compile_blocks(prog)
    assert "312" not in src and "232" not in src
    ws, frame = blocks_run(tmp_path, prog, [{"tag": "ball", "tile": 1, "x": 155, "y": 50}],
                           canvas=(160, 120))
    frame()
    ball = things(ws, "ball")[0]
    assert ball.turn == 270 and ball.x == 151            # inside a 160-wide canvas


# -- readable code: the parentheses Python needs, and the Code tab's 40 columns --

_OPS = ("op_add", "op_sub", "op_mul", "op_div", "op_mod", "op_eq", "op_lt", "op_gt",
        "op_le", "op_ge", "op_ne", "op_and", "op_or", "op_min", "op_max")


def _tree(r, depth):
    if depth <= 0 or r.random() < 0.25:
        if r.random() < 0.4:
            return r.choice([0, 1, 2, -1, -3, 0.5, -0.5, 7, True])
        return mk("var", {"var": r.choice("abc")})
    k = r.random()
    if k < 0.7:
        return mk(r.choice(_OPS), {"a": _tree(r, depth - 1), "b": _tree(r, depth - 1)})
    if k < 0.85:
        return mk(r.choice(("op_not", "op_abs", "op_round", "op_sqrt")), {"a": _tree(r, depth - 1)})
    return mk("op_join", {"a": _tree(r, depth - 1), "b": r.choice(["x", _tree(r, depth - 1)])})


def _parenthesized(v):
    """`v` with every operator in parentheses: the form the compiler wrote
    before it dropped the ones Python's precedence makes needless."""
    if not isinstance(v, dict):
        return repr(v) if not isinstance(v, str) else '"' + v + '"'
    t, p = v["t"], v.get("p", {})
    if t == "var":
        return p["var"]
    if t == "op_join":
        return "(str(%s) + str(%s))" % (_parenthesized(p["a"]), _parenthesized(p["b"]))
    d = blocks.block_def(t)
    code = d["expr"]
    for s in d["slots"]:
        code = code.replace("{" + s["name"] + "}", "(" + _parenthesized(p[s["name"]]) + ")")
    return "(" + code + ")" if "prec" in d else code


def _outcome(code, a, b, c):
    try:
        v = eval(code, {}, {"a": a, "b": b, "c": c})
        return (type(v).__name__, repr(v))
    except Exception as e:  # noqa: BLE001 -- the same error is the same outcome
        return ("raises", type(e).__name__)


def test_an_expression_evaluates_as_its_fully_parenthesized_form():
    """The compiler parenthesizes only where Python's precedence needs it
    (`a + b * c`, `(a + b) * c`), and every expression it writes evaluates
    exactly as the same tree with every operator in parentheses: the same
    value, the same type, the same error."""
    import random
    r = random.Random(29)
    values = [0, 1, 2, -2, 0.5, 3.75, -1.5, "s", ""]
    for _ in range(600):
        e = _tree(r, 5)
        prog = _program(["a", "b", "c", "out"], [mk("on_update", children=[
            mk("set_var", {"var": "out", "value": e})])])
        src = blocks.compile_blocks(prog)
        made = src.split("def _update(dt):\n", 1)[1].split("\n\n", 1)[0]
        made = "\n".join(ln[4:] for ln in made.split("\n") if not ln.strip().startswith("global"))
        assert made.startswith("out = "), made
        code = made[len("out = "):]
        for _k in range(3):
            a, b, c = (r.choice(values) for _i in range(3))
            assert _outcome(code, a, b, c) == _outcome(_parenthesized(e), a, b, c), (code, a, b, c)


def test_an_else_holding_one_if_is_its_elif():
    prog = _program(["n", "out"], [mk("on_update", children=[
        mk("if_else", {"cond": mk("op_lt", {"a": mk("var", {"var": "n"}), "b": 0})}, children=[
            mk("set_var", {"var": "out", "value": -1}), mk("else"),
            mk("if_else", {"cond": mk("op_eq", {"a": mk("var", {"var": "n"}), "b": 0})},
               children=[mk("set_var", {"var": "out", "value": 0}), mk("else"),
                         mk("set_var", {"var": "out", "value": 1})])])])])
    src = blocks.compile_blocks(prog)
    assert "    if n < 0:\n        out = -1\n    elif n == 0:\n        out = 0\n    else:\n" in src
    for n, want in ((-5, -1), (0, 0), (3, 1)):
        ns = {}
        exec(src, ns)
        ns["n"] = n
        ns["_update"](0)
        assert ns["out"] == want


def test_a_long_line_breaks_inside_its_brackets_to_fit_60_columns():
    """A long and/or condition breaks before its operators and a long call
    after a comma, inside brackets, so every line fits 60 columns (owner,
    2026-12-19) and the code runs as one line would."""
    solid = lambda x, y: mk("solid_at", {"x": x, "y": y})  # noqa: E731
    v = lambda n: mk("var", {"var": n})  # noqa: E731
    add = lambda a, b: mk("op_add", {"a": a, "b": b})  # noqa: E731
    cond = mk("op_and", {"a": mk("op_ge", {"a": v("speed_y"), "b": 0}),
                         "b": mk("op_or", {"a": solid(add(v("hero_x"), 1), add(v("hero_y"), 8)),
                                           "b": solid(add(v("hero_x"), 6), add(v("hero_y"), 8))})})
    prog = _program(["speed_y", "hero_x", "hero_y", "landed"], [mk("on_update", children=[
        mk("if", {"cond": cond}, children=[
            mk("set_var", {"var": "landed", "value": 1}),
            mk("print", {"text": "landed on the ground, well done", "x": v("hero_x"),
                         "y": v("hero_y"), "color": "yellow"})])])])
    src = blocks.compile_blocks(prog)
    made = src.split("def _update(dt):\n", 1)[1].split("\n\n", 1)[0]
    assert max(len(ln) for ln in made.split("\n")) <= 60, made
    assert ("    if (speed_y >= 0\n"
            "            and (world.solid(hero_x + 1, hero_y + 8)\n"
            "                 or world.solid(hero_x + 6, hero_y + 8))):\n") in made
    assert ('        print("landed on the ground, well done", hero_x,\n'
            '              hero_y, col("yellow"))') in made
    ns = {"print": lambda *a: printed.append(a), "col": lambda n: n,
          "world": type("w", (), {"solid": staticmethod(lambda x, y: "wall" if y >= 80 else None)})}
    printed = []
    exec(src, ns)
    ns.update(speed_y=1, hero_x=0, hero_y=72)
    ns["_update"](0)
    assert ns["landed"] == 1 and printed == [("landed on the ground, well done", 0, 72, "yellow")]
