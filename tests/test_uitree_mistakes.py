"""One mistake per error code both layers raise, made once in Python and once
in Lua: each layer's checker reports that code at the mistake's line, in the
one-line message (`error[CODE] FILE:LINE: WHAT; fix: FIX ...`, docs/app_api_v1.md §3).

The Lua halves are tests/test_uitree_lua.py's CASES (one per code the Lua
layer raises); the Python halves are PY below. SHARED is every code of the
contract table (native/moy_uitree/contract.json) both layers' sources
raise, and every one of them has a pair here, or is listed in NO_PAIR with
the reason. PY_ONLY is one mistake per code the Python layer alone raises.
"""
import re

import pytest

import test_uitree_contract as K
import test_uitree_lua as L
import uitree_lua_check as lua_checker

H = "import uitree as ui\n"
NOTHING = "def nothing():\n    pass\n"
PAGE = "def build():\n    with ui.page(\"P\"):\n"

# code: (app.py, the line its error names)
PY = {
    "A01": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.link(\"nope\")\n", 5),
    "A02": (H + NOTHING + "s = ui.state(m=ui.model(key=\"id\", id=\"\"), cur=ui.row_of(\"m\"))\n"
            "ui.action(\"go\", \"Go\", nothing)\n" + PAGE + "        with ui.rows(\"m\", cur=\"cur\"):\n"
            "            ui.link(\"go\", label=\"{.id}\")\n", 9),
    "A03": (H + "s = ui.state(n=0)\ndef go(a, b):\n    pass\nui.action(\"go\", \"Go\", go)\n", 5),
    "A08": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"\", nothing)\n", 5),
    "A10": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing)\nui.after(100, \"go\")\n", 6),
    "B01": (H + "s = ui.state(n=\"\")\n" + PAGE + "        ui.label(s.n)\n", 5),
    "N09": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.slot(\"run\")\n", 5),
    "B02": (H + "s = ui.state(n=0)\n" + PAGE + "        s.n = 1\n", 5),
    "B03": (H + NOTHING + "s = ui.state(n=0)\n" + PAGE + "        ui.hook(\"late\", nothing)\n", 7),
    "C01": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"x\", shown=\"{n}\")\n", 5),
    "C02": (H + "s = ui.state(a=False, b=False, c=False)\n" + PAGE
            + "        ui.label(\"x\", shown=\"a && b || c\")\n", 5),
    "C03": (H + "s = ui.state(a=False, b=False, c=False)\n" + PAGE
            + "        ui.label(\"x\", shown=\"a && (b || c)\")\n", 5),
    "E01": (H + "s = ui.state(e=ui.enum(\"a\", \"b\"))\n", 2),
    "E02": (H + "s = ui.state(e=ui.enum(\"a\", \"b\", init=\"c\"))\n", 2),
    "E03": (H + "s = ui.state(e=ui.enum(\"a\", init=\"a\"))\n", 2),
    "H01": (H + NOTHING + "s = ui.state(n=0)\nui.hook(\"tick\", nothing)\n" + PAGE + "        ui.link(\"tick\")\n", 8),
    "K02": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, keys=[\"v\"])\n"
            "ui.action(\"stop\", \"Stop\", nothing, keys=[\"v\"])\n", 6),
    "I02": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, icon=3)\n", 5),
    "K03": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, keys=[\"ctrl+shift+x\"])\n", 5),
    "K04": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, keys=[\"q\"])\n", 5),
    "N01": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"x\", nope=1)\n", 5),
    "N02": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing)\n" + PAGE
            + "        ui.link(\"go\")\n        ui.link(\"go\")\n", 9),
    "N04": (H + NOTHING + "s = ui.state(n=0)\nui.hook(\"moved\", nothing, takes=\"change\")\n", 5),
    "N06": (H + "s = ui.state(a=False)\n" + PAGE + "        ui.label(\"x\")\n"
            "        with ui.popover(\"more\", shown=\"a\", anchor=\"nope\"):\n            ui.label(\"y\")\n", 6),
    "O01": (H + NOTHING + "s = ui.state(a=False)\nui.action(\"go\", \"Go\", nothing, when=\"a\")\n", 5),
    "O02": (H + NOTHING + "s = ui.state(a=False)\nui.action(\"go\", \"Go\", nothing, off=\"grey\")\n", 5),
    "S01": (H + "s = ui.state(n=0)\nx = s.nope\n", 3),
    "S03": (H + "s = ui.state(m=ui.model(key=\"id\", id=\"\", label=\"\"))\ndef pick(row):\n"
            "    row.label = \"x\"\nui.action(\"pick\", \"Pick\", pick, takes=\"row\")\n", 4),
    "S07": (H + "s = ui.state(m=ui.model(key=\"id\", name=\"\"))\n", 2),
    "S11": (H + "s = ui.state(cur=ui.row_of(\"nets\"))\n", 2),
    "S13": (H + "s = ui.state(pick=None)\n", 2),
    "T01": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"{n|nope}\")\n", 5),
    "T02": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"{nope}\")\n", 5),
    "T03": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.toggle(\"On\", \"n\")\n", 5),
    "T04": (H + "s = ui.state(e=ui.enum(\"a\", \"b\", init=\"a\"))\nui.labels(\"L\", {\"a\": \"A\"})\n" + PAGE
            + "        ui.label(\"{e|map L}\")\n", 6),
    "T05": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"{.x}\")\n", 5),
    "U02": (H + NOTHING + "s = ui.state(go=0)\nui.action(\"go\", \"Go\", nothing)\n", 5),
    "D01": (H + "s = ui.state(n=0)\nui.app(\"T\", icon=\"calc\")\nui.app(\"T2\", icon=\"calc\")\n", 4),
    "D02": (H + "s = ui.state(n=0)\nui.app(\"T\", icon=\"calc\", size=3)\n", 3),
    "A09": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, takes=\"all\")\n", 5),
    "G01": (H + "s = ui.state(n=0)\nui.derive(\"x\", cond=\"x\")\n", 3),
    "H03": (H + NOTHING + "s = ui.state(n=0)\nui.hook(\"tick\", nothing, hint=\"Tick\")\n", 5),
    "K01": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, keys=[\"role:home\"])\n", 5),
    "O04": (H + "s = ui.state(a=False)\n" + PAGE + "        ui.label(\"x\", when=\"a\")\n", 5),
    "N03": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing)\n" + PAGE
            + "        with ui.group(\"g\"):\n            ui.item(\"go\")\n", 9),
    "P02": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"x\")\n"
            "ui.action(\"open\", \"Open\", None, push=build, takes=\"row\")\n", 6),
    "P03": (H + NOTHING + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"x\")\n"
            "ui.action(\"open\", \"Open\", nothing, push=build)\n", 8),
    "P04": (H + "s = ui.state(n=0)\ndef build():\n    with ui.page(\"P\", arg=\"n\"):\n        ui.label(\"x\")\n", 4),
    "S05": (H + "s = ui.state(m=ui.model(key=\"id\", id=\"\"))\ndef go():\n"
            "    s.m = [{\"id\": \"a\"}, {\"id\": \"a\"}]\nui.action(\"go\", \"Go\", go)\n", 4),
    "S09": (H + "s = ui.state(a=False)\nui.derive(\"big\", cond=\"!a\")\ndef go():\n    s.big = True\n"
            "ui.action(\"go\", \"Go\", go)\n", 5),
    "A07": (H + "def go(row):\n    pass\n"
            "s = ui.state(m=ui.model(key=\"id\", id=\"\"), n=ui.model(key=\"id\", id=\"\"), cur=ui.row_of(\"m\"))\n"
            "ui.action(\"go\", \"Go\", go, takes=\"row\", row=\"cur\", off=\"grey\")\n" + PAGE
            + "        with ui.rows(\"n\"):\n            ui.link(\"go\", label=\"{.id}\")\n", 9),
    "W02": (H + NOTHING + "s = ui.state(busy=False)\nui.work(\"w\", nothing, \"busy\", budget=99)\n", 5),
    "N07": (H + "s = ui.state(d=ui.doc(\"\"))\n" + PAGE + "        with ui.panes(\"row\"):\n"
            "            with ui.pane(\"a\", grow=True):\n                ui.text_editor(\"d\")\n"
            "            with ui.pane(\"b\", grow=True):\n                ui.label(\"b\")\n", 5),
    "W01": (H + "s = ui.state(t=\"\")\ndef go(row):\n    pass\nui.action(\"go\", \"Go\", go, takes=\"row\")\n"
            + PAGE + "        ui.field(\"T\", \"t\", on=\"go\")\n", 8),
}

# codes both layers raise that have no pair here, and why
NO_PAIR = {
    "R01": "raised by a canvas's draw, which no checker run draws; cased in tests/test_uitree_c_reads.py",
    "P05": "raised by a handler's ui.pop() on the first page, which no checker run fires; cased in "
           "tests/test_uitree_codes.py (Python) and tests/test_uitree_lua.py (Lua)",
    "U08": "raised at a frame where a key reaches two shown units' actions, which no checker run "
           "draws; cased in tests/test_uitree_c_text_editor.py (Python) and tests/test_uitree_lua.py (Lua)",
    "N10": "raised at a frame that draws more than a page holds, which no checker run draws; cased in "
           "tests/test_uitree_overfull.py (Python, Lua and compiled)",
    "N08": "raised at a frame after a handler's ui.focus, which no checker run fires; cased in "
           "tests/test_uitree_c_run_codes.py (Python) and tests/test_uitree_lua.py (Lua)",
    "D04": "Lua's checker raises it for a cart with no app declaration; Python's at hosting "
           "(uitree_app.app_layer with no title), which its checker never reaches: a Python module "
           "is not an app until something hosts it",
    "P01": "Python's checker raises it for a module with no page function, Lua's for a push naming no page: "
           "Python pages are functions, not names (L2)",
    "S02": "Lua raises it at run (ui._fire), Python's checker reads it from a literal write; one mistake, "
           "two stages: paired when a Python run case exists",
    "S04": "Lua raises it at run for a record's field; Python's at run for a row's: no shared spelling yet",
    "S06": "Python raises it for a write from a draw or a service; Lua for a top-level write: no shared "
           "mistake yet",
    "E00": "what an engine does not draw: both layers raise it at a page's run on the engine that lacks the "
           "kind (Lua's cased on the console in tests/test_uitree_lua.py), never in a checker run, which "
           "draws nothing",
}


def shared():
    t = set(K.TABLE["codes"])
    return sorted(K._codes(K.PY_FILES) & K._codes(K.LUA_FILES) & t)


def test_every_shared_code_has_a_pair_or_a_reason():
    lua = {c.split()[0] for c in L.CASES}
    for code in shared():
        assert code in NO_PAIR or (code in PY and code in lua), code
    assert not set(NO_PAIR) & set(PY)


ONE_LINE = re.compile(r"^error\[[A-Z]\d\d\] [^:\s]+:\d+: .+; fix: .+$")


@pytest.mark.parametrize("code", sorted(PY))
def test_python_reports_the_mistake_at_its_line(code, tmp_path):
    import uitree_check
    src, line = PY[code]
    path = tmp_path / ("m_%s.py" % code.lower())
    path.write_text(src)
    r = uitree_check.check(str(path))
    got = [(e.code, e.where[1]) for e in r.errors]
    assert (code, line) in got, "%s:%d not in %r\n%s" % (code, line, got, r.text())
    for e in r.errors:
        assert ONE_LINE.match(e.text()), e.text()


@pytest.mark.parametrize("code", sorted(PY))
def test_lua_reports_the_mistake_at_its_line(code, tmp_path):
    main, line, fire = L.CASES[code]
    d = L._cart(str(tmp_path), "case", main, {"fire.lua": fire} if fire else None)
    errors = [e for e in lua_checker.check(d, after=["fire.lua"] if fire else ()) if e.startswith("error[")]
    where = "load" if line == "load" else "main.lua:%d" % line
    assert any(e.startswith("error[%s] %s:" % (code, where)) for e in errors), errors
    for e in errors:
        assert ONE_LINE.match(e), e


# code: (app.py, the line its error names): the codes the Python layer alone raises (Lua has no
# docs or typed source to read), each at its line
PY_ONLY = {
    "S08": (H + "s = ui.state(n=0)\ndef go():\n    if s.n == None:\n        pass\nui.action(\"go\", \"Go\", go)\n", 4),
    "S12": (H + "s = ui.state(d=ui.doc(\"\", lang=\"cobol\"))\n", 2),
    "T06": (H + "s = ui.state(e=ui.enum(\"a\", \"b\", init=\"a\"))\ndef go():\n    if s.e:\n        pass\n"
            "ui.action(\"go\", \"Go\", go)\n", 4),
}


@pytest.mark.parametrize("code", sorted(PY_ONLY))
def test_python_reports_its_own_mistake_at_its_line(code, tmp_path):
    import uitree_check
    src, line = PY_ONLY[code]
    path = tmp_path / ("m_%s.py" % code.lower())
    path.write_text(src)
    got = [(e.code, e.where[1]) for e in uitree_check.check(str(path)).errors]
    assert (code, line) in got, "%s:%d not in %r" % (code, line, got)


# a word or an option near one the contract names: the engine's fix names it, on both layers
NEAR = {
    "option": (H + NOTHING + "s = ui.state(n=0)\nui.action(\"go\", \"Go\", nothing, hnit=\"x\")\n",
               'ui.action("go", "Go", function() end, { hnit = "x" })' + L.PAGE, "did you mean 'unit' or 'hint'?"),
    "word": (H + "s = ui.state(n=0)\n" + PAGE + "        ui.label(\"x\", align=\"centre\")\n",
             'ui.page("p", function() ui.label("x", { align = "centre" }) end)\n', "did you mean 'center'?"),
}


@pytest.mark.parametrize("kind", ('tabs("e"', 'seg("E", "e"'))
def test_a_label_table_written_in_place_is_answered_with_its_fix(kind, tmp_path):
    import uitree_check
    path = tmp_path / "m_labels.py"
    path.write_text(H + "s = ui.state(e=ui.enum(\"a\", \"b\", init=\"a\"))\n" + PAGE
                    + "        ui.%s, labels={\"a\": \"A\", \"b\": \"B\"})\n" % kind)
    (e,) = uitree_check.check(str(path)).errors
    assert e.code == "T02" and e.where[1] == 5 and ONE_LINE.match(e.text()), e.text()


@pytest.mark.parametrize("what", sorted(NEAR))
def test_a_near_word_is_named_on_both_layers(what, tmp_path):
    import uitree_check
    py, lua, fix = NEAR[what]
    path = tmp_path / "m_near.py"
    path.write_text(py)
    assert any(fix in e.text() for e in uitree_check.check(str(path)).errors)
    d = L._cart(str(tmp_path), "near", L.APP + lua)
    assert any(fix in e for e in lua_checker.check(d)), lua_checker.check(d)


# A state a site's prop names, of the wrong type (T03) or none (S01): the engine's rule at
# lowering (moy_uitree.c's site_state), the same code at the same line on both layers.
M = "s = ui.state(m=ui.model(key=\"id\", id=\"\"), o=ui.model(key=\"id\", id=\"\"), at=ui.row_of(\"o\"), n=0, q=\"\")\n"
ML = 'local s = ui.state { m = ui.model { key = "id", id = "" }, n = 0, q = "" }\n'
SITES = {
    "rows cur=": ("T03", PAGE + "        with ui.rows(\"m\", cur=\"n\"):\n            ui.label(\"{.id}\")\n",
                  'ui.page("p", function() ui.rows("m", { cur = "n" }, function() ui.label("{.id}") end) end)\n'),
    "rows current=": ("T03", PAGE + "        with ui.rows(\"m\", current=\"n\"):\n            ui.label(\"{.id}\")\n",
                      'ui.page("p", function() ui.rows("m", { current = "n" }, function() ui.label("{.id}") end) end)\n'),
    "rows filter=": ("S01", PAGE + "        with ui.rows(\"m\", filter=\"nope\"):\n            ui.label(\"{.id}\")\n",
                     'ui.page("p", function() ui.rows("m", { filter = "nope" }, function() ui.label("{.id}") end) end)\n'),
}


@pytest.mark.parametrize("site", sorted(SITES))
def test_a_sites_state_of_another_type_is_the_engines_on_both_layers(site, tmp_path):
    import uitree_check
    code, py, lua = SITES[site]
    path = tmp_path / "m_site.py"
    path.write_text(H + M + py)
    got = [(e.code, e.where[1]) for e in uitree_check.check(str(path)).errors]
    assert (code, 5) in got, (site, got)
    d = L._cart(str(tmp_path), "site", L.APP + ML + lua)
    errors = lua_checker.check(d)
    assert any(e.startswith("error[%s] main.lua:3:" % code) for e in errors), (site, errors)


A = ("s = ui.state(a=False, e=ui.enum(\"one\", \"two\", init=\"one\"), at=ui.row_of(\"m\"),\n"
     "             m=ui.model(key=\"id\", id=\"\", n=0, on=False), b=False)\n"
     "ui.labels(\"L\", {\"one\": \"One\", \"two\": \"Two\"})\n")


@pytest.mark.parametrize("anchor, ok", [
    ("b", True), ("e", True), ("e.two", True), ("m.cur", True), ("{@desk?m.cur:b}", True), ("x{at.id}", True), ("row1", True),
    ("e.three", False), ("b.cur", False), ("m.row", False), ("{@desk?b:e.nope}", False)])
def test_an_anchor_names_a_node_or_a_part_it_has(anchor, ok, tmp_path):
    """The engine's as the page is built (moy_uitree.c's anchor_ok), at the popover's line: a
    choice's branches are each held to it, and a row's key, a template of one or a name no node has
    beside a list, is data (beside none it is N06: `PY`)."""
    import uitree_check
    path = tmp_path / "m_anchor.py"
    path.write_text(H + A + PAGE + "        ui.tabs(\"e\", labels=\"L\")\n        ui.toggle(\"B\", \"b\")\n"
                    "        with ui.rows(\"m\", cur=\"at\"):\n            ui.label(\"{.id}\")\n"
                    "        with ui.popover(\"more\", shown=\"a\", anchor=\"%s\"):\n            ui.label(\"y\")\n" % anchor)
    got = [(e.code, e.where[1]) for e in uitree_check.check(str(path)).errors]
    assert got == ([] if ok else [("N06", 11)])


@pytest.mark.parametrize("control, code", [
    ("ui.toggle(\"T\", \".on\")", None), ("ui.slider(\"S\", \".n\", 0, 9)", None),
    ("ui.toggle(\"T\", \".n\")", "T03"), ("ui.slider(\"S\", \".on\", 0, 9)", "T03"),
    ("ui.seg(\"G\", \".on\", text=\"{.id}\")", "T03"), ("ui.toggle(\"T\", \".id\")", "T03"),
    ("ui.toggle(\"T\", \".nope\")", "T02")])
def test_a_control_on_a_rows_field_is_held_to_its_type(control, code, tmp_path):
    """The engine's as the page is built (moy_uitree.c's row_field)."""
    import uitree_check
    path = tmp_path / "m_field.py"
    path.write_text(H + A + PAGE + "        with ui.rows(\"m\"):\n            %s\n" % control)
    got = [(e.code, e.where[1]) for e in uitree_check.check(str(path)).errors]
    assert got == ([(code, 8)] if code else [])
    path.write_text(H + A + PAGE + "        %s\n" % control)
    got = [(e.code, e.where[1]) for e in uitree_check.check(str(path)).errors]
    assert got == [("T05", 7)], "outside a list"


def test_a_placed_sites_state_of_another_type_is_the_engines(tmp_path):
    """The panes' and the text editor's props: size= an optional int, start= an int,
    focused= an optional text, find= a text, marks= a model of (line, kind, words)."""
    import uitree_check
    head = H + ("s = ui.state(d=ui.doc(\"\"), q=0, mk=ui.model(key=\"line\", line=0), w=0, "
                "f=\"\", st=\"\")\n")
    for body, code in (
            ("        with ui.panes(\"row\", focused=\"f\"):\n", "T03"),
            ("        with ui.panes(\"row\"):\n            with ui.pane(\"a\", size=\"w\", start=10):\n", "T03"),
            ("        with ui.panes(\"row\"):\n            with ui.pane(\"a\", grow=True, start=\"st\"):\n", "T03"),
            ("        ui.text_editor(\"d\", find=\"q\")\n", "T03"),
            ("        ui.text_editor(\"d\", marks=\"mk\")\n", "T03")):
        path = tmp_path / "m_placed.py"
        path.write_text(head + PAGE + body + ("                ui.label(\"x\")\n" if "pane(" in body else
                                              "            ui.label(\"x\")\n" if "panes" in body else ""))
        got = [e.code for e in uitree_check.check(str(path)).errors]
        assert code in got, (body, got)
