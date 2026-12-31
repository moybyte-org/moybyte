"""The conformance fixtures on the C engine (native/moy_uitree, driven by
runtime/uitree/uitree_c.py): the same app file, the same input script, held
to what the Python reference engine gave before it was deleted:

- its trace verbatim (NAME/trace.txt), and its run's (tests/uitree_reference/);
- its pixels on the whole glass, every frame, at both sizes;
- the tree as the engine's store holds it, printed as the reference's dump
  (NAME/dump.txt).
"""
import functools
import json
import os

import pytest

import uitree_conf as C
import uitree_reference as R

NAMES = ("counter", "list", "pages", "gates")


def _script(name):
    with open(os.path.join(C.FIX, name, "script.json")) as f:
        return json.load(f)


def _expected(name, what):
    with open(os.path.join(C.FIX, name, what), encoding="utf-8") as f:
        return f.read().splitlines()


@functools.lru_cache(maxsize=None)
def _run(name, config):
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py, cart = C.fixture(name)
    mod = C._module(app_py)
    cls = uitree_app.app_layer("conf_" + name, C._title(cart), mod.build, engine=uitree_c.CEngine)
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, cls)
    frames = P.frames(config, opened, _script(name))
    return C.norm_trace(seen["app"].engine.trace), frames, type(seen["app"].engine).__name__


@pytest.mark.parametrize("name", NAMES)
def test_the_c_trace_is_the_references(name):
    trace, _, kind = _run(name, C.CONFIGS[0])
    assert kind == "CEngine"
    assert trace == _expected(name, "trace.txt")


@pytest.mark.parametrize("config", C.CONFIGS)
@pytest.mark.parametrize("name", NAMES)
def test_the_c_glass_is_the_references(name, config):
    tc, fc, _ = _run(name, config)
    R.held(__file__, "glass/%s/%s" % (name, config), [tc, fc])


class _Host:
    def __init__(self):
        from runtime import ui_draw
        self.ctx = ui_draw.ui_context()

    def reset(self):
        pass


@pytest.mark.parametrize("name", NAMES)
def test_the_c_store_dumps_the_references_tree(name):
    import uitree as S
    import uitree_c
    app_py, _ = C.fixture(name)
    mod = C._module(app_py)
    eng = uitree_c.CEngine(S.decl_of(S.module_of(mod.build)), mod.build, _Host(), None, None)
    pages = [mod.build] + [getattr(mod, n) for n in ("details",) if hasattr(mod, n)]
    got = []
    for p in pages:
        eng.pages = [p]
        eng.root = None
        eng._ready()
        got += eng.dump().splitlines()
    assert got == _expected(name, "dump.txt")


def test_a_form_the_engine_lacks_is_refused_by_name():
    """Every kind of the schema is the C engine's; a placed kind outside a
    placed page is a form it does not draw, refused by name."""
    import uitree as S
    import uitree_c
    app_py, _ = C.fixture("counter")
    mod = C._module(app_py)

    def build():
        with S.page("P"):
            S.status("a · b")
    eng = uitree_c.CEngine(S.decl_of(S.module_of(mod.build)), build, _Host(), None, None)
    with pytest.raises(uitree_c.EngineGap, match="status node outside a placed page"):
        eng._ready()


PUSHED = '''
import uitree as ui

s = ui.state(n=0)


def more():
    ui.push(details)


def add():
    s.n += 1


ui.action("more", "Details", more)
ui.action("add", "Add", add)


def build():
    with ui.page("First"):
        with ui.group("A"):
            ui.link("add", focus="n=0")
            ui.link("more")


def details():
    with ui.page("Details"):
        with ui.group("B"):
            ui.info("Count", "{n}")
            ui.link("add")
            ui.link("more", focus="n=0")
'''


def test_a_pushed_page_opens_on_its_own_focus_node(tmp_path):
    """A fresh page's first frame lands focus on its focus= node,
    the pushed page's own, whatever the page under it drew."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py = tmp_path / "pushed" / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(PUSHED)
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("pushed_c", "Pushed", mod.build, engine=uitree_c.CEngine)
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, cls)
    focus = P.Surface(opened, probe=lambda ws: seen["app"].engine.focus_key)
    fs = P.frames(C.CONFIGS[0], focus, ["k:down", "k:a"])
    assert [f.state for f in fs] == ["add", "more", "more"], [f.state for f in fs]


SHOWN = '''
import uitree as ui

s = ui.state(n=0, seen="")


def more():
    s.n += 1
    ui.push(details if s.n == 1 else deeper)


def first_shown():
    s.seen += "f"


def details_shown():
    s.seen += "d%d" % s.n


ui.action("more", "Details", more)
ui.hook("first_shown", first_shown)
ui.hook("details_shown", details_shown)


def build():
    with ui.page("First", shown="first_shown"):
        ui.info("Seen", "{seen}")
        ui.link("more")


def details():
    with ui.page("Details", shown="details_shown"):
        ui.info("Seen", "{seen}")
        ui.link("more")


def deeper():
    with ui.page("Deeper", shown="details_shown"):
        ui.info("Seen", "{seen}")
'''


def test_a_pages_shown_runs_as_a_push_or_back_makes_it_the_top_page(tmp_path):
    """A page's shown= runs when the page becomes the top page, by a push
    or by Back (not at the open, which is the opened hook's)."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py = tmp_path / "shown" / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(SHOWN)
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("shown_c", "Shown", mod.build, engine=uitree_c.CEngine)
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, cls)
    probe = P.Surface(opened, probe=lambda ws: seen["app"].engine.s._v["seen"])
    fs = P.frames(C.CONFIGS[0], probe, ["k:a", "k:a", "back", "back"])
    assert [f.state for f in fs] == ["", "d1", "d1d2", "d1d2d2", "d1d2d2f"], [f.state for f in fs]



ROWS = '''
import uitree as ui

s = ui.state(items=ui.model(key="id", id="", name=""), sel=ui.row_of("items"), seen="")


def opened():
    s.items = [{"id": "a", "name": "Apples"}, {"id": "b", "name": "Bread"}]


def open_row(row):
    ui.push(details, row)


def other():
    ui.push(details, "b")


def details_shown():
    s.seen += s.sel


ui.hook("opened", opened)
ui.hook("details_shown", details_shown)
ui.action("open", "Open", open_row, takes="row")
ui.action("other", "Other", other)


def build():
    with ui.page("Shelf"):
        with ui.rows("items"):
            ui.link("open", label="{.name}")
        ui.link("about")


def details():
    with ui.page("Details", arg="sel", shown="details_shown"):
        ui.label("{sel.name}")
        ui.button("other")


def about():
    with ui.page("About"):
        ui.label("About")


ui.action("about", "About", None, push=about)
'''


def test_a_page_takes_the_row_its_push_hands_and_has_it_back_at_the_back_onto_it(tmp_path):
    """A page's arg= (a row_of) is written with the row its push hands, before
    its shown= runs; pushed over itself on another row, the Back onto it
    writes its own row again. An action's push= opens its page with no
    handler."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py = tmp_path / "rows" / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(ROWS)
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("rows_c", "Rows", mod.build, engine=uitree_c.CEngine)
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, cls)

    def probe(ws):
        e = seen["app"].engine
        return "%s %s %d" % (e.s._v["seen"], e.s._v["sel"], len(e.pages))
    fs = P.frames(C.CONFIGS[0], P.Surface(opened, probe=probe),
                  ["k:a", "k:a", "back", "back", "k:down", "k:down", "k:a"])
    assert [f.state for f in fs] == ["  1", "a a 2", "ab b 3", "aba a 2", "aba a 1", "aba a 1", "aba a 1",
                                     "aba a 2"], [f.state for f in fs]
    assert seen["app"].engine.pages[-1] is mod.about

def test_still_answers_a_frame_that_would_draw_what_the_last_drew(tmp_path, monkeypatch):
    """`uit_still`, asked inside each frame the host draws before the page's
    walk: False on the first frame, on a frame that took a key and on the
    frame after an action moved state; True on a frame nothing reached."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py = tmp_path / "still" / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(PUSHED)
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("still_c", "Still", mod.build, engine=uitree_c.CEngine)
    seen, said, step = {}, [], ["(open)"]
    paint = uitree_c.CEngine.paint

    def watched(self, dt, cv, th, content, desk):
        app = seen.get("app")
        if app is not None and self is not app.engine:
            return paint(self, dt, cv, th, content, desk)       # (the bar's page)
        said.append((step[0], self.still(content, desk) if self._x is not None else None))
        paint(self, dt, cv, th, content, desk)
        step[0] = "after " + step[0].split(" ")[-1]
    monkeypatch.setattr(uitree_c.CEngine, "paint", watched)

    def opened(ws):
        seen["app"] = P.host(ws, cls)

    def probe(ws):
        return ""
    script = ["f:3", "k:down", "f:3", "k:a", "f:3"]
    orig = P._step

    def stepped(ws, driver, s):
        step[0] = s
        orig(ws, driver, s)
    monkeypatch.setattr(P, "_step", stepped)
    P.frames(C.CONFIGS[0], P.Surface(opened, probe=probe), script)
    print(said)
    assert said[0][1] in (None, False)
    by = {}
    for k, v in said:
        by.setdefault(k, []).append(v)
    assert by["k:down"][0] is False and by["k:a"][0] is False, said
    assert by["after k:a"][0] is False, said      # the action's commit moved n
    assert True in by["f:3"], said


LONG = '''
import uitree as ui

s = ui.state(items=ui.model(key="k", k="", name="", size=""), cur=ui.row_of("items"), got="")


def opened():
    s.items = [{"k": "r%d" % i, "name": "Item %d" % i, "size": "%d KB" % (i * 7 % 97)} for i in range(@N@)]


def go(row):
    s.got = row.k


ui.hook("opened", opened)
ui.action("go", "Open", go, takes="row")


def build():
    with ui.page("List"):
        ui.info("Opened", "{got}")
        with ui.group("Items"):
            with ui.rows("items", cur="cur"):
                ui.link("go", "{.name}")
'''


def _long(tmp_path, engine, n, script, config=None, app=LONG, seen=None):
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py = tmp_path / ("long_%s_%d" % (engine, n)) / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(app.replace("@N@", str(n)))
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("long_%s_%d" % (engine, n), "Long", mod.build,
                               engine=uitree_c.CEngine)
    seen = {} if seen is None else seen

    def opened(ws):
        seen["app"] = P.host(ws, cls)

    def probe(ws):
        e = seen["app"].engine
        return "%s %s" % (e.focus_key, e.s._v["got"])
    return P.frames(config or C.CONFIGS[0], P.Surface(opened, probe=probe), script)


@pytest.mark.parametrize("n", (50, 120))
def test_a_long_list_walks_past_its_fortieth_row_as_the_reference_did(tmp_path, n):
    """A rows list of more than the toolkit's 40 stops a frame lays out its
    rows in view (native/moy_uitree's draw_vrows): the keys walk focus past
    the 40th row and open it, a swipe scrolls it back, every frame as the
    reference engine recorded it."""
    script = ["k:down"] * 46 + ["k:a", "swipe:200", "f:20", "k:down", "swipe:-300", "f:20", "k:up"]
    c = _long(tmp_path, "c", n, script)
    assert c[46].state.split()[0] == "r46/go", c[46].state
    assert c[47].state.split() == ["r46/go", "r46"], c[47].state
    R.held(__file__, "long/%d" % n, c)


def test_a_commit_pushes_only_when_a_version_moved(tmp_path):
    """`committed` walks the state's names only where a version moved since
    the last commit pushed them all (versions only grow): a commit after
    nothing moved pushes nothing, and a handler's write is pushed."""
    seen = {}
    _long(tmp_path, "commit", 5, ["k:down"], seen=seen)
    e = seen["app"].engine
    e.committed()
    pushed = []
    orig = e._push
    e._push = lambda name: (pushed.append(name), orig(name))[1]
    e.committed()
    assert pushed == []
    e.s._v["got"] = "r3"
    e.s._ver["got"] += 1
    e.committed()
    assert pushed == ["got"]
    assert e._made().get_text(e._slot["got"]) == "r3"
    e.committed()
    assert pushed == ["got"]


def test_an_offer_moves_what_differs_and_runs_no_handler(tmp_path):
    """`offer`: a host's values diffed against the store in C, outside a
    handler. An equal value moves nothing (no version, no push); a value
    that differs is written to the store and the mirror; a model's rows
    are compared by value, so the rows it holds offered again move
    nothing; no handler is counted."""
    seen = {}
    _long(tmp_path, "offer", 5, ["k:down"], seen=seen)
    e = seen["app"].engine
    x, st = e._made(), e.s
    calls, ver = e.calls, dict(st._ver)
    got = {"got": st._v["got"], "items": [dict(r._f) for r in st._v["items"]]}
    assert e.offer(got) == 0
    assert st._ver == ver and e.calls == calls
    got["got"] = "r4"
    assert e.offer(got) == 1
    assert st._v["got"] == "r4" and st._ver["got"] == ver["got"] + 1
    assert x.get_text(e._slot["got"]) == "r4" and e._pushed["got"] == st._ver["got"]
    assert e.offer(got) == 0
    got["items"] = got["items"][:2]
    assert e.offer(got) == 1
    assert [r._f["k"] for r in st._v["items"]] == ["r0", "r1"]
    assert x.get_cell(e._slot["items"], 1, 0) == "r1" and x.get_cell(e._slot["items"], 2, 0) is None
    assert e.calls == calls
    with pytest.raises(Exception):
        e.offer({"got": 3})


SCROLLED = LONG.replace('''        with ui.group("Items"):
            with ui.rows''', '''        with ui.scroll("items_view"):
            with ui.rows''')


def test_a_long_list_in_a_scroll_region_takes_focus_and_taps_to_its_last_row(tmp_path, monkeypatch):
    """A rows list in a scroll region lays out only its rows in view, as one
    on the page does (draw_vrows): the keys walk focus to the 200th row and
    open it, and after a swipe scrolls the region to its end a tap opens the
    last row -- no row past the toolkit's 40 stops a frame is lost."""
    import uitree_parity as P
    assert SCROLLED != LONG
    seen = {}
    orig = P._step

    def stepped(ws, driver, step):
        if not step.startswith("tap:"):
            return orig(ws, driver, step)
        x, y, w, h = seen["tapped"] = seen["app"].engine._ui.box(step[4:])
        driver.click(x + w // 2, y + h // 2)
        driver.frame(1 / 30)
    monkeypatch.setattr(P, "_step", stepped)
    keys = _long(tmp_path, "keys", 200, ["k:down"] * 199 + ["k:a"], app=SCROLLED, seen=seen)
    assert keys[-2].state.split()[0] == "r199/go", keys[-2].state
    assert keys[-1].state.split() == ["r199/go", "r199"], keys[-1].state
    taps = _long(tmp_path, "taps", 200, ["swipe:-300", "f:20"] * 50 + ["tap:r199/go"], app=SCROLLED,
                 seen=seen)
    assert taps[-1].state.split()[-1] == "r199", (taps[-1].state, seen)


TABBED = '''
import uitree as ui

s = ui.state(tab=ui.enum("a", "b", init="a"), items=ui.model(key="k", k="", name=""),
             cur=ui.row_of("items"), got="")
ui.labels("TABS", {"a": "One", "b": "Two"})


def opened():
    s.items = [{"k": "r%d" % i, "name": "Item %d" % i} for i in range(@N@)]


def go(row):
    s.got = row.k


ui.hook("opened", opened)
ui.action("go", "Open", go, takes="row")


def build():
    with ui.page(""):
        ui.tabs("tab", labels="TABS")
        with ui.scroll("view"):
            with ui.rows("items", cur="cur"):
                ui.link("go", "{.name}")
'''


@pytest.mark.parametrize("n", (12, 60))
def test_up_walks_the_rows_of_a_scroll_under_tabs_one_press_each(tmp_path, n):
    """Rows in a scroll under tabs: Down walks to the last row, then Up
    walks every row back in one press each, scrolling each into view, and
    only the press past the first row reaches the tabs."""
    script = ["k:down"] * n + ["k:up"] * n
    frames = _long(tmp_path, "tabbed", n, script, app=TABBED)
    keys = [f.state.split()[0] for f in frames]
    assert keys[n] == "r%d/go" % (n - 1), keys
    ups = keys[n + 1:]
    assert ups == ["r%d/go" % i for i in range(n - 2, -1, -1)] + ["tab"], ups


def test_up_from_a_row_scrolled_away_from_the_view_takes_its_neighbour(tmp_path):
    """The focused row of a long list keeps its neighbours drawn when a
    swipe scrolls the view away from it, so Up lands on the row above."""
    script = ["k:down"] * 60 + ["swipe:300", "f:20", "swipe:300", "f:20", "k:up"]
    frames = _long(tmp_path, "away", 60, script, app=TABBED)
    assert frames[-1].state.split()[0] == "r58/go", [f.state for f in frames[-6:]]


MOVED = LONG.replace('''def go(row):''', '''def moved(row):
    s.got = s.got + "," + row.k


def go(row):''').replace('''ui.action("go", "Open", go, takes="row")''', '''ui.action("go", "Open", go, takes="row")
ui.action("moved", "Moved", moved, takes="row")''').replace(
    '''with ui.rows("items", cur="cur"):''', '''with ui.rows("items", cur="cur", changed="moved"):''').replace(
    '''ui.info("Opened", "{got}")''', '''ui.button("go_top", label="Top")''').replace(
    '''ui.hook("opened", opened)''', '''ui.hook("opened", opened)
ui.action("go_top", "Top", lambda: None)''')


def test_a_lists_changed_runs_on_a_users_move_only(tmp_path):
    """A list's changed= runs where the user moves its cursor from one of
    its rows to another, never where focus arrives on it from outside: Down
    from the button above lands on the first row and writes its cur alone,
    the next Down and an Up are two moves."""
    assert MOVED.count("moved") >= 3
    frames = _long(tmp_path, "moved", 5, ["k:down", "k:down", "k:up"], app=MOVED)
    got = [f.state.split()[1] if len(f.state.split()) > 1 else "" for f in frames]
    assert [f.state.split()[0] for f in frames] == ["go_top", "r0/go", "r1/go", "r0/go"], got
    assert got == ["", "", ",r1", ",r1,r0"], got


ROW_CANVAS = '''
import uitree as ui

s = ui.state(songs=ui.model(key="id", id="", name=""), cur=ui.row_of("songs"))
DRAWN = []


def opened():
    s.songs = [{"id": "a", "name": "One"}, {"id": "b", "name": "Two"}]


def lead(cv, x, y, w, h, row):
    DRAWN.append((row.id, ui.colors()["value"] is not None))


def tap(ev):
    DRAWN.append(("tap", ev.kind))


ui.hook("opened", opened)
ui.hook("tap", tap, takes="pointer")


def build():
    with ui.page("Rows"):
        with ui.rows("songs", cur="cur"):
            ui.canvas("lead", lead, h=12)
        ui.canvas("pad", lambda cv, x, y, w, h: None, h=20, pointer="tap")
'''


def test_a_canvas_in_a_rows_body_is_handed_its_row(tmp_path):
    """A canvas in a rows' body draws each row, handed the row it stands
    in, and asks the theme's colours in its draw; a canvas's pointer= is
    handed a press on a flowing page too."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    app_py = tmp_path / "rowcanvas" / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(ROW_CANVAS)
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("rowcanvas_c", "Rows", mod.build, engine=uitree_c.CEngine)
    seen = {}

    def opened(ws):
        seen["app"] = P.host(ws, cls)

    def probe(ws):
        app = seen["app"]
        r = app.engine._x.rect("pad")
        if r is not None and not any(d[0] == "tap" for d in mod.DRAWN):
            app.handle_pointer(r[0] + 2, r[1] + 2, True)
        return None
    P.frames(C.CONFIGS[0], P.Surface(opened, probe=probe), ["k:down", "k:down"])
    rows = [d for d in mod.DRAWN if d[0] != "tap"]
    assert ("a", True) in rows and ("b", True) in rows
    assert ("tap", "down") in mod.DRAWN


WIDE = '''
import uitree as ui

s = ui.state(fp="%s")


def build():
    with ui.page("Key"):
        with ui.group("Host key"):
            ui.label("{fp}", wrap="char")
'''


@pytest.mark.parametrize("config", ["tdeck_320x240_fs1_dark", "big_960x720_fs3_dark"])
def test_a_char_wrapped_label_breaks_where_its_glyphs_fill_the_line(tmp_path, config, monkeypatch):
    """wrap="char" cuts each line where the measured glyphs reach the label's
    room at the page's scale: glyphs wider than the face's nominal cell draw
    every line whole, no ellipsis, and no line could have held one more."""
    import uitree_app
    import uitree_c
    import uitree_parity as P
    text = "W" * 120
    app_py = tmp_path / "wide" / "app.py"
    app_py.parent.mkdir()
    app_py.write_text(WIDE % text)
    mod = C._module(str(app_py))
    cls = uitree_app.app_layer("wide_c", "Wide", mod.build, engine=uitree_c.CEngine)
    paint, drawn = uitree_c.CEngine.paint, []

    def kept(self, *a):
        r = paint(self, *a)
        got = sorted({(y, how, w, room, t) for _k, kind, how, _x, y, w, _h, _c, room, t in self.fits()
                      if kind == "label" and t and set(t) == {"W"}})
        if got:
            drawn[:] = got              # the last frame that drew the label
        return r
    monkeypatch.setattr(uitree_c.CEngine, "paint", kept)
    P.frames(config, lambda ws: P.host(ws, cls), [])
    assert len(drawn) > 1 and "".join(t for *_r, t in drawn) == text, drawn
    for i, (_y, how, w, room, t) in enumerate(drawn):
        assert how == 0 and w <= room, ("line %d is cut" % i, drawn)
        if i < len(drawn) - 1:
            assert w + w // len(t) > room, ("line %d breaks early" % i, drawn)


def test_a_derive_whose_reads_did_not_move_is_not_computed_again(tmp_path):
    """A commit computes a derive over declared states again only where one
    of the states it reads moved (`_derive_moved`): the Code tab's `bare`
    reads finding, over and stopped, and a status line's hint moves none."""
    from test_code_editor_gaps import DT, _enter_code, _ws
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    drv.frame(DT)
    cl = ws.code_layer
    pg = cl.page
    cl.run("set_hint", "a")
    asked = []
    real = pg.derived
    pg.derived = lambda name: asked.append(name) or real(name)
    cl.run("set_hint", "b")
    assert asked == []
    cl.run("complete_open")
    assert asked == ["bare"] and pg._dseen["val"]["bare"] is False


@pytest.mark.parametrize("rows,cur", [("r2 r0 r1", "r0"), ("n0 r0 r2", "n0"), ("r2 n0", "n0")])
def test_a_cur_written_with_the_rows_takes_focus_to_its_row(tmp_path, rows, cur):
    """Where one handler writes the rows and cur=, focus goes to the row cur= names: not to the
    one that stood in its place, nor to the next of a row they took away (the removal rule)."""
    app = LONG.replace("    s.got = row.k\n", '''    s.got = row.k
    s.items = [{"k": k, "name": k, "size": ""} for k in "%s".split()]
    s.cur = "%s"
''' % (rows, cur))
    got = _long(tmp_path, "moved", 3, ["k:down", "k:a", "f:2"], app=app)
    assert got[1].state.split()[0] == "r1/go" and got[-1].state.split() == [cur + "/go", "r1"]


def _long_offered(tmp_path, name, n=5):
    seen = {}
    _long(tmp_path, name, n, ["k:down"], seen=seen)
    e = seen["app"].engine
    x = e._made()
    calls = []
    for verb in ("set_model", "model_append", "model_row"):
        def spy(*a, _f=getattr(x, verb), _v=verb):
            calls.append(_v)
            return _f(*a)
        setattr(x, verb, spy)
    return e, x, calls


def _rows(i0, i1):
    return [{"k": "r%d" % i, "name": "Item %d" % i, "size": "%d KB" % (i * 7 % 97)} for i in range(i0, i1)]


def _whole(e, x):
    """The engine's store as it is, then as a whole write of the same rows makes it."""
    import uitree_c
    slot = e._slot["items"]
    now = x.dump()
    v = e.s._v["items"]
    x.set_model(slot, len(v), uitree_c._cells(e.s._t["items"], v))
    return now, x.dump()


def test_a_row_offered_at_the_end_of_a_list_is_the_one_row_encoded(tmp_path):
    """A host's list that grew by rows at its end (`offer`): only the new rows
    are checked and encoded (`uit_model_append`), and the store is the one a
    whole write of every row makes; a row changed in place, in a new dict
    or in the host's own, is the one row written again (`uit_model_row`);
    any other change is a whole write, whose removal rule knows the rows
    appended. No handler runs."""
    e, x, calls = _long_offered(tmp_path, "append")
    st, ncalls = e.s, e.calls
    got = {"got": st._v["got"], "items": _rows(0, 5)}
    assert e.offer(got) == 0 and calls == []
    got["items"] = got["items"] + _rows(5, 8)
    ver = st._ver["items"]
    assert e.offer(got) == 1 and calls == ["model_append"]
    assert st._ver["items"] == ver + 1
    assert [r.k for r in st._v["items"]] == ["r%d" % i for i in range(8)]
    now, whole = _whole(e, x)
    assert now == whole and x.get_cell(e._slot["items"], 7, 1) == "Item 7"
    del calls[:]
    got["items"] = list(got["items"])
    got["items"][3] = dict(got["items"][3], name="Three")
    assert e.offer(got) == 1 and calls == ["model_row"]
    assert x.get_cell(e._slot["items"], 3, 1) == "Three" and st._v["items"][3].name == "Three"
    now, whole = _whole(e, x)
    assert now == whole
    del calls[:]
    got["items"] = list(got["items"])
    got["items"][7]["size"] = "a lot"             # the host's own dict, in a new list
    assert e.offer(got) == 1 and calls == ["model_row"]
    assert x.get_cell(e._slot["items"], 7, 2) == "a lot"
    got["cur"] = "r8"
    got["items"] = got["items"] + _rows(8, 9)
    e.offer(got)
    del calls[:]
    got["items"] = got["items"][:8]
    assert e.offer(got) == 1 and calls == ["set_model"]
    assert st._v["cur"] == "r7"         # the removal rule: the rows appended are in its order
    assert e.calls == ncalls


def test_an_offered_row_is_checked_as_a_whole_write_checks_it(tmp_path):
    """The rows an offer adds or changes alone are checked, with the whole
    write's errors: a key twice (S05), a field missing; the store keeps its
    rows, and the next offer is compared with them."""
    import uitree as S
    e, x, calls = _long_offered(tmp_path, "check")
    got = {"items": _rows(0, 5)}
    e.offer(got)
    for bad in (_rows(0, 5) + _rows(2, 3), _rows(0, 5) + [{"k": "r9", "name": "x"}],
                _rows(0, 4) + [dict(_rows(4, 5)[0], k="r1")]):
        got["items"] = bad
        with pytest.raises(S.UIError) as err:
            e.offer(got)
        with pytest.raises(S.UIError) as whole:
            S._check(e.s._t["items"], bad, "s.items")
        assert (err.value.code, err.value.what, err.value.fix) == (whole.value.code, whole.value.what, whole.value.fix)
    assert [r.k for r in e.s._v["items"]] == ["r%d" % i for i in range(5)] and calls == []
    got["items"] = _rows(0, 6)
    assert e.offer(got) == 1 and calls == ["model_append"]

