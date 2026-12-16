# Map (grep -n a name to jump there):
#   show_page           a page and its first step shown (the rail's pick, a deep link)
#   searched            the search field's words: the rail lists the pages that hold them
#   follow              a link in a step's words taken; Back returns (`unlink`)
#   _fit                a step's sizes for its room: the code as tall as its lines, the picture's scale
#   copy_code           a step's code, whole, to the clipboard
#   draw_pic            a step's picture: its code run on the stage, or its frame of the console, scaled into the canvas
#   book_page           the root page: the rail beside the page, or the rail
#   step_page           a page alone, pushed over the rail where one view shows
#   HandbookAppLayer    the app's Layer, and the deep links the Editor opens it with
#   HandbookAppLayer.handle_pointer  a mouse selects in the code; .context takes a word, offers Copy
"""The Handbook (#128, #356; docs/history/handbook_concepts_2026-12/, concept 01 "Companion
Book", the owner's pick 2026-12-06): how to use the console and make a game
here, with no manual and no PC.

Its chapter rail has four parts: Start here (the desk, the home, playing,
the apps, Editor Junior and the Editor, Get Carts, Settings, Wi-Fi,
updates, each board's keys and the Shortcuts page), the part it opens on;
First game (five chapters, each a few minutes and each ending in a game
that runs); Tricks (collisions, damage, sparks, juice, sound); and the Verb
reference, a page per verb of docs/moy_cart_api.md. The pages are
`handbook_book`'s, built from their sources at build time; a step shows its words, its code and its picture,
the picture being that code run (`handbook_book.run`). A search field
over the rail finds pages across the parts by their words
(`handbook_book.Book.find`): while it holds two letters or more the rail
lists what it found, grouped by part, and a part's tab taken clears it.
The code box is as
tall as its snippet where the room allows (`_fit`), and its text is the
Code tab's to take: a read-only text editor (`ui.text_editor` over a
`ui.doc`) a mouse selects in, Ctrl+C copying the selection to the console's
clipboard; a long press or a right click takes the word there and offers
Copy and Copy all; Copy beside the step's heading takes the code whole.

On a desk window wider than tall the rail stands beside the page on the
root page; on a handheld, and in the narrow pane the desk Editor docks it in
(`EditorDesk.book`), the root page is the rail and a page taken opens
alone over it (`step_page`, pushed: Back pops it), paged one step per
screen. The Editor's Help (the desk's "?", a
handheld's system menu row HANDBOOK, F1) opens the page for the tab in
front, and in Code the verb under the caret: `HandbookAppLayer.show` and
`HandbookAppLayer.lookup`, which the Editor calls. Opened so, Back goes
back to the Editor."""

import uitree as ui
import uitree_app
import uitree_editor
import layout_base as _lb
import ui_draw as _ud
from editors_code import TextMouse
from ticks import _ticks_ms
import handbook_book as _hb
from moy_image import Image

PARTS = ("start", "first", "tricks", "verbs")

s = ui.state(
    part=ui.enum(*PARTS, init="start"),
    pages=ui.model(key="id", id="", title="", group="", sub=""),
    sel=ui.row_of("pages"),
    pid="", step_i=0,           # the page on show and its step
    title="", step_h="", words="",
    code=ui.doc("", "python"),  # the step's snippet, read only: selected and copied, never typed into
    copied=False,               # Copy took the whole snippet since the step showed
    has_code=False, has_pic=False, has_prev=False, has_next=False,
    step_word="", pic_gen=0, missing=False,
    stack=False,                # the picture under the code (`_fit`: the room is taller than wide)
    pic_row=False,              # the picture in a row of its own: under the code, or a step with none
    menu=False,                 # the code's Copy menu is open (`code_menu`)
    body="24 1*", code_row="1*",  # the step's split sizes, as `_fit` worked them out for its room
    query="",                   # the search field's words: the rail lists the pages that hold them
    links=ui.model(key="k", k="", to=""),   # the step's links in its words' order: the page each opens
)
ui.app("Handbook", icon="handbook")
# The part tabs' words: beside the rail (a desk window, as narrow as 434
# pixels at the render scale 2), and over it alone.
ui.labels("PARTS", {"start": "Start here", "first": "First game", "tricks": "Tricks",
                    "verbs": "Verb reference"})
ui.labels("PARTS_SHORT", {"start": "Start", "first": "First game", "tricks": "Tricks", "verbs": "Verbs"})
# A found page's group: its part's tab.
_PART_WORD = {"start": "Start here", "first": "First game", "tricks": "Tricks", "verbs": "Verbs"}
ui.derive("two", cond="@desk && @wide")          # the rail beside the page
ui.derive("one", cond="!two")
ui.derive("stepping", cond="two && step_word")

# The page a "?" opens for an Editor tab no chapter names (a chapter's
# `tab=` names the rest).
_TAB_PAGES = {"code": "move", "scene": "v.scene"}

# The line under each row of a part.
_SUBS = {"start": "", "first": "Chapter %d", "tricks": "", "verbs": ""}
# The most pages a search lists, and the fewest letters it looks for.
FOUND_MAX = 40
QUERY_MIN = 2

_book = [None]
_trail = []                     # (page, step) a link was followed from, the last last: what Back returns to
_body = [None, ()]              # (page, its steps) inflated last
_shot = [None, None]             # (key, layer) of the picture drawn last
_img = [None]                    # the step's frame of the console, (w, h), or None
_fresh = [False]                 # a picture new this frame: drawn again on the next (HandbookAppLayer.draw)
_want = [None]                  # (page, deep) the console asked for since the book opened
# [the rail beside the page (the layer's last relayout: desk, wider than
# tall, as @desk && @wide), opened on a page by the Editor: Back past it
# goes back to the Editor]
_mode = [False, False]
# The room the app draws in (w, h in pixels), the font scale, whether it is
# the desk's, and the hints band's height under it as the last frame drew
# it (-1 before one): what `_fit` sizes a step by.
_room = [0, 0, 1, False, -1]


def book():
    if _book[0] is None:
        _book[0] = _hb.Book()
    return _book[0]


def _fill(part):
    b = book()
    rows = []
    n = 0
    for pid in b.pages(part):
        n += 1
        sub = _SUBS[part] % n if "%" in _SUBS[part] else ""
        rows.append({"id": pid, "title": b.title(pid), "group": b.group(pid), "sub": sub})
    s.pages = rows


def search(query):
    """The pages whose words hold `query`, across every part and case
    blind: those whose title holds it first, then the rest, each in the
    book's order; at most FOUND_MAX (`handbook_book.Book.find`)."""
    return book().find(query, FOUND_MAX)


def _found():
    """The rail as the search found it: the matching pages, grouped by
    their part's tab."""
    rows = []
    for pid in search(s.query):
        rows.append({"id": pid, "title": book().title(pid), "group": _PART_WORD[book().kind(pid)],
                     "sub": ""})
    s.pages = rows


def searched():
    """The search field's words moved: the rail lists what they find, or
    the part's pages again once they are fewer than QUERY_MIN letters."""
    if len(s.query.strip()) >= QUERY_MIN:
        _found()
    else:
        _fill(s.part)
    ui.focus("query")       # the rail's cursor, its row gone, would take focus out of the typing


def _steps(pid):
    """Page `pid`'s steps, inflated once while it is the page on show."""
    if _body[0] != pid:
        _body[0], _body[1] = pid, book().body(pid)["s"] if pid else ()
    return _body[1]


def _step(i):
    steps = _steps(s.pid)
    i = max(0, min(i, len(steps) - 1)) if steps else 0
    s.step_i = i
    st = steps[i] if steps else {}
    s.step_h = st.get("h", "")
    words = st.get("p", "")
    for lang, k in (("Python", "py"), ("Lua", "lua")):
        if st.get(k):
            words += ("\n\n" if words else "") + lang + ": " + st[k]
    s.words = words
    s.links = [{"k": str(n), "to": to} for n, to in enumerate(st.get("l", ()))]
    code = st.get("c", "").rstrip("\n")
    s.code.set_text(code)
    s.copied = False
    s.has_code = bool(code)
    _img[0] = None if code else book().picture_size(st.get("img", ""))
    s.has_pic = bool(st.get("pic") and code) or _img[0] is not None
    s.has_prev = i > 0
    s.has_next = i + 1 < len(steps)
    s.step_word = "Step %d of %d" % (i + 1, len(steps)) if len(steps) > 1 else ""
    s.pic_gen += 1
    _fit()


_HEAD = 24              # the step's heading, Copy beside it (a split's size: the desk's pixels, else at the scale)
_STEPPER = 24           # the stepper at its foot
_RAIL = 170             # the rail beside the page
_TABS = 28              # the part tabs over it
_FIELD = 28             # the search field over the rail (a handheld's, _FIELD_HH, at its scale)
_FIELD_HH = 22
_GAP = 6                # between a step's rows and cells (a spacing: pixels at 1x)
_PAD = 8                # a split's pad, round the page's cells


def _fit():
    """A step's sizes for the room (`_room`): its code as tall as its
    lines, up to what leaves its words three lines; its picture at the
    largest whole scale of the stage that fits beside the code (at most
    two fifths of the width), or under it where the room is taller than wide
    (the docked pane, a portrait screen); the words take the rest. A split
    sizes the cells it shows, so the sizes name only those. Worked in
    pixels: a split's sizes count in the desk's pixels and at a handheld's
    scale (`su`), its spacings at the chrome scale (`sc`)."""
    w, h, fs, desk, band = _room
    if not w:
        return
    su = 1 if desk else fs
    sc = _lb.scale(fs)
    if band < 0:
        band = 48 if desk else 22 * sc          # the hints band, before a frame drew it
    aw, ah = 2 * _PAD * sc, 2 * _PAD * sc + band
    if _mode[0]:            # the rail beside, the part tabs over
        aw, ah = aw + _RAIL * su + _GAP * sc, ah + _TABS * su + _GAP * sc
    bw, bh = max(1, w - aw), max(1, h - ah)
    stack = bh > bw
    s.stack = stack
    gap = _GAP * sc
    lh = uitree_editor.mono_metrics()[1] * su
    head, step = _HEAD * su, _STEPPER * su
    foot = step + gap if s.step_word else 0
    sizes = [head]
    pw = 0
    row = False
    if _img[0] is not None:     # a frame of the console: under the heading, the words keep three lines
        sw, sh = _img[0][0] * su, _img[0][1] * su
        room = bh - head - foot - 2 * gap - 3 * lh * 3 // 2
        k = min(bw // sw, room // sh)
        ph = sh * k if k > 0 else max(0, min(bw * sh // sw, room))
        if ph:
            sizes.append(ph)
            row = True
    if s.has_code:
        sw, sh = _hb.STAGE_W * su, _hb.STAGE_H * su
        need = s.code.lines * lh
        room = bh - head - foot - 2 * gap - 3 * lh * 3 // 2    # the code's and the picture's: the words keep three lines
        least = min(need, 3 * lh)
        ph = 0
        if stack and s.has_pic:
            k = min(bw // sw, (room - least - gap) // sh)
            ph = sh * k if k > 0 else max(0, min(bw * sh // sw, room - least - gap))
        elif s.has_pic:
            k = min(bw * 2 // 5 // sw, room // sh)
            pw = sw * k if k > 0 else max(0, min(bw * 2 // 5, room * sw // sh))
            ph = pw * sh // sw
        cap = room - ph - gap if stack and ph else room
        ch = max(least, min(need if stack else max(need, ph), cap))
        ch = (ch + lh - 1) // lh * lh       # whole lines, as the text editor draws them
        if ch > cap and ch > least:
            ch -= lh
        sizes.append(ch)
        if stack and ph:
            sizes.append(ph)
            row = True
    sizes.append(-1)
    if foot:
        sizes.append(step)
    s.pic_row = row
    s.body = " ".join(["1*" if v < 0 else str(v // su) for v in sizes])
    s.code_row = "1* %d" % (pw // su) if pw else "1*"


def show_page(pid, step=0):
    """Page `pid` shown at `step`, its part's rail on show with it."""
    b = book()
    if not b.ok or not b.has(pid):
        return
    part = b.kind(pid)
    if s.part != part and not _searching():
        s.part = part
        _fill(part)
    s.sel = pid
    s.pid = pid
    s.title = b.title(pid)
    _step(step)


def opened():
    b = book()
    s.missing = not b.ok
    _mode[1] = False
    _want[0] = None
    del _trail[:]
    if b.ok:
        if _searching():
            _found()
        else:
            _fill(s.part)
        if not any(r.id == s.sel for r in s.pages) and s.pages:
            s.sel = s.pages[0].id
        show_page(s.sel)


def _go():
    """The deep link asked for, if any: its page, alone where one view
    shows, Back going back to whoever asked."""
    want = _want[0]
    if want is not None and book().has(want[0]):
        show_page(want[0])
        _alone()
        _mode[1] = want[1]


def _alone():
    """The page shown alone, where the rail does not stand beside it."""
    if not _mode[0] and len(ui._NOW.app.pages) < 2:
        ui.push(step_page)


def _searching():
    return len(s.query.strip()) >= QUERY_MIN


def part_changed():
    del _trail[:]
    s.query = ""
    _fill(s.part)
    if s.pages:
        show_page(s.pages[0].id)


def _start():
    s.part = PARTS[0]
    part_changed()


def pick(row):
    """A row taken: its page, in place of the rail where one view shows."""
    _want[0] = None
    del _trail[:]
    show_page(row.id)
    _alone()
    _mode[1] = False


def follow(row):
    """A link in the step's words taken: its page, Back coming back to the
    step it was taken from (`unlink`)."""
    if not book().has(row.to):
        return
    _trail.append((s.pid, s.step_i))
    show_page(row.to)
    _alone()


def unlink():
    """Back after a link: the page and the step it was followed from."""
    if _trail:
        pid, step = _trail.pop()
        show_page(pid, step)


def moved(row):
    """Focus moved to `row`: its page is the one beside the rail."""
    show_page(row.id)


def prev():
    _step(s.step_i - 1)


def next_step():
    _step(s.step_i + 1)


def copy():
    """Ctrl+C, the menu's Copy: the selection in the code to the clipboard,
    else the code whole (`copy_code`)."""
    s.menu = False
    if s.code.sel:
        s.code.copy()
    else:
        copy_code()


def copy_code():
    """The step's code, whole, to the clipboard (Copy beside its heading):
    what a game maker takes to the Code tab."""
    s.menu = False
    s.code.select_all()
    s.code.copy()
    s.copied = True


def code_menu():
    """A long press or a right click on the code (`HandbookAppLayer.context`
    took the word there): Copy and Copy all at the word."""
    s.menu = True


def close_menu():
    s.menu = False


ui.hook("opened", opened)
ui.hook("part_changed", part_changed)
ui.hook("searched", searched)
ui.hook("moved", moved, takes="row")
ui.action("pick", "Open", pick, takes="row")
ui.action("follow", "Open", follow, takes="row")
ui.action("prev", "Back a step", prev, when="has_prev", off="grey")
ui.action("next", "Next step", next_step, when="has_next", off="grey")
ui.action("copy", "Copy", copy, when="has_code", off="hide", keys=("ctrl+c",), hint="")
ui.action("copy_code", "Copy all", copy_code, when="has_code", off="hide", hint="")
ui.action("close_menu", "Close", close_menu, hint="")


def _pic_again():
    s.pic_gen += 1


def draw_pic(cv, x, y, w, h):
    """The step's picture: its code run on the stage (`handbook_book.run`)
    once a step, or the frame of the console it names (`Book.picture`), and
    drawn at the largest whole scale the canvas holds (smaller, shrunk),
    centred across at its top, level with the code's first line; a picture
    whose code did not draw says so."""
    th = ui.colors()
    key = (s.pid, s.step_i)
    lay = _shot[1]
    if _shot[0] != key:
        if lay is not None and not isinstance(lay, Image):
            lay.release()
        lay = None
        steps = _steps(s.pid)
        st = steps[s.step_i] if s.step_i < len(steps) else {}
        if st.get("c"):
            try:
                lay = _hb.run(cv, st["c"], st.get("f", 1), book())
            except Exception:  # noqa: BLE001 -- a picture never takes the page down
                lay = None
        elif st.get("img"):
            lay = book().picture(st["img"])
        _shot[0], _shot[1] = key, lay
        _fresh[0] = True
    sw, sh = (lay.w, lay.h) if isinstance(lay, Image) else (_hb.STAGE_W, _hb.STAGE_H)
    k = min(w // sw, h // sh)
    if k >= 1:
        tw, th_ = sw * k, sh * k
    else:
        tw = min(w, h * sw // sh)
        th_ = tw * sh // sw
    tx, ty = x + (w - tw) // 2, y
    if lay is None:
        cv.rectb(tx, ty, tw, th_, th["ink_dim"])
        cv.print("NO PICTURE", tx + 8, ty + 8, th["ink_dim"])
        return
    if isinstance(lay, Image):
        cv.image(lay, 0, 0, sw, sh, tx, ty, tw, th_)
    else:
        cv.blit565_resize(lay._buf, sw, sh, tx, ty, tw, th_)


def _search():
    ui.field("", "query", 32, changed="searched", hint="Search the book")


def _rows():
    with ui.scroll("rail"):
        with ui.rows("pages", cur="sel", current="pid", group="{.group}", changed="moved"):
            ui.link("pick", "{.sub}", label="{.title}")


def _step_body(pad=0):
    """A step, placed (`_fit` sizes it): its heading with Copy beside it,
    its code beside its picture (under it where the room is taller than
    wide), its words under them, the stepper at its foot; the code and the
    words each scroll in their own room."""
    with ui.split("col", sizes="{body}", gap=_GAP, pad=pad):
        with ui.split("row", sizes="{@desk?1* 112:1* 64}", gap=_GAP, pad=0):
            ui.label("{step_h}", face="title")
            ui.button("copy_code", label="{copied?Copied:Copy}", icon="{copied?check:copy}", shown="has_code")
        with ui.split("row", sizes="{code_row}", gap=_GAP, pad=0, shown="has_code"):
            ui.text_editor("code", look="ring")
            ui.canvas("pic", draw_pic, reads=["pic_gen", "pid", "step_i"], mark=False, shown="has_pic && !stack")
        ui.canvas("pic_under", draw_pic, reads=["pic_gen", "pid", "step_i"], mark=False, shown="pic_row")
        ui.text_view("words", face="ui", wrap="word", links="links", on="follow")
        with ui.row("pager", shown="step_word"):
            ui.stepper("{step_word}", "prev", "next", grow=True)


def _code_menu():
    """The code's menu, at the word a long press or a right click took."""
    with ui.popover("code_menu", anchor="code.word", shown="menu", close="close_menu", w="{@desk?200:140}"):
        with ui.menu(""):
            ui.item("copy", icon="copy")
            ui.item("copy_code", icon="copy")


def book_page():
    with ui.page("Handbook"):
        ui.empty("No handbook here", icon="handbook", lines=["This console was built without its pages."],
                 shown="missing")
        with ui.split("col", sizes=(_TABS, "1*"), gap=_GAP, shown="two && !missing"):
            ui.tabs("part", "PARTS", on="part_changed")
            with ui.split("row", sizes=(_RAIL, "1*"), gap=_GAP, pad=0):
                with ui.split("col", sizes=(_FIELD, "1*"), gap=_GAP, pad=0):
                    _search()
                    with ui.group(""):
                        _rows()
                _step_body()
        with ui.split("col", sizes="%d {@desk?%d:%d} 1*" % (_TABS, _FIELD, _FIELD_HH), gap=_GAP,
                      shown="one && !missing"):
            ui.tabs("part", "PARTS_SHORT", on="part_changed")
            _search()
            _rows()
        _code_menu()


def step_page():
    with ui.page("{title}"):
        _step_body(_PAD)
        _code_menu()


class HandbookAppLayer(uitree_app.app_layer("handbook", "Handbook", book_page, engine=uitree_editor.Engine)):
    """The Handbook's Layer: the page's engine, and the two deep links the
    Editor opens it with."""

    NEEDS = ("surface", "theme", "damage", "clipboard")
    _back_to = None             # how Back past the page goes back to who opened it
    _two = False                # the rail beside the page, as its last relayout found

    def open(self):
        """The snippet's document read only, its copies the console's
        clipboard's (`CodeEditor.clip`)."""
        ed = self.engine.s._v["code"]
        ed.read_only = True
        ed.clip = self.ctx.clipboard
        uitree_app.App.open(self)

    def show(self, pid, deep=True, back=None):
        """Open on page `pid` (an Editor tab's "?"): the page alone where one
        view shows, Back past it running `back` (the Editor's way back to
        itself, `leave`)."""
        self._back_to = back
        _want[0] = (pid, deep)
        del _trail[:]
        _mode[0] = self._two
        e = self.engine
        if ui._NOW.app is e:
            _go()
            return
        e.run(_go, action="console")
        ui.commit(e)
        self._damage.all()

    def start_here(self):
        """Open on Start here's rail and its first page, wherever the book
        was left (the kids desk's Handbook, `ConsoleSpine.open_app`)."""
        self._back_to = None
        _want[0] = None
        e = self.engine
        if ui._NOW.app is e:
            _start()
            return
        e.run(_start, action="console")
        ui.commit(e)
        self._damage.all()

    def relayout(self, w, h, fs, cs=None):
        """Laid out again at `w` x `h`: a page the console asked for stands
        alone once the rail no longer fits beside it (the window docked)."""
        self._two = _mode[0] = self.desk and w * 3 > h * 4
        uitree_app.App.relayout(self, w, h, fs, cs)
        if not _mode[0] and _want[0] is not None:
            e = self.engine
            e.run(_alone, action="console")
            ui.commit(e)

    # -- the code: a mouse selects in it, a long press or a right click takes a word

    _mouse = None               # a mouse's clicks and selection in the code (`TextMouse`)
    _held = False               # a mouse's press on the code, held
    _on_code = False            # the last secondary press was on the code

    def _cell(self, px, py):
        """The code's (line, column) under (px, py), or None off its rows."""
        e = self.engine
        if not e.te_drawn("code"):
            return None
        got = _ud.text_at(e._ui, "code", px, py)
        if got is None or got[0] >= len(e.s._v["code"].lines):
            return None
        return got

    def handle_pointer(self, px, py, click):
        """A mouse's press on the code places its caret (a second and a
        third press take the word and the line) and its drag selects, as in
        the Code tab (`TextMouse`); a finger's drag scrolls it, and every
        other press is the page's."""
        mouse = getattr(_ud.POINTER[0], "hovers", False)
        if (self._held or (click and mouse)) and not self.engine.popover_shown():
            got = self._cell(px, py)
            if got is not None or self._held:
                ed = self.engine.s._v["code"]
                m = self._mouse
                if m is None:
                    m = self._mouse = TextMouse()
                if click:
                    self._held = True
                    m.press(ed, got[0], got[1], False, _ticks_ms())
                elif getattr(self._surf.pointer(), "down", False):
                    if got is not None:
                        m.drag(ed, got[0], got[1])
                else:
                    self._held = False
                    m.release(ed)
                self.engine.s._ver["code"] += 1
                self._damage.all()
                return True
        return uitree_app.App.handle_pointer(self, px, py, click)

    def context(self, x, y):
        """A secondary press: on the code, the word there taken
        (the document's `take_word`, the selection kept where the press is in it)
        and its menu opened at it (`context_menu`); elsewhere the page's."""
        got = self._cell(x, y)
        self._on_code = got is not None
        if got is None:
            return uitree_app.App.context(self, x, y)
        e = self.engine
        e.s._v["code"].take_word(got[0] + 1, got[1] + 1)
        e.s._ver["code"] += 1
        return True

    def context_menu(self):
        if self._on_code:
            self._on_code = False
            e = self.engine
            e.run(code_menu, action="console")
            ui.commit(e)
            e._ui.press_end()
            return True
        return uitree_app.App.context_menu(self)

    def draw(self, dt):
        """The page; a step fitted again first (`_fit`) where the room it
        draws in moved, and after where the hints band under it did."""
        cv = self._surf.canvas()
        r = self.content(cv)
        fs = max(1, getattr(cv, "font_scale", 1))
        e = self.engine
        if r[2] != _room[0] or r[3] != _room[1] or fs != _room[2] or self.desk != _room[3]:
            _room[0], _room[1], _room[2], _room[3] = r[2], r[3], fs, self.desk
            e.run(_fit, action="console")
            ui.commit(e)
        uitree_app.App.draw(self, dt)
        b = e.band_rect()
        bh = b[3] if b is not None else _room[4] if e.band else 0
        if bh != _room[4]:
            _room[4] = bh
            e.run(_fit, action="console")
            ui.commit(e)
            self._damage.all()

    @property
    def view_owed(self):
        return _fresh[0] or self.engine.view_owed

    def idle_step(self):
        """A step's picture new last frame draws once more, on the next
        frame (`view_owed`): the frame it first drew in grounded its row
        after it where the row had not been there the frame before."""
        if _fresh[0]:
            _fresh[0] = False
            e = self.engine
            e.run(_pic_again, action="console")
            ui.commit(e)
            self._damage.all()
            return
        uitree_app.App.idle_step(self)

    def back(self):
        """A step back inside the book: to the page a link was followed from
        first, but none past a page the Editor opened it on: Back leaves for
        the Editor from there (`leave`)."""
        if _trail:
            e = self.engine
            e.run(unlink, action="console")
            ui.commit(e)
            self._damage.all()
            return True
        if _mode[1] and self._back_to is not None:
            return False
        return uitree_app.App.back(self)

    def leave(self):
        """Back past the page a deep link opened: to whoever opened it, the
        book put back on its rail for its next open."""
        back, self._back_to = self._back_to, None
        if back is None:
            return False
        _mode[1] = False
        _want[0] = None
        e = self.engine
        if len(e.pages) > 1:
            e.run(ui.pop, action="console")
            ui.commit(e)
        back()
        return True

    def lookup(self, word, deep=True):
        """Open on the verb page `word` names; False, and nothing shown,
        where no verb page answers to it."""
        pid = book().verb(word)
        if pid is None:
            return False
        self.show(pid, deep)
        return True

    def word_at(self, line, col):
        """The name under column `col` of `line` (`handbook_book.word_at`)."""
        return _hb.word_at(line, col)

    def book_verb(self, word):
        """The verb page `word` names, or None."""
        return book().verb(word) if word else None

    def page_for_tab(self, tab):
        """The page an Editor tab's "?" opens."""
        return book().for_tab(tab) or _TAB_PAGES.get(tab, "hero")

    def close(self):
        uitree_app.App.close(self)
        _want[0] = None
        del _trail[:]
        _mode[1] = False
        if _shot[1] is not None and not isinstance(_shot[1], Image):
            _shot[1].release()
        _shot[0] = _shot[1] = None
