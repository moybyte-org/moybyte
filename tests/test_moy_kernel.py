"""The kernel's portable C (native/moy_kernel): the crash record, the boot
decision and the recovery screen's raster, on the host through ctypes.

The board half -- the panic wrapper, the intake, the VM service, the floor's
input -- runs only on glass (tools/kernel_gate.py). What runs here is what that
half decides with and draws with, so a board and this file agree by
construction: the floor prints its lines and its framebuffer's crc32, and
`render` below reproduces the crc from the lines alone.
"""

import ctypes
import os
import zlib

import pytest

from runtime import native_build
from runtime.crash_guard import CrashGuard

ROOT = native_build.ROOT
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
GFX = os.path.join(ROOT, "native", "moy_gfx")
LIBMOY = os.path.join(GFX, "libmoy")

u8, u16, u32 = ctypes.c_uint8, ctypes.c_uint16, ctypes.c_uint32

# moy_crash.h's enums.
CRASH_FAULT, CRASH_ABORT, CRASH_VM = 1, 2, 7
ROLE_APP, ROLE_WALLPAPER, ROLE_GAME, ROLE_SERVICE = 1, 2, 3, 4
BOOT_START, BOOT_SAFE, BOOT_REPL, BOOT_RECOVERY = 1, 2, 3, 4
WHY_VM_START, WHY_BOOT_LOOP, WHY_HEAP, WHY_CRASHES = 1, 2, 3, 4
TEST_VM_START, TEST_HEAP = 1, 2
BOOT_LOOP_STARTS = 4

# Each console's floor: (logical w, h, rotation, byte-swapped framebuffer),
# what its mpconfigboard.h declares, and whether a finger picks on it.
CONSOLES = {
    "tdeck": (320, 240, 0, 1),
    "guition_s3": (320, 480, 0, 1),
    "p4": (1024, 600, 0, 0),
    "guition_p4": (1280, 800, 270, 0),
    "elecrow_p4": (1024, 600, 0, 0),
}
TOUCH = {"guition_s3"}
# moy_kernel.c's K_BAND_ROWS and K_SCRATCH.
BAND_ROWS = 8
SCRATCH = 12288


class Rec(ctypes.Structure):
    _fields_ = [("magic", u32), ("version", u16), ("size", u16), ("crc", u32),
                ("boot", u32), ("uptime_ms", u32), ("build", u32), ("pc", u32),
                ("cause", u32), ("addr", u32), ("bt", u32 * 4), ("kind", u8),
                ("core", u8, 4), ("alone", u8, 1), ("young", u8, 1), ("role", u8), ("reset", u8), ("pid", u32),
                ("task", ctypes.c_char * 16), ("id", ctypes.c_char * 24),
                ("what", ctypes.c_char * 28)]


class Note(ctypes.Structure):
    _fields_ = [("boot", u32), ("at", u32), ("pc", u32), ("task", ctypes.c_char * 16)]


class KState(ctypes.Structure):
    _fields_ = [("magic", u32), ("boot", u32), ("unproven", u8), ("next", u8),
                ("reason", u8), ("test", u8), ("open_app", ctypes.c_char * 24),
                ("open_wallpaper", ctypes.c_char * 24), ("open_game", ctypes.c_char * 24),
                ("open_game_pid", u32), ("crashes", u8), ("crash_limit", u8), ("opened", u8),
                ("backdrop", ctypes.c_char * 24), ("build", u32), ("svc_pid", u32), ("svc_ms", u32)]


class Decision(ctypes.Structure):
    _fields_ = [("action", u8), ("reason", u8), ("test", u8)]


class Geom(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ("w", "h", "fb_w", "fb_h", "rot", "swap", "touch")] \
        + [("band", ctypes.c_void_p), ("band_rows", ctypes.c_int),
           ("scratch", ctypes.c_void_p), ("scratch_n", ctypes.c_size_t),
           ("band_out", ctypes.c_void_p), ("band_ctx", ctypes.c_void_p)]


COLS = 64


class View(ctypes.Structure):
    _fields_ = [("line", (ctypes.c_char * COLS) * 8), ("nlines", ctypes.c_int),
                ("hint", ctypes.c_char * COLS)]


def _lib():
    so = native_build.build(
        "moy_kernel_host", os.path.join(KERNEL, "moy_recovery.c"),
        ["moy_crash.c", "moy_crash.h", "moy_recovery.h", "moy_boot.c", "moy_boot.h",
         "moy_scr.c", "moy_scr.h", "moy_path.c", "moy_path.h", "moy_path_faces.h", "moy_text.h",
         "moy_gfx_base.h", "moy_gfx_base.c",
         "moy_str.h", "moy_str.c", "moy_str_table.h", "moy_str_table.c"],
        os.path.join(ROOT, ".build", "host_kernel"),
        cflags=native_build.BASE_CFLAGS + ["-Wall", "-Werror"],
        libmoy_dir=[KERNEL, GFX, LIBMOY, os.path.join(ROOT, "native", "moy_spine")])
    if so is None:
        pytest.skip("no C compiler")
    lib = ctypes.CDLL(so)
    lib.moy_crash_crc32.restype = u32
    lib.moy_crash_crc32.argtypes = [u32, ctypes.c_void_p, ctypes.c_size_t]
    lib.moy_boot_decide.restype = Decision
    lib.moy_kstate_open_id.argtypes = [ctypes.POINTER(KState), ctypes.POINTER(ctypes.c_char_p)]
    lib.moy_kstate_intake.argtypes = [ctypes.POINTER(KState), ctypes.POINTER(Rec), u32]
    lib.moy_crash_name.argtypes = [ctypes.POINTER(Rec), ctypes.POINTER(KState), ctypes.c_int,
                                   u32, ctypes.c_char_p]
    lib.moy_crash_noted.restype = ctypes.c_bool
    lib.moy_crash_noted.argtypes = [ctypes.POINTER(Rec), ctypes.POINTER(Note), u32]
    lib.moy_recovery_view.argtypes = [ctypes.POINTER(View), ctypes.c_int, ctypes.POINTER(Rec),
                                      ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    lib.moy_web_screen_render.argtypes = [ctypes.c_void_p, ctypes.POINTER(Geom),
                                          ctypes.POINTER(View), ctypes.c_void_p]
    lib.moy_boot_logo_render.argtypes = [ctypes.c_void_p, ctypes.POINTER(Geom), ctypes.c_void_p]
    return lib


@pytest.fixture(scope="module")
def lib():
    return _lib()


def test_the_kernel_builds_without_the_raster():
    """The headless Zero denies moy_gfx, so its kernel compiles with no
    moy_scr.h to include: the floor's words and its decision stay, the
    screens are left out."""
    so = native_build.build(
        "moy_kernel_headless", os.path.join(KERNEL, "moy_recovery.c"),
        ["moy_crash.c", "moy_crash.h", "moy_recovery.h", "moy_boot.c", "moy_boot.h",
         "moy_str.h", "moy_str.c", "moy_str_table.h", "moy_str_table.c"],
        os.path.join(ROOT, ".build", "host_kernel_headless"),
        cflags=native_build.BASE_CFLAGS + ["-Wall", "-Werror"],
        libmoy_dir=[KERNEL, os.path.join(ROOT, "native", "moy_spine")])
    if so is None:
        pytest.skip("no C compiler")
    headless = ctypes.CDLL(so)
    assert hasattr(headless, "moy_recovery_view") and hasattr(headless, "moy_boot_decide")
    assert not hasattr(headless, "moy_recovery_render")
    assert not hasattr(headless, "moy_boot_logo_render")


def _record(**kw):
    r = Rec()
    r.kind, r.core, r.role = CRASH_FAULT, 1, ROLE_APP
    r.pc, r.cause, r.addr = 0x42012345, 29, 0
    r.boot, r.uptime_ms, r.reset = 7, 81234, 4
    r.task, r.id, r.what = b"mp_task", b"paint", b"StoreProhibited"
    for k, v in kw.items():
        setattr(r, k, v)
    return r


# ---- the record -----------------------------------------------------------------

def test_the_record_is_128_bytes_and_its_crc_is_zlibs(lib):
    assert ctypes.sizeof(Rec) == 128 and ctypes.sizeof(KState) == 128
    r = _record()
    lib.moy_crash_seal(ctypes.byref(r))
    assert (r.magic, r.version, r.size) == (0x4D4F5943, 2, 128)
    assert r.crc == zlib.crc32(bytes(r)[12:])
    assert lib.moy_crash_valid(ctypes.byref(r))
    assert lib.moy_crash_crc32(0, b"123456789", 9) == 0xCBF43926


def test_a_torn_or_foreign_record_reads_as_none(lib):
    """Power-on garbage, a wrapper that died half-way, a record from another
    layout: each is ABSENT, never a crash with made-up fields."""
    assert not lib.moy_crash_valid(ctypes.byref(Rec()))
    r = _record()
    lib.moy_crash_seal(ctypes.byref(r))
    for field, value in (("pc", 1), ("kind", 0), ("version", 1), ("magic", 0)):
        t = Rec.from_buffer_copy(bytes(r))
        setattr(t, field, value)
        assert not lib.moy_crash_valid(ctypes.byref(t)), field
    raw = bytearray(bytes(r))
    raw[100] ^= 0x40
    assert not lib.moy_crash_valid(ctypes.byref(Rec.from_buffer_copy(bytes(raw))))


def test_a_copied_string_is_terminated_and_cleared(lib):
    buf = (ctypes.c_char * 8)(*b"XXXXXXXX")
    lib.moy_crash_strcpy(buf, 8, b"a long task name")
    assert bytes(buf) == b"a long \0"
    lib.moy_crash_strcpy(buf, 8, None)
    assert bytes(buf) == b"\0" * 8


# ---- the boot decision ------------------------------------------------------------

def _state(lib):
    st = KState()
    st.magic = 0xDEADBEEF                       # power-on garbage
    st.unproven, st.next = 200, 9
    lib.moy_kstate_open(ctypes.byref(st))
    return st


def _decide(lib, st):
    d = lib.moy_boot_decide(ctypes.byref(st))
    return d.action, d.reason, d.test


def test_a_power_on_starts_the_count_over(lib):
    st = _state(lib)
    assert (st.magic, st.boot, st.unproven, st.next) == (0x4D4F594B, 1, 0, 0)
    lib.moy_kstate_open(ctypes.byref(st))
    assert st.boot == 2


def _crashed(lib, st, role=0, kind=1, alone=0, build=0):
    """A boot whose intake took a record of `role` and `kind` (1: a fault),
    its decision, and the console it started proving itself before it
    crashed."""
    lib.moy_kstate_open(ctypes.byref(st))
    r = Rec()
    r.role, r.kind, r.alone, r.build = role, kind, alone, build
    lib.moy_kstate_intake(ctypes.byref(st), ctypes.byref(r), 0)
    d = _decide(lib, st)
    lib.moy_boot_proven(ctypes.byref(st))
    return d


def test_the_consoles_own_crashes_in_a_row_open_the_recovery_console(lib):
    """THE CRASH COUNT (moy_crash.h): a crash no app, wallpaper or game was
    open in counts one a boot, and the third in a row sends the next boot to
    the recovery console; a choice made there starts the count over."""
    st = _state(lib)
    assert (st.crashes, st.crash_limit) == (0, 3)
    assert _crashed(lib, st)[0] == BOOT_START
    assert _crashed(lib, st)[0] == BOOT_START
    assert _crashed(lib, st)[:2] == (BOOT_RECOVERY, WHY_CRASHES) and st.crashes == 3
    lib.moy_kstate_open(ctypes.byref(st))              # reset on the floor: still the floor
    assert _decide(lib, st)[:2] == (BOOT_RECOVERY, WHY_CRASHES)
    st.next = BOOT_START                                # the floor's Try again
    lib.moy_kstate_open(ctypes.byref(st))
    assert _decide(lib, st)[0] == BOOT_START and st.crashes == 0


def test_a_clean_boot_starts_the_crash_count_over_and_the_ledgers_crashes_leave_it(lib):
    st = _state(lib)
    _crashed(lib, st)
    _crashed(lib, st)
    for role in (ROLE_APP, ROLE_WALLPAPER, ROLE_GAME):  # the strike ledger's, or a game's
        assert _crashed(lib, st, role)[0] == BOOT_START and st.crashes == 2
    assert _crashed(lib, st, kind=6)[0] == BOOT_START and st.crashes == 2   # a brownout's
    lib.moy_kstate_open(ctypes.byref(st))
    lib.moy_kstate_intake(ctypes.byref(st), None, 0)
    assert st.crashes == 0


def test_what_the_boot_started_counts_whatever_it_was_and_an_updates_crash_does_not(lib):
    """THE CRASH COUNT past the ledgers' three frames (moy_crash.h, WHAT THE
    BOOT STARTS BY ITSELF): a crash before anybody opened anything counts
    though it names a wallpaper or a run, and a service's always; the first boot of an
    update that crashed and was rolled back counts for nothing it names."""
    st = _state(lib)
    assert _crashed(lib, st, ROLE_WALLPAPER, alone=1)[0] == BOOT_START and st.crashes == 1
    assert _crashed(lib, st, ROLE_SERVICE)[0] == BOOT_START and st.crashes == 2
    assert _crashed(lib, st, ROLE_WALLPAPER, alone=1, build=9)[0] == BOOT_START
    assert st.crashes == 2
    assert _crashed(lib, st, ROLE_GAME, alone=1)[:2] == (BOOT_RECOVERY, WHY_CRASHES)
    r = Rec()
    r.alone, r.build, r.role = 1, 9, ROLE_SERVICE
    lib.moy_kstate_intake(ctypes.byref(st), ctypes.byref(r), 7)
    assert r.alone == 0, "the shell's own count reads the same"


def test_another_images_failed_starts_and_crashes_are_not_this_ones(lib):
    """An image put back after one that crashed at every start opens its desk:
    the recovery screen would wait for somebody who is not there."""
    st = _state(lib)
    lib.moy_kstate_build(ctypes.byref(st), 9)
    st.crashes, st.unproven, st.next = 3, 4, BOOT_RECOVERY
    lib.moy_kstate_open(ctypes.byref(st))
    lib.moy_kstate_build(ctypes.byref(st), 9)
    assert st.crashes == 3 and st.next == BOOT_RECOVERY, "its own start again counts on"
    lib.moy_kstate_open(ctypes.byref(st))
    lib.moy_kstate_build(ctypes.byref(st), 7)
    r = Rec()                                       # the bad image's last one, still in RTC memory
    r.build, r.kind = 9, CRASH_FAULT
    lib.moy_kstate_intake(ctypes.byref(st), ctypes.byref(r), 7)
    assert (st.crashes, st.unproven) == (0, 0)
    assert _decide(lib, st) == (BOOT_START, 0, 0)


def test_a_crash_names_the_process_it_was_in_else_the_backdrop_of_a_boot_left_alone(lib):
    st = _state(lib)
    st.backdrop = b"aurora"

    def name(role=0, alone=1, vm=1, pid=0, who=None, rid=b"", rpid=0):
        r = Rec()
        r.role, r.alone, r.id, r.pid = role, alone, rid, rpid
        lib.moy_crash_name(ctypes.byref(r), ctypes.byref(st), vm, pid, who)
        return r.role, r.id, r.pid
    assert name(pid=7, who=b"moybyte.a-very-long-service-name") == (
        ROLE_SERVICE, b"moybyte.a-very-long-ser", 7)
    assert name(ROLE_GAME, alone=0, vm=0, pid=7, who=b"clock", rid=b"sky", rpid=3) == (
        ROLE_SERVICE, b"clock", 7), "a service beside a game is not the game"
    assert name(ROLE_GAME, pid=3, who=b"sky", rid=b"sky", rpid=3) == (ROLE_GAME, b"sky", 3)
    assert name(ROLE_APP, pid=7, who=b"clock", rid=b"paint") == (ROLE_APP, b"paint", 0)
    assert name() == (ROLE_WALLPAPER, b"aurora", 0)
    assert name(vm=0)[0] == name(alone=0)[0] == 0, "another task's, or a person's console"
    lib.moy_kstate_open(ctypes.byref(st))
    assert name()[0] == 0 and st.opened == 0


def test_a_record_says_that_its_service_had_just_started(lib):
    """However long the console was up, and whoever had opened something: it
    is the start that is to blame."""
    st = _state(lib)
    lib.moy_kstate_service(ctypes.byref(st), 7, 61000)

    def young(pid, uptime, who=b"clock", role=0, build=9):
        r = Rec()
        r.role, r.uptime_ms, r.build = role, uptime, 9
        lib.moy_crash_name(ctypes.byref(r), ctypes.byref(st), 0, pid, who)
        lib.moy_kstate_intake(ctypes.byref(st), ctypes.byref(r), build)
        return r.young
    assert young(7, 61000) == young(7, 120999) == 1
    assert young(7, 121000) == 0, "it ran its minute"
    assert young(8, 62000) == 0, "another service"
    assert young(0, 62000, None) == young(7, 62000, role=ROLE_APP) == 0
    assert young(7, 62000, build=8) == 0, "another image's"
    lib.moy_kstate_open(ctypes.byref(st))
    assert young(7, 1000) == 0, "the next boot's process 7 is another"


NOTE_MAGIC = 0x4D4F594E


def _noted(lib, notes, boot):
    rec = Rec(what=b"int_wdt")
    got = lib.moy_crash_noted(ctypes.byref(rec), (Note * 2)(*notes), boot)
    return got, rec


def test_a_reset_with_no_record_is_told_from_the_cores_last_ticks(lib):
    """The core whose ticks stopped first is the record's, whichever it is,
    and the other is beside it."""
    first = Note(7 ^ NOTE_MAGIC, 1000, 0x4201, b"mp_task")
    second = Note(7 ^ NOTE_MAGIC, 2500, 0x4202, b"moy_feed")
    for notes, core, what in (((first, second), 0, b"int_wdt, core 1 moy_feed"),
                              ((second, first), 1, b"int_wdt, core 0 moy_feed")):
        got, rec = _noted(lib, notes, 7)
        assert got and rec.core == core and rec.task == b"mp_task" and rec.pc == 0x4201
        assert rec.uptime_ms == 1024 and rec.bt[0] == 0x4202 and rec.what == what
    # The clock's wrap: the one that ticked past it is the later.
    got, rec = _noted(lib, (Note(7 ^ NOTE_MAGIC, 5, 1, b"late"),
                            Note(7 ^ NOTE_MAGIC, 0xFFFFFFF0, 2, b"early")), 7)
    assert got and rec.core == 1 and rec.task == b"early"


def test_a_note_of_another_boot_or_of_none_tells_nothing(lib):
    old, garbage = Note(6 ^ NOTE_MAGIC, 1000, 1, b"old"), Note(0xDEADBEEF, 9, 9, b"\xff" * 16)
    got, rec = _noted(lib, (old, garbage), 7)
    assert not got and rec.task == b"" and rec.pc == 0 and rec.what == b"int_wdt"
    # A boot with no state behind it (power-on) takes no note, not even of boot 0.
    assert not _noted(lib, (Note(NOTE_MAGIC, 1, 1, b"zero"), garbage), 0)[0]
    # One core's alone (an ESP32-C3 has one): nothing is said of the other.
    got, rec = _noted(lib, (Note(7 ^ NOTE_MAGIC, 1000, 1, b"mp_task"), garbage), 7)
    assert got and rec.core == 0 and rec.what == b"int_wdt" and rec.bt[0] == 0


def test_the_longest_task_names_still_make_whole_words(lib):
    got, rec = _noted(lib, (Note(7 ^ NOTE_MAGIC, 1, 1, b"a" * 16), Note(7 ^ NOTE_MAGIC, 2, 2, b"b" * 16)), 7)
    assert got and rec.task == b"a" * 15 and rec.what == b"int_wdt, core 1 " + b"b" * 11


def test_a_crash_limit_of_0_never_opens_the_console_and_an_old_state_takes_the_default(lib):
    st = _state(lib)
    st.crash_limit = 0
    for _ in range(5):
        assert _crashed(lib, st)[0] == BOOT_START
    st.crashes, st.crash_limit = 200, 200              # an older image's bytes past the ids
    lib.moy_kstate_open(ctypes.byref(st))
    assert (st.crashes, st.crash_limit) == (0, 3)


def test_a_boot_forgets_the_last_boots_open_ids(lib):
    """The OPEN ids name what the last boot's VM was running, which the record
    (if that VM died) already holds. A reboot that kept them would blame the
    next crash on an app the new boot never opened."""
    st = _state(lib)
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_APP, b"paint")
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_WALLPAPER, b"aurora")
    lib.moy_kstate_open(ctypes.byref(st))
    assert (st.open_app, st.open_wallpaper, st.boot) == (b"", b"", 2)


def test_starts_without_a_first_frame_send_the_next_boot_to_the_floor(lib):
    st = _state(lib)
    for n in range(1, BOOT_LOOP_STARTS + 1):
        assert _decide(lib, st) == (BOOT_START, 0, 0)
        assert st.unproven == n
    assert _decide(lib, st) == (BOOT_RECOVERY, WHY_BOOT_LOOP, 0)
    assert _decide(lib, st) == (BOOT_RECOVERY, WHY_BOOT_LOOP, 0)
    st.next = BOOT_START                         # RETRY on the floor
    assert _decide(lib, st) == (BOOT_START, 0, 0)
    assert st.unproven == 1
    lib.moy_boot_proven(ctypes.byref(st))
    assert st.unproven == 0


def test_a_start_after_one_that_failed_is_plain(lib):
    """No animation and no kept light twice in a row (moy_crash.h): the start
    after one that never reached the desk, and a safe one, do without."""
    st = _state(lib)
    plain = lambda: bool(lib.moy_boot_plain(ctypes.byref(st), ctypes.c_uint8(action)) & 0xFF)
    for want in (False, True, True):
        action = _decide(lib, st)[0]
        assert (action, plain()) == (BOOT_START, want)
    lib.moy_boot_proven(ctypes.byref(st))
    action = _decide(lib, st)[0]
    assert not plain()
    st.next = BOOT_SAFE
    action = _decide(lib, st)[0]
    assert plain()


def test_the_wallpaper_ledger_recovers_before_the_boot_loop_guard_trips(lib):
    """A wallpaper that kills the board is the boot loop #160's ledger was
    built for: three crashing boots strike it out, and the fourth boots
    without it. The kernel's guard must let that fourth boot START, or it
    would take the ledger's recovery away and put a kid on the floor."""
    assert BOOT_LOOP_STARTS > CrashGuard.STRIKES
    st = _state(lib)
    for _ in range(CrashGuard.STRIKES + 1):
        assert _decide(lib, st)[0] == BOOT_START


def test_each_choice_on_the_floor_is_the_next_boot_once(lib):
    st = _state(lib)
    st.unproven = 9
    st.next = BOOT_SAFE
    assert _decide(lib, st) == (BOOT_SAFE, 0, 0) and st.unproven == 1
    st.next = BOOT_REPL
    assert _decide(lib, st) == (BOOT_REPL, 0, 0) and st.unproven == 0
    assert _decide(lib, st) == (BOOT_START, 0, 0)


def test_a_failed_start_arms_the_floor_with_its_reason(lib):
    st = _state(lib)
    st.next, st.reason = BOOT_RECOVERY, WHY_VM_START
    assert _decide(lib, st) == (BOOT_RECOVERY, WHY_VM_START, 0)
    assert (st.next, st.reason) == (0, 0)
    assert _decide(lib, st)[0] == BOOT_START


def test_a_dev_test_flag_rides_one_start_and_never_the_floor(lib):
    st = _state(lib)
    st.test = TEST_VM_START
    assert _decide(lib, st) == (BOOT_START, 0, TEST_VM_START)
    assert _decide(lib, st) == (BOOT_START, 0, 0)
    st.test, st.next, st.reason = TEST_HEAP, BOOT_RECOVERY, WHY_HEAP
    assert _decide(lib, st) == (BOOT_RECOVERY, WHY_HEAP, 0)
    assert st.test == 0


def test_a_crash_names_the_app_before_the_wallpaper(lib):
    st = _state(lib)
    out = ctypes.c_char_p()
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == 0
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_WALLPAPER, b"aurora")
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == ROLE_WALLPAPER
    assert out.value == b"aurora"
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_APP, b"a-much-longer-app-id-than-fits")
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == ROLE_APP
    assert out.value == b"a-much-longer-app-id-th"
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_APP, None)
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == ROLE_WALLPAPER


def test_no_open_id_is_an_empty_string_in_the_state_itself(lib):
    # The panic wrapper copies the id with the flash cache possibly off, so the
    # empty one must live where the state does, never in flash .rodata.
    st = _state(lib)
    out = ctypes.c_char_p()
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == 0
    assert out.value == b""
    at = ctypes.cast(out, ctypes.c_void_p).value
    assert ctypes.addressof(st) <= at < ctypes.addressof(st) + ctypes.sizeof(st)

def test_a_crash_names_a_game_between_the_app_and_the_wallpaper(lib):
    st = _state(lib)
    out = ctypes.c_char_p()
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_WALLPAPER, b"aurora")
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_GAME, b"moybyte.brick_siege_lua")
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == ROLE_GAME
    assert out.value == b"moybyte.brick_siege_lua"
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_APP, b"paint")
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == ROLE_APP
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_APP, None)
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_GAME, b"")
    assert lib.moy_kstate_open_id(ctypes.byref(st), ctypes.byref(out)) == ROLE_WALLPAPER
    # the next boot's state carries no OPEN id of the last boot's
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_GAME, b"sky_run")
    lib.moy_kstate_open(ctypes.byref(st))
    assert st.open_game == b""


def test_a_games_record_names_its_process(lib):
    """The kernel's Player arms the pid of the run that ticked last beside
    its id; a record of the GAME role carries it, any other role none, and
    the game's end clears it."""
    st = _state(lib)
    lib.moy_kstate_open_pid.restype = ctypes.c_uint32
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_GAME, b"moybyte.brick_siege_lua")
    lib.moy_kstate_arm_pid(ctypes.byref(st), 41)
    assert lib.moy_kstate_open_pid(ctypes.byref(st), ROLE_GAME) == 41
    assert lib.moy_kstate_open_pid(ctypes.byref(st), ROLE_APP) == 0
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_GAME, b"")
    assert lib.moy_kstate_open_pid(ctypes.byref(st), ROLE_GAME) == 0
    lib.moy_kstate_arm(ctypes.byref(st), ROLE_GAME, b"sky_run")
    lib.moy_kstate_arm_pid(ctypes.byref(st), 7)
    lib.moy_kstate_open(ctypes.byref(st))
    assert st.open_game_pid == 0


# ---- the recovery screen ----------------------------------------------------------

_MEM = {}


def geom(lib, w, h, rot, swap, touch=0):
    """The geometry the kernel's k_geom makes: a turned panel's band and the
    faces' scratch, the kernel's PSRAM block there and kept alive here."""
    g = Geom()
    lib.moy_rgeom_init(ctypes.byref(g), w, h, rot, swap)
    g.touch = touch
    key = (w, rot)
    if key not in _MEM:
        _MEM[key] = ((u16 * (w * BAND_ROWS))(), (ctypes.c_uint64 * (SCRATCH // 8))())
    band, scratch = _MEM[key]
    if rot:
        g.band, g.band_rows = ctypes.addressof(band), BAND_ROWS
    g.scratch, g.scratch_n = ctypes.addressof(scratch), SCRATCH
    return g


def board_geom(lib, board):
    return geom(lib, *CONSOLES[board], touch=int(board in TOUCH))


def _view(lib, rec=None, serial=0, hint="Type retry, safe or repl on serial."):
    v = View()
    lib.moy_recovery_view(ctypes.byref(v), WHY_VM_START,
                          ctypes.byref(rec) if rec is not None else None,
                          b"1.2.3-test", hint.encode(), serial)
    return v


def test_the_screen_says_why_what_and_which_firmware(lib):
    v = _view(lib, _record())
    lines = [v.line[i].value.decode() for i in range(v.nlines)]
    assert lines == ["The console did not start.", "Last: fault in mp_task",
                     "app: paint", "StoreProhibited", "PC 42012345 at 00000000",
                     "Up 81 s, boot 7", "Firmware 1.2.3-test"]
    v = _view(lib)
    assert [v.line[i].value for i in range(v.nlines)] == [
        b"The console did not start.", b"Firmware 1.2.3-test"]
    v = _view(lib, serial=1)
    assert v.line[v.nlines - 1].value == b"Serial: retry, safe or repl"


def test_the_serial_protocol_keeps_its_words(lib):
    """tools/kernel_gate.py reads `sel=RETRY|SAFE|REPL` whatever the rows say."""
    lib.moy_recovery_choice_name.restype = ctypes.c_char_p
    assert [lib.moy_recovery_choice_name(i) for i in range(3)] == [b"RETRY", b"SAFE", b"REPL"]


def test_every_printable_byte_draws_in_the_kernels_scratch(lib):
    """The web screen draws a pin's own text, any printable byte, through a
    scratch it never grows: every glyph at the largest size a kernel screen
    draws in fits it, on the widest panel."""
    src = open(os.path.join(KERNEL, "moy_kernel.c")).read()
    assert "#define K_SCRATCH %d\n" % SCRATCH in src
    assert "#define K_BAND_ROWS %d\n" % BAND_ROWS in src
    g = geom(lib, 1280, 800, 0, 0)
    text = bytes(range(0x20, 0x7F))
    fb = (u16 * (1280 * 800))()
    for line in (text[i:i + 12] for i in range(0, len(text), 12)):
        w = View()
        lib.moy_web_screen_view(ctypes.byref(w), b"http://" + b"1" * 3 + b"/?pin=" + line)
        assert lib.moy_web_screen_render(fb, ctypes.byref(g), ctypes.byref(w), None) == 0


@pytest.mark.parametrize("rot", [90, 180, 270])
def test_a_rotation_is_the_ppa_s_counter_clockwise_turn(lib, rot):
    """The rotated compositor's convention (moy_rot_rect), pixel for pixel: 90 maps the
    logical (x, y) to (y, w-1-x), 270 to (h-1-y, x), 180 to (w-1-x, h-1-y).
    A turned screen draws in bands, and the bands are the unturned picture."""
    w, h = 320, 200
    lines = ["Rotate %d" % rot]
    flat = _render_geom(lib, w, h, 0, lines)
    turned = _render_geom(lib, w, h, rot, lines)
    fw = h if rot in (90, 270) else w
    for (x, y) in ((0, 0), (5, 17), (w - 1, 0), (0, h - 1), (123, 45), (w - 1, h - 1)):
        fx, fy = {90: (y, w - 1 - x), 180: (w - 1 - x, h - 1 - y),
                  270: (h - 1 - y, x)}[rot]
        assert turned[fy * fw + fx] == flat[y * w + x], (x, y)
    assert sorted(turned) == sorted(flat)


def _render_geom(lib, w, h, rot, lines, swap=0):
    g = geom(lib, w, h, rot, swap)
    v = View()
    for i, text in enumerate(lines):
        v.line[i].value = text.encode()
    v.nlines = len(lines)
    fb = (ctypes.c_uint16 * (g.fb_w * g.fb_h))()
    assert lib.moy_web_screen_render(fb, ctypes.byref(g), ctypes.byref(v), None) == 0
    return list(fb)


def test_a_turned_screen_without_a_band_draws_nothing(lib):
    g = geom(lib, 320, 200, 90, 0)
    g.band = None
    fb = (ctypes.c_uint16 * (320 * 200))()
    assert lib.moy_web_screen_render(fb, ctypes.byref(g), ctypes.byref(View()), None) != 0
    assert not any(fb)


def test_a_swapped_framebuffer_is_the_same_picture_high_byte_first(lib):
    plain = _render_geom(lib, 320, 240, 0, ["Swap"])
    swapped = _render_geom(lib, 320, 240, 0, ["Swap"], swap=1)
    assert [((p >> 8) | (p << 8)) & 0xFFFF for p in swapped] == plain


def _write_png(path, fb, w, h, rot, swap):
    import struct
    fw, fh = (h, w) if rot in (90, 270) else (w, h)
    rows = []
    for y in range(fh):
        row = bytearray(b"\0")
        for x in range(fw):
            p = fb[y * fw + x]
            if swap:
                p = ((p >> 8) | (p << 8)) & 0xFFFF
            row += bytes((((p >> 11) & 31) * 255 // 31, ((p >> 5) & 63) * 255 // 63,
                          (p & 31) * 255 // 31))
        rows.append(bytes(row))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", fw, fh, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


# ---- the plain web-console screen (no VM) ----------------------------------------

def _web(lib, board, url, pal=None):
    g = board_geom(lib, board)
    v = View()
    lib.moy_web_screen_view(ctypes.byref(v), url)
    fb = (ctypes.c_uint16 * (g.fb_w * g.fb_h))()
    assert lib.moy_web_screen_render(fb, ctypes.byref(g), ctypes.byref(v), pal) == 0
    return v, zlib.crc32(bytes(fb)), fb


@pytest.mark.parametrize("board", sorted(CONSOLES))
def test_the_plain_web_screen_says_where_to_go(lib, board):
    """What the kernel draws while no VM runs and the web console serves
    (docs/history/kernel_survival_2026-10.md section 13, answer 8; docs/history/look_2026-10.md
    step 33): the address to open, the shell's page without its QR or its
    pairing token -- and the address is what the pixels carry. With no
    address, that the console is restarting."""
    v, crc, fb = _web(lib, board, b"http://192.168.1.7/")
    lines = [v.line[i].value.decode() for i in range(v.nlines)]
    assert lines == ["Open this in a browser:", "192.168.1.7"]
    v, _crc, _fb = _web(lib, board, b"http://192.168.1.7/#t=AAAA&b=BBBB")
    assert [v.line[i].value.decode() for i in range(v.nlines)] == lines
    png = os.environ.get("MOY_RECOVERY_PNG")
    if png:
        _write_png(os.path.join(png, "web-%s.png" % board), fb, *CONSOLES[board])
    _v, other, _fb = _web(lib, board, b"http://10.0.0.2/")
    assert other != crc
    v, waiting, fb = _web(lib, board, b"")
    assert [v.line[i].value for i in range(v.nlines)] == [b"The console is restarting..."]
    assert waiting not in (crc, other)
    if png:
        _write_png(os.path.join(png, "web-restarting-%s.png" % board), fb, *CONSOLES[board])


def test_the_web_screen_keeps_a_port_and_draws_on_the_kept_ground(lib):
    v, day, _fb = _web(lib, "tdeck", b"http://192.168.1.7:8080/")
    assert [v.line[i].value for i in range(v.nlines)] == [b"Open this in a browser:",
                                                          b"192.168.1.7:8080"]
    night = (u16 * 6)(0x0884, 0xEF9F, 0xA539, 0xB55E, 0x31CB, 0x31CB)
    _v, kept, fb = _web(lib, "tdeck", b"http://192.168.1.7:8080/", night)
    assert kept != day and fb[0] == 0x8408       # Night's ground, high byte first


# ---- the first light ----------------------------------------------------------

def test_first_light_is_at_the_kept_brightness_and_never_dark(lib):
    """moy_boot.h's THE LIGHT: every level Settings' Brightness makes comes
    back as it is, its lowest too; nothing kept, or a value no Brightness
    makes, is Brightness's own default."""
    from runtime.settings_model import LEVELS
    lo, hi, default = LEVELS["brightness"]
    tops = [255 * (v - lo + 1) // (hi - lo + 1) for v in range(lo, hi + 1)]
    assert [lib.moy_boot_light(t) for t in tops] == tops and tops[0] > 0
    for bad in (-1, 0, 1, tops[0] - 1, 256):
        assert lib.moy_boot_light(bad) == tops[default - lo], bad

@pytest.mark.parametrize("board", sorted(CONSOLES))
def test_the_kernels_logo_is_the_boot_screens_picture(lib, board):
    """The kernel lights the glass with the logo before any VM (moy_boot.c),
    and the themed boot screen follows: the two are one picture, or the
    machine appears to start twice. The C raster against console.draw_splash
    on the host canvas, word for word, on every console's logical screen."""
    from runtime import console, host_canvas
    w, h = CONSOLES[board][:2]
    g = geom(lib, w, h, 0, 0)
    fb = (u16 * (w * h))()
    assert lib.moy_boot_logo_render(fb, ctypes.byref(g), None) == 0
    cv = host_canvas.make_system_canvas(w, h)
    console.draw_splash(cv)
    cv.flush_batch()
    import device_canvas
    words = memoryview(cv._buf).cast("H")
    if device_canvas.PAL565_WIRE is not device_canvas.PAL565:
        words = [((v >> 8) | (v << 8)) & 0xFFFF for v in words]
    want = list(words)
    got = list(fb)
    assert len(set(got)) >= 5
    bad = [i for i in range(w * h) if got[i] != want[i]]
    assert not bad, "%d pixels differ, first at (%d, %d): C %04x, Python %04x" % (
        len(bad), bad[0] % w, bad[0] // w, got[bad[0]], want[bad[0]])


def test_the_kernels_palettes_are_moys(lib):
    """The kernel's first light cannot read a theme, so moy_scr.c carries Moy
    Day's splash palette as a constant: held here to the theme it copies."""
    from runtime import chrome, console
    day = (u16 * 6).in_dll(lib, "moy_splash_day")
    assert bytes(day) == console.splash_pal(chrome.theme_colors("moy", "light"))


def test_moys_art_is_chromes(lib):
    """moy_scr.c draws Moy from its own copy of chrome.py's "moy" art."""
    from runtime import chrome
    from device_canvas import PAL565
    g = geom(lib, 16, 16, 0, 0)
    fb = (u16 * 256)()
    v = View()
    v.nlines = 0
    lib.moy_scr_moy.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    s = _Scr()
    s.fb, s.fb_w, s.w, s.h = ctypes.addressof(fb), 16, 16, 16
    s.px, s.stride, s.y0, s.y1 = ctypes.addressof(fb), 16, 0, 16
    for i in range(256):
        fb[i] = 0x1234
    lib.moy_scr_moy(ctypes.byref(s), 0, 0, 1)
    art = chrome._ICON_ART["moy"]
    for y in range(16):
        for x in range(16):
            ch = art[y][x] if x < len(art[y]) else "."
            want = 0x1234 if ch == "." else PAL565[int(ch, 16)]
            assert fb[y * 16 + x] == want, (x, y)


class _Scr(ctypes.Structure):
    _fields_ = [("fb", ctypes.c_void_p), ("fb_w", ctypes.c_int), ("w", ctypes.c_int),
                ("h", ctypes.c_int), ("rot", ctypes.c_int), ("swap", ctypes.c_int),
                ("band", ctypes.c_void_p), ("band_rows", ctypes.c_int),
                ("out", ctypes.c_void_p), ("out_ctx", ctypes.c_void_p),
                ("scratch", ctypes.c_void_p), ("scratch_n", ctypes.c_size_t),
                ("px", ctypes.c_void_p), ("stride", ctypes.c_int), ("y0", ctypes.c_int),
                ("y1", ctypes.c_int), ("dx0", ctypes.c_int), ("dx1", ctypes.c_int),
                ("fails", ctypes.c_int)]


def test_the_watchdog_s_reason_fits_the_record_whole():
    """moy_wd.c formats the task watchdog's reason into the record's `what`
    with the board's timeout: every timeout a board can set (ESP-IDF's
    range ends at 60 s) reads whole, never cut to "no frame in 1"."""
    import json
    with open(os.path.join(KERNEL, "moy_crash.h"), encoding="utf-8") as f:
        cap = int(next(ln.split()[2] for ln in f if ln.startswith("#define MOY_CRASH_WHAT_LEN")))
    with open(os.path.join(ROOT, "native", "moy_spine", "strings", "en.json"),
              encoding="utf-8") as f:
        hung = json.load(f)["strings"]["recovery.hung"]
    assert len(hung.replace("%u", "60")) < cap, (hung, cap)
