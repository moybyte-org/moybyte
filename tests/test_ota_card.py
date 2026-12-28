"""Ordinary OS updates on a console with an installer, some of them bad
(device/moy_ota_card.py): a pretend console with one app slot, a card and NVS.

What decides runs as a board runs it: the installer's install, ladder and
restore and its renames (native/moy_installer/moy_install.c), CardImages, and
the kernel's boot decision, crash count and recovery floor's wait
(native/moy_kernel's moy_crash.c and moy_recovery.c).
The flash, the boot data, the card and the resets are the model's, and so are
the renames of the installers in the field, from before moy_install_consume and
the note to the recovery floor.
The power can be cut after any write: a sector of boot data, an NVS commit, one
rename or remove on the card."""

import ctypes
import hashlib
import io
import re
import sys
import types

import pytest

import test_moy_installer as inst
import test_moy_kernel as kern
from test_moy_installer import lib  # noqa: F401  (its fixture: the installer's C)
from test_ota_signing import TEST_KEYS
from runtime import net_binding as nb

NONE, NEW, PENDING, VALID, INVALID, ABORTED = range(6)


# How an image fails at every start: before the kernel is up, by a crash the
# kernel counts, or by a console that does not start (a panel's bus refused),
# which restarts into the recovery floor.
EARLY, CRASH, CONSOLE = "early", "crash", "console"
WAYS = [EARLY, CRASH, CONSOLE]


class Image:
    """An OS image; `bad`: how it fails at every start."""

    def __init__(self, name, bad=False):
        self.name, self.bad = name, bad
        self.elf = hashlib.sha256(name.encode()).digest()
        self.data = (b"\xe9" + bytes(31) + b"\x32\x54\xcd\xab" + bytes(140) + self.elf
                     + name.encode() * 40)
        self.text = inst.manifest(self.data, label=name)


OLDER, OLD, GOOD, NEXT, CHANNEL = (Image(n) for n in ("older", "first", "good1", "good2", "channel"))
BAD, WORSE = Image("bad", CRASH), Image("worse", CRASH)
IMAGES = {i.elf: i for i in (OLDER, OLD, GOOD, NEXT, CHANNEL, BAD, WORSE)}


HAS = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
RENAME = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p)


class CardOps(ctypes.Structure):
    """moy_install.h's moy_inst_card_t."""
    _fields_ = [("ctx", ctypes.c_void_p), ("has", HAS), ("drop", HAS), ("rename", RENAME)]


class Off(BaseException):
    """The power went."""


class Reset(BaseException):
    """The console restarted itself."""


class Floor(BaseException):
    """The recovery floor stands, waiting for somebody."""


class Files:
    """The card's update folder, as `os` and `open` have it."""

    def __init__(self, w):
        self.w = w

    def _n(self, p):
        n = p.rsplit("/", 1)[1]
        if n not in self.w.card:
            raise OSError(2, "ENOENT")
        return n

    def open_file(self, p, _mode):
        return io.BytesIO(self.w.card[self._n(p)])

    def stat(self, p):
        return len(self.w.card[self._n(p)])

    def remove(self, p):
        n = self._n(p)
        self.w.write(lambda: self.w.card.pop(n))

    def rename(self, a, b):
        a, b = self._n(a), b.rsplit("/", 1)[1]
        assert b not in self.w.card, "FAT renames onto no file"
        self.w.write(lambda: self.w.card.__setitem__(b, self.w.card.pop(a)))


class World:
    def __init__(self, lib, cut=None, knows=lambda image: True, field=False, wifi=False):
        self.field, self.wifi = field, wifi     # an installer from before moy_install_consume
        self.lib, self.knows = lib, knows       # `knows`: whether an image's OS has CardImages
        self.slot, self.state, self.to_slot = OLD, VALID, True
        self.nvs, self.pending, self.fault = {}, None, False
        self.card = {"cur.bin": OLD.data, "cur.json": OLD.text,
                     "old.bin": OLDER.data, "old.json": OLDER.text}
        self.writes, self.cut, self.dead = 0, cut, False
        self.boots = []
        self.kernel, self.rtc, self.crash = kern._lib(), kern.KState(), None
        self.there, self.sees_card, self.floors = False, True, []

    def write(self, do):
        if self.dead:
            raise Off
        do()
        self.writes += 1
        if self.writes == self.cut or isinstance(self.cut, tuple) and self.writes in self.cut:
            self.dead = True
            raise Off

    def boot_data(self, state):
        self.state, self.to_slot = state, state != NONE

    def _consume(self, previous=False):
        if self.field:
            for a, b in (("cur", "old"), ("new", "cur")) if not previous else ():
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

        def rename(_c, a, b):
            a, b = a.decode(), b.decode()
            assert self.dead or b not in self.card, "FAT renames onto no file"
            return step(lambda: self.card.__setitem__(b, self.card.pop(a)))
        ops = CardOps(None, HAS(lambda _c, n: not self.dead and n.decode() in self.card),
                      HAS(lambda _c, n: step(lambda: self.card.pop(n.decode()))), RENAME(rename))
        (self.lib.moy_install_restored if previous else self.lib.moy_install_consume)(ctypes.byref(ops))

    def _install(self, stem):
        """moy_install_run over this world. A cut inside a callback makes every
        later one fail, and is raised once the C is back."""
        data, text = ((CHANNEL.data, CHANNEL.text) if stem == "channel"
                      else (self.card[stem + ".bin"], self.card[stem + ".json"]))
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

        def erase(_c, off, n):
            con.slot[off:off + n] = b"\xff" * n
            return last(lambda: setattr(w, "slot", None))

        def write(_c, off, b, n):
            con.slot[off:off + n] = ctypes.string_at(b, n)
            whole = con.slot_holds_image()
            return last(lambda: setattr(w, "slot", IMAGES[data[176:208]] if whole else None))

        def used(_c):
            if stem != "channel" and not w.dead:
                try:
                    w._consume(stem == "old")
                except Off:
                    pass
        own = [inst.BOOTF(lambda _c, to: last(lambda: w.boot_data(NEW if to == inst.TO_SLOT else NONE))),
               inst.ERASE(erase), inst.WRITE(write), inst.CONSUME(used),
               inst.FRESH(lambda _c: last(lambda: (w.nvs.__setitem__("given", 0),
                                                   w.nvs.pop("back", None))))]
        ops.boot, ops.erase, ops.write, ops.consume, ops.fresh = own
        why = ctypes.create_string_buffer(128)
        rc = self.lib.moy_install_run(ctypes.byref(ops), ctypes.byref(want), len(data), why, len(why))
        if self.dead:
            raise Off
        return rc

    def _old_tag(self):
        old = "old.bin" in self.card and "old.json" in self.card
        return hashlib.sha256(self.card["old.json"]).digest()[0] + 1 if old else 0

    def _kernel(self):
        """The kernel's part of a start: its decision, and the recovery floor
        where it is that. The console starts where this returns."""
        k, st, build = self.kernel, ctypes.byref(self.rtc), int.from_bytes(self.slot.elf[:4], "big")
        k.moy_kstate_open(st)
        k.moy_kstate_build(st, build)
        rec, self.crash = self.crash, None
        k.moy_kstate_intake(st, None if rec is None else ctypes.byref(rec), build)
        if k.moy_boot_decide(st).action != kern.BOOT_RECOVERY:
            return
        card = int("old.json" in self.card) if self.sees_card else -1
        ms = k.moy_recovery_back_ms(self.state == PENDING, self.nvs.get("back", -1), card)
        self.floors.append(ms)
        if ms == 0 or self.there:
            raise Floor
        raise Reset

    def installer(self):
        """One pass of installer_main.c's loop, with no network: True where the
        console waits for somebody."""
        if (not self.field and self.slot
                and (self.card.get("old.bin"), self.card.get("old.json")) == (self.slot.data, self.slot.text)):
            self._consume(previous=True)        # names_right
        if "new.bin" in self.card and "new.json" in self.card:
            if self._install("new") == inst.DONE:
                if self.nvs.get("restored"):
                    self.write(lambda: self.nvs.__setitem__("restored", 0))
                raise Reset
        given = ctypes.c_int(self.nvs.get("given", 0))
        had = given.value
        to = self.lib.moy_install_settle(self.state, self.slot is not None, self.fault,
                                         ctypes.byref(given))
        if to != inst.WAIT:
            if given.value != had:
                note = {"given": given.value}
                if not self.field:
                    note["back"] = self.lib.moy_install_restore(
                        inst.WAIT, self._old_tag(), self.nvs.get("restored", 0))
                self.write(lambda: self.nvs.update(note))
            self.write(lambda: self.boot_data(NEW))
            raise Reset
        tag = self._old_tag()
        if self.lib.moy_install_restore(to, tag, self.nvs.get("restored", 0)):
            rc = self._install("old")
            self.write(lambda: self.nvs.__setitem__("restored", tag))
            if rc == inst.DONE:
                raise Reset
        if not self.field and self.slot and self.cur() == (self.slot.data, self.slot.text):
            self.write(lambda: self.card.pop("cur.json"))       # cur_failed
        if self.wifi and self.slot is not CHANNEL:
            assert self._install("channel") == inst.DONE
            raise Reset
        return True

    def os(self):
        if self.slot.bad == EARLY:
            raise Reset
        self._kernel()
        if self.slot.bad == CRASH:
            self.crash = kern.Rec(kind=kern.CRASH_FAULT, role=0,
                                  build=int.from_bytes(self.slot.elf[:4], "big"))
            raise Reset
        if self.slot.bad == CONSOLE:                        # moy_kernel_vm_failed
            self.rtc.next, self.rtc.reason = kern.BOOT_RECOVERY, kern.WHY_VM_START
            raise Reset
        self.kernel.moy_boot_proven(ctypes.byref(self.rtc))
        u = types.SimpleNamespace(_with_sd=lambda fn: fn(), board=lambda: "guition_p4",
                                  keys=lambda: TEST_KEYS)
        images = self.images(u, files=Files(self))
        images._elf = self.slot.elf
        if self.pending == self.slot.name and self.knows(self.slot):
            images.tidy()                       # boot_check's "rolled_back"
        if self.state != VALID:
            self.write(lambda: self.boot_data(NONE))        # the sector erased, then written
            self.write(lambda: self.boot_data(VALID))
        if self.pending is not None:
            self.write(lambda: setattr(self, "pending", None))

    def on(self):
        """Powered until it rests: the image that runs, or None where the
        installer waits for somebody, or the recovery floor does."""
        for _ in range(60):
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
            except Floor:
                return None
            except Off:
                self.fault = False
        raise AssertionError("it never rests: %s" % self.boots[-12:])

    def update(self, image):
        """An update from Settings: the pair staged, its manifest last, the
        marker, the installer's boot; and run to rest."""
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

    def cur(self):
        return self.card.get("cur.bin"), self.card.get("cur.json")


@pytest.fixture(params=["images", "trial"])
def wired(request, monkeypatch):
    """The object a board wires: its card images alone, or `trial`, the
    moy_ota_trial.Trial that is them too, with none on."""
    for name in ("moy_ota_card", "moy_ota_trial"):
        monkeypatch.delitem(sys.modules, name, raising=False)

    def images(u, files):
        import moy_ota_card
        import moy_ota_trial
        if request.param == "images":
            return moy_ota_card.CardImages(u, files=files)
        return moy_ota_trial.Trial(u, kernel=types.SimpleNamespace(trial=lambda: (0,) * 8), files=files)
    yield images
    for name in ("moy_ota_card", "moy_ota_trial"):
        sys.modules.pop(name, None)


@pytest.fixture(params=["installer", "field-installer"])
def world(lib, monkeypatch, request, wired):  # noqa: F811
    monkeypatch.setitem(sys.modules, "moy_net", nb)

    def make(**kw):
        w = World(lib, field=request.param != "installer", **kw)
        w.images = wired
        return w
    return make


RUNS = [(BAD, OLD), (GOOD, GOOD), (WORSE, GOOD), (BAD, GOOD), (NEXT, NEXT), (WORSE, NEXT)]


@pytest.fixture(params=WAYS)
def way(request, monkeypatch):
    """How the bad images fail."""
    monkeypatch.setattr(BAD, "bad", request.param)
    monkeypatch.setattr(WORSE, "bad", request.param)
    return request.param


@pytest.mark.parametrize("knows", [lambda i: True, lambda i: False, lambda i: i is not OLD],
                         ids=["new-os", "old-os", "old-os-then-new"])
def test_updates_that_fail_land_on_a_version_that_ran(world, knows, way):
    """Only an OS and an installer that are both from before this get it wrong,
    at the second failure in a row: the first bad image, saved as the good
    one, is written back."""
    w = world(knows=knows)
    for image, ran in RUNS:
        got = w.update(image)
        if w.field and not knows(GOOD) and got is not ran:
            assert image is BAD and got is None and w.slot is WORSE, w.boots
            return
        assert got is ran, (image.name, w.boots[-8:])
        if not w.field or knows(ran):
            assert w.cur() == (ran.data, ran.text)
            assert image is ran or "old.json" not in w.card
    assert not w.field or knows(GOOD)


def test_an_update_that_fails_goes_back_with_nobody_there(world, way):
    """The recovery floor an unconfirmed update comes up in restarts by itself
    where a version to go back to is on the card: at once by the installer's
    note, also where the bad image cannot read the card, and after minutes
    where a field installer left none. Its restarts are the installer's count,
    so there are few."""
    for sees in (True, False):
        w = world()
        w.sees_card = sees
        assert w.update(BAD) is OLD, w.boots
        assert w.boots.count("bad") == 4 and w.state == VALID
        assert len(w.floors) == {EARLY: 0, CRASH: 1, CONSOLE: 2}[way]
        assert set(w.floors) <= {300000 if w.field else 15000}


def test_somebody_at_the_recovery_floor_keeps_it(world, way):
    if way == EARLY:
        pytest.skip("it never gets to the kernel")
    w = world()
    w.there = True
    assert w.update(BAD) is None and w.slot is BAD and len(w.floors) == 1


def test_with_no_version_to_go_back_to_the_recovery_floor_stands(world, way):
    """Its Safe and Retry are what is left, where the installer would only ask
    for a card. A field installer leaves no note: there the floor stands where
    it reads a card with no previous version, and else ends in the installer's
    wait, never in a loop."""
    for no_card in (True, False):
        w = world()
        w.card = {}
        w.sees_card = not no_card
        assert w.update(BAD) is None, w.boots
        assert w.boots.count("bad") <= 4
        stands = way != EARLY and not (w.field and no_card)
        assert (w.boots[-1] == "bad") == stands
        assert w.floors[-1:] == ([] if way == EARLY else [0] if stands else [300000])


def test_a_confirmed_version_that_stops_starting_stays_in_the_recovery_floor(world):
    w = world()
    assert w.update(GOOD) is GOOD
    w.rtc.next, w.rtc.reason = kern.BOOT_RECOVERY, kern.WHY_CRASHES
    assert w.on() is None and w.slot is GOOD and w.floors == [0]


def _way_back(world):
    w = world()
    w.update(BAD)
    return w.writes


def test_the_power_cut_at_any_write_of_a_way_back(world):
    """Then a second bad update still ends on the good version. A cut inside
    a field installer's renames can cost the console its previous image."""
    lost = 0
    for k in range(1, _way_back(world) + 1):
        w = world(cut=k)
        if w.update(BAD) is None:
            lost += 1
            continue
        assert w.slot is OLD, (k, w.boots)
        w.cut = None
        assert w.update(WORSE) is OLD, (k, w.boots)
        assert w.update(GOOD) is GOOD and w.update(BAD) is GOOD, k
    assert lost <= (5 if w.field else 0)


def test_any_two_cuts_with_an_os_from_before_this(world):
    """This installer needs no help: wherever the power goes twice, a bad
    update ends on the version before it, and so does the one after it."""
    if world().field:
        pytest.skip("a field installer can lose it")
    for a in range(1, _way_back(world) + 1):
        for b in range(a + 1, a + 14):
            w = world(cut=(a, b), knows=lambda i: False)
            assert w.update(BAD) is OLD, (a, b, w.boots)
            w.cut = None
            assert w.update(WORSE) is OLD, (a, b, w.boots)


def test_an_image_that_failed_is_never_the_one_to_go_back_to(world, monkeypatch):
    """No previous image on the card, so the channel's is fetched. The one that
    failed gives up its name, or the next bad update would bring it back."""
    monkeypatch.setattr(BAD, "bad", EARLY)
    monkeypatch.setattr(WORSE, "bad", EARLY)
    w = world(wifi=True)
    w.card = {}
    assert w.update(BAD) is CHANNEL
    w.boots = []
    assert w.update(WORSE) is CHANNEL
    assert ("bad" in w.boots) == w.field, w.boots


def test_a_finished_move_run_again_does_nothing(world):
    for k in range(1, 7):
        w = world()
        if w.field:
            pytest.skip("the shared body's")
        w.card.update({"new.bin": GOOD.data, "new.json": GOOD.text})
        w.cut = k
        w._consume()
        w.dead, w.cut = False, None
        w._consume()
        w._consume()
        assert w.card == {"old.bin": OLD.data, "old.json": OLD.text,
                          "cur.bin": GOOD.data, "cur.json": GOOD.text}, k


def test_an_update_that_was_never_installed_changes_no_name(world):
    """boot_check says rolled back there too: the copy that runs is `cur`."""
    w = world()
    w.pending = OLD.name
    before = dict(w.card)
    assert w.on() is OLD and w.card == before


@pytest.mark.parametrize("card", [
    {"old.bin": OLD.data, "old.json": OLDER.text},                              # half a pair
    {"old.bin": OLD.data, "old.json": OLD.text.replace(b"beta", b"best")},      # no signature of ours
    {"old.bin": OLDER.data, "old.json": OLDER.text}, {}], ids=["half", "unsigned", "older", "none"])
def test_a_card_with_no_whole_copy_is_left_as_it_is(world, card):
    w = world()
    w.pending = OLD.name
    w.card = dict(card, **{"cur.bin": BAD.data, "cur.json": BAD.text})
    before = dict(w.card)
    assert w.on() is OLD and w.card == before


def test_the_board_calls_what_the_model_calls():
    def body(path, name):
        text = (inst.INSTALLER / "app" / "main" / path).read_text()
        text = text[re.search(r"^[\w ]+\b%s\([^;{]*\) \{" % name, text, re.M).start():]
        return text[:text.index("\n}\n")]
    consume = body("installer_card.c", "card_consume")
    assert "moy_install_restored(&ops)" in consume and "moy_install_consume(&ops)" in consume
    assert "card_consume(s_src.previous)" in body("installer_main.c", "src_consume")
    settle = body("installer_main.c", "settle")
    run = body("installer_main.c", "run")
    assert run.index("names_right()") < run.index("find_card()")
    assert settle.index("restore(to)") < settle.index("cur_failed()") < settle.index("offer()")
    assert "to == MOY_SETTLE_RETRY && way_back()" in settle and "restored_get()" in body(
        "installer_main.c", "way_back")
