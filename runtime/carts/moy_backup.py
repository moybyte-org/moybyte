# Map (grep -n a name to jump there):
#   members          what an archive holds, as paths under the store's folder
#   Look             the files of one, and what it leaves out
#   archive          one call writes one archive
"""The format door's export: the store as one archive, written before a
format step (moy_seed.step_store, CLAUDE.md "A store format change goes
through ONE door"). A backup of a console is a copy of its whole folder, made
off the device (#127, tools/console_backup.py); this archive guards a step,
not a lost card.

An archive is a plain zip of the store's layout, written by the store's own
packer (native/moy_store/moy_pack.h's `moy_pack_paths`, a member of any size
streamed through one chunk), all under one top folder:

  backup.json        the manifest: {"format": "moybyte-backup-v1", "store":
                     the store's format stamp (moy_seed.STORE_FORMAT), "firmware":
                     the image's version or null, "carts": the carts folder's name}
  store.ver          the store's stamp
  carts/<cart>.moy   every cart that is not a built-in, and each built-in that
                     carries a kid's work: an edit's journal or a save
                     (pmem.bin) -- whole, journal included
  files/...          the user files, their trash and history; not Backups/,
                     where archives land
  apps/<id>/...      what each compiled cart wrote
  installed.json     the shelf's record of installed carts

Thumbnails are left out (the wire's rule, moy_store_skip); they are made
again. The archive lands in the user files' `Backups/`, where the USB drive
and SFTP reach it. Putting it back is unzipping its top folder over the
store's folder and booting: the door steps its older format again.

What a damaged card holds and will not read is left out, and such an archive is
`<name>-partial.zip`, never written over a whole one. `<name>-partial.txt`
beside it says so and names each thing it lacks, for whoever puts one back:
Files opens it on the console.
MicroPython-safe.
"""

import json

try:
    import os
except ImportError:  # pragma: no cover
    os = None

from moy_store_base import (APPS_DIR, CART_EXT, CARTS_DIR, FILES_DIR, _is_dir, _names,
                            _sibling_path, builtin_ns, cart_path, missing)
from moy_fs import _mkdir, _remove, _write
from moy_fs import _native as _store
import moy_seed

_skip = _store.skip
FORMAT = "moybyte-backup-v1"
MANIFEST = "backup.json"
PARTIAL = """This backup is not whole.

The card would not read these files and folders, so %s does not have them:

%s

It has everything else. Another backup in this folder without "partial" in its
name was whole when it was made: look there for what is missing.
"""
TOP = "moybyte"
BACKUPS = "Backups"
NAME = "moybyte-backup.zip"
RECORD = "installed.json"
_JOURNAL = "journal"
_SAVES = "pmem.bin"
DEPTH = 6                       # moy_pack.c's
# What an archive may hold, written and read back: a restore keeps the list of it
# in memory, some 250 bytes a file.
MOST = 8192                     # its files
LIST = 1 << 20                  # the bytes of its list of them
ROW = 46                        # ...of one row beside its name
PATH_MAX = 512
CARTS = "carts"                 # the carts folder's name in an archive


def _firmware():
    try:
        import moy_ota
        return moy_ota.FIRMWARE_VERSION
    except Exception:  # noqa: BLE001 -- the host and the web stage no OTA
        return None


def _kids(path):
    """Whether the built-in at `path` carries a kid's work: an edit's journal
    or a save. A tuning (config.json) alone is the seed's."""
    try:
        names = _names(path)
    except OSError:
        return True                   # it may: the packer finds what reads
    return _JOURNAL in names or _SAVES in names


def backups_dir(root=CARTS_DIR):
    """Where an archive lands: the user files' Backups/."""
    return _sibling_path(root, FILES_DIR) + "/" + BACKUPS


def members(root=CARTS_DIR):
    """What an archive of the store at `root` holds, as paths under the
    store's folder (the carts folder's parent), in order. A carts folder that
    will not list raises; one below it is the packer's to find."""
    out = []
    for _ in member_steps(root, out):
        pass
    return out


def member_steps(root, out):
    """`members` onto the list `out`, a cart a resume."""
    carts = root.rstrip("/").rsplit("/", 1)[-1]
    out += [MANIFEST, moy_seed.STORE_VER_NAME]
    shelf = _names(root)
    for name in sorted(shelf):
        yield
        if not shelf[name] or not name.endswith(CART_EXT):
            continue
        if builtin_ns(name) and not _kids(cart_path(root, name)):
            continue
        out.append(carts + "/" + name)
    try:
        files = [FILES_DIR + "/" + n for n in sorted(_names(_sibling_path(root, FILES_DIR)))
                 if n.lower() != BACKUPS.lower()]
    except OSError:
        files = [FILES_DIR]           # the packer says that it would not list
    out += files
    out += [APPS_DIR, RECORD]


def held_name(raw):
    """The path under the store's folder that an archive's entry name says, or
    None for one no archive holds: what the store has no such place for, and
    what a card or another console would take for another name or not at all.
    Letters are read as bytes: a VM interns each one a str hands out, for good."""
    try:
        name = str(raw, "utf-8")
    except ValueError:
        return None
    if not name.startswith(TOP + "/") or len(raw) > PATH_MAX \
            or any(b < 32 or b == 127 or b in b'\\"*:<>?|' for b in raw):
        return None
    rel = name[len(TOP) + 1:]
    parts = rel.split("/")
    if not all(p and p[-1:] not in ". " and not _skip(p, True) and len(p.encode()) <= 255
               and not _short_name(p) for p in parts):
        return None
    if parts[-1] != "manifest.json" and parts[-1].lower() == "manifest.json":
        return None
    if parts[0] == FILES_DIR:
        ok = 1 < len(parts) <= DEPTH + 3 and parts[1].lower() != BACKUPS.lower()
    elif parts[0] in (CARTS, APPS_DIR):
        # their folders are plain letters, as the store names them: FAT folds the others' case
        cart = parts[0] == CARTS
        ok = 2 < len(parts) <= DEPTH + (3 if cart else 2) and all(b < 127 for b in parts[1].encode()) \
            and (not cart or parts[1].endswith(CART_EXT) and len(parts[1]) > len(CART_EXT))
    else:
        ok = rel in (MANIFEST, RECORD, moy_seed.STORE_VER_NAME)
    return rel if ok else None


def _held(rel):
    """Whether an archive may hold the store's file `rel`."""
    return held_name((TOP + "/" + rel).encode()) is not None


def _short_name(p):
    """Whether FAT may take `p` for another file's short name: MOYBYT~1.MOY,
    and from the sixth of a kind on a hash, MO~CD7F.MOY."""
    stem, _, ext = p.partition(".")
    at = stem.rfind("~")
    return at > 0 and len(stem) <= 8 and len(ext) <= 3 and "." not in ext and at + 1 < len(stem) \
        and all(b in b"0123456789abcdefABCDEF" for b in stem[at + 1:].encode())


def _sizes(path):
    """The folder at `path` as [(name, is_dir, size)] by name."""
    out = []
    if hasattr(os, "ilistdir"):
        for e in os.ilistdir(path):
            size = e[3] if len(e) > 3 else -1
            out.append((e[0], e[1] == 0x4000, size))
    else:
        with os.scandir(path) as it:
            out = [(e.name, e.is_dir(), e.stat().st_size) for e in it]
    out.sort()
    return out


class Look:
    """What a backup of the store at `root` holds, found before any of it is
    copied: with the person's files or (`files` False) the games alone.
    `scan()` is a generator, each resume one store op. With `whole` a folder
    stands in `items` for all in it, but where something in it is left out:
    the list is short, for a packer that walks them itself."""

    def __init__(self, root=CARTS_DIR, files=True, whole=False):
        self.whole = whole
        self.found = self.names = 0     # the files, and the bytes of an archive's list of them
        self.root = root
        self.base = root.rstrip("/").rsplit("/", 1)[0]
        self.files = files
        self.items = []         # (path under the store's folder, size)
        self.total = 0          # their bytes
        self.own = 0            # ...of the person's files among them
        self.unread = []        # what it lacks, paths under TOP

    def too_many(self, files=True):
        """Whether it is more files than an archive holds, with the person's
        among them or without."""
        n = size = 0
        for rel, _size in self.items:
            if files or not rel.startswith(FILES_DIR + "/"):
                n += 1
                size += ROW + len(TOP) + 1 + len(rel.encode())
        return n >= MOST or size + PATH_MAX > LIST

    def _lost(self, rel, exc):
        """What would not read is named; what is gone is nothing to copy."""
        if not missing(exc):
            self.unread.append(TOP + "/" + rel)

    def scan(self):
        _store.pmem_settle(self.base)       # the files carry the newest saves
        yield
        tops = []
        yield from member_steps(self.root, tops)
        low = set()
        tops.reverse()
        while tops:                 # each goes once it is walked: a small heap holds no list twice
            rel = tops.pop()
            yield
            if rel == MANIFEST or (not self.files and rel.startswith(FILES_DIR)):
                continue
            if rel.lower() in low:
                self.unread.append(TOP + "/" + rel)
                continue
            low.add(rel.lower())
            path = self.base + "/" + rel
            had, lost = len(self.items), len(self.unread)
            try:
                size = os.stat(path)[6]
                if _is_dir(path):
                    yield from self._into(rel, 0)
                else:
                    self._add(rel, size)
            except OSError as exc:
                self._lost(rel, exc)
            if self.whole and len(self.unread) == lost and len(self.items) > had:
                self.items[had:] = [(rel, 0)]

    def _add(self, rel, size):
        self.found += 1
        self.names += ROW + len(TOP) + 1 + len(rel.encode())
        if len(self.items) > MOST:              # `too_many`: no more of its names in memory
            return
        if not _held(rel):
            self.unread.append(TOP + "/" + rel)     # no restore would take it
            return
        self.items.append((rel, size))
        self.total += size
        if rel.startswith(FILES_DIR + "/"):
            self.own += size

    def _into(self, rel, depth):
        try:
            names = _sizes(self.base + "/" + rel)
        except (OSError, ValueError) as exc:        # a name that is not text: a damaged folder
            self._lost(rel, exc)
            return
        low = set()
        for name, is_dir, size in names:
            if _skip(name, True):
                continue
            r = rel + "/" + name
            if name.lower() in low or not is_dir and not _held(r):  # a card takes the two for one
                self.unread.append(TOP + "/" + r)
                continue
            low.add(name.lower())
            if not is_dir:
                self._add(r, size if size >= 0 else os.stat(self.base + "/" + r)[6])
            elif depth < DEPTH:
                yield
                yield from self._into(r, depth + 1)
            else:
                self.unread.append(TOP + "/" + r)


def manifest(root):
    """MANIFEST's text for the store at `root`."""
    ver = moy_seed.load_store_version(root)
    return json.dumps({"format": FORMAT, "store": ver[0] if ver else moy_seed.STORE_FORMAT,
                       "firmware": _firmware(), "carts": root.rstrip("/").rsplit("/", 1)[-1]})


def land(part, dest, unread):
    """The archive written at `part` given its name: `dest`, or with things
    in `unread` (paths under TOP) `<dest>-partial.zip` and its words. The path
    it has."""
    if unread:
        print("backup: %d would not read and are not in it: %s%s" % (
            len(unread), ", ".join(unread[:4]), " ..." if len(unread) > 4 else ""))
        dest = (dest[:-4] if dest.endswith(".zip") else dest) + "-partial.zip"
        _write(dest[:-4] + ".txt", PARTIAL % (
            dest.rsplit("/", 1)[-1], "\n".join("  " + n[len(TOP) + 1:] for n in unread)))
    _store.replace(part, dest)
    return dest


def archive(root=CARTS_DIR, dest=None, name=NAME):
    """The store at `root` written as one archive: at `dest`, else `name` in
    backups_dir(). Returns (its path, the files in it). It is written beside
    its place and renamed over it, so a cut leaves the previous archive. One
    short of what a damaged card would not read, or of a name no restore takes
    (`held_name`), is `<name>-partial.zip`, its `.txt` beside it (above). A
    store of more files than a restore reads is written whole all the same,
    for a computer."""
    base = root.rstrip("/").rsplit("/", 1)[0]
    if dest is None:
        _mkdir(_sibling_path(root, FILES_DIR))
        _mkdir(backups_dir(root))
        dest = backups_dir(root) + "/" + name
    _write(base + "/" + MANIFEST, manifest(root))
    part = dest + ".part"
    look = Look(root, whole=True)
    for _ in look.scan():
        pass
    if look.found >= MOST or look.names + PATH_MAX > LIST:
        unread, paths = [], members(root)
    else:
        unread, paths = look.unread, [MANIFEST] + [r for r, _n in look.items]
    try:
        n = _store.pack_paths(base, paths, TOP, part, True, unread)
    finally:
        _remove(base + "/" + MANIFEST)
    return land(part, dest, unread), n
