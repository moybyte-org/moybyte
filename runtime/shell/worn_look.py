"""An app's own look: `set_theme("looks/window.json", "dark")` names a
theme.json in the app's own folder (docs/app_api_v1.md §5), and the console
wears it while the app shows, and over what is opened from there: Moy Home's
Paint, its Files and its pause card stand in Home's look. It is never the
person's theme: nothing of it is kept, and the theme they chose comes back
with the desk or the home, or when the app gives "" for a look.

A look named as one of the console's built-in themes is that theme: the
console's own copy is worn, whatever the file holds.

The Appearance page is the one exception. What it shows and sets is the
person's own theme, so it stands in it.

The console draws by one theme at a time, so on a desk every window in sight
wears it while the app is in front."""

import re

from chrome import forget_themes
import ui_draw as _ui_draw

BYTES = 16384                   # style.json's theme.bytes
_FILE = re.compile(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*\.json$")
_TAKEN = 5                      # moy_theme.h's MOY_THEME_TAKEN: a built-in theme's name


def is_file(name):
    """Whether `set_theme`'s name is a look of the app's own, "" for none."""
    return name == "" or name.endswith(".json")


class WornLook:

    def __init__(self, look):
        self.look = look
        self.asked = None       # (pid, name, bytes or None for a built-in theme, variant)
        self.on = None          # what of it the console wears now
        self.over = False       # it goes on over what was opened from the app
        self.own = None         # the person's (theme, variant) meanwhile
        self.wall = None        # ...and the wallpaper in force under it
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
        if rc == _TAKEN:
            src = None
        elif rc != 0:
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
        """Whether what was asked for is worn now: the app shows, or what
        shows was opened from it."""
        a, ws = self.asked, self.look.ws
        if a is None:
            return False
        front = ws.wm.front_kind()
        self.over = (front == "desktop" and ws.run.player.pid == a[0]
                     or self.over and ws.wm.shows_from(a[0]))
        return self.over and front != "appearance" and not (front == "menu" and ws.text.editing_theme)

    def tick(self):
        """Once a frame, before anything is drawn."""
        want = self.asked if self.shows() else None
        if want is not self.on:
            self._put_on(want)

    def off(self):
        """The person's own theme back at once, for a change to it; the next
        `tick` puts the look on again. Whether one was worn."""
        was = self.on is not None
        if was:
            self._put_on(None)
        return was

    def _put_on(self, want):
        look, was = self.look, self.on
        if was is None:
            self.own = (look.theme_name, look.theme_variant)
            self.wall = look.wallpaper_id
        self.on = want
        self.busy = True
        try:
            if want is None:
                look.slot_lent(False)
                look.set_theme(self.own[0], persist=False, variant=self.own[1])
                return
            if want[2] is not None and (was is None or was[2] != want[2]):
                rc = _ui_draw.theme_install(want[2])[0]
                if rc != 0:
                    self.asked = self.on = None
                    look._refuse(want[1], rc)
                    if was is not None:         # the look before it comes off too
                        look.slot_lent(False)
                        look.set_theme(self.own[0], persist=False, variant=self.own[1])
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
