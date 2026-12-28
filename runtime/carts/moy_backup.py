# Map (grep -n a name to jump there):
#   members          what an archive holds, as paths under the store's folder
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

from moy_store_base import (APPS_DIR, CART_EXT, CARTS_DIR, FILES_DIR, _names,
                            _sibling_path, builtin_ns, cart_path)
from moy_fs import _mkdir, _remove, _write
from moy_fs import _native as _store
import moy_seed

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
    os.rename(part, dest)
    return dest


def archive(root=CARTS_DIR, dest=None, name=NAME):
    """The store at `root` written as one archive: at `dest`, else `name` in
    backups_dir(). Returns (its path, the files in it). It is written beside
    its place and renamed over it, so a cut leaves the previous archive. One
    short of what a damaged card would not read is `<name>-partial.zip`, its
    `.txt` beside it (above)."""
    base = root.rstrip("/").rsplit("/", 1)[0]
    if dest is None:
        _mkdir(_sibling_path(root, FILES_DIR))
        _mkdir(backups_dir(root))
        dest = backups_dir(root) + "/" + name
    _write(base + "/" + MANIFEST, manifest(root))
    part = dest + ".part"
    unread = []
    try:
        n = _store.pack_paths(base, members(root), TOP, part, True, unread)
    finally:
        _remove(base + "/" + MANIFEST)
    return land(part, dest, unread), n
