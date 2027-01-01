"""`CrashGuard` -- three strikes and a broken app or wallpaper stops being able
to take the console down with it (#160, ui_refactor_2026-08 Phase 8).

## The failure this exists for

`Player` already turns any exception a cart raises into the friendly on-canvas
panel plus the crash-to-code throw, so a cart that merely RAISES is handled and
has been since 2026-07-23. What is not handled is a cart that does not raise --
one that hangs, exhausts the heap, or trips a native fault. The Python-level
`try/except` never sees any of those; the board resets, and if the thing that
died was AUTO-RUN, it runs again on the next boot and dies again. That is a boot
loop, and on a console with no keyboard shortcut and no safe mode it is a brick.

An in-process `except` cannot detect it, by definition. The only thing that can
is a mark written to storage BEFORE the code runs and cleared after it is seen
to work, so the evidence outlives the death:

    arm(id)   -> strike++, remember `id` as OPEN, persist    (before the cart runs)
    frame()   -> after HEAL_FRAMES painted frames: heal()
    due(id)   -> HEAL_MS after its arming; a run that painted by then: heal()
    heal()    -> strike = 0, OPEN = None, persist
                 (also at the exit of a run that drew a frame and
                  stopped on no error: Player.release_world)
    disabled(id) -> strikes >= STRIKES
    forgive(id)  -> strikes = 0                              (the kid edited the CODE)

A cart that crashes in-process never reaches the heal either -- the crash panel
paints instead of the cart, or the backdrop drops to its fill -- so the same
counter catches both shapes with one mechanism, and "three strikes" means three
failed runs whether the console survived them or not.

## Two roles, two ledgers

`Workstation` holds two guards over the one `system/settings`, each under its own
key: `app_guard` (`KEY`), armed in `Player.start` for `type: "app"` carts, and
`wallpaper_guard` (`WALLPAPER_KEY`), armed in `Wallpaper.compile` for the
backdrop. The strikes are per ROLE because the risk is: a cart that is fine
when tapped can be fatal as the backdrop, which runs it at every boot with no
kid choosing to. A wallpaper that strikes out stays playable and editable, and
an app that strikes out stays a wallpaper. Two instances also keep two in-RAM
armings, so a wallpaper picked while an app is still healing cannot take the
app's heal.

## How a struck-out cart comes back

`Player` refuses a disabled app into the ordinary error panel, whose bar carries
EDIT/CODE; the backdrop refuses a disabled wallpaper onto its solid fill and puts
up a notice naming it. Committing new source is what clears the strikes in both
roles: `Project.commit_code` -> `Spine.forgive_app` /
`Spine.forgive_wallpaper` -> `forgive` here. Code and nothing else,
because code is the only edit that can change whether the cart hangs or faults;
the reasoning is in `forgive_app`. A wallpaper has one more way back: picking it
again in Appearance is the kid saying "try again", and the pick
(`Appearance.change`) forgives it before it compiles. A built-in comes back
with the firmware that brings a newer version of it: the boot's seed rewrites
it, and `Spine.forgive_reseeded` forgives it in both roles, as new code.

## What the console starts by itself

Both ledgers let go of a run after three frames, and never hold a service,
which paints none. A service or a wallpaper that kills the board later than
that would do it again at the next boot, with nobody there who opened
anything. `Autorun` counts those from the kernel's record alone
(native/moy_kernel/moy_crash.h, WHAT THE BOOT STARTS BY ITSELF): a crash in
the boot's first minute, before anybody opened a cart or an app, is a strike
against the service or the wallpaper it names, and so is one in a service's
own first minute, whenever the console started it and whoever had opened
something (a crashed one is started again after a minute, and after more:
scheduler.py's RESTART POLICIES); the second turns it off where a person
turns it on: a service's switch in Settings' Services, a wallpaper's strikes
in its own ledger, which picking it in Appearance forgives. A notice says so
(`Notices.left_off`). A minute of a boot that stands forgets the strike, a
service's once it stood one itself. The third such crash in a row, whatever
it names, opens the recovery console (THE CRASH COUNT), so a wrong name costs one
switch. A crash later than a minute into every boot is not counted here: there is
time to turn the thing off. A healthy boot asks the kernel once, reads one
row and writes nothing.

The front page (runtime/shell/front_page.py) is started by itself too, with
nobody there: it is no opening (`start_front`), it is what the kernel names in
the wallpaper's place while its first minute lasts, and its strikes are
`FRONT`'s. An app can fail without taking the board with it, so its own error
or a hang that ends its run is a strike as well (`strike`), which that boot's
minute does not forget. The second one turns "Start in" back to the home. A
crash of the board under the app's id may be its own service's, which the
record cannot tell apart: it is a strike against both, and two turn both off.

## What it costs, stated plainly

An armed run costs two small `system/settings` writes: one at `arm`, one at the
heal. A settings write is flash, so this is NOT free, and it is NOT armed for
games -- a game that always crashes shows the panel and the kid moves on, which
is not a brick. What a write costs on each board is #154's to state: a per-write
floor plus the payload, and the first write of a boot is the cold one.

Two writes per healthy run is the floor for a ledger kept only in the store: the
run that dies has to have written before its code ran, and the run that lives has
to leave the store different from the one that died. The wallpaper runs at EVERY
boot and an app at every open, so both arm with a PROOF (`proof`): a hash of the
firmware build and the code about to run -- the source, or an app's compiled
copy -- and the heal records it in the write it already makes. An `arm` whose
proof is on record writes nothing and returns True: the code has already run
healthy on this firmware. A wallpaper boots and an app opens for free from the
second time on, and pays the two writes again only when its code or the firmware
changes. What that gives up is attribution for PROVEN code that starts dying with
neither changed (a hang that depends on chance or the clock, a heap grown tight
around it). A failure that repeats on every run is the loop this exists for, and
code that dies on every run never earns a proof.

`HEAL_FRAMES` is small on purpose (3): the window between "armed" and "healed"
is the window in which an unrelated power pull charges a false strike, and three
frames is ~100 ms. An app drawn on change paints one frame and rests, so it
heals by the clock instead: `HEAL_MS` (2 s) after its open, one painted frame
behind it, still running (`due`, asked by `Player.stood`; a run the kernel draws
is asked for its frames there too): a console switched off over a resting menu
three times running keeps the app. A false strike is cleared by the next
healthy run anyway, proven code's too: its `arm` still writes nothing, and its
heal writes once.

## Storage

One key per role inside the shell's existing `system/settings` (`ws.system`, the
spine's `Settings`) -- no new store surface, no new file, and it inherits that
store's atomic write, so an interrupted write cannot leave a half-parsed guard
that disables everything. A guard reads its slot with `store.get(key)` and
writes the whole slot back with `store.set(key, slot)`, which persists it. The
store is injected rather than a `ws`, so this stays a leaf that a test can drive
with a `Settings` and a save hook of its own.

A build with no writable store degrades to RAM-only counting: the strikes hold
for the session and are forgotten on reboot. That is the honest floor -- a
console that cannot write cannot remember, and refusing to run apps at all
because of it would be worse than the loop.
"""

from ticks import _ticks_ms, _ticks_diff

# The `system/settings` keys the two roles' ledgers live under.
KEY = "app_guard"
WALLPAPER_KEY = "wallpaper_guard"

# The kernel's crash record (native/moy_kernel/moy_crash.h), on a board that
# takes it. A run this ledger holds OPEN is mirrored into RTC memory, so a
# native fault, an abort or a watchdog names what was running; the record
# reaches Python through `last_crash` and `take_crash`. Every other tier has no
# record, and both read None.
try:
    import moy_crash as _native
except ImportError:
    _native = None

_ROLE = {KEY: 1, WALLPAPER_KEY: 2}       # moy_crash.APP, moy_crash.WALLPAPER

try:
    from binascii import crc32 as _crc32
except ImportError:  # pragma: no cover -- every target ships binascii
    _crc32 = None


def build_id():
    """The firmware build, as a proof names it: the interpreter's version
    line (a MicroPython build carries its date there) and
    `moy_ota.FIRMWARE_VERSION` (a beta stamps its build epoch into it) on
    the tiers that stage moy_ota."""
    import sys
    try:
        import moy_ota
        v = moy_ota.FIRMWARE_VERSION
    except Exception:  # noqa: BLE001 -- the host and the web stage no OTA
        v = None
    return "%s|%s" % (sys.version, v)


# The firmware build's crc32 (`build_id`), taken once a boot: every proof
# starts from it.
_build_crc = []


def _seed():
    if not _build_crc:
        _build_crc.append(_crc32(build_id().encode()))
    return _build_crc[0]


def proof(data):
    """What is about to run, as `arm` takes it: `data` (bytes naming the
    code) with the firmware build, as its length and a crc32 over both. A
    software crc, because the first hardware hash of a boot holds ~240 B of
    internal SRAM (its DMA channel) for the rest of it. None (always arm)
    without crc32 or without data."""
    if _crc32 is None or data is None:
        return None
    crc = _crc32(data, _seed()) & 0xFFFFFFFF
    return "%x-%08x" % (len(data), crc)


def proof_file(path):
    """`proof` of the bytes of the file at `path` (a script a lean load left
    in its folder, moy_carts.load), its crc taken in C a piece at a time
    (moy_fs.h's moy_fs_crc32_file): the same proof its text makes. None
    where the file does not read."""
    if _crc32 is None:
        return None
    import moy_store
    got = moy_store.crc_file(path, _seed())
    return None if got is None else "%x-%08x" % got


def cart_proof(cart, sig=None):
    """`proof` of the code `cart` is about to run: its compiled copy's
    signature where it runs from that copy (code_area), a Lua main's signed
    chunk's where one lies beside it (lua_code), else its main's text, read
    out of its folder where a lean load left it there (`proof_file`). A run
    whose proof healed before arms with no write, and its heal writes
    nothing: the guard's two settings writes are paid once per firmware and
    code. `sig`: the copy's signature, where the caller has just taken it."""
    import code_area
    if code_area.runs(cart):
        if sig is None:
            sig = code_area.signature(cart)
        return None if sig is None else proof(b"copy:%d" % sig)
    lua = cart.get("runtime") == "lua"
    path = cart.get("path") or ""
    copy = cart.get("mpy")
    if lua and copy:
        import lua_code
        sig = lua_code.tag(path + "/" + copy)
        return None if sig is None else proof(b"chunk:%d" % sig)
    import moy_carts
    src = moy_carts.src_of(cart)
    if src is None and lua and path:
        return proof_file(path + "/" + (cart.get("main") or "main.lua"))
    return None if src is None else proof(src.encode())


def last_crash():
    """The last crash the kernel recorded on this board, as a dict (`kind`,
    `task`, `id`, `role`, `what`, `reset`, `pc`, `cause`, `addr`, `bt`, `core`,
    `boot`, `uptime_ms`, `build`), or None."""
    return _native.last() if _native is not None else None


def core_dump():
    """The size in bytes of the ESP-IDF core dump the last panic wrote to the
    board's coredump partition (tools/coredump.py reads and decodes it), or
    None: no dump, no partition on this board's table, or no kernel. The
    kernel checks the dump once, at its start (moy_kernel.c's moy_kernel_dump_read)."""
    if _native is None:
        return None
    return _native.dump() or None


def clear_core_dump():
    """Erase the core dump: True once it is gone."""
    return _native is not None and bool(_native.clear_dump())


FRONT = "front"
_BY_ITSELF = [False]        # what opens now is the console's own start (`Autorun.start_front`)


def opened():
    """Somebody opened a cart or an app: a crash after this is not the boot's
    own doing (`Autorun`)."""
    if _native is not None and not _BY_ITSELF[0]:
        _native.opened()


def service_starts(pid):
    """Service `pid` starts now: a crash in its first minute is its own."""
    if _native is not None:
        _native.service(pid)


def crash_available():
    """True on a board whose kernel keeps a crash record: the Settings
    diagnostics row exists exactly there."""
    return _native is not None


def crash_lines(rec, dump=None):
    """A crash record as the Settings panel's lines (short, upper case): what
    stopped, what was running, where, and the reason, then the core dump's
    size when one is in flash. `rec` None is no crash."""
    if dump:
        return crash_lines(rec) + ["CORE DUMP %d KB IN FLASH" % ((dump + 1023) // 1024)]
    if not rec:
        return ["NO CRASH RECORDED"]
    kind = str(rec.get("kind") or "?").upper()
    who = rec.get("id")
    lines = ["%s IN %s" % (kind, str(rec.get("task") or "?").upper())]
    lines.append("%s %s" % (str(rec.get("role") or "app").upper(), who) if who
                 else "NO APP OPEN")
    lines.append("PC %08X  CAUSE %d" % (rec.get("pc") or 0, rec.get("cause") or 0))
    lines.append("ADDR %08X" % (rec.get("addr") or 0))
    lines.append("RESET %s  BOOT %d" % (str(rec.get("reset") or "?").upper(),
                                        rec.get("boot") or 0))
    lines.append("UP %d MS" % (rec.get("uptime_ms") or 0))
    if rec.get("what"):
        lines.append(str(rec["what"]).upper())
    return lines


def take_crash():
    """The crash this boot's intake took, once: what the notice banner says
    after the reboot. None on every later call, and on a clean boot."""
    return _native.take() if _native is not None else None


class CrashGuard:
    """Per-cart strike counting around a risky open.

    `store` is the persisted settings store itself (`ws.system`, a
    `moy_spine.Settings`); `key` is the role's slot in it (`KEY` or
    `WALLPAPER_KEY`). Its `set` persists, so a strike is on the card when `arm`
    returns, with no save callable to forget. `SystemStore` loads the store IN
    PLACE (#209 landing B), so the object a guard is handed at construction is
    the object the card's contents arrive in. Nothing is touched at
    construction, so a guard built before the store is even wired still
    works."""

    # Three failed opens disable it. Deliberately not two: an app can lose one
    # open to something that is not its fault (a card pulled mid-save, a
    # first-boot migration), and a kid whose app turns itself off after one bad
    # afternoon learns the wrong lesson about their own code.
    STRIKES = 3

    # Painted frames that count as "it works". A cart that drew three frames ran
    # its body, its _init, its _update and its _draw without raising.
    HEAL_FRAMES = 3
    # How long after its open a run that painted fewer counts as working.
    HEAL_MS = 2000

    def __init__(self, store, key=KEY):
        self._store = store
        self._key = key
        self._armed = None        # the id this run is holding a strike for
        self._proof = None        # what the heal records for it, or None
        self._frames = 0
        self._since = 0           # _ticks_ms of the arming

    # -- state ---------------------------------------------------------------

    def _data(self):
        """The guard's slot, decoded afresh from its row, with the parts the
        guard works on in place. A copy: nothing here changes the store until
        `_commit` writes it back.

        Tolerant of garbage: a hand-edited or half-migrated `system/settings` whose
        guard slot is not a dict is REPLACED (by the next commit), never allowed
        to raise. A corrupt guard must not be able to do what the guard exists
        to prevent."""
        d = self._store.get(self._key)
        if not isinstance(d, dict):
            d = {}
        strikes = d.get("strikes")
        if not isinstance(strikes, dict):
            d["strikes"] = {}
        return d

    def _commit(self, d):
        """Write the slot back into the rows; an arm's caller lands it on the
        medium before the cart's code runs (SystemStore.write_now)."""
        self._store.set(self._key, d)

    def strikes(self, cid):
        """Failed opens recorded against `cid`."""
        try:
            return int(self._data()["strikes"].get(str(cid), 0))
        except (TypeError, ValueError):
            return 0

    def disabled(self, cid):
        """True when `cid` has used up its strikes and must not be run."""
        return self.strikes(cid) >= self.STRIKES

    def last_open(self):
        """The id that was OPEN when the console last stopped, or None.

        Set by `arm` and cleared by the heal, so on a fresh boot a non-None
        value means the previous run of that id never reached
        `HEAL_FRAMES` -- i.e. it crashed, hung or took the board with it.

        No shell surface reads this: acting on a bad open is the strike
        COUNT's job, and it already happens without anyone naming the cart.
        What the accessor is for is the marker itself -- `arm`/`frame`/
        `forgive` maintain it, and `tests/test_user_apps.py` observes the
        arm-heal bracket through here rather than reaching into the stored
        dict's layout."""
        return self._data().get("open")

    # -- the run bracket -----------------------------------------------------

    def arm(self, cid, proof=None):
        """Record a strike against `cid` and mark it OPEN. Returns False -- and
        records nothing further -- when `cid` is already disabled.

        Called BEFORE the cart's code runs, which is the whole point: the mark
        has to survive a death the interpreter never gets to observe.

        `proof` names exactly what is about to run. When the last heal of
        `cid` recorded the same proof, the run is not bracketed at all: True,
        no strike, no write (the module docstring's "What it costs"). One
        with strikes standing is held with no new one, so its heal clears
        them.

        Re-arming the id this guard is still holding is the SAME attempt, not
        a new one: the process that armed it is alive to ask, so that run did
        not kill the board, and it has not failed either -- a failure calls
        `release`. The strike it already holds stands for both; no write."""
        cid = str(cid)
        if self.disabled(cid):
            self.release()
            return False
        self._since = _ticks_ms()
        if cid == self._armed and proof == self._proof:
            self._frames = 0
            return True
        d = self._data()
        if proof is not None:
            proven = d.get("proven")
            if isinstance(proven, dict) and proven.get(cid) == proof:
                self.release()
                if self.strikes(cid):
                    self._armed = cid
                    self._proof = proof
                return True
        d["strikes"][cid] = self.strikes(cid) + 1
        d["open"] = cid
        self._armed = cid
        self._proof = proof
        self._frames = 0
        self._commit(d)
        self._mirror(cid)
        return True

    def frame(self):
        """Count one PAINTED frame of the armed run; heal at `HEAL_FRAMES`.

        Returns True on the frame that heals (nothing reads it today; it makes
        the transition testable without inspecting the store)."""
        if self._armed is None:
            return False
        self._frames += 1
        if self._frames < self.HEAL_FRAMES:
            return False
        return self.heal()

    def due(self, cid):
        """Whether `cid` holds the arming and has for `HEAL_MS`."""
        return self._armed == cid and _ticks_diff(_ticks_ms(), self._since) >= self.HEAL_MS

    def heal(self):
        """The armed run works: clear its strikes and its OPEN mark, record its
        proof, persist. For a caller whose run has nothing left to prove after
        one frame (a static backdrop that may not be painted again for
        minutes); everyone else reaches it through `frame`."""
        cid = self._armed
        if cid is None:
            return False
        self._armed = None
        self._mirror(None)
        d = self._data()
        d["strikes"].pop(cid, None)      # forgiven wholesale, not decremented
        if d.get("open") == cid:
            d["open"] = None
        if self._proof is not None:
            proven = d.get("proven")
            if not isinstance(proven, dict):
                proven = {}
                d["proven"] = proven
            proven[cid] = self._proof
            self._proof = None
        self._commit(d)
        return True

    def release(self):
        """The run ended. Any strike it took STANDS -- an exit before the heal
        is exactly the evidence we keep. Only drops the in-RAM arming so the
        next run starts clean."""
        if self._armed is not None:
            self._mirror(None)
        self._armed = None
        self._proof = None
        self._frames = 0

    def forgive(self, cid):
        """Clear `cid`'s strikes -- re-enable a cart the owner has fixed.

        Reached from `Spine.forgive_app` / `forgive_wallpaper` when a
        code commit lands, and from `Appearance.change` on a deliberate
        wallpaper pick.

        An arming of `cid` still held in RAM is dropped with the mark it stood
        for, so the next `arm` writes a fresh one rather than reading as the
        same attempt over a store that no longer records it."""
        cid = str(cid)
        if self._armed == cid:
            self.release()
        d = self._data()
        if d["strikes"].pop(cid, None) is None and d.get("open") != cid:
            return False
        if d.get("open") == cid:
            d["open"] = None
        self._commit(d)
        return True

    def broken_ids(self):
        """Every disabled id: what the home's Make tab marks
        (`Spine.broken_cart_ids`)."""
        d = self._data()
        return sorted(k for k in d["strikes"] if self.disabled(k))

    def _mirror(self, cid):
        """The id this role holds OPEN, into the kernel's RTC memory (None
        clears it). Free: no store write, nothing the next boot reads unless
        the board died first."""
        if _native is not None:
            _native.arm(_ROLE.get(self._key, 1), cid)


class Autorun:
    """What the console starts by itself and the crashes it was in (the module
    docstring's "What the console starts by itself"), over `store` as the
    ledgers are. The row is `{"ROLE:ID": strikes}`, absent while all is well."""

    KEY = "autorun_guard"
    OFF = "autorun_off"         # the names turned off, until a person turns each on: why, in Settings
    STRIKES = 2                 # one under the crash count's three
    WINDOW_MS = 60000
    ROLES = ("service", "wallpaper", FRONT)

    def __init__(self, store):
        self._store = store
        self._read = False
        self._wall = None       # the wallpaper cart the desk runs
        self._front = None      # the front page in its first minute, named in its place
        self._struck = False    # a strike of this boot's own: its minute forgets nothing
        self.left = None        # (title, where it is turned on) of a wallpaper left off

    def read(self):
        """The crash before this boot, counted: called once the rows are
        loaded and before anything of the boot's own starts. True where it
        made a strike, which the caller lands on the medium at once."""
        if self._read or _native is None:
            return False
        self._read = True
        rec = _native.fresh()
        if not rec or not rec["id"]:
            return False
        role = rec["role"]
        if not rec["alone"] or not 0 < rec["uptime_ms"] < self.WINDOW_MS:
            if not rec["young"]:
                return False
        elif rec["id"] == str(self._store.get("front_app"))[:23]:
            # The front page, whichever way it ran (the ledger's app, a run of
            # the kernel's, the name `start_front` left), or the service of the
            # same app: the kernel names both by the app's id, and as the app
            # while it is in front. So it is a strike against both.
            self._strike(FRONT, rec["id"])
            role = "service"
        if role not in self.ROLES:
            return False
        self._strike(role, rec["id"])
        return True

    def _strike(self, role, cid):
        row = self._rows()
        k = self._name(role, cid)
        row[k] = row.get(k, 0) + 1
        self._store.set(self.KEY, row)

    def strike(self, role, cid):
        """`cid` failed in this boot, and the board stands."""
        self._struck = True
        self._strike(role, cid)

    def _rows(self):
        row = self._store.get(self.KEY)
        return dict(row) if isinstance(row, dict) else {}

    @staticmethod
    def _name(role, cid):
        return "%s:%s" % (role, str(cid)[:23])      # MOY_CRASH_ID_LEN, its end included

    def out(self, role, cid):
        """Whether `cid` is to be left off, said once: its strikes go with the
        answer, and the caller turns it off where a person turns it on."""
        if self._store.get(self.KEY) is None:
            return False
        row = self._rows()
        if row.get(self._name(role, cid), 0) < self.STRIKES:
            return False
        del row[self._name(role, cid)]
        if role == FRONT:               # its service's were asked for as the boot began
            row.pop(self._name("service", cid), None)
        if row:
            self._store.set(self.KEY, row)
        else:
            self._store.delete(self.KEY)
        self._store.set(self.OFF, self._off() + [self._name(role, cid)])
        return True

    def _off(self):
        row = self._store.get(self.OFF)
        return list(row) if isinstance(row, list) else []

    def failed(self, role, cid):
        """Whether `cid` was turned off by its strikes and nobody has turned
        it on since."""
        return self._name(role, cid) in self._off()

    def failed_front(self):
        """The front page its strikes turned off: its id's first letters, or
        None. A pick forgets it (`forgive`)."""
        for k in self._off():
            if k.startswith(FRONT + ":"):
                return k[len(FRONT) + 1:]
        return None

    def turned(self, role, cid=None):
        """A person set `cid`'s switch, or a role's one pick (no `cid`)."""
        off = self._off()
        keep = [k for k in off if k != self._name(role, cid) and (cid is not None or not k.startswith(role + ":"))]
        if keep:
            if keep != off:
                self._store.set(self.OFF, keep)
        elif off:
            self._store.delete(self.OFF)

    def owed(self):
        """Whether a strike waits for its minute (`heal`)."""
        return self._store.get(self.KEY) is not None

    def heal(self, young=()):
        """The boot stood its minute, but for the services `young`, which
        have theirs to stand. Whether one of them has a strike."""
        if self._struck:
            return False
        names = [self._name("service", cid) for cid in young]
        row = self._rows()
        keep = {k: row[k] for k in row if k in names}
        if not keep:
            self._store.delete(self.KEY)
        elif keep != row:
            self._store.set(self.KEY, keep)
        return bool(keep)

    def forgive(self, cid):
        """The person picks `cid` for the front page again."""
        row = self._rows()
        if row.pop(self._name(FRONT, cid), None) is not None:
            if row:
                self._store.set(self.KEY, row)
            else:
                self._store.delete(self.KEY)

    def backdrop(self, cid):
        """The wallpaper cart the desk runs from here on, None for none."""
        self._wall = cid
        self._named()

    def start_front(self, cid, start=None):
        """The front page `cid` from here on, None for none any more, and
        `start()`, which opens it: nobody did (`opened`)."""
        self._front = cid
        self._named()
        if start is not None:
            _BY_ITSELF[0] = True
            try:
                start()
            finally:
                _BY_ITSELF[0] = False

    def _named(self):
        if _native is not None:
            _native.backdrop(self._wall if self._front is None else self._front)


# The native spine carries this ledger too (native/moy_spine/moy_ledger.c): the
# same class over the same rows, its OPEN mirror going to the kernel's record
# through the hook it is given here. The Python twin's spine has no such class,
# so there this one stays.
try:
    from moy_spine import CrashGuard as _NativeGuard, set_mirror as _set_mirror
except ImportError:
    _NativeGuard = None
if _NativeGuard is not None:
    _set_mirror(_native.arm if _native is not None else None)
    CrashGuard = _NativeGuard
