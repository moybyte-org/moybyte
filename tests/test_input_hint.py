"""#42 Thread 3 -- the unified input model.

Two concrete deliverables, per the issue's Thread 3 (docs/issues/open/0042-...):

  (a) A cart manifest hint ("input": ["buttons"|"touch"|"keyboard", ...]) so a
      surface can show only the controls a cart actually reads (e.g. the web
      view's virtual gamepad only when the cart uses buttons). Optional,
      absent/invalid -> None, and every consumer treats None as "show
      everything" -- zero regression for a cart that never declares it.
      Threaded end-to-end: manifest.json -> moy_carts.load()/seed_builtins() ->
      tools/gen_device_carts.py (the device seed generator) ->
      web_input.effective_input_kinds() -> the runner page's applyInputHint().

  (b) ONE shared source<->cart-API mapping every input consumer reads
      (runtime.web_input.BUTTON_NAMES + apply_events). The two streaming
      transports that used to consult it (tools/web_console.py + the device
      web view) died in the 2026-08 streaming sunset; the surviving consumer
      is the wasm head's worker input pump (web_boot), and the table/decoder
      pins below keep it honest.
"""

import json
import os

from runtime import moy_carts
from runtime import web_input


SYSTEM_CARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "system_carts")


# ---------------------------------------------------------------------------
# (a) the manifest input hint: normalize / load / seed_builtins / codegen
# ---------------------------------------------------------------------------


def test_an_input_hint_reads_as_its_known_kinds(tmp_path):
    """A manifest's "input" as the store reads it: the kinds it knows, in
    order, or None when it is not a list or holds none of them."""
    carts_dir = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts_dir)
    cart = moy_carts.create("Hinted", carts_dir, src="def _draw():\n    cls(0)\n")
    man_path = cart["path"] + "/manifest.json"
    man = json.loads(open(man_path, encoding="utf-8").read())
    for value, want in ((None, None), ("touch", None), ([], None), (["bogus"], None),
                        (["touch", "bogus"], ("touch",)),
                        (["buttons", "keyboard"], ("buttons", "keyboard"))):
        man["input"] = value
        open(man_path, "w", encoding="utf-8").write(json.dumps(man))
        assert moy_carts.entry(cart["path"])["input"] == want, value


def test_cart_without_hint_defaults_to_none_zero_regression(tmp_path):
    """A cart with no "input" key in its manifest -- the overwhelming majority,
    every pre-#42 cart -- loads with input=None, which every consumer (below)
    treats as "show every control" (today's behaviour, unchanged)."""
    carts_dir = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts_dir)
    cart = moy_carts.create("Plain", carts_dir, src="def _draw():\n    cls(0)\n")
    assert cart["input"] is None


def test_manifest_input_hint_round_trips_through_load(tmp_path):
    carts_dir = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts_dir)
    cart = moy_carts.create("Hinted", carts_dir, src="def _draw():\n    cls(0)\n")
    man_path = cart["path"] + "/manifest.json"
    man = json.loads(open(man_path, encoding="utf-8").read())
    man["input"] = ["touch", "buttons"]
    open(man_path, "w", encoding="utf-8").write(json.dumps(man))
    reloaded = moy_carts.load(cart["path"])
    assert reloaded["input"] == ("touch", "buttons")


def test_seed_builtins_writes_input_hint_when_seed_declares_it(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    seed = [{"title": "Seed", "type": "game", "version": 1,
            "src": "def _draw():\n    cls(0)\n", "cfg": {}, "edit": [],
            "input": ["touch"]}]
    moy_carts.seed_builtins(seed, root)
    [cart] = moy_carts.scan(root)
    assert cart["input"] == ("touch",)


def test_seed_builtins_omits_input_when_seed_has_none(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    seed = [{"title": "Seed", "type": "game", "version": 1,
            "src": "def _draw():\n    cls(0)\n", "cfg": {}, "edit": []}]
    moy_carts.seed_builtins(seed, root)
    [cart] = moy_carts.scan(root)
    assert cart["input"] is None


def test_gen_device_carts_carries_the_input_hint_from_manifest():
    """The device build's codegen (tools/gen_device_carts.py, which turns
    system_carts/*.moy into the embedded CARTS list moy_runtime.seed_builtins()
    writes to SD) must thread "input" through exactly like "permissions"."""
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(SYSTEM_CARTS), "tools"))
    import gen_device_carts
    carts = {c["title"]: c for c in gen_device_carts.build_carts(SYSTEM_CARTS, fixtures=True)}
    assert carts["Tap Only Red"]["input"] == ["touch"]
    assert carts["Brick Siege"]["input"] == ["buttons"]
    assert carts["Letter Blitz"]["input"] == ["keyboard", "touch"]
    # A cart that never declares the hint carries no "input" key at all (matches
    # the "permissions" precedent: absent, not an empty list).
    assert "input" not in carts["Sakura"]


def test_seed_system_carts_have_a_bumped_version_and_declared_kinds_match_their_api():
    """The three carts chosen to MODEL the hint (#42 Thread 3): a touch-only game,
    a buttons-only game, and a textmode()+touch game -- each manifest version is
    bumped (#47) so an already-seeded device/host picks up the new hint."""
    for folder, title, kinds, min_version in (
        ("moybyte.tap_only_red", "Tap Only Red", ["touch"], 5),
        ("moybyte.brick_siege", "Brick Siege", ["buttons"], 7),
        ("moybyte.letter_blitz", "Letter Blitz", ["keyboard", "touch"], 13),
    ):
        man = json.loads(open(os.path.join(SYSTEM_CARTS, folder + ".moy", "manifest.json"),
                              encoding="utf-8").read())
        assert man["title"] == title
        assert man["input"] == kinds
        assert man["version"] >= min_version


# ---------------------------------------------------------------------------
# (a) the browser page gates its virtual controls on the hint
# ---------------------------------------------------------------------------


def test_page_gates_virtual_gamepad_and_soft_keyboard_on_the_input_hint():
    # The page is a plain file in the build that ships it since moycore stage 4
    # (it was generated from a Python string back when three transports shared
    # it, and the last two of those are gone).
    text = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "firmware", "web_runner", "page_core.html"),
                encoding="utf-8").read()
    assert "INPUT=a.input||null" in text
    assert "function applyInputHint()" in text
    assert 'INPUT.indexOf("buttons")>=0' in text
    assert 'INPUT.indexOf("keyboard")>=0' in text
    assert "function syncCtl()" in text
    # applyInputHint() must run on every /assets fetch (i.e. every cart change),
    # not just once at page load, so switching carts re-gates the controls.
    assert "INPUT=a.input||null;applyInputHint();" in text


# ---------------------------------------------------------------------------
# (b) ONE shared source<->cart-API mapping, not two hand-rolled tables
# ---------------------------------------------------------------------------


def test_apply_events_gates_unknown_button_names():
    """BUTTON_NAMES membership is enforced in the ONE shared decoder
    (web_view.apply_events -- the wasm head's input path), so a stray/unknown
    name can't wedge a held button forever."""
    held = {}

    class Input:
        def set_button(self, name, down):
            held[name] = down

    class Pointer:
        pass

    inp, ptr = Input(), Pointer()
    web_input.apply_events([{"type": "hold", "name": "nonsense", "down": True}],
                          inp, ptr)
    assert "nonsense" not in held
    web_input.apply_events([{"type": "hold", "name": "left", "down": True}],
                          inp, ptr)
    assert held.get("left") is True


def test_button_names_pinned_to_the_shared_table():
    """Pin the ONE table every input consumer reads (runtime.web_input
    .BUTTON_NAMES): the boards' eighteen names, since a gamepad held at the
    page presses X, Y, Select, Start and the shoulders as a board's does."""
    assert set(web_input.BUTTON_NAMES) == {
        "left", "right", "up", "down", "a", "b", "run", "home",
        "x", "y", "stop", "save", "share", "select", "start", "full", "l", "r"}


def test_button_names_is_the_board_input_table_itself():
    """Not a second copy of it. A button added to InputTable.BUTTONS used to
    be dropped silently by the browser: apply_events gates `hold` events on
    BUTTON_NAMES membership, so an unlisted name is discarded as junk with no
    error anywhere."""
    from runtime.moy_input import InputTable
    assert web_input.BUTTON_NAMES is InputTable.BUTTONS


def test_a_new_board_button_reaches_the_browser_decoder(monkeypatch):
    from runtime.moy_input import InputTable
    monkeypatch.setattr(InputTable, "BUTTONS", InputTable.BUTTONS + ("menu",))
    import importlib
    importlib.reload(web_input)
    try:
        held = {}

        class Input:
            def set_button(self, name, down):
                held[name] = down

        web_input.apply_events([{"type": "hold", "name": "menu", "down": True}],
                               Input(), object())
        assert held.get("menu") is True
    finally:
        monkeypatch.undo()             # before the reload, or the name sticks
        importlib.reload(web_input)


def test_the_browser_table_is_the_boards_in_their_order():
    """The browser's table is the boards' (web_boot builds an InputTable), in
    libmoy's order, the host's eight its prefix
    (tests/test_moy_button_order.py says why the order is libmoy's)."""
    from runtime.moy_input import HOST_NAMES
    assert len(web_input.BUTTON_NAMES) == 18
    assert web_input.BUTTON_NAMES[:8] == HOST_NAMES


def _declared_inputs(board_dir):
    """A board's INPUT_KINDS, read from its moy_runtime.py without importing
    the device tier."""
    import ast
    path = os.path.join(os.path.dirname(SYSTEM_CARTS), "firmware", board_dir,
                        "modules", "moy_runtime.py")
    for node in ast.parse(open(path).read()).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "INPUT_KINDS":
            return ast.literal_eval(node.value)
    raise AssertionError("%s declares no INPUT_KINDS" % path)


def test_the_cores3s_hints_show_the_pads_keys_from_boot_and_under_a_touch(tmp_path):
    """The CoreS3's Gamepad3 is the input from boot, so every hint strip
    draws the pad's keys; a touch on its glass keeps them up."""
    from runtime import host_app
    from runtime.toolkit import ui_draw
    was = ui_draw.input_kind(), ui_draw.hint_kind()
    try:
        ws = host_app.build_workstation(str(tmp_path / "carts"))
        ws.use_inputs(_declared_inputs("m5stack_cores3_se"))
        assert ui_draw.hint_kind() == "pad" and ui_draw.input_kind() == "pad"
        ws.input_used("touch")
        assert ui_draw.input_kind() == "touch" and ui_draw.hint_kind() == "pad"
        ws.input_used("ble")
        assert ui_draw.hint_kind() == "keys"
    finally:
        ui_draw.input_kind(was[0])
        ui_draw.hint_kind(was[1])
