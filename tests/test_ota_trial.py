"""An OS image tried from afar (device/moy_ota_trial.py, native/moy_kernel/
moy_trial.c): a pretend console, whole, and the power cut after every write it
makes.

`World` is a board with one app slot, the installer beside it, a card, NVS and
a channel to fetch from. What decides runs as the board runs it: the trial's
boot (moy_trial.c), the installer's install, ladder and restore (moy_install.c)
and the card's renames and checks (Trial) are the real ones; the flash, the
boot data, the card and the resets are the model's. The order
moy_trial_board.c writes in is a copy, since it is a board's alone, and a test
holds it to its source; the field installer's renames are one too.

A write is one change that lasts: a sector of boot data, an NVS commit, one
rename or remove on the card. A cut inside FAT's own rename is not modelled."""

import ctypes
import hashlib
import io
import json
import re
import sys
import types
from pathlib import Path

import pytest

import test_moy_installer as inst
from test_moy_installer import lib  # noqa: F401  (its fixture: the installer's C)
from test_ota_signing import TEST_KEYS
from runtime import net_binding as nb

ROOT = inst.ROOT
KERNEL = ROOT / "native" / "moy_kernel"
LAYOUT = "0" * 16
NONE, NEW, PENDING, VALID, INVALID, ABORTED = range(6)
ARMED, ON, BACK, KEPT, OTHER, ENDING = range(1, 7)
FELL, TIME, STORE, UNINSTALLED = range(4)
BUDGET = 9


@pytest.fixture(scope="module")
def ctrial(tmp_path_factory):
    import subprocess
    cc = inst._cc()
    if cc is None:
        pytest.skip("no C compiler")
    so = tmp_path_factory.mktemp("trial") / "trial.so"
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
                    str(KERNEL / "moy_trial.c"), "-o", str(so)], check=True)
    d = ctypes.CDLL(str(so))
    d.moy_trial_boot.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]
    d.moy_trial_due.restype = ctypes.c_bool
    return d


HAS = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
RENAME = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p)


class CardOps(ctypes.Structure):
    """moy_install.h's moy_inst_card_t."""
    _fields_ = [("ctx", ctypes.c_void_p), ("has", HAS), ("drop", HAS), ("rename", RENAME)]


class Rec(ctypes.Structure):
    _fields_ = [("ver", ctypes.c_uint8), ("phase", ctypes.c_uint8), ("why", ctypes.c_uint8),
                ("starts", ctypes.c_uint8), ("old_size", ctypes.c_uint32),
                ("old_sha", ctypes.c_uint8 * 32), ("old_elf", ctypes.c_uint8 * 32),
                ("new_elf", ctypes.c_uint8 * 32)]


# ---- images ----------------------------------------------------------------------------


class Image:
    """An OS image: `does` "runs", "crashes", "hangs", "alone" (it runs and no
    computer reaches it) or "store" (it owes the store a format step)."""

    def __init__(self, name, does="runs", **over):
        self.name, self.does = name, does
        self.elf = hashlib.sha256(name.encode()).digest()
        self.data = (b"\xe9" + bytes(31) + b"\x32\x54\xcd\xab" + bytes(140) + self.elf
                     + name.encode() * 40)
        self.text = inst.manifest(self.data, label=name, layout=over.pop("layout", LAYOUT), **over)


OLD, OLDER, CHANNEL = Image("old"), Image("older"), Image("channel")
NEXT = Image("next")
GOOD, CRASH, HANG = Image("good"), Image("crash", "crashes"), Image("hang", "hangs")
ALONE, STEP = Image("alone", "alone"), Image("step", "store")
IMAGES = {i.elf: i for i in (OLD, OLDER, CHANNEL, NEXT, GOOD, CRASH, HANG, ALONE, STEP)}


class Off(BaseException):
    """The power went."""


class Reset(BaseException):
    """The console restarted itself."""


class Files:
    """The card's update folder, as `os` and `open` have it."""

    def __init__(self, w):
        self.w = w

    def _n(self, p, there=True):
        if not self.w.card_ok:
            raise OSError(5, "EIO")
        n = p.rsplit("/", 1)[1]
        if there and n not in self.w.card:
            raise OSError(2, "ENOENT")
        return n

    def open_file(self, p, _mode):
        return io.BytesIO(self.w.card[self._n(p)])

    def stat(self, p):
        return len(self.w.card[self._n(p)])

    def statvfs(self, _p):
        if not self.w.card_ok:
            raise OSError(5, "EIO")
        return (512, 512, 0, self.w.free // 512)

    def remove(self, p):
        n = self._n(p)
        self.w.write(lambda: self.w.card.pop(n))

    def rename(self, a, b):
        a, b = self._n(a), self._n(b, False)
        assert b not in self.w.card, "FAT renames onto no file"
        self.w.write(lambda: self.w.card.__setitem__(b, self.w.card.pop(a)))


class Kernel:
    """moy_kernel's trial, over the model's NVS and boot data: the order of
    moy_trial_board.c's writes."""

    def __init__(self, w):
        self.w, self.phase, self.held, self.s = w, 0, False, 0
        self.rec = Rec()

    def _save(self):
        b = bytes(self.rec)
        self.w.write(lambda: self.w.nvs.__setitem__("trial", b))

    def begin(self, elf):
        got = self.w.nvs.get("trial")
        if got is None:
            return
        self.rec = Rec.from_buffer_copy(got)
        self.phase = self.w.ctrial.moy_trial_boot(ctypes.byref(self.rec), elf,
                                                  self.w.nvs.get("restored", 0) != 0)
        if bytes(self.rec) != got:
            self._save()
        if self.phase == ENDING:
            self._back()

    def _back(self):
        self.w.write(lambda: self.w.boot_data(NONE))        # the sector erased, then written
        self.w.write(lambda: self.w.boot_data(INVALID))
        raise Reset

    def trial(self):
        r = self.rec
        return (self.phase, r.why, r.starts, self.s, 600, self.w.nvs.get("given", 0), BUDGET, self.held)

    def trial_arm(self, elf=None, sha=None, size=0):
        if elf is None:
            self.rec, self.phase = Rec(), 0
            return self._save()
        self.w.write(lambda: self.w.nvs.pop("restored", None))
        self.rec = Rec(1, ARMED, 0, 0, size, (ctypes.c_uint8 * 32)(*sha),
                       (ctypes.c_uint8 * 32)(*self.w.slot.elf), (ctypes.c_uint8 * 32)(*elf))
        self._save()
        self.phase = ARMED

    def trial_keep(self):
        self.rec.phase = self.phase = KEPT
        self._save()
        self.held = False
        self.w.write(lambda: self.w.boot_data(NONE))
        self.w.write(lambda: self.w.boot_data(VALID))

    def trial_end(self, why):
        old = self.w.card.get("old.bin") if self.w.card_ok and "old.json" in self.w.card else None
        if old is None or hashlib.sha256(old).digest() != bytes(self.rec.old_sha):
            self.held = True
            raise OSError(2, "ENOENT")
        self.rec.why = why
        self._save()
        self._back()


class World:
    def __init__(self, lib, ctrial, cut=None, wifi=True, field=False):
        self.field = field              # an installer of before moy_install_consume
        self.lib, self.ctrial = lib, ctrial
        self.slot, self.state, self.to_slot = OLD, VALID, True
        self.nvs = {}
        self.card = {"cur.bin": OLD.data, "cur.json": OLD.text,
                     "old.bin": OLDER.data, "old.json": OLDER.text}
        self.card_ok, self.wifi, self.free = True, wifi, 64 << 20
        self.writes, self.dead = 0, False
        self.cut = cut                  # after which write the power goes; or several
        self.keeps = True               # the computer says `keep` where it reaches the image
        self.boots = []                 # each boot: the installer, or an image's name
        self.fault = False
        self.kernel = self.trial = None
        self.knows = lambda image: True     # whether an image's OS has the trial's code
        self.pending = None                 # moy_ota_health's marker: the image that asked for an update

    # -- what lasts ---------------------------------------------------------------------

    def write(self, do):
        if self.dead:
            raise Off
        do()
        self.writes += 1
        if self.writes == self.cut or isinstance(self.cut, tuple) and self.writes in self.cut:
            self.dead = True
            raise Off

    def boot_data(self, state, to_slot=True):
        self.state, self.to_slot = state, to_slot and state != NONE

    # -- the installer ------------------------------------------------------------------

    def _consume(self, previous=False):
        if self.field and previous:
            return
        if self.field:
            for a, b in (("cur", "old"), ("new", "cur")):
                for ext in (".bin", ".json"):
                    if b + ext in self.card:
                        self.write(lambda: self.card.pop(b + ext))
                    if a + ext in self.card:
                        self.write(lambda: self.card.__setitem__(b + ext, self.card.pop(a + ext)))
            return

        def step(do):
            try:
                self.write(do)
                return 0
            except Off:
                return -1

        def name(b):
            return b.decode()
        ops = CardOps(None, HAS(lambda _c, n: not self.dead and name(n) in self.card),
                      HAS(lambda _c, n: step(lambda: self.card.pop(name(n)))),
                      RENAME(lambda _c, a, b: step(
                          lambda: self.card.__setitem__(name(b), self.card.pop(name(a))))))
        (self.lib.moy_install_restored if previous else self.lib.moy_install_consume)(ctypes.byref(ops))

    def _install(self, data, text, consume):
        """moy_install_run over this world: its answer. A cut inside a callback
        makes every later one fail, and is raised once the C is back."""
        rc, want, why = inst.judge(self.lib, text)
        assert rc == 0, why
        w = self

        class Con(inst.Console):
            def _op(self, name):
                self.calls.append(name)
                return not w.dead

        con = Con(data, old=b"")
        ops = con.ops()

        def last(do):
            try:
                w.write(do)
                return 0
            except Off:
                return -1

        def boot(_c, to):
            if w.dead:
                return -1
            return last(lambda: w.boot_data(NEW if to == inst.TO_SLOT else NONE))

        def erase(_c, off, n):
            con.slot[off:off + n] = b"\xff" * n
            return last(lambda: setattr(w, "slot", None))

        def write(_c, off, b, n):
            con.slot[off:off + n] = ctypes.string_at(b, n)
            whole = con.slot_holds_image()
            return last(lambda: setattr(w, "slot", IMAGES[data[176:208]] if whole else None))

        def used(_c):
            if consume is not None and not w.dead:
                try:
                    w._consume(consume == "old")
                except Off:
                    pass

        def fresh(_c):
            return last(lambda: w.nvs.__setitem__("given", 0))

        own = [inst.BOOTF(boot), inst.ERASE(erase), inst.WRITE(write), inst.CONSUME(used),
               inst.FRESH(fresh)]
        ops.boot, ops.erase, ops.write, ops.consume, ops.fresh = own
        why = ctypes.create_string_buffer(128)
        rc = self.lib.moy_install_run(ctypes.byref(ops), ctypes.byref(want), len(data), why, len(why))
        if self.dead:
            raise Off
        assert con.violations == []
        return rc

    def _found(self, stem):
        if self.card_ok and stem + ".bin" in self.card and stem + ".json" in self.card:
            return self.card[stem + ".bin"], self.card[stem + ".json"]
        return None

    def _is(self, pair):
        """Whether the pair is one image and its manifest."""
        return json.loads(pair[1])["sha256"] == hashlib.sha256(pair[0]).hexdigest()

    def installer(self):
        """One pass of installer_main.c's loop: True where the console waits."""
        new = self._found("new")
        if new:
            rc = self._install(new[0], new[1], "new")
            if rc == inst.DONE:
                if self.nvs.get("restored"):
                    self.write(lambda: self.nvs.__setitem__("restored", 0))
                raise Reset
            assert not self._is(new)
        given = ctypes.c_int(self.nvs.get("given", 0))
        had = given.value
        to = self.lib.moy_install_settle(self.state, self.slot is not None, self.fault,
                                         ctypes.byref(given))
        if to != inst.WAIT:
            if given.value != had:
                self.write(lambda: self.nvs.__setitem__("given", given.value))
            self.write(lambda: self.boot_data(NEW))
            raise Reset
        old = self._found("old")
        tag = hashlib.sha256(old[1]).digest()[0] + 1 if old else 0
        if self.lib.moy_install_restore(to, tag, self.nvs.get("restored", 0)):
            rc = self._install(old[0], old[1], "old")
            self.write(lambda: self.nvs.__setitem__("restored", tag))
            if rc == inst.DONE:
                raise Reset
        if self.wifi and self.slot is not CHANNEL:
            assert self._install(CHANNEL.data, CHANNEL.text, None) == inst.DONE
            raise Reset
        return True

    # -- the OS ---------------------------------------------------------------------------

    def updater(self):
        return types.SimpleNamespace(
            confirmed=False, _with_sd=lambda fn: fn(), board=lambda: "guition_p4",
            keys=lambda: TEST_KEYS, installer=lambda: 3, _card_in=lambda: self.card_ok,
            version_label=lambda: self.slot.name)

    def os(self):
        """The slot's image: returns where the console goes on running it."""
        import moy_ota_trial
        me = self.slot
        self.kernel = k = Kernel(self)
        self.trial = None
        if self.knows(me):
            k.begin(me.elf)
        if me.does in ("crashes", "hangs"):
            raise Reset
        t = moy_ota_trial.Trial(self.updater(), kernel=k, files=Files(self))
        t._elf = me.elf
        if self.knows(me):
            t.settle()
            if self.pending == me.name:     # boot_check's "rolled_back"
                t.tidy()
        self.trial = t
        if k.phase == ON:
            if me.does == "store":
                k.trial_end(STORE)
            if me.does == "runs" and self.keeps:
                assert t.keep() is None
            else:
                try:
                    k.trial_end(TIME)
                except OSError:
                    pass                # held: it runs on
        elif self.state != VALID:
            self.write(lambda: self.boot_data(NONE))
            self.write(lambda: self.boot_data(VALID))
        if self.pending is not None and k.phase != ON:
            self.write(lambda: setattr(self, "pending", None))
        t._u.confirmed = self.state == VALID

    def on(self, most=60):
        """Powered until it rests: the image that runs, or None where the
        installer waits for somebody."""
        for _ in range(most):
            self.dead = False
            try:
                if self.to_slot and self.slot is not None and self.state in (NEW, PENDING, VALID):
                    if self.state != VALID:
                        self.write(lambda: self.boot_data(PENDING if self.state == NEW else ABORTED))
                    if self.state != ABORTED:
                        self.boots.append(self.slot.name)
                        self.os()
                        return self.slot
                self.boots.append("installer")
                if self.installer():
                    return None
            except Reset:
                self.fault = True
            except Off:
                self.fault = False
        raise AssertionError("it never rests: %s" % self.boots[-12:])

    def send(self, image, manifest=None):
        self.card["try.bin"], self.card["try.json"] = image.data, manifest or image.text

    def try_(self, image, manifest=None):
        """The computer's `update try` and `reboot`: why it was refused."""
        self.send(image, manifest)
        gen = self.trial.stage()
        try:
            while True:
                next(gen)
        except StopIteration as e:
            return e.value

    def update(self, image):
        """An ordinary update, as Settings makes one: the pair staged, its
        manifest last, the marker, the installer's boot; and run to rest."""
        def put(name, data):
            self.write(lambda: self.card.__setitem__(name, data))
        try:
            for name in ("new.json", "new.bin"):
                if name in self.card:
                    self.write(lambda: self.card.pop(name))
            put("new.bin", image.data)
            put("new.json", image.text)
            self.write(lambda: setattr(self, "pending", self.slot.name))
            self.write(lambda: self.boot_data(NONE))
        except Off:
            self.fault = False
        return self.on()

    def settled(self):
        """A console with nothing to put right: what runs is confirmed, whole
        and signed under `cur`."""
        assert self.state == VALID
        assert self.card["cur.bin"] == self.slot.data and self.card["cur.json"] == self.slot.text
        assert "new.json" not in self.card


@pytest.fixture(params=["installer", "field-installer"])
def world(lib, ctrial, monkeypatch, request):  # noqa: F811
    """Over this tree's installer, and over the one consoles got before
    `moy_install_consume`: an OS update does not replace it."""
    net = types.SimpleNamespace(
        ota_judge=nb.ota_judge, ota_layout=lambda: LAYOUT, ota_c6_version=lambda: 1,
        ota_installer_current=lambda size, sha: sha == "11")
    monkeypatch.setitem(sys.modules, "moy_net", net)
    for name in ("moy_ota_trial", "moy_ota_card"):
        sys.modules.pop(name, None)
    import moy_ota_trial  # noqa: F401  (over this net)

    def make(cut=None, wifi=True):
        w = World(lib, ctrial, wifi=wifi, field=request.param != "installer")

        def boot(_none):
            w.write(lambda: w.boot_data(NONE))
        net.ota_installer_boot = boot
        assert w.on() is OLD
        w.writes, w.cut, w.boots = 0, cut, []
        return w
    yield make
    for name in ("moy_ota_trial", "moy_ota_card"):
        sys.modules.pop(name, None)


def attempt(w, image):
    """An image sent, tried and run until the console rests."""
    try:
        why = w.try_(image)
        assert why is None, why
    except Off:
        w.fault = False
    return w.on()


# ---- the whole way ------------------------------------------------------------------------


def test_an_image_the_computer_keeps_stays(world):
    w = world()
    assert attempt(w, GOOD) is GOOD
    w.settled()
    assert w.boots == ["installer", "good"]
    assert w.card["old.bin"] == OLD.data
    w.boots = []
    assert w.on() is GOOD and w.boots == ["good"]


@pytest.mark.parametrize("image,boots", [
    (ALONE, ["installer", "alone", "installer", "old"]),
    (STEP, ["installer", "step", "installer", "old"]),
    (CRASH, ["installer"] + ["crash", "installer"] * 4 + ["old"]),
    (HANG, ["installer"] + ["hang", "installer"] * 4 + ["old"])])
def test_an_image_that_fails_its_trial_goes_back_with_no_network(world, image, boots):
    """The table's first row, and the three bad images: the card alone."""
    w = world(wifi=False)
    assert attempt(w, image) is OLD
    assert w.boots == boots
    w.settled()
    assert w.kernel.phase == BACK
    assert w.kernel.rec.why == {ALONE: TIME, STEP: STORE}.get(image, FELL)


def _writes(world, image, **kw):
    w = world(**kw)
    attempt(w, image)
    return w.writes


def _went_well(w, image, ran):
    """Where one cut may leave a console: the old image, or the good one kept,
    in order, and the next trial goes as if nothing had happened."""
    assert ran in ((OLD, GOOD) if image is GOOD else (OLD,)), w.boots
    w.settled()
    w.cut = None
    assert attempt(w, ALONE) is ran
    w.settled()


@pytest.mark.parametrize("image", [GOOD, ALONE, STEP], ids=lambda i: i.name)
def test_the_power_cut_after_any_write(world, image):
    """Rows 2, 3, 4 and 5 for an image that starts: it finishes the installer's
    renaming, so its previous image is always there to go back to."""
    for k in range(1, _writes(world, image, wifi=False) + 1):
        w = world(cut=k, wifi=False)
        _went_well(w, image, attempt(w, image))


@pytest.mark.parametrize("image", [CRASH, HANG], ids=lambda i: i.name)
def test_the_power_cut_after_any_write_of_an_image_that_never_starts(world, image):
    """Row 5: no cut costs the previous image. With a field installer one
    inside its renaming can, and then the channel's is fetched."""
    lost = 0
    for k in range(1, _writes(world, image) + 1):
        w = world(cut=k)
        ran = attempt(w, image)
        if ran is CHANNEL:
            lost += 1
            assert w.field
            assert w.state == VALID and w.kernel.phase == OTHER
        else:
            _went_well(w, image, ran)
    assert lost <= 5


def _answer(gen):
    try:
        while True:
            next(gen)
    except StopIteration as e:
        return e.value


def _lost_and_found(w):
    """The version that runs on says plainly that it does; `back` asks for the
    old one, takes it from the computer and goes back; or `keep` keeps it."""
    w.cut = None
    assert w.trial.words() == "New version, not confirmed: the old one cannot be put back"
    said = w.trial.status()
    assert "It runs on until it is kept (`update keep`)" in said and "old=0" in said
    assert "send its signed pair" in _answer(w.trial.back()) and w.slot is ALONE
    w.card["was.bin"], w.card["was.json"] = OLDER.data, OLDER.text
    assert "send its signed pair" in _answer(w.trial.back()), "a whole pair, and not the one before it"
    w.card["was.bin"], w.card["was.json"] = OLD.data, OLD.text
    with pytest.raises(Reset):
        _answer(w.trial.back())
    w.fault = True
    assert w.on() is OLD
    w.settled()
    assert w.kernel.rec.why == 4 and "it was sent back" in w.trial.status()


def test_two_cuts_never_strand_a_console(world):
    n, held = _writes(world, ALONE, wifi=False), 0
    for a in range(1, n + 1):
        for b in range(a + 1, a + 14):
            w = world(cut=(a, b), wifi=False)
            if attempt(w, ALONE) is OLD:
                w.settled()
                continue
            # A field installer: the first cut inside the installer's renaming, the second before
            # the image could finish it: the previous image is lost, and the
            # one that runs stays and says so.
            assert w.field, "this tree's installer loses nothing"
            assert w.slot is ALONE and w.kernel.held and b - a <= 2, (a, b, w.boots)
            assert "old.json" not in w.card or "old.bin" not in w.card
            _lost_and_found(w)
            held += 1
    assert held <= 6


def test_a_cut_while_the_computer_copies_leaves_nothing_to_install(world):
    """Row 2: the manifest comes last, and half an image is refused."""
    w = world()
    w.card["try.bin"] = GOOD.data[:300]
    assert w.on() is OLD
    assert "no update/try.json" in _why(w)
    w.card["try.json"] = GOOD.text
    assert "send it again" in _why(w)
    assert w.writes == 0


def _why(w):
    gen = w.trial.stage()
    try:
        while True:
            next(gen)
    except StopIteration as e:
        return e.value


def test_back_ends_a_trial_at_once(world):
    w = world(wifi=False)
    assert "no version is on trial" == _answer(w.trial.back())
    assert w.try_(GOOD) is None
    end, Kernel.trial_end = Kernel.trial_end, lambda self, why: None
    w.keeps = False
    try:
        assert w.on() is GOOD
    finally:
        Kernel.trial_end = end
    assert "`update back` first" in w.try_(ALONE)
    with pytest.raises(Reset):
        _answer(w.trial.back())
    assert w.on() is OLD
    w.settled()


# ---- the power cut while an image is on trial -----------------------------------------------


@pytest.mark.parametrize("cuts,ran", [(9, GOOD), (10, OLD)])
def test_a_trial_starts_again_after_nine_power_cuts_and_no_more(world, cuts, ran):
    """Row 6: each start has its ten minutes; the count is the installer's, in
    NVS, and `update status` says both."""
    w = world(wifi=False)
    assert w.try_(GOOD) is None
    end, w.keeps = Kernel.trial_end, False
    seen = []

    def off(self, why):
        seen.append(self.trial()[2:7])
        if len(seen) <= cuts:
            raise Off
        self.w.keeps = True
        w.trial.keep()
    Kernel.trial_end = off
    try:
        assert w.on() is ran
    finally:
        Kernel.trial_end = end
    assert [(s[0], s[3], s[4]) for s in seen][:3] == [(1, 0, 9), (2, 1, 9), (3, 2, 9)]
    assert len(seen) == 10
    w.settled()


def test_status_says_the_starts_and_the_minutes_used(world):
    w = world()
    w.keeps = False
    w.card_ok = True
    assert w.try_(GOOD) is None
    Kernel_end, Kernel.trial_end = Kernel.trial_end, lambda self, why: None
    try:
        w.on()
    finally:
        Kernel.trial_end = Kernel_end
    w.kernel.s = 185
    w.nvs["given"] = 4
    said = w.trial.status()
    assert ("New version on trial, back to the old one in 7 minutes. "
            "Start 1, 4 of the 9 its restarts may cost; 3 of 10 minutes used.") in said
    assert re.search(r"UPDATE trial=on why=0 starts=1 spent=4/9 s=185/600 held=0 old=1 elf=%s copy=cur "
                     r"free=\d+ label=good\n" % GOOD.elf.hex()[:16], said)


# ---- the card fails -----------------------------------------------------------------------------


def test_a_card_that_does_not_read_beforehand_refuses_the_trial(world):
    """Row 7."""
    w = world()
    w.send(GOOD)
    w.card_ok = False
    assert _why(w) == "the card is out, or its store is not the one in use"
    w.trial._u._card_in = lambda: True          # it is in, and fails
    assert "no update/try.json" in _why(w)
    assert w.writes == 0


def _card_fails_in_the_trial(w, image):
    assert w.try_(image) is None
    begin = Kernel.begin

    def fails(self, elf):
        self.w.card_ok = self.w.slot is not image
        begin(self, elf)
    Kernel.begin = fails
    try:
        return w.on()
    finally:
        Kernel.begin = begin


def test_an_image_that_runs_stays_where_the_card_failed(world):
    """Row 8: unconfirmed, with a word for the screen, until a restart finds
    the card again; and the computer can still keep it."""
    w = world()
    assert _card_fails_in_the_trial(w, ALONE) is ALONE
    assert w.state == PENDING and w.kernel.held
    assert w.trial.words() == "New version, not confirmed: the old one cannot be put back"
    assert "held=1" in w.trial.status()
    w.card_ok, w.fault = True, False
    assert w.on() is OLD
    w.settled()

    w = world()
    assert _card_fails_in_the_trial(w, ALONE) is ALONE
    assert w.trial.keep() is None and w.state == VALID and w.trial.words() is None


def test_a_crashing_image_and_a_failed_card_take_the_channel_s(world):
    """Rows 8 and 9: over the network where there is one, else somebody has to
    go there."""
    w = world()
    assert _card_fails_in_the_trial(w, CRASH) is CHANNEL
    assert w.state == VALID
    w = world(wifi=False)
    assert _card_fails_in_the_trial(w, CRASH) is None


# ---- the names, by themselves ---------------------------------------------------------------------


@pytest.mark.parametrize("images", [CRASH, HANG, ALONE], ids=lambda i: i.name)
def test_any_two_cuts_of_a_bad_image_end_on_the_old_one(world, images):
    """This tree's installer: whatever the image does, and wherever the power
    goes twice, the version before it comes back from the card alone."""
    if world(wifi=False).field:
        pytest.skip("a field installer can lose it: the tests above")
    for a in range(1, _writes(world, images, wifi=False) + 1):
        for b in range(a + 1, a + 14):
            w = world(cut=(a, b), wifi=False)
            assert attempt(w, images) is OLD, (a, b, w.boots)
            w.settled()


def test_names_moved_from_anywhere_a_cut_left_them(world):
    """moy_install_consume run again after a cut at each step, and a third
    time: the same two pairs, whole."""
    for k in range(1, 7):
        w = world()
        if w.field:
            pytest.skip("the shared body's")
        w.card.update({"new.bin": GOOD.data, "new.json": GOOD.text})
        w.writes, w.cut = 0, k
        w._consume()
        w.dead, w.cut = False, None
        w._consume()
        w._consume()
        assert w.card == {"old.bin": OLD.data, "old.json": OLD.text,
                          "cur.bin": GOOD.data, "cur.json": GOOD.text}, k


def test_half_a_new_pair_never_becomes_the_previous_one(world):
    """`cur.bin` with no `cur.json` is an image a cut left there: the next
    install replaces it, and the previous pair stays."""
    w = world()
    if w.field:
        pytest.skip("the shared body's")
    w.card = {"old.bin": OLD.data, "old.json": OLD.text, "cur.bin": ALONE.data,
              "new.bin": GOOD.data, "new.json": GOOD.text}
    w._consume()
    assert w.card["old.bin"] == OLD.data and w.card["cur.bin"] == GOOD.data


# ---- the first trap: `cur` is the bad image after going back ----------------------------------------


def test_after_going_back_the_running_image_is_cur_again(world):
    """A field installer writes `old` back and renames nothing: left so, the
    next update would save the bad image as the one to go back to."""
    w = world()
    Trial = sys.modules["moy_ota_trial"].Trial
    settle, Trial.settle = Trial.settle, lambda self: None
    try:
        assert attempt(w, ALONE) is OLD
        if w.field:
            assert w.card["cur.bin"] == ALONE.data and w.card["old.bin"] == OLD.data
        # `try` alone puts it right too, by what the files hold
        assert attempt(w, HANG) is OLD
        if w.field:
            assert w.card["old.bin"] == OLD.data
    finally:
        Trial.settle = settle
    assert w.on() is OLD
    w.settled()
    assert attempt(w, GOOD) is GOOD and w.card["old.bin"] == OLD.data


RUNS = [(CRASH, OLD), (GOOD, GOOD), (HANG, GOOD), (CRASH, GOOD), (NEXT, NEXT), (HANG, NEXT)]


@pytest.mark.parametrize("knows", [lambda i: True, lambda i: False, lambda i: i is not OLD],
                         ids=["new-os", "old-os", "old-os-then-new"])
def test_ordinary_updates_that_fail_land_on_a_version_that_ran(world, knows):
    """No trial and no power cut: updates from Settings, some of them bad,
    twice in a row too. Only an old OS over a field installer still gets it
    wrong, at the second failure in a row."""
    w = world(wifi=False)
    w.knows = knows
    for image, ran in RUNS:
        got = w.update(image)
        if w.field and not knows(ran) and got is not ran:
            # Written back: the bad one, saved as the good. With no network it waits.
            assert image is CRASH and got is None and w.boots.count("hang") > 4, w.boots
            return
        assert got is ran, (image.name, w.boots[-8:])
        if not w.field or knows(ran):
            w.settled()
    assert not w.field or knows(GOOD)


def test_two_bad_updates_in_a_row_with_the_power_cut_anywhere(world):
    """The first failure's way back cut after every write, then a second one."""
    w = world(wifi=False)
    w.update(CRASH)
    for k in range(1, w.writes + 1):
        w = world(cut=k, wifi=False)
        got = w.update(CRASH)
        if got is not OLD:
            assert w.field and got is None, (k, w.boots)        # the renames of row 5
            continue
        w.cut = None
        assert w.update(HANG) is OLD, (k, w.boots)
        assert w.update(GOOD) is GOOD and w.update(CRASH) is GOOD, k


def test_a_cut_way_back_heals_with_no_help_from_the_os(world):
    """moy_install_restored stopped after every step, and the next install's
    renames after it: the good image is the one to go back to."""
    if world().field:
        pytest.skip("the shared body's")
    for k in range(1, 5):
        w = world()
        w.card = {"cur.bin": CRASH.data, "cur.json": CRASH.text,
                  "old.bin": OLD.data, "old.json": OLD.text}
        w.writes, w.cut = 0, k
        w._consume(previous=True)
        w.dead, w.cut = False, None
        w.card.update({"new.bin": GOOD.data, "new.json": GOOD.text})
        w._consume()
        assert w.card["old.bin"] == OLD.data and w.card["old.json"] == OLD.text, k
        assert w.card["cur.bin"] == GOOD.data and w.card["cur.json"] == GOOD.text


def test_a_card_without_the_running_image_takes_it_from_the_computer(world):
    w = world()
    for n in list(w.card):
        del w.card[n]
    assert "update/was.bin" in w.try_(GOOD)
    assert w.writes == 0
    w.card["was.bin"], w.card["was.json"] = OLD.data, OLD.text
    assert attempt(w, ALONE) is OLD
    w.settled()


# ---- the second trap: the store's format ----------------------------------------------------------


@pytest.fixture
def store(tmp_path, monkeypatch):
    from runtime import moy_seed
    root = str(tmp_path / "carts")
    (tmp_path / "carts" / "system").mkdir(parents=True)
    moy_seed._save_store_version(root, 1, moy_seed.RETIRED_GEN)
    ends = []
    k = types.ModuleType("moy_kernel")
    k.phase, k.fails = ON, False
    k.trial = lambda: (k.phase, 0, 1, 5, 600, 0, 9, False)

    def end(why):
        ends.append(why)
        if k.fails:
            raise OSError(2, "ENOENT")
        raise Reset
    k.trial_end = end
    monkeypatch.setitem(sys.modules, "moy_kernel", k)
    monkeypatch.setattr(moy_seed, "step_store", lambda *a, **kw: ends.append("stepped") or
                        (moy_seed.STORE_FORMAT, moy_seed.RETIRED_GEN))
    return types.SimpleNamespace(seed=moy_seed, root=root, k=k, ends=ends)


def test_an_image_on_trial_changes_no_store_s_format_and_goes_back(store):
    with pytest.raises(Reset):
        store.seed.sweep_store(store.root)
    assert store.ends == [STORE]
    store.k.fails = True                        # it cannot go back: the store stays as it is
    assert store.seed.sweep_store(store.root) == 0
    assert store.ends == [STORE, STORE]
    assert store.seed.load_store_version(store.root)[0] == 1


def test_a_kept_image_steps_the_store_as_ever(store):
    store.k.phase = KEPT
    store.seed.sweep_store(store.root)
    assert store.ends == ["stepped"]


def test_a_trial_with_the_store_in_its_own_format_starts(store):
    store.seed._save_store_version(store.root, store.seed.STORE_FORMAT, store.seed.RETIRED_GEN)
    store.seed.sweep_store(store.root)
    assert store.ends == []


RETIRED = "moybyte.moy_night.moy"       # a seed that no longer ships


def _start(store, phase):
    """One start of this image: the door, the scan, the seed. The shelf's folders."""
    from runtime import moy_catalogue
    store.k.phase = phase
    store.seed.sweep_store(store.root)
    shelf = moy_catalogue.seed([], store.root, moy_catalogue.catalogue(store.root))
    return [e["path"].rsplit("/", 1)[-1] for e in shelf]


def _old_seeds(store):
    """What the image before writes: its seed, and nothing of a newer stamp."""
    d = Path(store.root) / RETIRED
    d.mkdir(exist_ok=True)
    (d / "main.py").write_text("def _draw():\n    cls(0)\n")
    (d / "manifest.json").write_text('{"title": "Moy Night", "main": "main.py"}')


def test_a_retired_seed_s_folder_goes_once_the_version_is_kept(store):
    """On trial the store is left as the old image seeded it; it goes back,
    and the next update that is kept takes the folder and the stamp on."""
    gen = store.seed.RETIRED_GEN - 1
    store.seed._save_store_version(store.root, store.seed.STORE_FORMAT, gen)
    _old_seeds(store)
    assert _start(store, ON) == [RETIRED]
    assert store.seed.load_store_version(store.root) == (store.seed.STORE_FORMAT, gen)
    _old_seeds(store)                           # back on the old image
    assert _start(store, ON) == [RETIRED]       # updated again
    assert _start(store, KEPT) == []
    assert not (Path(store.root) / RETIRED).exists()
    assert store.seed.load_retired_version(store.root) == store.seed.RETIRED_GEN
    assert store.ends == [], "no trial ended over it"


def test_a_folder_an_older_image_seeded_after_the_sweep_goes_too(store):
    """The old image put back by cable seeds its cart under this stamp."""
    store.seed._save_store_version(store.root, store.seed.STORE_FORMAT, store.seed.RETIRED_GEN)
    _old_seeds(store)
    assert _start(store, KEPT) == []
    assert not (Path(store.root) / RETIRED).exists()


def test_a_start_with_no_retired_folder_asks_nothing_more_of_the_store(store, monkeypatch):
    store.seed._save_store_version(store.root, store.seed.STORE_FORMAT, store.seed.RETIRED_GEN)
    def asked(*a):
        raise AssertionError("a read a warm start does not need")
    monkeypatch.setattr(store.seed, "load_store_version", asked)
    monkeypatch.setattr(store.seed, "_on_trial", asked)
    assert store.seed.drop_retired(store.root, ["moybyte.files.moy", "user.mine.moy"]) == []


# ---- what `try` refuses -------------------------------------------------------------------------------


@pytest.mark.parametrize("over,why", [
    ({"layout": "1" * 16}, "another partition table"),
    ({"installer": {"size": 9, "sha256": "22"}}, "another installer"),
    ({"c6": {"version": 2, "size": 9, "sha256": "22"}}, "newer radio firmware"),
    ({"board": "tdeck"}, ""),
    ({"size": 1}, "send it again")])
def test_try_refuses_and_changes_nothing(world, over, why):
    w = world()
    m = json.loads(GOOD.text)
    m.update(over)
    m.pop("sig")
    layout = m.pop("layout")
    got = w.try_(GOOD, inst.manifest(GOOD.data, **dict(m, layout=layout)))
    assert got and why in got, got
    assert w.writes == 0 and w.on() is OLD


def test_try_takes_the_installer_and_radio_the_console_has(world):
    w = world()
    text = inst.manifest(GOOD.data, layout=LAYOUT, installer={"size": 9, "sha256": "11"},
                         c6={"version": 1, "size": 9, "sha256": "22"})
    assert w.try_(GOOD, text) is None


def test_try_refuses_an_unsigned_image_the_running_one_and_a_second_trial(world):
    w = world()
    m = json.loads(GOOD.text)
    m.pop("sig")
    assert w.try_(GOOD, json.dumps(m).encode())
    assert w.try_(OLD) == "that version runs already"
    w.free = 1000
    assert w.try_(GOOD) == "the card is full"
    w.free = 64 << 20
    w.trial._u.confirmed = False
    assert "not settled yet" in w.try_(GOOD)
    w.kernel.phase = ON
    assert "on trial already" in w.try_(GOOD)
    assert w.writes == 0


def test_a_board_that_refuses_the_installer_s_boot_is_left_as_it_was(world):
    w = world()

    def no(_none):
        raise OSError(5, "EIO")
    sys.modules["moy_net"].ota_installer_boot = no
    assert "did not take it" in w.try_(GOOD)
    assert w.on() is OLD
    w.settled()
    assert w.kernel.phase == 0


# ---- who is told --------------------------------------------------------------------------------------


def _shown(ws):
    from ui_said import said
    with said() as got:
        ws.mark_dirty()
        ws.frame(0.016)
    return " ".join(str(g[1]) for g in got if g[0] == "label")


def test_only_settings_and_the_update_screen_say_a_trial_runs(tmp_path):
    from runtime import host_app
    from test_ota_health import _StubUpdater
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(800, 480))
    ws.updater = _StubUpdater()
    t = types.SimpleNamespace(live=True, n=7)
    t.left = lambda: t.n
    t.words = lambda: "New version on trial, back to the old one in %d minutes" % t.n if t.live else None
    ws.updater.trial, ws.c6_updater = t, object()
    for _ in range(3):
        assert "trial" not in _shown(ws)
    assert ws.notice_up is None
    ws.open_settings()
    _shown(ws)
    rows = ws.settings_layer._rows
    assert ("sub", "On trial") in [r for r in rows.last["secs"] if r[0] == ("id", "updates")][0]
    assert rows.got["trial"] == "New version on trial, back to the old one in 7 minutes"
    for opens in (ws.update_ui.open_update, ws.update_ui.open_update_online, ws.update_ui.open_update_c6):
        opens()
        assert ws.update_ui._upd_phase == "trial"
        assert "NEW VERSION ON TRIAL" in _shown(ws)
    assert not ws.update_ui.moved()
    t.n = 6
    assert ws.update_ui.moved(), "the minutes move with nobody there"
    assert "in 6 minutes." in _shown(ws)
    t.n = 0
    assert "NEW VERSION, NOT CONFIRMED" in _shown(ws)
    t.live = False
    assert "NEW VERSION KEPT" in _shown(ws)
    t.live, t.n = True, 5
    ws.home.go_home()
    ws.home.launch_named(next(c["title"] for c in ws.carts.all if c.get("type") == "game"))
    for _ in range(3):
        assert "trial" not in _shown(ws).lower()


VM_SCRIPT = r'''
import sys, json
sys.path[:0] = [@TREE@, @DEVICE@]
import moy_input as I
import moybyte
moybyte.bind(I.HostInputTable())
import moy_net, sh_door, moy_ota_card, moy_ota_trial

KEYS, ELF, DIR = @KEYS@, bytes.fromhex(@ELF@), @DIR@
moy_net = moy_ota_trial.moy_net


class Net:
    ota_judge = staticmethod(moy_net.ota_judge)
    ota_layout = staticmethod(lambda: "0" * 16)
    ota_installer_boot = staticmethod(lambda none: print("INSTALLER", none))
    ota_c6_version = staticmethod(lambda: None)


moy_ota_trial.moy_net = moy_ota_card.moy_net = Net


class K:
    phase = 0

    def trial(self):
        return (self.phase, 0, 1, 61, 600, 1, 9, False)

    def trial_arm(self, elf, sha, size):
        print("ARMED", elf.hex()[:8], sha.hex()[:8], size)

    def trial_keep(self):
        print("KEPT")


class U:
    confirmed, trial = True, None
    keys = staticmethod(lambda: KEYS)
    board = staticmethod(lambda: "guition_p4")
    installer = staticmethod(lambda: 3)
    _card_in = staticmethod(lambda: True)
    _with_sd = staticmethod(lambda fn: fn())
    version_label = staticmethod(lambda: "v 9")


class IO:
    def __init__(self):
        self.fds = {1: b"", 2: b""}

    def write(self, fd, data):
        self.fds[fd] += bytes(data)
        return len(data)


class WS:
    wm = cart = netplay = None
    updater = U()


def role(*words):
    io = IO()
    d = sh_door.ShellDoor(WS, io)
    r = d(b"role\x00t\x00" + b"\x00".join(w.encode() for w in words))
    n = 0
    while r == sh_door.RUNNING and n < 1000:
        r = d(b"step\x00t")
        n += 1
    print("END", r, io.fds[1].decode(), io.fds[2].decode())


role("update")
k = K()
t = WS.updater.trial = moy_ota_trial.Trial(WS.updater, kernel=k)
t.dir, t._elf = DIR, ELF
t.settle()
role("update", "try")
role("update", "try")
role("update", "keep")
import os
for a, b in (("cur", "old"), ("new", "cur")):       # the installer's part
    for ext in (".bin", ".json"):
        os.rename(DIR + "/" + a + ext, DIR + "/" + b + ext)
k.phase, t.live, t._elf = 2, True, bytes.fromhex(@NEXT@)
role("update")
role("update", "keep")
role("update", "what")
'''


def test_the_verbs_run_on_the_vm(tmp_path):
    from unix_mp import require_unix_mp, runtime_tree
    import subprocess
    exe = require_unix_mp("moy_input", "moy_log", "moy_guard", "moy_net", why="`update` under MicroPython")
    card = tmp_path / "update"
    card.mkdir()
    for name, im in (("old", OLD), ("cur", ALONE), ("try", GOOD)):
        (card / (name + ".bin")).write_bytes(im.data)
        (card / (name + ".json")).write_bytes(im.text)
    script = tmp_path / "vm.py"
    text = VM_SCRIPT
    for k, v in (
            ("TREE", runtime_tree()), ("DEVICE", str(ROOT / "device")), ("KEYS", TEST_KEYS),
            ("ELF", OLD.elf.hex()), ("NEXT", GOOD.elf.hex()), ("DIR", str(card))):
        text = text.replace("@%s@" % k, repr(v))
    script.write_text(text)
    done = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    out = done.stdout
    assert done.returncode == 0, out + done.stderr
    assert "END 1  update: this console has none" in out, out
    assert "ARMED %s %s %d\nINSTALLER None\nEND 0 ready: `reboot` installs it, on trial" % (
        GOOD.elf.hex()[:8], hashlib.sha256(OLD.data).hexdigest()[:8], len(OLD.data)) in out, out
    assert "END 1  update: there is no update/try.json" in out, out
    assert "END 1  update: no version is on trial" in out, out
    assert "in 9 minutes. Start 1, 1 of the 9 its restarts may cost; 1 of 10 minutes used." in out, out
    assert "copy=cur" in out and "label=v_9" in out and "KEPT\nEND 0 kept" in out and "END 2 " in out, out
    assert sorted(p.name for p in card.iterdir()) == ["cur.bin", "cur.json", "old.bin", "old.json"]
    assert (card / "old.bin").read_bytes() == OLD.data and (card / "cur.bin").read_bytes() == GOOD.data


# ---- the copies this model keeps ------------------------------------------------------------------------


def _body(path, name):
    text = (ROOT / path).read_text()
    text = text[re.search(r"^[\w ]+\b%s\([^;{]*\) \{" % name, text, re.M).start():]
    return text[:text.index("\n}\n")]


def test_the_installer_leaves_the_names_to_moy_install():
    consume = _body("native/moy_installer/app/main/installer_card.c", "card_consume")
    assert "moy_install_consume(&ops)" in consume
    keep = _body("native/moy_installer/app/main/installer_main.c", "src_consume")
    assert "card_consume(s_src.previous)" in keep
    assert "moy_install_restored(&ops)" in consume


def test_the_board_writes_in_the_model_s_order():
    path = "native/moy_kernel/moy_trial_board.c"
    end = _body(path, "moy_trial_end")
    assert end.index("old_reads()") < end.index("rec_write()") < end.index("go_back()")
    keep = _body(path, "moy_trial_keep")
    assert keep.index("rec_write()") < keep.index("esp_ota_mark_app_valid_cancel_rollback()")
    arm = _body(path, "moy_trial_arm")
    assert arm.index("MOY_INSTALLER_RESTORED") < arm.index("rec_write()")
    begin = _body(path, "moy_trial_begin")
    assert begin.index("rec_write()") < begin.index("go_back()") < begin.index("moy_task_spawn")
    loop = _body("native/moy_kernel/moy_loop_board.c", "b_healthy")
    assert loop.index("moy_trial_on()") < loop.index("esp_ota_mark_app_valid_cancel_rollback()")


def test_the_trial_counts_as_the_installer_s_ladder_does(ctrial):
    text = (KERNEL / "moy_trial.h").read_text()
    assert int(re.search(r"MOY_TRIAL_BUDGET (\d+)", text)[1]) == inst.RETRIES * inst.FAULT == BUDGET
    assert not ctrial.moy_trial_due(599) and ctrial.moy_trial_due(600)


def test_only_a_board_with_an_installer_carries_the_trial(tmp_path):
    """The headless boards have nothing to write an image back with: no code of
    a trial, and none of the computers a person at a screen lets in."""
    from tools import board_config
    has = {}
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        board = tmp_path / toml.parent.name
        board.mkdir()
        (board / "board.toml").write_text(toml.read_text())
        board_config.stage_native(board, quiet=True)
        cmake = board / "native" / ".staged" / "micropython.cmake"
        if not cmake.exists():          # the browser: no image, no native module
            continue
        staged = cmake.read_text()
        has[toml.parent.name] = "MOY_TRIAL=1" in staged
        assert staged.count("MOY_TRIAL=1") in (0, 2), "the compiler's and the qstr scan's"
        assert has[toml.parent.name] == ("[installer]" in toml.read_text().splitlines())
        if not has[toml.parent.name]:
            assert "ssh_computers" not in toml.read_text()
    assert {b for b, t in has.items() if not t} == {"esp32c3_zero", "seeed_xiao_esp32s3_zero"}
