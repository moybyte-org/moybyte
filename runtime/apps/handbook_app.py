# Map (grep -n a name to jump there):
#   show_page           a page and its first step shown (the rail's pick, a deep link)
#   draw_pic            a step's picture: its code run on the stage, scaled into the canvas
#   book_page           the root page: the rail beside the page, or the rail
#   step_page           a page alone, pushed over the rail where one view shows
#   HandbookAppLayer    the app's Layer, and the deep links the Editor opens it with
"""The Handbook (#27, #87; docs/design/handbook/, concept 01 "Companion
Book", the owner's pick 2026-12-06): how to make a game here, on the
console, with no PC.

Its chapter rail has three parts: Make your first game (five chapters, each
a few minutes and each ending in a game that runs), Tricks (collisions,
damage, sparks, juice, sound) and the Verb reference, a page per verb of
docs/moy_cart_api.md. The pages are `handbook_book`'s, built from their
sources at build time; a step shows its words, its code and its picture,
the picture being that code run (`handbook_book.run`).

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
import handbook_book as _hb

PARTS = ("first", "tricks", "verbs")

s = ui.state(
    part=ui.enum(*PARTS, init="first"),
    pages=ui.model(key="id", id="", title="", group="", sub=""),
    sel=ui.row_of("pages"),
    pid="", step_i=0,           # the page on show and its step
    title="", step_h="", words="", code="",
    has_code=False, has_pic=False, has_prev=False, has_next=False,
    step_word="", pic_gen=0, missing=False,
)
ui.app("Handbook", icon="doc")
ui.labels("PARTS", {"first": "Make your first game", "tricks": "Tricks", "verbs": "Verb reference"})
ui.labels("PARTS_SHORT", {"first": "First game", "tricks": "Tricks", "verbs": "Verbs"})
ui.derive("two", cond="@desk && @wide")          # the rail beside the page
ui.derive("one", cond="!two")
ui.derive("stepping", cond="two && step_word")
ui.derive("stack", cond="@tall")                # the picture under the code

# The page a "?" opens for an Editor tab no chapter names (a chapter's
# `tab=` names the rest).
_TAB_PAGES = {"code": "move", "scene": "v.scene"}

# The line under each row of a part.
_SUBS = {"first": "Chapter %d", "tricks": "", "verbs": ""}

_book = [None]
_body = [None, ()]              # (page, its steps) inflated last
_shot = [None, None]             # (key, layer) of the picture drawn last
_want = [None]                  # (page, deep) the console asked for since the book opened
# [the rail beside the page (the layer's last relayout: desk, wider than
# tall, as @desk && @wide), opened on a page by the Editor: Back past it
# goes back to the Editor]
_mode = [False, False]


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
    s.code = st.get("c", "").rstrip("\n")
    s.has_code = bool(s.code)
    s.has_pic = bool(st.get("pic") and st.get("c"))
    s.has_prev = i > 0
    s.has_next = i + 1 < len(steps)
    s.step_word = "Step %d of %d" % (i + 1, len(steps)) if len(steps) > 1 else ""
    s.pic_gen += 1


def show_page(pid, step=0):
    """Page `pid` shown at `step`, its part's rail on show with it."""
    b = book()
    if not b.ok or not b.has(pid):
        return
    part = b.kind(pid)
    if s.part != part:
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
    if b.ok:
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


def part_changed():
    _fill(s.part)
    if s.pages:
        show_page(s.pages[0].id)


def pick(row):
    """A row taken: its page, in place of the rail where one view shows."""
    _want[0] = None
    show_page(row.id)
    _alone()
    _mode[1] = False


def moved(row):
    """Focus moved to `row`: its page is the one beside the rail."""
    show_page(row.id)


def prev():
    _step(s.step_i - 1)


def next_step():
    _step(s.step_i + 1)


ui.hook("opened", opened)
ui.hook("part_changed", part_changed)
ui.hook("moved", moved, takes="row")
ui.action("pick", "Open", pick, takes="row")
ui.action("prev", "Back a step", prev, when="has_prev", off="grey")
ui.action("next", "Next step", next_step, when="has_next", off="grey")


def draw_pic(cv, x, y, w, h):
    """The step's picture: its code run on the stage (`handbook_book.run`)
    once a step, and the layer drawn at the largest whole scale the canvas
    holds (smaller, shrunk), centred; a picture that did not draw says so."""
    th = ui.colors()
    key = (s.pid, s.step_i)
    lay = _shot[1]
    if _shot[0] != key:
        if lay is not None:
            lay.release()
        lay = None
        steps = _steps(s.pid)
        st = steps[s.step_i] if s.step_i < len(steps) else {}
        if st.get("c"):
            try:
                lay = _hb.run(cv, st["c"], st.get("f", 1), book())
            except Exception:  # noqa: BLE001 -- a picture never takes the page down
                lay = None
        _shot[0], _shot[1] = key, lay
    sw, sh = _hb.STAGE_W, _hb.STAGE_H
    k = min(w * 4 // (sw * 4), h * 4 // (sh * 4))
    if k >= 1:
        tw, th_ = sw * k, sh * k
    else:
        tw = min(w, h * sw // sh)
        th_ = tw * sh // sw
    tx, ty = x + (w - tw) // 2, y + (h - th_) // 2
    if lay is None:
        cv.rectb(tx, ty, tw, th_, th["ink_dim"])
        cv.print("NO PICTURE", tx + 8, ty + 8, th["ink_dim"])
        return
    cv.blit565_resize(lay._buf, sw, sh, tx, ty, tw, th_)


def _rows():
    with ui.scroll("rail"):
        with ui.rows("pages", cur="sel", group="{.group}", changed="moved"):
            ui.link("pick", "{.sub}", label="{.title}")


def _step_body():
    """A step, placed: its heading, its code beside its picture (under it
    where the room is taller than wide: the docked pane), its words under
    them; the code and the words each scroll in their own room. The code's
    view stands on a step with none too, empty: a text view shown again
    over new text draws the rows it drew before it hid."""
    with ui.split("col", sizes=(18, "3*", "2*", "2*"), gap=4):
        ui.label("{step_h}", face="title")
        with ui.split("row", sizes=("1*", "1*"), gap=6):
            ui.text_view("code", syntax="python", look="well")
            ui.canvas("pic", draw_pic, reads=["pic_gen", "pid", "step_i"], mark=False, shown="has_pic && !stack")
        ui.canvas("pic_under", draw_pic, reads=["pic_gen", "pid", "step_i"], mark=False, shown="has_pic && stack")
        ui.text_view("words", face="ui", wrap="word")


def book_page():
    with ui.page("Handbook"):
        ui.empty("No handbook here", icon="doc", lines=["This console was built without its pages."],
                 shown="missing")
        with ui.split("col", sizes=(20, "1*"), shown="two && !missing"):
            ui.tabs("part", "PARTS", on="part_changed")
            with ui.split("row", sizes=(170, "1*")):
                with ui.group(""):
                    _rows()
                _step_body()
        with ui.split("col", sizes=(20, "1*"), shown="one && !missing"):
            ui.tabs("part", "PARTS_SHORT", on="part_changed")
            _rows()
        with ui.foot(shown="stepping"):
            ui.stepper("{step_word}", "prev", "next", grow=True)


def step_page():
    with ui.page("{title}"):
        _step_body()
        with ui.foot(shown="step_word"):
            ui.stepper("{step_word}", "prev", "next", grow=True)


class HandbookAppLayer(uitree_app.app_layer("handbook", "Handbook", book_page)):
    """The Handbook's Layer: the page's engine, and the two deep links the
    Editor opens it with."""

    _back_to = None             # how Back past the page goes back to who opened it
    _two = False                # the rail beside the page, as its last relayout found

    def __init__(self, ctx, names=None):
        uitree_app.App.__init__(self, ctx, names)
        # No shift frames: a frame after the rail gives way to a page (a
        # push) leaves the page's ground and its placed cells undrawn on a
        # console presenting two buffers in turn (the T-Deck), so every frame
        # of the book draws whole.
        self.engine._gen_on = False

    def show(self, pid, deep=True, back=None):
        """Open on page `pid` (an Editor tab's "?"): the page alone where one
        view shows, Back past it running `back` (the Editor's way back to
        itself, `leave`)."""
        self._back_to = back
        _want[0] = (pid, deep)
        _mode[0] = self._two
        e = self.engine
        if ui._NOW.app is e:
            _go()
            return
        e.run(_go, action="console")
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

    def back(self):
        """A step back inside the book, but none past a page the Editor
        opened it on: Back leaves for the Editor from there (`leave`)."""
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
        _mode[1] = False
        if _shot[1] is not None:
            _shot[1].release()
        _shot[0] = _shot[1] = None
