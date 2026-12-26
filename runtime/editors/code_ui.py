"""The Editor's Code tab as a `uitree` page: the cart's script in a text
editor over the console's own buffer, its find strip, completion, Go to,
the scripts menu, See why's popover, a status line of fields, and on a
touch glass the tool row and the symbol keys.

The document adopts the console's `CodeEditor` (`ws.editor`) and its undo
journal (`ws.history`'s code bursts): `CodeLayer` (code_layer.py) is the
host that adopts them, routes the keys and the pointer, and writes the
console's values this page shows (`sync`). Config, the theme mode's
JSON view, is `config_page` over the same state."""
import uitree as ui

import layout_base as _lb
import ui_draw as _D

# What the handlers reach: the workstation and the host (a CodeLayer), set
# by the host once.
_ws = [None]
_host = [None]

POPUP_MAX = 8                 # rows a completion or the scripts menu lists
POPUP_HANDHELD = 3            # rows a handheld's completion lists, its words under them
NEW_SCRIPT = "New script"

s = ui.state(
    code=ui.doc("", "python"),
    file="",
    gutter_on=True,
    finding=False, find_q="", find_ci=True,
    over=ui.enum("none", "complete", "goto", "scripts", init="none"),
    cands=ui.model(key="word", word="", kind=""),
    cand=ui.row_of("cands"),
    cand_sig="", cand_doc="", cand_about="",
    call_hint="",
    goto_q="",
    defs=ui.model(key="at", at="", name="", line=0),
    def_at=ui.row_of("defs"),
    scripts=ui.model(key="name", name="", size="", new=False),
    script_at=ui.row_of("scripts"),
    marks=ui.model(key="line", line=0, kind=ui.enum("error", "crash", init="error"), words=""),
    issue=False,
    stopped="",
    read_only=False, ro_words="",
    touch=False, sym_h=22, tools_open=False, select=False,
    full=True,
    note="", noted=False,
)
ui.derive("bare", cond="!finding && over=none && !stopped")     # nothing holds the keys but the code

# where the incremental search re-runs from, and Go to's definitions before
# its filter: handler memory, not shown
_anchor = [None]
_all_defs = []


def _ed():
    return _ws[0].editor


def _lead(line):
    n = 0
    while n < len(line) and line[n] == " ":
        n += 1
    return n


# -- find -----------------------------------------------------------------------

def find():
    """Ctrl+F (the tool row's Find, the desk pane's): the strip opens on
    the caret, where its search re-runs from, or closes."""
    s.over = "none"
    s.finding = not s.finding
    ed = _ed()
    if s.finding and ed is not None:
        _anchor[0] = (ed.row, ed.col)
    ui.focus("find_q" if s.finding else "code")
    _host[0].strip_moved()


def _find_run(forward, reset=False):
    ed = _ed()
    if ed is None or not s.find_q:
        return
    if reset and _anchor[0] is not None:
        # the query changed: the search starts again where find opened, a
        # match starting there taken; the buffer may have shrunk since
        r, c = _anchor[0]
        if r > len(ed.lines) - 1:
            r = len(ed.lines) - 1
        s.code.place(r + 1, min(c, len(ed.lines[r])) + 1)
    s.code.find(s.find_q, forward, reset, not s.find_ci)     # (query, forward, here, case)


def find_live():
    _find_run(True, reset=True)


def find_next():
    """Enter: the next match from the caret."""
    _find_run(True)


def find_prev():
    _find_run(False)


def find_close():
    s.finding = False
    ui.focus("code")
    _host[0].strip_moved()


def case():
    s.find_ci = not s.find_ci
    _find_run(True, reset=True)


# -- completion, Go to, the scripts ----------------------------------------------

class Shown:
    """What a host's completion shows, beside its state (each console's own,
    `CodeLayer.cmp`): its rows' kinds by word, the list they show, the row
    the signature and words are for, the word as typed where it is a row
    (`_list`), and whether the next close is a typed key's that the list
    followed."""

    def __init__(self):
        self.kinds = {}
        self.got = None
        self.about = ""
        self.typed = None
        self.kept = False


def _c():
    return _host[0].cmp


def engine():
    """The host's completion engine (`CodeLayer.engine`)."""
    return _host[0].engine()


def _most():
    return POPUP_MAX if _lb.metric_class() == _lb.DESK else POPUP_HANDHELD


def _list(explicit):
    """The list at the caret, shown, or closed where it holds nothing. A
    key that leaves the list as it was writes nothing (a row's write is a
    page's work, and the T-Deck's frame feels it).

    Tab and Enter take the row the cursor is on, so it starts on a name only
    where that goes on from the letters typed (or the list was asked for):
    over lookalikes alone the word as typed is the first row, and the key on
    it goes to the text (`CodeLayer.handle_input`)."""
    ed = _ed()
    if ed is None or not s.full:
        return
    en = engine()
    got = en.complete(ed.lines, ed.row, ed.col, _host[0].lang(), _most(), explicit)
    c = _c()
    c.typed = None
    if got and not explicit:
        q = en.word_at(ed.lines[ed.row], ed.col, _host[0].lang())[0]
        n = got[0][0]
        if len(n) <= len(q) or not n.lower().startswith(q.lower()):
            c.typed = q
            got = [(q, None)] + got[:_most() - 1]
    if not got:
        if s.over == "complete":
            s.over = "none"
            ui.focus("code")
        c.kinds.clear()
        c.got = None
        return
    if got != c.got or s.over != "complete":
        import code_complete as _cc
        c.got = got
        c.kinds.clear()
        rows = []
        for w, k in got:
            if k is not None:
                c.kinds[w] = k
            rows.append({"word": w, "kind": "as typed" if k is None else _cc.LABEL[k]})
        s.cands = rows
        s.over = "complete"
        s.finding = False
    if s.cand != got[0][0]:
        s.cand = got[0][0]
    if c.about != got[0][0]:
        _about(got[0][0])


def _about(word):
    """The selected row's signature and its line of words, and the two as
    the one line a handheld shows under its list."""
    c = _c()
    c.about = word
    k = c.kinds.get(word)
    if k is None:
        s.cand_sig = s.cand_doc = s.cand_about = ""
        return
    sig, words = engine().info(word, k, _host[0].lang())
    s.cand_sig = sig if sig != word else ""
    s.cand_doc = words
    import code_complete as _cc
    short = _cc.short_sig(s.cand_sig)
    s.cand_about = (words + " \u00b7 " + short) if words and short else words or short


def complete_open():
    """Ctrl+Space (a T-Deck's Sym tapped alone), Ctrl+E or the tools'
    Complete: the list at the caret, an empty word listing every name in scope."""
    engine().end()
    _list(True)


def complete_live():
    """A key typed into the code (the host's, after the key went in): the
    list follows the word, opening as a name or a dot is typed and
    closing where nothing matches."""
    _list(False)


def complete_end():
    """The caret left the word (an arrow across, a tap, a key that is no
    part of a name): the list closes and its session ends."""
    engine().end()
    if s.over == "complete":
        s.over = "none"
        ui.focus("code")


def complete_close():
    """The completion's close (Back, a tap outside it, a typed key): a key
    the list follows has listed already (`complete_live`), and the close
    the engine runs for that key (a popover with no field is left by a
    typed key) keeps it."""
    c = _c()
    if c.kept:
        c.kept = False
        return
    complete_end()


def about(word):
    """The row the list's cursor is on moved (an arrow, the trackball, a
    pad): its signature and words."""
    _about(word)


# The calls being filled in, innermost last: [row, the column of its bracket]
# each (`_take` writes one, `fill_next` steps through it)
_fill = []


def _params(sig):
    """The arguments signature `sig` asks for: its names up to the first
    with a default (or an optional or starred one)."""
    a, b = sig.find("("), sig.rfind(")")
    out = []
    if a < 0 or b < a:
        return out
    for p in sig[a + 1:b].split(","):
        p = p.strip()
        if not p or "=" in p or p[0] in "*[/." or p == "self":
            if out or not p or p != "self":
                break
            continue
        out.append(p)
    return out


def _arg_spans(line, at):
    """The arguments of the call whose bracket is at column `at` of `line`,
    as ([(first column, end)], the closing bracket's column), each without
    its spaces; None where that bracket opens no call closed on the line."""
    if line[at:at + 1] != "(":
        return None
    depth = 0
    quote = None
    start = at + 1
    spans = []
    n = len(line)
    i = at + 1
    while i < n:
        c = line[i]
        if quote:
            if c == quote:
                quote = None
        elif c == '"' or c == "'":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if not depth:
                if c != ")":
                    return None
                spans.append(_trim(line, start, i))
                return spans, i
            depth -= 1
        elif c == "," and not depth:
            spans.append(_trim(line, start, i))
            start = i + 1
        i += 1
    return None


def _trim(line, a, b):
    while a < b and line[a] == " ":
        a += 1
    while b > a and line[b - 1] == " ":
        b -= 1
    return (a, b)


def fill_next():
    """Tab (and Enter, a T-Deck's only such key) in a call's fill-in: the
    argument after the caret's selected, or the caret past the bracket after
    the last, where the fill-in of the call ends and its outer one's goes on.
    False where no fill-in holds the caret (the key is the text's)."""
    ed = _ed()
    while _fill and ed is not None:
        row, at = _fill[-1]
        got = _arg_spans(ed.lines[row], at) if ed.row == row else None
        if got is None or not at < ed.col <= got[1]:
            _fill.pop()             # the caret left it: it is over
            continue
        spans, close = got
        i = 0
        while i + 1 < len(spans) and spans[i + 1][0] <= ed.col:
            i += 1
        if i + 1 < len(spans):
            a, b = spans[i + 1]
            ed.select(row + 1, a + 1, row + 1, b + 1)       # its rows and columns count from 1
        else:
            _fill.pop()
            ed.clear_select()
            ed.col = close + 1
        return True
    return False


def fill_close():
    """`)` typed in a call's fill-in with the caret at its closing bracket:
    the caret steps over the bracket and the fill-in of the call ends. False
    where no fill-in holds the caret there (the key is the text's)."""
    ed = _ed()
    while _fill and ed is not None:
        row, at = _fill[-1]
        got = _arg_spans(ed.lines[row], at) if ed.row == row else None
        if got is None or not at < ed.col <= got[1]:
            _fill.pop()             # the caret left it: it is over
            continue
        if ed.col != got[1] or ed.has_selection():
            return False
        _fill.pop()
        ed.col = got[1] + 1
        return True
    return False


def _take(word):
    """Write `word` over the word at the caret; a call's brackets after a
    function's name: its arguments to fill in, the first selected
    (`fill_next` steps on), or the caret between them where it asks none."""
    ed = _ed()
    k = _c().kinds.get(word)
    s.over = "none"
    ui.focus("code")
    en = engine()
    if ed is None or word == _c().typed:
        en.end()
        return
    s.code.complete(word)
    en.accepted(word)
    lang = _host[0].lang()
    if k is not None and en.callable(word, k, lang):
        line = ed.lines[ed.row]
        if line[ed.col:ed.col + 1] != "(":
            args = _params(en.info(word, k, lang)[0])
            at = ed.col
            s.code.insert("(" + ", ".join(args) + ")")
            if args:
                _fill.append([ed.row, at])
                r = ed.row + 1                  # `select` counts rows and columns from 1
                ed.select(r, at + 2, r, at + 2 + len(args[0]))
            else:
                ed.col = ed.col - 1
    en.end()
    _host[0].hint()


def complete(row):
    _take(row.word)


def complete_cur():
    """Tab in the completion: the row its cursor is on, as Enter takes it."""
    if s.over == "complete" and s.cand:
        _take(s.cand)
    else:
        s.over = "none"
        ui.focus("code")


def set_hint(text):
    s.call_hint = text


def _goto_rows():
    q = s.goto_q.lower()
    rows = [d for d in _all_defs if q in d["name"].lower()]
    return rows[:POPUP_MAX if _lb.metric_class() == _lb.DESK else 6]


def goto_open():
    ed = _ed()
    if ed is None:
        return
    del _all_defs[:]
    for name, row in ed.def_symbols():
        _all_defs.append({"at": str(row + 1), "name": name, "line": row + 1})
    # the selected word, or the one under the caret, where a definition has it
    s.goto_q = ed.caret_word()
    if not _goto_rows():
        s.goto_q = ""
    s.defs = _goto_rows()
    s.finding = False
    s.def_at = ""
    s.over = "goto" if _all_defs else "none"
    if _all_defs:
        ui.focus("goto_q")


def goto_filter():
    s.defs = _goto_rows()


def _go(line):
    ed = _ed()
    if ed is not None:
        ed.goto_row(line - 1, _lead(ed.lines[line - 1]))
    s.over = "none"
    ui.focus("code")


def goto(row):
    _go(row.line)


def goto_pick():
    """Enter in Go to's field: the definition its list has current."""
    rows = [r for r in s.defs if r.at == s.def_at] or list(s.defs)[:1]
    if rows:
        _go(rows[0].line)


def scripts_open():
    """A tap on the bar's Code tab while it is open: the cart's scripts,
    the open one current, New script last where a second one would run;
    a second tap closes it."""
    if s.over == "scripts":
        overlay_close()
        return
    ws = _ws[0]
    names = ws.text.code_sources()
    rows = []
    for n in names:
        size = ws.text.code_source_size(n)
        rows.append({"name": n, "size": ("%.1f KB" % (size / 1024.0)) if size is not None else "",
                     "new": False})
    if _host[0].can_add_script():
        rows.append({"name": NEW_SCRIPT, "size": "", "new": True})
    s.scripts = rows
    s.file = ws.text.code_file_name() or ""
    s.finding = False
    s.over = "scripts" if names else "none"
    if names:
        s.script_at = s.file if s.file in names else names[0]


def open_script(row):
    # closed before the switch: opening another file commits this buffer
    # and builds a new one
    s.over = "none"
    if row.new:
        _host[0].new_script()
    else:
        _ws[0].text.open_code_file(row.name)
    ui.focus("code")


def overlay_close():
    s.over = "none"
    ui.focus("code")


def stop_close():
    _ws[0].crash_popup = None
    s.stopped = ""


# -- the clipboard and the tools (a touch glass's row; the keys' chords) ----------

def select_all():
    s.code.select_all()


def copy():
    s.code.copy()


def cut():
    s.code.cut()


def paste():
    s.code.paste()


def duplicate():
    s.code.duplicate()


def tools():
    s.tools_open = not s.tools_open


def tools_menu():
    """The tools as a menu (`CodeLayer.tools_menu`): the row's More, a
    pad's X, a keyboard's Menu key."""
    _host[0].tools_menu()


def select_mode():
    s.select = not s.select
    ed = _ed()
    if ed is not None:
        ed.select_sticky = s.select
        if s.select:
            ed.begin_select()           # the anchor here: the arrows and a drag extend


def indent():
    s.code.indent()


def outdent():
    s.code.outdent()


def gutter():
    s.gutter_on = not s.gutter_on


def undo():
    _ws[0].history.undo()


def redo():
    _ws[0].history.redo()


def symbol(ev):
    """A symbol key tapped: into the find field while it is open, else
    into the code."""
    if ev.kind != "down":
        return
    syms = _host[0].symbols()
    i = _host[0].symbol_at(ev.x)
    if not 0 <= i < len(syms):
        return
    if s.finding:
        s.find_q = s.find_q + syms[i]
        find_live()
    else:
        s.code.insert(syms[i])
        if syms[i] in "._" or (syms[i] == ":" and _host[0].lang() == "lua"):
            complete_live()         # a dot lists the members, as a typed one does
        else:
            complete_end()


def console(v):
    """The console's values this page shows, handed by the host where they
    moved: (the error's row from 0 or None, its words, See why's text,
    read-only, its words, touch, the Code tab (not Config), Config's note
    and whether it is a note of its own rather than the status)."""
    row, err, stop, ro, ro_words, touch, full, (note, noted) = v
    s.marks = [] if row is None else [{"line": row + 1, "kind": "error", "words": err or ""}]
    s.issue = bool(err)
    s.stopped = stop
    s.read_only = ro
    s.ro_words = ro_words
    s.touch = touch
    s.sym_h = _D.TAP_CTL + 2 if _D.tap_floor() else 22
    s.full = full
    s.note = note
    s.noted = noted


def fresh():
    """A console's Code tab, made: the page as declared (one state a
    process, a console's own from its first frame)."""
    s.finding = False
    s.find_q = ""
    s.find_ci = True
    s.over = "none"
    s.gutter_on = True
    s.tools_open = False
    s.select = False
    s.goto_q = ""


def reset():
    """A fresh buffer: no overlay, no select mode."""
    s.finding = False
    s.over = "none"
    s.select = False


def set_find(q):
    s.find_q = q


def set_case(ci):
    s.find_ci = ci


ui.hook("console", console, takes="arg")
ui.hook("reset", reset)
ui.hook("fresh", fresh)
ui.hook("set_find", set_find, takes="arg")
ui.hook("set_case", set_case, takes="arg")
ui.action("find", "Find", find, keys=("ctrl+f", "role:search"), hint="")
ui.hook("find_live", find_live)
ui.action("find_next", "Next", find_next)
ui.action("find_prev", "Back", find_prev, keys=("shift+enter",), when="finding", off="hide")
ui.action("find_close", "Close", find_close)
ui.action("case", "Match case", case, hint="")
ui.action("complete_open", "Complete", complete_open, keys=("ctrl+e",), when="full", off="hide",
          hint="")
ui.action("complete", "Insert", complete, takes="row", row="cand", off="hide")
ui.hook("complete_cur", complete_cur)
ui.hook("complete_live", complete_live)
ui.hook("complete_end", complete_end)
ui.action("complete_close", "Close", complete_close)
ui.hook("about", about, takes="arg")
ui.hook("set_hint", set_hint, takes="arg")
ui.action("goto_open", "Go to", goto_open, keys=("ctrl+g",), when="full", off="hide", hint="")
ui.hook("goto_filter", goto_filter)
ui.action("goto", "Go", goto, takes="row", row="def_at", off="hide")
ui.action("goto_pick", "Go", goto_pick)
ui.action("open_script", "Open", open_script, takes="row", row="script_at", off="hide")
ui.hook("scripts_open", scripts_open)
ui.action("overlay_close", "Close", overlay_close)
ui.action("stop_close", "Close", stop_close)
ui.action("select_all", "Select all", select_all, keys=("ctrl+a",), hint="")
ui.action("copy", "Copy", copy, keys=("ctrl+c",), hint="")
ui.action("cut", "Cut", cut, keys=("ctrl+x",), hint="")
ui.action("paste", "Paste", paste, keys=("ctrl+v",), hint="")
ui.action("duplicate", "Duplicate line", duplicate, keys=("ctrl+d",), hint="")
ui.action("tools", "Tools", tools, hint="")
ui.action("tools_menu", "More", tools_menu, keys=("role:menu",), when="full", off="hide", hint="")
ui.action("select_mode", "Select", select_mode, hint="")
ui.action("indent", "Indent", indent, hint="")
ui.action("outdent", "Outdent", outdent, hint="")
ui.action("gutter", "Line numbers", gutter, hint="")
ui.action("undo", "Undo", undo, hint="")
ui.action("redo", "Redo", redo, hint="")
ui.hook("symbol", symbol, takes="pointer")


# -- the page ---------------------------------------------------------------------

def _find_strip():
    with ui.row("find_strip", shown="finding", close="find_close"):
        ui.field("", "find_q", 64, changed="find_live", on="find_next", hint="Find", edit="open")
        ui.status("{code.match} of {code.matches}", shown="find_q")
        ui.button("case", label="Aa", marked="!find_ci")
        ui.button("find_prev", icon="arrow_up", alone=True, shown="@desk")
        ui.button("find_next", icon="arrow_down", alone=True, shown="@desk")
        ui.button("find_close", icon="close", alone=True, shown="@desk")


def _stopped():
    with ui.popover("stopped", anchor="code.caret", w="{@desk?560:300}", close="stop_close",
                    shown="stopped"):
        ui.label("Stopped on this line", icon="warn", face="title")
        ui.label("{stopped}", face="mono", wrap="word", lines=4)
        ui.label("Your first edit closes this.", tone="dim", face="ui")


def code_page():
    with ui.page(""):
        ui.label("{ro_words}", wrap="word", lines=2, shown="read_only")
        _find_strip()
        ui.text_editor("code", find="find_q", find_on="finding", marks="marks",
                       gutter="gutter_on", focus=True)
        # a touch glass's tools: completion first, the ones a finger uses
        # most, and More, the rest as a menu (`CodeLayer.tools_menu`)
        with ui.tools("tool_row", shown="touch && tools_open"):
            ui.button("complete_open", label="Complete")
            ui.button("select_mode", icon="select", alone=True, marked="select")
            ui.button("copy", icon="copy", alone=True)
            ui.button("paste", icon="paste", alone=True)
            ui.button("find", icon="find", alone=True, marked="finding")
            ui.button("tools_menu", icon="more", alone=True)
        # a handheld's keys band stands in for the status line while the
        # find strip or an overlay holds the keys: the code keeps its rows
        with ui.row("status_row", shown="@desk || bare"):
            ui.status("{call_hint}", shown="call_hint")
            ui.status("Ln {code.line}, Col {code.col} · {code.lines} lines · "
                      "{issue?1 issue:No issues}", shown="!call_hint")
            ui.button("tools", icon="tools", alone=True, shown="touch", marked="tools_open")
        # a handheld's list is its rows alone, short enough to hang clear of
        # the line being typed; the row it is on is told here, over the keys
        with ui.row("about_row", pad=8, shown="!@desk && over=complete"):
            ui.label("{cand_about}", face="caption", tone="dim")
        ui.canvas("symbols", _draw_symbols, h="{sym_h}", pointer="symbol", shown="touch", ground="surface")
        with ui.popover("complete", anchor="code.word", w="{@desk?300:200}", close="complete_close",
                        shown="over=complete"):
            with ui.rows("cands", cur="cand"):
                ui.link("complete", "{.kind}", label="{.word}")
            ui.label("{cand_sig}", face="mono", wrap="word", lines=2, shown="@desk && cand_sig")
            ui.label("{cand_doc}", tone="dim", face="caption", wrap="word", lines=2, shown="@desk && cand_doc")
        with ui.popover("goto", anchor="{@desk?code.caret:code}", w="{@desk?420:228}", close="overlay_close",
                        shown="over=goto"):
            ui.field("", "goto_q", 32, changed="goto_filter", on="goto_pick", hint="Go to a definition",
                     edit="open")
            with ui.rows("defs", cur="def_at"):
                ui.link("goto", "line {.line}", label="{.name}")
        with ui.popover("scripts", anchor="code", w="{@desk?260:200}", close="overlay_close",
                        shown="over=scripts"):
            with ui.rows("scripts", cur="script_at", current="file"):
                ui.link("open_script", "{.size}", label="{.name}")
        _stopped()


def config_page():
    """Config: the theme's theme.json in the same editor, its status line
    the theme's (`note`)."""
    with ui.page(""):
        _find_strip()
        ui.text_editor("code", find="find_q", find_on="finding", marks="marks",
                       gutter="gutter_on", focus=True)
        with ui.row("status_row"):
            ui.status("{note}", shown="!noted")
            ui.label("{note}", icon="dup", face="caption", tone="value", shown="noted")


def _draw_symbols(cv, x, y, w, h):
    _host[0].draw_symbols(cv, x, y, w, h)
