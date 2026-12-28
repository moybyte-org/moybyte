"""THE TWO WRITERS: what one side holds open is read-only to the other.

A console serves its browser console in the background while its own glass
stays live (owner, 2026-11-10, #256), so the board and the page it serves
can both be editing. What each side holds open (the Editor's cart, a note,
a drawing, a story, each as a root-qualified store path: "carts/<folder>",
"files/Documents/<name>") is the other side's to read,
never to write. The table is the kernel webhost's (native/moy_net/
moy_webhost.c, THE TWO WRITERS): the board's holds are the VM's
(`moy_net.web_open`), refused while the page holds the same; the page's are
its POST /open, which the worker sends from `page_holds()` and answers into
`board_said()`. A page write into what the board holds is refused there
("open on the board"), so the hold is the C's to keep, never this module's.

This one module runs on both sides: on a board (or the host's simulator)
it reaches the C; in the page the worker carries both lists.

  held_elsewhere(ws, cart)  why the cart is the other side's to edit, or None
  hold(who, kind, name)     `who` has that document open: None, or why it may
                            only be read (the other side has it)
  drop(who)                 ...and has let it go
  carts()                   the cart folders whose own files are open here
  lost(folder)              that cart was deleted: what its files' holders have
                            is `deleted(who)` until they open another
  wrote()                   a save was made: in the page, the console owes
                            its answer for it
  saved_word()              what to call that save: "saved", "saving" while
                            the console has not taken it, or NOT_KEPT
  held_here(folder)         whether this side holds the cart folder open
  in_use(ws)                what a store put back would change under someone
  opened(name)              a run, the Editor or a document opens
  was_opened(afresh)        the last of them since `afresh` was asked
  tick(ws)                  this side's holds brought to what is open now
  page_holds(ws)            the page's holds, as the worker's POST /open body
  board_said(text)          the page's copy of the board's holds (its answer)
"""

import json as _json

from moy_store_base import FILE_KIND_DIRS, SHARED_FOLDERS

try:
    import moy_net as _N
except ImportError:                  # the host's simulator: the C over ctypes
    try:
        from runtime import net_binding as _N
    except ImportError:
        _N = None

CARTS = "carts/"
FILES = "files/"
PROJECT = "project:"             # a cart's own file (moy_carts.PROJECT_KIND)
ON_BOARD = "Open on the console"
ON_PAGE = "Open in a browser"
READ_ONLY = "It can be played here, and edited once it is closed there."
DOC_READ_ONLY = "Close it there first to change it here."

_web_open = getattr(_N, "web_open", None)
_web_opens = getattr(_N, "web_opens", None)

# this side's holds as the C last took them (a board), or as the page holds
# them; and, in the page, the board's as its last answer said
_held = {"mine": (), "board": (), "cart": None}
NOT_KEPT = "not saved on the console"
# The page's saves the console has not answered for: None on a board, whose
# store is its own; "" with none owed, "saving", or NOT_KEPT (a refusal, until
# the next save). `web_boot` settles it.
_owed = [None]
_docs = {}                      # who -> the document it has open, its path
_lost = set()                   # of those, whose cart was deleted under them
_opened = [None]                # what was opened last (`was_opened`)


def path_of(cart):
    """A cart's root-qualified store path, or None for one with no folder."""
    p = (cart or {}).get("path")
    if not p:
        return None
    return CARTS + p.rstrip("/").rsplit("/", 1)[-1]


def _overlaps(a, b):
    return a == b or b.startswith(a + "/") or a.startswith(b + "/")


def _theirs():
    """The other side's holds."""
    if _web_opens is not None:
        try:
            return _web_opens()
        except Exception:  # noqa: BLE001 -- a host that never started has none
            return ()
    return _held["board"]


def held_elsewhere(ws, cart):
    """Why `cart` is the other side's to edit (a title for the notice), or
    None while this side may: it holds it, or nothing on the other side
    does."""
    p = path_of(cart)
    if p is None or p in _held["mine"]:
        return None
    for h in _theirs():
        if _overlaps(h, p):
            return ON_PAGE if _web_opens is not None else ON_BOARD
    return None


def doc_path(kind, name):
    """The root-qualified store path of the document `name` of files kind
    `kind`, or None for a kind that names no folder."""
    if kind.startswith(PROJECT):
        return CARTS + kind[len(PROJECT):] + "/" + name
    folder = FILE_KIND_DIRS.get(kind)
    if folder is None and kind.startswith("files:"):
        for f in SHARED_FOLDERS:
            if f.lower() == kind[6:]:
                folder = f
    return FILES + folder + "/" + name if folder else None


def page_store(on=True):
    """This side is a page whose files a console keeps (web_boot)."""
    _owed[0] = "" if on else None


def wrote():
    if _owed[0] is not None:
        _owed[0] = "saving"


def owes():
    """Whether a save is still on its way to the console."""
    return _owed[0] == "saving"


def settled(kept=True):
    """The console answered for what was owed; True when the word changed."""
    if _owed[0] != "saving":
        return False
    _owed[0] = "" if kept else NOT_KEPT
    return True


def saved_word():
    return _owed[0] or "saved"


def new_who():
    """A key of its own for one more holder."""
    _held["whos"] = n = _held.get("whos", 0) + 1
    return n


def hold(who, kind, name):
    """`who` (a key of its own: an app, an editor handle) has document
    `name` of `kind` open to change it: None, its hold the other side's to
    see from the next `tick`, or why it may only be read."""
    p = doc_path(kind, name) if name else None
    if p is not None and p not in _held["mine"]:
        for h in _theirs():
            if _overlaps(h, p):
                drop(who)
                return ON_PAGE if _web_opens is not None else ON_BOARD
    if _docs.get(who) != p:
        drop(who)
        if p is not None:
            _docs[who] = p
            _held["cart"] = False       # `tick` brings the holds up to date
            opened(p.rsplit("/", 1)[-1])
    return None


def carts():
    out = set(p[len(CARTS):].split("/", 1)[0] for w, p in _docs.items()
              if p.startswith(CARTS) and w not in _lost)
    return out


def lost(folder):
    for who, p in _docs.items():
        if _overlaps(CARTS + folder, p):
            _lost.add(who)


def deleted(who):
    return who in _lost


def drop(who):
    _lost.discard(who)
    if _docs.pop(who, None) is not None:
        _held["cart"] = False


def held_here(folder):
    """Whether this side holds the cart folder `folder` open: what a page's
    install or removal of it waits for (web_addon.OfficialCarts)."""
    p = CARTS + folder
    for m in _held["mine"]:
        if _overlaps(m, p):
            return True
    return False


def refuse(ws, cart):
    """True, and the person told why, when `cart` is the other side's to
    edit; the door that asked stays where it is."""
    why = held_elsewhere(ws, cart)
    if why is None:
        opened((cart or {}).get("title") or "the Editor")
        return False
    notices = getattr(ws, "notices", None)
    if notices is not None:
        notices.notice(why, READ_ONLY, "warn")
    return True


def _open_cart(ws):
    """What this side has open: the Editor's cart while the Editor holds it,
    else None. Allocates nothing: the frame asks it."""
    spine = getattr(ws, "spine", None)
    run = getattr(ws, "run", None)
    if spine is None or run is None or run.project is None:
        return None
    ed = ws.built("editor_app") if hasattr(ws, "built") else None
    if ed is None or ed.project is not run.project:
        return None
    try:
        if not spine.editor_holds():
            return None
    except Exception:  # noqa: BLE001 -- a surface mid-teardown holds nothing
        return None
    return run.project.cart


def in_use(ws):
    """The name of a game or an app that runs, or of what an editor here or
    in a browser holds open; None with none of them."""
    for row in ws.procs.rows():
        if row[2] != "service":
            return row[1]
    cart = _open_cart(ws)
    if cart is not None:
        return cart.get("title") or "the Editor"
    for p in _docs.values():
        return p.rsplit("/", 1)[-1]
    for p in _theirs():
        return p.rsplit("/", 1)[-1]
    return None


def opened(name):
    _opened[0] = name


def was_opened(afresh=False):
    """The name opened last, closed again or not, since this was asked
    `afresh`; None for nothing: a restore's page draws no frame under a game,
    so it never sees one that came and went."""
    if afresh:
        _opened[0] = None
    return _opened[0]


def tick(ws):
    """This side's holds brought to what is open now: on a board each change
    reaches the C, and a hold the page took first is not taken (the side
    that opened first keeps it; the other reads)."""
    cart = _open_cart(ws)
    if cart is _held["cart"]:
        return
    _held["cart"] = cart
    p = path_of(cart)
    now = (p,) if p is not None else ()
    for d in _docs.values():
        if d not in now:
            now += (d,)
    if now == _held["mine"]:
        return
    want = len(now)
    if _web_open is not None:
        for p in _held["mine"]:
            if p not in now:
                _web_open(p, False)
        took = []
        for p in now:
            if p in _held["mine"] or _web_open(p, True):
                took.append(p)
        now = tuple(took)
        if len(now) < want:
            _held["cart"] = False         # the page has it: asked again next frame
    _held["mine"] = now


def page_holds(ws):
    """The page's holds, brought up to date, as its POST /open body."""
    tick(ws)
    return _json.dumps({"open": list(_held["mine"])})


def board_said(text):
    """The page's copy of the board's holds, from its POST /open answer; what
    the board refused the page goes from the page's own."""
    try:
        doc = _json.loads(text)
    except ValueError:
        return
    _held["board"] = tuple(doc.get("board") or ())
    refused = doc.get("refused") or ()
    if refused:
        _held["mine"] = tuple(p for p in _held["mine"] if p not in refused)
