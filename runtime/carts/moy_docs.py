# Map (grep -n a name to jump there):
#   _load_store_json        a system JSON store's value, healed from its backup
#   -- known WiFi networks  load_wifi, save_wifi, remember_wifi, forget_wifi
#   -- system settings      parse_settings, settings_text, load_system, save_system(_steps),
#                           save_system_file, save_system_behind, system_saved
#   _whole, _cleared        what a rows file's save writes, and the one way a file goes
"""The console's own documents beside the carts folder: the known WiFi
networks, a JSON file read back through `_load_store_json`, and the settings, the plain-text `system/settings`; each
written atomically and read back through a reader that heals a truncated
store from the backup `_write_atomic` leaves.

moy_carts re-exports every name here (`moy_carts.load_system` and the
rest), so its callers are unchanged. A leaf over moy_store_base and moy_fs;
MicroPython-safe (json + os only).
"""

import json

from moy_store_base import CARTS_DIR, _sibling_path, ensure_dirs, missing
from moy_fs import (_bak_path, _exists, _heal, _mkdir, _read, _read_bak, _read_strict, _remove, _write,
                    _save_busy, _save_failed, _save_file, _save_wait, _write_atomic, _write_atomic_steps)


def _load_store_json(path, pick, strict=False):
    """A system JSON store's value, or None when nothing usable is on disk;
    with `strict`, for a caller that will write it back, a file that is there
    and will not read raises its OSError (`missing`).

    `pick(parsed)` pulls the value out of the parsed document and returns None for
    "this isn't one", so MISSING, unparseable and wrong-shape all fall through to
    the backup copy `_write_atomic` leaves behind; a usable backup is
    republished as `path` (the heal `_read_recover` does for manifests) so the
    recovery is durable rather than re-run on every read. A file that is there
    and will not read is neither healed nor written: the backup answers this
    once, and `strict` raises, since the backup may be older than the file.

    Every sibling store must read through this. `_write_atomic` is crash-safe only
    BECAUSE of that backup, so its window leaves the store truncated -- and a loader
    that reads a truncated store as "nothing saved yet" makes the loss permanent:
    the next save overwrites the one surviving good copy.
    """
    def _pick(text):
        try:
            return pick(json.loads(text)) if text is not None else None
        except (ValueError, TypeError, AttributeError):
            return None

    failed = None
    try:
        got = _pick(_read(path))
    except OSError as exc:
        got = None
        failed = None if missing(exc) else exc
    if got is not None:
        return got
    if strict and failed is not None:
        raise failed
    text = _read_bak(path)
    got = _pick(text)
    if got is None or failed is not None:
        return got
    try:
        _heal(path)                   # a plain write would end the save, and its backup, first
    except Exception:                 # noqa: BLE001 -- still return what we recovered
        pass
    return got


# --- known WiFi networks (system credential store, #38) ---------------------
#
# The WiFi service persists known networks (ssid + password) to a single system
# JSON that lives BESIDE the carts dir (a sibling of `root`, like the shared
# sheet) -- it is system state, not tied to any cart. The injected `wifi` API
# (permission-gated) drives load/save here; the device autoconnects from this at
# boot. Written atomically (same crash-safe path as the cart saves) so an
# interrupted write can never truncate a kid's saved passwords. MicroPython-safe
# (json + os only).

WIFI_STORE_NAME = "wifi.json"


def wifi_store_path(root=CARTS_DIR):
    """Well-known path of the WiFi credential store."""
    return _sibling_path(root, WIFI_STORE_NAME)


def _wifi_networks(data):
    """The known-networks list out of a parsed wifi.json, or None when the document
    isn't one (so _load_store_json falls through to the backup). Entries with no
    ssid are dropped (see save_wifi)."""
    nets = data.get("networks") if isinstance(data, dict) else None
    if not isinstance(nets, list):
        return None
    out = []
    for n in nets:
        if isinstance(n, dict) and n.get("ssid"):
            out.append({"ssid": str(n["ssid"]), "password": str(n.get("password", ""))})
    return out


def load_wifi(root=CARTS_DIR, strict=False):
    """Read the known-networks list: [{"ssid": str, "password": str}, ...].
    Returns [] only when nothing usable has ever been saved: a corrupt store must
    never crash the boot autoconnect, and must not be reported as an empty one
    either -- see _load_store_json. `strict` for a caller that saves the list
    back changed."""
    return _load_store_json(wifi_store_path(root), _wifi_networks, strict) or []


def save_wifi(networks, root=CARTS_DIR):
    """Persist the known-networks list, atomically. Ensures the parent dir exists.
    `networks` is a list of {"ssid", "password"} dicts. An entry with a BLANK ssid
    is dropped: there is no such network, and one would sit at the front of the
    list that boot autoconnect walks."""
    ensure_dirs(root)
    clean = [{"ssid": str(n["ssid"]), "password": str(n.get("password", ""))}
             for n in networks if n.get("ssid")]
    _write_atomic(wifi_store_path(root), json.dumps({"networks": clean}))


def remember_wifi(ssid, password, root=CARTS_DIR):
    """Add/replace one network in the store (by ssid) and persist. Returns the
    updated list -- what is actually STORED, so a caller can trust it. The
    most-recently-remembered network is moved to the FRONT, so autoconnect prefers
    the last one the kid joined.

    A blank ssid, and a re-remember of the network already at the front with the
    same password, both write NOTHING: save_wifi would drop the first anyway, the
    second is what the panel's known-network reconnect and every boot autoconnect
    do, and each rewrite is another _write_atomic crash window."""
    ssid = str(ssid)
    nets = load_wifi(root, True)
    if not ssid:
        return nets
    password = str(password or "")
    if nets and nets[0]["ssid"] == ssid and nets[0]["password"] == password:
        return nets
    nets = [n for n in nets if n["ssid"] != ssid]
    nets.insert(0, {"ssid": ssid, "password": password})
    save_wifi(nets, root)
    return nets


def forget_wifi(ssid, root=CARTS_DIR):
    """Drop one network from the store (by ssid) and persist. Returns the updated
    list (unchanged if the ssid wasn't known). Forgetting a network that isn't
    there writes NOTHING -- a full atomic rewrite, and its crash window, for a
    no-op."""
    ssid = str(ssid)
    nets = load_wifi(root, True)
    kept = [n for n in nets if n["ssid"] != ssid]
    if len(kept) != len(nets):
        save_wifi(kept, root)
    return kept


# --- system settings: system/settings (#28; docs/os_2026-11/system.md §5) -----
#
# The console's settings (the theme, the font scale, the toggles, the
# consent record, favorites and recents: every row `ws.system` holds) live in
# ONE plain-text file under the console's `system/` folder BESIDE the carts dir,
# so `cat`, the shell's `settings` and an editor all reach it:
#
#   brightness = 7
#   theme = "blocks"
#   favorites = ["/sd/moybyte/carts/moybyte.paint.moy"]
#
# One `key = value` a line, sorted by key; the value is the row's JSON on one
# line. The format's one reader and one writer are C, the settings rows'
# (native/moy_spine/moy_settings.h, `Settings.load_file` and `Settings.file`):
# the functions here call them, on every tier, and the C shell reads and
# writes the file through the same two while no VM runs. A line that is not
# `key = <JSON>` (a blank line and a `#` comment aside) is passed over and
# logged, the rest still read. The legacy `system.json` beside the carts dir
# reads as ABSENT: a store format changes only through `sweep_store`'s
# FORMAT_STEPS, and no legacy reader stands beside it (CLAUDE.md, the one
# door). A console with only that file starts on the defaults and writes this
# one. Written atomically and read
# through `_read_strict`, so an interrupted publish heals from its backup like
# every store write.

SYSTEM_DIR = "system"
SETTINGS_NAME = SYSTEM_DIR + "/settings"


def system_store_path(root=CARTS_DIR):
    """Well-known path of the settings file."""
    return _sibling_path(root, SETTINGS_NAME)


def _rows():
    import moy_spine
    return moy_spine.Settings()


def parse_settings(text):
    """The rows a settings file's `text` holds, {key: value}."""
    rows = _rows()
    passed = rows.load_file(text)
    if passed:
        try:
            print("Moybyte settings: %d line(s) passed over" % passed)
        except Exception:  # noqa: BLE001 -- a log line never stops a read
            pass
    return {key: rows.get(key) for key in rows.keys()}


def settings_text(settings):
    """A settings file's text for `settings`: a dict of plain JSON-able data,
    or the rows' JSON object text (what the settings store's rows dump)."""
    rows = _rows()
    if isinstance(settings, str):
        rows.load(settings if settings.strip() else "{}")
    else:
        for key in settings:
            if key:
                rows.set(key, settings[key], False)
    return rows.file()


# THE ROWS FILES THAT WOULD NOT READ (the settings, an app's prefs), by path.
# Their rows start empty, so boot goes on, and a save is no longer the whole
# file: `_whole` reads the file again and lays the saved rows over its own, or
# lets the read's error out as the save's, which leaves the rows to be saved
# later. A file stays here until a load has it, and the apps' folders, by their
# own path, until they list.
_UNREAD = set()


def _load_rows(path):
    """A rows file's text; None where it was never written or will not read."""
    try:
        text = _read_strict(path)
    except OSError as exc:
        if missing(exc):
            _UNREAD.discard(path)
        else:
            _UNREAD.add(path)
            print("Moybyte: %s would not read: %s" % (path, exc))
        return None
    _UNREAD.discard(path)
    return text


def _unread(path):
    return path in _UNREAD or path.rsplit("/", 2)[0] in _UNREAD


def _whole(path, text):
    """What a save of `text` writes at `path`. No text is no save: rows that
    were cleared say so by a call of their own (`clear_system`,
    `clear_prefs`), so a text lost on its way here leaves the file."""
    if not len(text):
        raise OSError(22, "no rows to save at " + path)
    if not _unread(path):
        return text
    try:
        kept = _read_strict(path)
    except OSError as exc:
        if missing(exc):
            return text
        raise
    rows, over = _rows(), _rows()
    rows.load_file(kept)
    over.load_file(text if isinstance(text, str) else str(bytes(text), "utf-8"))
    for key in over.keys():
        rows.set(key, over.get(key), False)
    return rows.file()


def _cleared(path):
    """The rows of `path` were cleared: the file goes. One that would not read
    stays, or lets the read's error out: its rows were never here to clear."""
    if _unread(path):
        try:
            _read_strict(path)
        except OSError as exc:
            if not missing(exc):
                raise
        return
    for p in (_bak_path(path), path):       # the reader falls back to the first
        if _exists(p):
            _remove(p)


def load_system(root=CARTS_DIR):
    """The settings rows, {key: value}; {} when the file was never written or
    will not read (a corrupt store must never crash boot)."""
    text = _load_rows(system_store_path(root))
    return {} if text is None else parse_settings(text)


def save_system(settings, root=CARTS_DIR):
    """Persist the settings, atomically. Ensures `system/` exists."""
    text = settings_text(settings)
    if text:
        save_system_file(text, root)
    else:
        clear_system(root)


def clear_system(root=CARTS_DIR):
    """The settings have no row left: their file goes. A write the saver may
    still hold is waited for by the caller (`system_saved`), outside its store
    op."""
    _cleared(system_store_path(root))


def save_system_rows(rows, root=CARTS_DIR):
    """The settings store `rows` persisted now, from the C side's copy."""
    try:
        text = rows.file_view()
        if len(text):
            save_system_file(text, root)
        else:
            clear_system(root)
    finally:
        rows.file_end()


def save_system_file(text, root=CARTS_DIR):
    """Persist the settings file's own text, atomically: a str, or a buffer
    as a save hook gets it from its rows (`Settings.file_view`, which never
    copies the file into the Python heap). Ensures `system/` exists."""
    ensure_dirs(root)
    _mkdir(_sibling_path(root, SYSTEM_DIR))
    path = system_store_path(root)
    _write_atomic(path, _whole(path, text))


def save_system_behind(text, root=CARTS_DIR):
    """`save_system_file` through the store's saver (native/moy_store/
    moy_save.h's moy_save_file): its task publishes the text where it writes
    the card, so the caller never waits for it; else written now."""
    ensure_dirs(root)
    _mkdir(_sibling_path(root, SYSTEM_DIR))
    path = system_store_path(root)
    _save_file(path, _whole(path, text))


def system_saved(root=CARTS_DIR, wait=False):
    """None while the saver still writes the settings file (`wait`: until it
    has), else whether its last write landed."""
    path = system_store_path(root)
    if wait:
        _save_wait(path)
    elif _save_busy(path):
        return None
    return not _save_failed(path)


# THE APPS' PREFS (docs/os_2026-11/between_apps.md section 2): each app's
# prefs rows (the prefs role's, native/moy_spine/moy_settings.h's THE APPS'
# PREFS) live in the app's private folder, `apps/<id>/PREFS_NAME`, <id> its
# namespace as a written file names it (cart_files.key), in the settings
# file's format above and through the same reader and writer; never in
# system/settings. The name is none a key makes ('%' and no two hex digits),
# so a cart's own files never list it nor write over it, and it crosses
# between a board and its page with the rest of the apps root
# (runtime/carts/moy_sync.py's APPS_ROOT).

PREFS_NAME = "%prefs"


def prefs_path(ns, root=CARTS_DIR):
    """Where namespace `ns`'s prefs file is kept."""
    import cart_files
    return "%s/%s/%s" % (cart_files.written_root(root), cart_files.key(ns.encode()), PREFS_NAME)


def load_prefs(root=CARTS_DIR):
    """[(namespace, file text)] of every app folder that keeps a prefs file;
    one that will not read is passed over (a corrupt file must never crash
    boot), as all of them are where the folders will not list."""
    import cart_files
    from moy_store_base import _names
    base = cart_files.written_root(root)
    out = []
    try:
        folders = sorted(_names(base).items())
        _UNREAD.discard(base)
    except OSError as exc:
        _UNREAD.add(base)
        print("Moybyte: %s would not list: %s" % (base, exc))
        return out
    for name, is_dir in folders:
        ns = cart_files.path_of(name) if is_dir else None
        if ns is None:
            continue
        text = _load_rows(base + "/" + name + "/" + PREFS_NAME)
        if text is None:
            continue
        try:
            out.append((ns.decode(), text))
        except UnicodeError:
            pass
    return out


def saves_wait():
    """Every file handed to the saver is written, a service's prefs from
    a time with no VM (moy_app.h) among them."""
    _save_wait(None)


def prefs_whole():
    """Whether every app's prefs file was read (_UNREAD)."""
    return not any(p.endswith("/" + PREFS_NAME) for p in _UNREAD)


def save_prefs_file(ns, text, root=CARTS_DIR):
    """Persist namespace `ns`'s prefs file's own text, atomically (a str, or
    a buffer as `Settings.file_view` gives it), its folder made."""
    import cart_files
    path = prefs_path(ns, root)
    text = _whole(path, text)
    ensure_dirs(root)
    _mkdir(cart_files.written_root(root))
    _mkdir(path.rsplit("/", 1)[0])
    _write_atomic(path, text)


def clear_prefs(ns, root=CARTS_DIR):
    """Namespace `ns` has no prefs row left: its file goes."""
    _cleared(prefs_path(ns, root))


def save_prefs_rows(ns, rows, root=CARTS_DIR):
    """Namespace `ns`'s store `rows` persisted, from the C side's copy.
    Whether it has a file now."""
    try:
        text = rows.file_view()
        some = len(text) > 0
        if some:
            save_prefs_file(ns, text, root)
        else:
            clear_prefs(ns, root)
        return some
    finally:
        rows.file_end()


def mark_setup(root=CARTS_DIR):
    """A new store's settings say its console's first-run setup is due (the
    `setup` row, "due"; runtime/system/setup_ui.py). A board's boot marks a
    store it found with no cart and seeded (boot_carts.py); the setup takes
    the row when it opens. A store whose settings will not read or write is
    left as it is: the console then opens on its desk or home."""
    try:
        settings = load_system(root)
        if "setup" not in settings and system_store_path(root) not in _UNREAD:
            settings["setup"] = "due"
            save_system(settings, root)
    except OSError:
        pass


def save_system_steps(text, root=CARTS_DIR):
    """`save_system_file` as two store ops, a resume each (moy_fs.
    _write_atomic_steps). `text()` gives the file's text for each: a
    Settings' `file_view`, taken again for the second, because a write of the
    rows between the two empties the first's view (the caller writes the
    second only where the rows have not changed, so the text is the same)."""
    ensure_dirs(root)
    _mkdir(_sibling_path(root, SYSTEM_DIR))
    path = system_store_path(root)
    yield from _write_atomic_steps(path, lambda: _whole(path, text()))
