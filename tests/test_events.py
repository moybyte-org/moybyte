"""Clock and events, the Python half (docs/os_2026-11.md section 7, phase 1
step 4): the event record and the per-source rings of native/moy_input
(moy_event.h), the writers that stamp them, their readers, and the wake-source
registry of runtime/system/moybyte.py -- on CPython through the host's binding
and on the desktop MicroPython through the module the boards import."""

import array
import time
import ctypes
import subprocess

import pytest

import runtime  # noqa: F401
from runtime import moy_input as mi
from runtime import moy_evq
from runtime import moybyte
from runtime.ticks import _ticks_ms, _ticks_add
from unix_mp import find_unix_mp, require_unix_mp, runtime_tree

F = mi.EV_FIELDS


@pytest.fixture(autouse=True)
def _clock():
    yield
    mi.pin_clock(0)


def read(t, r, cap=64):
    buf = array.array("i", [0] * (F * cap))
    n = t.events(buf, r)
    return [tuple(buf[i * F:(i + 1) * F]) for i in range(n)]


def kinds(recs):
    return [(e[mi.EV_KIND], e[mi.EV_A], e[mi.EV_B]) for e in recs]


# -- the record ----------------------------------------------------------------------

def test_the_record_is_sixteen_bytes_in_the_designs_order():
    assert ctypes.sizeof(mi._Event) == 16
    assert [f[0] for f in mi._Event._fields_] == ["t_us", "src", "kind", "prov", "a", "id", "b"]
    assert mi.EV_VERSION == 1


def test_a_record_carries_its_sources_slot_and_generation():
    t = mi.InputTable()
    k = t.source("kbd")
    r = t.reader()
    k.set_button("a", True)
    (e,) = read(t, r)
    slot = k.h & 0xFF
    assert e[mi.EV_SRC] == (1 << 8) | slot == k.ring()[5]


# -- the writers ---------------------------------------------------------------------

def test_a_button_that_changes_is_a_record_and_one_reasserted_is_none():
    t = mi.InputTable()
    s = t.source("pad")
    r = t.reader()
    s.set_button("a", True)
    s.set_button("a", True)
    s.set_button("x", True)
    s.release_all()
    a, x = mi.NAMES.index("a"), mi.NAMES.index("x")
    assert kinds(read(t, r)) == [(mi.EV_BTN, a, 1), (mi.EV_BTN, x, 1), (mi.EV_BTN, a, 0), (mi.EV_BTN, x, 0)]


def test_the_tables_release_all_lets_every_held_button_go_as_records():
    t = mi.InputTable()
    s = t.source("pad")
    s.set_button("left", True)
    r = t.reader()
    t.release_all()
    assert kinds(read(t, r)) == [(mi.EV_BTN, 0, 0)]


def test_a_one_shot_key_is_down_text_and_up_with_its_hid_usage():
    t = mi.InputTable()
    k = t.source("kbd")
    r = t.reader()
    k.key(ord("A"))
    usage = 0x04 | (mi.SHIFT << 8)
    assert kinds(read(t, r)) == [(mi.EV_KEY_DOWN, usage, ord("A")), (mi.EV_TEXT, 0, ord("A")),
                                 (mi.EV_KEY_UP, usage, ord("A"))]


def test_a_key_level_is_down_when_it_starts_and_up_when_it_changes():
    t = mi.InputTable()
    k = t.source("kbd")
    r = t.reader()
    mi._lib().moy_input_set_key(t._t, k.h, ord("w"))
    mi._lib().moy_input_set_key(t._t, k.h, ord("w"))
    mi._lib().moy_input_set_key(t._t, k.h, mi.event(ord("z"), mi.CTRL))
    mi._lib().moy_input_set_key(t._t, k.h, 0)
    w, z = 0x1A, 0x1D | (mi.CTRL << 8)
    ctrl_z = mi.event(ord("z"), mi.CTRL)
    assert kinds(read(t, r)) == [
        (mi.EV_KEY_DOWN, w, ord("w")), (mi.EV_TEXT, 0, ord("w")),
        (mi.EV_KEY_UP, w, ord("w")), (mi.EV_KEY_DOWN, z, ctrl_z), (mi.EV_TEXT, 0, 0x1A),
        (mi.EV_KEY_UP, z, ctrl_z)]


@pytest.mark.parametrize("ev,usage", [
    (ord("a"), 0x04), (ord("Z"), 0x1D | 0x200), (ord("1"), 0x1E), (ord("!"), 0x1E | 0x200),
    (ord("0"), 0x27), (ord("#"), 0x20 | 0x200), (ord("~"), 0x35 | 0x200), (13, 0x28),
    (10, 0x28), (27, 0x29), (8, 0x2A), (9, 0x2B), (32, 0x2C), (0x7F, 0x4C),
    (mi.KEY_F1, 0x3A), (mi.KEY_F1 + 11, 0x45), (mi.KEY_RIGHT, 0x4F), (mi.KEY_LEFT, 0x50),
    (mi.KEY_DOWN, 0x51), (mi.KEY_UP, 0x52), (mi.KEY_PGUP, 0x4B), (mi.KEY_PGDN, 0x4E),
    (mi.event(ord("c"), mi.CTRL | mi.ALT), 0x06 | 0x500), (3, 0x06 | 0x100), (0xE9, 0),
])
def test_a_key_event_maps_to_its_us_layout_usage_and_modifiers(ev, usage):
    assert mi.hid_usage(ev) == usage


def test_the_usage_inverts_the_ble_keyboards_table():
    hid = mi._lib()
    hid.moy_hid_event.argtypes = [ctypes.c_uint8, ctypes.c_uint8, ctypes.c_bool]
    hid.moy_hid_event.restype = ctypes.c_int32
    for u in list(range(0x04, 0x32)) + list(range(0x33, 0x4F)):
        for shift in (0, 2):
            ev = hid.moy_hid_event(u, shift, False)
            if ev == 0:
                continue
            back = mi.hid_usage(ev)
            assert hid.moy_hid_event(back & 0xFF, 2 if back & 0x200 else 0, False) == ev, hex(u)


def test_a_touch_is_down_then_moves_then_up_and_a_still_finger_writes_nothing():
    t = mi.InputTable()
    s = t.source("touch")
    r = t.reader()
    s.point(10, 20, True, True)
    s.point(10, 20, True)
    s.point(12, 20, True)
    s.point(12, 20, False)
    s.point(12, 20, False)
    recs = read(t, r)
    assert kinds(recs) == [(mi.EV_TOUCH_DOWN, 0, 10 << 16 | 20), (mi.EV_TOUCH_MOVE, 0, 12 << 16 | 20),
                           (mi.EV_TOUCH_UP, 0, 12 << 16 | 20)]
    assert {e[mi.EV_ID] for e in recs} == {0}


def test_a_press_edge_while_down_is_a_lift_and_a_new_touch():
    t = mi.InputTable()
    s = t.source("touch")
    s.point(1, 1, True, True)
    r = t.reader()
    s.point(5, 5, True, True)
    assert kinds(read(t, r)) == [(mi.EV_TOUCH_UP, 0, 1 << 16 | 1), (mi.EV_TOUCH_DOWN, 0, 5 << 16 | 5)]


def test_the_merge_reads_what_it_read_before_the_records():
    """The latches drive the frame unchanged: a reader changes nothing."""
    t = mi.InputTable()
    k = t.source("kbd")
    t.reader()
    for c in (0x61, 0x61, 0x62):
        k.key(c)
    seen = []
    for _ in range(6):
        t.begin_frame()
        seen.append(t.last_key)
    assert seen == [0x61, 0, 0x61, 0x62, 0, 0]


# -- provenance and placement --------------------------------------------------------

def test_a_source_is_polled_unless_it_names_another_provenance():
    t = mi.InputTable()
    s = t.source("touch")
    assert s.ring() == (mi.EV_DEPTH, 0, 0, mi.PROV_POLL, False, s.ring()[5])
    b = t.source("ble")
    b.set_events(mi.PROV_FIFO, 16)
    i = t.source("ball")
    i.set_events(mi.PROV_ISR, 5)
    assert b.ring()[:5] == (16, 0, 0, mi.PROV_FIFO, False)
    assert i.ring()[:5] == (8, 0, 0, mi.PROV_ISR, True)    # internal, a power of two
    r = t.reader()
    s.point(0, 0, True, True)
    b.set_button("a", True)
    assert [e[mi.EV_PROV] for e in read(t, r)] == [mi.PROV_POLL, mi.PROV_FIFO]
    with pytest.raises(ValueError):
        s.set_events(7, 8)


# -- ring sources: what leases and device APIs bring --------------------------------

def test_a_ring_source_names_where_its_records_came_from():
    t = mi.InputTable()
    g = t.ring_source("gpio5", mi.PROV_ISR, 8)
    r = t.reader()
    t.source("touch").point(1, 2, True, True)
    g.post(mi.EV_EDGE, 5, 0, 1)
    recs = read(t, r)
    assert [(t.src_name(e[mi.EV_SRC]), e[mi.EV_KIND], e[mi.EV_PROV]) for e in recs] == [
        ("touch", mi.EV_TOUCH_DOWN, mi.PROV_POLL), ("gpio5", mi.EV_EDGE, mi.PROV_ISR)]
    src = g.ring()[5]
    assert recs[1][mi.EV_SRC] == src and src & 0xFF >= mi.SOURCES
    g.close()
    assert t.src_name(src) is None
    with pytest.raises(ValueError):
        g.ring()
    again = t.ring_source("gpio5", mi.PROV_ISR, 8)
    assert again.ring()[5] != src                 # the slot's next generation
    assert again.ring()[5] & 0xFF == src & 0xFF


def test_a_ring_sources_handle_names_it_until_it_closes():
    """moy_input_source_name answers for a ring source as for a latch: a
    driver keeps its ring while its handle still names it, and opens another
    only when it does not (native/moy_usb/moy_usb.c and its siblings)."""
    t = mi.InputTable()
    g = t.ring_source("usb", mi.PROV_FIFO, 8)
    buf = ctypes.create_string_buffer(32)
    assert mi._lib().moy_input_source_name(t._t, g.h, buf, 32) == mi.OK
    assert buf.value == b"usb"
    g.close()
    assert mi._lib().moy_input_source_name(t._t, g.h, buf, 32) != mi.OK


def test_a_reader_of_one_source_reads_it_alone_and_nothing_once_it_closes():
    """A lease's edges reach its own process's wake (moy_input_reader_only)."""
    t = mi.InputTable()
    a = t.ring_source("gpio4", mi.PROV_ISR, 8)
    b = t.ring_source("gpio5", mi.PROV_ISR, 8)
    r = t.reader(1 << mi.EV_EDGE, a.h)
    b.post(mi.EV_EDGE, 5, 0, 1)
    a.post(mi.EV_EDGE, 4, 0, 1)
    assert t.pending(r) == 1 and [e[mi.EV_A] for e in read(t, r)] == [4]
    a.close()
    again = t.ring_source("gpio6", mi.PROV_ISR, 8)      # the closed slot, taken again
    again.post(mi.EV_EDGE, 6, 0, 1)
    assert t.pending(r) == 0 and read(t, r) == []
    with pytest.raises(ValueError):
        t.reader(1 << mi.EV_EDGE, a.h)


def test_an_isr_ring_is_internal_and_stops_at_its_ceiling():
    t = mi.InputTable()
    assert t.ring_source("gpio5", mi.PROV_ISR, 4096).ring()[0] == mi.EV_ISR_DEPTH_MAX
    assert t.ring_source("uart1", mi.PROV_FIFO, 4096).ring()[0] == 1024


def test_the_isr_writer_is_iram_only_where_a_board_takes_it():
    """moy_input.h MOY_INPUT_ISR_IRAM: an idle S3 console pays no internal RAM
    for an ISR it never opens (the start probe holds its idle internal SRAM
    to a 2 KiB band of its history, and this text cost 256 B of it), and both P4s keep the writer hot."""
    from pathlib import Path
    from tools import board_config
    root = Path(__file__).resolve().parent.parent / "firmware"
    takes = {d: ("MOY_INPUT_ISR_IRAM", 1) in board_config.input_defines(root / d)
             for d in ("lilygo_t_deck_plus_mainline", "guition_jc3248w535",
                       "esp32_p4_wifi6_touch_lcd_7b", "guition_jc8012p4a1c")}
    assert takes == {"lilygo_t_deck_plus_mainline": False, "guition_jc3248w535": False,
                     "esp32_p4_wifi6_touch_lcd_7b": True, "guition_jc8012p4a1c": True}


def test_ring_sources_are_counted_and_a_closed_one_is_taken_again():
    t = mi.InputTable()
    rs = [t.ring_source("r%d" % i, mi.PROV_FIFO, 4) for i in range(mi.RING_SOURCES)]
    with pytest.raises(OSError):
        t.ring_source("one more", mi.PROV_FIFO, 4)
    rs[3].close()
    t.ring_source("one more", mi.PROV_FIFO, 4)
    with pytest.raises(ValueError):
        t.ring_source("", mi.PROV_FIFO, 4)
    with pytest.raises(ValueError):
        t.ring_source("bad", 7, 4)


def test_a_task_ring_source_takes_from_the_rings_row_and_an_isr_ring_is_internal():
    import gc
    from runtime import moy_play as mp
    gc.collect()                        # rings other tests left as garbage
    assert mp.share_use("tdeck")
    try:
        t = mi.InputTable()
        before = mp.share_held(mp.SHARE_RINGS)
        f = t.ring_source("uart1", mi.PROV_FIFO, 64)
        took = mp.share_held(mp.SHARE_RINGS) - before
        assert took >= 64 * 16 and f.ring()[3:5] == (mi.PROV_FIFO, False)
        i = t.ring_source("gpio5", mi.PROV_ISR, 64)
        assert mp.share_held(mp.SHARE_RINGS) - before == took
        assert i.ring()[3:5] == (mi.PROV_ISR, True)
        f.close()
        i.close()
        assert mp.share_held(mp.SHARE_RINGS) == before
        # the T-Deck's row is 16 KiB: a source whose ring it cannot hold has none
        with pytest.raises(MemoryError):
            t.ring_source("big", mi.PROV_FIFO, 1024)
        assert mp.share_held(mp.SHARE_RINGS) == before
    finally:
        mp.share_use(None)


def test_a_ring_opened_before_the_line_switch_gives_back_what_it_took_after_it():
    """The ledger's rows outlive share_use: a table and its ring opened before
    it and freed after it give back exactly the bytes they booked."""
    import gc
    from runtime import moy_play as mp
    gc.collect()
    before = mp.share_held(mp.SHARE_RINGS)
    old = mi.InputTable()
    old.ring_source("uart0", mi.PROV_FIFO, 64)
    took = mp.share_held(mp.SHARE_RINGS) - before
    assert took >= 64 * 16
    old.cycle = old                     # garbage only the collector frees
    del old
    was = gc.isenabled()
    gc.disable()
    try:
        assert mp.share_use("tdeck")
        assert mp.share_held(mp.SHARE_RINGS) == before + took
        gc.collect()
        assert mp.share_held(mp.SHARE_RINGS) == before
    finally:
        mp.share_use(None)
        if was:
            gc.enable()


def test_an_isr_ring_counts_its_drops_once_where_its_readers_find_them():
    t = mi.InputTable()
    g = t.ring_source("gpio5", mi.PROV_ISR, 4)
    a, b = t.reader(), t.reader()
    keys = t.reader(mi.EV_KEYS)
    for i in range(10):
        g.post(mi.EV_EDGE, 5, 0, i & 1)
    assert g.ring()[1:3] == (4, 0)                # nothing counted until a reader looks
    recs = read(t, a)
    assert kinds(recs) == [(mi.EV_LOST, 0, 6)] + [(mi.EV_EDGE, 5, i & 1) for i in range(6, 10)]
    assert g.ring()[2] == 6
    assert kinds(read(t, b))[0] == (mi.EV_LOST, 0, 6)
    assert g.ring()[2] == 6                       # the same six, counted once
    assert read(t, keys) == [] and g.ring()[2] == 6
    for i in range(4):                            # a reader that keeps up loses nothing
        g.post(mi.EV_EDGE, 5, 0, i & 1)
        assert len(read(t, a)) == 1
    read(t, b)
    assert g.ring()[2] == 6


def test_a_tap_burst_the_ring_can_hold_arrives_whole_however_late_the_read():
    """The lost-tap rule on the host: every edge an ISR writes while the frame
    is away (a collection) is read when it comes back, in order, stamped when
    it happened, as long as the ring's depth covers the burst."""
    t = mi.InputTable()
    g = t.ring_source("gpio5", mi.PROV_ISR, 64)
    r = t.reader()
    for i in range(60):
        mi.pin_clock(1000 + 500 * i)
        g.post(mi.EV_EDGE, 5, 0, (i + 1) & 1)
    recs = read(t, r, cap=80)
    assert [e[mi.EV_KIND] for e in recs] == [mi.EV_EDGE] * 60
    assert [e[mi.EV_B] for e in recs] == [(i + 1) & 1 for i in range(60)]
    stamps = [e[mi.EV_T] for e in recs]
    assert {(b - a) & ((1 << 30) - 1) for a, b in zip(stamps, stamps[1:])} == {500}
    assert g.ring()[2] == 0


def test_a_closed_isr_writer_writes_nothing():
    t = mi.InputTable()
    g = t.ring_source("gpio5", mi.PROV_ISR, 4)
    r = t.reader()
    g.close()
    g.post(mi.EV_EDGE, 5, 0, 1)                   # the detached writer: a no-op
    assert read(t, r) == []


# -- rings, drops and readers --------------------------------------------------------

def test_a_full_ring_drops_its_oldest_and_the_reader_reads_the_gap():
    t = mi.InputTable()
    s = t.source("pad")
    s.set_events(mi.PROV_POLL, 4)
    r = t.reader()
    for i in range(10):
        s.post(mi.EV_EDGE, i, 0, 1)
    assert s.ring()[1:3] == (4, 6)
    recs = read(t, r)
    assert kinds(recs) == [(mi.EV_LOST, 0, 6)] + [(mi.EV_EDGE, i, 1) for i in range(6, 10)]
    assert read(t, r) == []


def test_drops_count_only_against_a_reader_that_had_not_read():
    t = mi.InputTable()
    s = t.source("pad")
    s.set_events(mi.PROV_POLL, 4)
    for i in range(10):                         # nobody reads: nothing is lost
        s.post(mi.EV_EDGE, i)
    assert s.ring()[2] == 0
    r = t.reader()
    for i in range(4):
        s.post(mi.EV_EDGE, i)
        assert len(read(t, r)) == 1             # a reader that keeps up loses nothing
    for i in range(4):
        s.post(mi.EV_EDGE, i)
    assert s.ring()[2] == 0


def test_a_reader_of_keys_does_not_lose_by_touches_it_never_wanted():
    t = mi.InputTable()
    k = t.source("kbd")
    k.set_events(mi.PROV_POLL, 4)
    keys = t.reader(mi.EV_KEYS)
    for i in range(10):
        k.post(mi.EV_EDGE, i)
    assert k.ring()[2] == 0
    assert t.pending(keys) == 0
    k.key(ord("q"))
    assert t.pending(keys) == 3
    assert [e[mi.EV_KIND] for e in read(t, keys)] == [mi.EV_KEY_DOWN, mi.EV_TEXT, mi.EV_KEY_UP]


def test_records_merge_oldest_first_across_sources_through_the_clocks_wrap():
    t = mi.InputTable()
    a, b = t.source("one"), t.source("two")
    r = t.reader()
    mi.pin_clock(0xFFFFFFF0)
    a.post(mi.EV_EDGE, 1)
    mi.pin_clock(0x00000010)                    # past the wrap
    a.post(mi.EV_EDGE, 3)
    mi.pin_clock(0xFFFFFFF8)
    b.post(mi.EV_EDGE, 2)
    mi.pin_clock(0x00000020)
    recs = read(t, r)
    assert [e[mi.EV_A] for e in recs] == [1, 2, 3]
    ts = [e[mi.EV_T] for e in recs]
    assert all(0 <= x < (1 << 30) for x in ts)
    ages = [(ts[-1] - x) & ((1 << 30) - 1) for x in ts]
    assert ages == [0x20, 0x18, 0]


def test_a_reader_starts_at_the_records_written_after_it():
    t = mi.InputTable()
    s = t.source("pad")
    s.post(mi.EV_EDGE, 1)
    r = t.reader()
    s.post(mi.EV_EDGE, 2)
    assert [e[mi.EV_A] for e in read(t, r)] == [2]


def test_a_buffer_takes_as_many_records_as_fit_and_the_rest_wait():
    t = mi.InputTable()
    s = t.source("pad")
    r = t.reader()
    for i in range(5):
        s.post(mi.EV_EDGE, i)
    assert [e[mi.EV_A] for e in read(t, r, cap=3)] == [0, 1, 2]
    assert t.pending(r) == 2
    assert [e[mi.EV_A] for e in read(t, r, cap=3)] == [3, 4]


def test_the_readers_are_counted_and_a_freed_one_is_taken_again():
    t = mi.InputTable()
    got = [t.reader() for _ in range(8)]
    with pytest.raises(OSError):
        t.reader()
    t.reader_free(got[3])
    assert t.reader() == got[3]
    with pytest.raises(ValueError):
        t.reader_free(99)


def test_the_vm_stop_frees_every_reader_of_the_kernels_table():
    """The kernel's table outlives a VM stop, and only the VM's processes
    take its readers: the stop frees them all, or each stop would leave the
    shell's poll reader taken until every wake's call fails with ENOSPC."""
    t = mi.kernel()
    got = []
    try:
        while True:
            got.append(t.reader())
    except OSError:
        pass
    assert got
    mi._lib().moy_input_vm_stop()
    again = [t.reader() for _ in range(8)]
    assert sorted(again) == list(range(8))
    for r in got:                       # the ones this worker's other tests hold stay taken
        t.reader_free(r)


def test_a_post_refuses_the_readers_own_kind():
    t = mi.InputTable()
    with pytest.raises(ValueError):
        t.source("pad").post(mi.EV_LOST)


# -- the wake-source registry --------------------------------------------------------

@pytest.fixture
def wakes():
    w = moybyte.Wakes()
    w.bind(mi.InputTable())
    return w


def _fired(wakes):
    """The registry's timers the kernel's run finds gone off (moy_evq.h,
    TIMERS: a VM queue's timer posts nothing and is taken by its id)."""
    moy_evq.timers_run()
    got = []
    wid = moy_evq.fired()
    while wid:
        if wid in wakes.by_id:
            got.append(wid)
        wid = moy_evq.fired()
    return got


def test_timers_are_the_kernel_s_and_wake_no_earlier_than_asked(wakes):
    hits = []
    e = wakes.every(100, lambda: hits.append("e"))
    a = wakes.after(300, lambda: hits.append("a"))
    pid = wakes.by_id[e][moybyte._OWNER]
    assert moy_evq.timers(pid) >= 2 and e != a
    assert _fired(wakes) == []
    time.sleep(0.12)
    assert _fired(wakes) == [e]
    time.sleep(0.25)
    got = _fired(wakes)
    assert sorted(got) == sorted([e, a])
    for wid in got:
        wakes.call(wid)
    assert sorted(hits) == ["a", "e"]
    assert a not in wakes.by_id                 # an `after` is spent by its call
    wakes.cancel(e)
    assert e not in wakes.by_id and not moy_evq.timer_cancel(pid, e)


def test_a_late_every_keeps_its_period_and_does_not_burst(wakes):
    e = wakes.every(10, lambda: None)
    time.sleep(0.1)
    assert _fired(wakes) == [e]                 # ten periods missed, one call
    assert _fired(wakes) == []
    time.sleep(0.02)
    assert _fired(wakes) == [e]
    wakes.cancel(e)


def test_an_on_wake_is_due_while_its_source_has_records_and_reads_them(wakes):
    t = wakes.table
    k = t.source("kbd")
    p = t.source("pad")
    got = []
    buf = array.array("i", [0] * (F * 8))

    def on_key():
        n = wakes.events(buf)
        got.extend(buf[i * F + mi.EV_KIND] for i in range(n))

    wid = wakes.on("keys", on_key)
    out = [0] * 4
    p.set_button("a", True)
    assert wakes.pending(out) == 0
    k.key(ord("x"))
    assert wakes.pending(out) == 1 and out[0] == wid
    wakes.call(wid)
    assert got == [mi.EV_KEY_DOWN, mi.EV_TEXT, mi.EV_KEY_UP]
    assert wakes.pending(out) == 0
    # A name that is no input source is a message name (the service model,
    # docs/os_2026-11/processes.md section 1): a message wake on its
    # process's event queue, never a due input wake; only no name at all is
    # refused.
    mid = wakes.on("lora", on_key)
    assert wakes.by_id[mid] in wakes.mail and wakes.by_id[mid] not in wakes.list
    assert wakes.pending(out) == 0
    wakes.cancel(mid)
    with pytest.raises(ValueError):
        wakes.on("", on_key)


def test_a_process_ending_takes_its_wakes_and_readers(wakes):
    wakes.every(5, lambda: None)
    wakes.on("touch", lambda: None)
    pid = wakes.list[0][1]
    buf = array.array("i", [0] * F)
    wakes.events(buf)                           # its own reader
    assert wakes.readers
    wakes.end(pid)
    assert wakes.list == [] and wakes.by_id == {} and wakes.readers == {}
    assert len([wakes.table.reader() for _ in range(8)]) == 8   # every reader free again


def test_the_workstation_binds_the_registry_to_its_input():
    from runtime.host_app import build_workstation
    ws = build_workstation()
    assert moybyte.WAKES.table is ws.input
    buf = array.array("i", [0] * (F * 4))
    moybyte.events(buf)
    ws.input.source("local").set_button("a", True)
    n = moybyte.events(buf)
    assert n == 1 and buf[mi.EV_KIND] == mi.EV_BTN
    assert moybyte.source(buf[mi.EV_SRC]) == "local" and buf[mi.EV_PROV] == moybyte.PROV_POLL
    assert moybyte.source(0xFFFF) is None


# -- the desktop MicroPython ---------------------------------------------------------

VM_SCRIPT = r'''
import sys
sys.path[:0] = [@TREE@]
import gc, array, time
import moy_input as I
t = I.HostInputTable()
s = t.source("pad")
r = t.reader()
buf = array.array("i", [0] * (I.EV_FIELDS * 8))
def frame(n):
    while n:
        s.set_button("a", n & 1)
        s.point(n & 63, 5, True, n == 8)
        t.events(buf, r)
        t.pending(r)
        n -= 1
before = 0                  # the global's slot made before the count
frame(4)
gc.collect()
before = gc.mem_alloc()
frame(400)
print("ALLOC", gc.mem_alloc() - before)
s.post(I.EV_EDGE, 7, 0, 1)
n = t.events(buf, r)
age = (time.ticks_us() - buf[I.EV_T]) & ((1 << 30) - 1)
print("REC", n, buf[I.EV_KIND], buf[I.EV_A], buf[I.EV_PROV], 0 <= age < 1000000)
g = t.ring_source("gpio5", I.PROV_ISR, 64)
u = t.ring_source("uart1", I.PROV_FIFO, 64)
def ring_frame(n):
    while n:
        g.post(I.EV_EDGE, 5, 0, n & 1)
        u.post(I.EV_UART, 1, 0, n)
        t.events(buf, r)
        n -= 1
ring_frame(4)
gc.collect()
before = gc.mem_alloc()
ring_frame(400)
print("RINGS", gc.mem_alloc() - before)
print("NAMES", t.src_name(g.ring()[5]), t.src_name(u.ring()[5]), g.ring()[3:5], u.ring()[3:5])
g.close()
u.close()
import moybyte
moybyte.bind(t)
moybyte.events(buf)
gc.collect()
before = gc.mem_alloc()
for _ in range(200):
    moybyte.events(buf)
print("MOYBYTE", gc.mem_alloc() - before)
out = [0] * 4
moybyte.every(1, lambda: None)
w = moybyte.WAKES
gc.collect()
before = gc.mem_alloc()
for _ in range(200):
    w.pending(out)
print("DUE", gc.mem_alloc() - before)
'''


def _vm(exe, tmp_path, tag):
    script = tmp_path / ("events_%s.py" % tag)
    script.write_text(VM_SCRIPT.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([str(exe), str(script)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_on_the_vm_reading_events_and_the_registry_allocate_nothing(tmp_path):
    exe = require_unix_mp("moy_input", why="the event rings on the VM a board runs")
    exes = [("desktop", exe)]
    board = find_unix_mp("moy_input", board_model=True)
    if board is not None:
        exes.append(("board", board))
    for tag, x in exes:
        out = _vm(x, tmp_path, tag)
        assert "ALLOC 0\n" in out, (tag, out)
        assert "MOYBYTE 0\n" in out, (tag, out)
        assert "DUE 0\n" in out, (tag, out)
        assert "RINGS 0\n" in out, (tag, out)
        assert "NAMES gpio5 uart1 (%d, True) (%d, False)" % (mi.PROV_ISR, mi.PROV_FIFO) in out, \
            (tag, out)
        assert "REC 1 %d 7 %d True" % (mi.EV_EDGE, mi.PROV_POLL) in out, (tag, out)
