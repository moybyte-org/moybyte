"""The lobby's file (native/moy_play/moy_match.h, THE LOBBY'S FILE): a cart the
host runs opened with a file -- a ROM its module plays
(runtime/system/cart_modules.py) -- hosts its lobby for that file, and the
match starts on that file on both consoles, or not at all.

The host names it (`LobbyFile.host`): its item among the person's files
(`Roms/gbc/ucity.gbc`), its size and its SHA-256. The guest looks for its
own copy of those bytes (`LobbyFile.tend`): the same item, else a file of the
same size in the same folder, each hashed whole; the one that matches is what
its launch opens (`LobbyFile.launch_path`). A guest that has none says so in
the lobby, and its host beams the file to it alone
(`link_beam.Beam.lobby_send`, `lobby_receive`) once its person says yes (a
no leaves the lobby): it lands in its folder (`land_item`), beside a
different file of that name, and is hashed whole again before the guest
says it holds it. Its START names the file by its hash's first bytes, and a
guest without those bytes does not launch, so the match ends rather than
playing two games.

The lobby says the number of the module that plays the file too
(`cart_modules`, `match`): a guest whose own module for that file states
another, or only one of the two states any, leaves the lobby with the
reason, before it looks for the file or is sent it.

A disc's sheet (`.cue`) is its tracks too (`parts`): the lobby names the
sheet, and its size and hash are those of the sheet and every track file it
names beside it, in its order, so two consoles never start on different
tracks under one sheet. A guest without them is sent the sheet and then
each track it lacks, one beam a file, asked once; each track lands under
the name the sheet gives it, and a guest holding a different file of a
track's name cannot take the disc.

Only a file in a folder a cart's grant reads (moy_store_base.FOLDER_GRANTS:
Roms), at most one folder down (`Roms/<system>/<name>`), is a lobby's file,
so a host cannot name, or land, a guest's file anywhere else.
"""

from binascii import unhexlify

from moy_store_base import FOLDER_GRANTS, files_root, store_path

try:
    import os
except ImportError:  # pragma: no cover
    os = None

HASH = 32                   # moy_match.h's MOY_MATCH_FILE_HASH: a SHA-256
START_HASH = 8              # ...and MOY_MATCH_START_HASH, its prefix START carries
ITEM_MAX = 160              # ...its MOY_MATCH_FILE, in bytes
RETRY_MS = 3000             # a beam that ended without the file is tried again after this
CUE_MAX = 16384             # a disc's sheet, at most
NAME_MAX = 96               # ...and a track's name in it


def _since(now, then):
    return (now - then) & 0x3FFFFFFF if then is not None else 1 << 30


def _op(ws, fn):
    store = getattr(getattr(ws, "carts", None), "store", None)
    try:
        return store.call(fn) if store is not None else fn()
    except OSError:
        return None


def ok_item(item):
    """True where `item` names a file in a granted folder, at most one folder
    down (`Roms/<system>/<name>`): no empty, hidden, `.` or `..` part, short
    enough for the ROSTER."""
    if not isinstance(item, str) or not item or len(item.encode()) > ITEM_MAX:
        return False
    import intents
    parts = item.split("/")
    return (len(parts) in (2, 3) and parts[0] in [f for _p, f in FOLDER_GRANTS]
            and intents.split(item) is not None)


def land_item(item):
    """Where a received lobby's file `item` lands: its granted folder and
    system folder, its name made safe (link_beam.safe_name); None for an
    item `ok_item` refuses."""
    if not ok_item(item):
        return None
    from link_beam import safe_name
    parts = item.split("/")
    folder = "/".join([parts[0]] + [safe_name(p) for p in parts[1:-1]])
    return folder + "/" + safe_name(parts[-1])


def item_of(root, path):
    """`path`'s item among the files under `root` (files_root), or None."""
    path = str(path or "")
    if not path.startswith(root + "/"):
        return None
    item = path[len(root) + 1:]
    return item if ok_item(item) else None


def cue_files(text):
    """The file names a disc's sheet names, in its order, each once: None
    where one is no plain name beside the sheet."""
    out = []
    for line in text.split("\n"):
        line = line.strip()
        if line[:5].upper() != "FILE ":
            continue
        rest = line[5:].strip()
        if rest[:1] == '"':
            k = rest.find('"', 1)
            name = rest[1:k] if k > 0 else ""
        else:
            k = rest.rfind(" ")
            name = rest[:k].strip() if k > 0 else rest
        if not name or name[:1] == "." or "/" in name or "\\" in name or len(name) > NAME_MAX:
            return None
        if name not in out:
            out.append(name)
    return out


def parts(path):
    """The files the lobby's file at `path` is: itself, and after a disc's
    sheet the tracks it names beside it. None for a sheet that cannot be
    read, names none, or names a file anywhere else."""
    if path[-4:].lower() != ".cue":
        return [path]
    try:
        with open(path, "rb") as f:
            text = f.read(CUE_MAX + 1)
    except OSError:
        return None
    names = cue_files(str(text, "utf-8", "replace")) if len(text) <= CUE_MAX else None
    if not names:
        return None
    folder = path[:path.rfind("/") + 1]
    return [path] + [folder + n for n in names]


def digest(path):
    """The SHA-256 of the lobby's file at `path`: the file's own, or for a
    disc's sheet that of its parts' hashes in their order. None where one
    cannot be read."""
    import moy_play
    ps = parts(path)
    if not ps:
        return None
    try:
        ds = [unhexlify(moy_play.sha(p)) for p in ps]
    except (OSError, ValueError):
        return None
    if len(ds) == 1:
        return ds[0]
    import hashlib
    return hashlib.sha256(b"".join(ds)).digest()


def _stat(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return None


def _size(path):
    """The bytes of the lobby's file at `path`, its parts together."""
    ps = parts(path)
    if not ps:
        return None
    sizes = [_stat(p) for p in ps]
    return None if None in sizes else sum(sizes)


def find(root, item, size, want):
    """The path of a file under `root` whose SHA-256 is `want`: the item
    itself, else a file of `size` bytes in its folder; None."""
    path = store_path(root, item)
    if _size(path) == size and digest(path) == want:
        return path
    k = path.rfind("/")
    folder = path[:k]
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for name in names:
        p = folder + "/" + name
        if p != path and name[:1] != "." and _size(p) == size and digest(p) == want:
            return p
    return None


class LobbyFile:
    """One link's lobby's file: the host's to name and send, the guest's to
    find or take and launch."""

    def __init__(self, link):
        self.link = link
        self._clear()

    def _clear(self):
        self.path = None            # this console's copy of the file
        self.hash = None            # ...its bytes' hash, as the lobby names them
        self.checked = None         # GUEST: (item, size, hash) last looked for
        self.beam_at = None         # the tick a beam for it last ended, or None
        self.beaming = False        # ...a beam for it is under way
        self.parts = None           # HOST: the files it is (a disc's sheet, then its tracks)
        self.at = 0                 # ...the one its next beam sends
        self.sheet = None           # GUEST: a disc's sheet as it landed, its tracks to come

    def host(self, ws, cart):
        """The host's lobby named for `cart`'s file (`opened`), where it was
        opened with one in a granted folder; else for none."""
        self._clear()
        m = self.link._m
        path = (cart or {}).get("opened")
        root = files_root(ws.carts_root) if getattr(ws, "carts_root", None) else None
        item = item_of(root, path) if root and path else None
        size = _op(ws, lambda: _size(path)) if item else None
        h = _op(ws, lambda: digest(path)) if size else None
        if h is None:
            m.lobby_file(None, 0, None, 0)
            return False
        self.path, self.hash = path, h
        self.parts = _op(ws, lambda: parts(path))
        m.lobby_file(item, size, h, (cart or {}).get("match") or 0)
        return True

    def launch_path(self, h):
        """The path a LAUNCH naming the file hash `h` opens: None for a launch
        that names none (all zeros), False where this console holds no copy
        of those bytes."""
        if not h or not any(h):
            return None
        held = self.path is not None and self.hash[:START_HASH] == bytes(h)[:START_HASH]
        return self.path if held else False

    def tend(self, ws, lob):
        """One frame's look at the lobby `lob` (players.Lobby, or None)."""
        if lob is None or lob.closed:
            if self.checked is not None or self.beaming:
                self._clear()
            return
        beam = self.link.beamer()
        if self.beaming and beam.role() is None and beam.landed is None:
            self.beaming = False
            self.beam_at = self.link._ticks_ms()
        if lob.role == 1:
            self._host(ws, lob, beam)
        elif lob.role == 2:
            self._guest(ws, lob, beam)

    def _host(self, ws, lob, beam):
        if (not lob.has_guest or not lob.file_want or self.path is None or self.beaming
                or beam.role() is not None
                or _since(self.link._ticks_ms(), self.beam_at) < RETRY_MS):
            return
        ps = self.parts or [self.path]
        self.beaming = beam.lobby_send(ws, ps[self.at % len(ps)], lob.guest_mac)
        if self.beaming:
            self.at += 1                # a disc: the next beam sends the part after
        else:
            self.beam_at = self.link._ticks_ms()

    @staticmethod
    def _module(ws, title, item):
        """The number of this console's module that plays the lobby's file
        `item`: 0 where its cart states none, or has none for it."""
        import cart_modules
        import intents
        from players import cart_titled
        run = cart_modules.run_of(cart_titled(ws, title)[1], intents.mime_of(item), item)
        return (run or {}).get("match") or 0

    def _leave(self, ws, why=""):
        """The guest leaves the lobby, its screen saying `why`."""
        ps = getattr(ws, "play_sheet", None)
        if ps is not None and ps.open:
            ps.cancel(why)
        else:
            self.link.lobby_leave(ws)

    def _guest(self, ws, lob, beam):
        m = self.link._m
        want = (lob.file, lob.file_size, bytes(lob.file_hash))
        if not lob.file:
            self.checked = want
            return
        if want != self.checked:
            # A file named (or named again): this console's copy looked for.
            self.checked = want
            self.path, self.hash, self.sheet = None, None, None
            title = m.cart
            if self._module(ws, title, lob.file) != lob.file_module:
                self.link.lobby_leave(ws, module=True)
                self._leave(ws, "Both consoles need the same version of %s" % title)
                return
            root = files_root(ws.carts_root) if getattr(ws, "carts_root", None) else None
            got = None
            if root is not None and ok_item(lob.file):
                got = _op(ws, lambda: find(root, lob.file, lob.file_size, want[2]))
            if got:
                self.path, self.hash = got, want[2]
            m.lobby_has(bool(got))
            return
        into = land_item(lob.file)
        if self.path is not None or self.beaming or beam.role() is not None or into is None \
                or _since(self.link._ticks_ms(), self.beam_at) < RETRY_MS:
            return
        # A disc whose sheet landed: the tracks it names that this console
        # lacks, each under its own name beside the sheet. With none left to
        # take and the hash still another, this console holds a different
        # file of a track's name, and takes no more.
        names = None
        if self.sheet is not None:
            names = _op(ws, lambda: [p[p.rfind("/") + 1:] for p in (parts(self.sheet) or ())[1:]
                                     if _stat(p) is None])
            if not names:
                return
            into = self.sheet[len(files_root(ws.carts_root)) + 1:]

        def landed(item):
            self.beaming = False
            self.beam_at = self.link._ticks_ms()
            if item is False:               # its person said no: the lobby left
                self._leave(ws)
                return
            if item is None:
                return
            root = files_root(ws.carts_root)
            path = self.sheet or store_path(root, item)
            if _op(ws, lambda: digest(path)) == want[2]:
                self.path, self.hash = path, want[2]
                m.lobby_has(True)
            elif path[-4:].lower() == ".cue":
                self.sheet = path
        self.beaming = beam.lobby_receive(ws, lob.host_mac, into, landed, names)
        if not self.beaming:
            self.beam_at = self.link._ticks_ms()
