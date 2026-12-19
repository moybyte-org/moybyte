"""The Editor's Blocks tab as a placed `uitree` page, the handheld's and a
desk Editor's Blocks pane alike (docs/media/look_2026-10/EDITOR_LAYOUT.md's
`blocks` pictures): the objects as tabs (the Stage, then each sprite with
scripts or on the stage, as many as the row holds) and the last edit's word
at the head's end, or "You levelled up to code!" on a cart that graduated;
the outline of the picked object's scripts as a table whose canvas draws
each row, the blocks stacked with no row between them: a hat in its
category's colour, a statement on a plate with its category's bar,
indented by depth, a body's spine down its blocks to a foot on its last,
its fold chevron where it has blocks and its add chip where it has none,
each slot's value on a pill (the cursor's ringed where keys move it), a
script's "+ add block" under its last block, and while a block moves a
drop row at each place it can land. Under the outline, touch alone has the
foot's tools (add, up, down, move, delete, more) and every other input the
hints of its own keys. The insert menu, the block actions and the pickers
are a popover's menu; a number slot with a small range (its catalogue
`pick`) opens the number picker, a popover hung under the edited row (over
it where there is no room under): its pad, which the host draws
(`draw_pad`), the number big, a cell a value, ten at most in two rows of
five, and Type a number, the keypad; a number, a text or a name is typed
into a dialog's field, with Use a block where the slot takes one.

`BlockEditorUI` (block_editor_ui.py) is the host, which the handlers and the
rows' draw reach through `uitree_app.env()`: it writes the core's state into
the page's (`sync`), draws the outline's rows (`draw_row`), makes the hints
(`hinted`), filters what is typed (`typed`) and does what the page's
handlers ask over the core (`BlockEditor`). The keys are the host's (up and
down the cursor, left and right the slot, A acts, and the letters and the
pad's chords of `block_editor_ui._HINTS`) but while the menu or a dialog is
up."""
import uitree as ui
import uitree_app

s = ui.state(
    none=False, graduated=False, status="", moving=False, row_h=22,
    objs=ui.model(key="k", k="", name=""),
    obj=ui.row_of("objs"),
    lines=ui.model(key="k", k="", sig="", on=0),
    at=ui.row_of("lines"),
    menu=False, menu_title="",
    items=ui.model(key="k", k="", label=""),
    asking=False, ask_title="", ask_rule=False, ask_cap="", ask_hint="", to_block=False,
    entry="",
    picking=False, pick_at="", pick_w=0, pad_w=0, pad_h=0,
    hints=ui.model(key="k", k="", keys="", words="", tail=False, spare=False), touch=False,
)

# The number picker's cells: two rows of five.
PICK_CELLS = 10

# The foot's tools under a finger: (action, its word, icon, its word shown).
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
    its placeholder, Use a block offered)."""
    s.ask_title, s.ask_rule, s.ask_cap, s.ask_hint, s.to_block = vals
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


def use_block():
    _done("block")


def _do(verb):
    uitree_app.env().act(verb)


ui.hook("sync", sync, takes="arg")
ui.hook("marked", marked, takes="arg")
ui.hook("ask", ask, takes="arg")
ui.hook("asked", asked)
ui.hook("hinted", hinted, takes="arg")
ui.hook("typed", typed)
ui.hook("picker", picker, takes="arg")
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
ui.action("use_block", "Use a block", use_block)
for _a, _w, _i, _l in TOOLS:
    ui.action(_a, _w, (lambda v: lambda: _do(v))(_a), when="!graduated", off="grey")


def _draw_row(cv, x, y, w, h, row):
    uitree_app.env().draw_row(cv, int(row.k), x, y, w, h)


def blocks_page():
    with ui.page(""):
        ui.empty("No blocks", icon="blocks", lines=["This cart has no program to show"], shown="none")
        with ui.row("head", pad=4, gap=8, shown="!none"):
            ui.tabs("obj", text="{.name}", on="chose", shown="!graduated")
            ui.label("You levelled up to code!", tone="value", shown="graduated")
            ui.label("{status}", tone="dim", align="end", shown="status && !graduated")
        with ui.row("body", grow=True, shown="!none"):
            with ui.table("lines", cur="at", row="{row_h}", changed="picked", on="opened"):
                ui.canvas("line", _draw_row)
        ui.rule(shown="!none")
        with ui.row("foot", pad=4, gap=4, shown="!none && touch"):
            for a, _w, icon, worded in TOOLS:
                if a == "move":
                    ui.button(a, kind="bar", grow=True, marked="moving")
                elif worded:
                    ui.button(a, icon=icon, kind="bar", grow=True)
                else:
                    ui.button(a, icon=icon, kind="bar", alone=True, grow=True)
        with ui.row("keys", pad=4, shown="!none && !touch"):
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
            ui.button("use_block", icon="blocks", shown="to_block")
