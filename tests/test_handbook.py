"""The Handbook (runtime/apps/handbook_app.py, #128 and #356): its pages are
built from their sources (runtime/host/handbook_source.py), every snippet
and every chapter's game runs through the cart runtime, and the Editor opens it on the
page for the tab in front -- over the Editor on a handheld, Back coming back
to it, and docked beside the panes on the desk."""

import json
import re
import sys
from pathlib import Path

import pytest

from runtime import host_app, host_canvas
from runtime import handbook_book as hb
from runtime import handbook_source
from ws_helpers import build_ws_with_cart, hb_world, no_unlock_banner

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import handbook_build  # noqa: E402

DT = 1 / 30
BOOK = hb.Book()


def _steps():
    for pid in BOOK.ids:
        for i, st in enumerate(BOOK.body(pid)["s"]):
            yield pid, i, st


# (The Event World's game needs a world: test_the_event_world_page_names_what_a_world_cart_has runs it.)
CODE = [(pid, i, st) for pid, i, st in _steps() if st.get("c") and pid != "cheat.world"]
CARTS = [(pid, i, st) for pid, i, st in CODE if st.get("cart")]


# -- the pages ------------------------------------------------------------------

def test_every_verb_of_the_api_doc_has_a_page_and_the_parts_their_pages():
    api = (ROOT / "docs" / "api_reference.md").read_text()
    said = {p["title"] for p in handbook_source.pages(
        (ROOT / "docs" / "handbook" / "verbs.md").read_text(), "verbs")}
    names = [v["name"] for v in handbook_source.verbs(api) if not v["world"] or v["name"] in said]
    assert BOOK.pages("verbs") == ["v." + n for n in names]
    for name in ("cls", "spr", "btn", "sfx", "pmem", "_update", "world.kind", "spawn"):
        assert name in names
    assert [BOOK.title(p) for p in BOOK.pages("first")] == [
        "Draw a hero", "Build a room", "Make it move", "Coins and a sound", "Win the game"]
    assert [BOOK.title(p) for p in BOOK.pages("tricks")] == [
        "Walls that stop you", "Jump and fall", "Boxes that touch", "Hearts and safe time", "Sparks",
        "Juice", "Music and sounds", "Title screen and game over", "A world bigger than the screen",
        "Remember the best score"]
    assert [BOOK.title(p) for p in BOOK.pages("start")] == [
        "Hello!", "Find your way", "The home", "The desk", "Play a game", "The apps",
        "Paint and My Art", "Music", "Editor Junior", "The Editor", "Blocks", "Get Carts",
        "Settings", "Wi-Fi", "Updates", "Shortcuts"]


def test_every_page_is_on_a_tab_of_the_rail_and_it_opens_on_start_here():
    """Every page belongs to one of Learn, Do, or Look up, and the book opens on Home."""
    import handbook_app as H
    assert H.PARTS == ("home", "learn", "do", "lookup")
    on_rail = [p for shelf in ("learn", "do", "lookup") for p in BOOK.shelf(shelf)]
    assert sorted(on_rail) == sorted(BOOK.ids) and len(on_rail) == len(BOOK.ids)
    assert H.PARTS[0] == "home" and H.s.part in H.PARTS
    for shelf in ("learn", "do", "lookup"):
        assert BOOK.shelf(shelf), shelf


# The names a page marks as the console's (`*Name*`, handbook_source.names):
# each is text the console shows -- a string in runtime/ (a block's label
# with its slots filled in, a menu row without its key), a page of this
# book, or a key of the console's key table.
def _seed_titles(kind=None):
    """The titles of the carts a console is seeded with (no fixture, no
    `"seed": false`), of one `kind` or all."""
    import json
    out = []
    for f in sorted((ROOT / "system_carts").glob("*.moy/manifest.json")):
        m = json.loads(f.read_text())
        mb = m.get("moybyte", {})
        if not mb.get("fixture") and mb.get("seed", True) is not False and kind in (None, mb.get("type")):
            out.append(m["title"])
    return out


def _console_words():
    import ast
    lits, pats = set(), []
    for f in (ROOT / "runtime").rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 80:
                v = node.value.split("\t")[0].strip().lower()     # "Open...\tO": its key after a tab
                lits.add(v)
                parts = re.split(r"\{[^}]*\}", v)
                if len(parts) > 1 and parts[0].strip() and len("".join(parts).strip()) > 3:
                    lits.add(parts[0].strip())          # "play sound {n}" is "play sound"
                    pats.append(re.compile(".+".join(re.escape(x) for x in parts)))
    lits.update(BOOK.title(p).lower() for p in BOOK.ids)    # the book's own pages
    lits.update(t.lower() for t in _seed_titles())          # the carts every console has
    import shortcuts
    for _verb, keys in shortcuts.ROWS:
        for k in keys.values():
            lits.update(w.strip().lower() for w in re.split(r"[,;:()]| and | with | in |\+", k))
    return lits, pats


@pytest.mark.parametrize("fname", ("start.md", "first_game.md", "tricks.md", "cheats.md"))
def test_every_name_a_page_gives_is_one_the_console_shows(fname):
    text = (ROOT / "docs" / "handbook" / fname).read_text(encoding="utf-8")
    lits, pats = _console_words()
    shown = handbook_source.names(text)
    if fname == "start.md":
        assert len(shown) > 50
    missing = [n for n in shown if n.lower() not in lits
               and not any(p.fullmatch(n.lower()) for p in pats)]
    assert missing == []
    assert "*" not in "".join(st["p"] for p in BOOK.pages("start") for st in BOOK.body(p)["s"])


def test_the_apps_page_names_every_app_the_console_carries():
    """A new app with no line on The apps page fails here."""
    import app_decls
    words = " ".join(st["p"] for st in BOOK.body("apps")["s"])
    titles = [a["title"] for a in app_decls.APPS] + _seed_titles("app")
    assert [t for t in titles if t not in words] == []


def test_the_desks_icons_and_the_homes_tabs_are_the_pages_words():
    import home_grid
    words = " ".join(st["p"] for p in ("home", "desk") for st in BOOK.body(p)["s"])
    for _k, label in home_grid.HOME_TABS:
        assert label in words
    assert "Play" in words and "Make" in words


def test_a_verb_page_leads_with_its_example_and_says_what_the_doc_says():
    st = BOOK.body("v.circ")["s"][0]
    assert st["h"] == "circ(cx, cy, r, c)"
    assert st["c"].startswith("cls(1)") and st["pic"] == 1
    assert st["p"].startswith("filled circle\n\n")         # the doc's words, then the example's
    assert BOOK.verb("mset") == "v.mget" and BOOK.verb("list_files") == "v.list_files"
    assert BOOK.verb("prefs") == "v.prefs.get" and BOOK.verb("x") is None


def test_an_example_naming_no_verb_of_the_doc_fails_the_build():
    with pytest.raises(SystemExit, match="no row for"):
        handbook_source.verb_pages("## Drawing\n\n| call | does |\n|---|---|\n| `cls(c=0)` | clear |\n",
                                  "## clss\n```python\ncls(1)\n```\n")


def test_the_editor_tabs_have_their_pages():
    assert [BOOK.for_tab(t) for t in ("paint", "map", "code", "music", "cards", "blocks")] == [
        "hero", "room", "move", "sound", "play", "blocks"]


def test_the_frozen_module_is_the_book():
    data = handbook_source.build()
    ns = {}
    exec(handbook_build.render_module(data), ns)
    book = hb.Book(type("M", (), {k: ns[k] for k in ("INDEX", "BOOK", "WBITS", "SHEET", "MAP")}))
    assert book.ids == BOOK.ids and book.body("v.spr") == BOOK.body("v.spr")


def test_the_first_game_keeps_its_state_in_actors_and_never_says_global():
    """The starter's pattern (moy_carts.NEW_TEMPLATE, owner 2026-12-16): the
    game's things are actors its _init makes, so no chapter's code writes a
    module-level name. Once the hero walks, every chapter's game spawns it
    and draws through draw_scene, not a spr call per thing."""
    import ast
    for pid in BOOK.pages("first"):
        for st in BOOK.body(pid)["s"]:
            code = st.get("c", "")
            if not code:
                continue
            tree = ast.parse(code)
            assert not [n for n in ast.walk(tree) if isinstance(n, (ast.Global, ast.ClassDef))], pid
            top = [n for n in tree.body if not isinstance(n, ast.FunctionDef)
                   and not (isinstance(n, ast.Expr) and ast.unparse(n).startswith("world.kind("))]
            assert not top, (pid, "a name at the top of the code")
            if pid in ("move", "sound", "play"):
                assert "spawn(" in code and "draw_scene()" in code, pid
                assert "spr(" not in code, pid


# The names a recipe may keep at the top and change with `global`: each
# belongs to the whole game, not to one thing (owner, 2026-12-16). A thing's
# own numbers are fields of its actor (hero.vy, hero.hearts, hero.safe).
WHOLE_GAME = {"shake", "combo", "screen", "score", "best"}


def test_a_recipe_says_global_only_for_the_whole_games_names_and_says_why():
    import ast
    for pid in BOOK.pages("tricks"):
        steps = BOOK.body(pid)["s"]
        named = set()
        for st in steps:
            if st.get("c"):
                for n in ast.walk(ast.parse(st["c"])):
                    if isinstance(n, ast.Global):
                        named.update(n.names)
        assert named <= WHOLE_GAME, (pid, named - WHOLE_GAME)
        if named:
            words = " ".join(st.get("p", "") for st in steps)
            told = re.findall(r"belongs? to the whole game, not to one actor, so "
                              r"(?:it's a name|they're names) at the top: global ([\w, ]+) lets", words)
            assert len(told) == 1, (pid, "one sentence says what global is")
            assert set(re.split(r",\s*", told[0].strip())) == named, (pid, told)


# -- every snippet runs ------------------------------------------------------------

@pytest.mark.parametrize("pid,i,st", CODE, ids=["%s.%d" % (p, i) for p, i, _s in CODE])
def test_every_snippet_runs_and_draws_its_picture(pid, i, st):
    cv = host_canvas.make_canvas(320, 240)
    lay = hb.run(cv, st["c"], st.get("f", 1), BOOK)
    px = host_canvas.indices_of(lay)
    assert len(px) == hb.STAGE_W * hb.STAGE_H
    if st.get("pic") and pid != "v.cls":
        assert len(set(px)) > 1, "%s draws one colour" % pid


def test_a_stage_prints_in_the_carts_font_whatever_font_the_shell_installed(tmp_path):
    """A console built installs its theme's face as the print font; a stage
    run after it still prints in petme128, as a cart's code does (the
    cart-text boundary), so its picture holds only MOY64 colours."""
    cv = host_canvas.make_canvas(320, 240)
    st = [st for st in BOOK.body("sound")["s"] if st.get("c")][-1]
    assert "print(" in st["c"]
    build_ws_with_cart(tmp_path, st["c"], title="Shell", type="game", **hb_world(st["c"]))
    px = host_canvas.indices_of(hb.run(cv, st["c"], st["f"], BOOK))    # strict: a stray colour raises
    assert len(set(px)) > 2


def test_a_picture_is_the_same_every_time():
    cv = host_canvas.make_canvas(320, 240)
    st = [st for st in BOOK.body("particles")["s"] if st.get("c")][0]
    a = host_canvas.indices_of(hb.run(cv, st["c"], st["f"], BOOK))
    b = host_canvas.indices_of(hb.run(cv, st["c"], st["f"], BOOK))
    assert a == b


@pytest.mark.parametrize("pid,i,st", CARTS, ids=["%s.%d" % (p, i) for p, i, _s in CARTS])
def test_every_chapters_game_plays_as_a_cart(tmp_path, pid, i, st):
    ws = build_ws_with_cart(tmp_path, st["c"], title="Chapter", type="game", **hb_world(st["c"]))
    for _ in range(10):
        ws.frame(DT)
    assert ws.cart_error is None, ws.cart_error


def test_word_at_reads_the_name_under_the_caret():
    line = "    spr(1, x, y) + prefs.get('a')"
    assert hb.word_at(line, 5) == "spr" and hb.word_at(line, 4) == "spr"
    assert hb.word_at(line, 22) == "prefs.get" and hb.word_at(line, 0) == ""


# -- the Editor opens it -------------------------------------------------------------

def _editor(tmp_path, desk=False):
    if desk:
        ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                        panel_diagonal_in=7.0, font_scale=1, windowed=True)
        ws.home.open_desk()
    else:
        ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    ws.open_in_editor(ws.carts.new())
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    if desk:
        ws.editor_desk.switch("code")
    else:
        ws.editor_app.open_zone_tab("code")
    for _ in range(3):
        drv.frame(DT)
    return ws, drv


def _caret_on(ws, word):
    ed = ws.editor
    r = next(k for k, ln in enumerate(ed.lines) if re.search(r"\b%s\(" % word, ln))
    ed.row, ed.col = r, ed.lines[r].index(word + "(") + 1
    ws.mark_dirty()                                    # as a key that moves it does


def _tap(drv, code):
    drv.key_down(code, 0)
    drv.frame(DT)
    drv.key_up(code, 0)
    drv.frame(DT)


def test_f1_on_a_handheld_opens_the_verb_under_the_caret_and_back_returns(tmp_path):
    import handbook_app as H
    ws, drv = _editor(tmp_path)
    _caret_on(ws, "circ")
    _tap(drv, 0x101)                                   # F1
    assert ws.screen == "handbook" and H.s.title == "circ" and len(ws.app("handbook").engine.pages) == 2
    ws.input_policy.back()
    drv.frame(DT)
    assert ws.screen == "menu" and ws.editor_app.tab == "code"


def test_help_on_a_tab_opens_its_chapter(tmp_path):
    import handbook_app as H
    ws, drv = _editor(tmp_path)
    ws.editor_app.open_zone_tab("paint")
    drv.frame(DT)
    ws.editor_app.open_zone_tab("help")
    drv.frame(DT)
    assert ws.screen == "handbook" and H.s.title == "Draw a hero"


def test_the_system_menu_over_a_handhelds_editor_opens_it_on_the_tab(tmp_path):
    """A handheld's bar has no room for a "?": the system menu's HANDBOOK
    row is the Editor's Help there."""
    import handbook_app as H
    ws, drv = _editor(tmp_path)
    ws.editor_app.open_zone_tab("map")
    drv.frame(DT)
    row = next(r for r in ws.menu_ui._sysmenu_items() if r[1] == "HANDBOOK")
    row[2]()
    drv.frame(DT)
    assert ws.screen == "handbook" and H.s.title == "Build a room"


@pytest.mark.parametrize("gen", (True, False))
@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_page_taken_and_stepped_draws_as_a_whole_repaint(tmp_path, bufs, gen):
    """The rail giving way to a page (a push), its steps and Back, on a
    console presenting one, two or three buffers in turn (the T-Deck two):
    every presented frame is a whole repaint's bytes, the book's shift
    frames on. The frame after the push plans its rows over the rail's
    region and the next over the page's, whose rows the buffer two back
    lacks outside the rail's (moy_ui_api_lag). With the page's gen off (a
    placed page's), the words' view is a shift frame's region by itself,
    and the third step's code shown again draws where it stood."""
    from test_shift_apps import Pair, clock, audit  # noqa: F401 -- the pair's clock
    import handbook_app as H
    p = Pair(tmp_path, "handbook", bufs)
    for ws in (p.a, p.b):
        ws.app("handbook").engine._gen_on = gen
    p.both("type_char", 0x65)                          # E steps from Home to Learn
    p.frame()
    for _ in range(3):
        p.frame()
    assert H.s.part == "learn"
    # Pick "Build a room" from Learn's rail.
    for _ in range(len(H.s.pages)):
        if p.a.app("handbook").engine._focus_key() == "room/pick":
            break
        p.keys("down", 1)
    p.keys("a", 1)
    for _ in range(3):
        p.frame()
    assert H.s.title == "Build a room"
    for _ in range(3):
        p.both("type_char", 0x65)                      # E jumps to the next step in the scrolling chapter
        for _ in range(3):
            p.frame()
    assert H.s.has_code and H.s.step_i == 3
    p.keys("b", 1)
    for _ in range(3):
        p.frame()


def test_on_the_desk_it_docks_beside_the_panes_and_follows_the_caret(tmp_path):
    import handbook_app as H
    from runtime import editor_desk
    ws, drv = _editor(tmp_path, desk=True)
    d = ws.editor_desk
    area = d._area()
    _caret_on(ws, "circ")
    _tap(drv, 0x101)                                   # F1: the desk's chord
    for _ in range(3):
        drv.frame(DT)
    assert d.book == "v.circ" and ws.wm.docked("handbook") and H.s.title == "circ"
    win = ws.wm.windows["handbook"]
    u = d._unit()
    assert win.w == editor_desk.BOOK_W * u
    assert d._area()[2] == area[2] - editor_desk.BOOK_W * u - editor_desk.P.GUTTER * u
    assert ws.wm.input_kind() == "menu"                # the keys stay with the code
    book = ws.app("handbook").engine
    assert book.band is False and book.band_rect() is None, "docked, it shows no hints band"
    _caret_on(ws, "print")
    for _ in range(2):
        drv.frame(DT)
    assert d.book == "v.print" and H.s.title == "print"
    ws.editor_app.help()                               # its page again: it closes
    for _ in range(2):
        drv.frame(DT)
    assert d.book is None and "handbook" not in ws.wm.windows and d._area() == area
    assert book.band is True                           # its own window keeps one


# -- copying from a step's code --------------------------------------------------------

def _book(tmp_path, pid, variant=None, theme=None, code=True):
    import handbook_app as H
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    if variant is not None:
        ws.look.set_theme(theme or ws.look.theme_name, persist=False, variant=variant)
    ws.home.open_desk()
    no_unlock_banner(ws)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("handbook")
    ws.spine.open_app(app)
    for _ in range(3):
        drv.frame(DT)
    app.show(pid, deep=False)
    for _ in range(3):
        drv.frame(DT)
    assert H.s.has_code or not code
    return ws, drv, app


def _next_step(ws, drv, app):
    import handbook_app as H
    app.engine.run_action(app.engine.actions["next"], (), "host")
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert H.s.has_code


def _code_xy(ws, app, line, col, key=None):
    """The glass point over column `col` of the code's line `line`, as its
    view drew last."""
    import handbook_app as H
    ck = key or H._cname(H.s.step_i)
    v = app.engine.view(ck) or app.engine.view("code")
    rect, top, cell, lh, x0 = tuple(v[:4]), v[4], v[5], v[6], v[7]
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    return cx + x0 + col * cell + cell // 2, cy + rect[1] + (line - top) * lh + lh // 2


def _clip(ws):
    return ws.app_context("probe", ("clipboard",)).clipboard.text()


def _marked(ws):
    """The lines of the Handbook's rail under its search field a row's fill covers, a colour other
    than the rail's ground in one run across most of the rail: the row it
    marks (a separator is one line, a focus bar a few pixels wide): the lines
    of a dozen or more in a row."""
    cv = ws.glass_canvas
    cx, cy, _cw, ch = ws.wm.windows["handbook"].content_rect()
    ground = cv._buf[2 * ((cy + ch - 4) * cv.w + cx + 100):][:2]
    fx, fy, fw, fh = ws.app("handbook").engine._ui.box("query")     # under the search field
    lines = []
    for y in range(fy + fh + 2, ch - 8):
        row = bytes(cv._buf[2 * ((cy + y) * cv.w + cx):2 * ((cy + y) * cv.w + cx + 190)])
        run, best, last = 0, 0, None
        for i in range(0, len(row), 2):
            px = row[i:i + 2]
            run = run + 1 if px == last else 1
            last = px
            if px != ground:
                best = max(best, run)
        if best >= 120:
            lines.append(y)
    block, out = [], []
    for y in lines + [None]:
        if block and (y is None or y != block[-1] + 1):
            if len(block) >= 12:
                out += block
            block = []
        if y is not None:
            block.append(y)
    return out


def test_the_rail_marks_the_page_on_show(tmp_path):
    """The page the console shows (a deep link, the docked pane following
    the caret) is the one its rail marks, wherever the keys' focus is."""
    ws, drv, app = _book(tmp_path, "v.line")
    line = _marked(ws)
    app.show("v.cls", deep=False)
    for _ in range(3):
        drv.frame(DT)
    cls = _marked(ws)
    assert line and cls, "the rail marks no row"
    assert max(cls) < min(line), "cls sits above line in the rail: its mark did not move up"


def test_on_the_desk_every_verb_of_the_rail_opens_its_page_once_the_wheel_brings_it_in(tmp_path):
    """The Verbs rail holds 76 rows, more than the stops a frame records:
    each takes a stop once it shows, so a click opens every one -- `scene`
    and every verb after it too."""
    import handbook_app as H
    from runtime import ui_draw
    ws, drv, app = _book(tmp_path, "v._init")
    e = app.engine
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    ids = [r.id for r in H.s.pages]
    assert len(ids) > 70 and "v.scene" in ids[:-10], ids

    def rail():
        stops = []
        while True:
            got = ui_draw._C.api_stop_box(e._ui.ctx, len(stops))
            if got is None:
                break
            stops.append(tuple(got))
        x0 = e._ui.box("query")[0]
        return min((b for b in stops if b[4] & 1 and b[0] <= x0 < b[0] + b[2]),
                   key=lambda b: b[2] * b[3])

    def shows(b, v):
        return b is not None and v[1] <= b[1] and b[1] + b[3] <= v[1] + v[3]
    for pid in ids:
        for _ in range(80):
            v, b = rail(), e._ui.box("%s/pick" % pid)
            if shows(b, v):
                break
            drv.hover(cx + v[0] + v[2] // 2, cy + v[1] + v[3] // 2)
            drv.wheel(0, 1)
            for _ in range(12):
                drv.frame(DT)
        assert shows(b, v), (pid, b, v)
        drv.click(cx + b[0] + b[2] // 2, cy + b[1] + b[3] // 2)
        for _ in range(3):
            drv.frame(DT)
        assert H.s.pid == pid, (pid, H.s.pid)


def test_copy_puts_a_steps_code_on_the_clipboard_whole(tmp_path):
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "aabb", code=False)
    _next_step(ws, drv, app)                           # past the title card, to the code
    app.engine.run_action(app.engine.actions["copy_code"], (), "host")
    drv.frame(DT)
    assert _clip(ws) == app.engine.s._v[H._cname(H.s.step_i)].text() and H.s.copied
    app.engine.run_action(app.engine.actions["next"], (), "host")
    drv.frame(DT)
    assert not H.s.copied


def test_a_mouse_drag_selects_in_the_code_and_ctrl_c_copies_it(tmp_path):
    import handbook_app as H
    import moy_input as mi
    ws, drv, app = _book(tmp_path, "v.circ")
    assert app.engine.s._v["code"].lines[1].startswith("circ(")
    x, y = _code_xy(ws, app, 1, 0)
    x2, y2 = _code_xy(ws, app, 1, 4)
    drv.hover(x, y)
    drv.frame(DT)
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_drag(x2, y2)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert app.engine.s._v["code"].selected_text() == "circ"
    drv.key_down(ord("c"), mi.CTRL)
    drv.frame(DT)
    drv.key_up(ord("c"), mi.CTRL)
    drv.frame(DT)
    assert _clip(ws) == "circ"


def test_a_right_click_on_the_code_takes_the_word_and_offers_copy(tmp_path):
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "v.circ")
    x, y = _code_xy(ws, app, 1, 1)
    drv.secondary(x, y, True)
    drv.frame(DT)
    drv.secondary(x, y, False)
    drv.frame(DT)
    assert H.s.menu and app.engine.s._v["code"].selected_text() == "circ"
    app.engine.run_action(app.engine.actions["copy"], (), "host")
    drv.frame(DT)
    assert _clip(ws) == "circ" and not H.s.menu


def test_a_finger_drag_on_the_code_scrolls_it_and_selects_nothing(tmp_path):
    ws, drv, app = _book(tmp_path, "particles", code=False)
    _next_step(ws, drv, app)                           # past the title card, to the code
    x, y = _code_xy(ws, app, 2, 0)
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_drag(x, y - 40)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert not app.engine.s._v["code"].has_selection()


# -- the code's well -----------------------------------------------------------------

def _hex(h):
    return tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))


def _lum(h):
    c = [v / 255 for v in _hex(h)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a, b):
    a, b = _lum(a), _lum(b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _565(h):
    r, g, b = _hex(h)
    return (r >> 3) << 11 | (g >> 2) << 5 | b >> 3


def _themes():
    import json
    for f in sorted((ROOT / "native" / "moy_ui" / "themes").glob("*.json")):
        yield f.stem, json.loads(f.read_text(encoding="utf-8"))["colors"]


@pytest.mark.parametrize("name,colors", list(_themes()), ids=[n for n, _c in _themes()])
def test_a_light_themes_well_sets_the_code_off_its_ground_and_every_ink_reads_on_it(name, colors):
    """A light theme's snippet lies on its `sunk` well (the ring look where the
    ground is the rows' surface): a step off the white, and every syntax
    ink at least 4.5:1 on it."""
    light = colors.get("light", colors)
    well, ground = light["sunk"], light["surface"]
    assert _ratio(well, ground) >= 1.15, "%s: the well is %s on %s" % (name, well, ground)
    for k, v in light.items():
        if k.startswith("code_") or k == "ink":
            assert _ratio(v, well) >= 4.5, "%s: %s %s on the well %s" % (name, k, v, well)


@pytest.mark.parametrize("variant,theme,token", [("light", None, "sunk"), ("light", "contrast", "sunk"),
                                                 ("dark", None, "surface")])
def test_the_codes_rows_lie_on_the_well_in_light_and_on_the_surface_in_dark(tmp_path, variant, theme,
                                                                           token):
    """The desk window's snippet, white on white before (#378): a light
    theme draws its rows on the sunk well, a dark one as it always did."""
    import json
    ws, drv, app = _book(tmp_path, "v.circ", variant=variant, theme=theme)
    colors = json.loads((ROOT / "native" / "moy_ui" / "themes" / ("%s.json" % (theme or "moy")))
                        .read_text(encoding="utf-8"))["colors"][variant]
    v = app.engine.view("code")
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    x, y = cx + v[0] + v[2] - 12, cy + v[1] + v[3] - 6       # under the last line, clear of the text
    cv = ws.glass_canvas
    o = 2 * (y * cv.w + x)
    got = cv._buf[o] << 8 | cv._buf[o + 1]
    assert got == _565(colors[token]), "%04x, not %s's %s" % (got, variant, colors[token])


# -- search -------------------------------------------------------------------------

def test_the_books_search_finds_pages_by_their_words_titles_first():
    """A search reads every page's title, headings, words and code, case
    blind: the pages whose title holds the words come first."""
    found = BOOK.find("Flags", 40)
    assert found and "room" in found, found              # Build a room's words name the flags
    circ = BOOK.find("CIRC", 40)
    assert circ[:2] == ["v.circ", "v.circb"] or circ[0] == "v.circ", circ
    assert BOOK.find("  ", 40) == [] and BOOK.find("zzqqxx", 40) == []


def test_on_a_handheld_the_keys_search_the_book_open_a_page_and_back_returns_to_what_it_found(tmp_path):
    """The T-Deck's keys: up from the rail's first row to the search field,
    its edit opened, the words typed; the rail lists the pages that hold them
    across the parts, a row taken opens its page, and Back comes back to the
    list it found."""
    import handbook_app as H
    from test_shift_apps import Pair, clock  # noqa: F401 -- the pair's clock
    p = Pair(tmp_path, "handbook", 2)
    ws = p.a
    p.both("type_char", ord("/"))                      # / focuses the search field
    p.frame()
    for _ in range(2):
        p.frame()
    assert ws.app("handbook").engine._focus_key() == "query", ws.app("handbook").engine._focus_key()
    p.keys("a", 1)                                     # the field's edit opens
    for ch in "solid":
        p.both("type_char", ord(ch))
        p.frame()
    for _ in range(2):
        p.frame()                                      # the field's last letter reaches its state
    assert H.s.query == "solid"
    ids = [r.id for r in H.s.pages]
    assert "room" in ids and all(BOOK.has(i) for i in ids)
    assert {BOOK.kind(i) for i in ids} >= {"first", "verbs"}, ids    # across the parts
    assert all(r.group in ("Learn", "Do", "Look up") and r.sub for r in H.s.pages)
    p.both("key_down", 13, 0)                          # Enter: the edit ends, the words stay
    p.frame()
    p.both("key_up", 13, 0)
    p.frame()
    for _ in range(len(ids) + 1):
        if ws.app("handbook").engine._focus_key() == "room/pick":
            break
        p.keys("down", 1)
    p.keys("a", 1)
    for _ in range(3):
        p.frame()
    assert H.s.title == "Build a room"
    p.keys("b", 1)
    for _ in range(3):
        p.frame()
    assert H.s.query == "solid" and [r.id for r in H.s.pages] == ids
    p.both("type_char", 0x65)                          # E steps to Learn tab: the search goes
    for _ in range(3):
        p.frame()
    assert H.s.part == "learn" and H.s.query == "" and H.s.pages[0].id == BOOK.shelf("learn")[0]


def test_on_the_desk_a_tap_on_the_field_and_a_click_on_a_row_find_and_open_a_page(tmp_path):
    """Touch and the mouse on the desk: the field tapped and typed into,
    a found row clicked opens its page beside the rail, the rail keeping
    what the search found."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "hello", code=False)
    e = app.engine
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    x, y, w, h = e._ui.box("query")
    drv.click(cx + x + w // 2, cy + y + h // 2)
    drv.frame(DT)
    drv.frame(DT)
    for ch in "wifi":
        drv.type_char(ord(ch))
        drv.frame(DT)
    drv.frame(DT)                                      # the field's last letter reaches its state
    assert H.s.query == "wifi"
    ids = [r.id for r in H.s.pages]
    assert ids[0] == "wifi", ids
    i = ids.index("updates") if "updates" in ids else 1
    rx, ry, rw, rh = e._ui.box("%s/pick" % ids[i])
    drv.click(cx + rx + rw // 2, cy + ry + rh // 2)
    drv.frame(DT)
    drv.frame(DT)
    assert H.s.pid == ids[i] and [r.id for r in H.s.pages] == ids


# -- links ----------------------------------------------------------------------------

def test_a_link_in_a_pages_words_is_marked_and_names_its_page_and_one_to_no_page_fails():
    """`[words](#id)` in a page's words: the words between the prose view's
    link marks, the step's "l" naming the page; Start here's pages link
    where they name each other, and a link to no page fails the build."""
    got = handbook_source.pages("## A\n<!-- id=a -->\n### S\nSee [the desk](#desk) and [*Settings*](#settings).\n",
                                "start.md")
    st = got[0]["steps"][0]
    assert st["p"] == "See \x01the desk\x02 and \x01Settings\x02." and st["l"] == ["desk", "settings"]
    linked = [(pid, i) for pid in BOOK.pages("start") for i, s in enumerate(BOOK.body(pid)["s"]) if s.get("l")]
    assert len(linked) >= 10, linked
    for pid, i in linked:
        assert all(BOOK.has(to) for to in BOOK.body(pid)["s"][i]["l"])
    with pytest.raises(SystemExit, match="links to 'nowhere'"):
        src = ROOT / "docs" / "handbook" / "start.md"
        real = handbook_source._read

        def fake(*parts):
            text = real(*parts)
            return text + "\n## Z\n<!-- id=zz -->\n### S\n[x](#nowhere)\n" if parts[-1] == src.name else text
        handbook_source._read = fake
        try:
            handbook_source.build()
        finally:
            handbook_source._read = real


def test_a_list_is_an_item_a_line_and_inline_code_is_marked_as_code():
    """A page's `- item` (or `* item`) lines are a list: each item a
    paragraph of its own under a bullet, a lazy line joining the item it
    follows, the items a line apart; its `code` lies between the code marks."""
    S = handbook_source
    got = S.pages("## A\n<!-- id=a -->\n### S\nOpen:\n\n- one `x`\n- two [b](#b)\nruns on\n* three\n\n"
                  "After `y` and *Name*.\n", "t")
    st = got[0]["steps"][0]
    B, O, C = S.BULLET, S.CODE_OPEN, S.CODE_CLOSE
    assert st["p"] == ("Open:\n\n" + B + "one " + O + "x" + C + "\n" + B + "two \x01b\x02 runs on\n"
                       + B + "three\n\nAfter " + O + "y" + C + " and Name.")
    assert st["l"] == ["b"]
    assert "`" not in json.dumps(BOOK.body("cheat.blocks")), "a page shows a backtick"
    assert BOOK.find("with global inside", 40) == ["cheat.blocks"]


def _ink_runs(cv, y, h, x_end):
    """The runs of columns with ink on glass rows y..y+h left of x_end back
    to the margin (a dozen columns of the ground in a row), left to right:
    [(x0, x1)]."""
    def px(x, yy):
        o = 2 * (yy * cv.w + x)
        return cv._buf[o] << 8 | cv._buf[o + 1]
    ground, runs, x, still = px(x_end - 1, y), [], x_end - 1, 0
    while x > 0 and still < 12:
        if all(px(x, yy) == ground for yy in range(y, y + h)):
            still += 1
        else:
            still = 0
            if runs and runs[0][0] == x + 1:
                runs[0] = (x, runs[0][1])
            else:
                runs.insert(0, (x, x + 1))
        x -= 1
    return runs


@pytest.mark.parametrize("variant", ("light", "dark"))
def test_on_the_desk_a_list_draws_an_item_a_line_and_its_code_on_the_well(tmp_path, variant):
    """The Blocks Map's list, drawn as one paragraph with its backticks
    showing before: each item a line below the last, its bullet in one
    column and its words at one indent past it, and the inline `if` of
    Control's item on the theme's sunk fill."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "cheat.blocks", variant=variant, code=False)
    e = app.engine
    to = [r.to for r in H.s.links]
    firsts = ("v._init", "v.cls", "v.btn", "v.spr", "v.pal")
    boxes = [e._ui.box("words.%d" % to.index(pid)) for pid in firsts]
    assert all(b is not None for b in boxes), boxes
    ys = [b[1] for b in boxes]
    assert ys == sorted(set(ys)), ("an item a line", ys)
    cv = ws.glass_canvas
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    heads = []
    for b in boxes:
        runs = _ink_runs(cv, cy + b[1] + 1, b[3] - 2, cx + b[0])
        gaps = [r[0] - l[1] for l, r in zip(runs, runs[1:])]
        assert runs and gaps, (b, runs)
        heads.append((runs[0][0], runs[1][0]))           # the bullet, then the item's first word
    assert max(h[0] for h in heads) - min(h[0] for h in heads) <= 1, ("the bullets stand in one column",
                                                                      heads)
    assert max(h[1] for h in heads) - min(h[1] for h in heads) <= 2, ("the items' words start at one indent",
                                                                      heads)
    assert heads[0][1] - heads[0][0] >= 6, heads
    colors = json.loads((ROOT / "native" / "moy_ui" / "themes" / "moy.json")
                        .read_text(encoding="utf-8"))["colors"][variant]
    row = cy + (boxes[0][1] + boxes[1][1]) // 2 + 2        # Control's item, between _init's and cls'
    seen = set()
    for x in range(heads[0][1], heads[0][1] + 200):
        o = 2 * (row * cv.w + x)
        seen.add(cv._buf[o] << 8 | cv._buf[o + 1])
    assert _565(colors["sunk"]) in seen, ("Control's `if` lies on no well", variant)


def test_on_the_desk_a_click_on_a_link_opens_its_page_and_back_returns_to_the_step(tmp_path):
    """A click on a link in a step's words opens the page it names beside
    the rail; Back comes back to the page and the step it was taken from,
    then leaves as before."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "editor", code=False)
    e = app.engine
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    assert [r.to for r in H.s.links] == ["hero"]
    x, y, w, h = e._ui.box("words.0")
    drv.click(cx + x + w // 2, cy + y + h // 2)
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "hero" and H.s.title == "Draw a hero"
    assert app.back() is True
    drv.frame(DT)
    assert H.s.pid == "editor" and H.s.step_i == 0


def test_on_a_handheld_the_keys_reach_a_link_follow_it_and_back_returns(tmp_path):
    """The T-Deck's keys: a page alone over the rail, its link a stop the
    keys reach (lit while focused); A follows it to its page, still alone
    over the rail, and Back comes back to the step it was taken from before
    it goes back to the rail."""
    import handbook_app as H
    from test_shift_apps import Pair, clock  # noqa: F401 -- the pair's clock
    p = Pair(tmp_path, "handbook", 2)
    ws = p.a
    app = ws.app("handbook")
    for c in (p.a, p.b):
        c.app("handbook").show("apps", deep=False)
    for _ in range(3):
        p.frame()
    assert len(app.engine.pages) == 2
    for _ in range(4):
        f = app.engine._focus_key()
        if f.startswith("words."):
            break
        p.keys("down", 1)
    assert f.startswith("words."), f
    to = H.s.links[int(f.split(".")[1])].to
    p.keys("a", 1)
    for _ in range(3):
        p.frame()
    assert H.s.pid == to != "apps" and len(app.engine.pages) == 2 and H.s.has_crumb
    p.keys("b", 1)
    for _ in range(3):
        p.frame()
    assert H.s.pid == "apps" and len(app.engine.pages) == 2 and not H.s.has_crumb
    p.keys("b", 1)
    for _ in range(3):
        p.frame()
    assert len(app.engine.pages) == 1


# -- the console's own pictures --------------------------------------------------------

def _drawn(cv, img, x, y, k):
    """Whether `img` at whole scale `k` with its corner at glass (x, y)
    is what the glass holds: at a spread of its pixels, each the MOY64
    colour of its index, in the one byte order the glass keeps."""
    from device_canvas import PAL565
    buf, w = cv._buf, cv.w
    got = {"le": 0, "be": 0}
    pts = [(px, py) for py in range(3, img.h, img.h // 7) for px in range(3, img.w, img.w // 9)]
    for px, py in pts:
        want = PAL565[img.pix[py * img.w + px]]
        at = 2 * ((y + py * k) * w + x + px * k)
        got["le"] += buf[at] | buf[at + 1] << 8 == want
        got["be"] += buf[at] << 8 | buf[at + 1] == want
    return max(got.values()) == len(pts)


def test_start_heres_pictures_are_frames_of_the_console_every_step_names_one_the_book_has():
    """The desk, the Moy button and the touch controls: each a picture of
    MOY64 indices the build freezes with the pages (tools/handbook_pictures.py
    renders them from the goldens' frames), named by the Start here step it
    stands on; a step naming a picture the book has not fails the build."""
    want = {("desk", "A desk"): "desk", ("around", "The Moy button"): "moy",
            ("playing", "Touch controls"): "touch"}
    for (pid, head), name in want.items():
        st = [st for st in BOOK.body(pid)["s"] if st["h"] == head][0]
        assert st.get("img") == name
        img = BOOK.picture(name)
        assert img is not None and len(img.pix) == img.w * img.h and max(img.pix) < 64
        assert BOOK.picture_size(name) == (img.w, img.h)
    data = handbook_source.build()
    assert sum(len(v[2]) for v in data["PICS"].values()) < 17 * 1024    # within the proposal's ~17 KB flash budget
    src = handbook_source.pages("## A\n<!-- id=a -->\n### S\n<!-- picture=nowhere -->\nWords.\n", "start.md")
    assert src[0]["steps"][0]["img"] == "nowhere"
    real = handbook_source._read

    def fake(*parts):
        text = real(*parts)
        return text + "\n## Z\n<!-- id=zz -->\n### S\n<!-- picture=nowhere -->\nx\n" if parts[-1] == "start.md" else text
    handbook_source._read = fake
    try:
        with pytest.raises(SystemExit, match="picture 'nowhere'"):
            handbook_source.build()
    finally:
        handbook_source._read = real


def _images(monkeypatch, cv):
    """Every Image the canvas class of `cv` draws, as (img, glass x, glass
    y, w, h): the canvas's image path, under its camera."""
    got = []
    real = type(cv).image

    def image(self, img, sx, sy, sw, sh, dx, dy, dw=None, dh=None, *a, **k):
        got.append((img, dx - self._cam_x, dy - self._cam_y, dw, dh))
        return real(self, img, sx, sy, sw, sh, dx, dy, dw, dh, *a, **k)
    monkeypatch.setattr(type(cv), "image", image)
    return got


def test_on_the_desk_a_step_with_a_picture_draws_it_under_its_heading_through_the_image_path(tmp_path,
                                                                                            monkeypatch):
    """Stepped to The Moy button, its frame of the console draws through
    the canvas's image path at a whole scale, over the step's words, and is
    on the glass when the frames settle; the step before it has none."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "around", code=False)
    e = app.engine
    assert not H.s.s0_pic_u and H.s.s1_pic_u
    ws.pointer.visible = False                       # the parked pointer is not the picture
    got = _images(monkeypatch, ws.sys_canvas)
    e.run_action(e.actions["next"], (), "host")
    ws.mark_dirty()                                  # the frame the jump to Step 2 paints
    for _ in range(3):
        drv.frame(DT)
    assert H.s.has_pic and H.s.pic_row
    img = BOOK.picture("moy")
    assert got and all(g[0].pix == img.pix for g in got)
    _i, x, y, w, h = got[-1]
    k = w // img.w
    assert k >= 1 and (w, h) == (img.w * k, img.h * k)
    assert _drawn(ws.glass_canvas, img, x, y, k)
    _cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    assert e._ui.box("p1.0") is not None


def test_on_a_handheld_the_picture_shrinks_to_the_room_its_words_leave(tmp_path, monkeypatch):
    """The T-Deck's page alone: The desk's first step draws its frame of
    the console shrunk to the room over its words, at the picture's
    aspect."""
    import handbook_app as H
    from test_shift_apps import Pair, clock  # noqa: F401 -- the pair's clock
    p = Pair(tmp_path, "handbook", 2)
    got = _images(monkeypatch, p.a.sys_canvas)
    for c in (p.a, p.b):
        c.app("handbook").show("desk", deep=False)
    for _ in range(3):
        p.frame()
    assert H.s.has_pic and H.s.pic_row
    sw, sh = BOOK.picture_size("desk")
    img, x, y, w, h = got[-1]
    assert 0 < h < sh and abs(w * sh - h * sw) <= sh
    assert (img.w, img.h) == (sw, sh)


def test_a_book_built_without_pictures_shows_the_steps_words_alone():
    """An image whose handbook_data predates the pictures: the step reads
    as words, with no frame and no placeholder."""
    data = dict(handbook_source.build())
    data["PICS"] = {}
    b = hb.Book(data)
    assert b.picture("desk") is None and b.picture_size("desk") is None
    st = b.body("desk")["s"][0]
    assert st["img"] == "desk"



def test_a_link_lights_where_the_keys_focus_it_and_not_where_a_finger_left_focus(tmp_path):
    """Focus on a link draws the selection's fill under it while keys are
    the input in use; once a touch is, where no focus draws, the link reads
    as it does with focus elsewhere."""
    ws, drv, app = _book(tmp_path, "settings", code=False)
    ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    e = app.engine
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    box = e._ui.box("p1.0")                        # a link in the scrolling chapter

    def key(way):
        ws.input_used("ble")
        drv.press(way)
        drv.frame(DT)

    def shot():
        ws.mark_dirty()
        for _ in range(3):
            drv.frame(DT)
        x, y, w, h = box
        cv, out = ws.glass_canvas, b""
        for row in range(cy + y, cy + y + h):
            at = 2 * (row * cv.w + cx + x)
            out += bytes(cv._buf[at:at + 2 * w])
        return out
    key("right")                                    # from the rail directly onto the link in line with it
    assert e._focus_key() == "p1.0"
    lit = shot()
    ws.input_used("touch")
    touched = shot()
    key("left")                                     # back to the rail without scrolling the chapter
    assert e._focus_key() != "p1.0"
    elsewhere = shot()
    assert lit != elsewhere
    assert touched == elsewhere


@pytest.mark.parametrize("size,desk,diag", [
    ((1024, 600), True, 7.0),
    ((480, 320), False, 3.5),
    ((320, 240), False, None),      # its board.toml declares no diagonal
], ids=["p4_1024x600", "s3_480x320", "tdeck_320x240"])
def test_scrolling_chapter_stacks_steps_and_sticky_header_tracks_pgdn_pgup(tmp_path, size, desk, diag):
    """Phase 1 across all three hardware sizes: a multi-step chapter renders all
    steps inside one `ui.scroll`, PgDn/PgUp jumps steps, and the sticky bar tracks
    the active step."""
    import handbook_app as H
    from moy_input import KEY_PGUP
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size,
                                    panel_diagonal_in=diag, font_scale=1, windowed=desk)
    if desk:
        ws.home.open_desk()
    no_unlock_banner(ws)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("handbook")
    ws.spine.open_app(app)
    for _ in range(3):
        drv.frame(DT)
    app.show("move", deep=False)
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "move" and H.s.step_n == 5 and H.s.multi_step
    assert H.s.step_i == 0 and "Step 1" in H.s.sticky_text
    # PgDn jumps through steps and updates scroll_y and sticky_text.
    _tap(drv, KEY_PGUP + 1)
    for _ in range(3):
        drv.frame(DT)
    assert H.s.step_i == 1 and "Step 2" in H.s.sticky_text
    assert app.engine.scroll_y("chapter") > 0
    _tap(drv, KEY_PGUP)
    for _ in range(3):
        drv.frame(DT)
    assert H.s.step_i == 0 and app.engine.scroll_y("chapter") == 0


def test_a_fresh_console_starts_here_whatever_a_past_run_read(tmp_path):
    """Continue is this console's record: a Handbook opened on a new
    console's prefs offers Start here, not the page another console read."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path / "read", "move", code=True)
    for _ in range(2):
        drv.frame(DT)
    ws.wm.close_window_kind("handbook")
    drv.frame(DT)
    assert H._resume[0] == "move"
    ws = host_app.build_workstation(str(tmp_path / "fresh"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    drv = host_app.ConsoleDriver(ws)
    ws.spine.open_app(ws.app("handbook"))
    for _ in range(3):
        drv.frame(DT)
    assert H.s.part == "home" and H.s.resume_label == "Start here", H.s.resume_label


def test_book_home_continue_reading_and_return_breadcrumb_restore_exact_spot(tmp_path):
    """Phase 2: Continue reading persists (pid, step_i, scroll_y) in prefs;
    following a link shows the Back to ... (Step N) bar and restores the exact
    spot."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "move", code=True)
    e = app.engine
    e.run_action(e.actions["next"], (), "host")
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    sy_before = e.scroll_y("chapter")
    assert H.s.step_i == 1 and sy_before > 0
    # Persist on close, reopen on Home, then click Resume.
    ws.wm.close_window_kind("handbook")
    for _ in range(2):
        drv.frame(DT)
    app = ws.app("handbook")
    ws.spine.open_app(app)
    e = app.engine
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert H.s.part == "home" and "Make it move" in H.s.resume_label
    e.run_action(e.actions["resume"], (), "host")
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "move" and H.s.step_i == 1 and e.scroll_y("chapter") == sy_before
    # Follow an inline link from editor, verify breadcrumb bar, and activate it.
    app.show("editor", deep=False)
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    x, y, w, h = e._ui.box("words.0")
    drv.click(cx + x + w // 2, cy + y + h // 2)
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "hero" and H.s.has_crumb and "Back to The Editor" in H.s.crumb_label
    e.run_action(e.actions["back_crumb"], (), "host")
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "editor" and not H.s.has_crumb


def test_search_rich_returns_part_badges_and_match_snippets():
    hits = BOOK.find_rich("solid", 20)
    assert hits and any(pid == "room" for pid, _b, _s in hits)
    for pid, badge, snip in hits:
        assert badge in ("Learn", "Do", "Look up")
        assert isinstance(snip, str) and len(snip) > 0


def test_verb_card_layout_shows_signature_args_and_see_also_chips(tmp_path):
    """Verb pages show the signature, each argument and what it is (verbs.md's
    `Arg:` lines; one it has no line for by its default, from the API doc's
    signature), and See also
    chips of the verb's group that push onto the trail so Back returns."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "v.spr", code=True)
    e = app.engine
    assert H.s.is_verb and "spr(" in H.s.verb_sig
    args = [(r.name, r.desc) for r in H.s.verb_args]
    assert H.s.has_args and args[:2] == [("n", "the sheet tile's number"), ("x", "its left edge")]
    assert H.s.has_see and H.s.see0_on
    see = H.s.see0_lbl
    assert BOOK.group("v." + see) == BOOK.group("v.spr")
    e.run_action(e.actions["see_chip"], ("0",), "host")
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "v." + see and H.s.has_crumb and "Back to spr" in H.s.crumb_label
    e.run_action(e.actions["back_crumb"], (), "host")
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert H.s.pid == "v.spr" and not H.s.has_crumb


def test_the_cheat_sheets_exist_and_render_on_lookup(tmp_path):
    """The cheat sheets live on Look up and render cleanly."""
    import handbook_app as H
    assert BOOK.pages("cheats") == ["cheat.colours", "cheat.keys", "cheat.grid", "cheat.blocks", "cheat.world"]
    ws, drv, app = _book(tmp_path, "cheat.colours", code=False)
    for pid in BOOK.pages("cheats"):
        app.show(pid, deep=False)
        ws.mark_dirty()
        for _ in range(3):
            drv.frame(DT)
        assert H.s.pid == pid


def test_the_event_world_page_names_what_a_world_cart_has(tmp_path):
    """The Event World names every verb and event a cart of the world has, and
    its game runs as one: a coin walked into is a point."""
    from cart_verbs import WORLD_TABLE, WORLD_VERBS
    from tools import api_level
    from test_world2d import world_ws
    steps = BOOK.body("cheat.world")["s"]
    words = json.dumps(steps)
    for name in WORLD_VERBS:
        assert name in words, name
    for name in WORLD_TABLE:
        assert "world." + name in words, name
    for event in api_level.world_table()["events"]:
        assert '\\"%s\\"' % event in words, event
    code = next(st["c"] for st in steps if st.get("c"))
    ws, drv = world_ws(tmp_path, code)
    stage = ws.ns["stage"]
    stage.hero.x, stage.hero.y = 60, 60
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ws.cart_error is None, ws.cart_error
    assert stage.score == 1 and ws.ns["world"].count("coin") == 4


def test_phase4_art_try_it_and_ten_recipes_open_in_editor(tmp_path):
    """Phase 4: Every coding step in First game has a Try it nudge, real Moy and
    game/recipe cards inflate, and every Do recipe names a real seeded cart that
    Open in Editor opens."""
    import handbook_app as H
    for name in ("ch1", "ch2", "ch3", "ch4", "ch5",
                 "do_walls", "do_jump", "do_aabb", "do_damage", "do_particles",
                 "do_juice", "do_music", "do_title", "do_camera", "do_best",
                 "moy_close_tip", "moy_close_cheer", "moy_close_think",
                 "moy_close_surprised", "moy_close_worried", "moy_close_wary",
                 "moy_close_focus"):
        img = BOOK.picture(name)
        assert img is not None and len(img.pix) == img.w * img.h, name
        if name.startswith("moy_"):
            assert max(img.pix) <= 64, name
        else:
            assert max(img.pix) < 64, name
    for pid in BOOK.pages("first"):
        assert any(st.get("try") for st in BOOK.body(pid)["s"]), "%s missing Try it nudge" % pid
    tricks = BOOK.pages("tricks")
    assert len(tricks) == 10
    for pid in tricks:
        b = BOOK.body(pid)
        cid = b.get("cart", "")
        assert cid and (ROOT / "system_carts" / (cid + ".moy")).is_dir(), (pid, cid)
    # Open a recipe and trigger Open in Editor on a seeded console.
    ws, drv, app = _book(tmp_path, "particles", code=True)
    assert H.s.has_example and "Star Catcher" in H.s.example_title
    app.engine.run_action(app.engine.actions["open_example"], (), "host")
    ws.mark_dirty()
    for _ in range(4):
        drv.frame(DT)
    assert "menu" in ws.wm.windows or ws.screen == "menu"


def test_wheel_and_touch_drag_over_code_scroll_the_chapter(tmp_path):
    """Wheel and touch drag over a non-overflowing code block fall through to
    scroll the enclosing chapter."""
    ws, drv, app = _book(tmp_path, "aabb", code=False)
    e = app.engine
    cx, cy, _w, ch = ws.wm.windows["handbook"].content_rect()
    _next_step(ws, drv, app)
    r = e._x.rect("c1")
    assert r is not None and r[2] > 0 and r[3] > 0
    px, py = cx + r[0] + r[2] // 2, cy + max(120, r[1] + 20)
    sy0 = e.scroll_y("chapter")
    ws.pointer.move(px, py)
    drv.wheel(0, 3)
    for _ in range(12):
        drv.frame(DT)
    sy1 = e.scroll_y("chapter")
    assert sy1 > sy0, (sy0, sy1)
    # Touch drag downward over the visible code block scrolls the chapter back up.
    r = e._x.rect("c1")
    vis_y = max(120, min(ch - 80, r[1] + r[3] // 2))
    px, py = cx + r[0] + r[2] // 2, cy + vis_y
    drv.touch(px, py)
    drv.frame(DT)
    for step_y in (py + 15, py + 35, py + 60):
        drv.touch_drag(px, step_y)
        drv.frame(DT)
    drv.touch_up()
    for _ in range(6):
        drv.frame(DT)
    assert e.scroll_y("chapter") < sy1


def test_code_copy_menu_opens_at_click_point_clamped_to_screen(tmp_path):
    """Right-clicking a code block in any step opens the copy popover at the
    click point, clamped to the surface, never in the top-left corner."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "aabb", code=False)
    e = app.engine
    cx, cy, cw, ch = ws.wm.windows["handbook"].content_rect()
    _next_step(ws, drv, app)
    r = e._x.rect("c1")
    assert r is not None and r[2] > 0 and r[3] > 0
    lx, ly = r[0] + r[2] // 2, r[1] + min(r[3] // 2, 40)
    gx, gy = cx + lx, cy + ly
    drv.secondary(gx, gy, True)
    drv.frame(DT)
    drv.secondary(gx, gy, False)
    for _ in range(4):
        drv.frame(DT)
    assert H.s.menu
    assert H.s.menu_at == "%d %d 1 1" % (lx, ly)
    pr = e._ui.box("Copy")
    assert pr is not None and pr[2] > 0 and pr[3] > 0
    # Must be near the click point (not top-left 0, 0) and clamped inside content.
    assert pr[0] >= 0 and pr[0] + pr[2] <= cw
    assert pr[1] >= 0 and pr[1] + pr[3] <= ch
    assert abs(pr[0] - lx) <= pr[2] + 32
    assert abs(pr[1] - ly) <= pr[3] + 64
