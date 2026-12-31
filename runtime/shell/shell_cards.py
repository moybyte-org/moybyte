# Map (grep -n a name to jump there):
#   PauseMenu                   the card over a held game: Resume, Restart, Quit
#   DeleteConfirm               "Delete <title>?" before any cart is deleted
#   SystemMenuUI                the system menu's rows and their actions
#   SystemMenuUI.card_rows      the home's selected card as a menu group
#   SystemMenuUI.open_card      that group alone, hung at a card (long press, pad X)
#   SystemMenuUI._draw_look     the rows as sysmenu_ui's popover card
#   AboutCard                   the system menu's About: Moy, the version, the board, two rows
"""The cards the console puts up over what is running: the pause and stop
cards (`PauseMenu`), the delete confirm (`DeleteConfirm`), the system menu
(`SystemMenuUI`) and its About card (`AboutCard`).
"""

from widgets import DANGER_ICON as _DANGER_ICON
import chrome_ops as _ch
from chrome import finger_px as _finger_px
import ui_draw as _ui_draw
import layout_base as _lb
import shell_layout as _shell_layout
import app_perms as _perms
import moy_carts as _carts
import open_guard
import settings_model as _set


# The 2026-10 look's words and icons for the system menu's rows, by string id
# (docs/history/look_2026-10.md step 25a).
_LOOK_TEXT = {"menu.cart": "Cart", "menu.delete_cart": "Delete cart",
              "menu.favourite_add": "Add favourite",
              "menu.favourite_remove": "Remove favourite", "menu.system": "System",
              "menu.home": "Home",
              "menu.clear_search": "Clear search", "menu.search": "Search",
              "menu.tasks": "Tasks",
              "menu.settings": "Settings", "menu.about": "About", "menu.sleep": "Sleep",
              "menu.reboot": "Restart Moybyte"}
_LOOK_ICON = {"menu.delete_cart": "trash", "menu.home": "home",
              "menu.favourite_add": "star", "menu.favourite_remove": "star_on",
              "menu.clear_search": "search", "menu.search": "search",
              "menu.tasks": "layout",
              "menu.settings": "settings", "menu.about": "doc", "menu.sleep": "sleep",
              "menu.reboot": "power"}
# The selected card's verbs (LauncherHomeLayer.card_verbs) as menu rows:
# (the chrome's label, icon, the look's text); the star's are the string ids'.
_CARD_ROW = {"change": ("CHANGE", "pencil", "Change"),
             "inside": ("LOOK INSIDE", "search", "Look inside"),
             "copy": ("DUPLICATE", "dup", "Duplicate"),
             "send": ("SEND", "export", "Send"),
             "save": ("DOWNLOAD", "save", "Download"),
             "pod": ("PLAY ON THE CONSOLE", "play", "Play on the console"),
             "delete": ("DELETE", "trash", "Delete")}
# The browser page's rows (`Workstation.page`): the open cart's, then the
# system group's, as (the chrome's label, icon, the look's text).
_PAGE_ROW = {"save": _CARD_ROW["save"],
             "pod": _CARD_ROW["pod"],
             "full": ("FULL SCREEN", "maximize", "Full screen"),
             "unfull": ("LEAVE FULL SCREEN", "minimize", "Leave full screen"),
             "add": ("ADD A FILE", "getcarts", "Add a file"),
             "home": ("ADD TO HOME SCREEN", "maximize", "Add to Home Screen"),
             "install": ("INSTALL", "maximize", "Install")}
# A handheld's Minimise over an app cart: (kind, the chrome's label, icon,
# the look's text), its action the running set's (`_sysmenu_items`).
_HAND_MINIMISE = ("item", "MINIMISE", "minimize", "Minimise")
# The system group's beam row (runtime/run/link_beam.py), by the beam under
# way: none, a send, a receive.
_BEAM_ROW = {None: ("RECEIVE NEARBY", "wifi", "Receive nearby"),
             1: ("STOP SENDING", "stop", "Stop sending"),
             2: ("STOP RECEIVING", "stop", "Stop receiving")}


def _row(kind, sid, action=None):
    """A Popup row: (kind, the chrome's label, action, icon, the look's text)."""
    return (kind, _ui_draw.s(sid), action, _LOOK_ICON.get(sid, ""), _LOOK_TEXT[sid])


def _page_row(key, action):
    """A browser page's row (`_PAGE_ROW`) doing `action`."""
    label, icon, text = _PAGE_ROW[key]
    return ("item", label, action, icon, text)


def _in_box(px, py, b):
    return b is not None and b[0] <= px < b[0] + b[2] and b[1] <= py < b[1] + b[3]


def _crash_qr():
    import crash_qr
    return crash_qr


def _desk_class():
    return _lb.metric_class() == _lb.DESK


class _CardVerb:
    """A card group row's action: the home's verb on its selected card.
    Its Delete asks first, as every route to a delete does (`DeleteConfirm`)."""

    def __init__(self, home, verb):
        self.home = home
        self.verb = verb

    def __call__(self):
        self.home._do_verb(self.verb)


class _PadRole:
    """A row for what only a pad's X, Y or shoulders reach on the surface
    holding the keys (`Layer.pad_roles`): the button's work, at the frame's
    tail, once the menu is gone."""

    def __init__(self, ws, run):
        self.ws = ws
        self.run = run

    def __call__(self):
        self.ws.defer(self.run, toast=False)


class PauseMenu:
    """The pause menu (docs/history/look_2026-10.md step 25a): over a fullscreen game
    Super holds the run (`Pace.pause`: no tick, no draw, its clock and its
    music held) and a card centred on the glass names the game and offers
    Resume, Restart and Quit; Esc, B or Super again resumes, and
    the cart's next frame comes as if no time passed. On a board with a
    desk, in both modes, over a game full screen or docked in the Editor's
    Run slot, Play in a window follows Resume (owner, 2026-10-31): the run
    goes on in a desk window of its own (`WindowedWM.play_in_window`); over
    a game already in a window there is no such row. On a handheld
    Minimise follows Resume where the run can join the running set
    (owner, 2026-11-03; `Procs.minimise`): the game is held where it is
    and the console goes home. The console's settings are the bar's, which
    shows over the paused game (`shows_bar`; owner, 2026-11-30): its system
    menu and control center (Volume). The desk shows no bar over a paused
    game, so its card keeps Options, a second page with the console's Volume
    (Esc goes back). The game's own rows follow Resume, each its label
    under the game's icon (`menuitem`, five at most, `Player.menu_rows`):
    one chosen gives the run back, which hears it as its next tick starts; in
    a match both consoles' runs do, in the same tick (`Player.menu_chosen`). Where the card would not hold them whole on what it centres
    on (`_holds`), they stand behind one row, Game menu: a second page of
    the card with the game's rows alone, B back to the first. The card is
    runtime/shell/pause_ui.py's page, a popover with nothing to hang from,
    drawn on the system canvas over the frozen frame; its keys and taps are
    its engine's, and a row chosen acts at the frame's tail.

    A stopped run is its sibling, the stop card (GAPS 49, `stop`): the same
    card over the run's last frame washed, naming the cart and Stopped, the
    sentence (`say.crash_line`), then See why (the Code tab on the line,
    `Workstation._crash_to_code`; none for a compiled or native cart or
    one with nothing to edit), Restart, Home and Details (the error exact in the code
    face, over Tell its maker and Details again: the crash
    report as QR codes a phone reads, `crash_qr.py`, the card showing a code
    alone, the next one at Enter or a tap and Details again after the last;
    B goes back). A notice (a
    compiled cart this console cannot run) is the same card with its words
    in the body face and Open Updates (a newer console's) or Home. Esc, B or
    Super leave for Home.

    The sentence comes first, in the shell's strings: what stopped, neutral
    (docs/os_voice_v1.md §5: no "your", no "game", no "I"), then what to do
    (`stop.yours` where See why opens the line, else `stop.maker`, a cart
    whose code cannot be changed here). On the desk a crash's error exact
    stands under the sentence; on the handheld, and for a notice's cause,
    it waits under Details, the card's last row: chosen, it stands where
    the words were, and chosen again, the words come back. A compiled cart that ships
    `src/` has See the code, its `src/` to read (`Workstation.see_code`).

    Either card belongs to the run it opened over and goes with it: a run
    that ends, or that another starts in the place of, takes its own card
    down (`ended`, from `Player`), whichever way it ends."""

    ITEMS = ("Resume", "Restart", "Quit")
    ICONS = ("play", "rotate", "close")
    RESTART_MATCH = "Restart Match"
    BACK_LOBBY = "Back to Lobby"
    HOST_MATCH_ITEMS = ("Resume", RESTART_MATCH, BACK_LOBBY, "Quit")
    HOST_MATCH_ICONS = ("play", "rotate", "wifi", "close")
    GUEST_MATCH_ITEMS = ("Resume", BACK_LOBBY, "Quit")
    GUEST_MATCH_ICONS = ("play", "wifi", "close")
    MINIMISE = "Minimise"
    HAND_ITEMS = ("Resume", MINIMISE, "Restart", "Quit")
    HAND_ICONS = ("play", "minimize", "rotate", "close")
    WINDOW = "Play in a window"
    # Options only here: the desk shows no bar over a paused game (`shows_bar`)
    DESK_ITEMS = ("Resume", WINDOW, "Restart", "Options", "Quit")
    DESK_ICONS = ("play", "maximize", "rotate", "settings", "close")
    FIX = "Fix in Junior"           # over a game Editor Junior opens, first
    PIC_GAP = 3                     # between its pictures on a small screen (`pics`)
    KEYS = "Keyboard"               # raises the on-screen keyboard over a game that types (`Osk.can_raise`)
    OWN_ICON = "game"               # a row of the game's own
    GAME_MENU = "Game menu"         # the row the game's own stand behind where they do not fit
    # The card's height but for its rows, at font scale 1, its head a row of
    # the metric: the handheld's and the desk's (tests/test_menuitem.py holds
    # both to the card drawn).
    CARD_REST, CARD_REST_DESK = 86, 126
    SEE_WHY, RESTART, HOME, UPDATES = "See why", "Restart", "Home", "Open Updates"
    SEE_CODE, DETAILS = "See the code", "Details"
    TELL = "Tell its maker"
    NATIVE = "Open Settings"        # App permissions, which has the native code switch
    _STOP_ICONS = {"See why": "code", "Restart": "rotate", "Home": "home",
                   "Open Updates": "settings", "Open Settings": "settings",
                   "See the code": "code", "Details": "doc",
                   "Tell its maker": "bubble"}

    def __init__(self, ws):
        self.ws = ws
        self.open = False
        self.page = 0               # 0 the menu, 1 Options
        self._host = _ui_draw.AppHost()
        self._page = None           # pause_ui's page, made at the first open
        # The run's frame under the card, kept as the game left it and held
        # washed as the card draws over it (`ui_draw.Hold`), where the game's
        # frame is the system canvas (the handheld): each frame starts from
        # it, and a smaller card (Options) and the resumed game find it
        # whole. Where the game is composited, its frame repaints under it.
        self._hold = _ui_draw.Hold()
        self._capture = False       # keep that frame before the card first draws
        self._of = None             # the Player it is open over
        self.stopped = False        # the stop card, over a run that stopped
        self.details = False        # ...its Details shown: the error exact
        self.code = None            # ...the report's code shown (its index), or None
        self.codes = ()             # ...the report's codes' payloads (`crash_qr.pages`)
        self._matrix = None         # ...the shown code's matrix (`moy_qr.encode`)
        self._stop_rows = ()        # ...its rows and icons, while Details' stand in for them
        self._new_rows = None       # the row the next `put` hands the page the rows on
        self.rows = self.ITEMS      # the card's rows
        self.icons = self.ICONS
        self.pics = None            # Junior's pictures, where the rows are four of them
        self._own = None            # the game's own among them, {label: index}
        self._chosen = None         # the row a handler chose, taken at the frame's tail
        self._fresh = False         # the next `put` is an open's
        self._painting = False      # inside the card's draw (`all`)
        self._grew = False          # ...whose band moved: it owes the next (`card_rect`)

    def prealloc(self):
        """Mint the layers the frame under the card is kept and held in
        (`ui_draw.held_layer`) where the game's frame is the system canvas:
        an idle frame's work, so the card's first frame does not mint them.
        The first, or None elsewhere or with no room."""
        ws = self.ws
        cv = ws.sys_canvas
        if ws.run.canvas is not cv:
            return None
        lay = _ui_draw.held_layer(ws, cv, 2)
        if lay is not None:
            _ui_draw.held_layer(ws, cv)
        return lay

    def show(self):
        ws = self.ws
        if ws.cart_error is not None:
            self.stop()
            return
        self._keys = ws.osk.can_raise()     # (asked while the game still has the keys)
        ws.run.player.pace.pause()
        self.stopped = False
        self._own = self._more = self._first = None
        np = ws.netplay
        offers = getattr(ws.wm, "offers_window", None)
        if np is not None:
            np.pause(True)
            if np.index == 0:
                self.rows, self.icons = self.HOST_MATCH_ITEMS, self.HOST_MATCH_ICONS
            else:
                self.rows, self.icons = self.GUEST_MATCH_ITEMS, self.GUEST_MATCH_ICONS
        elif offers is not None and offers():
            self.rows, self.icons = self.DESK_ITEMS, self.DESK_ICONS
        elif ws.procs.handheld() and ws.procs._detachable():
            self.rows, self.icons = self.HAND_ITEMS, self.HAND_ICONS
        else:
            self.rows, self.icons = self.ITEMS, self.ICONS
        if self._keys:
            self.rows = self.rows[:1] + (self.KEYS,) + self.rows[1:]
            self.icons = self.icons[:1] + ("text",) + self.icons[1:]
        self._own_rows(ws.run.player.menu_rows())
        self.pics = None
        if np is None and self._fixes():
            if _desk_class():
                self.rows, self.icons = (self.FIX,) + self.rows, ("blocks",) + self.icons
            else:                       # in pictures
                import junior_pics
                self.pics = junior_pics.Pictures()
                card = ws.with_sd(lambda: _carts.junior_of(ws.cart["path"])).get("card")
                self._card_tile = card if type(card) is int else None
                self.rows = (self.FIX, "Resume", "Restart", "Quit")
                self.icons = ("",) * 4
        self._open()

    def _pic_h(self):
        """A picture's row: a finger's on a glass on its side, more upright."""
        cv = self.ws.sys_canvas
        return 46 if cv.h > cv.w else 36

    def draw_pics(self, cv, x, y, w):
        import junior_way
        junior_way.draw_pause(cv, x, y, w, self._pic_h(), self.PIC_GAP, self.ws, self.pics, self._card_tile, self._page.s._v["pic"])

    def pic_at(self, y):
        """The picture at `y` of the four, None in a gap."""
        h = self._pic_h()
        k = int(y) // (h + self.PIC_GAP)
        return k if 0 <= k < 4 and y % (h + self.PIC_GAP) < h else None

    def _fixes(self):
        """Whether Fix in Junior stands on the card: over a game Junior opens,
        but where its rules stand beside it (Junior's frame)."""
        ws = self.ws
        ed = ws.built("editor_app")
        return (ws.home.in_junior(ws.cart)
                and not (ed is not None and ed.junior and ws.game_pauses()))

    def _own_rows(self, own):
        """The game's own rows into the card, after Resume, in their order;
        a label the card already has is left out. Rows the card would not
        hold whole stand behind Game menu, its second page."""
        if not own:
            return
        rows, by = [], {}
        for index, label in own:
            if label not in self.rows and label not in by and label != self.GAME_MENU:
                by[label] = index
                rows.append(label)
        if not rows:
            return
        self._own = by
        if not self._holds(len(self.rows) + len(rows)):
            self._more = tuple(rows)
            rows = [self.GAME_MENU]
        self.rows = self.rows[:1] + tuple(rows) + self.rows[1:]
        self.icons = self.icons[:1] + (self.OWN_ICON,) * len(rows) + self.icons[1:]

    def card_h(self, n):
        """The height of the menu card with `n` rows, as the toolkit lays
        it out: its rows (`_row_px`) under what the card is without them
        (CARD_REST: its head is a row too)."""
        return self._card_at(n, self._row_px(n))

    def _card_at(self, n, px):
        """...with its rows `px` tall."""
        lay = self.ws.layout
        fs = lay.fs
        row = _ui_draw.metrics("row")
        if _desk_class():
            rest = self.CARD_REST_DESK * fs + px - row[6] * fs
        else:
            rest = self.CARD_REST * fs + px - row[5] * fs
        return rest + n * (px + row[7] * fs)

    def _row_px(self, n):
        """How tall a card of `n` rows has each: the row metric; a finger's
        (`ui_draw.TAP_ROW`) where the board's tap floor stands and on a desk
        whose own rows are under a finger's size (`chrome.finger_px`, the
        7-inch P4); and there no less than that size where the card would
        not hold them otherwise (the 3.5-inch glass on its side)."""
        ws = self.ws
        desk = _desk_class()
        px = _ui_draw.metrics("row")[6 if desk else 5] * ws.layout.fs
        w, h = ws.panel_wh
        least = _finger_px(w, h, ws.panel_diagonal_in)
        if not (_ui_draw.tap_floor() or desk and least > px):
            return px
        tall = max(px, _ui_draw.TAP_ROW)
        return tall if self._card_at(n, tall) <= self._room() else max(px, least)

    def _room(self):
        """The height a card may take: what it centres on, under the bar
        where one shows over the paused game (there less the gap a popover
        keeps, where a tap floor's card may take it whole: `surface`)."""
        ws = self.ws
        room = self._ground()[3]
        if self._bar_over():
            room -= ws.layout.cy
            if _ui_draw.tap_floor():
                room -= 8 * ws.layout.fs
        return room

    def _holds(self, n):
        """Whether the menu card holds `n` rows whole."""
        return self.card_h(n) <= self._room()

    def _game_menu(self, on):
        """The card's second page, the game's own rows alone (`on`), or the
        first again, the keys on Game menu. None of a page's rows is on the
        other, so the page opens again on them, as the card's open does."""
        if on:
            self._first = (self.rows, self.icons)
            self.rows, self.icons = self._more, (self.OWN_ICON,) * len(self._more)
            self.page, self._new_rows = 2, self.rows[0]
        else:
            self.rows, self.icons = self._first
            self.page, self._new_rows = 0, self.GAME_MENU
        self._fresh = True
        self._page.open(hook="put")
        self.ws.pause_touch()

    def stop(self):
        """Open the stop card over the run that stopped (its error, or its
        notice, is the Player's), its rows by the run's kind."""
        ws = self.ws
        player = ws.run.player
        self.stopped = True
        self._own = None
        cart = ws.cart or {}
        if player.notice is not None:
            rows = ((self.UPDATES, self.HOME) if player.newer else
                    (self.NATIVE, self.HOME) if player.native_off else (self.HOME,))
            if player.notice_detail:
                rows += (self.DETAILS,)
        elif ws.run.project is None:
            rows = (self.RESTART, self.HOME, self.DETAILS)
        elif _carts.is_compiled(cart):
            rows = ((self.RESTART, self.SEE_CODE, self.HOME, self.DETAILS)
                    if ws.text.code_sources() else (self.RESTART, self.HOME, self.DETAILS))
        else:
            rows = (self.SEE_WHY, self.RESTART, self.HOME, self.DETAILS)
        self.details = False
        self.code = None
        self.codes = ()
        self._matrix = None
        self._stop_rows = ()
        self.rows = rows
        self.icons = tuple([self._STOP_ICONS[r] for r in rows])
        self._open()

    def _open(self):
        ws = self.ws
        self.open = True
        self._of = ws.run.player
        ws.notices.pause_found()
        self.page = 0
        self._chosen = None
        self._fresh = True
        ws.input.spend_key()        # the key that opened it is no press of the menu's
        self._hold.drop()
        self.ws.bar_layer.drop_strips("pause")   # its bar's strip with it
        self._capture = True
        self._host.reset()
        if self._page is None:
            import uitree_app
            import pause_ui
            self._page = uitree_app.hosted_page(pause_ui.page, self._host, self, env=self)
            self._page.bare = True    # the held game is its ground
        self._page.band = self.pics is None or self.stopped     # its pictures name no keys
        self._page.open(hook="put")
        ws.pause_touch()

    def put(self, s):
        """The card as the page shows it (pause_ui's `put` hook): the row
        the keys go to where its rows were replaced, else None."""
        ws = self.ws
        cart = ws.cart
        s.pics = self.pics is not None and not self.stopped
        if s.pics:
            s.pic = 0
            s.pics_h = 4 * self._pic_h() + 3 * self.PIC_GAP
        s.title = str((cart.get("title") if cart else "") or "Cart")
        s.card = "stop" if self.stopped else ("options" if self.page == 1 else "menu")
        focus = None
        if self._fresh or self._new_rows:   # an open: its rows, the keys on the first
            s.rows = [{"id": r, "icon": i} for r, i in zip(self.rows, self.icons)]
            s.sel = self._new_rows or self.rows[0]
            focus = None if self._fresh else self._new_rows
            self._fresh = False
            self._new_rows = None
        s.details = self.details
        desk = _desk_class()
        s.code = self.code is not None
        if s.code:
            n = len(self.codes)
            s.qr_hint = ("Next (%d of %d)" % (self.code + 1, n) if self.code + 1 < n
                         else "Done (%d of %d)" % (n, n) if n > 1 else "Done")
            s.qr_h = self._qr_side(desk)
        s.w = (520 if desk else 288) if self.stopped else (300 if desk else 188)
        s.back_word = (("Back" if self.details else "Home") if self.stopped
                       else ("Back" if self.page else "Resume"))
        if not self.stopped:
            s.state = "Paused"
            cur, lo, hi = _set.level(ws, "volume")
            s.vol, s.vlo, s.vhi = cur, lo, hi
            s.vicon = "mute" if cur == lo else "volume"
            return focus
        player = ws.run.player
        s.crash = player.notice is None
        if player.notice is not None:
            s.state = ""
            s.sentence = str(player.notice_title or "")
            s.words = str(player.notice or "")
            s.error = str(player.notice_detail or "")
            s.details = self.details and bool(player.notice_detail)
        else:
            s.state = "Stopped"
            s.sentence = _ch.crash_title(ws.cart_error, player.crash_line)
            rows = self._stop_rows[0] if self.details and self._stop_rows else self.rows
            err = str(ws.cart_error or "").strip()
            net = err.startswith(_ui_draw.s("stuck.net").split("%")[0])
            s.words = _ui_draw.s("stop.maker" if self.SEE_WHY not in rows
                                 else "stop.net" if net else "stop.yours")
            s.error = err or _ui_draw.s("chrome.no_text")
        return focus

    def _put(self):
        """What the card shows moved: the page takes it."""
        import pause_ui
        self._page.run(pause_ui.put, action="put")
        pause_ui.ui.commit(self._page)
        self.ws.pause_touch()

    def all(self):
        """The page's damage: the card draws again -- as a change the WM
        paints, or from inside the card's own draw (a band that names its
        focused row a frame late), as the next frame that draw owes."""
        if self._painting:
            self._grew = True         # its body outgrew the card it was laid in
            self.ws.request_frame()
        else:
            self.ws.pause_touch()

    def volume(self, v):
        """Options' slider moved."""
        _set.set_level(self.ws, "volume", v)
        self._put()

    def _qr_side(self, desk):
        """The code's square: the largest symbol at `crash_qr.MODULE_PX` a
        module, on the handheld as tall as the glass leaves the card."""
        import moy_qr
        side = (17 + 4 * moy_qr.MAX_VERSION + 2 * moy_qr.QUIET) * _crash_qr().MODULE_PX
        return side * 2 if desk else side

    def _rows_now(self, rows, sel):
        self.rows = rows
        self.icons = tuple([self._STOP_ICONS[r] for r in rows])
        self._new_rows = sel

    def _tell(self):
        """Tell its maker: the report's first code, standing in for the
        card's words and rows."""
        ws = self.ws
        if not self.codes:
            cart = ws.cart or {}
            u = ws.updater
            fw = _set.version_words(u, u.channel() if u is not None else None)
            cq = _crash_qr()
            self.codes = cq.pages(cq.report(cart.get("id"), cart.get("version"),
                                            _set.board_of() or "host", fw or "host",
                                            ws.cart_error, ws.run.player.crash_line))
        self._show_code(0)

    def _show_code(self, i):
        import moy_qr
        self.code = i
        self._matrix = moy_qr.encode(self.codes[i])
        self._put()
        self.ws.mark_dirty()

    def next_code(self):
        """Enter or a tap on the code: the next one, or Details again after
        the last."""
        if self.code is None:
            return
        if self.code + 1 < len(self.codes):
            self._show_code(self.code + 1)
        else:
            self._untell()

    def qr_keys(self, i):
        """The code's keys: Enter is the next code (B is the card's back)."""
        if i.pressed("a"):
            self.next_code()
            return True
        return False

    def _untell(self):
        """Details again, the keys on Tell its maker."""
        self.code = None
        self._matrix = None
        self._rows_now((self.TELL, self.DETAILS), self.TELL)
        self._put()
        self.ws.mark_dirty()

    def _details(self):
        """Details shown or hidden: shown, the error exact over Tell its
        maker (a crash's: a notice has no report) and Details again."""
        self.details = not self.details
        if self.details:
            self._stop_rows = (self.rows, self.icons)
            if self.ws.run.player.notice is None:
                self._rows_now((self.TELL, self.DETAILS), self.TELL)
        elif self._stop_rows:
            self.rows, self.icons = self._stop_rows
            self._new_rows = self.DETAILS
        self._put()
        self.ws.mark_dirty()

    def draw_qr(self, cv, rect):
        """The shown code (pause_ui's canvas), and where there are more its place in the set ("1/2") in
        the room left of it."""
        if self._matrix is None:
            return
        import moy_qr
        scale = moy_qr.draw(cv, rect, self._matrix)
        n = len(self.codes)
        if n > 1:
            room = (rect[2] - (len(self._matrix) + 2 * moy_qr.QUIET) * scale) // 2
            _ui_draw.label(cv, (rect[0], rect[1], room, 16), "%d/%d" % (self.code + 1, n),
                           self.ws.theme_colors["value"], _ui_draw.ALIGN_CENTER)

    def away(self):
        """A press outside the card: Options back to the menu, the menu
        back to the game (at the frame's tail); the stop card stays."""
        if self.page == 2:
            self.ws.defer(self.back, toast=False)   # its rows change: outside the page's run
        elif self.page:
            self.back()
        elif not self.stopped:
            self.chosen("Resume")

    def off_game(self, px, py):
        """Whether a press at (px, py) lands off the held game's window on
        the windowed desk (another window, the desk): that press is theirs,
        the card's run left as `step_aside` leaves it."""
        wm = self.ws.wm
        if getattr(wm, "mode", None) != "desktop":
            return False
        win = wm.windows.get("desktop")
        if win is None or win.minimized or win.saved is not None:
            return False
        return not (win.x <= px < win.x + win.w and win.y <= py < win.y + win.h)

    def step_aside(self):
        """A press on another window: a paused game resumes beside it, as a
        playtest runs beside the Editor typed in; a stopped run ends for
        its caller, and no main of its cart opens in the window the press
        turned from (`choose_row`'s `aside`)."""
        if self.stopped:
            self.choose_row(self.HOME, aside=True)
        else:
            self.close()

    def chosen(self, row):
        """A row the page chose: Options and Details change the card now;
        a row that leaves it acts at the frame's tail."""
        if row in ("Options", self.DETAILS, self.TELL):
            self.choose(self.rows.index(row))
            return
        self._chosen = row
        self.ws.defer(self._take, toast=False)

    def _take(self):
        row, self._chosen = self._chosen, None
        if self.open and row in self.rows:
            self.choose(self.rows.index(row))

    def focused(self):
        """The row the keys are on, None while the card is down."""
        if self.open and self.pics is not None:
            return self.rows[self._page.s._v["pic"]]
        return self._page.s._v["sel"] if self._page is not None and self.open else None

    def close(self):
        """Resume: the run is given back (a stopped run's card goes Home)."""
        if not self.open:
            return
        if self.stopped:
            self.choose_row(self.HOME)
            return
        self.open = False
        self._hold.unsnap(self.ws, self.ws.sys_canvas)   # the frame as the game left it
        self._hold.drop()
        self._release()
        self.ws.bar_layer.drop_strips("pause")   # its bar's strip with it
        if self.ws.netplay is not None:
            self.ws.netplay.pause(False)
        self.ws.run.player.pace.resume()
        self.ws.pause_touch()
        self.ws.say_start_select()

    def _release(self):
        """The page lets go of what it holds: the card holds nothing while
        it is down."""
        if not self.open and self._page is not None:
            self._page.forget()
            self.pics = None

    def back(self):
        """Esc and B: a code back to the stop card, Options back to the
        menu, the menu back to the game."""
        if self.code is not None:
            self._untell()
        elif self.details and self.stopped:
            self._details()
        elif self.page == 2:
            self._game_menu(False)
        elif self.page:
            self.page = 0
            self._put()
        else:
            self.close()

    def dismiss(self):
        """Close the card, if one is up: what it was open over is left."""
        if self.open:
            self._shut()

    def ended(self, player):
        """`player`'s run ended, or another starts in its place: a card
        open over it goes. Another run's stays."""
        if self.open and self._of is player:
            self._shut()

    def go_behind(self):
        """The front run goes behind another on the desk: a paused one goes
        on there, its card down."""
        if self.stopped:
            self.dismiss()
        else:
            self.close()

    def _shut(self):
        """The card goes, the run's last frame put back."""
        self.open = False
        self.stopped = False
        self._hold.unsnap(self.ws, self.ws.sys_canvas)
        self._hold.drop()
        self._release()
        self.ws.bar_layer.drop_strips("pause")   # its bar's strip with it
        self.ws.pause_touch()
        self.ws.mark_dirty()

    def choose_row(self, row, aside=False):
        """A stop card's row: See why throws into the Code tab on the line,
        See the code opens a compiled cart's `src/` there to read, Restart
        runs the cart again, Open Updates opens Settings' Updates and Open
        Settings its App permissions, Home
        leaves by the run's own door (`Spine.end_run`: for its caller, a
        module's run for its cart's main), and Details shows or hides the
        error exact, the card staying up. `aside`: the run only ends, for
        its caller (`step_aside`)."""
        ws = self.ws
        if row == self.DETAILS:
            self._details()
            return
        if row == self.TELL:
            self._tell()
            return
        self._shut()
        if row == self.SEE_WHY and ws.crash_to_code():
            return
        if row == self.SEE_CODE and ws.see_code():
            return
        if row == self.RESTART:
            ws.reset_canvas_state()
            ws.restart()
            return
        ws.cart_error = None
        ws.reset_canvas_state()
        if ws.wm.top_is_player():
            if row == self.HOME and not aside:
                ws.spine.end_run()
            else:
                ws.spine.exit_to_caller()
        if row == self.UPDATES:
            ws.open_settings()
            ws.settings_layer.show_row("ota_channel")
        elif row == self.NATIVE:
            ws.open_settings()
            ws.settings_layer.open_page("permissions")

    def choose(self, i):
        ws = self.ws
        row = self.rows[i]
        pics = self.pics is not None
        if self.stopped:
            self.choose_row(row)
            return
        if row == "Resume":
            self.close()
            return
        if row == self.KEYS:
            self.close()
            ws.osk.raised()
            return
        if row == self.FIX:
            self._shut()
            ws.run.player.pace.resume()
            ws.home.fix_in_junior()
            return
        if row == self.GAME_MENU and self._more and not self.page:
            self._game_menu(True)
            return
        own = self._own
        if own and row in own:
            self.close()                  # the run again, which hears its row
            ws.run.player.menu_chosen(own[row])
            ws.mark_dirty()
            return
        if row == self.WINDOW:
            self.close()
            ws.wm.play_in_window()        # the same run, in a desk window
        elif row == self.MINIMISE:
            self._shut()                  # the run stays held: it joins the running set
            if not ws.procs.minimise():
                ws.run.player.pace.resume()
        elif row == self.RESTART_MATCH:
            self._shut()
            ws.run.player.pace.resume()
            if ws.link.lobby_start(ws):
                ws.reset_canvas_state()
                ws.start(plan="nearby")
        elif row == self.BACK_LOBBY:
            self._shut()
            ws.run.player.pace.resume()
            title = str((ws.cart or {}).get("title") or "")
            ws.link.lobby_back(ws)
            ws.play_sheet.reopen_lobby(ws, title, "")
        elif row == "Restart":
            self.close()
            ws.reset_canvas_state()
            if ws.cart and ws.cart.get("opened"):
                ws.cart["restarted"] = 1        # a module that goes on where it was is told
            ws.restart()                 # the same cart from the top, same caller
        elif row == "Options":
            self.page = 1
            self._put()
            return
        elif row == "Quit":
            np = ws.netplay
            if np is not None:
                self._shut()
                ws.run.player.pace.resume()
                np.close()               # sends BYE before tearing down
                ws.link.lobby_leave(ws)
            else:
                self.close()
            ws.reset_canvas_state()
            ws.spine.end_run()
            if pics and ws.wm.top_is("menu"):
                ws.home.go_home()       # its picture is the home
        ws.mark_dirty()

    def handle_input(self, i):
        if i.pressed("b") or i.pressed("stop") or getattr(i, "typed", 0) == 27:
            self.back()
            return
        self._page.keys(i)

    def shows_bar(self):
        """Whether the bar shows over the paused game (owner, 2026-11-05):
        on a handheld, over a game full screen, so the status cluster and
        the control center are reachable while it is paused."""
        return self.open and self._bar_over()

    def _bar_over(self):
        ws = self.ws
        return (not self.stopped and ws.wm.top_is_player()
                and not ws.windowed_chrome and not _desk_class())

    def at_top(self):
        """The keys are on the card's first row: up walks onto the bar."""
        return not self.page and self.focused() == self.rows[0]

    def handle_pointer(self, px, py, click):
        ws = self.ws
        if click and self.shows_bar() and ws.bar_layer.handle_bar_tap("pause", px, py):
            ws.pause_touch()
            return
        self._page.point(px, py, click)

    def surface(self):
        """The rect the card centres on: `_ground`, or what the bar leaves
        of it, where the card would lie under the bar."""
        x, y, w, h = self._ground()
        if self.pics is not None and self._bar_over():
            cy = self.ws.layout.cy
            return (x, y + cy, w, h - cy)
        if not self.stopped and self.page != 1 and self._bar_over():
            cy = self.ws.layout.cy
            if (h - self.card_h(len(self.rows))) // 2 < cy:
                return (x, y + cy, w, h - cy)
        return (x, y, w, h)

    def opens(self):
        """Whether the card's next draw is its first, over the game's frame."""
        return self._capture

    def _ground(self):
        """The paused game's window content on the windowed desk, else the
        glass."""
        ws = self.ws
        wm = ws.wm
        if getattr(wm, "mode", None) == "desktop":
            win = getattr(wm, "windows", {}).get("desktop")
            if win is not None and not win.minimized:
                return win.content_rect()
        cv = ws.sys_canvas
        return (0, 0, cv.w, cv.h)

    def draw(self):
        # The card is the shell's, not the held cart's: the shell's fonts and
        # icons, whatever the run left the app-cart boundary at.
        was = _ui_draw.cart_text(False)
        try:
            self._draw()
        finally:
            _ui_draw.cart_text(was)

    def _draw(self):
        ws = self.ws
        cv = ws.sys_canvas
        hold = self._hold
        top = ws.wm.top_is_player()
        if self._capture and top and ws.sysmenu.open and self.shows_bar():
            self._capture = False
            if ws.run.canvas is cv:
                hold.snap(ws, cv)
                _ui_draw.scrim(cv, ws.theme_colors, self.scrim_rect())
                hold.keep(ws, cv, (0, 0, cv.w, cv.h), self._washed_key(cv), True)
        if ws.sysmenu.open and self.shows_bar():
            # a popover the bar opened over the paused game (the control
            # center): over the paused game kept washed, the bar and the
            # popover, which the pause draws (the popover's own layer is
            # under this one); the card waits
            if not (hold.snapped and hold.put(ws, cv, (0, 0, cv.w, cv.h),
                                              self._washed_key(cv))):
                # the wash over the frame put back, never over the last one's
                hold.unsnap(ws, cv)
                if hold.snapped or ws.run.canvas is not cv:
                    _ui_draw.scrim(cv, ws.theme_colors, self.scrim_rect())
                    if hold.snapped:
                        hold.keep(ws, cv, (0, 0, cv.w, cv.h), self._washed_key(cv), True)
            ws.icon_spec()
            self._bar()
            ws.menu_ui._draw_sysmenu()
            return
        if not top:
            self._capture = False         # a notice over the screen it opened from
        elif self._capture:
            self._capture = False
            if ws.run.canvas is cv:
                hold.snap(ws, cv)
        elif hold.snapped and hold.put(ws, cv, (0, 0, cv.w, cv.h), self._washed_key(cv)):
            ws.icon_spec()
            self._card()                  # over the frame kept washed
            self._bar()
            return
        else:
            hold.unsnap(ws, cv)
        ws.icon_spec()                    # the theme's set in the engine, as the bar has it
        # the paused game dims under the card (D-01): over the frame just
        # put back, or the composite just made, never over the last scrim;
        # the whole glass, or on the desk the content under its bar
        if hold.snapped or ws.run.canvas is not cv or not top:
            _ui_draw.scrim(cv, ws.theme_colors, self.scrim_rect())
            if hold.snapped and top:
                hold.keep(ws, cv, (0, 0, cv.w, cv.h), self._washed_key(cv), True)
        self._card()
        self._bar()

    def _bar(self):
        """The bar over the paused game, where it shows (`shows_bar`)."""
        if self.shows_bar():
            self.ws.bar_layer.draw_status_strip("pause")

    def _washed_key(self, cv):
        """What the kept frame washed is a function of: the frame kept, the
        glass and the look."""
        return (self.ws.held_pages[2], cv, cv.w, cv.h, self.scrim_rect(),
                self.ws.look.look_gen)

    def scrim_rect(self):
        """What the card's scrim washes: on the desk, and under a notice
        over the screen it was asked from, the content under its bar, else
        the glass -- a desk game full screen's too."""
        ws = self.ws
        wm = ws.wm
        if not wm.top_is_player() or (getattr(wm, "mode", None) == "desktop"
                                      and not self._over_full()):
            lay = ws.layout
            return (lay.cx, lay.cy, lay.cw, lay.ch)
        cv = ws.sys_canvas
        return (0, 0, cv.w, cv.h)

    def _over_full(self):
        """Whether the card is over a desk game full screen."""
        win = getattr(self.ws.wm, "windows", {}).get("desktop")
        return win is not None and not win.minimized and win.saved is not None

    def draw_card(self):
        """The card alone, over a scrim already there: the desk's frame
        that paints the card's change and nothing under it."""
        was = _ui_draw.cart_text(False)
        try:
            self.ws.icon_spec()
            self._card()
        finally:
            _ui_draw.cart_text(was)

    def box(self):
        """The card's box on the glass, None before it first draws."""
        return self._host.box("Pictures" if self.pics is not None else "Pause") if self._host is not None else None

    def card_rect(self):
        """The rect the card's last draw painted, its shadow's reach with
        it, on the glass; None before it first draws. A draw that had not
        settled lays its body out before it knows its height, and one whose
        hints moved draws them before the card fits them: down to the foot
        of the surface it centres on."""
        box = self.box()
        if box is None:
            return None
        x, y, w, h = box
        dp = _ui_draw.depth()
        r = (dp[8] + abs(dp[9]) + abs(dp[10]) + 2) * self.ws.layout.fs
        cv = self.ws.sys_canvas
        x0, y0 = max(0, x - r), max(0, y - r)
        x1, y1 = min(cv.w, x + w + r), min(cv.h, y + h + r)
        if self._host.owed or self._grew:
            sx, sy, sw, sh = self.surface()
            y1 = max(y1, min(cv.h, sy + sh + r))
        return (x0, y0, x1 - x0, y1 - y0)

    def _card(self):
        ws = self.ws
        cv = ws.sys_canvas
        rect, desk = self.surface(), _desk_class()
        px = self._row_px(len(self.rows))
        self._host.finger = desk and px > _ui_draw.metrics("row")[6] * ws.layout.fs
        self._host.finger_row = px
        self._host.begin(cv, ws.theme_colors, rect, desk)
        self._painting, self._grew = True, False
        try:
            self._page.paint(0.0, cv, ws.theme_colors, rect, desk)
        finally:
            self._painting = False
        if self._host.due():
            ws.request_frame()


class DeleteConfirm:
    """The one question before a cart is deleted, on every route that
    deletes one: Make's X and DEL, the desk PROJECTS window's Delete, a
    card menu's Delete and the system menu's "Delete cart". Deleting a cart
    is permanent (the Trash holds files, never carts), so the console asks
    in a dialog (runtime/shell/confirm_ui.py, a `uitree` page): "Delete
    <title>?", "This can't be undone.", Cancel and Delete, focus opening on
    Cancel. The dialog dims the content under the bars (D-01), centred in
    it.

    Its keys and taps go to the page's engine, which moves focus between
    the buttons and activates one; B, Esc, HOME, the console's key (the
    T-Deck's Mic) and a press outside the card cancel. The answer runs at
    the frame's tail.

    The same dialog asks the running set's one question (`ask_close`,
    runtime/shell/procs.py): a game that does not fit beside the ones
    running names what to close, Cancel and Close; and the Player's before
    a compiled game the VM must stop for while the music holds the Wi-Fi,
    Cancel and Stop & play (`verb` "stop_play").

    And a cart beamed from a console nearby (`ask_close` with `verb`
    "receive" and `no`, runtime/run/link_beam.py): "Receive <title>?", the
    console it comes from, No and Receive; every way the dialog closes but
    Receive answers no.

    And the first run of a cart that arrived as files (`ask_lines`,
    `Notices.ask_first`): "Open <title>?" over the install prompt's lines
    (`app_perms.rows`), No and Open.

    And the intents' "open with" menu (`choose`, runtime/system/intents.py):
    "Open with", the item's name over a menu of the apps that open it, each
    row its app's icon and title, the one chosen last first and focused, and
    Cancel.

    And the Editor's over an edit of a shipped app it opened read-only
    (`ask_close` with `verb` "make_own", `EditorApp.refuse_edit`): it is a
    Moybyte cart, Not now and Make my own. Its buttons, like every page's,
    take only a press that starts on them (`ui_host.AppHost.point`), so the
    stroke whose edit opened it never answers it as it lifts.

    And what the console tells once and waits to be read (`tell`,
    `Notices.card_trouble`): a title over its lines, and OK; every way the
    dialog closes dismisses it."""

    UNDONE = "This can't be undone."

    def __init__(self, ws):
        self.ws = ws
        self.open = False
        self.cart = None
        self.title = ""
        self.verb = "delete"         # the question's verb (confirm_ui.VERBS)
        self._then = None            # what follows a delete (the open cart's: go home)
        self._host = _ui_draw.AppHost()
        self._page = None
        self.focused = None          # the focused button as the last frame left it
        self.drawn = False           # the question has been on the glass: until its first
        #                              frame it has no button, and a key answers nothing
        self.line = self.UNDONE      # the line under the title
        self._act = None             # what the verb does
        self.rows = ()               # a choice's rows (`choose`), else ()
        self.icons = ()
        self._choice = None          # fn(i) told the row picked, None on a cancel
        self.lines = ()              # a first-run prompt's lines (`ask_lines`), else ()
        self._no = None              # what a cancel answers (`ask_close`'s `no`)
        self._told = False           # the lines are (line, tone) rows already (`offer`)
        self._save = None            # a move's Save (`ask_switch`)

    def _arm(self, verb):
        ws = self.ws
        self.verb = verb
        self.open = True
        self.focused = None
        self.drawn = False
        ws.input.spend_key()         # the key that asked is no press of the dialog's
        if self._page is None:
            import uitree_app
            import confirm_ui
            self._page = uitree_app.hosted_page(confirm_ui.page, self._host, self, env=self)
            self._page.bare = True    # the content it dims is its ground
            self._page.band = False   # the dialog's buttons are its keys
        self._page.open(hook="asked")
        ws.mark_dirty()

    def line_rows(self):
        """The first-run prompt's lines as (line, tone) rows; a `tell`'s and
        an `offer`'s are their own."""
        return self.lines if self.verb == "tell" or self._told else _perms.rows(self.lines)

    def all(self):
        """The page's damage: the frame draws again."""
        self.ws.mark_dirty()

    def choose(self, title, label, rows, icons, then):
        """Ask which of `rows` (their `icons` beside them), under `label`:
        `then(i)` with the row picked, at the frame's tail, or `then(None)`
        where the menu was cancelled."""
        self._drop_choice()
        self._no = None
        self.cart = None
        self.title = title
        self.line = label
        self.lines = ()
        self.rows = list(rows)
        self.icons = list(icons)
        self._then = self._act = None
        self._choice = then
        self._arm("choose")
        return True

    def _drop_choice(self):
        fn, self._choice = self._choice, None
        self.rows = self.icons = ()
        if fn is not None:
            fn(None)

    def ask_close(self, title, line, then, verb="close", no=None, lines=(), told=False):
        """Ask to close what `title` names so that what `line` says can
        open; `then()` closes it and opens that. `verb` names the answer
        where Close does not (confirm_ui.VERBS), and `no()` runs at the
        tail on every other answer. `told`: `lines` are (line, tone) rows
        already, not a first-run prompt's."""
        self._drop_choice()
        self._no = no
        self._save = None
        self._told = told
        self.cart = None
        self.title = title
        self.line = line
        self.lines = lines
        self._then = None
        self._act = then
        self._arm(verb)
        return True

    def ask_lines(self, title, lines, then, verb="open"):
        """Ask the install prompt's question: `title` over the prompt's
        `lines` (`app_perms.rows`), No and Open (`verb` "use": Use);
        `then()` on it."""
        return self.ask_close(title, "", then, verb, lines=list(lines))

    def tell(self, title, rows):
        """Say `title` over `rows` ((line, tone) rows, tone plain, dim or
        danger), and OK."""
        return self.ask_close(title, "", None, "tell", lines=tuple(rows))

    def offer(self, title, rows, then, verb="open", no=None):
        """Say `title` over `rows` (as `tell`'s), with No and Open (or
        `verb`'s word); `then()` on it, `no()` on every other answer."""
        return self.ask_close(title, "", then, verb, no, lines=tuple(rows), told=True)

    def ask_switch(self, title, rows, then, save=None):
        """Ask before the console moves to another Wi-Fi network: `title`
        over `rows` (as `tell`'s), Cancel and Move, `then()` on Move; with
        `save`, a Save between them, `save()` on it."""
        self.ask_close(title, "", then, "switch_save" if save is not None else "switch",
                       lines=tuple(rows), told=True)
        self._save = save
        return True

    def saved(self):
        """A move's Save: `save()` at the tail."""
        fn, self._save = self._save, None
        self._act = self._no = None
        self._done()
        if fn is not None:
            self.ws.defer(fn, toast=False)

    def ask(self, cart, then=None):
        """Ask before `cart` (a cart dict, or None for the open cart) is
        deleted; `then()` runs after a delete that removed it."""
        ws = self.ws
        target = cart if cart is not None else ws.cart
        if target is None or not target.get("path"):
            return False
        why = open_guard.held_elsewhere(ws, target)
        if why is not None:
            ws.notices.notice(why, "Close it there first to delete it here.", "warn")
            return False
        name = str(target.get("title") or "").strip()
        self._drop_choice()
        self._no = None
        self.cart = cart
        self.title = "Delete %s?" % name if name else "Delete this cart?"
        self.line = self.UNDONE
        self.lines = ()
        self._then = then
        self._act = self._delete
        self._arm("delete")
        return True

    def _done(self):
        """The dialog is answered: it goes, and its page lets go of what it
        holds at the frame's tail (a handler runs inside its frame)."""
        self.open = False
        self.ws.defer(self._release, toast=False)
        self.ws.mark_dirty()

    def _release(self):
        if not self.open and self._page is not None:
            self._page.forget()

    def cancel(self):
        """The cart stays."""
        if not self.open:
            return
        self.cart = self._then = self._act = None
        self._done()
        self._drop_choice()
        no, self._no = self._no, None
        if no is not None:
            self.ws.defer(no, toast=False)

    def answer(self):
        """The verb: it acts at the tail."""
        act, self._act = self._act, None
        self._no = None
        self._done()
        if act is not None:
            self.ws.defer(act, toast=False)

    def picked(self, i):
        """A choice's row `i`: its `then(i)` at the tail."""
        fn, self._choice = self._choice, None
        self.rows = self.icons = ()
        self._done()
        if fn is not None:
            self.ws.defer(lambda: fn(i), toast=False)

    def _delete(self):
        ws = self.ws
        cart, then = self.cart, self._then
        self.cart = self._then = None
        before = len(ws.carts.all)
        ws.carts.delete(cart)
        if then is not None and len(ws.carts.all) < before:
            then()
        ws.mark_dirty()

    def _unwash_strip(self, cv):
        """The desk's PROJECTS window's hint strip names the dialog's keys
        (`launcher_layer.modal_keys`), so it stays unwashed, as under the
        system menu (`SystemMenuUI._scrim_bands`): its pixels back from the
        window's buffer over the dialog's scrim, where the card is clear of
        it."""
        ws = self.ws
        p = ws.menu_ui._projects()
        blit = getattr(cv, "blit_strip_rect", None)
        if p is None or p[1] is None or blit is None:
            return
        sx, sy, sw, sh = p[1]
        card = self._host.box(self.title)
        if card is not None and card[0] < sx + sw and sx < card[0] + card[2] \
                and card[1] < sy + sh and sy < card[1] + card[3]:
            return
        win = ws.wm.windows["projects"]
        cx, cy = win.content_rect()[:2]
        blit(win.buf, cx, cy, sx, sy, sw, sh)

    def handle_input(self, i):
        if i.pressed("b") or i.pressed("stop") or i.pressed("home") or getattr(i, "typed", 0) == 27:
            self.cancel()
            return
        self._page.keys(i)

    def handle_pointer(self, px, py, click):
        card = self._host.box(self.title)
        if click and card is not None and not _in_box(px, py, card):
            self.cancel()             # a press outside the card: the cart stays
            return
        self._page.point(px, py, click)

    def surface(self):
        """What the dialog dims and centres in: the content under the bars."""
        lay = self.ws.layout
        return (lay.cx, lay.cy, lay.cw, lay.ch)

    def draw(self):
        if not self.open:
            return
        ws = self.ws
        cv = ws.sys_canvas
        ws.icon_spec()                # the theme's set in the engine, as the bar has it
        rect, desk = self.surface(), _desk_class()
        self._host.begin(cv, ws.theme_colors, rect, desk)
        self._page.paint(0.0, cv, ws.theme_colors, rect, desk)
        self._unwash_strip(cv)
        self.focused = self._host.focused()
        self.drawn = True
        if self.open and self._host.due():
            ws.request_frame()


# A popover's fade, rows at the scale (native/moy_ui/moy_ui_api_int.h's FADE_H).
class SystemMenuUI:
    """The ≡ system menu's rows and their actions (#52). Its card is
    runtime/shell/sysmenu_ui.py's page, the `sysmenu` Popup's rows hung from
    `_menu_cell`; About is about_ui's card. The `sysmenu` Popup, the `_about` flag,
    `reboot_hook` and `toggle_sysmenu()` stay on the Workstation (its tested
    surface); the privileged verbs (REBOOT, DELETE) are reached through it."""

    def __init__(self, ws):
        self.ws = ws
        self._host = _ui_draw.AppHost(None, self)   # a finger held on it drags its rows
        self._page = None           # sysmenu_ui's page, made at the first draw
        self._items = None          # the Popup's rows the page holds ...
        self._took = None           # ... at (its row, its anchor)
        self._tap = None            # the row a tap chose, run at the frame's tail
        self._painting = False      # inside the card's draw (`all`)
        self._card_at = (0, 0)      # where a card's menu hangs (`open_card`)
        self._w_kept = [None, 0, False, 0]  # _look_w's last: its rows, scale, desk, width
        self._card_proj = False     # a card's menu hangs from PROJECTS' hero
        self.about = AboutCard(ws)
        # The handheld home under the card, washed (`put_home`), and the
        # frame that put it back
        self._held = _ui_draw.Hold()
        self._spage = None          # the popover's hint strip's page, made at its first paint
        self._shost = None
        self._skeys = None          # the keys its rows hold
        self._swas = [None] * 4
        self._put_f = -1
        self._key = None            # the key `put_home` asked, on frame `_key_f`
        self._key_f = -1

    def _sysmenu_items(self):
        """The rows for this open of the ≡ menu (see class note for the tuple form).
        The cart group is OMITTED entirely (not greyed) when it has no row."""
        rows = []
        cart = self.ws.cart
        if cart is not None and self.ws.app(getattr(self.ws.wm, "focus_key", None)) is not None:
            cart = None                 # an app of the shell's own is in front, the cart's window behind it
        page = self.ws.page
        # What only a pad's X, Y or shoulders reach on the surface holding
        # the keys (`Layer.pad_roles`), in the open cart's group or a group
        # of the surface's own: the d-pad, A, B and Start reach them too.
        held = self.ws.input_policy.holder()
        pads = [("item", w.upper(), _PadRole(self.ws, run), "more", w)
                for w, run in (held.pad_roles() if held is not None else ())]
        if cart is not None:
            # headed by the cart's own title over its verbs: in the browser
            # Download, and Play on the console where a console
            # serves the page, then Delete (which asks first:
            # `DeleteConfirm`), offered only for a cart the store can delete.
            # A built-in with none has no group. A run restarts from the
            # pause menu.
            verbs = []
            if page is not None and cart.get("path"):
                verbs.append(_page_row("save", lambda: page.save_cart(cart)))
                if page.served:
                    verbs.append(_page_row("pod", lambda: page.play_on_console(cart)))
            if self._deletable(cart):
                verbs.append(_row("item", "menu.delete_cart", self._menu_delete_cart))
            # over the Editor, the Handbook on the page for its tab in front
            # (`EditorApp.help`): a handheld's bar has no room for a "?"
            ed = self.ws.editor_app
            if ed is not None and self.ws.wm.input_kind() == "menu":
                verbs.insert(0, ("item", "HANDBOOK", ed.help, "doc", "Handbook"))
            verbs[:0], pads = pads, []
            if verbs:
                title = cart.get("title") or ""
                head = _row("header", "menu.cart")
                if title:
                    head = ("header", title.upper(), None, "", title)
                rows.append(head)
                rows.extend(verbs)
                rows.append(("sep",))
        elif self.ws.home.shown() or self._projects_focused():
            # over the home, or the desk's PROJECTS window holding the focus,
            # the selected card's group in the open cart's place: its title
            # over its verbs (`card_rows`)
            card = self.card_rows(None if self.ws.home.shown()
                                  else self.ws.projects_layer)
            if card:
                rows.extend(card)
                rows.append(("sep",))
        if pads:
            title = getattr(held, "TITLE", "")
            if title:
                rows.append(("header", title.upper(), None, "", title))
            rows.extend(pads)
            rows.append(("sep",))
        rows.append(_row("header", "menu.system"))
        # Home, wherever the screen is not the home: the way out of a surface
        # with no back of its own (the Editor's bar draws none, and the
        # T-Deck's Code tab types K), as the home key goes (`home_key`).
        ws = self.ws
        if not ws.windowed_chrome and not ws.home.shown():
            rows.append(_row("item", "menu.home", ws.home.home_key))
        # Minimise over an app cart on a handheld, the pause card's Minimise
        # for a game (the console key's tap over an app opens this menu): the
        # app runs on in the running set and the console goes home
        # (`Procs.minimise`), where Home ends its run (owner, 2026-12-09).
        procs = ws.procs
        if (procs.handheld() and ws.run.player.is_app() and procs.screen_now() is ws.run
                and procs._detachable()):
            rows.append(_HAND_MINIMISE[:2] + (procs.minimise,) + _HAND_MINIMISE[2:])
        # SEARCH (#105): only meaningful over the run-grid, so it's offered ONLY
        # from the launcher home -- the label flips to CLEAR SEARCH once a query
        # is active/typing, so the same row both opens and dismisses it.
        if self.ws.home.shown():
            sid = ("menu.clear_search" if (self.ws.search_typing or self.ws.search_query)
                   else "menu.search")
            rows.append(_row("item", sid, self.ws.home.toggle_search))
        if not ws.wm.top_is(ws.TASKS):
            rows.append(_row("item", "menu.tasks", ws.open_tasks))
        # Beaming where the console has a radio link that can come up: the
        # receive state opened, or the beam under way stopped.
        link = getattr(ws, "link", None)
        if link is not None and ws.netplay is None and link.usable():
            role = link.beam_role()
            label, icon, text = _BEAM_ROW.get(role, _BEAM_ROW[None])
            rows.append(("item", label, self._menu_beam, icon, text))
        rows.append(_row("item", "menu.settings", self.ws.open_settings))
        # The browser page's: full screen where the browser has it (not in an
        # iPhone's home-screen app, which is full screen); the page saved to
        # the Home Screen, the true full screen, where the browser has none,
        # is an iPhone's or an iPad's (Install where it offers that itself),
        # until it runs so; and the file chooser for carts, PICO-8 carts and songs where the store writes.
        if page is not None:
            if page.can_fullscreen and not (page.ios and page.app):
                rows.append(_page_row("unfull" if page.fullscreen else "full",
                                      page.toggle_fullscreen))
            if not page.app and (page.ios or page.installs or not page.can_fullscreen):
                rows.append(_page_row("install" if page.installs else "home",
                                      lambda: page.home_screen(ws)))
            if getattr(ws, "can_manage", True):
                rows.append(_page_row("add", page.add_files))
        rows.append(_row("item", "menu.about", self._menu_about))
        # Sleep where the board's idle ladder can blank its light (absent on
        # a tier with none); restarting the console is last.
        if getattr(self.ws, "idle_ladder", None) is not None:
            rows.append(_row("item", "menu.sleep", self._menu_sleep))
        rows.append(_row("item", "menu.reboot", self.reboot))
        return rows

    def card_rows(self, home=None):
        """A home's selected card as a menu group (the fullscreen home's,
        else `home`'s, the desk's projects window): its title over a row a
        verb of `card_verbs` (the favourite star's words follow its state;
        Delete asks first, as the cart group's does, and stands set apart
        under a rule). [] where the card has none."""
        home = home or self.ws.launcher_layer
        verbs = home.card_verbs()
        if not verbs:
            return []
        it = home.grid.selected()
        title = it.get("title") or ""
        rows = [("header", title.upper(), None, "", title) if title
                else _row("header", "menu.cart")]
        for v in verbs:
            if v == "favourite":
                fav = self.ws.carts.is_favorite(it)
                rows.append(_row("item", "menu.favourite_remove" if fav
                                 else "menu.favourite_add", home.toggle_favourite))
            else:
                label, icon, text = _CARD_ROW[v]
                if icon == _DANGER_ICON:
                    rows.append(("sep",))     # a verb that destroys, set apart
                rows.append(("item", label, _CardVerb(home, v), icon, text))
        return rows

    def open_card(self, home, at):
        """`home`'s selected card's group alone, as a menu hung at `at`
        (x, y): what a long press on the card and a gamepad's X open. False
        where the card has no verbs."""
        rows = self.card_rows(home)
        if not rows:
            return False
        self.open_for(home, rows, at)
        return True

    def open_for(self, home, rows, at):
        """`rows` as a menu of `home`'s selected card, hung at `at` (x, y)
        as its own group is (`open_card`): Make's New picker."""
        # from the desk's PROJECTS window the menu hangs from its hero's
        # cover, below or above it and inside the window (`_menu_cell`,
        # `surface`), never over the cover it acts on
        proj = self._projects() if home is self.ws.projects_layer else None
        proj = proj is not None and proj[2] is not None
        if proj:
            hx, hy, hw, hh = self._projects()[2]
            at = (hx + hw // 2, hy + hh)
        self.open_at(rows, at, proj)

    def open_at(self, rows, at, proj=False):
        """`rows` as a menu hung at `at` (x, y) on the glass: a card's
        group, or a bar row's More (`ZoneLook.open_more`). `proj`: hung
        from the desk's PROJECTS hero."""
        ws = self.ws
        m = ws.sysmenu
        m.fs = ws.look.effective_font_scale()
        m.cs = ws.layout.cs
        m.w = 0
        self._card_proj = proj
        self._card_at = at
        m.show(rows, widget="card")
        ws.popover_touch()

    def _deletable(self, cart):
        """Whether the open cart is the store's to delete: a store that
        writes, and a cart a Delete takes (`CartManager.deletable`)."""
        return bool(getattr(self.ws, "can_manage", True)) and self.ws.carts.deletable(cart)

    def _menu_delete_cart(self):
        # Ask before deleting the OPEN cart (None: carts.delete() targets
        # ws.cart, which need not be the home's selection); a delete that
        # removed it goes home. carts.delete() guards read-only / last-cart.
        self.ws.confirm.ask(None, self.ws.home.go_home)

    def _menu_beam(self):
        ws = self.ws
        if ws.link.beam_role() is None:
            ws.link.beam_receive(ws)
        else:
            ws.link.beam_stop(ws)
        ws.mark_dirty()

    def _menu_about(self):
        # About's card over the washed content (AboutCard).
        self.ws.mark_dirty()
        self.about.open()
        self.ws.about = True

    def _menu_sleep(self):
        # The idle ladder's BLANK rung now: the light goes off and the next
        # input wakes the screen (and is swallowed, as the ladder's own is).
        self.ws.idle_ladder.sleep()

    def reboot(self):
        """Restart Moybyte (the menu's row, and Settings' offer after a
        change a start takes). Device: the injected reboot hook
        (machine.reset). Host / no hook: a safe fallback to the home
        launcher (a hard reset would kill the sim window). It goes through
        `Workstation.go_away`: saved first, asked where a save failed."""
        self.ws.mark_dirty()
        self.ws.go_away(self._restart)

    def _restart(self):
        hook = self.ws.reboot_hook
        if hook is not None:
            try:
                hook()
                return
            except Exception as exc:  # noqa: BLE001
                print("Moybyte reboot failed:", exc)
        self.ws.home.go_home()                 # safe stub when no reboot hook is wired

    def _draw_sysmenu(self):
        """The popover: the menu's rows as sysmenu_ui's card (`_draw_look`), or
        a component in the system's flat card."""
        ws = self.ws
        m = ws.sysmenu
        if self.looked():
            self._draw_look()
            return
        if m.comp is None:
            return
        # A component's popover: the system's flat card, its drop inside the
        # panel's rect, the component's verbs in it; on a handheld home the
        # hint strip says its keys (`popover_strip_ui`)
        x, y, w, h = m.panel_rect()
        cv = ws.sys_canvas
        drop = _ui_draw.modal_drop(cv)
        _ui_draw.modal(cv, ws.theme_colors, (x, y, w, h - drop), _desk_class())
        comp = m.comp
        comp.draw(cv, (x, y, w, h - drop))
        if m.comp is not comp:
            return                      # a row it drew closed the popover, or opened another
        strip = self.about._strip()
        if strip is not None:
            self._draw_strip(cv, strip, comp.keys())

    def _draw_strip(self, cv, rect, keys):
        """The popover's hint strip (`popover_strip_ui.strip`) over the home's
        in `rect`, on the panel: `keys` the component's, written to its page
        where they are others."""
        pg = self._spage
        if pg is None:
            import uitree_app
            import popover_strip_ui
            self._shost = _ui_draw.AppHost()
            pg = self._spage = uitree_app.hosted_page(popover_strip_ui.strip, self._shost, self,
                                                      env=self)
            pg.band = False                  # it is the band
            pg.open()
        if keys is not self._skeys:
            import popover_strip_ui
            self._skeys = keys
            pg.run(popover_strip_ui.put, action="put")
            popover_strip_ui.ui.commit(pg)
        th = self.ws.theme_colors
        t = _ui_draw.UI_TARGET               # the target the frame set, given back after
        was = self._swas
        was[0] = t[0]                        # (one by one: a four-way unpack builds a tuple)
        was[1] = t[1]
        was[2] = t[2]
        was[3] = t[3]
        self._shost.begin(cv, th, rect, False)
        pg.paint(0.0, cv, th, rect, True)
        t[0] = was[0]
        t[1] = was[1]
        t[2] = was[2]
        t[3] = was[3]

    def strip_put(self, s):
        """The strip's rows (popover_strip_ui's `put`): the component's keys,
        a key and what it does each."""
        k = self._skeys
        s.hints = [dict(id=str(i), keys=k[i], words=k[i + 1]) for i in range(0, len(k) - 1, 2)]

    # -- the 2026-10 look's card (docs/history/look_2026-10.md step 25a) ----------------

    def scrims(self):
        """Whether a system modal's scrim is up: this menu or a card's menu,
        ABOUT, the pause menu, the delete confirm. A bar widget's popover (the calendar, Wi-Fi,
        power) hangs from its widget as an app's picker does, and dims
        nothing (docs/history/look_2026-10.md, D-01), but a handheld's
        control center, which dims the page beside it."""
        ws = self.ws
        m = ws.sysmenu
        return (m.open and (m.comp is None or getattr(m.comp, "SCRIM", None) is not None)) \
            or ws.about or ws.pause.open or ws.confirm.open or ws.play_sheet.open

    def draw_full(self, dt):
        """The menu on a frame of the whole glass: the scrim, then the card.
        Where the handheld home lies under it alone the frame under the
        card is held washed (`ui_draw.Hold`, surface model §14.5): a
        frame that put it back draws the card alone."""
        ws = self.ws
        f = ws.frame_state.frames_drawn
        if self._put_f != f:
            cv = ws.sys_canvas
            # the key the home's put asked this frame, before it drew
            key = self._key if self._key_f == f else self._home_key(cv)
            if key is None:
                self.scrim()
            else:
                # the scrim stores to the held layer as it lands; the rest
                # of the glass is copied there after it
                g = ws.launcher_layer.grid
                still = not (g.dragging or g.flinging)
                lay = self._held.layer(ws, cv, still, dt)
                also = None if lay is None else getattr(lay, "_buf", None)
                self.scrim(also)
                self._held.keep(ws, cv, (0, 0, cv.w, cv.h), key, still, dt,
                                self.scrim_rects() if also is not None else ())
        self._draw_sysmenu()

    def put_home(self, cv, dt):
        """Put the home under the open menu back washed, as the frame that
        held it left it: True when it was, and the home draws nothing."""
        key = self._key = self._home_key(cv)
        self._key_f = self.ws.frame_state.frames_drawn
        if key is None or not self._held.put(self.ws, cv, (0, 0, cv.w, cv.h), key, dt):
            return False
        self._put_f = self._key_f
        return True

    def holds_home(self):
        """Whether the open menu holds the frame under it: the fullscreen
        WM, the home under it and nothing else, where the home's retained
        frame stays the one before the menu (its close stamps it)."""
        wm = self.ws.wm
        return (self.ws.sysmenu.open and getattr(wm, "pop_paint", None) is None
                and wm.overlay_sig() == 64 and self.ws.home.shown())

    def _home_key(self, cv):
        """What the frame under the card is a function of while the home
        lies under it alone: the home's retained key (the menu's keys and
        the marks it lets go among it) and the scrim's rects; None where
        the menu does not hold it."""
        if not self.holds_home():
            return None
        return (self.ws.launcher_layer._retained_key(cv), self.scrim_rects())

    def scrim(self, also=None):
        """Dim what the system menu, a card's menu or ABOUT covers: the
        content under the bars, which stay as they are (D-01). Once a full
        frame, before the modal draws; a frame that paints the popover's
        rect alone keeps it. `also`: a buffer each washed pixel is stored
        to as well (the held layer's)."""
        ws = self.ws
        m = ws.sysmenu
        a = getattr(m.comp, "SCRIM", None) if m.open else None
        for rect in self.scrim_rects():
            _ui_draw.scrim(ws.sys_canvas, ws.theme_colors, rect, None, also, a)

    def scrim_rects(self):
        """The rects `scrim` washes, on the glass: none for a bar widget's
        popover but the control center (a component with a `SCRIM` of its
        own), which dims the page under the bar down to the hint strip,
        ABOUT's content, or the system menu's bands."""
        ws = self.ws
        m = ws.sysmenu
        if m.open and m.comp is not None and not ws.about:
            if getattr(m.comp, "SCRIM", None) is None:
                return ()
            lay = ws.layout
            h = lay.ch
            strip = self.about._strip()
            if strip is not None and lay.cy < strip[1] < lay.cy + h:
                h = strip[1] - lay.cy
            return ((lay.cx, lay.cy, lay.cw, h),)
        if ws.about:
            lay = ws.layout
            return ((lay.cx, lay.cy, lay.cw, lay.ch),)
        return self._scrim_bands()

    def _scrim_bands(self):
        """The rects the menu's scrim washes: what it dims (`_under`), less
        the desk's PROJECTS window's hint strip where that window is on top
        -- the strip names the menu's keys, as the home's does -- as the
        bands above, below, left and right of it."""
        x, y, w, h = self._under()
        p = self._projects()
        strip = p[1] if p is not None else None
        if strip is None:
            return ((x, y, w, h),)
        sx0, sy0 = max(x, strip[0]), max(y, strip[1])
        sx1 = min(x + w, strip[0] + strip[2])
        sy1 = min(y + h, strip[1] + strip[3])
        if sx0 >= sx1 or sy0 >= sy1:
            return ((x, y, w, h),)
        bands = ((x, y, w, sy0 - y), (x, sy1, w, y + h - sy1),
                 (x, sy0, sx0 - x, sy1 - sy0), (sx1, sy0, x + w - sx1, sy1 - sy0))
        return tuple(b for b in bands if b[2] > 0 and b[3] > 0)

    def surface(self):
        """The glass the menu's card takes, (x, y, w, h): what the scrim
        dims (`_under`), or for a card's menu hung from the desk's PROJECTS
        window, that window's content less its hint strip."""
        if self.ws.sysmenu.widget == "card" and self._card_proj:
            p = self._projects()
            if p is not None:
                (x, y, w, h), strip, _hero = p
                if strip is not None and y < strip[1] < y + h:
                    h = strip[1] - y
                return (x, y, w, h)
        return self._under()

    def _projects_focused(self):
        """Whether the desk's PROJECTS window holds the input focus."""
        wm = self.ws.wm
        return getattr(wm, "mode", None) == "desktop" \
            and getattr(wm, "input_holder", lambda: None)() == "projects"

    def _projects(self):
        """The desk's PROJECTS window where it is the top one on the glass:
        (its content rect, its hint strip's rect -- None where the strip
        has no height --, its hero's rect -- None where it lays out none),
        each on the glass; else None. Its grid lays out in the window's own
        layout, so the rects are read under it."""
        ws = self.ws
        wm = ws.wm
        order = getattr(wm, "z_order", None)
        if getattr(wm, "mode", None) != "desktop" or not order or order[-1] != "projects":
            return None
        win = wm.windows.get("projects")
        if win is None or win.minimized or win.ctx is None:
            return None
        grid = ws.projects_grid
        cx, cy, cw, ch = win.content_rect()
        grid.set_layout(win.ctx.layout)
        try:
            foot, hero = grid.foot(), grid.hero_rect()
        finally:
            grid.set_layout(ws.layout)
        strip = None
        if foot is not None and foot[5][3] > 0:
            sx, sy, sw, sh = foot[5]
            strip = (cx + sx, cy + sy, sw, sh)
        if hero is not None:
            hero = (cx + hero[0], cy + hero[1], hero[2], hero[3])
        return ((cx, cy, cw, ch), strip, hero)

    def _under(self):
        """What the menu's scrim dims, (x, y, w, h): the content under the
        bars, less the home's hint strip when the home is under it -- the
        strip names the menu's keys, so it stays uncovered and unwashed, as
        the bars do (D-01)."""
        ws = self.ws
        lay = ws.layout
        x, y, w, h = lay.cx, lay.cy, lay.cw, lay.ch
        if ws.home.shown():
            foot = ws.launcher_layer.grid.foot()
            if foot is not None:
                top = foot[5][1]
                if y < top < y + h:
                    h = top - y
        return (x, y, w, h)

    def looked(self):
        """The menu's rows show as sysmenu_ui's card: the menu is open on
        rows, not a component."""
        m = self.ws.sysmenu
        return m.open and m.comp is None

    def _look_w(self, desk):
        """The card's width (sysmenu_ui's popover's w=), what a point's
        anchor spans: the look's; on a desk, whose card does not grow with
        the font scale, wider where a row's or a caption's words need it
        beside the icon and the card's pads (ROW_PADS at the font scale).
        Kept while the menu holds the same rows."""
        fs = self.ws.layout.fs
        items = self.ws.sysmenu.items
        k = self._w_kept
        if k[0] is not items or k[1] != fs or k[2] != desk:
            most = 0
            for it in items:
                if it[0] in ("item", "header") and it[4]:
                    most = max(most, _ui_draw.print_width(it[4], fs))
            k[0], k[1], k[2] = items, fs, desk
            k[3] = max(220, most + self.ROW_PADS * fs) if desk else 150 * fs
        return k[3]

    # The room a desk menu row takes beside its words, at font scale 1: its icon, the
    # gap after it and the card's pads at each end.
    ROW_PADS = 68

    def look_card(self):
        """The menu's card, (x, y, w, h), as the engine lays it out: what
        the windowed desk snapshots and paints alone, known before the card
        first draws (rows the page has not drawn are laid out under an empty
        clip, nothing drawn: the two passes a popover's first frame takes)."""
        ws = self.ws
        if ws.sysmenu.items is not self._items:
            cv = ws.sys_canvas
            asked = ws.frame_requested    # the frame it owes is its first draw's
            cv.clip(0, 0, 0, 0)
            try:
                for _ in range(2):
                    self._draw_look()
            finally:
                cv.clip()
                ws.frame_requested = asked
        box = self._host.box("System")
        return tuple(box) if box is not None else self.surface()

    def panel_rect(self):
        """The rect the open popover paints: the Popup's, or the menu's card
        with its shadow's reach."""
        m = self.ws.sysmenu
        if not self.looked():
            return m.panel_rect()
        x, y, w, h = self.look_card()
        dp = _ui_draw.depth()
        fs = self.ws.layout.fs
        r = (dp[8] + abs(dp[9]) + abs(dp[10]) + 2) * fs
        cv = self.ws.sys_canvas
        x0, y0 = max(0, x - r), max(0, y - r)
        x1, y1 = min(cv.w, x + w + r), min(cv.h, y + h + r)
        return (x0, y0, x1 - x0, y1 - y0)

    def _menu_cell(self):
        """The system button's cell on the system canvas, the card's anchor,
        its left at least the popover's gap from the glass's edge (4 pixels
        at the font scale, 8 on the desk), as far as it hangs below the bar.
        A card's menu (`open_card`) starts at its point instead, a line as
        wide as the card and centred on it, kept on the glass, and slides
        to fit whole where the content has the room (the engine's popover); from the
        desk's PROJECTS window, from its hero's cover, a rect it never
        covers."""
        ws = self.ws
        if ws.sysmenu.widget == "card":
            if self._card_proj:
                p = self._projects()
                if p is not None and p[2] is not None:
                    return p[2]
            x, y = self._card_at
            cv = ws.sys_canvas
            w = min(self._look_w(_desk_class()), cv.w)
            return (max(0, min(x - w // 2, cv.w - w)), y, w, 0)
        bars = ws.layout.bars
        got = _shell_layout.cell_of(bars, "menu")
        if got is None:
            return (0, 0, 0, 0)
        i, (bx, by, bw, bh) = got
        rx, ry = bars[i][1][0], bars[i][1][1]
        x = rx + bx
        edge = 4 * ws.layout.fs * _lb.unit()
        if x < edge:
            bw, x = bw - (edge - x), edge
        return (x, ry + by, bw, bh)

    def _draw_look(self):
        """The rows as sysmenu_ui's card hung from the system button (or a
        card's point): its focused row the Popup's (its keys stay the
        Popup's, so a key's action runs in the input phase), put ahead of
        the frame where it moved."""
        ws = self.ws
        m = ws.sysmenu
        cv = ws.sys_canvas
        if self._page is None:
            import uitree_app
            import sysmenu_ui
            self._page = uitree_app.hosted_page(sysmenu_ui.page, self._host, self, env=self)
            self._page.bare = True      # the scrim is its ground
            self._page.band = False     # the home's strip names its keys
        desk = _desk_class()
        rect = self.surface()
        self._painting = True
        try:
            took = (m.sel, self._menu_cell())
            if m.items is not self._items:
                self._items, self._took = m.items, took
                self._host.reset()
                self._page.open(hook="put")
            elif took != self._took:
                self._took = took
                import sysmenu_ui
                self._page.run(sysmenu_ui.put, action="put")
                sysmenu_ui.ui.commit(self._page)
            else:
                took = None
            if took is not None and m._is_selectable(m.sel):
                self._host.focus(m.items[m.sel][4])   # ahead of the frame: its begin shows it
            self._host.begin(cv, ws.theme_colors, rect, desk)
            self._page.paint(0.0, cv, ws.theme_colors, rect, desk)
        finally:
            self._painting = False
        if self._host.due():
            ws.request_frame()

    def put(self, s):
        """The rows as the page shows them (sysmenu_ui's `put` hook): the
        first group's -- a danger row a rule sets apart in a menu of its
        own --, then the next group's."""
        m = self.ws.sysmenu
        s.at = "%d %d %d %d" % self._took[1]
        s.w = self._look_w(_desk_class())
        caps, rows, ruled = [], [], False
        for it in m.items:
            if it[0] == "header":
                caps.append(it[4])
            elif it[0] == "sep":
                ruled = bool(rows)        # inside the first group: its danger rows set apart
            elif it[0] == "item":
                grp = ("more" if len(caps) > 1 else "apart" if ruled
                       else "danger" if it[3] == _DANGER_ICON else "first")
                rows.append({"id": it[4], "icon": it[3], "grp": grp})
        s.cap = caps[0] if caps else ""
        s.more = caps[1] if len(caps) > 1 else ""
        s.apart = any(r["grp"] == "apart" for r in rows)
        s.rows = rows
        if m._is_selectable(m.sel):
            s.sel = m.items[m.sel][4]

    def all(self):
        """The page's damage: the card draws again -- as a change the WM
        paints, or from inside its own draw as the next frame that draw
        owes."""
        if self._painting:
            self.ws.request_frame()
        else:
            self.ws.popover_touch()

    def pointer(self):
        """The console's pointer, where the page's host reads whether it is
        held."""
        return self.ws.pointer

    @property
    def host(self):
        """The page's host: where the last frame placed each row (`box`)."""
        return self._host

    def point(self, px, py, click):
        """The pointer on the open menu: a press outside the card closes it;
        any other sample is the page's, whose rows a drag scrolls and a tap
        chooses (a row's runs at the frame's tail)."""
        if not click:
            if self._page is not None:
                self._page.point(px, py, False)
        elif _in_box(px, py, self.look_card()):
            self._page.point(px, py, click)
        else:
            self.ws.sysmenu.close()
            self.ws.popover_touch()

    def chosen(self, text):
        """A row the page's tap chose."""
        self._tap = text
        self.ws.defer(self._take, toast=False)

    def _take(self):
        text, self._tap = self._tap, None
        m = self.ws.sysmenu
        if not self.looked():
            return
        for i, it in enumerate(m.items):
            if it[0] == "item" and it[4] == text:
                m.sel = i
                m.activate()
                self.ws.popover_touch()
                return


class AboutCard:
    """The system menu's About: about_ui's card (`about_ui.card_page`) over
    the washed content. Esc, B or a press outside closes it."""

    def __init__(self, ws):
        self.ws = ws
        self.host = _ui_draw.AppHost()
        self.page = None

    def open(self):
        import uitree_app
        import about_ui
        self.host.reset()
        self.page = uitree_app.hosted_page(about_ui.card_page, self.host, self, env=self)
        self.page.bare = True         # the washed content is its ground
        self.page.open(hook="card_opened")

    def words(self):
        """(version, board, updates) as the card says them."""
        ws = self.ws
        u = ws.updater
        v = _set.version_words(u, ws.toggles.ota_channel() if u is not None else None)
        b = _set.board_name()
        upd = ""
        if u is not None:
            upd = _set.update_words(u, getattr(ws.update_ui, "offered", None))
        return ("Version " + v if v else "", b or "", upd)

    def updates(self):
        self.close()
        self.ws.open_settings()
        self.ws.settings_layer.show_row("ota_channel")

    def licences(self):
        self.close()
        self.ws.open_settings()
        self.ws.settings_layer.open_page("licences")

    def all(self):
        """The page's damage: the frame draws again."""
        self.ws.mark_dirty()

    def keys(self, i):
        if self.page is not None:
            self.page.keys(i)

    def point(self, px, py, click):
        if self.page is not None:
            self.page.point(px, py, click)

    def draw(self):
        ws = self.ws
        if self.page is None:
            self.open()
        lay = ws.layout
        cv = ws.sys_canvas
        desk = _desk_class()
        rect = (lay.cx, lay.cy, lay.cw, lay.ch)
        ws.icon_spec()
        self.host.begin(cv, ws.theme_colors, rect, desk)
        self.page.paint(0.0, cv, ws.theme_colors, rect, desk)
        if self.host.due():
            ws.request_frame()

    def _strip(self):
        """The home's hint strip under the card, (x, y, w, h), or None (an
        arrangement with no foot strip)."""
        ws = self.ws
        if not ws.home.shown() or _desk_class():
            return None
        foot = getattr(ws.launcher_layer.grid, "foot", None)
        foot = foot() if foot is not None else None
        if foot is None or foot[5][3] <= 0:
            return None
        return foot[5]

    def close(self):
        ws = self.ws
        ws.about = False
        page, self.page = self.page, None
        if page is not None:
            page.forget()
        ws.mark_dirty()


