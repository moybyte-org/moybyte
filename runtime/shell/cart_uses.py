"""What opening a cart that is no run of its own does: one table by the cart's
`type`. A wallpaper goes on the desk and a theme package on the console; the
word its button says is `WORD`, and `WORD_ON` once it is so.

Every door asks here: `Workstation.open` (the home, a link, the dev channel),
`nav.play` and `nav.in_use` (Get Carts, Files), the home's own buttons. The
Editor's Play runs the cart itself, to try it."""

from moy_store_base import screen_why

WORD, WORD_ON = "Use", "In use"


def _stem(cart):
    name = str(cart.get("path") or "").rsplit("/", 1)[-1]
    return name[:-4] if name.endswith(".moy") else name


def _wallpaper_on(ws, cart):
    return ws.look.wallpaper_next() == ws.look.wp_id_for(cart)


def _wallpaper(ws, cart):
    """On the desk as Appearance puts it there, a yes asked first where the
    cart waits for one."""
    look, cv = ws.look, ws.sys_canvas
    why = screen_why(cart.get("screen"), (cv.w, cv.h))
    if why is None and look.wallpaper_waits(cart) and ws.notices.ask_first(cart, _wallpaper, ws, cart):
        return
    rc = look.select_wallpaper(look.wp_id_for(cart)) if why is None else None
    if rc == look.ASKED:
        return                      # withdrawn by its store: `change` said so
    title = str(cart.get("title") or "It")[:18]
    if rc == 0:
        ws.notices.notice(title, "is your wallpaper now")
    else:
        ws.notices.notice("Can't use " + title, why or "The theme couldn't take it.", "warn")


def _theme_on(ws, cart):
    return ws.look.theme_name == _stem(cart)


def _theme(ws, cart):
    title = str(cart.get("title") or "It")[:18]
    ws.look.set_theme(_stem(cart))
    if _theme_on(ws, cart):
        ws.notices.notice(title, "is your theme now")
    else:
        ws.notices.notice("Can't use " + title, "Its theme.json doesn't read.", "warn")


# type: (whether it is in use, put it in use), each of (ws, cart)
USES = {"wallpaper": (_wallpaper_on, _wallpaper), "theme": (_theme_on, _theme)}


def used(cart):
    """Whether opening `cart` puts it in use instead of running it."""
    return cart is not None and cart.get("type") in USES


def in_use(ws, cart):
    """Whether `cart` is in use now, or None for one that is run."""
    return USES[cart["type"]][0](ws, cart) if used(cart) else None


def use(ws, cart):
    """Put `cart` in use, but where it is already. False for one that is run."""
    if not used(cart):
        return False
    on, put = USES[cart["type"]]
    if not on(ws, cart):
        put(ws, cart)
    return True
