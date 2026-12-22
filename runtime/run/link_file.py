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

Only a file in a folder a cart's grant reads (moy_store_base.FOLDER_GRANTS:
Roms), at most one folder down (`Roms/<system>/<name>`), is a lobby's file,
so a host cannot name, or land, a guest's file anywhere else.
"""

from binascii import unhexlify

from moy_store_base import FOLDER_GRANTS, files_root

try:
    import os
except ImportError:  # pragma: no cover
    os = None

HASH = 32                   # moy_match.h's MOY_MATCH_FILE_HASH: a SHA-256
START_HASH = 8              # ...and MOY_MATCH_START_HASH, its prefix START carries
ITEM_MAX = 64               # ...its MOY_MATCH_FILE
RETRY_MS = 3000             # a beam that ended without the file is tried again after this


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
    if not isinstance(item, str) or not item or len(item) > ITEM_MAX:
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


def digest(path):
    """The file's SHA-256, None where it cannot be read."""
    import moy_play
    try:
        return unhexlify(moy_play.sha(path))
    except (OSError, ValueError):
        return None


def _size(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return None


def find(root, item, size, want):
    """The path of a file under `root` whose SHA-256 is `want`: the item
    itself, else a file of `size` bytes in its folder; None."""
    path = root + "/" + item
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
            m.lobby_file(None, 0, None)
            return False
        self.path, self.hash = path, h
        m.lobby_file(item, size, h)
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
        self.beaming = beam.lobby_send(ws, self.path, lob.guest_mac)
        if not self.beaming:
            self.beam_at = self.link._ticks_ms()

    def _guest(self, ws, lob, beam):
        m = self.link._m
        want = (lob.file, lob.file_size, bytes(lob.file_hash))
        if not lob.file:
            self.checked = want
            return
        if want != self.checked:
            # A file named (or named again): this console's copy looked for.
            self.checked = want
            self.path, self.hash = None, None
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

        def landed(item):
            self.beaming = False
            self.beam_at = self.link._ticks_ms()
            if item is False:               # its person said no: the lobby left
                ps = getattr(ws, "play_sheet", None)
                if ps is not None and ps.open:
                    ps.cancel()
                else:
                    self.link.lobby_leave(ws)
                return
            if item is None:
                return
            root = files_root(ws.carts_root)
            path = root + "/" + item
            if _op(ws, lambda: digest(path)) == want[2]:
                self.path, self.hash = path, want[2]
                m.lobby_has(True)
        self.beaming = beam.lobby_receive(ws, lob.host_mac, into, landed)
        if not self.beaming:
            self.beam_at = self.link._ticks_ms()
