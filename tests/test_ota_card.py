"""Ordinary OS updates on a console with an installer, some of them bad
(device/moy_ota_card.py): a pretend console with one app slot, a card and NVS.

What decides runs as a board runs it: the installer's install, ladder and
restore (native/moy_installer/moy_install.c) and CardImages. The flash, the
boot data, the card and the resets are the model's, and so are the installer's
renames (installer_card.c, card_consume), which a test holds to their source.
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
from test_moy_installer import lib  # noqa: F401  (its fixture: the installer's C)
from test_ota_signing import TEST_KEYS
from runtime import net_binding as nb

NONE, NEW, PENDING, VALID, INVALID, ABORTED = range(6)


class Image:
    """An OS image; `bad`: it crashes at every start."""

    def __init__(self, name, bad=False):
        self.name, self.bad = name, bad
        self.elf = hashlib.sha256(name.encode()).digest()
        self.data = (b"\xe9" + bytes(31) + b"\x32\x54\xcd\xab" + bytes(140) + self.elf
                     + name.encode() * 40)
        self.text = inst.manifest(self.data, label=name)


OLDER, OLD, GOOD, NEXT = (Image(n) for n in ("older", "first", "good1", "good2"))
BAD, WORSE = Image("bad", True), Image("worse", True)
IMAGES = {i.elf: i for i in (OLDER, OLD, GOOD, NEXT, BAD, WORSE)}


class Off(BaseException):
    """The power went."""


class Reset(BaseException):
    """The console restarted itself."""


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
    def __init__(self, lib, cut=None, knows=lambda image: True):
        self.lib, self.knows = lib, knows       # `knows`: whether an image's OS has CardImages
        self.slot, self.state, self.to_slot = OLD, VALID, True
        self.nvs, self.pending, self.fault = {}, None, False
        self.card = {"cur.bin": OLD.data, "cur.json": OLD.text,
                     "old.bin": OLDER.data, "old.json": OLDER.text}
        self.writes, self.cut, self.dead = 0, cut, False
        self.boots = []

    def write(self, do):
        if self.dead:
            raise Off
        do()
        self.writes += 1
        if self.writes == self.cut:
            self.dead = True
            raise Off

    def boot_data(self, state):
        self.state, self.to_slot = state, state != NONE

    def _consume(self):
        for a, b in (("cur", "old"), ("new", "cur")):
            for ext in (".bin", ".json"):
                if b + ext in self.card:
                    self.write(lambda: self.card.pop(b + ext))
                if a + ext in self.card:
                    self.write(lambda: self.card.__setitem__(b + ext, self.card.pop(a + ext)))

    def _install(self, stem):
        """moy_install_run over this world. A cut inside a callback makes every
        later one fail, and is raised once the C is back."""
        data, text = self.card[stem + ".bin"], self.card[stem + ".json"]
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
            if stem == "new" and not w.dead:
                try:
                    w._consume()
                except Off:
                    pass
        own = [inst.BOOTF(lambda _c, to: last(lambda: w.boot_data(NEW if to == inst.TO_SLOT else NONE))),
               inst.ERASE(erase), inst.WRITE(write), inst.CONSUME(used),
               inst.FRESH(lambda _c: last(lambda: w.nvs.__setitem__("given", 0)))]
        ops.boot, ops.erase, ops.write, ops.consume, ops.fresh = own
        why = ctypes.create_string_buffer(128)
        rc = self.lib.moy_install_run(ctypes.byref(ops), ctypes.byref(want), len(data), why, len(why))
        if self.dead:
            raise Off
        return rc

    def installer(self):
        """One pass of installer_main.c's loop, with no network: True where the
        console waits for somebody."""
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
                self.write(lambda: self.nvs.__setitem__("given", given.value))
            self.write(lambda: self.boot_data(NEW))
            raise Reset
        old = "old.bin" in self.card and "old.json" in self.card
        tag = hashlib.sha256(self.card["old.json"]).digest()[0] + 1 if old else 0
        if self.lib.moy_install_restore(to, tag, self.nvs.get("restored", 0)):
            rc = self._install("old")
            self.write(lambda: self.nvs.__setitem__("restored", tag))
            if rc == inst.DONE:
                raise Reset
        return True

    def os(self):
        import moy_ota_card
        if self.slot.bad:
            raise Reset
        u = types.SimpleNamespace(_with_sd=lambda fn: fn(), board=lambda: "guition_p4",
                                  keys=lambda: TEST_KEYS)
        images = moy_ota_card.CardImages(u, files=Files(self))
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
        installer waits for somebody."""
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


@pytest.fixture
def world(lib, monkeypatch):  # noqa: F811
    monkeypatch.setitem(sys.modules, "moy_net", nb)
    monkeypatch.delitem(sys.modules, "moy_ota_card", raising=False)
    yield lambda **kw: World(lib, **kw)
    sys.modules.pop("moy_ota_card", None)


RUNS = [(BAD, OLD), (GOOD, GOOD), (WORSE, GOOD), (BAD, GOOD), (NEXT, NEXT), (WORSE, NEXT)]


@pytest.mark.parametrize("knows", [lambda i: True, lambda i: i is not OLD], ids=["new-os", "old-os-then-new"])
def test_updates_that_fail_land_on_a_version_that_ran(world, knows):
    w = world(knows=knows)
    for image, ran in RUNS:
        assert w.update(image) is ran, (image.name, w.boots[-8:])
        if knows(ran):
            assert w.cur() == (ran.data, ran.text)
            assert image is ran or "old.json" not in w.card


def test_without_it_the_second_failure_in_a_row_has_nothing_good_to_go_back_to(world):
    """What a console on an OS from before this does: the first bad image,
    saved as the good one, is written back."""
    w = world(knows=lambda i: False)
    assert w.update(BAD) is OLD and w.cur() == (BAD.data, BAD.text)
    assert w.update(WORSE) is None and w.slot is BAD


def _way_back(world):
    w = world()
    w.update(BAD)
    return w.writes


def test_the_power_cut_at_any_write_of_a_way_back(world):
    """Then a second bad update still ends on the good version. A cut inside
    the installer's own renames can cost the console its previous image."""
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
    assert lost <= 5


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


def test_the_installer_renames_as_the_model_does():
    def body(path, name):
        text = (inst.INSTALLER / "app" / "main" / path).read_text()
        text = text[re.search(r"^[\w ]+\b%s\([^;{]*\) \{" % name, text, re.M).start():]
        return text[:text.index("\n}\n")]
    consume = body("installer_card.c", "card_consume")
    assert consume.index('pair_move("cur", "old")') < consume.index('pair_move("new", "cur")')
    move = body("installer_card.c", "pair_move")
    assert '{".bin", ".json"}' in move and move.index("f_unlink(b)") < move.index("f_rename(a, b)")
    assert "!s_src.previous" in body("installer_main.c", "src_consume"), "a way back renames nothing"
