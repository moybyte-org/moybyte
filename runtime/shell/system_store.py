"""`system/settings`' owner (#209 landing B) -- `StoreHandle` + `SystemStore`.

`Workstation.prefs`. Every persisted Settings choice, the achievement badges,
the crash guard's strikes, the pairing pin, favorites and recents all live in
ONE store on ONE file, and until this landing four separate bodies re-derived
the same "is there a writable store?" guard around it.

## The rows are the store, and `set` is the only way in

`ws.system` is `prefs.rows`, the spine's `Settings` (native/moy_spine):
one row per key holding the value's JSON text, the kernel's own rows on a
board (`moy_spine.kernel_settings`). It is the most-aliased object in
the shell -- the launcher reads `favorites` on every home paint,
the prefs role reads and writes it namespaced (native/moy_app), the crash guard keeps its
ledger in it, the goldens poke a pin into it -- and it is created once and never
rebound, so `load()` replaces its rows IN PLACE and every alias, including one
captured before the store was wired, stays honest.

Reads are `ws.system.get(key, default)`, a value decoded afresh from its row, so
what a reader does to it cannot change the store. A write is `ws.system.set(key,
value)`: it marks the store dirty and persists it through `SystemStore._write`,
the rows' save hook, so a write cannot be left out of the file by a caller that
forgot to ask. A write that fails stays dirty and rides on the next. There is
no dict beside the rows to write to, and none to push from: the rows a native
component owns (the strike ledger, sprint 2) are written by that component
through the same store.

## THE WRITE-BEHIND (owner, 2026-12-18)

A change applies at once and the file follows it: once the console's frame runs
(`behind`) the hook notes the write due and leaves the rows dirty, and the
console's frame hands them on its next quiet frame or `BEHIND_MS` after the
last change, whichever comes first (`tick`), to the store's saver
(native/moy_store/moy_save.h's moy_save_file), whose task publishes the file
where it writes the card, so a pick in Settings never waits for the medium (the
atomic publish puts the whole file down twice); a failed write leaves the rows
dirty for the next. Every way out writes them first, a failed write's too, and
waits for the saver (`write_now`): Sleep, a reboot, an update's reset, a cart's
launch. A power cut inside that window loses the last change, never the file. A
write that must be on the medium before the caller's next line -- the crash
guard's strike, armed before a cart's code runs (the Player, the wallpaper) --
calls `write_now` after its `set`.

## Reading the store through `ws`, per call

`StoreHandle` captures nothing. The store, the root, `can_manage` and the SD
session wrapper are all read through `ws` at the moment they are used, because
none of them is knowable when the collaborator is built: `carts_store` and
`carts_root` are `None` until `build_console` injects them, `can_manage`
is set in that same call, and on the boards `_with_sd` is swapped for the
native mount *after* construction. A handle that snapshotted any of them at
`__init__` would be a wiring-order trap waiting for its first board; reading
through `ws` makes that trap structurally impossible rather than merely
avoided by ordering.
"""

from chrome import _err_text
from moy_spine import Prefs, Settings
from ticks import _ticks_add, _ticks_diff, _ticks_ms


def _rows(save):
    """The settings rows: the kernel's where the console runs on a kernel (a
    board), so a VM stop leaves them and a prefs write made with no VM waits
    in them for the next start; elsewhere this console's own. Every start but
    a return start empties the kernel's, and `load()` fills them."""
    try:
        import moy_kernel
        from moy_spine import kernel_settings
    except ImportError:
        return Settings(save)
    start = getattr(moy_kernel, "start", None)
    return kernel_settings(save, not (start is not None and start() == "return"))


def _prefs(save):
    """The apps' prefs (moy_spine's Prefs, native/moy_spine/moy_settings.h's
    THE APPS' PREFS): the kernel's where the console runs on a kernel, as
    `_rows` is, so a VM stop leaves them and a prefs write a service made
    with no VM waits in them; elsewhere this console's own."""
    try:
        import moy_kernel
        from moy_spine import kernel_prefs
    except ImportError:
        return Prefs(save)
    start = getattr(moy_kernel, "start", None)
    return kernel_prefs(save, not (start is not None and start() == "return"))


def safe_mode():
    """True when the kernel started this boot SAFE from its recovery screen
    (native/moy_kernel): the settings are ignored -- the defaults, so no
    wallpaper -- and the file is left as it was for the next ordinary boot."""
    try:
        import moy_kernel
    except ImportError:
        return False
    return moy_kernel.mode() == "safe"


class StoreHandle:
    """The (store, root, can_manage, with_sd) guard 4-tuple, as an object.

    Four bodies re-derived it before this landing (`_persist_system`, the
    wallpaper's, the badges', `rescan_carts`) -- which is why
    this is a standalone object and not private to `SystemStore`: CartManager
    and the storage roles' servers (runtime/shell/shell_servers.py) take one too.

    Plain methods, no properties: a property forward measured +5.1us against a
    plain hop's +0.5us on this codebase, and `writable()` sits in front of every
    settings write."""

    def __init__(self, ws):
        self.ws = ws

    def ready(self):
        """A store exists to READ from (an embedded boot has neither)."""
        ws = self.ws
        return ws.carts_store is not None and ws.carts_root is not None

    def writable(self):
        """A store exists AND writes are enabled. `can_manage` is False where
        the carts are baked into the image, so a write there is not a failure
        to report -- it is a build that has nowhere to put one."""
        return self.ready() and bool(self.ws.can_manage)

    def bind(self):
        """Hand the store to the app ABI's C rows (the files role, the
        wallpaper's copy): the carts root and whether it reads and writes, as
        `ready`/`writable` answer now. The console binds it where it wires the
        store, and again wherever the root or `can_manage` changes."""
        ws = self.ws
        from app_context import NO_STORE
        ready = self.ready()
        ws.app_abi.store_bind(ws.carts_root if ready else None, ready,
                              self.writable(), NO_STORE)

    def call(self, fn):
        """Run `fn()` as ONE store op. On the T-Deck the op takes the bus gate
        (the card shares the panel's SPI host: the flush drains first and the
        next one waits) and leaves it when `fn` returns; on the host and the
        flash-backed boards it is a passthrough."""
        return self.ws.with_sd(fn)

    # A role's session (`carts.begin`/`end`, native/moy_app/README.md) is bookkeeping and nothing else: it holds no gate, because
    # every op takes the gate around itself (`call`). The console ends any
    # left open at the frame's end and at a run's end (`end_all`); the files
    # role's sessions are the C rows' own, ended there too.
    open = 0

    def begin(self):
        self.open += 1

    def end(self):
        if self.open > 0:
            self.open -= 1

    def end_all(self):
        """End every session left open, the files role's included; how many
        there were."""
        n = self.open
        self.open = 0
        return n + self.ws.app_abi.files_end_all()


class SystemStore:
    """The `system/settings` rows and the hook that writes them, and the
    apps' prefs (`apps`, `ws.app_prefs`), each app's kept in its own folder
    (moy_docs.PREFS_NAME), never in the settings.

    Holds the `Settings` `ws.system` aliases (see the module docstring) plus the
    achievements list's two store halves. What it deliberately does NOT own is
    what the settings MEAN: `load_system`'s apply cascade -- the `set_*` verbs,
    the theme bringing its wallpaper -- stays kernel policy, and so does the unlock beep
    and the icon-sheet bake."""

    def __init__(self, ws, handle):
        self.ws = ws
        self.store = handle
        # THE store. `Workstation.__init__` aliases it as `ws.system` and
        # nothing rebinds either name again -- `load()` replaces its rows.
        self.rows = _rows(self._write)
        self.apps = _prefs(self._write_prefs)
        self.safe = safe_mode()
        self._landed = None           # the rows' gen save_steps just put down
        self._due = None              # the write-behind's deadline (ms), or None
        self._now = True              # the hook writes (False: it notes a write due)
        self._owed = False            # a write that failed, made again at the way out
        self._sent = False            # a write the store's saver has not answered yet

    BEHIND_MS = 1000

    def behind(self):
        """The write-behind on: from here a `set` notes its write due and the
        console's frame writes it (`tick`). The console's first frame turns
        it on: until a frame runs there is none to write behind, and every
        write lands as it is made."""
        self._now = False

    def tick(self, quiet):
        """The console frame's turn: the rows a write-behind holds, written on
        a `quiet` frame (no input waits on it) or once their deadline has
        passed, handed to the store's saver; and the saver's answer once it
        has written them, a failed write leaving the rows dirty for the next.
        True when it handed them over, and on a quiet frame while the saver
        still writes them: the card is the saver's, so the quiet frame's
        other store work (the console's idle branch) waits for the next one
        rather than for the saver. The first frame's turns the write-behind
        on (`behind`)."""
        if self._sent and self._landed_yet(False) is None:
            return quiet
        due = self._due
        if due is None:
            if self._now:
                self.behind()
            return False
        if not quiet and _ticks_diff(due, _ticks_ms()) > 0:
            return False
        self._flush(False)
        return True

    def write_now(self):
        """The write a write-behind holds, made now: every way out of the
        console (Sleep, a reboot, an update, a cart's launch) and a write that
        must be on the medium before the caller's next line. Rows a
        `set(..., False)` left dirty wait for the write they ride on, as
        before. Waits for the saver's write. True when the rows are on the
        medium."""
        if self._due is None and not self._sent and not self._owed:
            return True
        return self._flush()

    def kept(self):
        """`write_now`, and whether what the rows say is what the next start
        will read: never in a SAFE start, which writes nothing."""
        return not self.safe and self.write_now() and not self.rows.dirty()

    def _flush(self, wait=True):
        """The rows written, whatever left them dirty: handed to the store's
        saver, and on the medium before this returns when `wait`."""
        self._due = None
        was, self._now = self._now, True
        try:
            clean = self.rows.flush()
        finally:
            self._now = was
        if wait and self._sent:
            clean = self._landed_yet(True) and clean
        return clean

    def _landed_yet(self, wait):
        """The saver's answer for the write `_write` handed it (`wait`: once
        it has written it): True when it landed, False when it failed, which
        leaves the rows dirty for the next write, None while it runs. That
        mark takes no memory and comes before the line that says it, which
        may be refused with Python's heap full."""
        ws = self.ws
        try:
            ok = ws.carts_store.system_saved(ws.carts_root, wait)
        except Exception as exc:  # noqa: BLE001 -- a store that cannot say is a write to make again
            self._unlanded()
            print("Moybyte system save failed:", _err_text(exc))
            return False
        if ok is None:
            return None
        if not ok:
            self._unlanded()
            print("Moybyte system save failed: the saver's write")
            return False
        self._sent = False
        return True

    def _unlanded(self):
        self._owed = True
        self.rows.unlanded()
        self._sent = False

    # -- system/settings ---------------------------------------------------------

    def load(self):
        """Read `system/settings` into the rows, IN PLACE. Safe no-op if no store or
        root is wired (an embedded boot keeps whatever it already had).

        A store that raises leaves the settings EMPTY rather than half-read: a
        bad card must not crash boot, and a partially-applied settings file is
        worse than the defaults, which are all valid."""
        if not self.store.ready():
            return self.rows
        if self.safe:
            print("Moybyte SAFE start: system/settings ignored")
            return self.rows
        # A return start's rows may carry a write the stopped VM never saved:
        # it reaches the file before the file is read back.
        self._flush()
        ws = self.ws
        try:
            loaded = self.store.call(
                lambda: ws.carts_store.load_system(ws.carts_root)) or {}
        except Exception as exc:  # noqa: BLE001 -- a bad store must not crash boot
            print("Moybyte system load failed:", _err_text(exc))
            loaded = {}
        self.rows.adopt(loaded)
        self.load_apps()
        return self.rows

    def load_apps(self):
        """Read every app's prefs file into its store (`apps`), after what a
        stopped VM left unsaved is written. A folder whose name no prefs
        store takes leaves its app's prefs empty; a refused take raises, as
        the settings' own adopt does (native/moy_kernel/memory_budget.md,
        decision 9)."""
        apps, ws = self.apps, self.ws
        if self.store.ready():
            ws.carts_store.saves_wait()
        apps.flush()
        if self.safe or not self.store.ready():
            return
        try:
            got = self.store.call(lambda: ws.carts_store.load_prefs(ws.carts_root))
        except Exception as exc:  # noqa: BLE001 -- a bad store must not crash boot
            print("Moybyte prefs load failed:", _err_text(exc))
            return
        for ns, text in got:
            try:
                apps.rows(ns).load_file(text)
            except ValueError as exc:
                print("Moybyte prefs of %s not read: %s" % (ns, _err_text(exc)))

    def whole(self):
        """Whether an app's prefs file may be written from its store alone,
        as C does with no VM: the store writes and every file was read."""
        ws = self.ws
        return (not self.safe and self.store.writable()
                and ws.carts_store.prefs_whole())

    def _write_prefs(self, ns):
        """The apps' prefs' save hook: namespace `ns`'s file written from its
        store, as `_write` writes the settings. False when the write failed."""
        if self.safe or not self.store.writable():
            return True
        ws = self.ws
        rows = self.apps.rows(ns)
        try:
            some = self.store.call(lambda: ws.carts_store.save_prefs_rows(ns, rows, ws.carts_root))
        except Exception as exc:  # noqa: BLE001 -- a failed write just isn't remembered
            print("Moybyte prefs save failed:", _err_text(exc))
            return False
        keep = getattr(ws, "cart_keep", None)
        if keep is not None and hasattr(keep, "kept"):
            # The browser's OPFS is of record: it keeps the file as it keeps
            # a cart's written ones.
            import cart_files
            folder = cart_files.key(ns.encode())
            name = ws.carts_store.PREFS_NAME
            (keep.kept if some else keep.erased)(folder, name)
        return True

    def _write(self):
        """The rows' save hook: the rows' file written when a writable store is
        wired, from the C side's copy of it (`Settings.file_view`), so a write
        takes no free run of the file's length from the Python heap. False when
        the write failed, so the rows stay dirty and the next write carries it;
        True when it landed or when this build has nowhere to put one
        (`can_manage` is False where the carts are baked into the image: that
        is not a failure to retry)."""
        rows = self.rows
        if self.safe or not self.store.writable() or rows.gen() == self._landed:
            return True
        if not self._now:
            self._due = _ticks_add(_ticks_ms(), self.BEHIND_MS)
            return False
        self._owed = True                 # until it lands, whatever raises on the way
        ws = self.ws
        store = ws.carts_store
        behind = getattr(store, "save_system_behind", None)
        try:
            body = rows.file_view()
            if not len(body):
                if behind is not None:
                    store.system_saved(ws.carts_root, True)
                self.store.call(lambda: store.clear_system(ws.carts_root))
            elif behind is None:
                self.store.call(lambda: store.save_system_file(body, ws.carts_root))
            else:
                self.store.call(lambda: behind(body, ws.carts_root))
                self._sent = True
        except Exception as exc:  # noqa: BLE001 -- a failed write is the next one's
            print("Moybyte system save failed:", _err_text(exc))
            return False
        self._owed = False
        return True

    def save_steps(self):
        """`yield from` it: the rows a `set(..., False)` left dirty written as
        `_write` writes them, a store op a frame (moy_docs.save_system_steps)
        -- for a write that must not hold one frame for all three of its
        writes (the install prompt's consent: 120 ms on the T-Deck's card).
        Each op writes the C side's copy (`Settings.file_view`), as `_write`
        does: it runs in an app's frames (Get Carts' install and Remove).
        A change to the rows between the two is written whole by `flush`."""
        rows = self.rows
        if self.safe or not self.store.writable() or not rows.dirty():
            self._flush()
            return
        gen = rows.gen()
        ws = self.ws
        steps = ws.carts_store.save_system_steps(rows.file_view, ws.carts_root)
        try:
            self.store.call(lambda: next(steps))
            yield
            if rows.gen() == gen:
                self.store.call(lambda: next(steps, None))
                self._landed = gen
        except Exception as exc:  # noqa: BLE001 -- flush below writes it whole
            self._owed = True
            print("Moybyte system save failed:", _err_text(exc))
        try:
            self._flush()
        finally:
            self._landed = None
            rows.file_end()
