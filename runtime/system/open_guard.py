"""THE TWO WRITERS: what one side holds open is read-only to the other.

A console serves its browser console in the background while its own glass
stays live (owner, 2026-11-10, #256), so the board and the page it serves
can both be editing. What each side holds open (the Editor's cart, as a
root-qualified store path: "carts/<folder>") is the other side's to read,
never to write. The table is the kernel webhost's (native/moy_net/
moy_webhost.c, THE TWO WRITERS): the board's holds are the VM's
(`moy_net.web_open`), refused while the page holds the same; the page's are
its POST /open, which the worker sends from `page_holds()` and answers into
`board_said()`. A page write into what the board holds is refused there
("open on the board"), so the hold is the C's to keep, never this module's.

This one module runs on both sides: on a board (or the host's simulator)
it reaches the C; in the page the worker carries both lists.

  held_elsewhere(ws, cart)  why the cart is the other side's to edit, or None
  held_here(folder)         whether this side holds the cart folder open
  tick(ws)                  this side's holds brought to what is open now
  page_holds(ws)            the page's holds, as the worker's POST /open body
  board_said(text)          the page's copy of the board's holds (its answer)
"""

import json as _json

try:
    import moy_net as _N
except ImportError:                  # the host's simulator: the C over ctypes
    try:
        from runtime import net_binding as _N
    except ImportError:
        _N = None

CARTS = "carts/"
ON_BOARD = "Open on the console"
ON_PAGE = "Open in a browser"
READ_ONLY = "It can be played here, and edited once it is closed there."

_web_open = getattr(_N, "web_open", None)
_web_opens = getattr(_N, "web_opens", None)

# this side's holds as the C last took them (a board), or as the page holds
# them; and, in the page, the board's as its last answer said
_held = {"mine": (), "board": (), "cart": None}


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


def held_here(folder):
    """Whether this side holds the cart folder `folder` open: what a page's
    install or removal of it waits for (web_addon.OfficialCarts)."""
    return (CARTS + folder) in _held["mine"]


def refuse(ws, cart):
    """True, and the person told why, when `cart` is the other side's to
    edit; the door that asked stays where it is."""
    why = held_elsewhere(ws, cart)
    if why is None:
        return False
    notices = getattr(ws, "notices", None)
    if notices is not None:
        notices.notice(why, READ_ONLY, kind="warn")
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
            _held["cart"] = None          # the page has it: asked again next frame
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
