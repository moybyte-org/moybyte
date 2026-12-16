# Map (grep -n a name to jump there):
#   show_page           a page shown in the scrolling chapter view (the rail's pick, a deep link)
#   searched            the search field's words: the rail lists the pages that hold them
#   follow              a link in a step's words taken; Back returns (`unlink`)
#   _fit                a chapter's step layouts for its room: side-by-side vs stacked, picture heights
#   copy_step           a step's code, whole, to the clipboard
#   _pic_draw           a step's picture: its code run on the stage, or its frame of the console, scaled into the canvas
#   book_page           the root page: the rail beside the page, or the rail
#   step_page           a page alone, pushed over the rail where one view shows
#   HandbookAppLayer    the app's Layer, scroll-driven sticky step bar, PgUp/PgDn/Q/E/L/R step jump, and Editor deep links
"""The Handbook (#128, #356, #378): how to use the console and make a game
here, with no manual and no PC.

Each chapter is one vertical `ui.scroll` of numbered step cards (prose with
inline links, a syntax-highlighted code block sized to its lines, a stage
picture or console frame, and an optional Moy tip / Try it callout). A pinned
`Step N of M` header tracks the active step as the reader scrolls, and
PgUp/PgDn (T-Deck Q/E, gamepad L/R) jumps between steps.

On a desk window wider than tall the rail stands beside the page on the root
page; on a handheld, and in the narrow pane the desk Editor docks it in
(`EditorDesk.book`), the root page is the rail and a page taken opens alone
over it (`step_page`, pushed: Back pops it). The Editor's Help (the desk's "?",
a handheld's system menu row HANDBOOK, F1) opens the page for the tab in front,
and in Code the verb under the caret: `HandbookAppLayer.show` and
`HandbookAppLayer.lookup`, which the Editor calls. Opened so, Back goes back to
the Editor."""

import uitree as ui
import uitree_app
import uitree_editor
import layout_base as _lb
import ui_draw as _ud
from editors_code import TextMouse
from moy_input import KEY_PGUP as _KEY_PGUP
from ticks import _ticks_ms
import handbook_book as _hb
from moy_image import Image

PARTS = ("start", "first", "tricks", "verbs")
MAX_STEPS = 8
_SHOT_LRU = 4

# Per-step state names: step 0 keeps "words"/"links"/"code" so single-step pages
# (verbs, links tests, mouse selection) address them by their canonical names.
def _wname(i):
    return "words" if i == 0 else "p%d" % i


def _lname(i):
    return "links" if i == 0 else "l%d" % i


def _cname(i):
    return "code" if i == 0 else "c%d" % i


def _build_state():
    st = dict(
        part=ui.enum(*PARTS, init="start"),
        pages=ui.model(key="id", id="", title="", group="", sub=""),
        sel=ui.row_of("pages"),
        pid="", step_i=0, step_n=0,
        title="", step_h="",
        copied=False,
        copied_i=-1,
        has_code=False, has_pic=False, has_prev=False, has_next=False,
        multi_step=False,
        step_word="", sticky_text="", body_sizes="1*", pic_gen=0, missing=False,
        pic_row=False,
        menu=False,
        query="",
        has_next_ch=False, next_ch_label="",
    )
    for i in range(MAX_STEPS):
        st[_wname(i)] = ""
        st[_lname(i)] = ui.model(key="k", k="", to="")
        st[_cname(i)] = ui.doc("", "python")
        st["s%d_on" % i] = False
        st["s%d_h" % i] = ""
        st["s%d_hdr" % i] = "24 1*"
        st["s%d_has_w" % i] = False
        st["s%d_has_c" % i] = False
        st["s%d_row" % i] = "1*"
        st["s%d_side" % i] = False
        st["s%d_pic_u" % i] = False
        st["s%d_pic_h" % i] = 120
        st["s%d_try" % i] = ""
        st["s%d_tl" % i] = ui.model(key="k", k="", to="")
        st["s%d_has_t" % i] = False
    return ui.state(**st)


s = _build_state()
ui.app("Handbook", icon="handbook")
ui.labels("PARTS", {"start": "Start here", "first": "First game", "tricks": "Tricks",
                    "verbs": "Verb reference"})
ui.labels("PARTS_SHORT", {"start": "Start", "first": "First game", "tricks": "Tricks", "verbs": "Verbs"})
_PART_WORD = {"start": "Start here", "first": "First game", "tricks": "Tricks", "verbs": "Verbs"}
ui.derive("two", cond="@desk && @wide")
ui.derive("one", cond="!two")

_TAB_PAGES = {"code": "move", "scene": "v.scene"}
_SUBS = {"start": "", "first": "Chapter %d", "tricks": "", "verbs": ""}
FOUND_MAX = 40
QUERY_MIN = 2

_book = [None]
_trail = []                     # (page, step, scroll_y) a link was followed from
_body = [None, ()]              # (page, its steps) inflated last
_shots = {}                     # (pid, step_i) -> (order, layer/Image), LRU of _SHOT_LRU
_shot_seq = [0]
_want = [None]                  # (page, deep) the console asked for since the book opened
_mode = [False, False]          # [two-pane desk, opened deep by Editor]
_room = [0, 0, 1, False]        # [w, h, fs, desk]
_jump_step = [None]             # target step index to scroll to after next layout
_jump_y = [None]                # target pixel scroll_y to restore after next layout
_next_pid = [""]                # next chapter id for the chapter footer button
_active_code = ["code"]         # which code editor key received the last mouse/context press
_last_sy = [-1]                 # last observed scroll_y of "chapter"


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
    rows = []
    for pid in search(s.query):
        rows.append({"id": pid, "title": book().title(pid), "group": _PART_WORD[book().kind(pid)],
                     "sub": ""})
    s.pages = rows


def searched():
    if len(s.query.strip()) >= QUERY_MIN:
        _found()
    else:
        _fill(s.part)
    ui.focus("query")


def _steps(pid):
    if _body[0] != pid:
        _body[0], _body[1] = pid, book().body(pid)["s"] if pid else ()
    return _body[1]


def _sync_step_meta(i):
    steps = _steps(s.pid)
    n = len(steps)
    i = max(0, min(i, n - 1)) if n else 0
    s.step_i = i
    st = steps[i] if n else {}
    s.step_h = st.get("h", "")
    s.has_prev = i > 0
    s.has_next = i + 1 < n
    s.step_word = "Step %d of %d" % (i + 1, n) if n > 1 else ""
    if n > 1:
        head = s.step_h
        if _room[3]:
            s.sticky_text = "%s  ·  Step %d of %d%s" % (s.title, i + 1, n, (" · " + head) if head else "")
        elif _room[0] >= 400:
            s.sticky_text = "Step %d of %d%s" % (i + 1, n, (" · " + head) if head else "")
        else:
            s.sticky_text = "Step %d/%d%s" % (i + 1, n, (" · " + head) if head else "")
    else:
        s.sticky_text = ""


def _load_steps():
    """Populate all step slots for `s.pid` so the whole chapter renders in one
    vertical `ui.scroll`."""
    steps = _steps(s.pid)
    n = min(len(steps), MAX_STEPS)
    s.step_n = n
    s.multi_step = n > 1
    s.copied = False
    s.copied_i = -1
    any_code = False
    any_pic = False
    for i in range(MAX_STEPS):
        on = i < n
        setattr(s, "s%d_on" % i, on)
        if not on:
            setattr(s, "s%d_h" % i, "")
            setattr(s, _wname(i), "")
            setattr(s, _lname(i), [])
            getattr(s, _cname(i)).set_text("")
            setattr(s, "s%d_has_w" % i, False)
            setattr(s, "s%d_has_c" % i, False)
            setattr(s, "s%d_side" % i, False)
            setattr(s, "s%d_pic_u" % i, False)
            setattr(s, "s%d_try" % i, "")
            setattr(s, "s%d_tl" % i, [])
            setattr(s, "s%d_has_t" % i, False)
            continue
        st = steps[i]
        setattr(s, "s%d_h" % i, st.get("h", ""))
        words = st.get("p", "")
        for lang, k in (("Python", "py"), ("Lua", "lua")):
            if st.get(k):
                words += ("\n\n" if words else "") + lang + ": " + st[k]
        setattr(s, _wname(i), words)
        setattr(s, _lname(i), [{"k": str(idx), "to": to} for idx, to in enumerate(st.get("l", ()))])
        setattr(s, "s%d_has_w" % i, bool(words))
        code = st.get("c", "").rstrip("\n")
        getattr(s, _cname(i)).set_text(code)
        has_c = bool(code)
        setattr(s, "s%d_has_c" % i, has_c)
        any_code = any_code or has_c
        img_sz = None if has_c else book().picture_size(st.get("img", ""))
        has_p = bool(st.get("pic") and has_c) or img_sz is not None
        any_pic = any_pic or has_p
        tip = st.get("try", "")
        setattr(s, "s%d_try" % i, tip)
        setattr(s, "s%d_tl" % i, [{"k": str(idx), "to": to} for idx, to in enumerate(st.get("tl", ()))])
        setattr(s, "s%d_has_t" % i, bool(tip))
    s.has_code = any_code
    s.has_pic = any_pic
    s.pic_gen += 1
    # Next chapter footer (for Learn/First game and Do/Tricks).
    b = book()
    part = b.kind(s.pid) if b.has(s.pid) else ""
    plist = b.pages(part) if part in ("start", "first", "tricks") else ()
    if s.pid in plist:
        idx = plist.index(s.pid)
        if idx + 1 < len(plist):
            nxt = plist[idx + 1]
            _next_pid[0] = nxt
            s.has_next_ch = True
            s.next_ch_label = "Next: %s" % b.title(nxt)
        else:
            _next_pid[0] = ""
            s.has_next_ch = False
            s.next_ch_label = ""
    else:
        _next_pid[0] = ""
        s.has_next_ch = False
        s.next_ch_label = ""
    _fit()


_RAIL = 170
_TABS = 28
_FIELD = 28
_FIELD_HH = 22
_GAP = 6
_PAD = 8


def _fit():
    """Size each step's header, code/picture row, and picture height for the
    current room (`_room`)."""
    w, h, fs, desk = _room
    if not w:
        w, h, fs, desk = 320, 240, 1, False
    su = 1 if desk else fs
    sc = _lb.scale(fs)
    aw = 2 * _PAD * sc + (_RAIL * su + _GAP * sc if _mode[0] else 0)
    bw = max(120, w - aw)
    wide_row = bw >= 360 * su
    badge_w = 26 if desk else 20
    copy_w = 104 if desk else 76
    steps = _steps(s.pid)
    n = min(len(steps), MAX_STEPS)
    any_pic_u = False
    for i in range(n):
        st = steps[i]
        has_c = bool(st.get("c", "").rstrip("\n"))
        if s.multi_step:
            hdr = "%d 1* %d" % (badge_w, copy_w) if has_c else "%d 1*" % badge_w
        else:
            hdr = "1* %d" % copy_w if has_c else "1*"
        setattr(s, "s%d_hdr" % i, hdr)
        img_sz = None if has_c else book().picture_size(st.get("img", ""))
        has_stage = bool(st.get("pic") and has_c)
        side = has_stage and wide_row
        pic_u = (has_stage and not side) or (img_sz is not None)
        setattr(s, "s%d_side" % i, side)
        setattr(s, "s%d_pic_u" % i, pic_u)
        any_pic_u = any_pic_u or pic_u
        if side:
            pw = min(200 if desk else 160, max(120, bw * 2 // 5 // su))
            ph = max(90, pw * _hb.STAGE_H // _hb.STAGE_W)
            setattr(s, "s%d_row" % i, "1* %d" % pw)
            setattr(s, "s%d_pic_h" % i, ph)
        else:
            setattr(s, "s%d_row" % i, "1*")
            if img_sz is not None:
                sw, sh = img_sz
                avail_w = max(80, (bw - 24 * sc) // su)
                k = avail_w // sw
                if k >= 1:
                    ph = sh * min(k, 2)
                else:
                    ph = max(48, avail_w * sh // sw)
                setattr(s, "s%d_pic_h" % i, min(ph, max(60, (h - 70 * sc) // su)))
            elif has_stage:
                avail_w = max(80, (bw - 24 * sc) // su)
                ph = min(_hb.STAGE_H, max(72, avail_w * _hb.STAGE_H // _hb.STAGE_W))
                setattr(s, "s%d_pic_h" % i, ph)
    s.pic_row = any_pic_u
    s.body_sizes = ("%d 1*" % (28 if desk else 22)) if s.multi_step else "1*"
    _sync_step_meta(s.step_i)


def show_page(pid, step=0, scroll_y=None):
    """Page `pid` shown at `step` (or exact `scroll_y`), its part's rail on
    show with it."""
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
    _load_steps()
    _sync_step_meta(step)
    if scroll_y is not None:
        _jump_y[0] = max(0, int(scroll_y))
        _jump_step[0] = None
    elif step > 0:
        _jump_step[0] = step
        _jump_y[0] = None
    else:
        _jump_y[0] = 0
        _jump_step[0] = None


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
    want = _want[0]
    if want is not None and book().has(want[0]):
        show_page(want[0])
        _alone()
        _mode[1] = want[1]


def _alone():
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
    _want[0] = None
    del _trail[:]
    show_page(row.id)
    _alone()
    _mode[1] = False


def follow(row):
    if not book().has(row.to):
        return
    sy = _last_sy[0] if _last_sy[0] >= 0 else 0
    _trail.append((s.pid, s.step_i, sy))
    show_page(row.to)
    _alone()


def unlink():
    if _trail:
        pid, step, sy = _trail.pop()
        show_page(pid, step, scroll_y=sy)


def moved(row):
    show_page(row.id)


def prev():
    if s.step_i > 0:
        s.copied = False
        s.copied_i = -1
        _jump_step[0] = s.step_i - 1
        _jump_y[0] = None
        _sync_step_meta(s.step_i - 1)


def next_step():
    if s.step_i + 1 < s.step_n:
        s.copied = False
        s.copied_i = -1
        _jump_step[0] = s.step_i + 1
        _jump_y[0] = None
        _sync_step_meta(s.step_i + 1)


def next_chapter():
    if _next_pid[0] and book().has(_next_pid[0]):
        show_page(_next_pid[0])


def copy():
    """Ctrl+C, the menu's Copy: the selection in the active code block to the
    clipboard, else the active step's code whole (`copy_code`)."""
    s.menu = False
    doc = getattr(s, _active_code[0], s.code)
    if doc.sel:
        doc.copy()
    else:
        copy_code()


def copy_step(arg):
    """Step `arg`'s code, whole, to the clipboard."""
    i = int(arg)
    if 0 <= i < MAX_STEPS:
        s.menu = False
        doc = getattr(s, _cname(i))
        doc.select_all()
        doc.copy()
        s.copied = True
        s.copied_i = i


def copy_code():
    """The current step's code (or first step with code), whole, to the
    clipboard."""
    i = s.step_i
    if not (0 <= i < s.step_n and getattr(s, "s%d_has_c" % i)):
        for k in range(s.step_n):
            if getattr(s, "s%d_has_c" % k):
                i = k
                break
    copy_step(str(i))


def code_menu():
    s.menu = True


def close_menu():
    s.menu = False


ui.hook("opened", opened)
ui.hook("part_changed", part_changed)
ui.hook("searched", searched)
ui.hook("moved", moved, takes="row")
ui.action("pick", "Open", pick, takes="row")
ui.action("follow", "Open", follow, takes="row")
ui.action("prev", "Prev step", prev, when="has_prev", off="grey", hint="")
ui.action("next", "Next step", next_step, when="has_next", off="grey", hint="")
ui.action("next_chapter", "Next chapter", next_chapter, when="has_next_ch", off="hide", hint="")
ui.action("copy", "Copy", copy, when="has_code", off="hide", keys=("ctrl+c",), hint="")
ui.action("copy_code", "Copy all", copy_code, when="has_code", off="hide", hint="")
ui.action("copy_step", "Copy", copy_step, takes="arg", hint="")
ui.action("close_menu", "Close", close_menu, hint="")


def _release_shots():
    for _k, (_ord, lay) in list(_shots.items()):
        if lay is not None and not isinstance(lay, Image):
            lay.release()
    _shots.clear()


def _get_shot(cv, pid, step_i):
    key = (pid, step_i)
    hit = _shots.get(key)
    if hit is not None:
        _shot_seq[0] += 1
        _shots[key] = (_shot_seq[0], hit[1])
        return hit[1]
    if len(_shots) >= _SHOT_LRU:
        old_k = min(_shots, key=lambda k: _shots[k][0])
        _ord, old_lay = _shots.pop(old_k)
        if old_lay is not None and not isinstance(old_lay, Image):
            old_lay.release()
    steps = _steps(pid)
    st = steps[step_i] if step_i < len(steps) else {}
    lay = None
    if st.get("c"):
        try:
            lay = _hb.run(cv, st["c"], st.get("f", 1), book())
        except Exception:  # noqa: BLE001 -- a picture never takes the page down
            lay = None
    elif st.get("img"):
        lay = book().picture(st["img"])
    _shot_seq[0] += 1
    _shots[key] = (_shot_seq[0], lay)
    return lay


def _pic_draw(step_i):
    def draw(cv, x, y, w, h):
        th = ui.colors()
        lay = _get_shot(cv, s.pid, step_i)
        sw, sh = (lay.w, lay.h) if isinstance(lay, Image) else (_hb.STAGE_W, _hb.STAGE_H)
        k = min(w // sw, h // sh)
        if k >= 1:
            tw, th_ = sw * k, sh * k
        elif w * sh <= h * sw:
            tw = w
            th_ = max(1, (tw * sh + sw // 2) // sw)
        else:
            th_ = h
            tw = max(1, (th_ * sw + sh // 2) // sh)
        tx, ty = x + (w - tw) // 2, y
        if lay is None:
            cv.rectb(tx, ty, tw, th_, th["ink_dim"])
            cv.print("NO PICTURE", tx + 8, ty + 8, th["ink_dim"])
            return
        if isinstance(lay, Image):
            cv.image(lay, 0, 0, sw, sh, tx, ty, tw, th_)
        else:
            cv.blit565_resize(lay._buf, sw, sh, tx, ty, tw, th_)
    return draw


def _badge_draw(step_i):
    def draw(cv, x, y, w, h):
        if s.step_n <= 1:
            return
        th = ui.colors()
        active = step_i == s.step_i
        bg = th["accent"] if active else th["border"]
        fg = th.get("on_accent", th["panel"]) if active else th["ink"]
        side = min(w, h)
        bx = x + (w - side) // 2
        by = y + (h - side) // 2
        cv.rect(bx, by, side, side, bg)
        txt = str(step_i + 1)
        cv.print(txt, bx + (side - len(txt) * 8) // 2, by + (side - 8) // 2, fg)
    return draw


def draw_sticky_dots(cv, x, y, w, h):
    n = s.step_n
    if n <= 1:
        return
    th = ui.colors()
    r = 3 if _room[3] else 2
    gap = 4 if _room[3] else 3
    active_w = r * 4
    total_w = (n - 1) * (r * 2 + gap) + active_w
    dx = x + max(0, w - total_w - 2)
    cy = y + (h - r * 2) // 2
    for i in range(n):
        if i == s.step_i:
            cv.rect(dx, cy, active_w, r * 2, th["accent"])
            dx += active_w + gap
        else:
            cv.rect(dx, cy, r * 2, r * 2, th["border"])
            dx += r * 2 + gap


def draw_sticky_bar(cv, x, y, w, h):
    n = s.step_n
    if n <= 1:
        return
    th = ui.colors()
    cv.rect(x, y, w, h, th["border"])
    fw = w * (s.step_i + 1) // n
    if fw > 0:
        cv.rect(x, y, fw, h, th["accent"])


def _search():
    ui.field("", "query", 32, changed="searched", hint="Search the book")


def _rows():
    with ui.scroll("rail"):
        with ui.rows("pages", cur="sel", current="pid", group="{.group}", changed="moved"):
            ui.link("pick", "{.sub}", label="{.title}")


def _step_card(i):
    with ui.group("", look="card", shown="s%d_on" % i):
        with ui.split("row", sizes="{s%d_hdr}" % i, gap=_GAP, pad=0):
            ui.canvas("sh%d" % i, _badge_draw(i), h=22, reads=["pid", "step_i", "step_n"],
                      mark=False, shown="multi_step")
            ui.label("{s%d_h}" % i, face="title")
            ui.button("copy_step", arg=str(i),
                      label="{copied_i = %d?Copied:Copy}" % i,
                      icon="{copied_i = %d?check:copy}" % i,
                      shown="s%d_has_c" % i)
        ui.text_view(_wname(i), face="ui", wrap="word", links=_lname(i), on="follow",
                     shown="s%d_has_w" % i)
        with ui.split("row", sizes="{s%d_row}" % i, gap=_GAP, pad=0, shown="s%d_has_c" % i):
            ui.text_editor(_cname(i), look="ring")
            ui.canvas("pic%d" % i, _pic_draw(i), h="{s%d_pic_h}" % i,
                      reads=["pic_gen", "pid"], mark=False, shown="s%d_side" % i)
        ui.canvas("pic_u%d" % i, _pic_draw(i), h="{s%d_pic_h}" % i,
                  reads=["pic_gen", "pid"], mark=False, shown="s%d_pic_u" % i)
        with ui.group("", look="card", shown="s%d_has_t" % i):
            ui.text_view("s%d_try" % i, face="ui", wrap="word", links="s%d_tl" % i, on="follow")


def _chapter_body(pad=0):
    """A chapter: pinned sticky `Step N of M` header above one `ui.scroll`
    containing all numbered step cards and the next-chapter button."""
    with ui.split("col", sizes="{body_sizes}", gap=2, pad=pad):
        with ui.split("col", sizes="{@desk?24 2:18 2}", gap=2, pad=0, shown="multi_step"):
            with ui.split("row", sizes="1* 72", gap=4, pad=0):
                ui.label("{sticky_text}", face="caption", tone="value")
                ui.canvas("sticky_dots", draw_sticky_dots, h=16, reads=["step_i", "step_n"], mark=False)
            ui.canvas("sticky_bar", draw_sticky_bar, h=2, reads=["step_i", "step_n"], mark=False)
        with ui.scroll("chapter"):
            for i in range(MAX_STEPS):
                _step_card(i)
            ui.button("next_chapter", label="{next_ch_label}", kind="primary", shown="has_next_ch")


def _code_menu():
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
                _chapter_body()
        with ui.split("col", sizes="%d {@desk?%d:%d} 1*" % (_TABS, _FIELD, _FIELD_HH), gap=_GAP,
                      shown="one && !missing"):
            ui.tabs("part", "PARTS_SHORT", on="part_changed")
            _search()
            _rows()
        _code_menu()


def step_page():
    with ui.page("{title}"):
        _chapter_body(_PAD)
        _code_menu()


class HandbookAppLayer(uitree_app.app_layer("handbook", "Handbook", book_page, engine=uitree_editor.Engine)):
    """The Handbook's Layer: the page's engine, scroll-driven sticky step bar,
    step-jump keys, and the deep links the Editor opens it with."""

    NEEDS = ("surface", "theme", "damage", "clipboard")
    _back_to = None
    _two = False

    def open(self):
        for i in range(MAX_STEPS):
            ed = self.engine.s._v[_cname(i)]
            ed.read_only = True
            ed.clip = self.ctx.clipboard
        uitree_app.App.open(self)

    def show(self, pid, deep=True, back=None):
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
        self._two = _mode[0] = self.desk and w * 3 > h * 4
        uitree_app.App.relayout(self, w, h, fs, cs)
        if not _mode[0] and _want[0] is not None:
            e = self.engine
            e.run(_alone, action="console")
            ui.commit(e)

    # -- step-jumping keys (PgUp/PgDn, T-Deck Q/E on step_page, gamepad L/R)

    _jump_ev = 0

    def handle_input(self, inp):
        e = self.engine
        ev = getattr(inp, "key_event", 0) or 0
        new_ev = ev != self._jump_ev
        self._jump_ev = ev
        code = (ev & 0xFFFF) if new_ev else 0
        in_chapter = _mode[0] or len(e.pages) >= 2
        if in_chapter and s.multi_step and not self.typing() and not e.popover_shown():
            ch = getattr(inp, "typed", 0)
            go = 0
            if code == _KEY_PGUP or ch == _KEY_PGUP or inp.pressed("l"):
                go = -1
            elif code == _KEY_PGUP + 1 or ch == _KEY_PGUP + 1 or inp.pressed("r"):
                go = 1
            elif len(e.pages) >= 2 and ch in (ord("q"), ord("Q")):
                go = -1
            elif len(e.pages) >= 2 and ch in (ord("e"), ord("E")):
                go = 1
            if go:
                e.run(prev if go < 0 else next_step, action="console")
                ui.commit(e)
                self._damage.all()
                return True
        return uitree_app.App.handle_input(self, inp)

    # -- the code: a mouse selects in it, a long press or a right click takes a word

    _mouse = None
    _held = False
    _on_code = False

    def _cell(self, px, py):
        """(code_key, line, col) under (px, py), or None off every code block."""
        e = self.engine
        for i in range(s.step_n):
            ck = _cname(i)
            if not e.te_drawn(ck):
                continue
            got = _ud.text_at(e._ui, ck, px, py)
            if got is not None and got[0] < len(e.s._v[ck].lines):
                return ck, got[0], got[1]
        return None

    def handle_pointer(self, px, py, click):
        mouse = getattr(_ud.POINTER[0], "hovers", False)
        if (self._held or (click and mouse)) and not self.engine.popover_shown():
            got = self._cell(px, py)
            if got is not None or self._held:
                if got is not None:
                    _active_code[0] = got[0]
                ck = _active_code[0]
                ed = self.engine.s._v[ck]
                m = self._mouse
                if m is None:
                    m = self._mouse = TextMouse()
                if click:
                    self._held = True
                    m.press(ed, got[1], got[2], False, _ticks_ms())
                elif getattr(self._surf.pointer(), "down", False):
                    if got is not None:
                        m.drag(ed, got[1], got[2])
                else:
                    self._held = False
                    m.release(ed)
                self.engine.s._ver[ck] += 1
                self._damage.all()
                return True
        return uitree_app.App.handle_pointer(self, px, py, click)

    def context(self, x, y):
        got = self._cell(x, y)
        self._on_code = got is not None
        if got is None:
            return uitree_app.App.context(self, x, y)
        ck, row, col = got
        _active_code[0] = ck
        e = self.engine
        e.s._v[ck].take_word(row + 1, col + 1)
        e.s._ver[ck] += 1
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

    def _step_ys(self):
        """Content-relative y offsets of each step card inside `chapter`."""
        e = self.engine
        if e._x is None or s.step_n <= 1:
            return ()
        r0 = e._x.rect("sh0")
        if r0 is None:
            return ()
        y0 = r0[1]
        ys = [0]
        for i in range(1, s.step_n):
            ri = e._x.rect("sh%d" % i)
            ys.append(max(0, ri[1] - y0) if ri is not None else ys[-1])
        return ys

    def draw(self, dt):
        cv = self._surf.canvas()
        r = self.content(cv)
        fs = max(1, getattr(cv, "font_scale", 1))
        e = self.engine
        if r[2] != _room[0] or r[3] != _room[1] or fs != _room[2] or self.desk != _room[3]:
            _room[0], _room[1], _room[2], _room[3] = r[2], r[3], fs, self.desk
            e.run(_fit, action="console")
            ui.commit(e)
        if _jump_y[0] is not None:
            e.scroll_to("chapter", _jump_y[0])
            _jump_y[0] = None
        uitree_app.App.draw(self, dt)
        in_chapter = _mode[0] or len(e.pages) >= 2
        if not in_chapter:
            return
        sy = e.scroll_y("chapter")
        _last_sy[0] = sy
        if s.step_n > 1:
            ys = self._step_ys()
            if ys:
                if _jump_step[0] is not None:
                    ti = max(0, min(_jump_step[0], len(ys) - 1))
                    _jump_step[0] = None
                    e.scroll_to("chapter", ys[ti])
                    self._damage.all()
                else:
                    cur = 0
                    for i, ry in enumerate(ys):
                        if ry <= sy + 24:
                            cur = i
                    if cur != s.step_i:
                        def _upd():
                            _sync_step_meta(cur)
                        e.run(_upd, action="console")
                        ui.commit(e)
                        self._damage.all()

    def back(self):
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
        pid = book().verb(word)
        if pid is None:
            return False
        self.show(pid, deep)
        return True

    def word_at(self, line, col):
        return _hb.word_at(line, col)

    def book_verb(self, word):
        return book().verb(word) if word else None

    def page_for_tab(self, tab):
        return book().for_tab(tab) or _TAB_PAGES.get(tab, "hero")

    def close(self):
        uitree_app.App.close(self)
        _want[0] = None
        del _trail[:]
        _mode[1] = False
        _release_shots()
