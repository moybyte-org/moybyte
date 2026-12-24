"""Intents and MIME types (docs/os_2026-11/between_apps.md sections 1 and 2):
the one table of the types the console knows, and the routing of an item to
the app that opens it.

THE TABLE. `TYPES` maps a file's extension to its MIME type, our formats
under `x-moy*` names; a URL's type is `x-scheme-handler/<scheme>`; anything
else is `application/octet-stream`. `mime_of(item)` answers an item's type.

AN ITEM is a URL (`"https://..."`), a user file named by its path under
`files/` as USB, SFTP and the Files app show it (`"Documents/todo.md"`,
`"Documents/hi.py"`, `"Pictures/cat.moyimg"`, `"Pictures/Sprites/hero.moygfx"`,
`"Recordings/take_1"`), or a Grant an app was handed. `split` reads one as the
user-files layer's (kind, name) and `item_of` writes one.

THE ROUTE. An app declares the types it opens in its manifest
(`"moybyte": {"handles": ["text/markdown", "image/*"]}`; `type/*` matches
every subtype). `open_with(pid, item)` and `share(pid, data, mime)` route to
the one app that matches; where several do, to the LAST ONE CHOSEN for that
type, and where none was chosen yet, the "open with" menu asks. There is no
per-type "always": the menu changes the choice (`open_with(..., choose=True)`
opens it whatever was chosen), and the console keeps one choice a type in
`system/settings`' `open_with` row. Both answer True where the item went to
an app, the menu is up to choose one or the request waits for the frame's
end or in a notification (runtime/system/front.py), False where no app
opens it.

THE FRONT. Opening an item takes the screen, and so does the picker: each
passes runtime/system/front.py's gate (owner, 2026-11-08) for the asking
process, so one in the background without the `front` permission gets a
notification that does it when the user opens it, the route read then.

THE GRANT. The receiver gets the item as a Grant, never a permission: its
`name`, `mime`, `url` and `mode`, `read()` and, where it is "rw", `write(data)`,
until its run ends (`end(pid)`, from moybyte's ENDS). A file opened with
`open_with` is "rw"; shared data and a URL are "r".

THE PICKER. An app holding no `files:<folder>` permission reaches a user's
file one at a time: `pick(pid, mime, mode)` puts up the console's question
over the files of that type (`type/*` takes every subtype), newest first
under their folders, and the one the user picks reaches the calling
process as a Grant of `mode` ("r", or "rw" to write it back), held for its
run as an opened one is; a cancel hands it None. It answers True where the
picker is up, False where no file has the type (#231's console-drawn
picker, every tier's).

What the console supplies (`bind`): the carts that may handle an item
(`handlers()`), a cart's key (`key(cart)`, the id its grant is made under),
the delivery (`deliver(cart, grant)`: the receiving process's pid, or None
where it did not open), the menu (`ask(label, carts, then)`: `then(i)` with
the row picked, None where it was cancelled), the file store
(`read(kind, name)`, `write(kind, name, data)`, `listing(kind)`: its names,
newest first), and the picker (`ask_pick(pid, mime, items, then)` over
the items' paths, and `hand(pid, grant)`: True where the process took it)."""

TYPES = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".json": "application/json",
    ".py": "text/x-python",
    ".lua": "text/x-lua",
    ".moyimg": "image/x-moyimg",
    ".moygfx": "image/x-moygfx",
    ".moysong": "audio/x-moysong",
    ".png": "image/png",
    ".gb": "application/x-gameboy-rom",
    ".gbc": "application/x-gameboy-color-rom",
    ".nes": "application/x-nes-rom",
    ".sfc": "application/x-snes-rom",
    ".smc": "application/x-snes-rom",
    ".sms": "application/x-sms-rom",
    ".gg": "application/x-gamegear-rom",
    ".pce": "application/x-pc-engine-rom",
    ".gba": "application/x-gba-rom",
    ".gen": "application/x-genesis-rom",
    ".smd": "application/x-genesis-rom",
    # a game disc: its sheet or its image (DISCS)
    ".cue": "application/x-cue",
    ".chd": "application/x-chd",
    ".iso": "application/x-iso9660-image",
    ".pbp": "application/x-psp-eboot",
}
# A Mega Drive ROM also goes by a note's name (.md) and by any raw file's
# (.bin): in the Roms folder those are ROMs, anywhere else what TYPES says.
ROM_NAMES = {".md": "application/x-genesis-rom", ".bin": "application/x-genesis-rom"}
OCTET = "application/octet-stream"
SCHEME = "x-scheme-handler/"
KEY = "open_with"                 # system/settings' row: {mime: app key}
SHELL = 1


def _front():
    from front import FRONT
    return FRONT


def _ext(name):
    name = str(name)
    dot = name.rfind(".")
    slash = name.rfind("/")
    return name[dot:].lower() if dot > slash + 1 else ""


def _file_name(kind, name):
    return _modes().file_name(kind, name)


def _dirs():
    from moy_store_base import FILE_KIND_DIRS
    return FILE_KIND_DIRS


def _modes():
    import text_modes
    return text_modes


def item_of(kind, name):
    """The item naming the layer's `name` of `kind`: its kind's folder and its
    file's name (`("docs", "todo")` is `"Documents/todo.md"`), None for a
    kind the layer does not have."""
    d = _dirs().get(kind)
    return None if d is None else d + "/" + _file_name(kind, name)


def _granted(item):
    """A file below a folder a cart's grant reads (moy_store_base.FOLDER_GRANTS:
    Roms), in subfolders of its own as a collection keeps them a folder per
    system: (kind, its path inside the folder), else None. No segment is
    empty, hidden, `.` or `..`."""
    from moy_store_base import FOLDER_GRANTS
    top, _, rest = item.partition("/")
    if top not in [f for _p, f in FOLDER_GRANTS] or "\\" in rest:
        return None
    if any(not s or s[0] == "." for s in rest.split("/")):
        return None
    for kind, d in _dirs().items():
        if d == top:
            return kind, rest
    return None


def split(item):
    """A user file's item as the layer's (kind, name): its folder one kind's
    and its file one that kind keeps (a note's `.md` dropped, a vault file's
    whole name kept, a folder item's name as it is), or a file in subfolders
    of a granted folder (`_granted`), else None."""
    if not isinstance(item, str) or "://" in item:
        return None
    k = item.rfind("/")
    if k <= 0 or k == len(item) - 1:
        return None
    folder, f = item[:k], item[k + 1:]
    for kind, d in _dirs().items():
        if d == folder:
            break
    else:
        nested = _granted(item)
        if nested is None:
            return None
        return nested
    modes = _modes()
    if kind == "docs" and modes.is_whole_name(f):
        return kind, f
    ext = modes.file_name(kind, "")
    if not ext:
        return kind, f
    if len(f) > len(ext) and f[-len(ext):] == ext:
        return kind, f[:-len(ext)]
    return None


# The disc types, which a console's Roms folder takes with its ROMs.
DISCS = ("application/x-cue", "application/x-chd", "application/x-iso9660-image",
         "application/x-psp-eboot")


def folder_for(name):
    """The shared folder (moy_store_base.SHARED_FOLDERS) a user file named
    `name` belongs in, by its type: a ROM or a game disc in Roms, an image
    in Pictures, a sound in Music, text in Documents, anything else in
    Downloads."""
    mime = TYPES.get(_ext(name), OCTET)
    if mime.startswith("application/x-") and mime.endswith("-rom") or mime in DISCS:
        return "Roms"
    if mime.startswith("image/"):
        return "Pictures"
    if mime.startswith("audio/"):
        return "Music"
    if mime.startswith("text/") or mime == "application/json":
        return "Documents"
    return "Downloads"


def mime_of(item):
    """The MIME type of `item`: a URL's scheme handler, a Grant's own type,
    a user file's by its stored name's extension, and for a name two kinds
    of file share (ROM_NAMES) by its folder."""
    if isinstance(item, Grant):
        return item.mime
    if not isinstance(item, str) or not item:
        return OCTET
    k = item.find("://")
    if k > 0:
        return SCHEME + item[:k].lower()
    ext = _ext(item)
    if ext in ROM_NAMES and (item.startswith("Roms/") or "/Roms/" in item):
        return ROM_NAMES[ext]
    return TYPES.get(ext, OCTET)


def matches(pattern, mime):
    """True where manifest type `pattern` takes `mime`: the same type, or
    `type/*` for any of its subtypes."""
    if not isinstance(pattern, str):
        return False
    if pattern == mime:
        return True
    return pattern[-2:] == "/*" and mime[:len(pattern) - 1] == pattern[:-1]


def handles(cart, mime):
    """True where `cart`'s manifest says its app opens `mime`."""
    hs = cart.get("handles") if cart else None
    if not isinstance(hs, list):
        return False
    for p in hs:
        if matches(p, mime):
            return True
    return False


class Grant:
    """One item handed to the app that opens it, for its run."""

    def __init__(self, mime, mode="r", name=None, url=None, data=None,
                 kind=None, file=None):
        self.mime = mime
        self.mode = mode
        self.name = name
        self.url = url
        self.kind = kind          # a user file's kind and name, else None
        self.file = file
        self._data = data
        self._io = None           # the Intents whose store reads a file
        self.by = None            # the process that asked for it to be opened
        self.live = True

    def read(self):
        """The item's content (a text file's str, else bytes; a URL's None),
        None once the grant has ended or the file is gone."""
        if not self.live:
            return None
        if self.file is None:
            return self._data
        return self._io.read(self.kind, self.file) if self._io else None

    def write(self, data):
        """Write the file back: True where it was written. False for a grant
        that is not "rw", has ended, or a store that refused."""
        if not self.live or self.mode != "rw" or self.file is None or self._io is None:
            return False
        return self._io.write(self.kind, self.file, data)

    def end(self):
        self.live = False
        self._data = None


class Intents:
    """The routing, the last choices and the grants each process holds."""

    def __init__(self):
        self.handlers = None      # fn() -> carts that may handle an item
        self.key = None           # fn(cart) -> its app key
        self.deliver = None       # fn(cart, grant) -> receiving pid, or None
        self.ask = None           # fn(label, carts, then) -> bool
        self.store_read = None    # fn(kind, name) -> content, or None
        self.store_write = None   # fn(kind, name, data) -> bool
        self.prefs = None         # the console's system/settings rows
        self.listing = None       # fn(kind) -> its names, newest first
        self.ask_pick = None      # fn(pid, mime, items, then) -> bool
        self.hand = None          # fn(pid, grant or None) -> bool
        self.held = {}            # pid -> the grants its run holds
        self.asking = None        # (grant, candidates) while the menu is up
        self.picking = None       # (pid, mime, mode, items) while the picker is
        self.beam = None          # fn(item) -> bool: send it to a console nearby
        self.beam_ok = None       # fn() -> bool: whether this console can

    def bind(self, handlers, key, deliver, ask, read, write, prefs,
             listing=None, ask_pick=None, hand=None):
        self.handlers, self.key, self.deliver, self.ask = handlers, key, deliver, ask
        self.store_read, self.store_write, self.prefs = read, write, prefs
        self.listing, self.ask_pick, self.hand = listing, ask_pick, hand

    def bind_beam(self, send, ok):
        """The console's beam (runtime/run/link_beam.py), where it has a
        radio link: `send(item)` offers a cart dict or a user file's item to
        a console nearby, `ok()` says whether it can now."""
        self.beam, self.beam_ok = send, ok

    def can_send(self):
        return self.beam_ok is not None and bool(self.beam_ok())

    def send(self, pid, item):
        """`item` (a cart dict, or a user file's item) offered to a console
        nearby, as it is: the shell's verb (Files' Send), since the beam
        streams the file from the store rather than handing its bytes to an
        app the way `share` does. True where the offer went out."""
        if pid != SHELL or not self.can_send():
            return False
        return bool(self.beam(item))

    def reset(self):
        for gs in self.held.values():
            for g in gs:
                g.end()
        self.held = {}
        self.asking = None
        self.picking = None

    # -- the store a file grant reads through ----------------------------------

    def read(self, kind, name):
        return self.store_read(kind, name) if self.store_read else None

    def write(self, kind, name, data):
        return bool(self.store_write(kind, name, data)) if self.store_write else False

    # -- the choices -------------------------------------------------------------

    def last(self, mime):
        """The key of the app last chosen for `mime`, or None."""
        got = self.prefs.get(KEY, None) if self.prefs is not None else None
        return got.get(mime) if isinstance(got, dict) else None

    def _remember(self, mime, key):
        if self.prefs is None:
            return
        got = self.prefs.get(KEY, None)
        got = dict(got) if isinstance(got, dict) else {}
        if got.get(mime) != key:
            got[mime] = key
            self.prefs.set(KEY, got)

    def candidates(self, mime):
        """The carts whose apps open `mime`: the last chosen first, the rest
        by title."""
        got = [c for c in (self.handlers() if self.handlers else ()) if handles(c, mime)]
        got.sort(key=lambda c: str(c.get("title") or ""))
        last = self.last(mime)
        if last is not None:
            for i in range(len(got)):
                if self.key(got[i]) == last:
                    got.insert(0, got.pop(i))
                    break
        return got

    def route(self, mime):
        """`(candidates, pick)`: the cart the item goes to without asking
        (the one match, else the last chosen), None where the menu asks."""
        cands = self.candidates(mime)
        if len(cands) == 1:
            return cands, cands[0]
        last = self.last(mime)
        if cands and last is not None and self.key(cands[0]) == last:
            return cands, cands[0]
        return cands, None

    # -- the verbs ---------------------------------------------------------------

    def grant_for(self, item):
        """The Grant `item` names, or None where it names nothing."""
        if isinstance(item, Grant):
            if not item.live:
                return None
            g = Grant(item.mime, item.mode, item.name, item.url, item._data,
                      item.kind, item.file)
            g._io = self
            return g
        if not isinstance(item, str) or not item:
            return None
        mime = mime_of(item)
        if mime[:len(SCHEME)] == SCHEME:
            return Grant(mime, "r", item, url=item)
        kn = split(item)
        if kn is None:
            return None
        g = Grant(mime, "rw", _file_name(kn[0], kn[1]), kind=kn[0], file=kn[1])
        g._io = self
        return g

    def open_with(self, pid, item, choose=False):
        g = self.grant_for(item)
        return False if g is None else self._send(pid, g, choose)

    def share(self, pid, data, mime):
        if not isinstance(mime, str) or "/" not in mime or data is None:
            return False
        return self._send(pid, Grant(mime, "r", data=data), False)

    def _send(self, pid, g, choose):
        """`g` routed for process `pid`, through the front's gate."""
        cands, pick = self.route(g.mime)
        if not cands:
            return False
        g.by = pid
        app = None if pick is None or choose else str(pick.get("title") or "an app")
        if g.name:
            what = "Wants to open " + g.name + (" in " + app if app else "")
        else:
            what = "Wants to share with " + app if app else "Wants to share"
        return _front().take(pid, what, lambda: self._route(g, choose))

    def _route(self, g, choose):
        cands, pick = self.route(g.mime)
        if not cands:
            return False
        if pick is not None and not choose:
            return self._give(pick, g)
        if self.ask is None:
            return False
        if not self.ask(g.name or "", cands, self.chose):
            return False
        self.asking = (g, cands)     # after: a menu it replaced was answered None
        return True

    def chose(self, i):
        """The menu's answer: row `i` (None: cancelled). The choice is
        remembered for the item's type and the item goes to it."""
        asking, self.asking = self.asking, None
        if asking is None or i is None:
            return False
        g, cands = asking
        if not 0 <= i < len(cands):
            return False
        self._remember(g.mime, self.key(cands[i]))
        return self._give(cands[i], g)

    def _give(self, cart, g):
        pid = self.deliver(cart, g) if self.deliver else None
        if pid is None:
            g.end()
            return False
        if pid == SHELL:
            g.end()               # a shell door read what it opens itself
        else:
            self.held.setdefault(pid, []).append(g)
        return True

    # -- the picker --------------------------------------------------------------

    def files_of(self, mime):
        """The user files of type `mime`, as their items: each kind's in the
        layer's order, its newest first."""
        out = []
        if self.listing is None:
            return out
        for kind, d in _dirs().items():
            try:
                names = self.listing(kind) or ()
            except Exception:  # noqa: BLE001 -- an unreadable kind lists nothing
                names = ()
            for n in names:
                item = d + "/" + _file_name(kind, n)
                if matches(mime, mime_of(item)):
                    out.append(item)
        return out

    def pick(self, pid, mime, mode="r"):
        if mode not in ("r", "rw") or not isinstance(mime, str) or "/" not in mime:
            return False
        got = [self.files_of(mime)]
        if not got[0] or self.ask_pick is None:
            return False
        ok = _front().take(pid, "Wants you to pick a file",
                           lambda: self._pick(pid, mime, mode, got[0]))
        got[0] = None           # a deferred pick lists the files as it goes up
        return ok

    def _pick(self, pid, mime, mode, items=None):
        """The picker up for process `pid`, its run brought to the front
        first, where the pick reaches it."""
        if pid != SHELL:
            _front().come(pid)
        if items is None:
            items = self.files_of(mime)
        if not items or self.ask_pick is None:
            return False
        if not self.ask_pick(pid, mime, items, self.picked):
            return False
        self.picking = (pid, mime, mode, items)   # after: a picker it replaced was answered
        return True

    def picked(self, i):
        """The picker's answer: row `i` (None: cancelled). The file goes to
        the process that asked as a Grant; a cancel hands it None."""
        picking, self.picking = self.picking, None
        if picking is None:
            return False
        pid, _mime, mode, items = picking
        g = None
        if i is not None and 0 <= i < len(items):
            kn = split(items[i])
            if kn is not None:
                g = Grant(mime_of(items[i]), mode, _file_name(kn[0], kn[1]),
                          kind=kn[0], file=kn[1])
                g._io = self
        took = bool(self.hand(pid, g)) if self.hand is not None else False
        if g is None:
            return False
        if not took:
            g.end()
            return False
        self.held.setdefault(pid, []).append(g)
        return True

    def end(self, pid):
        """Process `pid` ended: the grants it was handed end with it, and a
        picker it put up hands nothing."""
        for g in self.held.pop(pid, ()):
            g.end()
        if self.picking is not None and self.picking[0] == pid:
            self.picking = (None,) + self.picking[1:]


INTENTS = Intents()
