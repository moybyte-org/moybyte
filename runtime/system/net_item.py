"""The console's own status item for the services that reach it over the
network (docs/theme_and_shell_2026-11.md §1.5): SSH and the browser console.

The item is in the bar, the same on every tier, while either serves; its
icon is lit (the accent, status_items.ON) while someone is with the console
-- a browser's page (the webhost's `browsing`) or an SSH connection
(`ssh_service.in_session`) -- and dim (PAUSED) while it waits. Its panel
lists each service that serves, its address and its state, a Turn off for
each (`console_services.turn`) and a row that opens Settings, Running in
the background.

`NET.frame()` runs on every console frame (`Workstation.frame`): it folds
what the services say into one small int and does nothing more while that
stands, so a quiet frame allocates nothing (tests/test_frame_alloc.py). A
moved stamp shows, lights, dims or removes the item and describes its panel
again (`Item.changed`), which moves the items' gen the bar and an open menu
read.

THE REMOTE MARK: while a computer is signed in over SSH, and LINGER_MS after,
`devices.REMOTE` is up, and a screen with no bar (a game full screen, a
full-screen window) shows the item's icon in its corner (`wm.overlay_sig`,
`Notices._draw_remote`), so nobody wonders why the console moves by itself.
A sign-in is also where the key it used is noted (`ssh_computers.note_use`).
"""

import status_items as _status
import ssh_computers as _pcs
import ssh_service as _ssh
from devices import REMOTE as _REMOTE
from ticks import _ticks_ms, _ticks_add, _ticks_diff

TITLE = "Remote access"
ICON = "terminal"
ORDER = 100                     # after the apps' items
CONNECTED, WAITING = "Connected", "Waiting"
WEB_ROW, SSH_ROW, SERVICES = "web", "ssh", "services"

LIT_STATE, WAITING_STATE = _status.ON, _status.PAUSED
WEB, WEB_PAGE, SSH, SSH_SESSION, SSH_SIGNED = 1, 2, 4, 8, 16
LINGER_MS = 5000                # a tool's sessions are a second each: one mark for a row of them
_WIFI = 32                      # the Wi-Fi glyph's state, by which an address moves


class NetItem:
    """The item over the console `ws`'s two network services."""

    def __init__(self):
        self.ws = None
        self.item = None
        self.seen = 0
        self.until = 0          # the remote mark's end

    def attach(self, ws):
        """Console `ws`'s services read from its next frame (None: none)."""
        if self.item is not None and self.item.pid:
            self.item.remove()
        self.ws = ws
        self.item = None
        self.seen = 0
        _REMOTE[0] = 0

    def stamp(self):
        """What the item shows as one small int: allocates nothing."""
        ws = self.ws
        st = 0
        wh = ws.webhost
        if wh is not None and getattr(wh, "serving", False):
            st = WEB | (WEB_PAGE if getattr(wh, "browsing", False) else 0)
        if _ssh.serving():
            st |= SSH
            if _ssh.in_session():
                st |= SSH_SESSION | (SSH_SIGNED if _ssh.signed_in() else 0)
        return st | (ws.wifi_state() * _WIFI if st else 0)

    def frame(self):
        if self.ws is None:
            return
        st = self.stamp()
        if st != self.seen:
            was, self.seen = self.seen, st
            self._show(st)
            if st & SSH_SIGNED and not was & SSH_SIGNED:
                _pcs.note_use(self.ws)
                self._mark(1)
            elif was & SSH_SIGNED and not st & SSH_SIGNED:
                self.until = _ticks_add(_ticks_ms(), LINGER_MS)
        if _REMOTE[0] and not st & SSH_SIGNED and _ticks_diff(self.until, _ticks_ms()) <= 0:
            self._mark(0)

    def _mark(self, on):
        if _REMOTE[0] != on:
            _REMOTE[0] = on
            self.ws.mark_dirty()

    def _show(self, st):
        it = self.item
        if not st & (WEB | SSH):
            if it is not None:
                self.item = None
                it.remove()
            return
        if it is None or not it.pid:
            it = _status.ITEMS.add(_status.SHELL, ICON, self, ORDER)
            if it is None:
                return              # the bar holds CAP items already
            it.app = TITLE
            self.item = it
        it.show(LIT_STATE if st & (WEB_PAGE | SSH_SESSION) else WAITING_STATE)
        it.changed()

    # -- the item's section: rows (status_items' description) --------------

    def panel(self):
        st = self.seen
        out = []
        if st & WEB:
            out.append("text Browser console\t%s" % (CONNECTED if st & WEB_PAGE else WAITING))
            out.append("text %s" % (self._web_address(),))
            out.append("button %s Turn off" % (WEB_ROW,))
        if st & SSH:
            out.append("text SSH\t%s" % (CONNECTED if st & SSH_SESSION else WAITING))
            out.append("text %s" % (self._ssh_address(),))
            out.append("button %s Turn off" % (SSH_ROW,))
        out.append("button %s Running in the background" % (SERVICES,))
        return "\n".join(out)

    def _web_address(self):
        wh = self.ws.webhost
        url = ""
        try:
            url = wh.url() or ""
        except Exception:  # noqa: BLE001 -- an address is not worth a crash
            url = ""
        url = url.replace("http://", "").rstrip("/")
        return url if ":" in url else url + ":%d" % (getattr(wh, "port", 80),)

    def _ssh_address(self):
        name = _ssh.announced()
        if not name:
            w = getattr(self.ws, "wifi", None)
            name = (w.status()[2] if w is not None else None) or _ssh.hostname(self.ws) + ".local"
        else:
            name += ".local"
        return "%s:%d" % (name, _ssh.PORT)

    def press(self, rid, _v):
        ws = self.ws
        if rid == SERVICES:
            ws.close_popover()
            ws.open_settings()
            ws.settings_layer.open_page("services")
            return
        import console_services as _svc
        if rid == WEB_ROW:
            _svc.turn(ws, _svc.WEB, False)
        elif rid == SSH_ROW:
            _svc.turn(ws, _svc.SSH, False)
        self.frame()


NET = NetItem()
