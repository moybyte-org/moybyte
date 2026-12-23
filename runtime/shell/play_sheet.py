# Map (grep -n a name to jump there):
#   controllers           the connected button controllers, one source each, in seat order
#   same_screen_sources   the two controllers SAME SCREEN seats, or None + reason
#   apply_same_screen     seat player 0 on the chooser and player 1 on another controller
#   clear_same_screen     return every source assigned for a run back to player 0
#   PlaySheet             the Multiplayer screen over the paused run (`moybyte.lobby()`)
"""The Multiplayer screen (#350, docs/netplay_lobby_2026-12.md §1): a
two-player cart's own menu opens it over its paused run (`moybyte.lobby()`),
and it offers what the console can do for a second player.

  Same screen        live when two controllers are connected; the one
                     that chose it is player 1 and another player 2, for
                     that run only
  Host a game        absent without the cart's `multiplayer` permission;
  games nearby       grey when the link cannot come up; else the lobby
"""

import layout_base as _lb
import ui_draw as _ui_draw
from moy_store_base import needs_touch as _needs_touch
from players import PROTO_OLD as _PROTO_OLD

SOLO = "solo"
NEARBY = "nearby"
SAME = "same"

_POINTER_KINDS = ("touch", "mouse", "pointer")


def _has_multiplayer(cart):
    return isinstance(cart, dict) and "multiplayer" in (cart.get("permissions") or ())


def _ble_connected(ble):
    """True when `ble` is a live, connected Bluetooth keyboard."""
    if ble is None:
        return False
    st = getattr(ble, "state", "ready")
    return st == "ready"


def _ble_central(ws):
    """The BLE central behind the "ble" source (its keyboard), or None."""
    for b in (getattr(ws, "ble_keyboard", None), getattr(ws, "keyboard", None)):
        if b is not None and getattr(b, "set_player", None) is not None:
            return b
    return None


def controllers(ws):
    """The button controllers connected to `ws`, one input source name each,
    in seat order: the board's own keyboard, then its declared inputs
    (`ws.input_kinds`) less the pointers, every pad that joined (a USB or
    Bluetooth pad, the browser's gamepad), and the Bluetooth keyboard while
    it is connected. Every pad is a controller of its own; the other
    sources of one kind are one device (the T-Deck's keyboard and its
    trackball)."""
    kinds = getattr(ws, "input_kinds", None) or {}
    ble = _ble_central(ws)
    out = []
    seen = set()
    kb = getattr(ws, "keyboard", None)
    if kb is not None and kb is not ble:
        name = getattr(getattr(kb, "src", None), "name", None)
        if name:
            out.append(name)
            seen.add(kinds.get(name))
    for name, kind in kinds.items():
        if name in out or name == "dev" or kind in _POINTER_KINDS:
            continue
        if kind != "pad":
            if name == "ble" and not _ble_connected(ble):
                continue
            if kind in seen:
                continue
            seen.add(kind)
        out.append(name)
    if "ble" not in kinds and "ble" not in out and _ble_connected(ble):
        out.append(getattr(getattr(ble, "src", None), "name", None) or "ble")
    return out


def same_screen_sources(ws):
    """Describe SAME SCREEN availability on `ws`: `(live, reason, pair)`.

    Live when two controllers are connected (`controllers`), `pair` the
    first two of them; else grey, naming why, and `pair` None."""
    seats = controllers(ws)
    if len(seats) >= 2:
        return True, "", (seats[0], seats[1])
    if seats:
        return False, "Needs two controllers: connect another", None
    return False, "Connect two controllers", None


def _seat(ws, name, slot):
    """Source `name` on player slot `slot`. The Bluetooth keyboard's goes
    through its central, which gives the slot back while it is away."""
    ble = _ble_central(ws)
    kinds = getattr(ws, "input_kinds", None) or {}
    if ble is not None and name == getattr(getattr(ble, "src", None), "name", "ble") \
            and kinds.get(name) != "pad":
        ble.set_player(slot)
    else:
        ws.input.source(name).player = slot


def apply_same_screen(ws, chooser=None):
    """Seat player 0 on the controller that chose SAME SCREEN (`chooser`) and
    player 1 on the first other one (`controllers`), for this run only (§5).

    Returns True if two distinct controllers were seated, else False."""
    clear_same_screen(ws)
    if getattr(ws, "input", None) is None:
        return False
    seats = controllers(ws)
    if len(seats) < 2:
        return False
    a = chooser if chooser in seats else seats[0]
    b = next(s for s in seats if s != a)
    _seat(ws, a, 0)
    _seat(ws, b, 1)
    ws.same_screen_armed = (a, b)
    return True


def clear_same_screen(ws):
    """Return the sources `apply_same_screen` seated to player 0, and the
    Bluetooth central to leaving its sources' slots alone."""
    armed = getattr(ws, "same_screen_armed", None)
    if not armed:
        return
    ws.same_screen_armed = None
    ble = _ble_central(ws)
    for name in armed:
        try:
            _seat(ws, name, 0)
        except Exception:  # noqa: BLE001 -- a source gone is on no slot
            pass
    if ble is not None:
        ble.set_player(-1)


# A link's bring-up error where the console's radio carries no match at all
# (ESP_ERR_NOT_SUPPORTED: a P4's C6 with no ESP-NOW, docs/netplay_v1.md §5).
_NO_ESPNOW = "262"
_CANT = "This console can't play over the radio"


def nearby_info(ws, cart):
    """`(shown, live, reason)` for the NEARBY CONSOLE row. A cart that
    needs touches (moy-spec SPEC.md 7.3) is never offered it: a linked match
    carries buttons alone (docs/netplay_v1.md)."""
    if not _has_multiplayer(cart) or _needs_touch(cart or {}):
        return False, False, ""
    link = getattr(ws, "link", None)
    if link is None:
        return True, False, "No radio on this console"
    if getattr(link, "_beaming", False):
        return True, False, "Transfer in progress"
    avail = getattr(link, "available", None)
    if callable(avail) and not avail():
        none = str(getattr(link, "error", None)) == _NO_ESPNOW
        return True, False, _CANT if none else "Radio unavailable"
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
        self.card = "multiplayer"   # "multiplayer" | "host" | "guest" | "end"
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
        self._from_game = False # True when opened from inside a running game (moybyte.lobby / Pause)
        self._of = None         # ...that game's Player
        self._peers = {}        # "join:<hex>" -> Peer snapshot
        self._snap = None       # last rendered snapshot tuple (for redraw-on-change)
        self._host = _ui_draw.AppHost()
        self._page = None
        self._fresh = False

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
        self._of = ws.run.player if self._from_game else None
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

    def open_lobby(self, cart=None):
        """Open the Multiplayer screen over the running game
        (`moybyte.lobby()`): True where it is open, False with no game (an
        app's call, a program's)."""
        ws = self.ws
        if self.open:
            return True
        target = cart if cart is not None else ws.cart
        if target is None or (target.get("type") or "game") != "game":
            return False
        self.cart = target
        self._from_game = True
        self._clear_notice(ws)
        if ws.pause.open:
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
            elif str(link_err) == _NO_ESPNOW:
                rows.append(_row("nb_off", _CANT, icon="wifi_off", tone="dim", live=False))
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
                    if p.proto == _PROTO_OLD:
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
            link.lobby_host(ws, title, cart_id=cid, version=ver, size=0, fps=fps,
                            cart=self.cart if isinstance(self.cart, dict) else None)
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
        was_game = self._from_game
        self._from_game = False
        self._done()
        if was_game:
            self.ws.run.player.pace.resume()

    def ended(self, player, left):
        """`player`'s run ended (`left`: it leaves its lobby and the radio)
        or starts again, as a match does: the screen a game opened goes with
        it."""
        if self.open and self._of is player:
            self._from_game = False
            if left:
                self._drop_radio()
            self._done()

    def go_behind(self):
        """The game that opened the screen goes behind another on the desk:
        it goes on there, the screen closed and its lobby left."""
        pl = self._of
        if self.open and pl is not None:
            self.ended(pl, True)
            pl.pace.resume()

    def _done(self):
        self._of = None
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

    def cancel(self, why=""):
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
            self._enter_multiplayer(note=why)
            return
        if self.card == "multiplayer":
            self._drop_radio()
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
            was_game = self._from_game
            self._from_game = False
            self._drop_radio()
            self._done()
            if was_game:
                ws.run.player.pace.resume()
            ws.defer(lambda: (ws.reset_canvas_state(),
                              ws.start(plan=SAME, chooser=chooser)), toast=False)
            return
        row = next((r for r in self.rows if r["id"] == row_id), None)
        if row is None or not row["live"]:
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
                was_game = self._from_game
                self._from_game = False
                cart = self.cart
                self._done()
                if was_game:
                    ws.run.player.pace.resume()
                if was_game or ws.cart is not None:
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
                ws.defer(lambda: (ws.reset_canvas_state(), ws.spine.end_run()), toast=False)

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
