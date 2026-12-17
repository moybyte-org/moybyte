# Map (grep -n a name to jump there):
#   show_page           a page shown in the scrolling chapter view (the rail's pick, a deep link)
#   searched            the search field's words: the rail lists hits with part badges and match snippets
#   follow              a link in a step's words taken; Back crumb / Back returns (`unlink`)
#   _fit                a chapter's step layouts for its room: side-by-side vs stacked, picture heights
#   copy_step           a step's code, whole, to the clipboard
#   _pic_draw           a step's picture: its code run on the stage, or its frame of the console
#   book_page           the root page: Book Home and the Learn / Do / Look up shelves
#   step_page           a page alone, pushed over the rail where one view shows
#   HandbookAppLayer    the app's Layer, Continue persistence, sticky step bar, step-jump keys, Editor deep links
"""The Handbook (#128, #356, #378): how to use the console and make a game
here, with no manual and no PC.

Top tabs are **Home**, **Learn** (Start here + Make your first game), **Do**
(game recipes), and **Look up** (cheat sheets + a reference page per verb).
Home offers a Continue reading card (persisting the last page, step, and scroll
offset), shelf entry cards, and quick cheat-sheet jumps.

Each chapter is one vertical `ui.scroll` of numbered step cards (prose with
inline links, a syntax-highlighted code block sized to its lines, a stage
picture or console frame, and an optional Moy tip / Try it callout). A pinned
`Step N of M` header tracks the active step as the reader scrolls, and
PgUp/PgDn (T-Deck Q/E, gamepad L/R) jumps between steps. Following an inline
link shows a `Back to ... (Step N)` return bar that restores the exact spot."""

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

PARTS = ("home", "learn", "do", "lookup")
MAX_STEPS = 8
MAX_SEE = 6
_SHOT_LRU = 4


def _wname(i):
    return "words" if i == 0 else "p%d" % i


def _lname(i):
    return "links" if i == 0 else "l%d" % i


def _cname(i):
    return "code" if i == 0 else "c%d" % i


def _build_state():
    st = dict(
        part=ui.enum(*PARTS, init="home"),
        pages=ui.model(key="id", id="", title="", group="", sub=""),
        sel=ui.row_of("pages"),
        pid="", step_i=0, step_n=0,
        title="", step_h="",
        copied=False,
        copied_i=-1,
        has_code=False, has_pic=False, has_prev=False, has_next=False,
        multi_step=False,
        show_home=True,
        show_rail=False,
        has_crumb=False, crumb_label="",
        resume_label="Start here",
        resume_sub="Learn the console and make your first game.",
        step_word="", sticky_text="", body_sizes="1*", pic_gen=0, missing=False,
        pic_row=False,
        menu=False,
        menu_at="",
        query="",
        has_next_ch=False, next_ch_label="",
        has_card=False, card_sub="",
        has_example=False, example_title="",
        is_verb=False, verb_group="", verb_sig="",
        verb_args=ui.model(key="k", k="", name="", desc=""),
        has_args=False,
        has_see=False,
        verbs_lbl="Verbs",
        roomy=False,
        hero=True,
        page_cols="1* 0",
    )
    for k in range(MAX_SEE):
        st["see%d_on" % k] = False
        st["see%d_lbl" % k] = ""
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
        st["s%d_goal" % i] = ""
        st["s%d_gl" % i] = ui.model(key="k", k="", to="")
        st["s%d_has_g" % i] = False
        st["s%d_moy_p" % i] = ""
        st["s%d_ml" % i] = ui.model(key="k", k="", to="")
        st["s%d_has_m" % i] = False
        st["s%d_has_h" % i] = True
    return ui.state(**st)


s = _build_state()
ui.app("Handbook", icon="handbook")
ui.labels("PARTS", {"home": "Home", "learn": "Learn", "do": "Do", "lookup": "Look up"})
ui.labels("PARTS_SHORT", {"home": "Home", "learn": "Learn", "do": "Do", "lookup": "Look up"})
ui.derive("two", cond="@desk && roomy")
ui.derive("one", cond="!two")
ui.derive("two_home", cond="two && show_home && !missing")
ui.derive("two_page", cond="two && !show_home && !missing")
ui.derive("one_home", cond="one && show_home && !missing")
ui.derive("one_rail", cond="one && !show_home && !missing")

_TAB_PAGES = {"code": "move", "scene": "v.scene"}
FOUND_MAX = 40
QUERY_MIN = 2

_book = [None]
_trails = {}                    # id(engine) -> [(page, step, scroll_y), ...]
_body = [None, ()]              # (page, its steps) inflated last
_shots = {}                     # (pid, step_i) -> (order, layer/Image), LRU of _SHOT_LRU
_shot_seq = [0]
_want = [None]                  # (page, deep) the console asked for since the book opened
_mode = [False, False]          # [two-pane desk, opened deep by Editor]
_room = [0, 0, 1, False]        # [w, h, fs, desk]
_jump_steps = {}                # id(engine) -> target step index to scroll to after next layout
_jump_ys = {}                   # id(engine) -> target pixel scroll_y to restore after next layout
_next_pid = [""]                # next chapter id for the chapter footer button
_active_code = ["code"]         # which code editor key received the last mouse/context press
_last_sy = [0]                  # last observed scroll_y of "chapter"
_resume = ["", 0, 0]            # persisted (pid, step_i, scroll_y) for Continue reading
_prefs_ref = [None]             # active HandbookAppLayer's ctx.prefs handle
_carts_ref = [None]             # active HandbookAppLayer's ctx.carts handle
_nav_ref = [None]               # active HandbookAppLayer's ctx.nav handle
_see_ids = [""] * MAX_SEE       # destination pids for the current verb's See also chips
_page_card = [""]               # chapter/recipe title card image name
_page_num = [0]                 # 1-based chapter number (0 if none)
_example_id = [""]              # seeded cart id for current Do recipe's "Open in Editor"
_moy_poses = ["tip"] * MAX_STEPS


def _board_host():
    return _ud.input_kind()


def _board_tags():
    desk = _room[3]
    host = _board_host()
    tags = {"desk" if desk else "handheld", "touch", "sd", "host:" + host}
    if host in ("keys", "tdeck"):
        tags.add("keys")
    if host == "pad":
        tags.add("pad")
    return tags


def _trail_of(eng=None):
    if eng is None:
        eng = ui._NOW.app
    return _trails.setdefault(id(eng), [])


def book():
    if _book[0] is None:
        _book[0] = _hb.Book()
    return _book[0]


def _shelf_for_pid(pid):
    k = book().kind(pid)
    if k in ("start", "first"):
        return "learn"
    if k == "tricks":
        return "do"
    return "lookup"


def _fill(part):
    b = book()
    tags = _board_tags()
    rows = []
    if part == "home":
        # Quick-access rail beside Book Home on P4 desk: key Start here + all 5 First game chapters.
        for pid in ("hello", "around", "editor"):
            if b.has(pid) and b.visible(pid, tags):
                rows.append({"id": pid, "title": b.title(pid), "group": "Start here", "sub": ""})
        for n, pid in enumerate(b.pages("first", tags), 1):
            rows.append({"id": pid, "title": "%02d · %s" % (n, b.title(pid)),
                         "group": "Make your first game", "sub": ""})
    elif part == "learn":
        for pid in b.pages("start", tags):
            rows.append({"id": pid, "title": b.title(pid), "group": "Start here", "sub": ""})
        for n, pid in enumerate(b.pages("first", tags), 1):
            rows.append({"id": pid, "title": "%02d · %s" % (n, b.title(pid)),
                         "group": "Make your first game", "sub": "Chapter %d" % n})
    elif part == "do":
        for pid in b.pages("tricks", tags):
            rows.append({"id": pid, "title": b.title(pid), "group": b.group(pid) or "Game recipes", "sub": ""})
    else:
        for pid in b.pages("cheats", tags):
            rows.append({"id": pid, "title": b.title(pid), "group": "Cheat sheets", "sub": ""})
        for pid in b.pages("verbs", tags):
            rows.append({"id": pid, "title": b.title(pid), "group": b.group(pid), "sub": ""})
    s.pages = rows


def search(query):
    """The pages whose words hold `query`, across every part and case
    blind: those whose title holds it first, then the rest, each in the
    book's order; at most FOUND_MAX (`handbook_book.Book.find`)."""
    return book().find(query, FOUND_MAX, tags=_board_tags())


def _found():
    rows = []
    for pid, badge, snippet in book().find_rich(s.query, FOUND_MAX, tags=_board_tags()):
        rows.append({"id": pid, "title": book().title(pid), "group": badge, "sub": snippet})
    s.pages = rows


def _sync_home_flags():
    searching = _searching()
    s.show_home = (s.part == "home") and not searching
    s.show_rail = not s.show_home


def _sync_resume_labels():
    b = book()
    rpid, rstep, _rsy = _resume
    if rpid and b.has(rpid):
        title = b.title(rpid)
        steps = b.body(rpid)["s"]
        if len(steps) > 1:
            s.resume_label = "Resume: %s (Step %d)" % (title, rstep + 1)
        else:
            s.resume_label = "Resume: %s" % title
        s.resume_sub = "Pick up right where you left off."
    else:
        s.resume_label = "Start here"
        s.resume_sub = "Learn the console and make your first game."


def _save_resume(update_ui=True):
    if not s.pid or not book().has(s.pid):
        return
    sy = _last_sy[0] if _last_sy[0] >= 0 else 0
    _resume[0], _resume[1], _resume[2] = s.pid, s.step_i, sy
    if update_ui:
        _sync_resume_labels()
    prefs = _prefs_ref[0]
    if prefs is not None:
        try:
            prefs.set("last_pid", s.pid)
            prefs.set("last_step", int(s.step_i))
            prefs.set("last_scroll", int(sy))
        except Exception:  # noqa: BLE001
            pass


def _sync_crumb(eng=None):
    tr = _trail_of(eng)
    if tr:
        pid, step, _sy = tr[-1]
        b = book()
        title = b.title(pid) if b.has(pid) else pid
        steps = b.body(pid)["s"] if b.has(pid) else ()
        if len(steps) > 1:
            s.crumb_label = "Back to %s (Step %d)" % (title, step + 1)
        else:
            s.crumb_label = "Back to %s" % title
        s.has_crumb = True
    else:
        s.has_crumb = False
        s.crumb_label = ""
    _sync_body_sizes()


def searched():
    if len(s.query.strip()) >= QUERY_MIN:
        _found()
    else:
        _fill(s.part)
    _sync_home_flags()
    ui.focus("query")


def _steps(pid):
    key = (pid, _room[3], _board_host())
    if _body[0] != key:
        raw = book().body(pid) if pid else {"s": ()}
        resolved = dict(raw)
        resolved["s"] = book().resolve_steps(raw["s"], _board_tags(), _board_host(), _room[3]) if pid else ()
        _body[0], _body[1] = key, resolved
    return _body[1]["s"]


def _page_body(pid):
    _steps(pid)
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


def _sync_body_sizes():
    desk = _room[3]
    sizes = []
    if s.has_crumb:
        sizes.append(str(34 if desk else 24))
    if s.multi_step:
        sizes.append(str(34 if desk else 24))
    sizes.append("1*")
    s.body_sizes = " ".join(sizes)


def _load_steps():
    steps = _steps(s.pid)
    pbody = _page_body(s.pid)
    n = min(len(steps), MAX_STEPS)
    s.step_n = n
    s.multi_step = n > 1
    s.copied = False
    s.copied_i = -1
    b = book()
    card_name = pbody.get("card", "")
    _page_card[0] = card_name if (card_name and b.picture_size(card_name)) else ""
    first_pages, recipes = b.pages("first"), b.pages("tricks")
    if s.pid in first_pages:            # a card's number: its chapter's, or its recipe's on the Do shelf
        _page_num[0] = first_pages.index(s.pid) + 1
        s.card_sub = "Chapter %02d · Make your first game" % _page_num[0]
    elif s.pid in recipes:
        _page_num[0] = recipes.index(s.pid) + 1
        s.card_sub = "Recipe %02d · Game recipes" % _page_num[0]
    else:
        _page_num[0] = 0
        s.card_sub = b.group(s.pid) or ""
    s.has_card = bool(_page_card[0])
    ex_id = pbody.get("cart", "")
    _example_id[0] = ex_id
    s.has_example = bool(ex_id)
    if ex_id:
        nice = " ".join(w[0].upper() + w[1:] for w in ex_id.split(".")[-1].split("_") if w)
        s.example_title = "Read it in a real game: %s" % nice
    else:
        s.example_title = ""
    is_v = b.has(s.pid) and b.kind(s.pid) == "verbs"
    s.is_verb = is_v
    s.verb_group = b.group(s.pid) if is_v else ""
    s.verb_sig = steps[0].get("h", "") if (is_v and n) else ""
    vargs = steps[0].get("args", ()) if (is_v and n) else ()
    s.verb_args = [{"k": str(idx), "name": nm, "desc": desc} for idx, (nm, desc) in enumerate(vargs)]
    s.has_args = bool(vargs)
    see = steps[0].get("see", ()) if (is_v and n) else ()
    s.has_see = bool(see)
    for k in range(MAX_SEE):
        if k < len(see) and b.has(see[k]):
            _see_ids[k] = see[k]
            setattr(s, "see%d_on" % k, True)
            setattr(s, "see%d_lbl" % k, b.title(see[k]))
        else:
            _see_ids[k] = ""
            setattr(s, "see%d_on" % k, False)
            setattr(s, "see%d_lbl" % k, "")
    any_code = False
    any_pic = False
    for i in range(MAX_STEPS):
        on = i < n
        setattr(s, "s%d_on" % i, on)
        if not on:
            setattr(s, "s%d_h" % i, "")
            setattr(s, "s%d_has_h" % i, False)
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
            setattr(s, "s%d_goal" % i, "")
            setattr(s, "s%d_gl" % i, [])
            setattr(s, "s%d_has_g" % i, False)
            setattr(s, "s%d_moy_p" % i, "")
            setattr(s, "s%d_ml" % i, [])
            setattr(s, "s%d_has_m" % i, False)
            continue
        st = steps[i]
        head_txt = s.title if (is_v and i == 0) else st.get("h", "")
        setattr(s, "s%d_h" % i, head_txt)
        code = st.get("c", "").rstrip("\n")
        has_c = bool(code)
        # Hide the header row on a title-card intro step (no heading, no code).
        setattr(s, "s%d_has_h" % i, bool(head_txt) or has_c)
        words = st.get("p", "")
        for lang, k in (("Python", "py"), ("Lua", "lua")):
            if st.get(k):
                words += ("\n\n" if words else "") + lang + ": " + st[k]
        setattr(s, _wname(i), words)
        setattr(s, _lname(i), [{"k": str(idx), "to": to} for idx, to in enumerate(st.get("l", ()))])
        setattr(s, "s%d_has_w" % i, bool(words))
        getattr(s, _cname(i)).set_text(code)
        setattr(s, "s%d_has_c" % i, has_c)
        any_code = any_code or has_c
        img_sz = None if has_c else book().picture_size(st.get("img", ""))
        has_cv = bool(st.get("cv"))
        has_p = bool(st.get("pic") and has_c) or img_sz is not None or has_cv
        any_pic = any_pic or has_p
        goal = st.get("goal", "")
        setattr(s, "s%d_goal" % i, goal)
        setattr(s, "s%d_gl" % i, [{"k": str(idx), "to": to} for idx, to in enumerate(st.get("gl", ()))])
        setattr(s, "s%d_has_g" % i, bool(goal))
        moy_p = st.get("moy_p", "")
        _moy_poses[i] = st.get("moy", "tip")
        setattr(s, "s%d_moy_p" % i, moy_p)
        setattr(s, "s%d_ml" % i, [{"k": str(idx), "to": to} for idx, to in enumerate(st.get("ml", ()))])
        setattr(s, "s%d_has_m" % i, bool(moy_p))
        tip = st.get("try", "")
        setattr(s, "s%d_try" % i, tip)
        setattr(s, "s%d_tl" % i, [{"k": str(idx), "to": to} for idx, to in enumerate(st.get("tl", ()))])
        setattr(s, "s%d_has_t" % i, bool(tip))
    s.has_code = any_code
    s.has_pic = any_pic
    s.pic_gen += 1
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


_RAIL = 216
_TWO_W = 600                    # the narrowest window the rail and a page share
_MAX_BODY_W = 860               # comfortable reading measure on wide desktop screens
_HERO_H = 270                   # the shortest page (fs 1 rows) whose home holds its picture too
_TABS = 28
_FIELD = 28
_FIELD_HH = 22
_GAP = 6
_PAD = 8


def _fit():
    w, h, fs, desk = _room
    if not w:
        w, h, fs, desk = 320, 240, 1, False
    su = 1 if desk else fs
    sc = _lb.scale(fs)
    s.hero = h >= _HERO_H * su
    gap_px = 12 if desk else _GAP * sc
    aw = 2 * _PAD * sc + (_RAIL * su + gap_px if _mode[0] else 0)
    raw_bw = max(120, w - aw)
    if _mode[0] and raw_bw > _MAX_BODY_W:
        s.page_cols = "1* %d" % (raw_bw - _MAX_BODY_W)
        bw = _MAX_BODY_W
    else:
        s.page_cols = "1* 0"
        bw = raw_bw
    wide_row = bw >= 380 * su
    badge_w = 28 if desk else 20
    copy_w = 104 if desk else 80
    steps = _steps(s.pid)
    n = min(len(steps), MAX_STEPS)
    any_pic_u = False
    for i in range(n):
        st = steps[i]
        has_c = bool(st.get("c", "").rstrip("\n"))
        hdr_c = has_c and desk
        if s.multi_step:
            hdr = "%d 1* %d" % (badge_w, copy_w) if hdr_c else "%d 1*" % badge_w
        else:
            hdr = "1* %d" % copy_w if hdr_c else "1*"
        setattr(s, "s%d_hdr" % i, hdr)
        img_sz = None if has_c else book().picture_size(st.get("img", ""))
        has_cv = bool(st.get("cv"))
        has_stage = bool(st.get("pic") and has_c)
        side = has_stage and wide_row
        pic_u = (has_stage and not side) or (img_sz is not None) or has_cv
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
            if has_cv:
                setattr(s, "s%d_pic_h" % i, 176 if desk else 128)
            elif img_sz is not None:
                sw, sh = img_sz
                avail_w = max(80, (bw - 24 * sc) // su)
                k = avail_w // sw
                if k >= 1:
                    ph = sh * min(k, 2)
                else:
                    ph = max(48, avail_w * sh // sw)
                setattr(s, "s%d_pic_h" % i, min(ph, max(60, (h - (240 if desk else 70 * sc)) // su)))
            elif has_stage:
                avail_w = max(80, (bw - 24 * sc) // su)
                ph = min(_hb.STAGE_H, max(72, avail_w * _hb.STAGE_H // _hb.STAGE_W))
                setattr(s, "s%d_pic_h" % i, ph)
    s.pic_row = any_pic_u
    _sync_body_sizes()
    _sync_step_meta(s.step_i)


def show_page(pid, step=0, scroll_y=None):
    """Page `pid` shown at `step` (or exact `scroll_y`), its shelf's rail on
    show with it."""
    b = book()
    if not b.ok or not b.has(pid):
        return
    shelf = _shelf_for_pid(pid)
    if s.part != shelf and not _searching():
        s.part = shelf
        _fill(shelf)
    s.show_home = False
    s.show_rail = True
    s.sel = pid
    s.pid = pid
    s.title = b.title(pid)
    _load_steps()
    _sync_step_meta(step)
    _sync_crumb()
    eid = id(ui._NOW.app)
    if scroll_y is not None:
        _jump_ys[eid] = max(0, int(scroll_y))
        _jump_steps.pop(eid, None)
        _last_sy[0] = _jump_ys[eid]
    elif step > 0:
        _jump_steps[eid] = step
        _jump_ys.pop(eid, None)
    else:
        _jump_ys[eid] = 0
        _jump_steps.pop(eid, None)
        _last_sy[0] = 0
    _save_resume()


def _roomy(two):
    s.roomy = two


def opened():
    b = book()
    s.missing = not b.ok
    s.verbs_lbl = "%d Verbs" % len(b.pages("verbs"))
    _mode[1] = False
    _want[0] = None
    del _trail_of()[:]
    _sync_crumb()
    _resume[0], _resume[1], _resume[2] = "", 0, 0     # this console's record or none, never a past run's
    if b.ok:
        prefs = _prefs_ref[0]
        if prefs is not None:
            rpid = prefs.get("last_pid", "") or ""
            rstep = int(prefs.get("last_step", 0) or 0)
            rsy = int(prefs.get("last_scroll", 0) or 0)
            if rpid and b.has(rpid):
                _resume[0], _resume[1], _resume[2] = rpid, rstep, rsy
        _sync_resume_labels()
        if _searching():
            _found()
        else:
            s.part = "home"
            _fill("home")
        _sync_home_flags()
        if not s.show_home and s.pages:
            if not any(r.id == s.sel for r in s.pages):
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
    del _trail_of()[:]
    _sync_crumb()
    s.query = ""
    _fill(s.part)
    _sync_home_flags()
    if not s.show_home and s.pages:
        show_page(s.pages[0].id)


def _start():
    s.part = "learn"
    part_changed()


def open_shelf(arg):
    if arg in PARTS:
        s.part = arg
        part_changed()


def open_quick(arg):
    if book().has(arg):
        del _trail_of()[:]
        _sync_crumb()
        show_page(arg)
        _alone()
        _mode[1] = False


def resume_reading():
    b = book()
    rpid, rstep, rsy = _resume
    if rpid and b.has(rpid):
        del _trail_of()[:]
        _sync_crumb()
        show_page(rpid, rstep, scroll_y=rsy)
        _alone()
        _mode[1] = False
    else:
        open_quick("hello")


def pick(row):
    _want[0] = None
    del _trail_of()[:]
    _sync_crumb()
    show_page(row.id)
    _alone()
    _mode[1] = False


def follow(row):
    if not book().has(row.to):
        return
    sy = _last_sy[0] if _last_sy[0] >= 0 else 0
    _trail_of().append((s.pid, s.step_i, sy))
    show_page(row.to)
    _alone()


def see_chip(arg):
    k = int(arg)
    if 0 <= k < MAX_SEE:
        to = _see_ids[k]
        if to and book().has(to):
            sy = _last_sy[0] if _last_sy[0] >= 0 else 0
            _trail_of().append((s.pid, s.step_i, sy))
            show_page(to)
            _alone()


def unlink():
    tr = _trail_of()
    if tr:
        pid, step, sy = tr.pop()
        show_page(pid, step, scroll_y=sy)


def moved(row):
    if not s.show_home or _searching():
        show_page(row.id)


def prev():
    if s.step_i > 0:
        s.copied = False
        s.copied_i = -1
        eid = id(ui._NOW.app)
        _jump_steps[eid] = s.step_i - 1
        _jump_ys.pop(eid, None)
        _sync_step_meta(s.step_i - 1)


def next_step():
    if s.step_i + 1 < s.step_n:
        s.copied = False
        s.copied_i = -1
        eid = id(ui._NOW.app)
        _jump_steps[eid] = s.step_i + 1
        _jump_ys.pop(eid, None)
        _sync_step_meta(s.step_i + 1)


def open_example():
    """Open the Do recipe's real example cart directly in the Editor."""
    ex_id = _example_id[0]
    carts, nav = _carts_ref[0], _nav_ref[0]
    if not ex_id or carts is None or nav is None:
        return
    for c in carts.all():
        if c.get("id") == ex_id:
            nav.edit(c)
            return


def next_chapter():
    if _next_pid[0] and book().has(_next_pid[0]):
        show_page(_next_pid[0])


def copy():
    s.menu = False
    doc = getattr(s, _active_code[0], s.code)
    if doc.sel:
        doc.copy()
    else:
        copy_code()


def copy_step(arg):
    i = int(arg)
    if 0 <= i < MAX_STEPS:
        s.menu = False
        doc = getattr(s, _cname(i))
        doc.select_all()
        doc.copy()
        s.copied = True
        s.copied_i = i


def copy_code():
    i = s.step_i
    if not (0 <= i < s.step_n and getattr(s, "s%d_has_c" % i)):
        for k in range(s.step_n):
            if getattr(s, "s%d_has_c" % k):
                i = k
                break
    copy_step(str(i))


def code_menu(at=""):
    if at:
        s.menu_at = at
    s.menu = True


def close_menu():
    s.menu = False


ui.hook("opened", opened)
ui.hook("part_changed", part_changed)
ui.hook("searched", searched)
ui.hook("moved", moved, takes="row")
ui.action("pick", "Open", pick, takes="row")
ui.action("follow", "Open", follow, takes="row")
ui.action("back_crumb", "Back", unlink, when="has_crumb", off="hide", hint="")
ui.action("resume", "Continue", resume_reading, hint="")
ui.action("open_shelf", "Open", open_shelf, takes="arg", hint="")
ui.action("open_learn", "Learn", lambda: open_shelf("learn"), hint="")
ui.action("open_do", "Do", lambda: open_shelf("do"), hint="")
ui.action("open_lookup", "Look up", lambda: open_shelf("lookup"), hint="")
ui.action("open_quick", "Open", open_quick, takes="arg", hint="")
ui.action("see_chip", "Open", see_chip, takes="arg", hint="")
ui.action("open_example", "Open in Editor", open_example, when="has_example", off="hide", hint="")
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
            if lay is not None and st.get("ann"):
                _draw_annotations(lay, st["ann"])
        except Exception:  # noqa: BLE001
            lay = None
    elif st.get("img"):
        lay = book().picture(st["img"])
    _shot_seq[0] += 1
    _shots[key] = (_shot_seq[0], lay)
    return lay


def _draw_annotations(lay, spec):
    """Draw crisp 1-px MOY64 doodle annotations (`ring:x,y,r,c;tag:x,y,text,c`)
    directly onto the 160x120 stage layer."""
    for part in spec.split(";"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        kind, body = part.split(":", 1)
        vals = body.split(",")
        try:
            if kind == "ring" and len(vals) >= 4:
                lay.circb(int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3]))
            elif kind == "tag" and len(vals) >= 4:
                tx, ty, txt, col = int(vals[0]), int(vals[1]), vals[2], int(vals[3])
                tw = len(txt) * 8 + 6
                lay.rect(tx, ty, tw, 12, 0)
                lay.rectb(tx, ty, tw, 12, col)
                lay.print(txt, tx + 3, ty + 2, col)
        except Exception:  # noqa: BLE001
            pass


# Compact 5x7 chunky bitmap digits for two-tone chapter numerals ("01".."05").
_DIGITS = {
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F),
    "3": (0x0E, 0x11, 0x01, 0x06, 0x01, 0x11, 0x0E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
}


def _draw_chapter_digits(cv, num, x, y, scale):
    txt = "%02d" % num
    ox = x
    for ch in txt:
        rows = _DIGITS.get(ch, _DIGITS["0"])
        for ry, bits in enumerate(rows):
            for rx in range(5):
                if bits & (1 << (4 - rx)):
                    cv.rect(ox + rx * scale + scale, y + ry * scale + scale, scale, scale, 1)
                    cv.rect(ox + rx * scale, y + ry * scale, scale, scale, 10 if ry < 4 else 9)
        ox += 6 * scale


def draw_chapter_card(cv, x, y, w, h):
    if _page_card[0]:
        _draw_named_pic(cv, _page_card[0], x, y, w, h)


def draw_chapter_num(cv, x, y, w, h):
    if _page_num[0] > 0:
        sc = 3 if _room[3] else 2
        _draw_chapter_digits(cv, _page_num[0], x + 2, y + max(0, (h - 7 * sc) // 2), sc)


def _moy_draw(step_i, cv, x, y, w, h):
    cv.rect(x, y, w, h, ui.colors()["surface"])
    pose = _moy_poses[step_i]
    pref = "moy_close_" if _room[3] else "moy_wide_"
    alt = "moy_wide_" if _room[3] else "moy_close_"
    for name in (pref + pose, pref + "tip", alt + pose, alt + "tip"):
        if _draw_named_pic(cv, name, x, y, w, h, silent=True):
            return
    _draw_named_pic(cv, pref + "tip", x, y, w, h)


def _draw_named_pic(cv, name, x, y, w, h, fallback_color=None, silent=False):
    """Draw a named `.moyimg` picture from `book().picture(name)` at exact
    integer scale (or centred aspect fit), with a crisp fallback card if absent."""
    img = book().picture(name)
    if img is not None:
        sw, sh = img.w, img.h
        k = min(w // sw, h // sh)
        if k >= 1:
            tw, th_ = sw * k, sh * k
        elif w * sh <= h * sw:
            tw = w
            th_ = max(1, (tw * sh + sw // 2) // sw)
        else:
            th_ = h
            tw = max(1, (th_ * sw + sh // 2) // sh)
        tx = x + (w - tw) // 2
        ty = y + (h - th_) // 2
        cv.image(img, 0, 0, sw, sh, tx, ty, tw, th_)
        return True
    if silent:
        return False
    th = ui.colors()
    cv.rect(x, y, w, h, fallback_color if fallback_color is not None else th["surface"])
    cv.rectb(x, y, w, h, th["border"])
    return False


def draw_home_hero(cv, x, y, w, h):
    if _draw_named_pic(cv, "ch5", x, y, w, h, silent=True):
        return
    th = ui.colors()
    cv.rect(x, y, w, h, 1)
    cv.rectb(x, y, w, h, th["border"])


def _draw_palette_sheet(cv, x, y, w, h):
    """64 Colours cheat sheet: 8x8 MOY64 swatch grid with index numbers 0..63."""
    cols, rows = 8, 8
    cw = max(16, w // cols)
    ch = max(12, h // rows)
    gx = x + (w - cw * cols) // 2
    gy = y + (h - ch * rows) // 2
    # Light colours take dark ink (0), dark colours take white ink (7).
    light = {6, 7, 9, 10, 11, 14, 15, 22, 23, 26, 27, 29, 30, 31, 38, 39, 43, 46, 47, 54, 55, 59, 62, 63}
    for idx in range(64):
        cx = gx + (idx % cols) * cw
        cy = gy + (idx // cols) * ch
        cv.rect(cx + 1, cy + 1, cw - 2, ch - 2, idx)
        txt = str(idx)
        ink = 0 if idx in light else 7
        tx = cx + (cw - len(txt) * 8) // 2
        ty = cy + (ch - 8) // 2
        if tx >= cx + 1 and ty >= cy + 1:
            cv.print(txt, tx, ty, ink)


def _draw_grid_sheet(cv, x, y, w, h):
    """Screen & Tiles cheat sheet: coordinate diagram with 8x8 tile grid."""
    th = ui.colors()
    pad = 10
    bx, by = x + pad, y + pad
    bw, bh = max(80, w - 2 * pad), max(60, h - 2 * pad)
    cv.rect(bx, by, bw, bh, 1)
    # 8x8-style grid lines
    step = max(12, min(bw // 10, bh // 6))
    for gx in range(bx + step, bx + bw, step):
        cv.line(gx, by, gx, by + bh - 1, 5)
    for gy in range(by + step, by + bh, step):
        cv.line(bx, gy, bx + bw - 1, gy, 5)
    cv.rectb(bx, by, bw, bh, 12)
    # Highlight one 8x8 tile
    cv.rect(bx + step, by + step, step, step, 10)
    cv.rectb(bx + step, by + step, step, step, 7)
    cv.print("(0,0)", bx + 4, by + 4, 10)
    cv.print("x ->", bx + bw // 2 - 16, by + 4, 7)
    cv.print("8x8", bx + step * 2 + 4, by + step + 2, 10)
    cv.print("(W-1,H-1)", max(bx + 4, bx + bw - 76), by + bh - 12, 10)
    cv.rectb(x, y, w, h, th["border"])


def _pic_draw(step_i, cv, x, y, w, h):
    steps = _steps(s.pid)
    st = steps[step_i] if step_i < len(steps) else {}
    cv_kind = st.get("cv", "")
    if cv_kind == "palette":
        _draw_palette_sheet(cv, x, y, w, h)
        return
    if cv_kind == "grid":
        _draw_grid_sheet(cv, x, y, w, h)
        return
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


def _badge_draw(step_i, cv, x, y, w, h):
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
    tw, th_ = _ud.print_size(txt)       # the print font's: the theme's face, not an 8px cell
    cv.print(txt, bx + (side - tw) // 2, by + (side - th_) // 2, fg)




# Each step's canvases draw through a function of the module (the pages compile
# ahead of time, which names a canvas's draw), one per step slot.

def _badge0(cv, x, y, w, h):
    _badge_draw(0, cv, x, y, w, h)


def _badge1(cv, x, y, w, h):
    _badge_draw(1, cv, x, y, w, h)


def _badge2(cv, x, y, w, h):
    _badge_draw(2, cv, x, y, w, h)


def _badge3(cv, x, y, w, h):
    _badge_draw(3, cv, x, y, w, h)


def _badge4(cv, x, y, w, h):
    _badge_draw(4, cv, x, y, w, h)


def _badge5(cv, x, y, w, h):
    _badge_draw(5, cv, x, y, w, h)


def _badge6(cv, x, y, w, h):
    _badge_draw(6, cv, x, y, w, h)


def _badge7(cv, x, y, w, h):
    _badge_draw(7, cv, x, y, w, h)


_BADGES = (_badge0, _badge1, _badge2, _badge3, _badge4, _badge5, _badge6, _badge7)


def _pic0(cv, x, y, w, h):
    _pic_draw(0, cv, x, y, w, h)


def _pic1(cv, x, y, w, h):
    _pic_draw(1, cv, x, y, w, h)


def _pic2(cv, x, y, w, h):
    _pic_draw(2, cv, x, y, w, h)


def _pic3(cv, x, y, w, h):
    _pic_draw(3, cv, x, y, w, h)


def _pic4(cv, x, y, w, h):
    _pic_draw(4, cv, x, y, w, h)


def _pic5(cv, x, y, w, h):
    _pic_draw(5, cv, x, y, w, h)


def _pic6(cv, x, y, w, h):
    _pic_draw(6, cv, x, y, w, h)


def _pic7(cv, x, y, w, h):
    _pic_draw(7, cv, x, y, w, h)


_PICS = (_pic0, _pic1, _pic2, _pic3, _pic4, _pic5, _pic6, _pic7)


def _moy0(cv, x, y, w, h):
    _moy_draw(0, cv, x, y, w, h)


def _moy1(cv, x, y, w, h):
    _moy_draw(1, cv, x, y, w, h)


def _moy2(cv, x, y, w, h):
    _moy_draw(2, cv, x, y, w, h)


def _moy3(cv, x, y, w, h):
    _moy_draw(3, cv, x, y, w, h)


def _moy4(cv, x, y, w, h):
    _moy_draw(4, cv, x, y, w, h)


def _moy5(cv, x, y, w, h):
    _moy_draw(5, cv, x, y, w, h)


def _moy6(cv, x, y, w, h):
    _moy_draw(6, cv, x, y, w, h)


def _moy7(cv, x, y, w, h):
    _moy_draw(7, cv, x, y, w, h)


_MOYS = (_moy0, _moy1, _moy2, _moy3, _moy4, _moy5, _moy6, _moy7)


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


def _home_desk():
    """Book Home on P4 desk: hero + Continue reading, featured shelves, and Look up strip."""
    with ui.scroll("home_desk", shown="show_home"):
        with ui.group("", look="card"):
            with ui.split("row", sizes="196 1*", gap=12, pad=6):
                ui.canvas("home_hero_d", draw_home_hero, h=88, reads=["pic_gen"], mark=False)
                with ui.group("", gap=4):
                    ui.label("Play games, then make your own", face="title")
                    ui.label("{resume_sub}", tone="dim", wrap="word")
                    with ui.row("home_cta", gap=8, wrap=True):
                        ui.button("resume", label="{resume_label}", kind="primary")
                        ui.button("open_shelf", arg="learn", label="Browse Learn")
        with ui.split("row", sizes="1* 1*", gap=10, pad=0):
            with ui.group("", look="card"):
                ui.label("Learn · Make your first game", face="caption", tone="value")
                ui.button("open_quick", arg="hero", label="01 · Draw a hero", grow=True)
                ui.button("open_quick", arg="move", label="03 · Make it move", grow=True)
            with ui.group("", look="card"):
                ui.label("Do · Game recipes", face="caption", tone="value")
                ui.button("open_quick", arg="aabb", label="Boxes that touch", grow=True)
                ui.button("open_shelf", arg="do", label="All game recipes", grow=True)
        with ui.group("", look="card"):
            ui.label("Look up · Cheat sheets & verbs", face="caption", tone="value")
            with ui.row("home_lookup", gap=6, pad=6, wrap=True):
                ui.button("open_quick", arg="cheat.colours", label="64 Colours")
                ui.button("open_quick", arg="cheat.keys", label="Keys & Buttons")
                ui.button("open_quick", arg="cheat.grid", label="Screen & Tiles")
                ui.button("open_quick", arg="cheat.blocks", label="Blocks Map")
                ui.button("open_shelf", arg="lookup", label="{verbs_lbl}")


def _home_handheld():
    """Book Home on S3 (480x320) and T-Deck (320x240): Continue and the three
    shelves, all in one screen; the picture only where the page is _HERO_H tall."""
    with ui.scroll("home_hh", shown="show_home"):
        with ui.group("", look="card"):
            with ui.split("row", sizes="{@desk?160 1*:112 1*}", gap=6, pad=0, shown="hero"):
                ui.canvas("home_hero_h", draw_home_hero, h=40, reads=["pic_gen"], mark=False)
                ui.label("Play games, then make your own", face="title", wrap="word")
            ui.link("resume", "{resume_sub}", label="{resume_label}")
        with ui.split("row", sizes="1* 1* 1*", gap=6, pad=6):    # in line with the card over it
            ui.button("open_learn", label="Learn", look="hero")
            ui.button("open_do", label="Do", look="hero")
            ui.button("open_lookup", label="Look up", look="hero")


def _step_card(i):
    with ui.group("", look="card", shown="s%d_on" % i):
        with ui.split("row", sizes="{s%d_hdr}" % i, gap=8, pad=8, shown="s%d_has_h" % i):
            ui.canvas("sh%d" % i, _BADGES[i], h="{@desk?26:20}", reads=["pid", "step_i", "step_n"],
                      mark=False, shown="multi_step")
            ui.label("{s%d_h}" % i, face="title")
            ui.button("copy_step", arg=str(i),
                      label="{copied_i = %d?Copied:Copy}" % i,
                      icon="{copied_i = %d?check:copy}" % i,
                      shown="s%d_has_c && @desk" % i)
        with ui.row("cp%d" % i, gap=6, pad=6, shown="s%d_has_c && !@desk" % i):
            ui.button("copy_step", arg=str(i),
                      label="{copied_i = %d?Copied:Copy code}" % i,
                      icon="{copied_i = %d?check:copy}" % i)
        ui.text_view(_wname(i), face="ui", wrap="word", links=_lname(i), on="follow",
                     shown="s%d_has_w" % i)
        ui.label("Goal", face="caption", tone="value", shown="s%d_has_g" % i)
        ui.text_view("s%d_goal" % i, face="ui", wrap="word", links="s%d_gl" % i, on="follow",
                     shown="s%d_has_g" % i)
        with ui.split("row", sizes="{s%d_row}" % i, gap=10, pad=8, shown="s%d_has_c" % i):
            ui.text_editor(_cname(i), look="ring")
            ui.canvas("pic%d" % i, _PICS[i], h="{s%d_pic_h}" % i,
                      reads=["pic_gen", "pid"], mark=False, shown="s%d_side" % i)
        ui.canvas("pic_u%d" % i, _PICS[i], h="{s%d_pic_h}" % i,
                  reads=["pic_gen", "pid"], mark=False, shown="s%d_pic_u" % i)
        with ui.split("row", sizes="{@desk?44 1*:24 1*}", gap=10, pad=8, shown="s%d_has_m" % i):
            ui.canvas("moy%d" % i, _MOYS[i], h="{@desk?38:20}", reads=["pid"], mark=False)
            ui.text_view("s%d_moy_p" % i, face="ui", wrap="word", links="s%d_ml" % i, on="follow")
        ui.label("Try it", face="caption", tone="value", shown="s%d_has_t" % i)
        ui.text_view("s%d_try" % i, face="ui", wrap="word", links="s%d_tl" % i, on="follow",
                     shown="s%d_has_t" % i)


def _verb_cards():
    """Verb-page structured cards: signature pill, argument grid, and See also chips."""
    with ui.group("", look="card", shown="is_verb"):
        ui.label("{verb_group}", face="caption", tone="value")
        ui.label("{verb_sig}", face="mono", wrap="word")
    with ui.group("Arguments", look="card", shown="has_args"):
        with ui.rows("verb_args"):
            ui.info("{.name}", "{.desc}")
    with ui.group("See also", look="card", shown="has_see"):
        with ui.row("see_row", gap=8, pad=10, wrap=True):
            for k in range(MAX_SEE):
                ui.button("see_chip", arg=str(k), label="{see%d_lbl}" % k, shown="see%d_on" % k)


def _chapter_body(pad=0, shown=None):
    """A chapter: optional return breadcrumb + pinned sticky `Step N of M` header
    above one `ui.scroll` containing all numbered step cards."""
    kw = {"shown": shown} if shown else {}
    with ui.split("col", sizes="{body_sizes}", gap=4, pad=pad, **kw):
        with ui.row("crumb_row", shown="has_crumb"):
            ui.button("back_crumb", label="{crumb_label}", icon="back", grow=True)
        with ui.split("col", sizes="{@desk?26 2:18 2}", gap=2, pad=0, shown="multi_step"):
            with ui.split("row", sizes="1* 72", gap=6, pad=0):
                ui.label("{sticky_text}", face="caption", tone="value")
                ui.canvas("sticky_dots", draw_sticky_dots, h=18, reads=["step_i", "step_n"], mark=False)
            ui.canvas("sticky_bar", draw_sticky_bar, h=2, reads=["step_i", "step_n"], mark=False)
        with ui.scroll("chapter"):
            with ui.group("", look="card", shown="has_card"):
                with ui.split("row", sizes="{@desk?48 1* 160:26 1* 80}", gap=10, pad=8):
                    ui.canvas("ch_num", draw_chapter_num, h="{@desk?32:18}", reads=["pid"], mark=False)
                    with ui.group(""):
                        ui.label("{title}", face="title")
                        ui.label("{card_sub}", face="caption", tone="dim")
                    ui.canvas("ch_card", draw_chapter_card, h="{@desk?76:36}", reads=["pid", "pic_gen"], mark=False)
            for i in range(MAX_STEPS):
                _step_card(i)
            _verb_cards()
            with ui.group("", look="card", shown="has_example"):
                with ui.split("row", sizes="{@desk?1* 148:1* 116}", gap=8, pad=8):
                    ui.label("{example_title}", face="caption", tone="value", wrap="word")
                    ui.button("open_example", label="Open in Editor", kind="primary")
            ui.button("next_chapter", label="{next_ch_label}", kind="primary", shown="has_next_ch")


def _code_menu():
    with ui.popover("code_menu", at="{menu_at}", shown="menu", close="close_menu", w="{@desk?200:140}"):
        with ui.menu(""):
            ui.item("copy", icon="copy")
            ui.item("copy_code", icon="copy")


def book_page():
    with ui.page("Handbook"):
        ui.empty("No handbook here", icon="handbook", lines=["This console was built without its pages."],
                 shown="missing")
        with ui.split("col", sizes=(_TABS, "1*"), gap=10, shown="two && !missing"):
            ui.tabs("part", "PARTS", on="part_changed")
            with ui.split("row", sizes=(_RAIL, "1*"), gap=12, pad=0):
                with ui.split("col", sizes=(_FIELD, "1*"), gap=8, pad=0):
                    _search()
                    with ui.group(""):
                        _rows()
                with ui.split("row", sizes="{page_cols}", gap=0, pad=0):
                    with ui.split("col", sizes="1*", gap=0, pad=0):
                        _home_desk()
                        _chapter_body(shown="show_rail")
                    ui.group("")
        with ui.split("col", sizes="%d {@desk?%d:%d} 1*" % (_TABS, _FIELD, _FIELD_HH), gap=_GAP,
                      shown="one && !missing"):
            ui.tabs("part", "PARTS_SHORT", on="part_changed")
            _search()
            with ui.split("col", sizes="1*", gap=0, pad=0):
                _home_handheld()
                with ui.scroll("rail_one", shown="show_rail"):
                    with ui.rows("pages", cur="sel", current="pid", group="{.group}", changed="moved"):
                        ui.link("pick", "{.sub}", label="{.title}")
        _code_menu()


def step_page():
    with ui.page("{title}"):
        _chapter_body(_PAD)
        _code_menu()


class HandbookAppLayer(uitree_app.app_layer("handbook", "Handbook", book_page, engine=uitree_editor.Engine)):
    """The Handbook's Layer: Book Home, Continue persistence, scroll-driven
    sticky step bar, step-jump keys, and Editor deep links."""

    NEEDS = ("surface", "theme", "damage", "clipboard", "prefs", "carts", "nav")
    _back_to = None
    _two = False
    _drawn_step = (-1, "")
    _room_seen = None

    def open(self):
        self._room_seen = None
        _room[3] = self.desk
        _prefs_ref[0] = self.ctx.prefs
        _carts_ref[0] = self.ctx.carts
        _nav_ref[0] = self.ctx.nav
        for i in range(MAX_STEPS):
            ed = self.engine.s._v[_cname(i)]
            ed.read_only = True
            ed.clip = self.ctx.clipboard
        was_built = self.engine._x is not None
        uitree_app.App.open(self)
        if was_built:
            self.engine.run(opened, action="console")
            ui.commit(self.engine)

    def show(self, pid, deep=True, back=None):
        self._back_to = back
        _want[0] = (pid, deep)
        del _trail_of(self.engine)[:]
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
        _room[3] = self.desk
        uitree_app.App.relayout(self, w, h, fs, cs)

    # -- step-jumping keys (PgUp/PgDn, T-Deck Q/E on step_page, gamepad L/R) and `/` search

    _jump_ev = 0

    def handle_input(self, inp):
        e = self.engine
        ev = getattr(inp, "key_event", 0) or 0
        new_ev = ev != self._jump_ev
        self._jump_ev = ev
        code = (ev & 0xFFFF) if new_ev else 0
        ch = getattr(inp, "typed", 0)
        if not self.typing() and not e.popover_shown():
            if ch == ord("/") and (len(e.pages) == 1 or _mode[0]):
                e._ui.focus("query")
                self._damage.all()
                return True
            in_chapter = (_mode[0] and not s.show_home) or len(e.pages) >= 2
            if in_chapter and s.multi_step:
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
    _menu_xy = (0, 0)

    def _cell(self, px, py):
        e = self.engine
        for i in range(s.step_n):
            ck = _cname(i)
            if not e.te_drawn(ck):
                continue
            got = _ud.text_at(e._ui, ck, px, py)
            if got is not None:
                nl = len(e.s._v[ck].lines)
                if nl > 0:
                    return ck, min(got[0], nl - 1), got[1]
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
        self._menu_xy = (int(x), int(y))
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
            e.run(code_menu, "%d %d 1 1" % self._menu_xy, action="console")
            ui.commit(e)
            e._ui.press_end()
            return True
        return uitree_app.App.context_menu(self)

    def _step_ys(self):
        e = self.engine
        if e._x is None or s.step_n <= 1:
            return ()
        r0 = e._x.rect("ch_num") if s.has_card else None
        if r0 is None:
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
        eid = id(e)
        cur_room = (r[2], r[3], fs, self.desk)
        if cur_room != self._room_seen:
            self._room_seen = cur_room
            _room[0], _room[1], _room[2], _room[3] = cur_room
            # the rail beside the page where the window is wide enough for both, whatever its
            # shape: read here, from the rect the page draws in
            two = self.desk and r[2] >= _TWO_W
            if two != self._two or two != s.roomy:
                self._two = _mode[0] = two
                e.run(_roomy, two, action="console")
                if not two and _want[0] is not None:
                    e.run(_alone, action="console")
            e.run(_fit, action="console")
            ui.commit(e)
        else:
            _room[0], _room[1], _room[2], _room[3] = cur_room
        jy = _jump_ys.pop(eid, None)
        if jy is not None:
            e.scroll_to("chapter", jy)
        in_chapter = (_mode[0] and not s.show_home) or len(e.pages) >= 2
        if in_chapter and s.step_n > 1 and eid in _jump_steps:
            ys = self._step_ys()
            if ys:
                js = _jump_steps.pop(eid)
                ti = max(0, min(js, len(ys) - 1))
                e.scroll_to("chapter", ys[ti])
                _last_sy[0] = ys[ti]
                self._drawn_step = (ti, s.pid)
        uitree_app.App.draw(self, dt)
        in_chapter = (_mode[0] and not s.show_home) or len(e.pages) >= 2
        if not in_chapter:
            return
        sy = e.scroll_y("chapter")
        _last_sy[0] = sy
        if s.step_n > 1:
            ys = self._step_ys()
            if ys:
                js = _jump_steps.pop(eid, None)
                if js is not None:
                    ti = max(0, min(js, len(ys) - 1))
                    e.scroll_to("chapter", ys[ti])
                    _last_sy[0] = ys[ti]
                    self._drawn_step = (ti, s.pid)
                else:
                    cur = 0
                    for i, ry in enumerate(ys):
                        if ry <= sy + 24:
                            cur = i
                    if (cur, s.pid) != self._drawn_step:
                        self._drawn_step = (cur, s.pid)
                        if cur != s.step_i:
                            def _upd():
                                _sync_step_meta(cur)
                            e.run(_upd, action="console")
                            ui.commit(e)
                            self._damage.all()

    def back(self):
        if _trail_of(self.engine):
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
        if self.engine is not None and s.pid:
            _last_sy[0] = self.engine.scroll_y("chapter")
        _save_resume(update_ui=False)
        _prefs_ref[0] = None
        _carts_ref[0] = None
        _nav_ref[0] = None
        uitree_app.App.close(self)
        _want[0] = None
        del _trail_of(self.engine)[:]
        _mode[1] = False
        _release_shots()
