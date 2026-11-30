# Map (grep -n a name to jump there):
#   cart_players          manifest `moybyte.players` (default 2 for multiplayer games, else 1)
#   needs_sheet           whether launching `cart` asks the Players sheet first
#   same_screen_sources   the two connected button sources for SAME SCREEN, or None + reason
#   apply_same_screen     assign player 0 to the chooser and player 1 to the other source
#   clear_same_screen     return every source assigned for a run back to player 0
#   PlaySheet             the Players sheet overlay hosted over the dimmed screen
"""The Players sheet before a two-player cart starts (#350 Phase A,
docs/netplay_lobby_2026-12.md §1.1, §2, §5).

A two-player cart opens on this sheet instead of its first frame, from the
shelf, a card's PLAY and Editor PLAY alike. Nothing of the cart starts until a
live row is chosen; backing out returns to where it was launched.

  1 PLAYER                    always live; runs with players() == 1, no radio
  2 PLAYERS · NEARBY CONSOLE  absent without `multiplayer` perm; grey when the
                              link cannot come up; else arms radio & matches
  2 PLAYERS · SAME SCREEN     live when a second button source is connected;
                              the source that chose it is player 1 and the
                              other is player 2, for that run only
"""

import layout_base as _lb
import ui_draw as _ui_draw

SOLO = "solo"
NEARBY = "nearby"
SAME = "same"

_POINTER_KINDS = ("touch", "mouse", "pointer")


def cart_players(cart):
    """The most players `cart` plays (`moybyte.players`, docs/netplay_lobby_2026-12.md §2).

    Absent: 2 for a game cart declaring `multiplayer`, else 1. An explicit
    positive int (including `players: 1` on a cart that uses `multiplayer` for
    `dev_open("net")` ports alone) always wins."""
    if not isinstance(cart, dict):
        return 1
    p = cart.get("players")
    if type(p) is int and p >= 1:
        return p
    perms = cart.get("permissions") or ()
    ctype = cart.get("type") or "game"
    if "multiplayer" in perms and ctype == "game":
        return 2
    return 1


def needs_sheet(cart):
    """True when launching `cart` interactively should show the Players sheet."""
    return cart_players(cart) >= 2


def _has_multiplayer(cart):
    return isinstance(cart, dict) and "multiplayer" in (cart.get("permissions") or ())


def _ble_connected(ble):
    """True when `ble` is a live, connected Bluetooth keyboard."""
    if ble is None:
        return False
    st = getattr(ble, "state", "ready")
    return st == "ready"


def _primary_source(ws):
    """The primary built-in controller/keyboard source name on `ws`."""
    kb = getattr(ws, "keyboard", None)
    for attr in ("src", "source"):
        s = getattr(kb, attr, None)
        if s is not None:
            return getattr(s, "name", None) or "kbd"
    kinds = getattr(ws, "input_kinds", None) or {}
    for name, kind in kinds.items():
        if kind not in _POINTER_KINDS and name != "ble":
            return name
    return "kbd"


def same_screen_sources(ws):
    """Describe SAME SCREEN availability on `ws`: `(live, reason, pair)`.

    `pair` is `(primary_src_name, second_obj_or_name)` when live, else None:
    - On a board with a built-in keyboard/gamepad + a second BLE keyboard
      (`ws.toggles.second_keyboard()`), live iff that BLE keyboard is connected.
    - On a console/page whose `input_kinds` lists two non-pointer sources
      (e.g. a keyboard and a gamepad, or two gamepads), live with those two.
    - Otherwise grey, naming why."""
    toggles = getattr(ws, "toggles", None)
    ble = toggles.second_keyboard() if toggles is not None else None
    if ble is not None:
        if _ble_connected(ble):
            return True, "", (_primary_source(ws), ble)
        return False, "Connect a 2nd controller", None
    kinds = getattr(ws, "input_kinds", None) or {}
    btn_srcs = [name for name, kind in kinds.items()
                if kind not in _POINTER_KINDS and name != "dev"]
    if len(btn_srcs) >= 2:
        return True, "", (btn_srcs[0], btn_srcs[1])
    if getattr(ws, "ble_keyboard", None) is getattr(ws, "keyboard", None) and getattr(ws, "keyboard", None) is not None:
        return False, "Needs two controllers", None
    return False, "Connect a 2nd controller", None


def apply_same_screen(ws, chooser=None):
    """Assign player 0 to the source that chose SAME SCREEN (`chooser`) and
    player 1 to the other connected button source, for this run only (§5).

    Returns True if two distinct player sources were armed, else False."""
    clear_same_screen(ws)
    live, _why, pair = same_screen_sources(ws)
    if not live or pair is None:
        return False
    a, b = pair
    inp = getattr(ws, "input", None)
    if inp is None:
        return False
    if not isinstance(b, str):
        # Built-in primary source `a` + BLE keyboard object `b`.
        b_name = getattr(getattr(b, "src", None), "name", "ble")
        chooser_is_b = (chooser == b_name)
        src_a = inp.source(a)
        if chooser_is_b:
            b.set_player(0)
            src_a.player = 1
        else:
            src_a.player = 0
            b.set_player(1)
        ws.same_screen_armed = (a, b)
        return True
    # Two named InputTable sources (e.g. keyboard + gamepad on browser/host).
    src_a = inp.source(a)
    src_b = inp.source(b)
    if chooser == b:
        src_b.player = 0
        src_a.player = 1
    else:
        src_a.player = 0
        src_b.player = 1
    ws.same_screen_armed = (a, b)
    return True


def clear_same_screen(ws):
    """Return every source assigned by `apply_same_screen` back to player 0."""
    armed = getattr(ws, "same_screen_armed", None)
    if not armed:
        return
    ws.same_screen_armed = None
    a, b = armed
    inp = getattr(ws, "input", None)
    if inp is not None and isinstance(a, str):
        try:
            inp.source(a).player = 0
        except Exception:  # noqa: BLE001
            pass
    if isinstance(b, str):
        if inp is not None:
            try:
                inp.source(b).player = 0
            except Exception:  # noqa: BLE001
                pass
    elif b is not None:
        try:
            b.set_player(0)
        except Exception:  # noqa: BLE001
            pass


def nearby_info(ws, cart):
    """`(shown, live, reason)` for the NEARBY CONSOLE row."""
    if not _has_multiplayer(cart):
        return False, False, ""
    link = getattr(ws, "link", None)
    if link is None:
        return True, False, "No radio on this console"
    if getattr(link, "_beaming", False):
        return True, False, "Transfer in progress"
    avail = getattr(link, "available", None)
    if callable(avail) and not avail():
        return True, False, "Radio unavailable"
    return True, True, ""


def _desk_class():
    return _lb.metric_class() == _lb.DESK


def _in_box(px, py, box):
    return box[0] <= px < box[0] + box[2] and box[1] <= py < box[1] + box[3]


def _rssi_bars(rssi):
    """Map an ESP-NOW RSSI dBm reading to 1..4 bars, or -1 (no glyph) when
    the link does not report signal strength (absence, never 0)."""
    if rssi is None:
        return -1
    if rssi >= -55:
        return 4
    if rssi >= -67:
        return 3
    if rssi >= -78:
        return 2
    return 1


def _row(rid, label, value="", sub="", icon="", tone="", live=True, signal=-1):
    return {
        "id": rid, "label": label, "value": value, "sub": sub,
        "has_sub": bool(sub), "icon": icon, "tone": tone, "live": live,
        "signal": signal,
    }


def _row_view(rows):
    return [{k: r[k] for k in ("id", "label", "value", "sub", "has_sub", "icon", "tone", "signal")}
            for r in rows]


class PlaySheet:
    """The fullscreen OS Multiplayer Lobby (`ws.play_sheet`), hosted using
    `uitree_app.hosted_page` over the full 320x240 handheld glass or desktop
    content area."""

    def __init__(self, ws):
        self.ws = ws
        self.open = False
        self.card = "multiplayer"   # "multiplayer" | "host" | "guest" | "end" | "players"
        self.cart = None
        self.title = ""
        self.sub = ""
        self.note = ""
        self.rows_head = ""
        self.same_live = False
        self.same_sub = ""
        self.p1_label = ""
        self.p1_val = ""
        self.p2_label = ""
        self.p2_val = ""
        self.p2_icon = "wifi"
        self.rows = []
        self.sel = ""
        self._then = None       # fn(plan, chooser) called at frame tail on pick (ask())
        self._chooser = None
        self._from_game = False # True when opened from inside a running game (moybyte.lobby / Pause)
        self._peers = {}        # "join:<hex>" -> Peer snapshot
        self._snap = None       # last rendered snapshot tuple (for redraw-on-change)
        self._host = _ui_draw.AppHost()
        self._page = None
        self._last = {}         # cart_key -> last chosen row id
        self._fresh = False

    def _key(self, cart):
        if not isinstance(cart, dict):
            return ""
        return cart.get("id") or cart.get("path") or cart.get("title") or ""

    def needs_sheet(self, cart):
        return needs_sheet(cart)

    def apply_same_screen(self, chooser=None):
        return apply_same_screen(self.ws, chooser)

    def clear_same_screen(self):
        return clear_same_screen(self.ws)

    def _cart_meta(self):
        c = self.cart if isinstance(self.cart, dict) else {}
        return (str(c.get("title") or self.title or "Game"),
                str(c.get("id") or ""),
                int(c.get("version") or 0),
                c.get("fps"))

    def build_rows(self, cart):
        """The Players sheet's rows for `cart`, with live/grey state."""
        ws = self.ws
        rows = [_row(SOLO, "1 Player", icon="run", live=True)]
        nb_shown, nb_live, nb_why = nearby_info(ws, cart)
        if nb_shown:
            rows.append(_row(
                NEARBY, "2 Players · Nearby console",
                sub="" if nb_live else nb_why,
                icon="wifi", tone="" if nb_live else "dim", live=nb_live,
            ))
        ss_live, ss_why, _pair = same_screen_sources(ws)
        rows.append(_row(
            SAME, "2 Players · Same screen",
            sub="" if ss_live else ss_why,
            icon="game", tone="" if ss_live else "dim", live=ss_live,
        ))
        return rows

    def _ensure_page(self):
        if self._page is None:
            import uitree_app
            import play_sheet_ui
            self._page = uitree_app.hosted_page(play_sheet_ui.page, self._host, self, env=self)
            self._page.bare = False

    def _show(self, card, title, sub, rows, sel=None, note="", rows_head=""):
        ws = self.ws
        self.card = card
        self.title = title
        self.sub = sub
        self.note = note
        self.rows_head = rows_head
        self.rows = rows
        ids = [r["id"] for r in rows]
        if sel in ids:
            self.sel = sel
        else:
            live = [r["id"] for r in rows if r["live"]]
            self.sel = live[0] if live else (ids[0] if ids else "")
        self._snap = self._snapshot()
        self._fresh = True
        was_open = self.open
        self.open = True
        self._ensure_page()
        if not was_open:
            ws.input.spend_key()
            self._host.reset()
            self._page.open(hook="put")
        else:
            import play_sheet_ui
            self._page.run(play_sheet_ui.put, action="put")
            play_sheet_ui.ui.commit(self._page)
        ws.mark_dirty()
        ws.request_frame()

    def _snapshot(self):
        return (self.card, self.title, self.sub, self.note, self.rows_head,
                self.same_live, self.same_sub,
                self.p1_label, self.p1_val, self.p2_label, self.p2_val, self.p2_icon,
                tuple((r["id"], r["label"], r["value"], r["sub"], r["tone"], r["signal"], r["live"])
                      for r in self.rows))

    def ask(self, cart, then):
        """Open the Players screen for `cart`. `then(plan, chooser)` runs at the
        frame's tail when a live row is chosen; backing out calls nothing."""
        self.cart = cart
        self._from_game = False
        title = str((cart or {}).get("title") or "Game")
        rows = self.build_rows(cart)
        remembered = self._last.get(self._key(cart))
        live_ids = [r["id"] for r in rows if r["live"]]
        sel = remembered if remembered in live_ids else SOLO
        self._then = then
        self._chooser = None
        self._show("players", title, "Players", rows, sel=sel, rows_head="Players")
        return True

    def open_lobby(self, cart=None):
        """Open the fullscreen OS Multiplayer Lobby from inside a running game
        (`moybyte.lobby()` or `PauseMenu -> Multiplayer`)."""
        ws = self.ws
        target = cart if cart is not None else getattr(ws, "cart", None)
        if target is None or self.open:
            return False
        self.cart = target
        self._then = None
        self._chooser = None
        self._from_game = True
        self._clear_notice(ws)
        if getattr(ws, "pause", None) is not None and ws.pause.open:
            ws.pause._shut()
        ws.run.player.pace.pause()
        self._enter_multiplayer()
        return True

    def _build_multiplayer(self, note=""):
        ws = self.ws
        link = getattr(ws, "link", None)
        title, cid, ver, _fps = self._cart_meta()
        ss_live, ss_why, _pair = same_screen_sources(ws)
        self.same_live = ss_live
        self.same_sub = "" if ss_live else ss_why
        nb_shown, nb_live, nb_why = nearby_info(ws, self.cart)
        rows = []
        self._peers = {}
        if nb_shown:
            link_err = getattr(link, "error", None) if link is not None else None
            if not nb_live:
                rows.append(_row("nb_off", nb_why or "No radio on this console",
                                 icon="wifi_off", tone="dim", live=False))
            elif link_err and not getattr(link, "active", False):
                rows.append(_row("nb_off", "Radio couldn't start",
                                 sub="Low memory — close other tasks" if str(link_err) == "257" else str(link_err),
                                 icon="warn", tone="dim", live=False))
            else:
                rows.append(_row("host", "Host a game", icon="plus", live=True))
                sessions = link.sessions_for(cid, title) if link is not None and hasattr(link, "sessions_for") else []
                for p in sessions:
                    rid = "join:" + p.mac.hex()
                    self._peers[rid] = p
                    name = p.name or p.board or "Console"
                    sig = _rssi_bars(p.rssi)
                    if p.proto == 3:
                        rows.append(_row(rid, name, value="needs an update",
                                         icon="warn", tone="dim", live=False, signal=sig))
                    elif p.want and p.have >= p.want:
                        rows.append(_row(rid, name, value="%d/%d full" % (p.have, p.want),
                                         icon="wifi", tone="dim", live=False, signal=sig))
                    else:
                        vnote = ("Version %d" % p.cart_version) if (ver and p.cart_version and p.cart_version != ver) else ""
                        val = "%d/%d" % (p.have or 1, p.want or 2)
                        rows.append(_row(rid, name, value=val, sub=vnote,
                                         icon="wifi", live=True, signal=sig))
                if not sessions:
                    rows.append(_row("scan", "Looking for games nearby…", icon="search",
                                     tone="dim", live=False))
        return title, "Multiplayer", note, rows, ("Nearby consoles" if rows else "")

    def _enter_multiplayer(self, note=""):
        ws = self.ws
        link = getattr(ws, "link", None)
        title, _cid, _ver, fps = self._cart_meta()
        nb_shown, nb_live, _why = nearby_info(ws, self.cart)
        if nb_shown and nb_live and link is not None:
            ws.spine.wifi_hold("link")
            if hasattr(link, "looking"):
                link.looking(title, fps=fps)
            else:
                link.start()
                link.announce(title, 1, fps=fps)
        t, sub, nt, rows, head = self._build_multiplayer(note)
        self._show("multiplayer", t, sub, rows, sel="host" if (nb_shown and nb_live) else "",
                   note=nt, rows_head=head)

    def _enter_nearby(self, note=""):
        self._enter_multiplayer(note=note)

    def _build_host(self, note=""):
        link = getattr(self.ws, "link", None)
        title, _cid, _ver, _fps = self._cart_meta()
        lob = link.lobby_info() if link is not None and hasattr(link, "lobby_info") else None
        me = (getattr(link, "name", "") or getattr(link, "board", "") or "You") if link is not None else "You"
        has_g = bool(lob and lob.has_guest)
        g_ready = bool(lob and lob.guest_ready)
        g_name = (lob.guest_name or "Guest") if lob else ""
        nt = note or (lob.note if lob and lob.note else "")
        self.p1_label = "1 · " + me
        self.p1_val = "host"
        self.p2_label = "2 · " + (g_name if has_g else "waiting…")
        self.p2_val = ("ready" if g_ready else "joining…") if has_g else ""
        self.p2_icon = ("check" if g_ready else "pulse") if has_g else "wifi"
        rows = [
            _row("start", "Start game",
                 icon="run", tone="" if (has_g and g_ready) else "dim",
                 live=bool(has_g and g_ready)),
            _row("cancel", "Cancel", icon="close", live=True),
        ]
        return title, "Hosting", nt, rows, "Lobby"

    def _enter_host(self, note="", already_hosting=False):
        ws = self.ws
        link = getattr(ws, "link", None)
        title, cid, ver, fps = self._cart_meta()
        if link is not None and not already_hosting:
            ws.spine.wifi_hold("link")
            link.lobby_host(ws, title, cart_id=cid, version=ver, size=0, fps=fps)
        t, sub, nt, rows, head = self._build_host(note)
        self._show("host", t, sub, rows, sel="start" if rows[0]["live"] else "cancel",
                   note=nt, rows_head=head)

    def _build_guest(self, note=""):
        link = getattr(self.ws, "link", None)
        title, _cid, _ver, _fps = self._cart_meta()
        lob = link.lobby_info() if link is not None and hasattr(link, "lobby_info") else None
        me = (getattr(link, "name", "") or getattr(link, "board", "") or "You") if link is not None else "You"
        host_name = (lob.host_name or "Host") if lob else "Host"
        joined = bool(lob and lob.joined)
        nt = note or (lob.note if lob and lob.note else ("Waiting for %s to start…" % host_name))
        self.p1_label = "1 · " + host_name
        self.p1_val = "host"
        self.p2_label = "2 · " + me
        self.p2_val = "ready" if joined else "joining…"
        self.p2_icon = "check" if joined else "pulse"
        rows = [_row("leave", "Leave", icon="close", live=True)]
        return title, "Lobby", nt, rows, "Lobby"

    def _enter_guest(self, peer=None, note=""):
        ws = self.ws
        link = getattr(ws, "link", None)
        title, cid, ver, fps = self._cart_meta()
        if link is not None and peer is not None:
            ws.spine.wifi_hold("link")
            link.lobby_join(peer.mac, peer.lobby_id, peer.cart or title,
                            cart_id=peer.cart_id or cid,
                            version=peer.cart_version or ver,
                            host_ch=peer.ch, fps=fps)
        t, sub, nt, rows, head = self._build_guest(note)
        self._show("guest", t, sub, rows, sel="leave", note=nt, rows_head=head)

    def _clear_notice(self, ws):
        if getattr(ws, "notice_up", None) is not None:
            ws.notice_up = None

    def reopen_lobby(self, ws, title="", why=""):
        """Return to the host or guest lobby screen (BACK TO LOBBY or
        unanswered START)."""
        self._clear_notice(ws)
        if getattr(ws, "pause", None) is not None and ws.pause.open:
            ws.pause._shut()
        ws.run.player.pace.pause()
        self._from_game = True
        if self.cart is None and getattr(ws, "cart", None) is not None:
            self.cart = ws.cart
        if title:
            self.title = title
        link = getattr(ws, "link", None)
        lob = link.lobby_info() if link is not None and hasattr(link, "lobby_info") else None
        if lob is not None and lob.role == 1:
            self._enter_host(note=why, already_hosting=True)
        elif lob is not None and lob.role == 2 and not lob.closed:
            self._enter_guest(peer=None, note=why)
        else:
            self._enter_multiplayer(note=why)

    def open_end(self, ws, title="", why=""):
        """Open the fullscreen Match Ended screen when the partner left (BYE)
        or went silent (GIVE_UP)."""
        self._clear_notice(ws)
        if getattr(ws, "pause", None) is not None and ws.pause.open:
            ws.pause._shut()
        ws.run.player.pace.pause()
        self._from_game = True
        if self.cart is None and getattr(ws, "cart", None) is not None:
            self.cart = ws.cart
        t = title or self._cart_meta()[0]
        rows = [
            _row("solo", "Play solo", icon="run", live=True),
            _row("lobby", "Back to lobby", icon="wifi", live=True),
            _row("quit", "Quit", icon="close", live=True),
        ]
        self._show("end", t, "Match ended", rows, sel="solo",
                   note=why or "Match ended", rows_head="What next")

    def tick(self):
        """Refresh Multiplayer / Host / Guest pages when controllers, peers, or
        lobby state change."""
        if not self.open or self.card not in ("multiplayer", "host", "guest"):
            return
        ws = self.ws
        link = getattr(ws, "link", None)
        if self.card == "guest":
            if link is None:
                return
            lob = link.lobby_info() if hasattr(link, "lobby_info") else None
            if lob is None or lob.closed:
                why = lob.note if lob and lob.note else "Lobby closed"
                link.lobby_leave(ws)
                self._enter_multiplayer(note=why)
                return
            t, sub, nt, rows, head = self._build_guest()
        elif self.card == "host":
            if link is None:
                return
            t, sub, nt, rows, head = self._build_host()
        else:
            t, sub, nt, rows, head = self._build_multiplayer(self.note)
        self.title, self.sub, self.note, self.rows, self.rows_head = t, sub, nt, rows, head
        snap = self._snapshot()
        if snap != self._snap:
            self._snap = snap
            cur = self._page.s._v["sel"] if self._page is not None else self.sel
            ids = [r["id"] for r in rows]
            if self.card == "host" and rows[0]["live"] and cur == "cancel":
                self.sel = "start"
            elif cur in ids:
                self.sel = cur
            else:
                live = [r["id"] for r in rows if r["live"]]
                self.sel = live[0] if live else (ids[0] if ids else "")
            self._fresh = True
            import play_sheet_ui
            self._page.run(play_sheet_ui.put, action="put")
            play_sheet_ui.ui.commit(self._page)
            ws.mark_dirty()
        ws.request_frame()

    def put(self, s):
        s.card = self.card
        s.title = self.title
        s.sub = self.sub
        s.note = self.note
        s.rows_head = self.rows_head
        s.same_tone = "" if self.same_live else "dim"
        s.same_sub = self.same_sub
        s.p1_label = self.p1_label
        s.p1_val = self.p1_val
        s.p2_label = self.p2_label
        s.p2_val = self.p2_val
        s.p2_icon = self.p2_icon
        if self._fresh:
            self._fresh = False
            s.rows = _row_view(self.rows)
            s.sel = self.sel

    def all(self):
        self.ws.mark_dirty()

    def close(self):
        """Close the lobby without changing radio or lobby state (e.g. a guest
        whose match just launched from START)."""
        if not self.open:
            return
        self._then = None
        was_game = self._from_game
        self._from_game = False
        self._done()
        if was_game:
            self.ws.run.player.pace.resume()

    def _done(self):
        self.open = False
        self.ws.defer(self._release, toast=False)
        self.ws.mark_dirty()
        self.ws.request_frame()

    def _release(self):
        if not self.open and self._page is not None:
            self._page.forget()

    def _drop_radio(self):
        ws = self.ws
        link = getattr(ws, "link", None)
        if link is not None:
            if hasattr(link, "lobby_leave"):
                link.lobby_leave(ws)
            link.stop(ws)
            if not getattr(link, "active", False):
                ws.spine.wifi_release("link")

    def cancel(self):
        if not self.open:
            return
        if self.card == "host":
            link = getattr(self.ws, "link", None)
            if link is not None and hasattr(link, "lobby_leave"):
                link.lobby_leave(self.ws)
            self._enter_multiplayer()
            return
        if self.card == "guest":
            link = getattr(self.ws, "link", None)
            if link is not None and hasattr(link, "lobby_leave"):
                link.lobby_leave(self.ws)
            self._enter_multiplayer()
            return
        if self.card == "multiplayer":
            self._drop_radio()
            if self._then is not None and self.cart is not None:
                rows = self.build_rows(self.cart)
                self._show("players", self._cart_meta()[0], "Players", rows,
                           sel=NEARBY, rows_head="Players")
                return
            was_game = self._from_game
            self._from_game = False
            self.cart = None
            self._done()
            if was_game:
                self.ws.run.player.pace.resume()
            return
        if self.card == "end":
            self.chosen("quit")
            return
        self._then = None
        self.cart = None
        self._from_game = False
        self._done()

    def chosen(self, row_id):
        """Handle activation of a row across all fullscreen Multiplayer pages."""
        ws = self.ws
        if self.card == "multiplayer" and row_id == SAME:
            if not self.same_live:
                return
            chooser = getattr(ws, "last_input_src", None)
            then, self._then = self._then, None
            was_game = self._from_game
            self._from_game = False
            self._drop_radio()
            self._done()
            if was_game:
                ws.run.player.pace.resume()
            if then is not None:
                ws.defer(lambda: then(SAME, chooser), toast=False)
            else:
                ws.defer(lambda: (ws.reset_canvas_state(),
                                  ws.start(plan=SAME, chooser=chooser)), toast=False)
            return
        row = next((r for r in self.rows if r["id"] == row_id), None)
        if row is None or not row["live"]:
            return
        if self.card == "players":
            self.sel = row_id
            self._last[self._key(self.cart)] = row_id
            self._chooser = getattr(ws, "last_input_src", None)
            if row_id == NEARBY:
                self._enter_multiplayer()
                return
            then, self._then = self._then, None
            chooser = self._chooser
            self.cart = None
            self._done()
            if then is not None:
                ws.defer(lambda: then(row_id, chooser), toast=False)
            return
        if self.card == "multiplayer":
            if row_id == "host":
                self._enter_host()
                return
            peer = self._peers.get(row_id)
            if peer is not None:
                self._enter_guest(peer)
            return
        if self.card == "host":
            if row_id == "cancel":
                self.cancel()
                return
            if row_id == "start":
                link = getattr(ws, "link", None)
                if link is None or not link.lobby_start(ws):
                    return
                then, self._then = self._then, None
                chooser = self._chooser
                was_game = self._from_game
                self._from_game = False
                cart = self.cart
                self._done()
                if was_game:
                    ws.run.player.pace.resume()
                if then is not None:
                    ws.defer(lambda: then(NEARBY, chooser), toast=False)
                elif was_game or ws.cart is not None:
                    ws.defer(lambda: (ws.reset_canvas_state(), ws.start(plan=NEARBY)), toast=False)
                elif cart is not None:
                    ws.defer(lambda: ws.open(cart, plan=NEARBY), toast=False)
                else:
                    ws.defer(lambda: ws.start(plan=NEARBY), toast=False)
            return
        if self.card == "guest":
            if row_id == "leave":
                self.cancel()
            return
        if self.card == "end":
            was_game = self._from_game
            if row_id == "solo":
                self._from_game = False
                self._drop_radio()
                self._done()
                if was_game:
                    ws.run.player.pace.resume()
                ws.defer(lambda: (ws.reset_canvas_state(), ws.start(plan=SOLO)), toast=False)
            elif row_id == "lobby":
                link = getattr(ws, "link", None)
                lob = link.lobby_info() if link is not None and hasattr(link, "lobby_info") else None
                if lob is not None and lob.role == 1:
                    self._enter_host(already_hosting=True)
                else:
                    if link is not None and hasattr(link, "lobby_leave"):
                        link.lobby_leave(ws)
                    self._enter_multiplayer()
            elif row_id == "quit":
                self._from_game = False
                self._drop_radio()
                self._done()
                if was_game:
                    ws.run.player.pace.resume()
                ws.defer(lambda: (ws.reset_canvas_state(), ws.spine.exit_to_caller()), toast=False)

    def handle_input(self, i):
        if (i.pressed("b") or i.pressed("stop") or i.pressed("home")
                or getattr(i, "typed", 0) == 27):
            self.cancel()
            return
        self._page.keys(i)

    def handle_pointer(self, px, py, click):
        self._page.point(px, py, click)

    def surface(self):
        ws = self.ws
        if not _desk_class():
            cv = ws.sys_canvas
            return (0, 0, cv.w, cv.h)
        lay = ws.layout
        return (lay.cx, lay.cy, lay.cw, lay.ch)

    def draw(self):
        if not self.open:
            return
        ws = self.ws
        cv = ws.sys_canvas
        ws.icon_spec()
        rect, desk = self.surface(), _desk_class()
        self._host.begin(cv, ws.theme_colors, rect, desk)
        self._page.paint(0.0, cv, ws.theme_colors, rect, desk)
        self._host.end()
        if self.open and self._host.due():
            ws.request_frame()
