"""An app's own look: `set_theme("looks/window.json", "dark")` names a
theme.json in the app's own folder (docs/app_api_v1.md §5), and the console
wears it while the app shows. It is never the person's theme: nothing of it is
kept, and the theme they chose comes back when the app is left, stops or gives
"" for a look.

The console draws by one theme at a time, so on a desk every window in sight
wears it while the app is in front."""

import re

from chrome import forget_themes
import ui_draw as _ui_draw

# Whom an app's look dresses: False, the app itself; True, the whole console
# from then on, whatever it opens, until the shell's own home shows.
EVERYWHERE = False

BYTES = 16384                   # style.json's theme.bytes
_FILE = re.compile(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*\.json$")


def is_file(name):
    """Whether `set_theme`'s name is a look of the app's own, "" for none."""
    return name == "" or name.endswith(".json")


class WornLook:

    def __init__(self, look):
        self.look = look
        self.asked = None       # (pid, name, bytes, variant)
        self.on = None          # what of it the console wears now
        self.own = None         # the person's (theme, variant) meanwhile
        self.busy = False       # putting it on: `Appearance.set_theme` is this module's

    def ask(self, pid, cart, file, variant):
        """App `pid` running `cart` asks for `file` of its folder, "" for its
        look's end: worn from the next frame. False where there is no such
        look, and what was worn stays."""
        if file == "":
            if self.asked is not None and self.asked[0] == pid:
                self.asked = None
            return True
        src = self._read(cart, file)
        if src is None:
            return False
        rc, _notes, name = _ui_draw.theme_resolve(src)[:3]
        if rc != 0:
            print("Moybyte: the look", file, "is refused:", rc)
            return False
        self.asked = (pid, name, src, "light" if variant == "light" else "dark")
        return True

    def _read(self, cart, file):
        ws, path = self.look.ws, (cart or {}).get("path")
        store = getattr(ws, "store", None)
        if not path or store is None or not store.ready() or not _FILE.match(file):
            return None

        def read():
            with open(path + "/" + file, "rb") as f:
                n = f.seek(0, 2)
                f.seek(0)
                return f.read(n) if n <= BYTES else None

        try:
            return store.call(read)
        except OSError:
            return None

    def shows(self):
        """Whether what was asked for is worn now."""
        a, ws = self.asked, self.look.ws
        if a is None:
            return False
        if EVERYWHERE and not ws.home.shown():
            return True
        return ws.wm.top_is_player() and ws.run.player.pid == a[0]

    def tick(self):
        """Once a frame, before anything is drawn."""
        want = self.asked if self.shows() else None
        if want is self.on:
            return
        look, was = self.look, self.on
        if was is None:
            self.own = (look.theme_name, look.theme_variant)
        self.on = want
        self.busy = True
        try:
            if want is None:
                look.slot_lent(False)
                look.set_theme(self.own[0], persist=False, variant=self.own[1])
                return
            if was is None or was[2] != want[2]:
                if _ui_draw.theme_install(want[2])[0] != 0:
                    self.asked = self.on = None
                    return
                look.slot_lent(True)
                forget_themes()
            look.set_theme(want[1], persist=False, variant=want[3])
        finally:
            self.busy = False

    def held(self, name, variant):
        """`Appearance.set_theme` while a look is worn: the theme the person
        chose, kept for when it is taken off. None where the call is this
        module's or lays the look worn out again."""
        if self.on is None or self.busy or (name == self.on[1] and variant is None):
            return None
        self.own = (self.own[0] if name == self.on[1] else name, variant or self.own[1])
        return self.own
