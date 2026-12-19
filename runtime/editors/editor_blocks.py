"""The Editor's Blocks tab as a placed `uitree` page, the handheld's and a
desk Editor's Blocks pane alike (docs/media/look_2026-10/EDITOR_LAYOUT.md's
`blocks` pictures): the objects as tabs (the Stage, then each sprite with
scripts or on the stage, as many as the row holds, each with its sprite
before its name) and the last edit's word
at the head's end, or "You levelled up to code!" on a cart that graduated;
the outline of the picked object's scripts as a table whose canvas draws
each row (`look="peek"`: the rows run flat to its foot, the next one cut
there), the blocks stacked with no row between them: a hat in its
category's colour, a statement on a plate with its category's bar,
indented by depth, a body's spine down its blocks to a foot on its last,
its fold chevron where it has blocks and its add chip where it has none,
each slot's value on a pill (the cursor's ringed where keys move it), a
script's "+ add block" under its last block, and while a block moves a
drop row at each place it can land. Under the outline, touch alone has the
foot's tools (add, up, down, move, delete, more) and every other input the
hints of its own keys. Add opens the palette in the outline's place: where
an add goes (I, or a tap, steps it on to the next place: inside the if,
after it), Search, which puts its field in the head's place, and Close
over the categories' rail (Recent first once a block is added, then each
that holds a statement) beside the current one's statements, never a hat
or a reporter; the keys walk the rail and the list as the engine's, A adds,
and a finger adds with one tap. The block actions and the pickers are a
popover's menu; a number slot with a small range (its catalogue
`pick`) opens the number picker, a popover hung under the edited row (over
it where there is no room under): its pad, which the host draws
(`draw_pad`), the number big, a cell a value, ten at most in two rows of
five, and Type a number, the value editor. The value editor types any
other number on a card docked under the outline, which keeps the edited
row in view over it: the slot's words as its caption, its field (the
slot's value its placeholder, the on-screen keyboard's numbers where no
keyboard is in hand), less, more and OK, and where the slot takes an
expression the cart's variables and Use a block on its foot. A colour
slot opens the colour picker on a card docked the same way, the sixteen
colours as cells and the one the focus is on named; a text or a name is
typed into a dialog's field.

`BlockEditorUI` (block_editor_ui.py) is the host, which the handlers and the
rows' draw reach through `uitree_app.env()`: it writes the core's state into
the page's (`sync`), draws the outline's rows (`draw_row`), makes the hints
(`hinted`), filters what is typed (`typed`) and does what the page's
handlers ask over the core (`BlockEditor`). The keys are the host's (up and
down the cursor, left and right the slot, A acts, and the letters and the
pad's chords of `block_editor_ui._HINTS`) but while the menu, a card or a
dialog is up."""
import uitree as ui
import uitree_app

s = ui.state(
    none=False, graduated=False, status="", moving=False, row_h=22,
    objs=ui.model(key="k", k="", name="", icon=""),
    obj=ui.row_of("objs"),
    lines=ui.model(key="k", k="", sig="", on=0),
    at=ui.row_of("lines"),
    menu=False, menu_title="",
    items=ui.model(key="k", k="", label=""),
    asking=False, ask_title="", ask_rule=False, ask_cap="", ask_hint="",
    entry="",
    picking=False, pick_at="", pick_w=0, pad_w=0, pad_h=0,
    hints=ui.model(key="k", k="", keys="", words="", tail=False, spare=False), touch=False,
    adding=False, seeking=False, pal_where="", pal_sizes="28 1*", find="",
    pcats=ui.model(key="k", k="", label=""), pcat=ui.row_of("pcats"),
    pitems=ui.model(key="k", k="", label=""), pitem=ui.row_of("pitems"),
    valuing=False, val="", val_fresh=False, val_cap="", val_expr=False, val_more=False, val_more_word="",
    val_vars=ui.model(key="k", k="", name=""),
    coloring=False, col=0, col_name="",
)

# The number picker's cells: two rows of five.
PICK_CELLS = 10

# The foot's tools under a finger: (action, its word, icon, its word shown).
# The value card's number pad: its keys in two rows of six, each the character it types
# (the sign key turns the number's sign).
PAD = ("1", "2", "3", "4", "5", "\u00b1", "6", "7", "8", "9", "0", ".")
TOOLS = (("add", "Add", "new", True), ("up", "Up", "arrow_up", False),
         ("down", "Down", "arrow_down", False), ("move", "Move", "pan", True),
         ("delete", "Delete", "del", False), ("more", "More", "more", False))


def sync(vals):
    """The host's values: (no program, graduated, the status word, the
    objects' tabs, the picked one's key, the outline's rows, the cursor's
    row, a block moving, the menu up, its title, its items, the one it
    opens on, a row's height in pixels); a model None where it is as the
    host wrote it last."""
    (s.none, s.graduated, s.status, objs, obj, lines, at, s.moving, menu, s.menu_title,
     items, sel, s.row_h) = vals
    if objs is not None:
        s.objs = objs
    if s.obj != obj:
        s.obj = obj
    if lines is not None:
        s.lines = lines
    if s.at != at:
        s.at = at
    s.menu = menu
    if items is not None:
        s.items = items
        if menu and items:
            ui.focus(items[sel]["label"])       # a menu opens on its host's row (its id its text)


def iconed(pics):
    """The objects' pictures to put, `(key, render)` each (their sprites),
    before the tabs name them."""
    for key, render in pics:
        ui.pictures.put(key, render=render, clear=True)


def marked(vals):
    """The host's cursor moved: (the row it left, the row it is on, its
    slot + 1): each row's `on`, so the two draw again."""
    was, now, on = vals
    if was and was != now and s.lines.get(was) is not None:
        s.lines.update(was, on=0)
    if now:
        s.lines.update(now, on=on)
    if s.at != now:
        s.at = now


def ask(vals):
    """A dialog up: (its title, the name rule shown, the field's caption,
    its placeholder)."""
    s.ask_title, s.ask_rule, s.ask_cap, s.ask_hint = vals
    s.entry = ""
    s.asking = True
    ui.focus("entry")


def asked():
    """The dialog let go by its host."""
    s.asking = False


def hinted(vals):
    """The keys' hints the host made for the input in use and what the
    outline is doing (one row a hint), and whether that input is touch
    alone, which has the foot's tools instead."""
    s.hints, s.touch = vals




def valued(vals):
    """The value editor up, its card under the outline: (the slot's
    caption, the field's text and whether it is picked whole, whether a
    variable or a block can go in it, the variables offered on its foot,
    the word of the button that lists them all, or "" where the foot holds
    them all)."""
    (s.val_cap, (s.val, s.val_fresh), s.val_expr, vars_, more) = vals
    s.val_vars = vars_
    s.val_more = bool(more)
    s.val_more_word = more
    s.valuing = True
    ui.focus("val_key/1")


def val_text(vals):
    """The host's value text and whether it is still picked whole, after a
    key of the editor's own changed it."""
    s.val, s.val_fresh = vals


def unvalued():
    s.valuing = False


def colored(vals):
    """The colour picker up, its card under the outline: (the slot's
    colour, its name)."""
    s.col, s.col_name = vals
    s.coloring = True
    ui.focus("col")


def uncolored():
    s.coloring = False


def col_named(name):
    s.col_name = name


def picker(vals):
    """The number picker up: (the edited row's rect, "X Y W H" where its
    canvas drew it, the card's width, its pad's width and height in
    pixels)."""
    s.pick_at, s.pick_w, s.pad_w, s.pad_h = vals
    s.picking = True
    ui.focus("pick_pad")


def unpicked():
    """The number picker let go by its host."""
    s.picking = False


def _draw_pad(cv, x, y, w, h):
    uitree_app.env().draw_pad(cv, x, y, w, h)


def pad_keys(i):
    return uitree_app.env().pad_keys(i)


def pad_press(ev):
    uitree_app.env().pad_pointer(ev.kind, ev.x, ev.y)


def pick_back():
    uitree_app.env().pick_close()


def typed():
    got = uitree_app.env().typed(s.entry)
    if got != s.entry:
        s.entry = got


def picked(row):
    uitree_app.env().pick_row(int(row.k))


def opened(row):
    uitree_app.env().open_row(int(row.k))


def chose():
    uitree_app.env().pick_object(s.obj)


def pick(row):
    uitree_app.env().menu_pick(int(row.k))


def menu_back():
    uitree_app.env().menu_back()


def _done(how):
    s.asking = False
    uitree_app.env().ask_done(how, s.entry)


def ok():
    _done("ok")


def cancel():
    _done("cancel")


def paletted(vals):
    """The palette up: (where an add goes, its head's, rail's and hints'
    heights, the categories, the current one, its statements)."""
    s.pal_where, s.pal_sizes, cats, s.pcat, items = vals
    s.pcats = cats
    s.pitems = items
    s.pitem = "0" if items else ""
    s.adding = True
    s.seeking = False
    if not s.touch:
        ui.focus("pitems")          # the keys on the list (a finger takes either)


def unpaletted():
    s.adding = False
    s.seeking = False


def pal_listed(vals):
    """The palette's statements again: (its category, its rows)."""
    s.pcat, items = vals
    s.pitems = items
    s.pitem = "0" if items else ""


def pal_placed(word):
    s.pal_where = word


def pal_tapped(row):
    """A statement picked: under touch, where only a finger picks one, a
    tap adds it (the keys walk the list, and A adds)."""
    if s.touch:
        _pal("add", row.k)


def pal_open(row):
    """A category opened (a tap, A): its statements, the keys on them."""
    _pal("cat", row.k)
    ui.focus("pitems")


def pal_seek():
    s.find = ""
    s.seeking = True
    ui.focus("find")


def pal_unseek():
    s.seeking = False
    uitree_app.env().pal("find", None)
    ui.focus("pitems")


def _pal(verb, arg=None):
    uitree_app.env().pal(verb, arg)


def _val(verb, arg):
    uitree_app.env().val(verb, arg)


def _do(verb):
    uitree_app.env().act(verb)


ui.hook("sync", sync, takes="arg")
ui.hook("marked", marked, takes="arg")
ui.hook("iconed", iconed, takes="arg")
ui.hook("ask", ask, takes="arg")
ui.hook("asked", asked)
ui.hook("hinted", hinted, takes="arg")
ui.derive("carded", cond="valuing || coloring")     # a value's card is up under the outline
ui.hook("typed", typed)
ui.hook("picker", picker, takes="arg")
ui.hook("valued", valued, takes="arg")
ui.hook("val_text", val_text, takes="arg")
ui.hook("unvalued", unvalued)
ui.hook("paletted", paletted, takes="arg")
ui.hook("unpaletted", unpaletted)
ui.hook("pal_listed", pal_listed, takes="arg")
ui.hook("pal_placed", pal_placed, takes="arg")
ui.hook("pal_seek", pal_seek)
ui.hook("pal_cat", lambda row: _pal("cat", row.k), takes="row")
ui.hook("pal_found", lambda: _pal("find", s.find))
ui.hook("pal_tapped", pal_tapped, takes="row")
ui.action("pal_add", "Add", lambda row: _pal("add", row.k), takes="row")
ui.action("pal_open", "Open", pal_open, takes="row")
ui.action("pal_go", "Where", lambda: _pal("where"))
ui.action("pal_find", "Search", pal_seek)
ui.action("pal_unseek", "Back", pal_unseek)
ui.action("pal_close", "Close", lambda: _pal("close"))
ui.hook("colored", colored, takes="arg")
ui.hook("uncolored", uncolored)
ui.hook("col_named", col_named, takes="arg")
ui.hook("val_typed", lambda: _val("typed", s.val))
ui.action("val_minus", "Less", lambda: _val("bump", -1))
ui.action("val_plus", "More", lambda: _val("bump", 1))
ui.action("val_ok", "OK", lambda: _val("ok", s.val))
ui.action("val_key", "Key", lambda k: _val("key", k), takes="arg")
# a keyboard's digits, sign, point and Backspace type into the card wherever focus is in it
ui.action("val_type", "Type", lambda ch: _val("key", ch), takes="char", chars="0123456789.-\b",
          when="valuing", off="hide", hint="")
ui.action("val_back", "Back", lambda: _val("cancel", ""))
ui.action("val_var", "Use", lambda row: _val("var", row.name), takes="row")
ui.action("val_vars_all", "Variables", lambda: _val("vars", ""))
ui.action("val_block", "Use a block...", lambda: _val("block", ""))
ui.hook("col_moved", lambda: _val("col_at", s.col))
ui.action("col_pick", "Pick", lambda: _val("col", s.col))
ui.action("col_back", "Back", lambda: _val("cancel", ""))
ui.hook("unpicked", unpicked)
ui.hook("pad_press", pad_press, takes="pointer")
ui.action("pick_back", "Back", pick_back)
ui.hook("picked", picked, takes="row")
ui.hook("opened", opened, takes="row")
ui.hook("chose", chose)
ui.action("pick", "Pick", pick, takes="row")
ui.action("menu_back", "Back", menu_back)
ui.action("ok", "OK", ok)
ui.action("cancel", "Cancel", cancel)
for _a, _w, _i, _l in TOOLS:
    ui.action(_a, _w, (lambda v: lambda: _do(v))(_a), when="!graduated", off="grey")


def _draw_row(cv, x, y, w, h, row):
    uitree_app.env().draw_row(cv, int(row.k), x, y, w, h)


def _draw_pcat(cv, x, y, w, h, row):
    uitree_app.env().draw_pal_cat(cv, row.k, x, y, w, h)


def _draw_pitem(cv, x, y, w, h, row):
    uitree_app.env().draw_pal_item(cv, int(row.k), x, y, w, h)


def _palette():
    """The palette in the outline's place: where an add goes, Search and
    Close over the categories' rail beside the current one's statements;
    Search puts its field in the head's place."""
    with ui.split("col", sizes="{pal_sizes}", gap=0, pad=0, shown="adding"):
        with ui.group(""):
            with ui.row("pal_head", pad=4, gap=4, shown="!seeking"):
                ui.label("Add:", tone="dim", size="text")
                ui.button("pal_go", label="{pal_where}", look="menu")
                ui.label("")
                ui.button("pal_find", icon="search", alone=True)
                ui.button("pal_close", icon="close", alone=True)
            with ui.row("pal_seek", pad=4, gap=4, shown="seeking"):
                ui.field("", "find", max=16, hint="Search blocks", edit="open", changed="pal_found", grow=True)
                ui.button("pal_unseek", icon="close", alone=True)
        with ui.split("row", sizes=(84, "1*"), gap=2, pad=0):
            with ui.group(""):
                with ui.table("pcats", cur="pcat", row="{row_h}", changed="pal_cat", on="pal_open"):
                    ui.canvas("pcat_row", _draw_pcat)
            with ui.group(""):
                with ui.table("pitems", cur="pitem", row="{row_h}", changed="pal_tapped", on="pal_add",
                              empty="No blocks match"):
                    ui.canvas("pitem_row", _draw_pitem)
        with ui.row("pal_keys", pad=4, shown="!touch"):
            ui.hints("hints", keys="{.keys}", label="{.words}", tail=".tail", drop=".spare")


def blocks_page():
    with ui.page(""):
        ui.empty("No blocks", icon="blocks", lines=["This cart has no program to show"], shown="none")
        with ui.row("head", pad=4, gap=8, shown="!none && !adding"):
            ui.tabs("obj", text="{.name}", icons="{.icon}", on="chose", shown="!graduated")
            ui.label("You levelled up to code!", tone="value", shown="graduated")
            ui.label("{status}", tone="dim", align="end", shown="status && !graduated")
        with ui.row("body", grow=True, shown="!none && !adding"):
            with ui.table("lines", cur="at", row="{row_h}", changed="picked", on="opened", look="peek"):
                ui.canvas("line", _draw_row)
        with ui.group("", look="card", close="val_back", shown="valuing && !adding"):
            with ui.row("val_head", gap=3):
                ui.label("{val_cap}", tone="dim", size="text")
                ui.field("", "val", max=12, keys="number", hint="0", selected="val_fresh", on="val_ok",
                         changed="val_typed", grow=True)
                ui.button("val_minus", icon="minus", alone=True)
                ui.button("val_plus", icon="plus", alone=True)
                ui.button("val_key", icon="backspace", label="", arg="\b")
                ui.button("val_ok", kind="primary")
            with ui.grid(6, 2, gap=3, pad=0):
                for k in PAD:
                    ui.button("val_key", label=k, arg=k)
            with ui.row("val_foot", gap=3, shown="val_expr"):
                with ui.rows("val_vars", dir="row"):
                    ui.button("val_var", label="{.name}")
                ui.button("val_vars_all", label="{val_more_word}", shown="val_more")
                ui.button("val_block", icon="blocks", grow=True)
        with ui.group("", look="card", close="col_back", shown="coloring && !adding"):
            ui.cells("col", first=0, count=16, cols=8, side=20, on="col_moved", pick="col_pick")
            ui.label("{col_name}", tone="dim", align="center")
        _palette()
        ui.rule(shown="!none && !adding")
        with ui.row("foot", pad=4, gap=4, shown="!none && touch && !adding && !carded"):
            for a, _w, icon, worded in TOOLS:
                if a == "move":
                    ui.button(a, kind="bar", grow=True, marked="moving")
                elif worded:
                    ui.button(a, icon=icon, kind="bar", grow=True)
                else:
                    ui.button(a, icon=icon, kind="bar", alone=True, grow=True)
        with ui.row("card_foot", pad=4, shown="!none && touch && carded && !adding"):
            ui.button("val_back", label="Cancel", kind="bar")
        with ui.row("keys", pad=4, shown="!none && !touch && !adding"):
            ui.hints("hints", keys="{.keys}", label="{.words}", tail=".tail", drop=".spare")
        with ui.popover("menu_pop", anchor="lines", w=220, close="menu_back", shown="menu"):
            with ui.menu("{menu_title}"):
                with ui.rows("items"):
                    ui.item("pick", label="{.label}")
        with ui.popover("num_pop", anchor="lines", at="{pick_at}", w="{pick_w}", close="pick_back",
                        shown="picking"):
            ui.canvas("pick_pad", _draw_pad, w="{pad_w}", h="{pad_h}", keys=pad_keys,
                      pointer="pad_press", mark=False, hint="Pick")
        with ui.dialog("{ask_title}", ["cancel", "ok"], kind="primary", look="keys", shown="asking"):
            ui.label("Use letters, numbers and underscores.", tone="dim", wrap="word", lines=2,
                     shown="ask_rule")
            ui.field("{ask_cap}", "entry", max=24, on="ok", changed="typed", hint="{ask_hint}", edit="open")
