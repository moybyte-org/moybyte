"""The layer's own refusals, raised at the offending call outside the
checker: a build that reads, writes or misplaces (B01-B03), a declaration
with no type (S13), a model field named `key` (S07), an enum's `init=`
(E01-E03), a retired `takes="change"` (N04), a command outside a
handler (A10), a cancelled timer and a pop on the first page (P05), a
push that hands its page what its arg= does not take (P04) and an update
that moves a row's key (S05)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import runtime  # noqa: E402,F401  -- the flat module namespace
import uitree as ui  # noqa: E402


class _App(ui.Builder):
    def __init__(self, decl, build):
        self.decl = decl
        self.actions = decl.actions
        self.init_builder(decl.state, build)


def _code(fn):
    with pytest.raises(ui.UIError) as e:
        fn()
    assert e.value.fix, e.value.text()
    return e.value.code


def _build(page):
    return _App(ui.decl_of(__name__), page)._build()


class _Damage:
    def all(self):
        pass


def _lowered(page):
    """Page function `page` built and lowered into the engine: its compiler's
    refusals raised."""
    import uitree_c
    eng = uitree_c.CEditorEngine(ui.decl_of(__name__), page, None, None, _Damage())
    eng._ready()
    return eng


def nothing():
    pass


def test_a_build_reads_writes_and_misplaces():
    s = ui.state(count=0, name="")
    ui.action("add", "Add", nothing)

    def reads():
        with ui.page("P"):
            ui.label(s.name)

    def writes():
        with ui.page("P"):
            s.count = 1

    def commands():
        with ui.page("P"):
            ui.focus("add")

    def pushes():
        with ui.page("P"):
            ui.push(reads)

    def asks():
        with ui.page("P"):
            ui.text_size("x")

    def declares():
        with ui.page("P"):
            ui.hook("late", nothing)

    def no_page():
        ui.label("x")

    assert _code(lambda: _build(reads)) == "B01"
    assert _code(lambda: _build(asks)) == "B01"
    assert _code(lambda: _build(writes)) == "B02"
    assert _code(lambda: _build(commands)) == "B02"
    assert _code(lambda: _build(pushes)) == "B02"
    assert _code(lambda: _build(declares)) == "B03"
    assert _code(lambda: _build(no_page)) == "B03"
    assert _code(lambda: ui.label("x")) == "B03"


def test_a_declaration_with_no_type_is_s13():
    assert _code(lambda: ui.state(pick=None)) == "S13"
    assert _code(lambda: ui.state(items=[])) == "S13"
    assert _code(lambda: ui.state(fn=nothing)) == "S13"
    assert _code(lambda: ui.state(m=ui.opt(ui.model(key="id", id="")))) == "S13"


def test_a_model_field_named_key_is_refused():
    with pytest.raises(TypeError):          # the spelling cannot say it
        ui.model("id", id="", **{"key": ""})
    assert _code(lambda: ui.Model("id", {"id": "", "key": ""})) == "S07"


def test_an_enum_names_its_initial_value():
    assert _code(lambda: ui.enum("a", "b")) == "E01"
    assert _code(lambda: ui.enum("a", "b", init="c")) == "E02"
    assert _code(lambda: ui.enum("a", init="a")) == "E03"
    assert ui.enum("a", "b", init="b").init == "b"


def test_takes_change_is_retired():
    ui.state(on=False)
    assert _code(lambda: ui.hook("moved", lambda new, old: None, takes="change")) == "N04"


def test_a_command_outside_a_handler_is_a10():
    ui.state(on=False)
    for call in (lambda: ui.focus("x"), lambda: ui.push(nothing), ui.pop,
                 lambda: ui.after(10, "x"), lambda: ui.text_size("x")):
        assert _code(call) == "A10"


def test_input_is_a_system_value_of_four_words():
    """@input: the input in use, an enum of the toolkit's four words, read
    by templates and conditions (a word it lacks is T03), "keys" until an
    engine's input moves it."""
    assert ui.INPUTS == ("keys", "tdeck", "pad", "touch")
    s = ui.state(on=False)

    def page():
        with ui.page("P"):
            ui.label("{@input}")
            ui.label("Tap", shown="@input=touch")
            ui.label("Pen", shown="@input=pen")
    with pytest.raises(ui.UIError) as e:
        _lowered(page)
    assert e.value.code == "T03", e.value.text()

    def page():
        with ui.page("P"):
            ui.label("{@input}")
            ui.label("Tap", shown="@input=touch")
    dump = _lowered(page).dump()
    assert "text='{@input}' = 'keys'" in dump and "shown='@input=touch' = False" in dump, dump
    del s


def test_the_retired_names_are_n04_with_their_replacement():
    """Each retired verb, prop and system value names what replaced it."""
    ui.state(on=False)
    ui.action("go", "Go", nothing)
    assert _code(lambda: ui.text("x")) == "N04"
    assert _code(lambda: ui.scope("k", ["on"], nothing)) == "N04"
    assert _code(ui.has_symbols) == "N04"
    with pytest.raises(ui.UIError) as e:
        ui.action("stop", "Stop", nothing, key="s")
    assert e.value.code == "N04" and "keys=('s',)" in e.value.fix
    for page in (lambda: ui.button("go", disabled="on"), lambda: ui.link("go", ink="dim")):
        def build(page=page):
            with ui.page("P"):
                page()
        assert _code(lambda: _build(build)) == "N04"

    def build():
        with ui.page("P"):
            ui.label("{@symbols?×:x}")
    assert _code(lambda: _lowered(build)) == "N04"      # the engine's compiler names a retired value


def test_keys_take_letters_chords_and_roles_and_one_name_is_one_thing():
    """A letter is a key; a state and an action of one name is
    U02; an action's icon is a name, never a template (I02)."""
    ui.state(go_word="", n=0)
    ui.action("mark", "Mark", nothing, keys=("x", "ctrl+m", "role:left"), icon="check")
    assert ui._d().actions["mark"].letters == "x"
    ui.action("prev", "Previous", nothing, keys=(",",))      # a list's previous and next
    ui.action("next", "Next", nothing, keys=(".",))
    assert ui._d().actions["next"].letters == "."
    assert _code(lambda: ui.action("other", "Other", nothing, keys=(";",))) == "K03"
    for kept in "qemnwasdlkM":                    # the console's keys: the checker's K04
        got = []
        ui._NOW.collect, was = got, ui._NOW.collect
        try:
            ui.action("kept_" + kept.lower(), "Kept", nothing, keys=(kept,))
        finally:
            ui._NOW.collect = was
        assert [e.code for e in got] == ["K04"], kept
    ui.action("dropped", "Dropped", nothing, keys=("q", "j"))   # a run drops the kept letter
    assert ui._d().actions["dropped"].letters == "j"
    assert _code(lambda: ui.action("other", "Other", nothing, keys="m")) == "K03"
    assert _code(lambda: ui.action("other", "Other", nothing, keys=("mm",))) == "K03"
    assert _code(lambda: ui.action("n", "N", nothing)) == "U02"
    assert _code(lambda: ui.action("other", "Other", nothing, icon="{n}")) == "I02"
    assert _code(lambda: ui.action("other", "Other", nothing, nope=1)) == "N01"


def test_the_display_kinds_check_their_props():
    ui.state(n=0, log=ui.model(key="n", n=0), text="")

    def bad(call):
        def build():
            with ui.page("P"):
                call()
        return _code(lambda: _build(build))
    assert bad(lambda: ui.label("x", size="big")) == "N01"
    assert bad(lambda: ui.label("x", lines=0)) == "N01"
    assert bad(lambda: ui.label("x", align="left")) == "N01"
    assert bad(lambda: ui.label("x", face="huge")) == "N01"
    assert bad(lambda: ui.progress("n", max=5, look="bar")) == "N01"
    assert bad(lambda: ui.note("one line")) == "N01"
    assert bad(lambda: ui.text_view("log")) == "T03"
    assert bad(lambda: ui.text_view("n")) == "T03"


def test_the_app_declaration_names_its_title_and_fields_once():
    """One `ui.app(...)` at the top level; an unknown field or a
    second declaration is D01, a malformed size D02; an app hosted with no
    declaration and no title is D04, and back= names an action."""
    import uitree_app
    import uitree_c
    ui.state(n=3)
    ui.action("leave", "Leave", nothing)
    assert _code(lambda: ui.app("T", x=3)) == "D01"
    assert _code(lambda: ui.app("T", size=3)) == "D02"
    assert _code(lambda: ui.app("T", size=("9/8", 1))) == "D02"
    assert _code(lambda: ui.app("T", glass="always")) == "D01"
    d = ui.app("Count {n}", size=("7/8", 320), back="leave")
    assert _code(lambda: ui.app("Again")) == "D01"
    assert d.title() is None and d.size == ("7/8", 320)        # a template: the engine renders it

    def page():
        with ui.page("P"):
            ui.label("x")
    assert uitree_app.app_layer("t", None, page).TITLE == "Count 3"
    class _Damage:
        def all(self):
            pass
    eng = uitree_c.CPage(page, None, _Damage())
    assert eng.back() and eng.q[-1][0].name == "leave" and eng.q[-1][2] == "the app's back"
    d.back = "nope"
    assert _code(lambda: uitree_app.app_layer("t", None, page)) == "A01"
    ui._d().app = None
    assert _code(lambda: uitree_app.app_layer("t", None, page)) == "D04"


def test_a_cancelled_timer_runs_nothing_and_a_pop_on_the_first_page_is_p05():
    ui.state(on=False)
    ui.action("tick", "Tick", nothing)
    ui.action("tock", "Tock", nothing)

    def page():
        with ui.page("P"):
            ui.label("x")
    app = _App(ui.decl_of(__name__), page)
    app._build()
    app.close_root = None
    ui._NOW.app = app                   # as a handler runs: its app in force
    try:
        ui.after(100, "tick")
        ui.after(200, "tick")
        ui.after(300, "tock")
        ui.cancel("tick")
        assert [t[1].name for t in app.timers] == ["tock"]
        assert _code(lambda: ui.cancel("nope")) == "A01"
        assert _code(ui.pop) == "P05"
    finally:
        ui._NOW.app = None


def test_a_push_hands_its_page_what_its_arg_takes_else_p04():
    """A page whose arg= names a row_of takes a row of that model (or its
    key), written at the build its push makes; a push that hands it none, or
    a key no row has, is P04 at the push, and so is a row handed to a page
    with no arg=. A push names a page function (P01)."""
    s = ui.state(items=ui.model(key="id", id=""), sel=ui.row_of("items"))

    def takes():
        with ui.page("T", arg="sel"):
            ui.label("x")

    def plain():
        with ui.page("P"):
            ui.label("x")
    app = _App(ui.decl_of(__name__), plain)
    app.run(setattr, s, "items", [{"id": "a"}, {"id": "b"}], action="fill")

    def pushed(page, row=None):
        app.run(ui.push, page, row, action="go")
        app._build()
        app.page_arg(app.root.l.get("arg"))
    pushed(takes, "b")
    assert s.sel == "b"
    pushed(takes, s.items.get("a"))
    assert s.sel == "a"
    assert _code(lambda: pushed(takes)) == "P04"
    assert _code(lambda: pushed(takes, "zz")) == "P04"
    assert _code(lambda: pushed(plain, "a")) == "P04"
    assert _code(lambda: app.run(ui.push, "takes", action="go")) == "P01"


def test_a_pages_arg_names_a_row_of_else_p04():
    ui.state(n=0)

    def page():
        with ui.page("P", arg="n"):
            ui.label("x")
    assert _code(lambda: _build(page)) == "P04"


def test_a_model_update_that_moves_its_key_is_s05():
    s = ui.state(items=ui.model(key="id", id="", name=""))
    app = _App(ui.decl_of(__name__), None)
    app.run(setattr, s, "items", [{"id": "a", "name": "A"}], action="fill")
    app.run(lambda: s.items.update("a", id="a", name="B"), action="go")
    assert s.items.get("a").name == "B"
    assert _code(lambda: app.run(lambda: s.items.update("a", id="b"), action="go")) == "S05"
    assert _code(lambda: app.run(lambda: s.items.update("zz", name="C"), action="go")) == "S05"

