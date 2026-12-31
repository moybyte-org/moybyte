"""Set up: a new console's first-run sequence (#129), a `uitree` page that
Settings hosts over its rows (`SettingsLayer`, its `setup` page), one step
at a time:

- Hello: Moy, and what the setup is; Skip setup ends it here.
- Look: the themes as cards, each picture the theme's own colours as
  Theme and wallpaper draws its cards (`appearance_ui.theme_card`), and Day or
  Night where the theme has both. A card puts its theme on at once.
- Wi-Fi (where the console has a radio): the connection, and Choose a
  network, which opens Settings' own Wi-Fi page over this one, titled with
  the step (`SetupPage.title`); a join
  there brings the setup back on this step.
- Name (where something can type): the console's name, Settings' Name, its
  default the hint; Enter keeps it and goes on.
- Password (where Settings has its Console password row and something can
  type): whether one is set, and Choose a password, which opens Settings'
  own page (`password_ui.py`) over this one; a save there brings the setup
  back on this step.
- Kids desk: the kids desk's switch (`SettingsToggles.set_kids_desk`),
  applied at once, Settings' Grown-up desk its way back.
- Make (where Moy's Jump is on the shelf): the hand-over, Moy's Jump's
  cover as the home shows it, and, where Editor Junior shows the game beside
  its pages (`Home.junior_beside`), Make a game: the kid's own copy of it
  (`Home.own_starter`) opened there. A handheld plays it (Play Moy's Jump),
  to change after (docs/design/boot_and_setup_2026-12.md §3.4).

Each step is set as the home's details pane sets a card: its title in the
title face, one dim line of why under it, and what it asks on a card of
Settings' rows. Its foot is the step's count and one button, Next, which
reads Skip while the step holds nothing new (no network joined, no name
typed, no password set); Hello's is Start with Skip setup beside it, and
Make's is Make a game, or Play Moy's Jump, with Not now. Back goes a step back, and on Hello
leaves the setup. Every way out keeps what was given. A console
asks it once: the `setup` row a new store's boot writes ("due",
`moy_docs.mark_setup`) goes when the setup opens, so a setup that never
ends (a power cut, a crash in it) is never asked at every boot. Settings'
"Set up again" opens it any time.

What each step stores goes through what Settings stores it with: the
theme the look's (`ws.look.set_theme`), the Wi-Fi and the password
Settings' pages, the name `SettingsLayer.set_name`.
"""

import uitree as ui
import uitree_app
import layout_base as _lb
import ssh_service as _ssh
from chrome import theme_modes
from settings_model import NAME_MAX

STEPS = ("hello", "look", "wifi", "name", "password", "kids", "make")
MODES = ("light", "dark")
MODE_WORDS = ("Day", "Night")
MODE_ICONS = ("sun", "moon")
# The password step's why, in a household's words (Settings' page says SSH).
PW_SAYS = ("A computer on your Wi-Fi asks for it before it opens this console. "
           "%d characters or more." % _ssh.MIN_PASSWORD)
_MOY_CLEAR = 11                     # the key round Moy's picture: a colour no Moy draws

s = ui.state(
    step=ui.enum(*STEPS, init="hello"),
    where="",                   # "Step 2 of 5"
    themes=ui.model(key="id", id="", title="", pic=ui.IMAGE),
    theme=ui.row_of("themes"),  # the theme in use: the current mark
    card=ui.row_of("themes"),   # the card focus is on
    modes=ui.model(key="v", v="", word="", icon=""),
    mode=ui.row_of("modes"),
    two_modes=False,
    connected=False,
    ssid="",
    name="",
    name_hint="",
    named=False,
    pw_set=False,
    kids=False,
    junior=False,               # Junior shows the game beside its pages: Make makes, else it plays
    moy=ui.IMAGE,
    jump_pic=ui.IMAGE,
)


def _sl():
    return uitree_app.env()


def _steps(sl):
    """The steps this console takes, in order."""
    ws = sl.ws
    out = ["hello", "look"]
    if ws.wifi is not None:
        out.append("wifi")
    if ws.text.can_type():
        out.append("name")
        if sl.row_index("password") is not None:
            out.append("password")
    out.append("kids")
    if ws.home.starter() is not None:
        out.append("make")
    return out


def _go(step):
    sl = _sl()
    order = sl.setup.order
    s.step = step
    sl.setup.at = order.index(step)
    s.where = "Step %d of %d" % (sl.setup.at + 1, len(order))
    if step == "look":
        _fill_look(sl)
    elif step == "password":
        reread()
    if step == "name":
        s.name = str(sl.ws.system.get("name", "") or "")
        s.named = False
        ui.focus("name")
    elif step == "make":
        ui.focus("make" if s.junior else "play")    # Enter, A or the trackball's click makes it
    else:
        ui.focus("next")            # Enter, A or the trackball's click goes on


def _fill_look(sl):
    look = sl.ws.look
    import appearance_ui as _app
    variant = look.theme_variant
    desk = _lb.metric_class() == _lb.DESK
    fs = 1 if desk else max(1, sl.ws.layout.fs)
    rows = []
    # a row of them, the mode in sight under it: Settings has the rest
    names = [n for n in look.theme_names() if n != "custom"]
    if look.theme_name in names[3:]:
        names[2] = look.theme_name
    for name in names[:3]:
        rows.append({"id": name, "title": _app.theme_title(name), "pic": _pic(sl, name, variant, desk, fs)})
    s.themes = rows
    s.theme = look.theme_name if any(r["id"] == look.theme_name for r in rows) else ""
    s.card = s.theme
    s.two_modes = len(theme_modes(look.theme_name)) > 1
    s.modes = [{"v": v, "word": w, "icon": i} for v, w, i in zip(MODES, MODE_WORDS, MODE_ICONS)]
    s.mode = variant


def _pic(sl, name, variant, desk, fs):
    """Theme `name`'s card picture in `variant`, put where what it is drawn
    from moved."""
    import appearance_ui as _app
    key = "theme:" + name
    made = (variant, desk, fs, sl.ws.look.look_gen)
    if sl.setup.pics.get(key) != made:
        sl.setup.pics[key] = made
        p = _app.theme_card(name, variant)
        cv0 = sl.ws.sys_canvas

        def render(w, h):
            cv = cv0.new_layer(w, h)
            _app.draw_theme_card(cv, w, h, p, desk, fs)
            return cv
        ui.pictures.put(key, render=render)
    return ui.image.own(key)


def _moy(sl):
    """Moy as the bar's system button draws it, at the largest whole scale
    its picture holds, clear around it: the picture's key is a colour no Moy
    draws, so his black outline stays."""
    import iconsets
    look = sl.ws.look
    made = look.look_gen
    if sl.setup.pics.get("moy") != made:
        sl.setup.pics["moy"] = made
        cv0, spec = sl.ws.sys_canvas, look.icons

        def render(w, h):
            cv = cv0.new_layer(w, h)
            cv.rect(0, 0, w, h, _MOY_CLEAR)
            iconsets.moy(cv, (0, 0, w, h), spec)
            return cv
        ui.pictures.put("moy", render=render, clear=True)
    return ui.image.own("moy")


# -- the steps' answers -----------------------------------------------------------

def opened():
    sl = _sl()
    s.name_hint = _ssh.default_name()
    s.kids = sl.ws.who.kids
    s.junior = sl.ws.home.junior_beside()
    cart = sl.ws.home.starter()
    if cart is not None:
        s.jump_pic = ui.image.cart(cart["path"])
    s.moy = _moy(sl)
    _go(sl.setup.order[0])


def reread():
    """What a page the setup opened may have changed: whether a password
    is set."""
    s.pw_set = _ssh.is_set(_sl().ws)


def poll(sl, got):
    """The radio's answer, into `got` (`SetupPage.draw` offers it)."""
    w = sl._wifi.station()
    c, ssid = False, ""
    if w is not None:
        try:
            c, ssid, _ip = w.status()
        except Exception:  # noqa: BLE001 -- a radio that cannot say is not connected
            c = False
    got["connected"] = bool(c)
    got["ssid"] = str(ssid) if c and ssid else ""


def next_():
    sl = _sl()
    if s.step == "name":
        sl.set_name(s.name)
    order = sl.setup.order
    k = order.index(s.step) + 1
    if k < len(order):
        _go(order[k])
    else:
        sl.setup_done()


def back():
    """Back a step: True where there was one."""
    order = _sl().setup.order
    k = order.index(s.step)
    if k == 0:
        return False
    _go(order[k - 1])
    return True


def skip_all():
    _sl().setup_done()


def use_theme(row):
    sl = _sl()
    sl.ws.look.set_theme(row.id)
    _fill_look(sl)


def mode_set():
    sl = _sl()
    sl.ws.look.set_theme_variant(s.mode)
    _fill_look(sl)


def wifi_open():
    _sl().open_page("wifi")


def password_open():
    _sl().open_page("password")


def name_typed():
    s.named = bool(s.name) and s.name != str(_sl().ws.system.get("name", "") or "")


def name_kept():
    """Enter in the Name: kept, and on to the next step."""
    next_()


def make():
    """The kid's own copy of Moy's Jump opened (`Home.own_starter`: the one
    made before, else a new one): the built-in stays as it shipped, and a
    newer built-in's re-seed never replaces what the kid made (moy_seed)."""
    sl = _sl()
    ws = sl.ws
    own = ws.home.own_starter()
    sl.setup_done(None if own is None else lambda: ws.open_in_editor(own))


def play():
    """Moy's Jump itself played, picked on the home it ends on."""
    sl = _sl()
    ws = sl.ws
    cart = ws.home.starter()
    ws.home.select_cart(cart)
    sl.setup_done(lambda: ws.open(cart))


def kids_set():
    """The kids desk's switch, applied at once."""
    _sl().ws.toggles.set_kids_desk(s.kids)


ui.hook("opened", opened)
ui.hook("mode_set", mode_set)
ui.hook("name_typed", name_typed)
ui.hook("name_kept", name_kept)
ui.hook("kids_set", kids_set)
ui.action("next", "Next", next_)
ui.action("skip_all", "Skip setup", skip_all)
ui.action("use_theme", "Use", use_theme, takes="row")
ui.action("wifi_open", "Choose a network", wifi_open)
ui.action("password_open", "Choose a password", password_open)
ui.action("make", "Make a game", make)
ui.action("play", "Play Moy's Jump", play)


def _foot(label, kind="normal", skip=False):
    with ui.foot():
        ui.label("{where}", tone="dim")
        if skip:
            ui.button("skip_all")
        ui.button("next", kind=kind, label=label)


def _head(title, words):
    """A step's heading, as the home's details pane sets a card's: its
    title in the title face, its words dim under it."""
    with ui.group("", gap="{@desk?6:4}"):
        ui.label(title, face="title")
        ui.label(words, tone="dim", face="ui", wrap="word")


def hello():
    with ui.group("", gap="{@desk?8:6}"):
        ui.picture(image="moy", side="{@desk?96:56}")
        ui.label("Hello!", face="title")
        ui.label("Let's get this console ready. It takes about a minute.", tone="dim", face="ui",
                 wrap="word")
    _foot("Start", "primary", skip=True)


def look():
    _head("Pick a look", "Colours for the whole console. Settings has more.")
    with ui.cards("themes", cur="card", current="theme", w="{@desk?112:66}",
                  h="{@desk?62:50}", flow=True):
        ui.card("use_theme", label="{.title}", image=".pic")
    with ui.group("", look="card", shown="two_modes"):
        ui.seg("Mode", "mode", text="{.word}", icons="{.icon}", on="mode_set")
    _foot("Next", "primary")


def wifi():
    _head("Join Wi-Fi", "For the time, updates, and making games on another computer.")
    with ui.group("", look="card"):
        ui.info("{connected?Connected:Not connected}", "{ssid}", icon="{connected?wifi:wifi_off}")
        ui.link("wifi_open")
    _foot("{connected?Next:Skip}")


def name():
    _head("Name this console", "Other computers find it by this name.")
    with ui.group("", look="card"):
        ui.field("Name", "name", NAME_MAX, hint="{name_hint}", edit="open", on="name_kept",
                 changed="name_typed")
    _foot("{named?Next:Skip}")


def password():
    _head("A password", PW_SAYS)
    with ui.group("", look="card"):
        ui.info("Password", "{pw_set?Set:Not set}", icon="lock")
        ui.link("password_open")
    _foot("{pw_set?Next:Skip}")


def kids():
    _head("A kids desk?", "Only the apps a kid needs. Grown-up desk, in Settings, turns it off.")
    with ui.group("", look="card"):
        ui.toggle("Kids desk", "kids", on="kids_set", hint="{kids?Turn off:Turn on}")
    _foot("{kids?Next:Skip}")


def make_step():
    with ui.group("", gap="{@desk?8:6}"):
        ui.picture(image="jump_pic", side="{@desk?120:64}")
        ui.label("{junior?Make a game:Moy's Jump}", face="title")
        ui.label("Moy's Jump is not finished. Change it, then play it.", tone="dim", face="ui",
                 wrap="word", shown="junior")
        ui.label("This game is not finished. Play it, then change it.",
                 tone="dim", face="ui", wrap="word", shown="!junior")
    with ui.foot():
        ui.label("{where}", tone="dim")
        ui.button("next", label="Not now")
        ui.button("make", kind="primary", shown="junior")
        ui.button("play", kind="primary", shown="!junior")


def setup_page():
    with ui.page(""):
        ui.switch("step", {"hello": hello, "look": look, "wifi": wifi, "name": name,
                           "password": password, "kids": kids, "make": make_step})


class SetupPage:
    """The setup on Settings' sub page's host (`SettingsLayer` draws it,
    its way back Settings'): the steps this console takes, fixed at each
    open, and the theme cards' pictures as last put."""

    def __init__(self, sl, host, damage):
        self.sl = sl
        self.order = ["hello"]
        self.at = 0                     # the step shown, in `order`
        self.pics = {}
        self.engine = uitree_app.hosted_page(setup_page, host, damage, env=sl)
        self.got = {}                   # what `poll` offered the page last
        from cover_cache import CoverPictures
        self.engine.covers = CoverPictures(sl.ws.covers)    # Moy's Jump's cover (`image.cart`)

    def open(self):
        self.order = _steps(self.sl)
        self.pics = {}
        self.engine.open()

    def close(self):
        """The setup is asked once (`SettingsLayer.open_setup`): its visit
        over, the page lets everything go, its store and its theme cards'
        pictures (`Engine.forget`), and an open again builds it afresh."""
        self.engine.forget()

    def title(self):
        """The title of a page the setup opened (Wi-Fi, the password): the
        step it is, whose foot that page covers."""
        return "Set up \xb7 %d of %d" % (self.at + 1, len(self.order))

    def back(self):
        """Settings' back on this page: a step back, False on the first."""
        took = []
        self.engine.run(lambda: took.append(back()), action="back")
        ui.commit(self.engine)
        return took[0]

    def draw(self, cv, th, rect, desk, dt):
        poll(self.sl, self.got)
        self.engine.offer(self.got)
        self.engine.paint(dt, cv, th, rect, desk)

    def returned(self):
        """Back from a page it opened (Wi-Fi, the password) that did its
        job: what it changed read, focus on Next."""
        self.engine.run(reread, action="reread")
        ui.commit(self.engine)
        self.engine.want_focus = "next"

    def keys(self, i):
        self.engine.keys(i, damage=False)

    def point(self, px, py, click):
        self.engine.point(px, py, click)
