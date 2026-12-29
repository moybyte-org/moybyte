"""What opening a cart that is no run of its own does: one table by the cart's
`type`. A wallpaper goes on the desk and a theme package on the console; the
word its button says is `WORD`, and `WORD_ON` once it is so. A wallpaper this
screen is too small for, with a picture for it as a screensaver
(`"moybyte": {"saver": ...}`), goes on that rung of the idle ladder instead.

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
    why = screen_why(cart, (cv.w, cv.h), True)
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


def _saver_on(ws, cart):
    """The saver that shows, and a time after which it comes."""
    from idle_ladder import saver_now
    if getattr(ws, "idle_ladder", None) is None or not ws.idle_ladder.value("idle_saver"):
        return False
    now = saver_now(ws)
    return now is not None and now[0].get("id") == cart.get("id")


def _saver(ws, cart):
    """Chosen, on Settings' page that says when it comes."""
    from idle_ladder import choose_saver, savers
    if getattr(ws, "idle_ladder", None) is None or not any([c is cart for c, _name in savers(ws)]):
        ws.notices.notice("Can't use " + str(cart.get("title") or "It")[:18],
                          "This console shows no screensavers.", "warn")
        return
    choose_saver(ws, cart.get("id"))
    ws.open_settings()
    ws.settings_layer.open_page("saver")


# type: (whether it is in use, put it in use), each of (ws, cart)
USES = {"wallpaper": (_wallpaper_on, _wallpaper), "theme": (_theme_on, _theme)}
_SAVER = (_saver_on, _saver)


def _of(ws, cart):
    """`cart`'s pair of USES, or the saver's for a wallpaper that is one here."""
    if cart["type"] == "wallpaper":
        cv = ws.sys_canvas
        glass = (cv.w, cv.h)
        if screen_why(cart, glass) is None and screen_why(cart, glass, True) is not None:
            return _SAVER
    return USES[cart["type"]]


def used(cart):
    """Whether opening `cart` puts it in use instead of running it."""
    return cart is not None and cart.get("type") in USES


def in_use(ws, cart):
    """Whether `cart` is in use now, or None for one that is run."""
    return _of(ws, cart)[0](ws, cart) if used(cart) else None


def use(ws, cart):
    """Put `cart` in use, but where it is already. False for one that is run."""
    if not used(cart):
        return False
    on, put = _of(ws, cart)
    if not on(ws, cart):
        put(ws, cart)
    return True
