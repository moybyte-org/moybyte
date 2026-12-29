"""The boot's cart step: read the store's catalogue, seed it against that, fall
back to the built-in carts -- `DeviceBoot`'s store half, one body for every board.

`BootCarts` is a mixin `DeviceBoot` (runtime/boot/device_boot.py) takes: it speaks
through the boot's own screen (`say`, `note`), so the serial lines and the
splash's progress bar are the ones every board already prints. The store
arrives as an argument -- `moy_catalogue`, the store's interface -- so nothing
here imports a board module or the store's implementation, and the step is a
fake in tests/test_device_boot.py. The split is the native kernel's line
(docs/history/native_kernel_2026-09.md, sprint 1b): this file crosses with the store;
device_boot.py's runtime probe crosses later.
"""

try:
    from device_util import sram_census
except ImportError:  # pragma: no cover - host lane: no device tier staged
    def sram_census(stage):
        """No second region off-board, so nothing to weigh."""

from ticks import _ticks_ms, _ticks_diff

ENOSPC = 28


def _store_full(exc):
    """True for a store with no room left (moy_fs.store_full's test, here
    because this file imports nothing of the store's)."""
    if not isinstance(exc, OSError):
        return False
    code = getattr(exc, "errno", None)
    if code is None and exc.args:
        code = exc.args[0]
    return code == ENOSPC

# The seed's progress bar repaints at most this often. A cart the seed WRITES
# takes ~550ms, so every one still moves the bar; a seed that writes nothing
# checks a cart in milliseconds, against ~16ms for a repaint of the splash.
SEED_PAINT_MS = 250


class BootCarts:
    """The cart load, seed and scan of a boot. Needs `say` and `note` from the
    class that takes it (`DeviceBoot`)."""

    # What the desk tells the user about the store (`Notices.card_trouble`):
    # None, "errors" (a card mounted and its store failed: `load_carts`),
    # "format" (a filesystem this build cannot read: card_store.carts_loader)
    # or "builtins" (no store could be opened and read: the read-only floor,
    # `load_carts`), and the cause exact as the machine gave it
    # (`card_why`). A store that opened and read but had no room for every
    # built-in is no trouble of these: it is the store, and `seed_full` (the
    # seed's failure exact) has the desk say it is full.
    card_trouble = None
    card_why = None
    seed_full = None
    restore_left = False    # a restore of the kept store stopped midway

    def seed_progress(self, done, total, title):
        """`seed_builtins`' progress callback: a repaint per cart at most every
        SEED_PAINT_MS, one serial line every eighth.

        This is the only stretch of the boot that knows how much of itself is
        left, which is what a first boot -- every built-in written out -- needs
        to show. A repaint costs nothing against ~550ms of flash writes per
        cart (measured: the P4 boot stays at 25.4s) and ~16ms on an S3 against
        a cart the seed only checks, so a seed that writes nothing paints once.
        Every eighth also goes to the wire, because a repaint says nothing to
        someone watching over serial -- and one line per cart would drown the
        boot log.
        """
        if done % 8 == 0:
            self.say("boot: loading cartridges %d/%d" % (done + 1, total))
        now = _ticks_ms()
        last = getattr(self, "_seed_painted", None)
        if done and last is not None and _ticks_diff(now, last) < SEED_PAINT_MS:
            return
        self._seed_painted = now
        self.note("Setting up carts \u00b7 %d of %d" % (done + 1, total),
                  frac=float(done) / total if total else 1.0)

    def load_carts(self, store, seed, root=None, session=None, media="SD",
                   fallback_root=None, fallback_media="flash"):
        """Seed + scan the cart store, falling back to the embedded carts.

        Returns `(carts, carts_root)`; a None root means "management disabled",
        which is what `build_console` turns into `can_manage=False`.

        `session` is the board's storage lifecycle wrapper -- on the T-Deck
        `moybyte_sd.with_sd_live` (SD shares the panel's SPI host, so the mount
        must bracket the whole seed+scan), on the P4s and the Guition S3 nothing
        at all, because the card has a bus of its own (device/card_store.py) and
        internal flash races no one. `media` is the word that appears in the
        serial lines ("SD" / "flash").

        `fallback_root` is the SECOND STORE to try before giving up, and it is
        what keeps a card-less board WRITABLE. Without it a T-Deck with no card
        in the slot booted to the embedded carts with a None root, i.e. a
        read-only console: every cart visible, none editable, nothing saveable,
        and the only explanation a single serial line nobody was attached to
        read. The retry runs with NO session, because a board only ever needs a
        lifecycle wrapper for the bus it just failed on -- internal flash races
        nobody on any board here.

        Why a retry rather than a probe: on this hardware there is nothing to
        probe. The Guition mounts its card once at boot and asks the mount, but
        the T-Deck's card shares the panel's SPI host and is mounted PER
        SESSION, so the only honest question is "did a real session work" --
        which is this call. The boards differ because the buses do.

        A card store that fails once its scan has begun (a mount that failed
        never reaches it) is the boot's `card_trouble` "errors": the console
        on its internal store says so on the desk, where the card's carts went.
        No store at all is "builtins": the read-only floor says so too, once,
        with the last store's failure exact (`card_why`).
        """
        sram_census("rd-entry")
        try:
            # BEFORE the scan, which is what fragments the heap: the PICO-8
            # machine's 81KB has to be a contiguous run, and after the store is
            # up an S3 has none (moycore_glue.reserve_p8_memory has the numbers).
            try:
                from moycore_glue import reserve_p8_memory
                if reserve_p8_memory():
                    self.say("p8 machine memory reserved")
            except ImportError:
                pass                    # a build with no moycore staged
            if root is None:
                root = store.CARTS_DIR
            bring = fallback_root if fallback_root != root else None
            carts = self._try_store(store, seed, root, session, media, bring)
            if carts:
                return carts, self._kept(root)
            if fallback_root is not None and fallback_root != root:
                carts = self._try_store(store, seed, fallback_root, None,
                                        fallback_media)
                if carts:
                    return carts, self._kept(fallback_root)
            self._kept(None)
            self.say("using built-in carts")
            self.card_trouble = "builtins"
            return store.embedded_floor(seed), None
        finally:
            sram_census("carts")

    def _kept(self, root):
        """`root`, the store this boot keeps: a full seed another store had
        is not this one's to say (`seed_full` dropped)."""
        if getattr(self, "_full_at", None) != root:
            self.seed_full = None
        if root is None:
            self.restore_left = False
        return root

    def _short_of_room(self, store, seed, root, media, exc):
        """The seed ran out of room in a store that opened and read: the
        store stays, its shelf what it holds now (what the seed wrote before
        it ran out included), the shell's core carts written first where any
        is missing and fits, and the built-ins left unwritten are written by
        a later boot that finds room. `seed_full` has the desk say so."""
        self.say("%s full: built-in carts not all written: %s" % (media, exc))
        self._full_at = root
        self.seed_full = "%s carts: %s: %s" % (media, type(exc).__name__, exc)
        shelf = store.catalogue(root)
        core = getattr(store, "seed_core", None)
        if core is not None:
            try:
                shelf = core(seed, root, shelf)
            except Exception as again:  # noqa: BLE001 -- no room for it either
                if not _store_full(again):
                    raise
                self.say("%s full: a core cart not written: %s" % (media, again))
        return shelf

    def _after_a_cut(self, store, root):
        """What the power going in the middle of a change left in the store: a
        cart put aside is back before the store's door and the scan, and a
        restore that stopped is said on the desk."""
        self.restore_left = False
        try:
            store.settle_install(root)
            self.restore_left = store.restore_left(root)
        except Exception as exc:  # noqa: BLE001 -- the store opens without it
            self.say("what a cut left not settled: %s" % exc)

    def _try_store(self, store, seed, root, session, media, bring=None):
        """One store attempt: scan it, seed it, say what happened. [] on any
        failure OR an empty scan -- the caller decides whether another store is
        left to try. `bring` is the internal store's carts folder where `root`
        is a card's: the browser console add-on the website's install left
        there moves to the card first (moy_seed.bring_addon)."""
        scanned = []
        try:
            def _scan_and_seed():
                scanned.append(root)
                store.ensure_dirs(root)
                if bring is not None and hasattr(store, "bring_addon"):
                    try:
                        if store.bring_addon(bring, root):
                            self.say("moved the browser console to %s" % media)
                    except Exception as exc:  # noqa: BLE001 -- it stays where it was
                        self.say("browser console not moved: %s" % exc)
                self._after_a_cut(store, root)      # before the door: a format step sees every cart
                store.sweep_store(root, seed)
                shelf = store.catalogue(root)  # the shelf; a cart's payloads at open
                sram_census("scanned")
                # A store with no cart is a new console's (the core carts
                # cannot be removed): its first frame opens the setup.
                new = not shelf
                # The seed after the scan: the shelf's versions say what to
                # write, and only what it wrote is read again. The store has
                # opened and read by now, so a seed out of room keeps it
                # (`_short_of_room`); any other failure is the store's.
                try:
                    shelf = store.seed(seed, root, shelf, progress=self.seed_progress)
                except Exception as exc:  # noqa: BLE001 -- sorted below
                    if not _store_full(exc):
                        raise
                    shelf = self._short_of_room(store, seed, root, media, exc)
                sram_census("seeded")
                if new and shelf:
                    store.mark_setup(root)
                return shelf

            carts = _scan_and_seed() if session is None else session(_scan_and_seed)
            if carts:
                self.say("loaded %d carts from %s" % (len(carts), media))
                return carts
        except Exception as exc:  # noqa: BLE001 -- a store that will not open or read degrades
            # A UnicodeError from a damaged directory has no text: its type is the line.
            self.say("%s carts unavailable: %s" % (media, str(exc) or type(exc).__name__))
            self.card_why = "%s carts: %s: %s" % (media, type(exc).__name__, exc)
            if bring is not None and scanned:
                self.card_trouble = "errors"
        return []
