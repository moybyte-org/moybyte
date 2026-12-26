"""Retro's saves (experiments/retro_go/port/moy_rg_save.c; its README, Saves):
the port's one file for every core, built here with no console
(tests/retro_save_harness/) over the store a console keeps a cart's written
files in (native/moy_store/moy_files.c, by runtime.moy_play.Files). A module
is one load of the library, a run that ends or is killed one that is dropped,
and a console that restarts a store opened again.

experiments/retro_go/save_check.py plays the same through the built modules
and the host console, a ROM for each system.
"""

import ctypes
import hashlib
import itertools
import os
import shutil
import subprocess
import time

import pytest

moy_play = pytest.importorskip("runtime.moy_play")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, "tests", "retro_save_harness")
PORT = os.path.join(ROOT, "experiments", "retro_go", "port")
SOURCES = (os.path.join(PORT, "moy_rg_save.c"), os.path.join(HARNESS, "harness.c"))
# MOY_RG_SAVE_INLINE: a write is made where the look is, not by the module's
# writer thread, so a test reads the file the moment the rule wrote it.
CFLAGS = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O1", "-g", "-shared", "-fPIC",
          "-DMOY_RG_SAVE_INLINE"]

# moy_rg_save.c's clock, in emulated frames.
CHECK = 30
SETTLE = 2 * CHECK
CEILING = 10 * CHECK
RETRY = 20 * CHECK
UNKEPT = b"saves/unkept"                # moy_rg.h

READ = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32, ctypes.c_int32,
                        ctypes.c_void_p, ctypes.c_int32)
WRITE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32, ctypes.c_void_p,
                         ctypes.c_int32)
ERASE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32)
LIST = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32, ctypes.c_int32,
                        ctypes.c_void_p, ctypes.c_int32)
CFG = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_int32, ctypes.c_void_p,
                       ctypes.c_int32)
PRINT = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_int32)
FILL = ctypes.CFUNCTYPE(None)


class Verbs(ctypes.Structure):
    _fields_ = [("read", READ), ("write", WRITE), ("erase", ERASE), ("list", LIST), ("cfg", CFG),
                ("print", PRINT), ("fill", FILL), ("players", ctypes.c_int32)]


@pytest.fixture(scope="session")
def library(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler (tried $CC, cc, gcc)")
    try:
        moy_play._files_lib()
    except ImportError as exc:
        pytest.skip(str(exc))
    folder = tmp_path_factory.mktemp("retro_save")
    # threaded.so is the module as a chip has it, its writer a thread.
    for out, flags in (("save.so", CFLAGS), ("threaded.so", CFLAGS[:-1])):
        subprocess.run([cc] + flags + ["-I", HARNESS, "-I", PORT] + list(SOURCES)
                       + ["-o", str(folder / out), "-lpthread"], check=True)
    return folder / "save.so"


LOADS = itertools.count()


class Console:
    """A console's storage and its Roms: Retro's folder, the store of what it
    writes, and each ROM by the name its run reads it under."""

    def __init__(self, root, library):
        self.root = root
        self.library = library
        self.cart = root / "carts" / "local.retro.moy"
        self.cart.mkdir(parents=True)
        (self.cart / "manifest.json").write_text('{"writable": ["saves/"]}')
        self.saves = root / "apps" / "local.retro"
        self.refuse = 0                 # what the next writes answer, where not 0
        self.dead = False               # whether they refuse an empty file too
        self.short = None               # the most bytes a read of a save gives, where not None
        self.writes = []                # (path, bytes), each one that was kept

    def saved(self):
        """The save files, {the path a cart names: bytes}."""
        out = {}
        if self.saves.is_dir():
            for f in sorted(os.listdir(self.saves)):
                if moy_play.files_path_of(f) != UNKEPT:
                    out[moy_play.files_path_of(f).decode()] = (self.saves / f).read_bytes()
        return out

    def unkept(self):
        """Whether Retro's library, opened now, says the last save was not kept."""
        return self.saves.is_dir() and UNKEPT in map(moy_play.files_path_of, os.listdir(self.saves))

    def run(self, rom, opened="game.gb", cap=64, tail=0, players=1, name="open.gb"):
        return Run(self, rom, opened, cap, tail, players, name)


class Run:
    """One run of a module on a ROM: its save memory is `mem`, `frames` runs
    its emulator, `end` is the console closing it, and dropping it a kill."""

    def __init__(self, con, rom, opened, cap, tail, players, name):
        self.con = con
        path = con.library.with_name("save%d.so" % next(LOADS))    # a fresh module
        shutil.copy(con.library, path)
        self.lib = ctypes.CDLL(str(path))
        self.files = moy_play.Files(str(con.cart))
        self.said = []
        self.mem = (ctypes.c_uint8 * cap)()
        self.tail = (ctypes.c_uint8 * max(tail, 1))()
        self.clock = 0

        def read(nm, n, offset, dst, length):
            nm = nm[:n]
            if nm == name.encode():
                data = rom[offset:]
            elif nm.startswith(b"saves/"):
                assert players == 1, "a match read a save"
                got = self.files.read(nm, offset, 1 << 20)
                data = got if got is not None else b""
            else:
                data = b""
            if length == 0:
                return len(data)
            data = data[:length]
            if con.short is not None and nm.startswith(b"saves/"):
                data = data[:con.short]
            ctypes.memmove(dst, data, len(data))
            return len(data)

        def write(path, n, data, length):
            assert players == 1, "a match wrote a save"
            path = path[:n]
            if not path.startswith(b"saves/") or len(path) > 64:
                return -1
            if con.refuse and (length or con.dead):
                return con.refuse
            blob = ctypes.string_at(data, length)
            r = self.files.write(path, blob)
            if r == 0 and path != UNKEPT:
                con.writes.append((path.decode(), blob))
            return r

        def names(prefix, n, index, dst, length):
            got = self.files.name(prefix[:n], index)
            if got is None:
                return -1
            ctypes.memmove(dst, got, min(len(got), length))
            return len(got)

        def cfg(key, n, dst, length):
            if key[:n] != b"opened" or opened is None:
                return -1
            v = opened.encode()
            ctypes.memmove(dst, v, min(len(v), length))
            return len(v)

        def fill():
            self.clock += 1
            ctypes.memmove(self.tail, bytes([self.clock & 0xFF]) * tail, tail)

        self.keep = Verbs(READ(read), WRITE(write), ERASE(lambda p, n: self.files.erase(p[:n])), LIST(names), CFG(cfg),
                          PRINT(lambda s, n: self.said.append(s[:n].decode())), FILL(fill), players)
        self.lib.harness_set(ctypes.byref(self.keep))
        self.lib.harness_open.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32,
                                          ctypes.c_void_p, ctypes.c_uint32]
        self.loaded = self.lib.harness_open(name.encode(), self.mem, cap, self.tail, tail)

    def frames(self, n, change=None):
        """`n` emulated frames; `change(frame)` is the game writing its memory."""
        for i in range(n):
            if change is not None:
                change(i)
            self.lib.moy_rg_save_frame()

    def end(self):
        self.lib.harness_end()


@pytest.fixture
def con(tmp_path, library):
    return Console(tmp_path, library)


ROM = bytes(range(256)) * 128           # 32 KB
OTHER = ROM[:-1] + b"\x00"


def test_a_save_survives_a_close_and_a_reopen(con):
    run = con.run(ROM)
    assert run.loaded == 0 and bytes(run.mem) == bytes(64)
    run.mem[3] = 7
    run.frames(CHECK + SETTLE)
    run.end()
    again = con.run(ROM)
    assert again.loaded == 64 and again.mem[3] == 7
    assert list(con.saved()) == ["saves/game.%s.sav" % next(iter(con.saved())).split(".")[1]]


def test_nothing_is_written_while_the_memory_is_what_the_file_holds(con):
    run = con.run(ROM)
    run.frames(3000)
    run.end()
    assert con.writes == [] and con.saved() == {}
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    assert len(con.writes) == 1
    run.frames(3000)
    run.end()
    assert len(con.writes) == 1
    again = con.run(ROM)                # a save loaded is the file's too
    again.frames(3000)
    again.end()
    assert len(con.writes) == 1


def test_a_change_is_written_once_it_has_come_to_rest(con):
    run = con.run(ROM)

    def saving(i):                      # a game's save routine, a byte a frame
        run.mem[i % 64] = i + 1

    run.frames(100, saving)
    assert con.writes == []             # still changing
    run.frames(CHECK + SETTLE)
    assert len(con.writes) == 1 and con.writes[0][1] == bytes(run.mem)


def test_a_run_killed_keeps_the_last_save_that_rested(con):
    run = con.run(ROM)
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    run.mem[0] = 2
    run.frames(CHECK)                   # seen, not yet at rest
    del run                             # killed: no end
    again = con.run(ROM)
    assert again.mem[0] == 1


def test_the_console_closing_the_game_writes_what_is_unwritten(con):
    run = con.run(ROM)
    run.mem[0] = 1
    run.frames(1)
    run.end()
    assert con.run(ROM).mem[0] == 1


@pytest.mark.parametrize("why", [-2, -3])
@pytest.mark.parametrize("before", [False, True])
def test_a_last_write_the_storage_refuses_is_left_for_the_library(con, why, before):
    """The game's screen is gone as its last write fails, and a file it had
    from before is not the save the player made."""
    if before:
        run = con.run(ROM)
        run.mem[0] = 9
        run.end()
        assert not con.unkept()
    files = con.saved()
    run = con.run(ROM)
    con.refuse = why
    run.mem[0] = 1
    run.frames(1)
    run.end()
    assert con.saved() == files and con.unkept()
    run = con.run(ROM)                  # opened again, with no library between them
    con.refuse = 0
    run.mem[0] = 2
    run.end()
    assert next(iter(con.saved().values()))[0] == 2 and not con.unkept()


@pytest.mark.parametrize("dead", [False, True])
def test_a_refused_write_that_was_made_since_is_not_said_after(con, dead):
    run = con.run(ROM)
    con.refuse, con.dead = -3, dead
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    assert con.unkept() is not dead     # a killed game's, too
    con.refuse = 0
    run.end()
    assert next(iter(con.saved().values()))[0] == 1 and not con.unkept()


def test_memory_that_never_rests_is_written_every_few_seconds(con):
    run = con.run(ROM)

    def restless(i):
        run.mem[1] = i & 0xFF

    run.frames(CEILING + CHECK, restless)
    assert len(con.writes) == 1
    run.frames(60 * 60, restless)       # a minute of it
    assert 10 <= len(con.writes) <= 60 * 60 // CEILING + 1


def test_memory_passing_through_what_the_file_holds_is_not_at_rest(con):
    """A counter comes back to the byte the file holds each time it wraps: a
    look that meets it there starts no new wait."""
    run = con.run(ROM)

    def counting(i):                    # the file's value at the ninth look alone
        run.mem[1] = (i - (9 * CHECK - 1)) & 0xFF

    run.frames(CEILING + CHECK, counting)
    assert len(con.writes) == 1


def test_an_interrupted_write_keeps_the_save_before_it(con):
    run = con.run(ROM)
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    (path, good), = con.saved().items()
    key = moy_play.files_key(path.encode())
    # A power cut as the next save was being written: its half beside the file.
    (con.saves / (key + "~part")).write_bytes(b"\xEE" * 10)
    del run
    again = con.run(ROM)
    assert bytes(again.mem) == good and again.mem[0] == 1
    assert sorted(os.listdir(con.saves)) == [key]
    # A write the storage fails leaves the file as it was, too.
    con.refuse = -3
    again.mem[0] = 2
    again.frames(CHECK + SETTLE)
    assert con.saved()[path] == good


def test_a_save_that_does_not_read_is_never_written_over(con):
    run = con.run(ROM)
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    before = con.saved()
    for con.short in (0, 16):           # the storage fails at once, or part way
        again = con.run(ROM)
        assert again.loaded == 0 and bytes(again.mem) == bytes(64)
        assert again.lib.moy_rg_save_said()
        again.lib.moy_rg_save_draw()
        assert again.said == ["Save not read: storage failed"]
        again.mem[0] = 9
        again.frames(CEILING * 2)
        again.end()
        assert con.saved() == before
    con.short = None
    assert con.run(ROM).mem[0] == 1


def _until(what, seconds=5.0):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "not within %s s" % seconds
        time.sleep(0.01)


def test_a_game_saved_and_then_paused_is_written(con):
    """A paused game runs no frame, so no look of the emulator's: the
    writer's thread looks while it stands, and writes once."""
    con.library = con.library.with_name("threaded.so")
    run = con.run(ROM)
    time.sleep(1.5)                     # it stands with nothing changed
    assert con.writes == []
    run.mem[0] = 1
    run.frames(1)
    _until(lambda: con.writes)
    assert con.writes[0][1] == bytes(run.mem)
    time.sleep(1.5)
    assert len(con.writes) == 1
    con.refuse = -3                     # and a failure is tried again there
    run.mem[0] = 2
    _until(run.lib.moy_rg_save_said)
    run.lib.harness_stop()


def test_two_roms_of_one_file_name_keep_a_save_each(con):
    a = con.run(ROM, opened="Zelda.gb")
    a.mem[0] = 1
    a.frames(CHECK + SETTLE)
    b = con.run(OTHER, opened="Zelda.gb")
    assert b.loaded == 0 and b.mem[0] == 0
    b.mem[0] = 2
    b.frames(CHECK + SETTLE)
    saved = con.saved()
    assert len(saved) == 2 and all(p.startswith("saves/zelda.") for p in saved)
    assert con.run(ROM, opened="Zelda.gb").mem[0] == 1
    assert con.run(OTHER, opened="Zelda.gb").mem[0] == 2


def test_a_rom_moved_or_renamed_finds_its_save(con):
    run = con.run(ROM, opened="Zelda.gb")
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    again = con.run(ROM, opened="The Legend (v1.1).gb", name="open.gbc")
    assert again.mem[0] == 1
    again.mem[0] = 2
    again.frames(CHECK + SETTLE)
    assert len(con.saved()) == 1 and con.run(ROM, opened="Zelda.gb").mem[0] == 2


def test_a_match_reads_no_save_and_writes_none(con):
    solo = con.run(ROM)
    solo.mem[0] = 1
    solo.frames(CHECK + SETTLE)
    before = con.saved()
    match = con.run(ROM, players=2)     # its read and write assert they are never called
    assert match.loaded == 0 and bytes(match.mem) == bytes(64)
    match.mem[0] = 9
    match.frames(CEILING * 3)
    match.end()
    assert con.saved() == before


def test_a_write_the_storage_refuses_is_said_and_tried_again(con):
    run = con.run(ROM)
    con.refuse = -2
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    assert run.lib.moy_rg_save_said()
    run.lib.moy_rg_save_draw()
    assert run.said == ["Save not kept: storage is full"]
    for _ in range(400):                # the notice stands a while, then goes
        run.lib.moy_rg_save_draw()
    assert not run.lib.moy_rg_save_said()
    con.refuse = -3
    run.frames(CHECK + RETRY)           # tried again, and not said at every try
    assert not run.lib.moy_rg_save_said() and con.saved() == {}
    con.refuse = 0                      # a card back in, room made
    run.frames(CHECK + RETRY)
    assert not run.lib.moy_rg_save_said()
    assert next(iter(con.saved().values()))[0] == 1
    assert len(con.writes) == 1


def test_a_clock_rides_the_save_and_never_makes_one(con):
    run = con.run(ROM, tail=8)
    run.frames(3000)                    # a clock ticks; the memory does not change
    assert con.writes == []
    run.mem[0] = 1
    run.frames(CHECK + SETTLE)
    (path, data), = con.saved().items()
    assert len(data) == 64 + 8 and data[0] == 1 and data[64:] == bytes([run.clock]) * 8
    again = con.run(ROM, tail=8)
    assert again.loaded == 72 and bytes(again.tail) == data[64:]


def test_a_save_is_as_long_as_the_core_says(con):
    run = con.run(ROM)
    run.lib.moy_rg_save_size(0)         # a GBA whose backup chip is not known yet
    run.mem[0] = 1
    run.frames(CEILING * 2)
    assert con.writes == []
    run.lib.moy_rg_save_size(16)
    run.frames(CHECK + SETTLE)
    assert [len(d) for _, d in con.writes] == [16]
    again = con.run(ROM)
    assert again.loaded == 16 and again.mem[0] == 1


def test_the_name_is_the_roms_file_name_and_its_content(con):
    seen = {}
    for opened, want in (("Pok\u00e9mon Red (USA, Europe).gb", "pok_mon_red_usa_europe"),
                         ("A" * 90 + ".gbc", "a" * 40), ("..gb", "rom"), (None, "open"),
                         ("Roms/gb/Tetris.GB", "tetris")):
        rom = hashlib.sha256((opened or "none").encode()).digest() * 100
        run = con.run(rom, opened=opened)
        run.mem[0] = 1
        run.frames(1)
        run.end()
        path = con.writes[-1][0]
        stem, ident, ext = path[len("saves/"):].rsplit(".", 2)
        assert (stem, ext, len(ident)) == (want, "sav", 8) and len(path) <= 64
        seen[ident] = opened
    assert len(seen) == 5


def test_a_disc_is_named_by_samples_of_it(con):
    disc = os.urandom(300 * 4096)       # 1.2 MB
    sampled = [(len(disc) - 4096) * i // 15 for i in range(16)]

    def save_of(rom):
        run = con.run(rom, opened="disc.iso", name="open.iso")
        run.mem[0] += 1
        run.frames(1)
        run.end()
        return con.writes[-1][0]

    first = save_of(disc)
    others = []
    for at in (sampled[0], sampled[8] + 100, sampled[15] + 4095):
        other = bytearray(disc)
        other[at] ^= 0xFF
        others.append(save_of(bytes(other)))
    assert first not in others and len(set(others)) == 3
    assert save_of(disc + b"\0") not in others + [first]     # the same samples, another size
    between = bytearray(disc)
    between[sampled[8] - 1] ^= 0xFF     # a byte no sample reads: the same disc to its save
    assert save_of(bytes(between)) == first
