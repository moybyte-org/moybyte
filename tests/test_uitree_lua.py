"""The UI tree API's Lua layer (runtime/run/uitree.lua) on the host console.

- An app written in it opens, paints, takes input and closes beside today's.
- Moy Mesh's thread and Radio ports draw their recorded frames through one
  input script, on the handheld and in a desk window
  (tests/uitree_lua_shots.py, which also draws them beside the hand-written
  pages they port).
- The checker (tools/uitree_lua_check.py): one failing case per error code a
  Lua app can raise, each reported at its file and line.
"""
import time
import json
import os
import shutil
import sys
import tempfile
import zlib

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE, os.path.join(ROOT, "tools")]

import uitree_lua_shots as shots  # noqa: E402
import uitree_lua_check as checker  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "uitree_lua")
MESH_GOLDENS = os.path.join(HERE, "shell_goldens", "uitree_mesh.json")


def _cart(root, name, main, extra=None):
    d = os.path.join(root, name + ".moy")
    os.makedirs(d)
    files = dict(extra or {})
    files["main.lua"] = main
    man = {"format": "moy-1", "title": name, "runtime": "lua", "main": "main.lua",
           "sources": [f for f in files if f not in ("fire.lua",)],
           "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}
    man["sources"].sort(key=lambda f: f == "main.lua")
    for f, text in files.items():
        with open(os.path.join(d, f), "w") as fh:
            fh.write(text)
    with open(os.path.join(d, "manifest.json"), "w") as fh:
        json.dump(man, fh)
    return d


def _console(carts, size="320"):
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    ws = host_app.build_workstation(carts, **shots.SIZES[size])
    ws.look.set_theme("moy", persist=False, variant="dark")
    ws.bar_layer.clock_text = lambda: "10:30"   # (runs compared are made minutes apart)
    drv = host_app.ConsoleDriver(ws)

    def frame():
        quiesce(ws)
        ws.mark_dirty()
        drv.frame(shots.DT)
    return ws, drv, frame, open_cart


def test_an_app_opens_paints_takes_input_and_closes(tmp_path):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    shutil.copytree(os.path.join(FIX, "counter.moy"), os.path.join(carts, "counter.moy"))
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Tree Counter")
    for _ in range(4):
        frame()
    player = ws.run.player
    assert player is not None and player.cart_error is None
    before = bytes(drv.rgb888())
    for _ in range(3):
        drv.press("a")
        frame()
        frame()
    assert player.cart_error is None
    after = bytes(drv.rgb888())
    assert before != after, "three presses of the focused Add one changed nothing on glass"
    ws.spine.exit_to_caller()
    assert player.lua is None, "the app's Lua state outlived its run"


def _form_run(carts):
    """Tree Form (tests/fixtures/uitree_lua/form.moy) opened and pressed three
    times: its frames before and after, and its pmem cell 0."""
    from runtime import host_app
    host_app.moy_carts.ensure_dirs(carts)
    shutil.copytree(os.path.join(FIX, "form.moy"), os.path.join(carts, "form.moy"))
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Tree Form")
    for _ in range(4):
        frame()
    player = ws.run.player
    before = bytes(drv.rgb888())
    for _ in range(3):
        drv.press("a")
        frame()
        frame()
    assert player.cart_error is None, player.cart_error
    player.lua.flush_pmem()
    pmem = ws.run.project.pmem
    cells = pmem.cell(0)
    assert not any(pmem.cell(i) for i in range(1, 256)), "the layer keeps nothing in an app's save"
    after = bytes(drv.rgb888())
    ws.spine.exit_to_caller()
    return before, after, cells


def test_a_board_runs_the_frozen_layer_as_the_host_runs_the_files(tmp_path, monkeypatch):
    """A board reads the layer from uitree_lua (tools/uitree_lua_freeze.py):
    each text keeps its file's lines, deflated (the browser's as text), and
    Tree Form draws the same frames and keeps the same count on either as on
    the files."""
    import lua_ext
    import uitree_lua_freeze as freeze
    for name in freeze.FILES:
        with open(os.path.join(freeze.RUN, name)) as f:
            src = f.read()
        assert freeze.strip(src).count("\n") == src.count("\n"), name
    files = _form_run(str(tmp_path / "a"))
    assert files[0] != files[1] and files[2] == 3, files[2]
    mods = tmp_path / "mods"
    mods.mkdir()
    freeze.main(["", str(mods)])
    monkeypatch.syspath_prepend(str(mods))
    monkeypatch.setattr(lua_ext, "_uitree_src", {})
    monkeypatch.delitem(sys.modules, "uitree_lua", raising=False)
    try:
        with open(os.path.join(freeze.RUN, "uitree.lua")) as f:
            assert zlib.decompress(lua_ext.uitree_source(), -freeze.WBITS) == freeze.strip(f.read()).encode()
        assert _form_run(str(tmp_path / "b")) == files
    finally:
        sys.modules.pop("uitree_lua", None)
    text = tmp_path / "text"
    text.mkdir()
    freeze.main(["", str(text), "--text"])
    monkeypatch.syspath_prepend(str(text))
    monkeypatch.setattr(lua_ext, "_uitree_src", {})
    try:
        with open(os.path.join(freeze.RUN, "uitree.lua")) as f:
            assert lua_ext.uitree_source() == freeze.strip(f.read())
        assert _form_run(str(tmp_path / "c")) == files
    finally:
        sys.modules.pop("uitree_lua", None)


def test_a_deflated_chunk_has_one_window_on_every_tier():
    """The window the freeze deflates in is the ring a board's moycore
    inflates through and the widest the host's binding takes."""
    import re
    import uitree_lua_freeze as freeze
    from runtime import lua_binding
    with open(os.path.join(ROOT, "native", "moycore", "modmoycore.c")) as f:
        ring = int(re.search(r"#define MOYCORE_Z_WINDOW (\d+)", f.read()).group(1))
    assert ring == 1 << freeze.WBITS == 1 << lua_binding.Z_WBITS


@pytest.mark.parametrize("size", sorted(shots.SIZES))
@pytest.mark.parametrize("screen", sorted(shots.SCREENS))
def test_the_mesh_screens_draw_their_recorded_frames(screen, size, request):
    """Each named shot of a screen's script, pinned by its hash
    (tests/shell_goldens/uitree_mesh.json). Re-baseline as the shell goldens
    are, `MOYBYTE_UPDATE_GOLDENS=1` or `--update-goldens`, once
    `tests/uitree_lua_shots.py OUT SCREEN` shows what moved."""
    import hashlib
    import pixel_goldens
    cart, extra, script = shots.SCREENS[screen]
    (w, h), got_shots, errors, _logs = shots.play(cart, extra, script, size)
    assert errors == []
    update = os.environ.get("MOYBYTE_UPDATE_GOLDENS") or request.config.getoption("--update-goldens", default=False)
    table = {}
    if os.path.isfile(MESH_GOLDENS):
        with open(MESH_GOLDENS) as f:
            table = json.load(f)
    got = {"%s_%s_%s" % (screen, size, name): hashlib.sha256(img).hexdigest() for name, img in got_shots.items()}
    if update:
        table.update(got)
        with open(MESH_GOLDENS, "w") as f:
            json.dump(table, f, indent=2, sort_keys=True)
            f.write("\n")
        return
    moved = [pixel_goldens.check(k, got[k], table.get(k), lambda img=img: [img[y * w * 3:(y + 1) * w * 3] for y in range(h)],
                                 w, h) for k, img in zip(got, got_shots.values())]
    assert not any(moved), "the shots %s moved%s" % ([k for k, m in zip(got, moved) if m], pixel_goldens.message(moved))


def test_a_focus_on_no_node_stops_the_run_at_its_line(tmp_path):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Focus", 'ui.app("Focus", { icon = "calc" })\n'
                          'ui.hook("opened", function() ui.focus("nope") end)\n'
                          'ui.page("p", function() ui.label("x") end)\n')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Focus")
    for _ in range(4):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[N08] main.lua:2:" in err, err


def test_a_focus_on_a_key_two_shown_nodes_have_stops_the_run_at_its_line(tmp_path):
    """The focus runs on the second frame whatever the clock reads: the
    open arms a timer of 0 ms, which its frame fires, and that arms the
    jump's, which a frame's timers pass reaches only on the next. A run's
    time() is the kernel's monotonic clock, which no host test drives."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Twice", 'ui.app("Twice", { icon = "calc" })\n'
                          'ui.action("go", "Go", function() end)\n'
                          'ui.action("jump", "Jump", function() ui.focus("go") end)\n'
                          'ui.action("arm", "Arm", function() ui.after(0, "jump") end)\n'
                          'ui.hook("opened", function() ui.after(0, "arm") end)\n'
                          'ui.page("p", function()\n'
                          '  ui.group("A", function() ui.link("go") end)\n'
                          '  ui.group("B", function() ui.link("go") end)\n'
                          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Twice")
    for _ in range(3):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[N08] main.lua:3:" in err and "two shown nodes are keyed go" in err, err


def test_an_anchor_on_no_node_stops_the_run_at_the_popover(tmp_path):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Anchor", 'ui.app("Anchor", { icon = "calc" })\n'
                           'local s = ui.state { open = true }\n'
                           'ui.page("p", function()\n'
                           '  ui.label("x")\n'
                           '  ui.popover("more", { shown = "open", anchor = "nope" }, function() ui.label("y") end)\n'
                           'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Anchor")
    for _ in range(4):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[N06] main.lua:5:" in err, err


def test_a_foot_that_shares_its_width_and_a_slider_icon_draw(tmp_path):
    """foot look="share" spreads its row's buttons over its width; a
    slider's icon= stands before its label: each moves the pixels."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { v = 3 }\n'
            'ui.action("a", "Add", function() end)\nui.action("b", "Back", function() end)\n'
            'ui.page("p", function()\n'
            '  ui.scroll("body", function() ui.slider("v", { label = "Level", lo = 0, hi = 9%s }) end)\n'
            '  ui.foot({%s}, function() ui.row(function() ui.button("a") ui.button("b") end) end)\n'
            'end)\n')
    shots = {}
    for name, icon, look in (("Plain", "", ""), ("Shared", "", ' look = "share" '), ("Iconed", ', icon = "calc"', "")):
        _cart(carts, name, body % (name, icon, look))
    ws, drv, frame, open_cart = _console(carts)
    for name in ("Plain", "Shared", "Iconed"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()
    assert shots["Shared"] != shots["Plain"] and shots["Iconed"] != shots["Plain"]


def test_a_lua_apps_top_page_names_the_bar_on_its_own_read(tmp_path):
    """The bar names a Lua app's top page through the page title's own read
    (moy_ui_run_page_title), with nothing lent: the pushed page's, then
    the first's again after Back."""
    from runtime import host_app
    from runtime.toolkit import ui_draw
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Named", 'ui.app("Named", { icon = "calc" })\n'
          'ui.action("go", "Go", function() ui.push("more") end, { keys = { "g" } })\n'
          'ui.page("first", function() ui.label("one") end, { title = "First" })\n'
          'ui.page("more", function() ui.label("two") end, { title = "More" })\n')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Named")
    for _ in range(4):
        frame()
    first = ui_draw.page_title(ui_draw.RUN_UI)
    assert first == "First" and ws.bar_layer._title("tool") == first
    drv.type_char(ord("g"))
    frame()
    frame()
    assert ui_draw.page_title(ui_draw.RUN_UI) == "More"
    assert ws.bar_layer._title("tool") == ui_draw.page_title(ui_draw.RUN_UI)
    assert ws.run.player.face.back()
    frame()
    frame()
    assert ui_draw.page_title(ui_draw.RUN_UI) == first
    assert ws.run.player.cart_error is None, ws.run.player.cart_error


def test_a_slider_in_a_narrow_row_keeps_its_label(tmp_path):
    """A slider's row too narrow for its label, its value and its whole
    track: the track gives way, so the label still draws (it drew nothing,
    and the value stood past the row's start)."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { v = 130 }\n'
            'ui.page("p", function()\n'
            '  ui.split({ dir = "row", sizes = { 3, 2 } }, function()\n'
            '    ui.label("one")\n'
            '    ui.slider("v", { label = "%s", lo = 0, hi = 999 })\n'
            '  end)\n'
            'end)\n')
    for name, label in (("Named", "Stars fall at"), ("Bare", "")):
        _cart(carts, name, body % (name, label))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in ("Named", "Bare"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        top = 3 * ws.sys_canvas.w * ws.layout.cy      # the page's, under the bar's title
        shots[name] = bytes(drv.rgb888())[top:]
        ws.spine.exit_to_caller()
    assert shots["Named"] != shots["Bare"]


def test_a_link_shows_its_value_whole_or_not_at_all(tmp_path):
    """A link's value is never cut to an ellipsis. One that fits beside
    the whole label draws; one within a third of the row draws too, and the
    label is cut for it; a longer one that would cut the label, or one too
    wide for the room the label leaves, is left out, and the row draws as
    it does with no value."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'ui.action("open", "Cart info", function() end)\n'
            'ui.page("p", function()\n'
            '  ui.split({ dir = "row", sizes = { 3, 2 } }, function()\n'
            '    ui.label("one")\n'
            '    ui.link("open", { label = "%s", value = "%s" })\n'
            '  end)\n'
            'end)\n')
    names = (("Long", "Cart info", "A title far too long for this"), ("None", "Cart info", ""),
             ("Short", "Cart info", "Ab"), ("Column", "Cart informations", "Abc"),
             ("Crowd", "Cart informations", "Abcdefg"), ("Alone", "Cart informations", ""))
    for name, label, value in names:
        _cart(carts, name, body % (name, label, value))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name, _l, _v in names:
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        top = 3 * ws.sys_canvas.w * ws.layout.cy      # the page's, under the bar's title
        shots[name] = bytes(drv.rgb888())[top:]
        ws.spine.exit_to_caller()
    assert shots["Long"] == shots["None"]
    assert shots["Short"] != shots["None"]
    assert shots["Column"] != shots["Alone"]
    assert shots["Crowd"] == shots["Alone"]


def test_a_split_a_grid_and_a_panel_draw_on_the_c_engine(tmp_path):
    """The placing kinds only the C engine draws: a split's parts, a grid's
    cells and a panel each move the pixels."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'ui.action("a", "Add", function() end)\nui.action("b", "Back", function() end)\n'
            'ui.page("p", function()\n%s\nend)\n')
    pages = {
        "Plain": '  ui.label("one")\n  ui.label("two")',
        "Split": '  ui.split({ dir = "row", sizes = { 1, 1 }, gap = 6, pad = 0 }, function() ui.label("one") ui.label("two") end)',
        "Grid": '  ui.grid({ cols = 2, rows = 1 }, function() ui.button("a") ui.button("b") end)',
        "Panel": '  ui.panel("side", function() ui.label("one") end)\n  ui.label("two")',
    }
    for name, page in pages.items():
        _cart(carts, name, body % (name, page))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in pages:
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()
    assert shots["Split"] != shots["Plain"] and shots["Grid"] != shots["Plain"]


def test_a_status_line_is_an_apps_and_draws_on_the_c_engine(tmp_path):
    """ui.status, a page's status strip, is an app's kind: it lowers and draws."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = 'ui.app("%s", { icon = "calc" })\nui.page("p", function()\n%s\nend)\n'
    pages = {"Bare": '  ui.label("one")', "Strip": '  ui.label("one")\n  ui.status("left · right")'}
    for name, page in pages.items():
        _cart(carts, name, body % (name, page))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in pages:
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()
    assert shots["Strip"] != shots["Bare"]


def test_the_props_only_the_c_engine_draws_lower_and_draw(tmp_path):
    """A button's marked, tone and w, a group's and a row's close, a row's
    gap, pad and mid, a slider's look and a rows' changed: each
    page opens on the C engine and draws."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    head = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { on = true, v = 3, q = "", items = ui.model { key = "id", id = "" } }\n'
            'ui.action("a", "Add", function() end)\nui.action("x", "Close", function() end)\n'
            'ui.action("pick", "Pick", function(row) end, { takes = "row" })\n'
            'ui.hook("opened", function() s.items:set({ { id = "one" }, { id = "two" } }) end)\n'
            'ui.page("p", function()\n%s\nend)\n')
    pages = {
        "Marked": '  ui.button("a", { marked = "on", tone = "danger", w = 60 })',
        "Closer": '  ui.group("G", { close = "x" }, function() ui.label("in") end)',
        "Spaced": '  ui.foot(function() ui.row({ close = "x", gap = 4, pad = 2, mid = true }, function() ui.button("a") end) end)',
        "Steps": '  ui.slider("v", { label = "Level", lo = 0, hi = 9, look = "steps" })',
        "Picked": '  ui.rows("items", { changed = "pick" }, function() ui.label("{.id}") end)',
    }
    for name, page in pages.items():
        _cart(carts, name, head % (name, page))
    ws, drv, frame, open_cart = _console(carts)
    for name in pages:
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        ws.spine.exit_to_caller()


def test_tabs_cards_and_a_rows_group_draw_and_a_filter_is_refused_on_the_c_engine(tmp_path):
    """Tabs over an enum, cards with their card, and a rows' group open on
    the C engine and draw; a rows' filter, which the engine does not draw
    (nor for a Python app), stops the run at its line with E00."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    head = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { tab = ui.enum("a", "b", { init = "a" }), q = "",\n'
            '  items = ui.model { key = "id", id = "", kind = "" } }\n'
            'ui.labels("TABS", { a = "A", b = "B" })\n'
            'ui.action("pick", "Pick", function(row) end, { takes = "row" })\n'
            'ui.hook("opened", function() s.items:set({ { id = "one", kind = "x" }, { id = "two", kind = "y" } }) end)\n'
            'ui.page("p", function()\n%s\nend)\n')
    pages = {
        "Tabbed": '  ui.tabs("tab", { labels = "TABS", offered = { b = "q" } })',
        "Shelf": '  ui.cards("items", { w = 80, h = 60 }, function() ui.card("pick", { label = "{.id}", sub = "{.kind}" }) end)',
        "Grouped": '  ui.rows("items", { group = "{.kind}" }, function() ui.label("{.id}") end)',
        "Found": '  ui.rows("items", { filter = "q" }, function() ui.label("{.id}") end)',
    }
    for name, page in pages.items():
        _cart(carts, name, head % (name, page))
    ws, drv, frame, open_cart = _console(carts)
    for name in ("Tabbed", "Shelf", "Grouped"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        ws.spine.exit_to_caller()
    open_cart(ws, "Found")
    for _ in range(4):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[E00] main.lua:8:" in err and "filter" in err, err


# A page under tabs, by what stands first under them, and where its red bar
# (`BAR`, 20 tall) lies: first there by itself, else under one row of the page.
BAR = 'ui.canvas("bar", { h = 20, draw = function(x, y, w, h) rect(x, y, w, h, 8) end })'
UNDER_TABS = {
    "nothing": "",
    "label": 'ui.label("Words")',
    "info": 'ui.info("Battery", { value = "80%" })',
    "button": 'ui.button("go")',
    "canvas": 'ui.canvas("top", { h = 20, draw = function(x, y, w, h) rect(x, y, w, h, 11) end })',
    "rows": 'ui.rows("one", { cur = "cur" }, function() ui.link("pick", { label = "{.name}" }) end)',
    "a case": 'ui.switch("tab", { a = function() ui.rows("one", { cur = "cur" }, function() '
              'ui.link("pick", { label = "{.name}" }) end) end, b = function() ui.label("B") end })',
}


@pytest.mark.parametrize("size", ["320", "1024"])
def test_what_stands_under_the_tabs_is_a_row_of_the_page(tmp_path, size):
    """The first node under a page's tabs stands on its own row, right under
    them, the next one under it: a list's first row over its second, alone or
    in a switch's case. Only what has no height of its own takes the rest.

    Where tabs hand the rest to whatever comes next, both checks at the end
    fail: the bar by itself fills the page (`tall` has two heights), and the
    bar after any other node lies on it, no lower than alone (`tops`)."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    for i, first in enumerate(UNDER_TABS.values()):
        _cart(carts, "Under %d" % i, """ui.app("Under", { icon = "calc" })
local s = ui.state { tab = ui.enum("a", "b", { init = "a" }), cur = ui.row_of("one"),
  one = ui.model { key = "id", id = "", name = "" } }
ui.labels("TABS", { a = "A", b = "B" })
ui.action("go", "Go", function() end)
ui.action("pick", "Pick", function(row) end, { takes = "row" })
ui.hook("opened", function() s.one:set({ { id = "r", name = "Row" } }) end)
ui.page("p", function()
  ui.tabs("tab", { labels = "TABS" })
  %s
  %s
end)
""" % (first, BAR))
    ws, drv, frame, open_cart = _console(carts, size)
    tops, tall = {}, set()
    for i, name in enumerate(UNDER_TABS):
        open_cart(ws, "Under %d" % i)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        w, h = ws.sys_canvas.w, ws.sys_canvas.h
        rgb, x = bytes(drv.rgb888()), w // 2
        red = [y for y in range(h) if rgb[(y * w + x) * 3:][:3] == b"\xff\x00\x4d"]
        assert red and len(red) == red[-1] - red[0] + 1, (name, red)
        tops[name] = red[0]
        tall.add(len(red))
        ws.spine.exit_to_caller()
    alone = tops.pop("nothing")
    assert len(tall) == 1 and alone < h // 3, (alone, tall)
    assert all(16 <= top - alone <= 28 for top in tops.values()), (alone, tops)


def test_a_lua_ui_app_opens_after_the_mark(tmp_path):
    """An app of the tree on the boards' model: what its first run makes and
    keeps (the run's ui context) is a listed late site (moy_kmem_late.h),
    which stops the process otherwise."""
    import test_frame_alloc
    import uitree_lua_freeze as freeze

    def stage(dest):
        freeze.main(["freeze", str(dest / "stage")])
        shutil.copytree(os.path.join(FIX, "counter.moy"), str(dest / "carts" / "counter.moy"))
    got, _out = test_frame_alloc._run(tmp_path, "ui_app", """
def ui_app(loop):
    ws = loop.ws
    for _ in range(40):
        loop.step()
    ws.open([c for c in ws.carts.all if c["path"].endswith("counter.moy")][0])
    for _ in range(20):
        loop.step()
    print("RESULT " + json.dumps({"screen": ws.screen, "error": ws.cart_error}))
""", stage=stage)
    assert got == {"screen": "desktop", "error": None}


def test_a_canvas_draws_with_the_carts_verbs_inside_the_frame(tmp_path):
    """A canvas's draw runs inside the C engine's frame at the canvas's rect
    and draws with the cart's own verbs; a draw that writes state stops the
    run at its line (S06), as a mistake in a draw does."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    head = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { n = 0, m = 0 }\n'
            'ui.page("p", function()\n%s\nend)\n')
    pages = {
        "Bare": '  ui.label("x")',
        "Pad": '  ui.label("x")\n  ui.canvas("pad", { h = 40, draw = function(x, y, w, h) rect(x, y, w, h, 8) end })',
        "Writes": '  ui.canvas("pad", { h = 40, draw = function(x, y, w, h)\n    s.n = 1\n  end })',
        "Reads": '  ui.canvas("pad", { h = 40, reads = { "m" }, draw = function(x, y, w, h)\n    local v = s.n\n  end })',
    }
    for name, page in pages.items():
        _cart(carts, name, head % (name, page))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in ("Bare", "Pad"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()
    assert shots["Pad"] != shots["Bare"]
    open_cart(ws, "Writes")
    for _ in range(4):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[S06] main.lua:5:" in err, err
    ws.spine.exit_to_caller()
    open_cart(ws, "Reads")
    for _ in range(4):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[R01] main.lua:5:" in err, err
    ws.spine.exit_to_caller()


def test_a_canvas_in_a_rows_body_is_handed_its_row(tmp_path):
    """A canvas in a rows' body draws each row, handed the row it stands in
    after its rect (read-only, as an action's row is)."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    head = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { items = ui.model { key = "id", id = "" } }\n'
            'ui.hook("opened", function() s.items:set({ { id = "one" }, { id = "two" } }) end)\n'
            'ui.page("p", function()\n%s\nend)\n')
    pages = {
        "Nobody": '  ui.rows("items", {}, function() ui.canvas("lead", { h = 12, draw = function(x, y, w, h, row)\n'
                  '    if row.id == "none" then rect(x, y, w, h, 8) end end }) end)',
        "Two": '  ui.rows("items", {}, function() ui.canvas("lead", { h = 12, draw = function(x, y, w, h, row)\n'
               '    if row.id == "two" then rect(x, y, w, h, 8) end end }) end)',
    }
    for name, page in pages.items():
        _cart(carts, name, head % (name, page))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in ("Nobody", "Two"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()
    assert shots["Two"] != shots["Nobody"]


def test_a_rows_list_takes_dir_col_and_refuses_another_word(tmp_path):
    """`ui.rows(model, { dir = "col" })` reaches the engine from Lua: a
    flowing page draws its rows as a list without it (the column from a
    model is a placed column's), and a word but row or col stops the run."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    head = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { items = ui.model { key = "id", id = "" } }\n'
            'ui.hook("opened", function() s.items:set({ { id = "one" }, { id = "two" } }) end)\n'
            'ui.page("p", function()\n  ui.rows("items", %s, function() ui.label("{.id}") end)\nend)\n')
    for name, opts in (("Plain", "{}"), ("Col", '{ dir = "col" }'), ("Diag", '{ dir = "diag" }')):
        _cart(carts, name, head % (name, opts))
    ws, drv, frame, open_cart = _console(carts)
    shots, errors = {}, {}
    for name in ("Plain", "Col", "Diag"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        errors[name] = ws.run.player.cart_error
        _edge, bar, _dy, _cells = ws.layout.bars[0]
        below = (bar[1] + bar[3]) * ws.sys_canvas.w * 3     # (the bar names the app)
        shots[name] = bytes(drv.rgb888())[below:]
        ws.spine.exit_to_caller()
    assert errors["Plain"] is None and errors["Col"] is None, errors
    assert shots["Col"] == shots["Plain"]
    assert errors["Diag"] is not None and "dir" in str(errors["Diag"]), errors["Diag"]


def test_a_canvas_pointer_hands_down_drag_and_up_in_its_own_coordinates(tmp_path):
    """A canvas with pointer= on the C engine: a press on it hands its action
    a read-only event (kind, x, y, source) at the canvas's own coordinates,
    the drag that follows and the release, each traced as Python's are."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Pointer", 'ui.app("Pointer", { icon = "calc" })\n'
          'local s = ui.state { got = "" }\n'
          'ui.action("feel", "Feel", function(ev) s.got = s.got .. ev.kind .. ":" .. ev.source .. " " end,\n'
          '  { takes = "pointer" })\n'
          'ui.page("p", function()\n'
          '  ui.canvas("pad", { h = 120, pointer = "feel", draw = function(x, y, w, h) rect(x, y, w, h, 8) end })\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Pointer")
    for _ in range(4):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    cx, cy = ws.sys_canvas.w // 2, ws.sys_canvas.h // 2
    drv.touch(cx, cy)
    frame()
    drv.touch_drag(cx + 5, cy + 3)
    frame()
    drv.touch_up()
    frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    acts = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["action"]]
    assert acts == ["action feel from pointer down on canvas 'pad'", "action feel from pointer drag on canvas 'pad'",
                    "action feel from pointer up on canvas 'pad'"], lines
    assert any("down:touch drag:touch up:touch" in l for l in lines), lines


def test_a_canvas_scrolled_out_of_its_cell_takes_no_press_there(tmp_path):
    """A canvas its cell scrolls half out takes a press where it shows alone,
    in its own coordinates: over its cell the bar's button takes it."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Cut", 'ui.app("Cut", { icon = "calc" })\n'
          'local s = ui.state { got = "" }\n'
          'ui.action("feel", "Feel", function(ev) s.got = ev.kind .. ev.y end, { takes = "pointer" })\n'
          'ui.action("bar", "Bar", function() s.got = "bar" end)\n'
          'ui.action("foot", "Foot", function() end)\n'
          'ui.action("go", "Go", function() ui.focus("foot") end, { keys = { "g" } })\n'
          'ui.page("p", function()\n'
          '  ui.split({ dir = "col", sizes = { 40, "1*" }, gap = 0, pad = 0 }, function()\n'
          '    ui.button("bar")\n'
          '    ui.group("", function()\n'
          '      ui.canvas("pad", { h = 400, pointer = "feel", draw = function(x, y, w, h) rect(x, y, w, h, 8) end })\n'
          '      ui.button("foot")\n'
          '    end)\n'
          '  end)\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Cut")
    for _ in range(4):
        frame()
    drv.type_char(ord("g"))
    for _ in range(4):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    rgb = bytes(drv.rgb888())
    red = [y for y in range(h) if rgb[(y * w + w // 2) * 3] > 200 and rgb[(y * w + w // 2) * 3 + 2] < 120]

    seq = moy_log.next()

    def tap(y):
        drv.touch(w // 2, y)
        frame()
        drv.touch_up()
        frame()
        frame()
    tap(red[0] + 10)
    tap(red[0] - 20)
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    acts = [" ".join(l.split()[1:3]) for l in lines if l.split()[1:2] == ["action"]]
    assert acts == ["action feel", "action feel", "action bar"], lines
    assert any("down%d" % (400 - (red[-1] - red[0] + 1) + 10) in l for l in lines), lines


def test_while_a_popover_is_open_only_a_canvas_in_it_takes_a_press(tmp_path):
    """A canvas under an open popover takes no press; one inside the
    popover takes its own (docs/app_api_v1.md's canvas), as uitree_c.py's
    point() routes a Python app's."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Modal", 'ui.app("Modal", { icon = "calc" })\n'
          'local s = ui.state { open = true }\n'
          'ui.action("under", "Under", function(ev) end, { takes = "pointer" })\n'
          'ui.action("inner", "Inner", function(ev) end, { takes = "pointer" })\n'
          'ui.page("p", function()\n'
          '  ui.canvas("pad", { h = 160, pointer = "under", draw = function(x, y, w, h) rect(x, y, w, h, 12) end })\n'
          '  ui.popover("pop", { shown = "open", anchor = "pad", w = 120 }, function()\n'
          '    ui.canvas("in", { h = 40, pointer = "inner", draw = function(x, y, w, h) rect(x, y, w, h, 8) end })\n'
          '  end)\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Modal")
    for _ in range(6):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    rgb = bytes(drv.rgb888())
    # colour 8 is red, 12 blue (the PICO-8 palette)
    px = [(x, y, rgb[(y * w + x) * 3], rgb[(y * w + x) * 3 + 2])
          for y in range(0, h, 2) for x in range(0, w, 2)]
    inner = [(x, y) for x, y, r, b in px if r > 200 and b < 120]
    blue = [(x, y) for x, y, r, b in px if b > 200 and r < 120]
    assert inner and blue

    def tap(x, y):
        seq = moy_log.next()
        drv.touch(x, y)
        frame()
        drv.touch_up()
        frame()
        frame()
        lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
        return [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["action"]]

    ix, iy = inner[len(inner) // 2]
    took = tap(ix, iy)
    assert any("action inner from pointer down on canvas 'in'" in l for l in took), took
    ux, uy = blue[len(blue) // 2]
    took = tap(ux, uy)
    assert not any("canvas 'pad'" in l for l in took), took


def test_a_letter_key_and_the_confirm_role_fire_on_the_c_engine(tmp_path):
    """An action's letter key fires it, traced `key 'v'`, and the confirm
    role's key fires its action where nothing on the page is focused, as
    uitree_c.py's keys() fires them for a Python app."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Keys", 'ui.app("Keys", { icon = "calc" })\n'
          'local s = ui.state { n = 0 }\n'
          'ui.action("save", "Save", function() s.n = s.n + 1 end, { keys = { "v" } })\n'
          'ui.action("go", "Go", function() s.n = s.n + 10 end, { keys = { "role:confirm" } })\n'
          'ui.page("p", function() ui.label("{n}") end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Keys")
    for _ in range(4):
        frame()
    drv.type_char(ord("v"))
    frame()
    frame()
    drv.press("a")
    frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    acts = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["action"]]
    assert acts == ["action save from key 'v'", "action go from role confirm"], lines


def test_the_hosts_back_steps_a_lua_apps_pages_through_the_engines_way_back(tmp_path):
    """The engine offers the host's back a way back where the page has one
    (`UIT_F_BACK`: a page under the top one, the back role) and answers a
    taken one at the next frame (`e:backed()`): the pushed page goes, then
    the back role's action runs, once each; with neither the host leaves."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    pages = ('ui.action("go", "Go", function() ui.push("two") end, { keys = { "g" } })\n'
             'ui.page("one", function() ui.label("one") end)\n'
             'ui.page("two", function() ui.label("two") end)\n')
    _cart(carts, "Plain", 'ui.app("Plain", { icon = "calc" })\n' + pages)
    _cart(carts, "Role", 'ui.app("Role", { icon = "calc" })\n'
          'ui.action("off", "Off", function() end, { keys = { "role:back" } })\n' + pages)
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    for name in ("Plain", "Role"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        face = ws.run.player.face
        assert face.has_page() == (name == "Role"), (name, "the back role is a way back")
        drv.type_char(ord("g"))
        frame()
        frame()
        assert face.has_page(), (name, "the page under the pushed one")
        assert face.back(), (name, "the pushed page is the app's to step out of")
        frame()
        frame()
        assert face.has_page() == (name == "Role"), (name, "back on the first page")
        assert face.back() == (name == "Role"), (name, "the back role's action, or the host's")
        frame()
        frame()
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        ws.spine.exit_to_caller()
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 8000) if "[trace] " in r[4]]
    acts = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["action"]]
    assert acts == ["action go from key 'g'", "action go from key 'g'",
                    "action off from role back on 'one'"], lines


def test_a_typed_char_and_a_buttons_arg_reach_their_actions_on_the_c_engine(tmp_path):
    """An action's chars= is handed the character typed, as typed, and a
    button's arg= is handed to its action on a press, as uitree_c.py hands
    them to a Python app."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Chars", 'ui.app("Chars", { icon = "calc" })\n'
          'local s = ui.state { got = "" }\n'
          'ui.action("put", "Put", function(c) s.got = s.got .. c end, { takes = "char", chars = "+7C" })\n'
          'ui.action("key", "Key", function(a) s.got = s.got .. "[" .. tostring(a) .. "]" end, { takes = "arg" })\n'
          'ui.page("p", function()\n'
          '  ui.label("{got}")\n'
          '  ui.button("key", { arg = 5, label = "five" })\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Chars")
    for _ in range(4):
        frame()
    for ch in "7+C":
        drv.type_char(ord(ch))
        frame()
        frame()
    drv.press("a")
    frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    got = [l.split('-> ')[1].split()[0] for l in lines if l.split()[1:3] == ["state", "got"]]
    assert got == ['"7"', '"7+"', '"7+C"', '"7+C[5]"'], lines


def test_a_cancelled_timer_runs_nothing(tmp_path):
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Timers", 'ui.app("Timers", { icon = "calc" })\n'
                           'local s = ui.state { log = "" }\n'
                           'ui.action("tick", "Tick", function() s.log = s.log .. "t" end)\n'
                           'ui.action("boom", "Boom", function() s.log = s.log .. "b" end)\n'
                           'ui.action("late", "Late", function() s.log = s.log .. "l" end)\n'
                           'ui.hook("opened", function()\n'
                           '  ui.after(0, "tick")\n'
                           '  ui.after(0, "boom")\n'
                           '  ui.after(60000, "late")\n'
                           '  ui.cancel("boom")\n'
                           'end)\n'
                           'ui.page("p", function() ui.label("{log}") end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq0 = moy_log.next()
    open_cart(ws, "Timers")
    for _ in range(12):
        frame()
    time.sleep(0.1)                         # 100 ms of the clock is no minute
    for _ in range(3):
        frame()
    assert ws.run.player.cart_error is None
    lines = [r[4] for r in moy_log.read(seq0, 4000) if "[trace]" in str(r[4])]
    ran = [l.split()[3] for l in lines if " action " in l]
    assert "tick" in ran and "boom" not in ran and "late" not in ran, lines
    assert any("cancelled" in l for l in lines), lines


UNITS = ('ui.app("Units", { icon = "calc" })\n'
         'local s = ui.state { mode = ui.enum("list", "code", { init = "list" }), saved = 0, picked = 0 }\n'
         'ui.action("save", "Save", function() s.saved = s.saved + 1 end, { keys = { "v" }, unit = "code" })\n'
         'ui.action("pick", "Pick", function() s.picked = s.picked + 1 end, { keys = { "v" }, unit = "list" })\n'
         'ui.action("code", "Code", function() s.mode = "code" end, { keys = { "c" } })\n'
         'ui.page("p", function()\n'
         '  ui.label("{saved} {picked}")\n'
         '  ui.switch("mode", { list = { function() ui.label("list") end, unit = "list" },\n'
         '                      code = { function() ui.label("code") end, unit = "code" } })\n'
         'end)\n')


def _acts(seq):
    from runtime.host import moy_log
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    return lines, [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["action"]]


def test_a_units_action_answers_its_key_while_its_case_shows(tmp_path):
    """Two units' actions share the key `s`: it reaches the one whose
    switch case shows (uit_live), as a Python app's units do
    (tests/test_uitree_c_run_codes.py)."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Units", UNITS)
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Units")
    for _ in range(4):
        frame()
    for ch in "vcv":
        drv.type_char(ord(ch))
        frame()
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines, acts = _acts(seq)
    assert acts == ["action pick from key 'v'", "action code from key 'c'", "action save from key 'v'"], lines


def test_two_shown_units_on_one_key_stop_the_run_at_the_second(tmp_path):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    main = UNITS.replace("picked = 0 }", "picked = 0, wide = false }").replace(
        '  ui.label("{saved} {picked}")\n',
        '  ui.label("{saved} {picked}")\n  ui.switch("wide", { _ = { function() ui.label("all") end, unit = "code" } })\n')
    _cart(carts, "Units", main)
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Units")
    for _ in range(4):
        frame()
    drv.type_char(ord("v"))
    frame()
    frame()
    err = ws.run.player.cart_error
    assert err and "error[U08] main.lua:4:" in err, err


def test_a_work_steps_once_a_frame_while_due_and_traces_its_run(tmp_path):
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Work", 'ui.app("Work", { icon = "calc" })\n'
                         'local s = ui.state { busy = true, n = 0 }\n'
                         'ui.work("count", function()\n'
                         '  s.n = s.n + 1\n'
                         '  if s.n == 3 then s.busy = false end\n'
                         'end, "busy", { budget = 2 })\n'
                         'ui.page("p", function() ui.label("{n}") end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Work")
    for _ in range(8):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines, _ = _acts(seq)
    work = [" ".join(l.split()[2:]) for l in lines if l.split()[1:2] == ["work"]]
    assert len(work) == 2, lines
    assert work[0] == "count due (busy), budget 2 ms a frame", work
    assert work[1].startswith("count ended: 3 steps over 3 frames, ") and work[1].endswith("; wrote busy, n"), work
    assert not [l for l in lines if l.split()[1:2] == ["state"]], lines


PANES = ('ui.app("Panes", { icon = "calc" })\n'
         'local s = ui.state { side = ui.opt(0), cur = ui.opt(""), n = 0 }\n'
         'ui.action("go", "Go", function() s.n = s.n + 1 end)\n'
         'ui.page("p", function()\n'
         '  ui.panes("row", "ws", { focused = "cur" }, function()\n'
         '    ui.pane("left", { size = "side", start = 100, title = "Left" }, function()\n'
         '      ui.tools("lt", function() ui.button("go") end)\n'
         '      ui.label("left {side}")\n'
         '    end)\n'
         '    ui.pane("right", { grow = true, title = "Right" }, function() ui.label("right {cur} {n}") end)\n'
         '  end)\n'
         'end)\n')


def test_panes_lay_out_a_let_go_holds_the_size_and_a_press_gives_a_pane_the_keys(tmp_path):
    """A page that holds panes is placed (uit_set_placed): the engine lays
    them out and draws their divider, whose let-go writes the held size into
    the pane's size= state; the outermost panes' focused= follows the pane
    the keys reach, the first at the start and the one a press lands in
    after, each write traced as a Python app's (uitree_c.py's _workspace).
    The left pane's tools stand in its header, where its button fires."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Panes", PANES)
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Panes")
    for _ in range(4):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines, _ = _acts(seq)
    assert any(l.split()[1:] == ["state", "cur", "None", "->", "'left'", "(pane", "focus)"] for l in lines), lines
    seq = moy_log.next()
    drv.touch(102, 125)         # the divider's grip, at the left pane's 100 units
    frame()
    for x in (120, 150):
        drv.touch_drag(x, 125)
        frame()
    drv.touch_up()
    frame()
    frame()
    drv.touch(250, 150)
    frame()
    drv.touch_up()
    frame()
    frame()
    drv.press("a")              # Enter: the focused tool, the left pane's Go
    frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines, acts = _acts(seq)
    held = [l for l in lines if l.split()[1:3] == ["state", "side"]]
    assert len(held) == 1 and "None -> 148" in held[0] and "let go" in held[0], lines
    assert any(" ".join(l.split()[1:]) == "state cur 'left' -> 'right' (pane focus)" for l in lines), lines
    assert acts == ["action go from button 'go' on ''"], lines


def test_a_divider_on_a_page_at_rest_goes_with_the_finger_and_its_panes_keep_their_titles(tmp_path):
    """A page at rest draws only what changes of it. A held divider is no rest
    (moy_ui_api_calm): its line is on the glass where the finger is, and its
    lift writes the size. And a header's ground goes over no title that stands."""
    from ws_helpers import build_desktop_ws, make_drv, no_unlock_banner
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    _cart(ws.carts_root, "Rest Panes", 'ui.app("Rest Panes", { icon = "calc" })\n'
          'local s = ui.state { side = ui.opt(0) }\n'
          'ui.page("p", function()\n'
          '  ui.panes("row", "ws", function()\n'
          '    ui.pane("left", { size = "side", start = 100, title = "Left" }, function() ui.label("left") end)\n'
          '    ui.pane("right", { grow = true, title = "Right" }, function() ui.label("right") end)\n'
          '  end)\n'
          'end)\n'
          'function held() return tostring(s.side) end\n')
    ws.carts.rescan()
    drv = make_drv(ws)
    ws.home.launch_named("Rest Panes")
    for _ in range(4):
        drv.frame(1 / 30)
    no_unlock_banner(ws)
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    wide = ws.sys_canvas.w

    def row(at, x0, x1):
        """Where row `at` of the page differs from its pixel at `x0`."""
        glass, k = bytes(drv.rgb888()), 3 * ((y + at) * wide + x)
        return [i for i in range(x0, x1) if glass[k + 3 * i:k + 3 * i + 3] != glass[k + 3 * x0:k + 3 * x0 + 3]]

    def titled():
        return bool(row(16, 2, 98) and row(16, 114, 200))

    for i in range(60):
        drv.frame(1 / 30)
        assert titled(), i
    drv.touch(x + 106, y + h // 2)
    drv.frame(1 / 30)
    for to in range(110, 171, 10):
        drv.touch_drag(x + to, y + h // 2)
        drv.frame(1 / 30)
        drv.frame(1 / 30)
        line = row(h // 2 + 40, 2, w - 2)
        assert titled() and (to < 120 or line and all(abs(i - to) <= 2 for i in line)), (to, line)
    drv.touch_up()
    for _ in range(4):
        drv.frame(1 / 30)
    assert titled() and not row(h // 2 + 40, 2, w - 2)
    lua = ws.run.player.lua
    lua.exec("__R = held()", "ask")
    assert abs(int(lua.get_global("__R")) - 164) <= 2, lua.get_global("__R")


def _keys_run(tmp_path, main):
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Keys", main)
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Keys")
    for _ in range(4):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws, drv, frame, moy_log


def _chord(drv, frame, code, mods=0):
    drv.key_down(code, mods)
    frame()
    drv.key_up(code, mods)
    frame()


def test_ui_key_reads_the_frames_key_event_its_press_and_the_held_modifiers(tmp_path):
    """ui.key() is the frame's key event as a Python app's input carries it
    (key_event): a key that types no byte (F6) and a chord (Ctrl+Shift+Z) with
    their modifiers, pressed once however long they are held; ui.mods() the
    modifiers held now (moycore_run.h's SNAP_KEY_EVENT, SNAP_KEY_PRESS,
    SNAP_MODS)."""
    from runtime.host import moy_input as mi
    main = ('ui.app("Keys", { icon = "calc" })\n'
            'local s = ui.state { seen = "" }\n'
            'ui.page("p", function()\n'
            '  ui.canvas("c", { draw = function() end, h = 20, keys = function()\n'
            '    local code, mods, press = ui.key()\n'
            '    if press then s.seen = s.seen .. string.format("%x:%d:%d ", code, mods, ui.mods()) end\n'
            '  end })\n'
            '  ui.label("{seen}")\n'
            'end)\n')
    ws, drv, frame, moy_log = _keys_run(tmp_path, main)
    seq = moy_log.next()
    drv.key_down(mi.KEY_F1 + 5)
    for _ in range(3):
        frame()
    drv.key_up(mi.KEY_F1 + 5)
    frame()
    _chord(drv, frame, ord("z"), mi.CTRL | mi.SHIFT)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    seen = [" ".join(l.split()[1:]) for l in _acts(seq)[0] if l.split()[1:3] == ["state", "seen"]]
    assert seen == ['state seen "" -> "106:0:0 " (in keys on canvas \'c\')',
                    'state seen "106:0:0 " -> "106:0:0 7a:3:3 " (in keys on canvas \'c\')'], seen


PANE_KEYS = PANES.replace("{ focused = \"cur\" }", "{ focused = \"cur\", grown = \"big\" }").replace(
    "cur = ui.opt(\"\")", "cur = ui.opt(\"\"), big = ui.opt(\"\")")


def test_the_workspace_keys_step_grow_reset_and_move_as_a_python_apps(tmp_path):
    """The workspace's keys on a Lua page's panes, traced as a Python app's
    (uitree_c.py's _pane_keys): F6 and Shift+F6 step the pane the keys reach
    (focused= follows), Ctrl+Alt+Right moves the left pane's divider
    KEY_STEP units and Ctrl+0 puts it back, Ctrl+Shift+Enter grows the pane
    into grown= and Back puts it back."""
    from runtime.host import moy_input as mi
    assert "grown = \"big\"" in PANE_KEYS and "big = ui.opt" in PANE_KEYS
    ws, drv, frame, moy_log = _keys_run(tmp_path, PANE_KEYS)
    seq = moy_log.next()
    _chord(drv, frame, mi.KEY_F1 + 5)
    _chord(drv, frame, mi.KEY_F1 + 5, mi.SHIFT)
    _chord(drv, frame, mi.KEY_RIGHT, mi.CTRL | mi.ALT)
    _chord(drv, frame, ord("0"), mi.CTRL)
    _chord(drv, frame, 13, mi.CTRL | mi.SHIFT)
    drv.escape()
    frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [" ".join(l.split()[1:]) for l in _acts(seq)[0] if l.split()[1:2] == ["state"]]
    want = ["state cur 'left' -> 'right' (pane focus)", "state cur 'right' -> 'left' (pane focus)"]
    assert [l for l in lines if l.startswith("state cur")] == want, lines
    side = [l for l in lines if l.startswith("state side")]
    assert len(side) == 2, lines
    assert side[0].startswith("state side None -> ") and side[0].endswith("(Ctrl+Alt+arrow on 'left')"), side
    moved = int(side[0].split()[4])
    assert moved % 108 == 0, side           # start=100 and KEY_STEP 8, in desk units
    assert side[1] == "state side %d -> None (Ctrl+0)" % moved, side
    big = [l for l in lines if l.startswith("state big")]
    assert big == ["state big None -> 'left' (Ctrl+Shift+Enter)", "state big 'left' -> None (back)"], lines


# -- the checker: one failing case per code ------------------------------------------

APP = 'ui.app("T", { icon = "calc" })\n'
PAGE = '\nui.page("p", function() ui.label("x") end)\n'
GO = 'ui.action("go", "Go", function() end)\n'
REC = 'local s = ui.state { r = ui.record { x = 0 } }\n'

# code: (main.lua, the line the error names, a fire.lua run after the build or None)
CASES = {
    "A01": (APP + GO + 'ui.page("p", function() ui.button(function() end) end)\n', 3, None),
    "A02": (APP + 'local s = ui.state { m = ui.model { key = "id", id = "" }, cur = ui.opt(ui.row_of("m")) }\n'
            'ui.action("del", "Delete", function(a) end, { row = "cur", takes = "arg", off = "hide" })' + PAGE, 3, None),
    "A02 work": (APP + 'local s = ui.state { busy = false }\nui.work("w", function(x) end, "busy")' + PAGE, 3, None),
    "A03": (APP + 'ui.action("go", "Go", function(a, b) end)' + PAGE, 2, None),
    "A07": (APP + 'local s = ui.state { m = ui.model { key = "id", id = "" }, n = ui.model { key = "id", id = "" },'
            ' cur = ui.row_of("m") }\n'
            'ui.action("go", "Go", function(row) end, { row = "cur", off = "grey" })\n'
            'ui.page("p", function()\n  ui.rows("n", function() ui.link("go", { label = "{.id}" }) end)\nend)\n', 5, None),
    "A08": (APP + 'ui.action("go", "", function() end)' + PAGE, 2, None),
    "A09": (APP + 'ui.action(3, "Go", function() end)' + PAGE, 2, None),
    "A10": (APP + 'ui.after(100, "go")\n' + GO + PAGE, 2, None),
    "B01": (APP + 'local s = ui.state { n = 0 }\nui.page("p", function()\n  if s.n > 0 then ui.label("x") end\nend)\n', 4, None),
    "B02": (APP + 'local s = ui.state { n = 0 }\nui.page("p", function()\n  s.n = 1\n  ui.label("x")\nend)\n', 4, None),
    "B03": (APP + 'ui.page("p", function()\n  ui.action("go", "Go", function() end)\nend)\n', 3, None),
    "C01": (APP + 'local s = ui.state { n = 0 }\nui.page("p", function() ui.label("x", { shown = "{n}" }) end)\n', 3, None),
    "C02": (APP + 'local s = ui.state { a = false, b = false, c = false }\n'
            'ui.page("p", function() ui.label("x", { shown = "a && b || c" }) end)\n', 3, None),
    "C01 single": (APP + 'local s = ui.state { a = false, b = false }\n'
                   'ui.page("p", function() ui.label("x", { shown = "a & b" }) end)\n', 3, None),
    "C03": (APP + 'local s = ui.state { a = false, b = false, c = false }\n'
            'ui.page("p", function() ui.label("x", { shown = "a && (b || c)" }) end)\n', 3, None),
    "D01": (APP + 'ui.app("T2", { icon = "calc" })' + PAGE, 2, None),
    "D02": ('ui.app("T", { icon = "calc", size = 3 })' + PAGE, 1, None),
    "D04": (PAGE, "load", None),
    "E00": (APP + 'ui.page("p", function() ui.label("x", { span = 2 }) end)\n', 2, None),
    "E01": (APP + 'local s = ui.state { e = ui.enum("a", "b") }' + PAGE, 2, None),
    "E02": (APP + 'local s = ui.state { e = ui.enum("a", "b", { init = "c" }) }' + PAGE, 2, None),
    "E03": (APP + 'local s = ui.state { e = ui.enum("a", 3, { init = "a" }) }' + PAGE, 2, None),
    "G01": (APP + 'local s = ui.state { n = 0 }\nui.derive("x", { cond = "y" })\nui.derive("y", { cond = "x" })' + PAGE, 4, None),
    "H01": (APP + 'ui.hook("tick", function() end)\nui.page("p", function() ui.button("tick") end)\n', 3, None),
    "H03": (APP + 'ui.hook("tick", function() end, { hint = "Tick" })' + PAGE, 2, None),
    "I02": (APP + 'ui.action("go", "Go", function() end, { icon = "{n}" })' + PAGE, 2, None),
    "K01": (APP + 'ui.action("go", "Go", function() end, { keys = { "role:home" } })' + PAGE, 2, None),
    "N09": ('ui.app("T", { icon = "calc", slots = { "run" } })' + PAGE, 1, None),
    "N09 column": (APP + 'local s = ui.state { items = ui.model { key = "id", id = "" } }\n'
                   'ui.page("p", function() ui.cards("items", { look = "column" }, function()\n'
                   '  ui.card("pick", { label = "{.id}" }) end) end)\n', 3, None),
    "N09 fill": (APP + 'local s = ui.state { items = ui.model { key = "id", id = "" } }\n'
                 'ui.action("pick", "Pick", function(row) end, { takes = "row" })\n'
                 'ui.page("p", function() ui.cards("items", {}, function()\n'
                 '  ui.card("pick", { label = "{.id}", fill = "{.id}" }) end) end)\n', 5, None),
    "K02": (APP + 'ui.action("go", "Go", function() end, { keys = { "v" } })\n'
            'ui.action("stop", "Stop", function() end, { keys = { "v" } })' + PAGE, 3, None),
    "K02 unit": (APP + 'ui.action("go", "Go", function() end, { keys = { "v" }, unit = "code" })\n'
                 'ui.action("stop", "Stop", function() end, { keys = { "v" } })' + PAGE, 3, None),
    "K03": (APP + 'ui.action("go", "Go", function() end, { keys = { "alt+x" } })' + PAGE, 2, None),
    "K03 punct": (APP + 'ui.action("go", "Go", function() end, { keys = { ";" } })' + PAGE, 2, None),
    "K04": (APP + 'ui.action("go", "Go", function() end, { keys = { "q" } })' + PAGE, 2, None),
    "N01": (APP + 'ui.page("p", function() ui.label("x", { nope = 1 }) end)\n', 2, None),
    "N01 scroll": (APP + 'ui.page("p", function() ui.scroll(function() ui.label("x") end) end)\n', 2, None),
    "N01 derive": (APP + 'local s = ui.state { n = 0 }\nui.derive("big", "bool", "n>3")' + PAGE, 3, None),
    "N01 text derive": (APP + 'local s = ui.state { n = 0 }\nui.derive("left", { text = "{n} left" })\n'
                        'ui.derive("big", { cond = "n>3", text = "x" })' + PAGE, 4, None),
    "N02": (APP + GO + 'ui.page("p", function()\n  ui.button("go")\n  ui.button("go")\nend)\n', 5, None),
    "N03": (APP + GO + 'ui.page("p", function()\n  ui.group("g", function()\n    ui.item("go")\n  end)\nend)\n', 5, None),
    "N04": (APP + 'ui.at(0, 0, 10, 10)' + PAGE, 2, None),
    "N06": (APP + 'local s = ui.state { a = false }\nui.page("p", function()\n  ui.label("x")\n'
            '  ui.popover("more", { shown = "a", anchor = "nope" }, function() ui.label("y") end)\nend)\n', 5, None),
    "N07": (APP + 'ui.page("p", function()\n  ui.panes("row", function()\n'
            '    ui.pane("a", { grow = true }, function() ui.label("a") end)\n'
            '    ui.pane("b", { grow = true }, function() ui.label("b") end)\n  end)\nend)\n', 3, None),
    "N01 pane": (APP + 'ui.page("p", function()\n  ui.panes("row", function()\n'
                 '    ui.pane("a", { title = "A" }, function() ui.label("a") end)\n  end)\nend)\n', 4, None),
    "T03 pane": (APP + 'local s = ui.state { side = 0 }\nui.page("p", function()\n  ui.panes("row", function()\n'
                 '    ui.pane("a", { size = "side", start = 100 }, function() ui.label("a") end)\n'
                 '    ui.pane("b", { grow = true }, function() ui.label("b") end)\n  end)\nend)\n', 5, None),
    "N03 panes": (APP + 'local s = ui.state { side = ui.opt(0), cur = ui.opt("") }\nui.page("p", function()\n'
                  '  ui.panes("row", function()\n'
                  '    ui.panes("col", { size = "side", start = 100, focused = "cur" }, function()\n'
                  '      ui.pane("c", { grow = true }, function() ui.label("c") end)\n    end)\n'
                  '    ui.pane("b", { grow = true }, function() ui.label("b") end)\n  end)\nend)\n', 5, None),
    "O01": (APP + 'local s = ui.state { a = false }\nui.action("go", "Go", function() end, { when = "a" })' + PAGE, 3, None),
    "O02": (APP + 'ui.action("go", "Go", function() end, { off = "grey" })' + PAGE, 2, None),
    "O04": (APP + 'local s = ui.state { a = false }\nui.page("p", function() ui.label("x", { when = "a" }) end)\n', 3, None),
    "P01": (APP + 'ui.action("open", "Open", nil, { push = "nope" })' + PAGE, 2, None),
    "P02": (APP + 'ui.action("open", "Open", nil, { push = "p", takes = "row" })' + PAGE, 2, None),
    "P03": (APP + 'ui.action("open", "Open", function() end, { push = "p" })' + PAGE, 2, None),
    "P04": (APP + 'local s = ui.state { n = 0 }' + PAGE + 'ui.page("q", function() ui.label("y") end, { arg = "n" })\n',
            4, None),
    "S01": (APP + 'local s = ui.state { n = 0 }\nlocal x = s.nope' + PAGE, 3, None),
    "S02": (APP + REC + 'ui.action("go", "Go", function()\n  s.r = { x = "a" }\nend)' + PAGE, 4, 'ui._fire("go")\n'),
    "S03": (APP + REC + 'ui.action("go", "Go", function()\n  s.r.x = 1\nend)' + PAGE, 4, 'ui._fire("go")\n'),
    "S04": (APP + REC + 'ui.action("go", "Go", function()\n  local v = s.r.nope\nend)' + PAGE, 4, 'ui._fire("go")\n'),
    "S05": (APP + REC + 'ui.action("go", "Go", function()\n  s.r = 5\nend)' + PAGE, 4, 'ui._fire("go")\n'),
    "S06": (APP + 'local s = ui.state { n = 0 }\ns.n = 1' + PAGE, 3, None),
    "P05": (APP + 'ui.action("go", "Go", function()\n  ui.pop()\nend)' + PAGE, 3, 'ui._fire("go")\n'),
    "S07": (APP + 'local s = ui.state { m = ui.model { name = "" } }' + PAGE, 2, None),
    "S09": (APP + 'local s = ui.state { n = 0 }\nui.derive("big", { cond = "n!=0" })\n'
            'ui.action("go", "Go", function()\n  s.big = true\nend)' + PAGE, 5, 'ui._fire("go")\n'),
    "S11": (APP + 'local s = ui.state { r = ui.row_of(3) }' + PAGE, 2, None),
    "S13": (APP + 'local s = ui.state { x = print }' + PAGE, 2, None),
    "T01": (APP + 'local s = ui.state { n = 0 }\nui.page("p", function() ui.label("{n|nope}") end)\n', 3, None),
    "T02": (APP + 'ui.page("p", function() ui.label("{@nope}") end)\n', 2, None),
    "T03": (APP + 'local s = ui.state { n = 0 }\nui.page("p", function() ui.label("{n.x}") end)\n', 3, None),
    "T03 signal": (APP + 'local s = ui.state { t = "" }\nui.page("p", function() ui.info("Signal", { signal = "{t}" }) end)\n', 3, None),
    "N01 labels": (APP + GO + 'ui.page("p", function()\n'
                   '  ui.dialog("D", { buttons = { "go" }, labels = { "A", "B" } }, function() end)\nend)\n', 4, None),
    "N01 signal": (APP + 'ui.page("p", function() ui.info("Signal", { signal = "3 bars" }) end)\n', 2, None),
    "N01 edit word": (APP + 'local s = ui.state { t = "" }\nui.page("p", function() ui.field("t", { edit = "always" }) end)\n', 3, None),
    "N01 keys word": (APP + 'local s = ui.state { t = "" }\nui.page("p", function() ui.field("t", { keys = "qwerty" }) end)\n', 3, None),
    "N01 case body": (APP + 'local s = ui.state { e = ui.enum("a", "b", { init = "a" }) }\nui.page("p", function()\n'
                      '  ui.switch("e", { a = 3, _ = function() end })\nend)\n', 4, None),
    "N01 unit case": (APP + 'local s = ui.state { e = ui.enum("a", "b", { init = "a" }) }\nui.page("p", function()\n'
                      '  ui.switch("e", { a = { function() end, unit = 3 }, _ = function() end })\nend)\n', 4, None),
    "N01 gap word": (APP + 'ui.page("p", function() ui.split({ dir = "row", sizes = { 1, 1 }, gap = "s" }, function() end) end)\n', 2, None),
    "T04": (APP + 'local s = ui.state { e = ui.enum("a", "b", { init = "a" }) }\nui.labels("L", { a = "A" })\n'
            'ui.page("p", function() ui.label("{e|map L}") end)\n', 4, None),
    "T05": (APP + 'ui.page("p", function() ui.label("{.x}") end)\n', 2, None),
    "U02": (APP + 'local s = ui.state { go = 0 }\n' + GO + PAGE, 3, None),
    "W01": (APP + 'local s = ui.state { t = "" }\nui.action("go", "Go", function(row) end, { takes = "row" })\n'
            'ui.page("p", function() ui.field("t", { on = "go" }) end)\n', 4, None),
    "W02": (APP + 'local s = ui.state { busy = false }\nui.work("w", function() end, "busy", { budget = 99 })' + PAGE,
            3, None),
    # what only the source read sees
    "Q01": (APP + 'ui.action("go", "Go", function()\n  undefined_thing()\nend)' + PAGE, 3, None),
    "S13 source": (APP + 'local s = ui.state { a = nil, n = 0 }' + PAGE, 2, None),
    "P01 source": (APP + 'ui.action("go", "Go", function()\n  ui.push("nope")\nend)' + PAGE, 3, None),
    "A01 source": (APP + 'ui.action("go", "Go", function()\n  ui.post("nope")\nend)' + PAGE, 3, None),
    "A02 source": (APP + 'ui.hook("h", function() end)\nui.action("go", "Go", function()\n  ui.post("h", 3)\nend)'
                   + PAGE, 4, None),
    "S09 source": (APP + 'local s = ui.state { n = 0 }\nui.derive("big", { cond = "n!=0" })\n'
                   'ui.action("go", "Go", function()\n  s.big = true\nend)' + PAGE, 5, None),
    "S03 source": (APP + REC + 'ui.action("go", "Go", function()\n  s.r.x = 1\nend)' + PAGE, 4, None),
    "S04 source": (APP + REC + 'ui.action("go", "Go", function()\n  local v = s.r.nope\nend)' + PAGE, 4, None),
}

# The codes a Lua app cannot reach: X01 is the back end's own assertion that a
# frame found its run, and S12 a ui.doc's, which the layer has not (known.json's
# "verb missing: L2 doc").
NOT_RAISABLE = {"X01", "S12"}
# what only a frame raises, cased on the console above
RUN_CASES = {"N08", "N10", "R01"}       # and U08, which the back end raises (uitree_engine.lua)


def test_every_code_the_layer_raises_has_a_case():
    import re
    with open(checker.LAYER) as fh:
        raised = set(re.findall(r'fail\("([A-Z][0-9]{2})"', fh.read()))
    with open(checker.__file__) as fh:
        raised |= set(re.findall(r'_err\("([A-Z][0-9]{2})"', fh.read()))
    raised |= ENGINE_CODES | RULE_CODES
    cased = {c.split()[0] for c in CASES}
    assert raised - NOT_RAISABLE - RUN_CASES - cased == set()
    assert cased - raised == set()


# what the engine's template and condition compiler raises (native/moy_uitree/moy_uitree_lang.c)
# as a page lowers, at the line of the call that holds the source; its message is the engine's,
# which says what it found and the fix, and names no expected
ENGINE_CODES = set()
for _f in ("moy_uitree_lang.c", "moy_uitree.c"):
    with open(os.path.join(ROOT, "native", "moy_uitree", _f)) as _fh:
        ENGINE_CODES |= set(__import__("re").findall(r'uit_check_fail\(e, "([A-Z][0-9]{2})"', _fh.read()))
# and the run rules a store answers (uit_check_run), whose refusal is its words and its fix
with open(os.path.join(ROOT, "native", "moy_uitree", "moy_uitree_check.c")) as _fh:
    _run = _fh.read()
    ENGINE_CODES |= set(__import__("re").findall(r'say4\(out, n, "([A-Z][0-9]{2})"', _run[_run.index("uit_check_run("):]))
# and the declaration and build rules and the prop check the layer marshals into
# (native/moy_uitree/moy_uitree_check.c), raised at the call that declares
with open(os.path.join(ROOT, "native", "moy_uitree", "moy_uitree_check.c")) as _fh:
    RULE_CODES = set(__import__("re").findall(r'"([A-Z][0-9]{2})"', _fh.read())) - {"X01"}


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_checker_reports_each_code_at_its_line(case, tmp_path):
    main, line, fire = CASES[case]
    code = case.split()[0]
    extra = {"fire.lua": fire} if fire else None
    d = _cart(str(tmp_path), "case", main, extra)
    errors = [e for e in checker.check(d, after=["fire.lua"] if fire else ()) if e.startswith("error[")]
    where = "load" if line == "load" else "main.lua:%d" % line
    want = "error[%s] %s:" % (code, where)
    assert any(e.startswith(want) for e in errors), "%s not in %r" % (want, errors)
    for e in errors:
        assert "; fix: " in e and ("(expected " in e or e[6:9] in ENGINE_CODES), e


@pytest.mark.parametrize("cart", ["counter", "mesh_thread", "mesh_radio"])
def test_the_fixtures_check_clean(cart, tmp_path):
    d = os.path.join(str(tmp_path), cart + ".moy")
    shutil.copytree(shots.fixture(cart), d)
    for f in ("mesh.lua", "data.lua"):
        src = os.path.join(shots.MESH, f) if f == "mesh.lua" else os.path.join(shots.fixture("mesh_thread"), f)
        if not os.path.exists(os.path.join(d, f)):
            shutil.copy(src, d)
    assert checker.check(d) == []


def test_a_carousel_steps_and_plays_its_centre_card_on_the_c_engine(tmp_path):
    """A Lua app's `ui.cards(look="carousel")` lowers and draws on the C
    engine, right glides it a card (cur= follows) and the confirm role plays
    the centre card, as for a Python app (tests/test_uitree_carousel.py)."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Row", 'ui.app("Row", { icon = "calc" })\n'
          'local s = ui.state { items = ui.model { key = "id", id = "", kind = "" }, at = ui.row_of("items") }\n'
          'ui.action("pick", "Pick", function(row) end, { takes = "row" })\n'
          'ui.hook("opened", function() s.items:set({ { id = "one", kind = "x" }, { id = "two", kind = "y" },\n'
          '  { id = "three", kind = "z" } }) end)\n'
          'ui.page("p", function()\n'
          '  ui.cards("items", { look = "carousel", cur = "at", w = 32 }, function()\n'
          '    ui.card("pick", { label = "{.id}", sub = "{.kind}", icon = "star" }) end)\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Row")
    for _ in range(6):
        frame()
    drv.press("right")
    for _ in range(30):
        frame()
    drv.press("a")
    frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    assert any("'one' -> 'two'" in l and "(carousel)" in l for l in lines), lines
    acts = [l for l in lines if l.split()[1:3] == ["action", "pick"]]
    assert len(acts) == 1 and "'two/pick'" in acts[0], lines


def test_a_cells_clear_colour_draws_the_checker_on_the_c_engine(tmp_path):
    """ui.cells' clear= from Lua: colour 0's cell is transparency's grey
    checker (chrome.FIXED's dark and light) under a white stroke, where
    without it the cell is black."""
    from runtime import host_app
    import chrome
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { c = 3 }\n'
            'ui.page("p", function()\n'
            '  ui.cells("c", { first = 0, count = 16, cols = 4, side = 24%s })\n'
            'end)\n')
    for name, clear in (("Plain", ""), ("Clear", ", clear = 0")):
        _cart(carts, name, body % (name, clear))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in ("Plain", "Clear"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()

    def count(buf, rgb):
        r, g, b = (rgb >> 16) & 0xf8, (rgb >> 8) & 0xfc, rgb & 0xf8
        return sum(1 for i in range(0, len(buf), 3)
                   if buf[i] & 0xf8 == r and buf[i + 1] & 0xfc == g and buf[i + 2] & 0xf8 == b)

    dark, light = chrome.FIXED[0] & 0xffffff, chrome.FIXED[1] & 0xffffff
    for rgb in (dark, light):
        assert count(shots["Clear"], rgb) > count(shots["Plain"], rgb), hex(rgb)


def test_a_text_views_gutter_numbers_its_lines_on_the_c_engine(tmp_path):
    """ui.text_view's gutter= from Lua: the lines' numbers stand before
    them, which shifts the text right; without it the text starts at the
    view's edge."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'local s = ui.state { t = "x = 1\\ny = 2\\nz = 3" }\n'
            'ui.page("p", function()\n'
            '  ui.text_view("t", { syntax = "python"%s })\n'
            'end)\n')
    for name, gutter in (("Plain", ""), ("Numbered", ", gutter = true")):
        _cart(carts, name, body % (name, gutter))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in ("Plain", "Numbered"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())
        ws.spine.exit_to_caller()
    assert shots["Plain"] != shots["Numbered"]


def test_a_lists_changed_runs_on_a_users_move_only_on_the_c_engine(tmp_path):
    """A list's changed= runs where the user moves its cursor from one of
    its rows to another, never where focus arrives on it from the button
    above, as it does for a Python app."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Moves", 'ui.app("Moves", { icon = "calc" })\n'
          'local s = ui.state { items = ui.model { key = "id", id = "" }, cur = ui.row_of("items") }\n'
          'ui.hook("opened", function() s.items:set({ { id = "a" }, { id = "b" }, { id = "c" } }) end)\n'
          'ui.action("top", "Top", function() end)\n'
          'ui.action("go", "Go", function(row) end, { takes = "row" })\n'
          'ui.action("moved", "Moved", function(row) end, { takes = "row" })\n'
          'ui.page("p", function()\n'
          '  ui.button("top")\n'
          '  ui.rows("items", { cur = "cur", changed = "moved" }, function() ui.link("go", { label = "{.id}" }) end)\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Moves")
    for _ in range(4):
        frame()
    for k in ("down", "down", "up"):
        drv.press(k)
        frame()
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    seen = [" ".join(l.split()[1:]) for l in lines if l.split()[1:3] in (["action", "moved"], ["state", "cur"])]
    assert seen == ["state cur '' -> 'a' (focus)",
                    "state cur 'a' -> 'b' (focus)", "action moved from rows 'items' cur moved",
                    "state cur 'b' -> 'a' (focus)", "action moved from rows 'items' cur moved"], lines


def test_a_canvas_in_a_table_is_handed_the_press_on_its_row(tmp_path):
    """A table's canvas child with pointer= is handed a press with the row it
    lands on (ev.row), in that row's coordinates, as a Python app's is."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Taps", 'ui.app("Taps", { icon = "calc" })\n'
          'local s = ui.state { items = ui.model { key = "id", id = "" }, cur = ui.row_of("items"), got = "" }\n'
          'ui.hook("opened", function() s.items:set({ { id = "a" }, { id = "b" }, { id = "c" } }) end)\n'
          'ui.hook("press", function(ev) s.got = s.got .. ev.kind .. ":" .. ev.row.id .. "@" .. ev.y .. "," end,'
          ' { takes = "pointer" })\n'
          'ui.page("p", function()\n'
          '  ui.table("items", { cur = "cur", row = 30 }, function()\n'
          '    ui.canvas("cell", { pointer = "press", draw = function(x, y, w, h, row) end })\n'
          '  end)\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Taps")
    for _ in range(4):
        frame()
    for y in (50, 80):
        drv.click(40, y)
        frame()
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    got = [l.split("-> ", 1)[1].split('"')[1] for l in lines if l.split()[1:3] == ["state", "got"]][-1]
    taps = [t.split(":")[1] for t in got.split(",") if t.startswith("down")]
    (r1, y1), (r2, y2) = [t.split("@") for t in taps]
    assert (y1, ord(r2) - ord(r1)) == (y2, 1), (got, lines)


def test_a_split_among_a_pages_rows_takes_its_cells_height_on_the_c_engine(tmp_path):
    """A split between a flowing page's rows stands where they flow, as tall
    as its tallest cell: the button after it is under the split's three
    rows (the first tap down the page that fires it is past them), as on a
    Python app's page."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Flow", 'ui.app("Flow", { icon = "calc" })\n'
          'local s = ui.state { n = 0 }\n'
          'ui.action("after", "After", function() s.n = s.n + 1 end)\n'
          'ui.page("p", function()\n'
          '  ui.label("Before")\n'
          '  ui.split({ dir = "row", sizes = { 1, 1 } }, function()\n'
          '    ui.group("", function() ui.label("L1") ui.label("L2") ui.label("L3") end)\n'
          '    ui.group("", function() ui.label("R1") end)\n'
          '  end)\n'
          '  ui.button("after")\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Flow")
    for _ in range(4):
        frame()
    hit = None
    for y in range(30, 230, 6):
        drv.click(160, y)
        frame()
        frame()
        lines = [r[4] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
        if any("action  after" in l or "action after" in l for l in lines):
            hit = y
            break
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert hit is not None and hit > 28 + 4 * 18, hit


def test_a_size_text_label_draws_as_measured_and_an_icon_alone_draws_on_the_c_engine(tmp_path):
    """From Lua: a size="text" label in a row draws the same pixels as with
    face="ui", the face it is measured in (it drew as a plain row once and
    cut its text), and a dim label with an icon and no words draws its icon."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'ui.page("p", function()\n'
            '  ui.row(function()\n'
            '    ui.label("Sound effects for the long level", { size = "text"%s })\n'
            '    ui.label("12 notes", { tone = "dim" })\n'
            '  end)\n'
            '  ui.row(function() ui.label("", { tone = "dim"%s }) end)\n'
            'end)\n')
    cases = {"Plain": ("", ""), "Face": (', face = "ui"', ""), "Icon": ("", ', icon = "music"')}
    for name, (face, icon) in cases.items():
        _cart(carts, name, body % (name, face, icon))
    ws, drv, frame, open_cart = _console(carts)
    shots = {}
    for name in cases:
        open_cart(ws, name)
        for _ in range(4):
            frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())[20 * 320 * 3:]   # below the bar, which carries the title
        ws.spine.exit_to_caller()
    assert shots["Plain"] == shots["Face"]
    assert shots["Icon"] != shots["Plain"]


def test_a_grids_spacing_is_an_int_and_a_word_stops_the_run_at_its_line(tmp_path):
    """A grid's and a split's gap= and pad= are ints at 1x, which the engine
    scales: from Lua an int draws, a spacing word stops the run at its line
    with N01."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    body = ('ui.app("%s", { icon = "calc" })\n'
            'ui.action("a", "Add", function() end)\nui.action("b", "Back", function() end)\n'
            'ui.page("p", function()\n'
            '  ui.grid({ cols = 2, rows = 1, gap = %s }, function() ui.button("a") ui.button("b") end)\n'
            'end)\n')
    for name, gap in (("Word", '"s"'), ("Int", "4")):
        _cart(carts, name, body % (name, gap))
    ws, drv, frame, open_cart = _console(carts)
    got = {}
    for name in ("Word", "Int"):
        open_cart(ws, name)
        for _ in range(4):
            frame()
        got[name] = ws.run.player.cart_error
        ws.spine.exit_to_caller()
    assert got["Int"] is None, got["Int"]
    assert got["Word"] and "error[N01] main.lua:5:" in got["Word"], got["Word"]


def test_a_page_pushed_over_itself_with_another_row_gives_the_first_its_row_back(tmp_path):
    """A page that takes a row (arg=) keeps the row it was pushed with: pushed
    over itself with another row, its Back shows the first row again, the
    page under writing its arg back as it shows."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Rows", '''ui.app("Rows", { icon = "list" })
S = ui.state { items = ui.model { key = "id", id = "", name = "" }, sel = ui.row_of("items") }
ui.hook("opened", function() S.items:set({ { id = "a", name = "Apples" }, { id = "b", name = "Bread" } }) end)
ui.action("open", "Open", function(row) ui.push("details", row) end, { takes = "row" })
ui.action("other", "Other", function() ui.push("details", "b") end, { keys = { "o" } })
ui.page("shelf", function()
  ui.rows("items", function() ui.link("open", { label = "{.name}" }) end)
end, { title = "Shelf" })
ui.page("details", function()
  ui.label("{sel.name}")
  ui.button("other")
end, { title = "Details", arg = "sel" })
''')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Rows")
    for _ in range(4):
        frame()
    pl = ws.run.player

    def sel():
        assert pl.lua.exec("__R = S.sel and S.sel.id or ''", "test") is None
        return pl.lua.get_global("__R")
    drv.press("a")                      # the first row, Apples
    frame()
    frame()
    assert sel() == "a"
    drv.type_char(ord("o"))             # the same page over it, on Bread
    frame()
    frame()
    assert sel() == "b"
    assert pl.face.back()
    frame()
    frame()
    assert sel() == "a", "the page under shows the row it was pushed with"
    assert pl.face.back()
    frame()
    frame()
    assert pl.cart_error is None, pl.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 8000) if "[trace] " in r[4]]
    pages = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["page"]]
    assert pages == ["page push page 2, opened from 'a/open'", "page push page 3, opened from 'other'",
                     "page back page 2, focus back to 'other'", "page back page 1, focus back to 'a/open'"], lines
    ws.spine.exit_to_caller()


def test_a_pages_shown_runs_at_its_push_and_at_the_back_onto_it(tmp_path):
    """A page's shown= runs when the page becomes the top page, by a push
    or by Back, after Back has written its arg= back and before the frame
    that draws it; not at the open, which is the opened hook's."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Rows", '''ui.app("Rows", { icon = "list" })
S = ui.state { items = ui.model { key = "id", id = "", name = "" }, sel = ui.row_of("items") }
seen = {}
ui.hook("opened", function() S.items:set({ { id = "a", name = "Apples" }, { id = "b", name = "Bread" } }) end)
ui.hook("shelf_shown", function() seen[#seen + 1] = "shelf" end)
ui.hook("details_shown", function() seen[#seen + 1] = S.sel.id end)
ui.action("open", "Open", function(row) ui.push("details", row) end, { takes = "row" })
ui.action("other", "Other", function() ui.push("details", "b") end, { keys = { "o" } })
ui.page("shelf", function()
  ui.rows("items", function() ui.link("open", { label = "{.name}" }) end)
end, { title = "Shelf", shown = "shelf_shown" })
ui.page("details", function()
  ui.label("{sel.name}")
  ui.button("other")
end, { title = "Details", arg = "sel", shown = "details_shown" })
''')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Rows")
    for _ in range(4):
        frame()
    pl = ws.run.player

    def seen():
        assert pl.lua.exec("__R = table.concat(seen, ' ')", "test") is None
        return pl.lua.get_global("__R")
    assert seen() == ""
    drv.press("a")
    frame()
    frame()
    drv.type_char(ord("o"))
    frame()
    frame()
    assert seen() == "a b"
    assert pl.face.back()
    frame()
    frame()
    assert seen() == "a b a", "Back onto the page runs its shown= on the row it was pushed with"
    assert pl.face.back()
    frame()
    frame()
    assert seen() == "a b a shelf"
    assert pl.cart_error is None, pl.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 8000) if "[trace] " in r[4]]
    shown = [" ".join(l.split()[1:]) for l in lines if "the page shown" in l]
    assert shown == ["action details_shown from the page shown"] * 3 + ["action shelf_shown from the page shown"], lines
    ws.spine.exit_to_caller()


def test_a_pages_shown_names_an_action_that_takes_nothing(tmp_path):
    """shown= is checked where the pages are: a name no action has is A01."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Shown", '''ui.app("Shown", { icon = "list" })
ui.page("home", function() ui.label("Hi") end, { title = "Home", shown = "nothing_here" })
''')
    ws, drv, frame, open_cart = _console(carts)
    open_cart(ws, "Shown")
    for _ in range(3):
        frame()
    err = ws.run.player.cart_error
    assert err and "error[A01]" in err and "nothing_here" in err, err
    ws.spine.exit_to_caller()


PICS = ('ui.app("Pics", { icon = "calc" })\n'
        'local s = ui.state { art = ui.model { key = "id", id = "", pic = ui.IMAGE }, cover = ui.IMAGE }\n'
        'ui.action("open", "Open", function(row) end, { takes = "row" })\n'
        'ui.hook("opened", function()\n'
        '  ui.pictures.put("dots", { w = 4, h = 2, pixels = string.rep(string.char(8), 8) })\n'
        '  ui.pictures.put("drawn", { render = function(w, h)\n'
        '    local l = make_layer(w, h)\n'
        '    l:rect(0, 0, w, h, 11)\n'
        '    return l\n'
        '  end })\n'
        '  s.art:set({ { id = "a", pic = ui.image.own("dots") }, { id = "b", pic = ui.image.own("drawn") },\n'
        '              { id = "c", pic = ui.image.store("drawings/cat") }, { id = "d" } })\n'
        '  s.cover = ui.image.own("dots")\n'
        'end)\n'
        'ui.page("p", function()\n'
        '  ui.picture("cover", { side = 40 })\n'
        '  ui.cards("art", { w = 60, h = 48 }, function() ui.card("open", { label = "{.id}", image = ".pic" }) end)\n'
        'end)\n')


def test_a_lua_apps_pictures_are_the_c_bodys_one_a_frame_and_drawn_into_its_cards(tmp_path):
    """A Lua app's cards and picture show image values through the C picture
    body: its own indexed drawing and a picture it draws into a layer when
    the body asks, each decoded on a frame of its own before the frame paints
    and drawn in its tile; a store drawing with no files granted fails, traced
    once, and its card keeps its icon."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Pics", PICS)
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Pics")
    for _ in range(8):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines, _ = _acts(seq)
    pics = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["image"]]
    decoded = [p for p in pics if " decoded, " in p]
    assert {p.split()[1] for p in decoded} == {"own:dots", "own:drawn"}, pics
    assert any(p.startswith("image store:drawings/cat") and p.endswith("failed: no file drawings/cat")
               for p in pics), pics
    shot = bytes(drv.rgb888())
    from device import device_canvas
    seen = {shot[i:i + 3] for i in range(0, len(shot), 3)}
    for c in (8, 11):           # MOY64's red and green: the drawing's and the layer's
        assert device_canvas.MOY64_RGB[3 * c:3 * c + 3] in seen, c


def test_a_lua_app_reads_a_store_drawing_through_the_files_it_holds(tmp_path):
    """image.store reads the console's store through the files the app
    holds, its folder's kind alone (files:pictures holds drawings): the
    drawing decodes, letterboxed in its card, where the same page with no
    files granted failed (the test above)."""
    import json as _json
    from runtime import host_app, moy_carts
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    d = _cart(carts, "Pics", PICS)
    man_path = os.path.join(d, "manifest.json")
    with open(man_path) as fh:
        man = _json.load(fh)
    man["moybyte"]["permissions"] = ["files:pictures"]
    with open(man_path, "w") as fh:
        _json.dump(man, fh)
    moy_carts.save_file("drawings", "cat", moy_carts.encode_moyimg(32, 16, bytes([12]) * (32 * 16)), carts)
    ws, drv, frame, open_cart = _console(carts)
    from runtime import app_perms
    (cart,) = [c for c in ws.carts.all if c.get("title") == "Pics"]
    ws.consent.record(app_perms.app_id(cart), ["files:pictures"])      # the player said yes
    seq = moy_log.next()
    open_cart(ws, "Pics")
    for _ in range(8):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines, _ = _acts(seq)
    pics = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["image"]]
    assert any(p.startswith("image store:drawings/cat ") and " decoded, " in p for p in pics), pics


def test_a_run_drops_a_letter_the_console_keeps_and_the_cart_runs(tmp_path):
    """K04 is the checker's: an app made before the rule, its action on N,
    still runs, the letter dropped and the console's meaning standing."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Old", 'ui.app("Old", { icon = "calc" })\n'
          'local s = ui.state { n = 0 }\n'
          'ui.action("new", "New", function() s.n = s.n + 1 end, { keys = { "n", "j" } })\n'
          'ui.page("p", function() ui.label("{n}") end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Old")
    for _ in range(4):
        frame()
    for ch in "nj":
        drv.type_char(ord(ch))
        frame()
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    acts = [" ".join(l.split()[1:]) for l in lines if l.split()[1:2] == ["action"]]
    assert acts == ["action new from key 'j'"], lines


def test_a_document_types_draws_and_takes_its_verbs_on_the_c_engine(tmp_path):
    """ui.doc and ui.text_editor from Lua: a handler's verbs change the
    document and read it back, lines and columns from 1, each change a
    write in the trace; typed keys go into it with no app code, a write
    the trace shows too; its rows are drawn and its fields fill a
    template; an assignment to it is S03."""
    from runtime import host_app
    from runtime.host import moy_log
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    _cart(carts, "Docs", 'ui.app("Docs", { icon = "calc" })\n'
          'local s = ui.state { ed = ui.doc("one\\ntwo", "lua"), got = "" }\n'
          'ui.hook("opened", function()\n'
          '  s.ed:go(2, 4)\n'
          '  s.ed:insert("!")\n'
          '  local n = 0\n'
          '  for _ in pairs(s.ed:defs()) do n = n + 1 end\n'
          '  s.got = (s.ed.text:gsub("\\n", "/")) .. "|" .. s.ed.line .. ":" .. s.ed.col .. "|" .. tostring(s.ed.can_undo) .. "|" .. n\n'
          '  s.ed:undo()\n'
          '  s.got = s.got .. "|" .. (s.ed.text:gsub("\\n", "/"))\n'
          '  if not pcall(function() s.ed = 1 end) then s.got = s.got .. "|S03" end\n'
          'end)\n'
          'ui.page("p", function()\n'
          '  ui.text_editor("ed", { look = "ring" })\n'
          '  ui.status("L{ed.line}:{ed.col} {ed.lines}l")\n'
          'end)\n')
    ws, drv, frame, open_cart = _console(carts)
    seq = moy_log.next()
    open_cart(ws, "Docs")
    for _ in range(4):
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    got = [l.split("-> ", 1)[1].split("   (")[0] for l in lines if l.split()[1:3] == ["state", "got"]]
    assert got[-1] == '"one/two!|2:5|true|0|one/two|S03"', lines
    assert any(l.split()[1:3] == ["state", "ed"] and "insert('!')" in l for l in lines), lines
    before = bytes(drv.rgb888())
    seq = moy_log.next()
    for ch in "ab":
        drv.type_char(ord(ch))
        frame()
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert bytes(drv.rgb888()) != before
    lines = [r[4].split("[trace] ", 1)[1] for r in moy_log.read(seq, 4000) if "[trace] " in r[4]]
    assert len([l for l in lines if "(typed in text_editor 'ed')" in l]) == 2, lines


def test_a_handler_reads_where_the_app_is(tmp_path):
    """`ui.sys` in a handler answers from the app's opening on, in a desk's
    window and on a whole screen."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws
    words = ("desk", "handheld", "wide", "tall")
    said = " .. ".join("tostring(ui.sys.%s) .. \" \"" % w for w in words)
    main = ('ui.app("Where", { icon = "calc" })\ns = ui.state({ at_open = "", now = "" })\n'
            'ui.hook("opened", function() s.at_open = %s; ui.after(1, "look") end)\n'
            'ui.hook("look", function() s.now = %s end)\n'
            'ui.page("p", function() ui.label("here") end)\n') % (said, said)
    for where, on_desk in (("whole", False), ("desk", True)):
        (tmp_path / where).mkdir()
        carts = str(tmp_path / where / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        _cart(carts, "Where", main)
        ws = (build_desktop_ws(tmp_path / where, sys_size=(1280, 800), panel_diagonal_in=10.1) if on_desk
              else host_app.build_workstation(carts, sys_size=(320, 240)))
        assert ws.home.launch_named("Where")
        drv = host_app.ConsoleDriver(ws)
        for _ in range(8):
            drv.frame(1 / 30.0)
            time.sleep(0.002)
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        run = ws.run.player.lua
        run.exec("SAID = s.at_open .. '|' .. s.now; _, _, W, H = content_rect()")
        w, h = run.get_global("W"), run.get_global("H")
        want = "".join("%s " % str(v).lower() for v in (on_desk, not on_desk, w * 3 > h * 4, w * 3 <= h * 4))
        assert run.get_global("SAID") == want + "|" + want, where
