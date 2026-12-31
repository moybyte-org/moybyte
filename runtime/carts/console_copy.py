"""The browser console's own copy on a board whose console is online
(board.toml's `[web] console`): "Works offline" (owner, 2026-11-26), off by
default.

On, the board installs the add-on its image fits through the release's
signed index (web_addon.AddonStep), serves its own pack, which the loader
prefers to a mirror (`GET /sync`'s `local`), and brings the matching one with
an update; off, the step takes every add-on folder back and the loader is
online again. The choice is a file of the store's system folder, so it
outlives an update. `/official` carries it (web_addon.OfficialCarts'
`offline`): the page's Settings row is firmware/web_runner/offline_link.py.
A Zero's is device/zero_offline.py, a console's `OwnCopy` in
device/console_webhost.py, whose own Settings has the row too."""

import os

ADDON_FILES = 16 * 1024         # an add-on's folder beside its pack


def _mb(n):
    return "%.1f MB" % (n / 1e6)


def word(st):
    """The Works offline row's word for where the choice stands, `st` a
    ConsoleCopy's `state()` (over /official on a page), None unread."""
    if st is None:
        return "..."
    if st.get("busy"):
        prog = st.get("progress")
        if st.get("on") and prog and prog[1]:
            return "Installing %d%%" % (100 * prog[0] // prog[1])
        return "Installing" if st.get("on") else "Removing"
    if st.get("on") and st.get("installed"):
        return "Remove"
    if st.get("on"):
        return "Not installed" if st.get("error") else "Installing"
    need = st.get("needs")
    return "%s (%s)" % ("Keep" if st.get("installed") else "Install",
                        _mb(need) if need else "?")


def why(st):
    """The line over the row, or "": what an install would leave free, so
    its owner knows before the press, or why the last one failed."""
    if st and st.get("on") and not (st.get("installed") or st.get("busy")) and st.get("error"):
        return str(st["error"])
    left = st.get("leaves") if st else None
    if left is None:
        return ""
    return "The console's copy leaves %s for carts and saves." % (
        "%d.%d GB" % (left >> 30, ((left * 10) >> 30) % 10) if left >= 1 << 30     # as Storage says it
        else _mb(left) if left >= 1000000 else "%d KB" % (left // 1000))


class ConsoleCopy:
    """The choice and where it stands, over the add-on step `addon` and the
    store at `root`. A board says its store's free bytes (`free`), what it
    keeps of them (`reserve`) and how a store op runs (`op`)."""

    def __init__(self, addon, root, file, reserve=0, op=None):
        self.addon = addon
        self.root = root
        self.file = file
        self.reserve = reserve
        self.op = op if op is not None else (lambda fn: fn())

    def chosen(self):
        """Whether this board's owner asked for the console's own copy."""
        try:
            self.op(lambda: os.stat(self.file))
            return True
        except OSError:
            return False

    def _needs(self):
        try:
            import moy_web
            return int(moy_web.stamp().split()[1]) + ADDON_FILES
        except (ImportError, AttributeError, ValueError, IndexError):
            return None

    def state(self):
        """{"on", "installed", "needs", "free", "leaves", "busy", "progress",
        "error"}: the choice, whether the board serves its own copy, the bytes
        the copy takes and the store has free, what an install would leave of
        them (None where there is none to make, or no room), and its install
        while it runs."""
        try:
            import web_addon
            installed = web_addon.page_state() == web_addon.STATE_READY
        except ImportError:
            installed = False
        a = self.addon
        on, need, free = self.chosen(), self._needs(), self.free()
        leaves = None
        if not (on or installed or need is None or free is None) and free - self.reserve >= need:
            leaves = free - need
        return {"on": on, "installed": installed, "needs": need,
                "free": free, "leaves": leaves, "busy": a.busy(),
                "progress": a.progress, "error": a.error}

    def choose(self, on):
        """The owner's choice: (ok, message)."""
        a = self.addon
        if on:
            need, free = self._needs(), self.free()
            if need is None:
                return False, "This image names no browser console."
            if free is not None and free - self.reserve < need:
                return False, "It needs %s and this board has %s free." % (
                    _mb(need), _mb(max(0, free - self.reserve)))

            def keep():
                with open(self.file, "w") as f:
                    f.write("1\n")
            self.op(keep)
            a.drop(keep=True)
            return True, "Installing the browser console on this board."
        try:
            self.op(lambda: os.remove(self.file))
        except OSError:
            pass
        a.drop(keep=False)
        return True, "The browser console is online again."

    def later(self):
        """"Not now" to the question about a copy nobody chose: (ok, message).
        A console with a screen asks it; a board that never does has nothing
        to put off."""
        return False, "This board asks nothing about its copy."
