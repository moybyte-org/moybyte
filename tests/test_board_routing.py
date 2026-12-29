"""The routing greps: which shared body a board takes, and that a fallback
rung is absent.

Everything here reads SOURCE TEXT, and stays a grep on purpose: each pin is
that a board still CALLS a shared helper, that a mechanism is defined ONCE
(a body count, an absence), or a build/C fact no host test can execute. The
behaviour behind every one of these is executed elsewhere -- the docstrings
name where -- and a grep that pinned an implementation line an executable
test already covers was deleted from this file, not kept beside it.

The T-Deck (`ROOT`) is the main subject: it is the board whose boot the other
console boards' spines were carved from. `tests/board_source.runtime_text`
resolves a board's module PLUS every shared body it delegates to, so a grep
keeps asking its question after a body moves into a spine.
"""

import ast
import re
from pathlib import Path

from board_source import runtime_text

from tools import board_config
from tools.board_config import runtime_file


ROOT = Path("firmware/lilygo_t_deck_plus_mainline")
DEVICE = Path("device")
NATIVE = Path("native")
PATCHES = Path("patches")
_REPO = Path(__file__).resolve().parent.parent


def _staged():
    """The shared modules a FRESH T-Deck build freezes, by destination name --
    `build.sh` stages every module under `runtime/` (flat, `host/` aside)
    except the files `board.toml` denies, so the question is asked of the
    staged set."""
    from tools.board_config import staged_modules
    return staged_modules(_REPO / ROOT, _REPO)


def _device_backend_src():
    """The device backend's source, as the greps below mean it: the board's
    `moy_runtime` and every spine it delegates to, `device_api` (the device
    re-export home of make_api), the one `cart_api` body and `device_boot`
    -- read through `_staged()` on purpose, which asserts the spine really is
    staged onto this board -- and the kernel's frame (native/moy_kernel's
    loop and its VM-side stages, moy_input's input stage)."""
    return "\n".join((
        runtime_text(ROOT / "modules" / "moy_runtime.py"),
        (DEVICE / "bus_store.py").read_text(encoding="utf-8"),
        (DEVICE / "device_api.py").read_text(encoding="utf-8"),
        Path("runtime/run/cart_api.py").read_text(encoding="utf-8"),
        _staged()["device_boot.py"].read_text(encoding="utf-8"),
    ) + _kernel_frame())


def _kernel_frame():
    return tuple((NATIVE / rel).read_text(encoding="utf-8") for rel in (
        "moy_kernel/moy_loop.c", "moy_kernel/moy_loop_board.c",
        "moy_input/modmoy_input.c"))


def _panel_src():
    """This board's panel backend: the boot that builds the kernel's banded
    compositor over it, and its native driver. The compositor's frame state
    machine is executed by tests/test_banded_panel.py."""
    return (
        (ROOT / "modules" / "moy_runtime.py").read_text(encoding="utf-8"),
        ((_REPO / "native" / "moy_lcd" / "modmoy_lcd.c")).read_text(encoding="utf-8"),
    )


def _flush_src():
    """The SHARED banded-flush engine (native/moy_flush): the core-0 feeder,
    the bounce slots and their pacing, the kick/drain handoff and the PUMP
    meters. The panel modules keep their transports."""
    return (NATIVE / "moy_flush" / "moy_flush.c").read_text(encoding="utf-8")


# -- the boot spine's services --------------------------------------------------

def test_ota_updater_wired_into_run_desktop_with_rollback_confirm():
    """The updater is CONSTRUCTED by this board (its SD gate is this board's
    alone); the boot verdict is the spine's (`report_update`) and the rollback
    confirm the kernel loop's, executed in tests/test_ota_health.py,
    tests/test_device_boot.py and tests/test_moy_loop.py."""
    runtime = _device_backend_src()

    assert "import moy_ota" in runtime
    # The gate and the staging dir both FOLLOW THE STORE: a T-Deck with no card
    # keeps a writable store on internal flash, and an updater that went on
    # bracketing the SD bus and staging onto /sd/update would be aimed at a
    # card that is not there.
    assert "ws.updater = moy_ota.OtaUpdater(ws.with_sd, update_dir=update_dir)" in runtime
    assert "(None if self.on_sd else self._flash_update)" in runtime
    assert "ws.updater.mark_valid()" not in runtime


def test_ota_online_wired_and_console_has_online_flow():
    """run_desktop hands the wifi service to the updater for online updates;
    the rows and phases are executed in tests/test_remote_update.py and
    tests/test_web_update.py."""
    runtime = _device_backend_src()
    assert "ws.updater.set_wifi(ws.wifi, go_online=lambda: autoconnect_wifi(ws.wifi))" in runtime


def test_micropython_native_sd_shares_display_spi_host():
    """The live SD path attaches the card to the host esp_lcd already
    initialized (moy_sd) instead of re-running spi_bus_initialize like
    machine.SDCard, which hangs the shared bus once the panel is up. The Python
    half is executed in tests/test_moybyte_sd.py; the C module and the board's
    session routing are pinned here."""
    face = (NATIVE / "moy_sd" / "modmoy_sd.c").read_text(encoding="utf-8")
    mod = (NATIVE / "moy_sd" / "moy_sd.c").read_text(encoding="utf-8")
    cmake = (NATIVE / "moy_sd" / "micropython.cmake").read_text(encoding="utf-8")
    runtime = _device_backend_src()

    # The card's C attaches (init_device) to the panel's SPI2 rather than
    # re-initializing the bus; the module is its Python face.
    assert "MP_REGISTER_MODULE(MP_QSTR_moy_sd" in face
    assert "sdspi_host_init_device" in mod
    attach = mod[mod.index("#elif defined(MOY_HAS_SPI2_SD_CS)"):mod.index("#elif defined(MOY_HAS_SPI3_CS)")]
    assert "SD_SPI_ATTACH" in attach
    attach = mod[mod.index("static int spi_attach("):mod.index("err = sdspi_host_init();")]
    assert attach.index("#if !defined(SD_SPI_ATTACH)") < attach.index("spi_bus_initialize")
    assert "sdmmc_read_sectors" in mod and "sdmmc_write_sectors" in mod
    assert "target_link_libraries(usermod INTERFACE usermod_moy_sd)" in cmake

    # The SD session is wrapped so it drains any in-flight panel DMA first (the
    # double-buffer SD-vs-panel mutual exclusion), but still delegates to the
    # native live-mount path.
    assert "_ws.with_sd = store.session" in runtime
    assert "return moybyte_sd.with_sd_live(fn)" in runtime
    # can_manage defaults to "the store root is known" inside the shared
    # console.build_console (the runtime hands it carts_root).
    assert "build_console(comp, game, inp, carts, moy_carts, carts_root, make_api" in runtime
    assert "ws.can_manage = False" not in runtime


def test_micropython_touch_and_idle_cursor():
    """The kernel's GT911 driver is constructed by run_desktop's input module,
    its sample written before the merge and the frame's sample applied to the
    shared pointer after it, and the pointer ticks in the kernel's loop. The
    driver is executed in tests/test_tdeck_input.py, the merge and
    apply_pointer in tests/test_device_boot.py, the Pointer's auto-hide in
    tests/test_desktop_shell.py, the stage order in tests/test_moy_loop.py."""
    runtime = _device_backend_src()
    shell = (ROOT / "modules" / "moybyte_shell.py").read_text(encoding="utf-8")
    stage = (NATIVE / "moy_input" / "modmoy_input.c").read_text(encoding="utf-8")
    stage = stage[stage.index("void moy_input_loop_inputs("):]

    assert "self.touch = moy_input.touch(w, h)" in runtime
    assert stage.index("touch_frame(") < stage.index("moy_input_begin_frame(") \
        < stage.index("moy_input_ptr_apply(")
    assert "moy_input_ptr_tick(p, now_ms())" in stage
    assert "return d.run(ball=tdin.ball, kick_at_tail=True" in runtime
    # Touch calibration bring-up mode (serial-only, flush-once): a rung of the
    # board's MODES ladder, reached as `s.MODE = "touch"; s.main()`.
    assert '"touch"' in shell and "MODES = (" in shell


def test_micropython_cart_textmode_flips_keyboard_ascii_raw():
    """The keyboard's mode is derived around every key pass and tap
    (`InputPolicy.sync`), the cart's textmode request among what it reads;
    the mode flip itself is executed in tests/test_cart_textmode.py and
    tests/test_tdeck_input.py."""
    src = runtime_file("console_input.py").read_text(encoding="utf-8")
    assert src.count("policy.sync()") >= 2 and src.count("input_policy.sync()") >= 1


def test_kid_mode_gates_diag_frame_eaters():
    """Settings -> PERF DIAG gates the felt diag costs on this board's loop:
    the live echo, the periodic diag->SD write (which also needs DIAG SD LOG),
    and the ring flush on cart exit. The toggle registry is executed in
    tests/test_settings_toggles.py; the flush gate in tests/test_device_diag.py."""
    runtime = _device_backend_src()
    assert '_live = bool(getattr(ws, "diag_live", False))' in runtime
    assert "diag.ECHO_LIVE = _live" in runtime
    assert "_cart_prev[0] and not _cart_now" in runtime    # cart-exit flush
    assert 'getattr(ws, "diag_sd", False)' in runtime      # timer flush gated


def test_the_input_task_is_kicked_once_a_frame_and_the_gil_patch_is_gone():
    """The keyboard and the GT911 are passed on the kernel's input task (#69),
    kicked once a frame after present, so a C3 stall blocks that task and
    never the loop -- which is why the build no longer patches machine.I2C to
    release the GIL: nothing on this board opens a machine.I2C. The drivers
    are executed in tests/test_tdeck_input.py."""
    runtime = _device_backend_src()
    build = (ROOT / "build.sh").read_text(encoding="utf-8")
    header = (ROOT / "boards" / "MOYBYTE_TDECK" / "mpconfigboard.h").read_text()
    assert "kick_at_tail=True" in runtime
    tail = runtime[runtime.index("void moy_input_loop_tail(void) {"):]
    assert "if (s_kick_tail) {\n        moy_input_board_kick();" in tail[:200]
    assert "inp = moy_input.kernel()" in runtime
    assert "#define MOY_INPUT_TASK " in header
    assert "Moybyte #69 GIL" not in build and "MP_THREAD_GIL_EXIT" not in build


def test_hitch_and_loop_are_the_kernels():
    """HITCH and LOOP are formatted in C from the stage meters
    (native/moy_kernel/moy_loop.c, executed in tests/test_moy_loop.py); this
    board rings the kernel's lines, keeps no Python copy, and must not write
    the diag ring to SD at 5s during play."""
    runtime = _device_backend_src()
    device_diag = (DEVICE / "device_diag.py").read_text(encoding="utf-8")
    assert "moy_loop.diag_take()" in runtime and "diag.ring_only(" in runtime
    assert "_diag_hitch" not in runtime and "_diag_loop" not in runtime
    assert "def _diag_hitch(" not in device_diag and "def _diag_loop(" not in device_diag
    # the diag->SD write (measured 80-120ms) must NOT run at 5s during play
    assert "20000 if ws.cart is not None else 5000" in runtime


def test_micropython_offline_diag_wiring():
    """Every diag line's FORMAT is executed in tests/test_device_diag.py,
    tests/test_moybyte_diag.py and tests/test_banded_panel.py; what this board
    owes is the CALLS, and the absence of the perf formatter it used to carry
    (one PERF line, one producer, every board)."""
    shell = (ROOT / "modules" / "moybyte_shell.py").read_text(encoding="utf-8")
    runtime = _device_backend_src()
    device_diag = (DEVICE / "device_diag.py").read_text(encoding="utf-8")

    assert "_dump_diag" not in shell            # the boot hook is gone with the prefetch
    assert "_diag_flush(diag, ws)" in runtime
    assert "_diag_perf_sample(" not in runtime
    assert "def _diag_perf_sample(" not in device_diag
    assert "_diag_drawbrk(diag, ws)" in runtime
    assert "_diag_draw2(diag, ws)" in runtime
    assert "_diag_pump(diag, comp)" in runtime
    assert "_diag_i2cstat(diag, keyboard, tdin.touch)" in runtime
    # Existing diagnostics routed through diag (printed AND persisted): the
    # in-cart crash.
    assert '_diag_log("cart error", _ce, diag)' in runtime


def test_device_wifi_wired():
    """The radio is a system service this board wires but never brings up at
    boot (WLAN reserves the internal RAM the LCD DMA needs): autoconnect is
    reached ONLY through the OTA path's go_online lambda. The service and the
    gating are executed in tests/test_wifi.py."""
    runtime = _device_backend_src()
    assert "make_wifi(moy_carts, carts_root)" in runtime   # via build_console
    assert "go_online=lambda: autoconnect_wifi(ws.wifi)" in runtime
    assert runtime.count("autoconnect_wifi(ws.wifi)") == 1


def test_code_editor_wired_into_device_shell():
    """The console + editor cores are shared with the host (imported, not
    redefined) and the keyboard is handed to the shared console; the editor's
    save chain is executed in tests/test_code_multifile.py,
    tests/test_safe_edit.py and tests/test_journal_wiring.py."""
    runtime = _device_backend_src()
    assert "from console import build_console" in runtime
    assert "from console import Pointer" in runtime    # via wire_input
    assert "keyboard=keyboard" in runtime      # via build_console


def test_both_boards_service_the_web_console_every_frame():
    """A bound listener nobody accepts on is indistinguishable from a dead one.

    Found on T-Deck glass 2026-08-16. `make_webhost` was wired to this board in
    #29, but the frame loop's web step had been a hardcoded `_t_web = 0` since
    the 2026-08 streaming sunset and nobody restored the poll. So the socket
    bound, `serving` read True, the row showed a correct address -- and every
    SYN sat in the listener's backlog of one until it timed out. The board was
    telling the truth the whole time; nothing was draining the queue.

    The tell that named it, worth keeping because it generalises: on the same
    board in the same second, port 8080 TIMED OUT while a closed port REFUSED.
    A refusal means no listener; a timeout means a listener nobody services.

    The P4 had this call from the day its own web console landed, which is why
    that board served and this one never did -- so this asserts it for BOTH,
    not for whichever one someone remembers.
    """
    # The drain is the kernel loop's service upcall: the board's stages say
    # the webhost is live whenever the web console is not OFF or its socket
    # is still listening (moy_loop_board.c), and the spine's service polls
    # it. That a live service is called up every frame and none otherwise is
    # executed in tests/test_moy_loop.py.
    board = (NATIVE / "moy_kernel" / "moy_loop_board.c").read_text(encoding="utf-8")
    svc = board[board.index("static uint32_t b_services(void) {"):]
    assert "wc.state != MOY_WC_OFF || web.listening" in svc
    assert "s_ops.services = b_services;" in board
    spine = (DEVICE / "desktop_spine.py").read_text(encoding="utf-8")
    service = spine[spine.index("def make_service("):]
    assert "wh.poll()" in service.split("return service")[0]
    for rel in ("firmware/lilygo_t_deck_plus_mainline/modules/moy_runtime.py",
                "firmware/esp32_p4_wifi6_touch_lcd_7b/modules/moy_runtime.py"):
        src = runtime_text(_REPO / rel)
        assert "make_service(ws, moy_loop)" in src, (
            "%s never registers the services' Python half -- a bound listener "
            "with no accept() times out instead of refusing, which reads as a "
            "dead server" % rel)


# -- the panel and the flush engine ---------------------------------------------

def test_panel_flush_dmas_only_from_internal_sram():
    """The panel DMA may only read internal SRAM: a PSRAM source starves the
    SPI FIFO and clocks out garbage rows. The slots are the SHARED engine's
    (both S3 boards allocate them through moy_flush_start), so the cap is
    pinned there."""
    engine = _flush_src()
    assert "MALLOC_CAP_INTERNAL" in engine, (
        "the bounce slots must be internal-SRAM caps")
    assert "moy_flush.bounce" in engine


def test_only_the_first_band_carries_a_command():
    """Re-issuing a command mid-frame is what glitches the boundary: the banded
    flush sends RAMWR once and streams continuations (the band sequence itself
    is executed by tests/test_moy_flush_c.py)."""
    _py, c = _panel_src()
    assert "RAMWR" in c


def test_the_band_feed_runs_on_the_core0_feeder_task():
    """A band queued and then forgotten is a frame that never finishes.

    The feed is a core-0 FreeRTOS feeder which owns the whole flush -- so the
    VM-side pump plumbing must be GONE (a half-retired timer would silently
    double-feed a bounce slot) and the feeder must exist.

    It exists ONCE, in the shared engine: native/moy_flush is where the feeder,
    the handoff and the pacing live, and each panel module supplies only its
    transport hooks. That split is pinned here too -- a feeder task
    re-appearing inside a panel driver means somebody forked the protocol back
    apart.
    """
    py, c = _panel_src()
    engine = _flush_src()
    assert "xTaskCreatePinnedToCore" in engine
    assert "moy_lcd_feed" in c, "the board names its feeder task in its ops"
    assert "moy_flush_start" in c, "the panel driver must start the engine"
    assert "xTaskCreatePinnedToCore" not in c, (
        "the feeder belongs to moy_flush; a panel driver growing its own has "
        "forked the handoff protocol back into two copies")
    assert "isr_cpu_id" in c, "the done-ISR must land on the feeder's core"
    assert "moy_flush_band_done_from_isr" in c, (
        "the done-ISR's counting/wake half is the engine's, static inline so "
        "the callback keeps its own IRAM placement")
    # Nothing on the VM side feeds the flush: no timer, no poke export.
    assert "pump_if_pending" not in py
    assert "machine import Timer" not in py


def test_a_stop_that_is_not_acknowledged_frees_nothing():
    """`moy_flush_stop()` used to wait ~100ms for the feeder, give up SILENTLY,
    and then free the bounce slots and reset the bookkeeping anyway -- with the
    task handle still non-NULL, so `moy_flush_band_done_from_isr` could notify a
    task mid-delete against slots that had just been freed. It was the only wait
    in the engine with no latch and no counter, and both boards' deinit comments
    asserted a guarantee it did not make.

    So: a bound past the frame deadline (a timed-out frame is still unwinding
    and giving up on it buys nothing), and on failure NOTHING is handed back --
    the free and the reset must sit AFTER the early return, the exit latch stays
    armed, and start() refuses to re-arm over the zombie.

    Stays a source pin: driving a feeder that never acknowledges through the C
    harness (tests/moy_flush_harness/) is a scenario the harness does not have,
    and the ORDER of a return against a free is what this checks."""
    engine = _flush_src()
    body = engine[engine.index("bool moy_flush_stop(void)"):]
    body = body[:body.index("\nvoid moy_flush_reset")]
    assert "MOY_FLUSH_STOP_TIMEOUT_MS" in body, "the bound must be a named fence"
    fail = body.index("moy_flush.stop_fails++")
    give_up = body.index("return false;", fail)
    assert give_up < body.index("moy_flush_free_bounce()"), (
        "a stop that gave up must return BEFORE freeing memory an ISR may "
        "still touch")
    assert "task_exit = false" not in body[:give_up], (
        "the exit latch stays armed so the feeder leaves when it can")
    header = (NATIVE / "moy_flush" / "moy_flush.h").read_text(encoding="utf-8")
    assert "MOY_FLUSH_STOP_TIMEOUT_MS ((MOY_FLUSH_TIMEOUT_US / 1000)" in header
    assert "moy_flush.stop_fails" in engine and "stop_fails)" in engine, (
        "the counter must reach the pump_stats tuple -- a failure nobody can "
        "read is the one that gets explained away")
    start = engine[engine.index("bool moy_flush_start"):]
    assert "moy_flush.task != NULL && moy_flush.task_exit" in start[:start.index("s_ops = ops;")], (
        "start() must refuse to re-arm over a feeder that never stopped")
    # ...and the two boards' deinit must honour the answer, which is what makes
    # their comments true: the transport may not go away under a live feeder.
    for mod in ((_REPO / "native" / "moy_lcd" / "modmoy_lcd.c"),
                Path("firmware/guition_jc3248w535/native/moy_axs/modmoy_axs.c")):
        src = mod.read_text(encoding="utf-8")
        assert "if (!moy_flush_stop()) {" in src, (
            "%s deinit ignores a failed stop" % mod)


def test_the_guition_transport_cannot_leak_a_queue_slot_or_leave_cs_low():
    """#205, pinned where the on-glass proof cannot reach (a host checkout).
    The class of leak was a retrieve loop reclaiming what an ISR had COUNTED:
    with SPI_DEVICE_NO_RETURN_RESULT there is no result to retrieve, so the
    verb that could disagree with the count must be gone with it. And every
    exit that left CS asserted -- a command's failed parameters, a frame the
    last band never closed -- reaches the one close; every VM-side verb that
    drains before it mutates feeder-owned state refuses a feeder that never
    came back."""
    src = Path("firmware/guition_jc3248w535/native/moy_axs/modmoy_axs.c").read_text(
        encoding="utf-8")
    assert "SPI_DEVICE_HALFDUPLEX | SPI_DEVICE_NO_RETURN_RESULT" in src
    assert "spi_device_get_trans_result" not in src, (
        "a retrieve loop is the leak class coming back")
    assert ".queue_size = MOY_AXS_BOUNCE_SLOTS + 2" in src, (
        "queue depth is bands the ISR has not started, never bands per frame")

    def body(sig):
        # The DEFINITION, not the forward declaration the ops struct needs.
        head = re.search(r"static %s\([^;]*\) \{" % re.escape(sig), src).start()
        return src[head:src.index("\n}\n", head)]

    assert "moy_axs_cs_close_acquired()" in body("esp_err_t moy_axs_cmd_acquired")
    end = body("void moy_axs_frame_end")
    assert "moy_flush.done < moy_flush.target" in end, "wait the queued bands out"
    assert end.index("moy_axs_cs_close_acquired()") \
        < end.index("spi_device_release_bus("), "close CS before the bus goes"
    qb = body("esp_err_t moy_axs_queue_band")
    assert "err == ESP_OK && last" in qb and "s_cs_open = false" in qb
    for verb in ("set_madctl", "set_rot", "cmd_py", "fold_test"):
        vb = body("mp_obj_t moy_axs_" + verb)
        assert vb.index("moy_flush_drain()") < vb.index("moy_axs_require_idle()"), verb
    # The kernel transport the banded compositor drives: the same idle rule.
    for entry in ("kkick", "kship"):
        head = src.index("int moy_axs_%s(int n) {" % entry)
        kb = src[head:src.index("\n}\n", head)]
        assert kb.index("moy_flush_drain()") < kb.index("moy_flush.frame_busy"), entry
    # The proof hook the on-glass suite drives, one constant per failure path.
    for k in ("FAULT_DROP", "FAULT_QERR", "FAULT_HDR", "FAULT_LATE"):
        assert "MP_QSTR_" + k in src, k


def test_the_sd_guard_is_a_nesting_depth_not_a_flag():
    """SD sessions nest, and a boolean guard's INNER close lifts the bracket
    while the outer session is still on the shared SPI host -- which is the
    Cache/MMU panic the guard exists to prevent, with nothing pointing at it.
    """
    _, c = _panel_src()
    assert "static volatile int s_sd_guard;" in c, "the guard must be a depth"
    assert "s_sd_guard++" in c and "s_sd_guard--" in c


def test_the_async_layer_copy_is_the_canvas_s_and_only_the_bounced_panels_take_it():
    """#54 St.2: the GDMA layer copy is safe only where the panel DMA reads
    internal SRAM alone -- against a panel DMA reading PSRAM, the
    PSRAM->PSRAM GDMA copy starves the SPI FIFO into horizontal garbage
    bands. So it is a canvas's construction argument, off by default, which
    the S3 boards, whose flush bounces through SRAM, pass to their system canvas and
    the spine's game canvases take from the system canvas; no module global
    stands in for it, so no construction order can lose it. The copy's
    refusal path is executed in tests/test_gfx_binding.py."""
    device_canvas = (DEVICE / "device_canvas.py").read_text(encoding="utf-8")
    assert "LAYER_COPY_ASYNC" not in device_canvas
    assert "def __init__(self, compositor, layer_copy_async=False):" in device_canvas
    assert "self._gfx.layer_init(self._lrs, layer_copy_async)" in device_canvas

    spine = (DEVICE / "desktop_spine.py").read_text(encoding="utf-8")
    assert spine.count("sys_canvas.layer_copy_async)") == 2

    taking = []
    for board in sorted((_REPO / "firmware").glob("*/modules/moy_runtime.py")):
        if "layer_copy_async=True" in board.read_text(encoding="utf-8"):
            taking.append(board.parent.parent.name)
    bounced = [b.name for b in sorted((_REPO / "firmware").iterdir())
               if (b / "modules" / "moy_runtime.py").is_file()
               and "moy_flush" in {Path(m).name for m in board_config.native_modules(b)}]
    assert taking == bounced and "lilygo_t_deck_plus_mainline" in taking
    # The P4s take it for their games' canvases, never for the system canvas.
    p4 = (DEVICE / "p4_canvas.py").read_text(encoding="utf-8")
    assert "SystemCanvas.__init__(self, comp, font_scale=font_scale)" in p4
    assert "self.layer_copy_async = True" in p4

    runtime = (_REPO / "firmware" / "lilygo_t_deck_plus_mainline" / "modules"
               / "moy_runtime.py").read_text(encoding="utf-8")
    assert "canvas = SystemCanvas(comp, layer_copy_async=True)" in runtime

    # DRAW2 is the only line that names `layer=` (the copy this lever removes)
    # and `fill=` (what a colour background() actually costs). Without it the
    # lever has no instrument on this board.
    assert "_diag_draw2" in runtime


def test_sram_bounce_flush_wired():
    """The SRAM-bounce flush needs the esp_lcd no-acquire patch (continuation
    tx_color must be queue-only or every band blocks on the previous one) and
    the two bounce slots -- three was tried and reverted. The compositor half
    is executed in tests/test_banded_panel.py.

    The board calls moybyte_patch_esp_lcd_tx_color, which applies the patch
    behind its applied-marker grep (tools/esp32_idf_patches.sh)."""
    build = (ROOT / "build.sh").read_text(encoding="utf-8")
    assert (PATCHES / "esp_lcd_tx_color_noacquire.patch").exists()
    assert re.search(r"^moybyte_patch_esp_lcd_tx_color$", build, re.M)
    idf = (_REPO / "tools" / "esp32_idf_patches.sh").read_text(encoding="utf-8")
    body = idf.split("moybyte_patch_esp_lcd_tx_color() {")[1].split("\n}")[0]
    assert "esp_lcd_tx_color_noacquire.patch" in body
    assert 'grep -q "Moybyte #66"' in body
    _c = ((_REPO / "native" / "moy_lcd" / "modmoy_lcd.c")).read_text(encoding="utf-8")
    assert "MOY_LCD_BOUNCE_SLOTS" in _c


def test_a_tick_interrupts_the_core_it_wakes_a_task_on():
    """xTaskIncrementTick (core 0's) marks core 1's waiting yield in two places,
    a task pinned there and one with no core. Both ask for the interrupt, which
    goes out below the kernel lock and not from an unwound pended tick; every
    board with two cores takes the patch."""
    patch = (_REPO / "patches" / "esp_freertos_tick_wakes_other_core.patch").read_text(encoding="utf-8")
    lines = [ln[1:].strip() for ln in patch.splitlines()]
    marks = [i for i, ln in enumerate(lines) if ln == "xYieldPending[ 1 ] = pdTRUE;"]
    assert len(marks) == 2 and all(lines[i + 1] == "xYieldOtherCore = pdTRUE;" for i in marks)
    sent = lines.index("taskYIELD_CORE( 1 );")
    assert lines.index("prvEXIT_CRITICAL_SAFE_SMP_ONLY( &xKernelLock );") < sent
    assert "xPendedTicks == ( TickType_t ) 0" in lines[sent - 2]
    for build in sorted((_REPO / "firmware").glob("*/build.sh")):
        text = build.read_text(encoding="utf-8")
        if "moybyte_patch_" not in text:
            continue
        taken = re.search(r"^moybyte_patch_tick_wakes_other_core$", text, re.M) is not None
        assert taken == (build.parent.name != "esp32c3_zero"), build.parent.name


# -- one body, on both moy_gfx surfaces -------------------------------------------

def test_the_pre_kernel_guards_are_one_body():
    """The two moy_gfx surfaces must not re-grow their own guard sets.

    They had one drift already: the host refused `dh <= 0` on five verbs and the
    board never did, so a zero-height canvas drew nothing here and fourteen
    pixels on glass, and no test could see it. The clamping branches are exactly
    the ones the conformance goldens never reach, so the only defence is that
    there is nothing to diverge: the libmoy bridge verbs are bodies in
    moy_gfx_kernels.c (mg_line ... mg_blit_quads), the usermod's wrappers only
    marshal into them, and the host's ctypes binding calls the same functions
    with no shim of its own."""
    header = (NATIVE / "moy_gfx" / "moy_gfx_kernels.h").read_text(encoding="utf-8")
    for fn in ("mg_solid_prologue", "mg_map_ok"):
        assert "static inline int %s(" % fn in header
    kernels = (NATIVE / "moy_gfx" / "moy_gfx_kernels.c").read_text(encoding="utf-8")
    usermod = (NATIVE / "moy_gfx" / "modmoy_gfx.c").read_text(encoding="utf-8")
    binding = (Path("runtime") / "host" / "gfx_binding.py").read_text(encoding="utf-8")
    # tri/circ/circb/line, once.
    assert kernels.count("mg_solid_prologue(") == 4
    assert "mg_solid_prologue(" not in usermod, \
        "modmoy_gfx.c: a solid verb's body is written out again"
    # tline/blit_map/map_covers (the usermod's one is DrawCtx.set_map_src's registration).
    assert kernels.count("mg_map_ok(") == 3
    assert usermod.count("mg_map_ok(") <= 1, \
        "modmoy_gfx.c: the map-cells guard is written out again"
    for src in (kernels, usermod):
        assert "MOY_MAP_MAX" not in src, (
            "the SPEC 3.3 bound belongs in mg_map_ok, where it is checked "
            "before mw * mh can overflow")
    for fn in ("mg_line", "mg_circ", "mg_circb", "mg_tri", "mg_sspr", "mg_tline",
               "mg_blit_map", "mg_blit_quads"):
        assert usermod.count(fn + "(") >= 1, "modmoy_gfx.c does not call " + fn
        assert '("%s",' % fn in binding, "gfx_binding does not call " + fn
    assert not list(Path("runtime").rglob("moyhost_gfx.c")), \
        "a host shim is back: its verbs belong in moy_gfx_kernels.c"


def test_there_is_one_new_layer_factory_and_it_pins_retained_frames():
    """"The factory", singular: P4SystemCanvas.new_layer used to COPY
    DeviceCanvas.new_layer's body (to construct its own class), and the
    override was lost in that copy -- once the paint ring armed on the desktop
    tier, a picker drag shifted by ~twice the real delta and ghosted a
    duplicate of every card (owner-reported on glass, 2026-07-25). The copy
    lost the cart-palette rider the same way. The fix is structural: the
    subclasses supply only the `_make_layer` construction hook, so this pins
    that no tier has grown a copy back. What the one body sets
    (RETAINED_FRAMES = 1) is executed in tests/test_scroll_blit.py."""
    src = Path("device/device_canvas.py").read_text(encoding="utf-8")
    assert src.find("def new_layer(") > 0, "no new_layer factory in device_canvas.py"
    for mod in (Path("firmware/esp32_p4_wifi6_touch_lcd_7b/modules/moy_runtime.py"),
                Path("firmware/guition_jc8012p4a1c/modules/moy_runtime.py"),
                Path("device/p4_canvas.py"),
                Path("firmware/web_runner/web_canvas.py"),
                Path("runtime/host/host_canvas.py")):
        assert "def new_layer(" not in mod.read_text(encoding="utf-8"), \
            mod.name + ": grew a new_layer copy back; use the _make_layer hook"


def test_paint_image_assets_wired_device_and_carts():
    """ONE codec for a paint image: `cart_api._decode_moyimg` is a FORWARD to
    moyimg, never a second inflater. The drawing tiers used to inflate the
    envelope themselves while the store read Paint's second codec, which is how
    a picture came back blank on whichever tier held the other half. The codec
    is executed in tests/test_moyimg.py."""
    cart_api_src = Path("runtime/run/cart_api.py").read_text(encoding="utf-8")
    assert "return moyimg.decode_moyimg(text)" in cart_api_src
    assert "deflate" not in cart_api_src and "zlib" not in cart_api_src


def test_editor_cores_are_shared_single_source():
    """One canonical source (runtime/editors/editors_*.py); neither backend redefines the
    shared cores."""
    runtime = _device_backend_src()
    # The HOST canvas is the boards' own class now (runtime/host/host_canvas.py builds
    # `device_canvas.DeviceCanvas` on CPython), so "the host does not redefine the
    # cores" is checked where a redefinition could still be written.
    host_canvas = Path("runtime/host/host_canvas.py").read_text(encoding="utf-8")
    for cls in ("class CodeEditor", "class SpriteSheet", "class PaintEditor"):
        assert cls not in runtime, "device redefines " + cls
        assert cls not in host_canvas, "host canvas redefines " + cls


def test_seed_carts_model_the_fast_draw_habits():
    """The seed carts ARE the curriculum: kids copy them, so they must model
    the fast idioms the docs teach -- a DECLARED background (the engine restores
    it every frame; the play frame never clears) and static scenery in a layer.

    A source pin on the CARTS, not on the console: every seed cart runs
    headless in tests/test_seed_carts.py, but that suite watches pixels, and
    telling a `cls()` from a declared backdrop there would take a recording
    canvas the console does not carry -- out of proportion for two idioms."""
    battle = (Path("system_carts") / "moybyte.brick_siege.moy" / "main.py").read_text(encoding="utf-8")
    assert 'background(col("dark_blue"))' in battle     # the backdrop is DECLARED
    assert 'cls(' not in battle.split("def _draw()")[1].split("def ")[0], (
        "the play frame must not clear -- the engine restores the declared backdrop")
    assert 'rect(0, 0, FIELD, FIELD' not in battle      # no double-paint backdrop
    blitz = (Path("system_carts") / "moybyte.letter_blitz.moy" / "main.py").read_text(
        encoding="utf-8")
    assert "def paint_arena():" in blitz
    assert "arena.map(0, 0, COLS, ROWS" in blitz        # the arena rendered once
    assert "draw_layer(arena, 0, 0)" in blitz           # stamped per frame
    api_doc = (Path("docs") / "moy_cart_api.md").read_text(encoding="utf-8")
    assert "## Make it fast" in api_doc                 # the habits are documented


def test_player_isolation_no_forbidden_names():
    """The Player's bundle: it receives the Project + the RAW canvas/input/
    audio/make_api, and NOTHING else -- not the cart store, the shell top bar,
    the home grid, or the layouts. That isolation is what makes the run/return
    cut real: a cart runs identically whether launched from the home grid or
    the editor, because the Player can't reach either. Enforce it structurally
    -- player.py must never NAME any of those surfaces (the bar draw/tap it
    needs goes through thin ws helpers). A stray reach-through would compile
    and pass every behavior test yet quietly re-couple the run loop to the
    shell, so this source grep is the guard."""
    player = runtime_file("player.py").read_text(encoding="utf-8")
    for forbidden in ("menu_view", "launcher", "bar_layer", "carts_store"):
        assert forbidden not in player, (
            "player.py names '%s' -- the Player must not reach the store/bar/home grid/"
            "layouts (Stage 2 isolation, plan Section 2)" % forbidden)


# -- the shared build ladder --------------------------------------------------------

def _esp32_builds():
    """Every board `build.sh` that builds on tools/esp32_build_lib.sh.

    DISCOVERED, not listed: this test used to read ROOT's build.sh alone, and
    the Guition's byte-identical copies of the two blocks below were asserted by
    nothing at all -- so a rot in one of them left `make test` green and the
    board silently shipping REPR_A (the 16B-per-float boxing whose heap-wrap
    collect is #66's 130-175ms hitch, with no symptom naming the cause).
    """
    out = [p for p in sorted(Path("firmware").glob("*/build.sh"))
           if "esp32_build_lib.sh" in p.read_text(encoding="utf-8")]
    assert len(out) >= 3, "board discovery found %d build.sh" % len(out)
    return out


def _opts_in(build, fn):
    """A board opts into a shared patch by CALLING it, and opts out by naming it
    in a `# DECLINED <fn>` line whose reason follows -- board.toml's `[[deny]]
    why=` in the one file that is not board.toml. Silence is neither."""
    src = build.read_text(encoding="utf-8")
    # A call sits at the start of a line and may carry arguments; the name
    # inside a comment or a longer identifier is neither.
    called = re.search(r"^%s(\s|$)" % fn, src, re.M) is not None
    declined = ("# DECLINED %s " % fn) in src
    assert called != declined, (
        "%s: %s must be either called or declined in writing, exactly one"
        % (build, fn))
    return called


def _shared_patches():
    """Every `moybyte_patch_*` the shared build lib defines. DISCOVERED, so a
    new one is covered by the ladder test the day it lands."""
    lib = Path("tools/esp32_build_lib.sh").read_text(encoding="utf-8")
    out = re.findall(r"^(moybyte_patch_[a-z0-9_]+)\(\) \{", lib, re.M)
    assert len(out) >= 7, "patch discovery found %d functions" % len(out)
    return sorted(out)


def test_every_board_answers_for_every_shared_patch():
    """The ladder is a MATRIX, and silence is the cell that rots. Two of the
    seven were spot-checked and the rest were not: both P4s called
    moybyte_patch_gc_split_reserve while MOYBYTE_GC_SPLIT_RESERVE was defined
    by the two S3 boards alone, so the patch reserved 0 on them from the day
    of the port -- applied, verified, and capping nothing. No test could see
    it, because a CALL was never checked against the board that has to mean
    it."""
    for build in _esp32_builds():
        for fn in _shared_patches():
            _opts_in(build, fn)


def test_the_gc_split_reserve_call_and_the_board_define_agree():
    """The patch's cap is MOYBYTE_GC_SPLIT_RESERVE, defaulted to 0 by the patch
    itself. A board that calls it without defining it reserves nothing, which
    is indistinguishable from a working reserve -- the same shape as `fold=0`.
    So the call and the define travel together, both ways."""
    for build in _esp32_builds():
        called = _opts_in(build, "moybyte_patch_gc_split_reserve")
        hdr = board_config.sdkconfig_path(build.parent).parent / "mpconfigboard.h"
        defined = "MOYBYTE_GC_SPLIT_RESERVE" in hdr.read_text(encoding="utf-8")
        assert called == defined, (
            "%s: calls the split-reserve patch = %r but defines "
            "MOYBYTE_GC_SPLIT_RESERVE = %r" % (build, called, defined))


def test_the_gc_ledger_and_the_split_reserve_are_one_or_the_other_and_the_cut_rides_the_ledger():
    """A board's gc heap is held to a reserve by the PSRAM ledger
    (tools/patch_gc_ledger.py) or by the split-reserve patch, never both:
    their hunks are one function's. The lent areas' tail cut goes through the
    ledger (moy_mem_resize), so it is taken only over it. A reserve figure
    (MOYBYTE_GC_SPLIT_KEEP and its lent MOYBYTE_GC_SPLIT_LENT, which the
    kernel hands the ledger at boot) is the ledger's, defined in pairs."""
    for build in _esp32_builds():
        ledger = _opts_in(build, "moybyte_patch_gc_ledger")
        split = _opts_in(build, "moybyte_patch_gc_split_reserve")
        assert not (ledger and split), "%s: takes both gc reserve patches" % build
        if _opts_in(build, "moybyte_patch_gc_shrink_tail"):
            assert ledger, "%s: cuts an area's tail without the ledger" % build
        hdr = (board_config.sdkconfig_path(build.parent).parent
               / "mpconfigboard.h").read_text(encoding="utf-8")
        keep, lent = "MOYBYTE_GC_SPLIT_KEEP" in hdr, "MOYBYTE_GC_SPLIT_LENT" in hdr
        assert keep == lent, "%s: defines one reserve figure of the two" % build
        assert not keep or ledger, "%s: a reserve figure no ledger reads" % build


def test_the_improv_call_and_the_board_define_agree():
    """Improv's frames leave the console only where the patch routes them AND
    the board defines MOY_IMPROV (native/moy_kernel/moy_improv.h): a call
    without the define compiles the stock path, and a define without the call
    builds a module whose frames never arrive. Both ways, like the reserve."""
    for build in _esp32_builds():
        called = _opts_in(build, "moybyte_patch_usj_improv")
        hdr = board_config.sdkconfig_path(build.parent).parent / "mpconfigboard.h"
        defined = re.search(r"^#define MOY_IMPROV\s+\(1\)",
                            hdr.read_text(encoding="utf-8"), re.M) is not None
        assert called == defined, (
            "%s: calls the Improv patch = %r but defines MOY_IMPROV = %r"
            % (build, called, defined))


def test_the_gc_grow_step_call_and_the_board_define_agree():
    """The growth-step patch caps nothing without MOYBYTE_GC_GROW_MAX, so a
    board that calls it and defines nothing is the stock doubling under a
    patched name: the call and the define travel together, both ways."""
    for build in _esp32_builds():
        called = _opts_in(build, "moybyte_patch_gc_grow_step")
        hdr = board_config.sdkconfig_path(build.parent).parent / "mpconfigboard.h"
        defined = "MOYBYTE_GC_GROW_MAX" in hdr.read_text(encoding="utf-8")
        assert called == defined, (
            "%s: calls the grow-step patch = %r but defines "
            "MOYBYTE_GC_GROW_MAX = %r" % (build, called, defined))


def test_the_gc_tail_shrink_call_and_the_board_define_agree():
    """The tail-shrink patch cuts nothing without MOYBYTE_GC_SHRINK_MIN, and
    a define without the call names a cut that never happens: the call and
    the define travel together, both ways."""
    for build in _esp32_builds():
        called = _opts_in(build, "moybyte_patch_gc_shrink_tail")
        hdr = board_config.sdkconfig_path(build.parent).parent / "mpconfigboard.h"
        defined = "MOYBYTE_GC_SHRINK_MIN" in hdr.read_text(encoding="utf-8")
        assert called == defined, (
            "%s: calls the tail-shrink patch = %r but defines "
            "MOYBYTE_GC_SHRINK_MIN = %r" % (build, called, defined))



def test_the_gc_solo_call_and_the_board_define_agree():
    """The solo-area patch gives a big request nothing of its own without
    MOYBYTE_GC_SOLO_MIN, and a define without the call names an area that is
    never made: the call and the define travel together, both ways, and only
    over the growth step's cap, whose step a solo area stands beside."""
    for build in _esp32_builds():
        called = _opts_in(build, "moybyte_patch_gc_solo")
        hdr = board_config.sdkconfig_path(build.parent).parent / "mpconfigboard.h"
        defined = "MOYBYTE_GC_SOLO_MIN" in hdr.read_text(encoding="utf-8")
        assert called == defined, (
            "%s: calls the solo-area patch = %r but defines "
            "MOYBYTE_GC_SOLO_MIN = %r" % (build, called, defined))
        if called:
            assert _opts_in(build, "moybyte_patch_gc_grow_step"), (
                "%s: solo areas without the growth step's cap" % build)


def test_every_board_frees_a_grown_area_only_when_none_of_it_is_live():
    """Every board's heap grows by areas, and MicroPython's sweep frees one
    under a live object in its first block (tests/test_gc_solo.py)."""
    for build in _esp32_builds():
        assert _opts_in(build, "moybyte_patch_gc_empty_area"), build


def test_every_build_keeps_a_collect_inside_a_grown_blocks_area():
    """MicroPython's gc_realloc sends a collect past the area of a block grown
    in place to its end (tests/test_gc_last_block.py): every board's build, the
    browser's and the unix one take the patch."""
    for build in _esp32_builds():
        assert _opts_in(build, "moybyte_patch_gc_last_block"), build
    for path in ("firmware/web_runner/build.sh", "Makefile"):
        text = Path(path).read_text(encoding="utf-8")
        assert any("tools/patch_gc_last_block.py" in line and not line.lstrip().startswith("#")
                   for line in text.splitlines()), path


def test_every_build_ends_a_deflate_stream_at_a_code_that_names_nothing():
    """uzlib took a broken distance code's error for an index
    (tests/test_uzlib_codes.py): every board's build, the browser's and the
    unix one take the patch."""
    for build in _esp32_builds():
        assert _opts_in(build, "moybyte_patch_uzlib_codes"), build
    for path in ("firmware/web_runner/build.sh", "Makefile"):
        text = Path(path).read_text(encoding="utf-8")
        assert any("tools/patch_uzlib_codes.py" in line and not line.lstrip().startswith("#")
                   for line in text.splitlines()), path


# The gc mark stack (#363). A board with PSRAM takes
# tools/patch_gc_stack_psram.py, which keeps the stack in one PSRAM block 4096
# entries deep, and sets no depth of its own; a board without PSRAM declines
# it and sets its depth in mpconfigboard.h, internal SRAM at 8 bytes an entry.
# A board that set neither would fall back to MicroPython's 64 entries, whose
# overflow rescans were most of every collection.
GC_STACK = {
    "esp32_p4_wifi6_touch_lcd_7b": "psram",
    "guition_jc8012p4a1c": "psram",
    "elecrow_crowpanel_p4_10_1": "psram",
    "lilygo_t_deck_plus_mainline": "psram",
    "guition_jc3248w535": "psram",
    "m5stack_cores3_se": "psram",
    "seeed_xiao_esp32s3_zero": "psram",
    "esp32c3_zero": 256,
}


def _has_psram(build):
    """CONFIG_SPIRAM comes from MicroPython's fragments: sdkconfig.spiram* on
    the S3s, sdkconfig.p4 on the P4s; a board fragment may turn it off."""
    board_dir = board_config.sdkconfig_path(build.parent).parent
    cmake = (board_dir / "mpconfigboard.cmake").read_text(encoding="utf-8")
    on = re.search(r"boards/sdkconfig\.(spiram\w*|p4)\b", cmake) is not None
    off = any(s.option == "CONFIG_SPIRAM" and s.value in ("", "n")
              for s in board_config.sdkconfig_settings(build.parent))
    return on and not off


def test_the_gc_mark_stack_is_in_psram_wherever_the_board_has_it():
    got = {}
    for build in _esp32_builds():
        takes = _opts_in(build, "moybyte_patch_gc_stack_psram")
        assert takes == _has_psram(build), (
            "%s: takes the PSRAM mark stack = %r, has PSRAM = %r"
            % (build, takes, _has_psram(build)))
        hdr = board_config.sdkconfig_path(build.parent).parent / "mpconfigboard.h"
        m = re.findall(r"^#define MICROPY_ALLOC_GC_STACK_SIZE\s+\((\d+)\)",
                       hdr.read_text(encoding="utf-8"), re.M)
        if takes:
            got[build.parent.name] = "psram" if not m else m
        else:
            got[build.parent.name] = int(m[0]) if len(m) == 1 else m
    assert got == GC_STACK


def _chip(build):
    m = re.search(r'^chip\s*=\s*"([^"]+)"', (build.parent / "board.toml").read_text(
        encoding="utf-8"), re.M)
    return m.group(1)


def test_native_code_runs_from_psram_on_every_s3_that_has_it():
    """tools/patch_native_code_psram.py runs a cart's machine code through the
    ESP32-S3's I-bus alias of a PSRAM page, so an S3 with PSRAM takes it and
    keeps none of that code in internal SRAM. A P4's port commits no code (it
    stays in the gc heap) and a board without PSRAM has only internal SRAM to
    run it from: both decline, and the patch's #error refuses any other."""
    for build in _esp32_builds():
        takes = _opts_in(build, "moybyte_patch_native_code_psram")
        want = _chip(build) == "esp32s3" and _has_psram(build)
        assert takes == want, (
            "%s (%s): takes the PSRAM native code = %r, should = %r"
            % (build, _chip(build), takes, want))


def test_every_p4_has_its_icaches_let_go_of_new_native_code():
    """tools/patch_native_code_icache.py invalidates the I-caches over each
    new native function on a P4, whose port leaves the code in the gc block
    it was assembled in. An S3's commit does its own cache work and the C3
    runs its code from uncached internal SRAM: both decline."""
    for build in _esp32_builds():
        takes = _opts_in(build, "moybyte_patch_native_code_icache")
        want = _chip(build) == "esp32p4"
        assert takes == want, (
            "%s (%s): takes the native-code I-cache patch = %r, should = %r"
            % (build, _chip(build), takes, want))


def test_repr_c_unboxed_floats_wired():
    """REPR_C (unboxed 30-bit floats) is ONE body in the shared lib -- its sed
    and guard are executed in tests/test_esp32_build_lib.py -- and no board may
    re-grow an inline copy of the sed."""
    opted = [b for b in _esp32_builds() if _opts_in(b, "moybyte_patch_repr_c")]
    assert len(opted) >= 2, "both S3 boards run REPR_C"
    for build in _esp32_builds():
        assert "MICROPY_OBJ_REPR" not in build.read_text(encoding="utf-8"), (
            "%s carries its own REPR sed again" % build)


def test_psram_temperature_retune_wired():
    """#169: at 120MHz octal MSPI, IDF only STARTS the temperature retune for
    verified flash vendor ids and otherwise aborts the boot from a SECONDARY
    ESP_SYSTEM_INIT_FN -- a board that flashes cleanly, says nothing on serial,
    and reads exactly like a PSRAM timing failure. The patch function is
    executed in tests/test_esp32_build_lib.py; what a board owes is the pairing
    with the 120MHz profile, and no inline copy."""
    assert Path("patches/esp_psram_temp_retune_any_vendor.patch").exists()
    opted = [b for b in _esp32_builds()
             if _opts_in(b, "moybyte_patch_psram_retune")]
    assert len(opted) >= 2, "both S3 boards run the retune patch"
    for build in opted:
        # The patch is REQUIRED BY the 120MHz MSPI profile, not optional beside
        # it: a board that opts in must actually be running that profile, and a
        # board that drops back to 80M should drop the patch with it.
        sdk = board_config.sdkconfig_path(build.parent).read_text(encoding="utf-8")
        assert "CONFIG_SPIRAM_SPEED_120M=y" in sdk, (
            "%s takes the #169 patch but is not on the 120MHz MSPI profile"
            % build)
    for build in _esp32_builds():
        assert "mspi_timing_by_mspi_delay.c" not in build.read_text(
            encoding="utf-8"), ("%s carries its own #169 patch again" % build)


def _idf_candidates(build):
    """The sibling ESP-IDF checkouts this build.sh offers moybyte_setup_idf."""
    out = []
    for line in build.read_text(encoding="utf-8").splitlines():
        _, sep, rest = line.partition("${REPO_ROOT}/firmware/")
        if sep and "/.build/esp-idf" in rest:
            out.append(rest.partition("/.build/esp-idf")[0])
    return out


def test_exactly_one_board_owns_the_esp_idf_checkout():
    """ESP-IDF is ~600MB and identical for every board, so they
    share ONE clone: `moybyte_setup_idf` takes a candidate list and falls back
    to cloning into its own `.build/esp-idf`. That makes the ownership a
    GRAPH, and the graph is what rots.

    It rotted once. Each board used to clone its own; when the shared build lib
    landed (2026-08-17) the T-Deck started naming the P4's, which left the
    T-Deck's own clone an orphan its own build no longer resolved -- while the
    P4 named it FIRST and the Guition named it first too. Two boards' CMake
    caches ended up pinning CMAKE_TOOLCHAIN_FILE into a directory nobody
    owned, and CMake will not re-point that entry after the first configure: the
    day the orphan was deleted, both builds would have failed on a dead path
    rather than reconfiguring. (2026-08-27: it was, and they were wiped.)

    So the shape is pinned, not the paths. One owner, every other board names
    it and nothing else, and the owner names nobody -- a cycle or a second
    orphan cannot be spelled.
    """
    named = {b.parent.name: _idf_candidates(b) for b in _esp32_builds()}
    for board, cands in named.items():
        assert len(set(cands)) == len(cands), (
            "%s lists the same ESP-IDF checkout twice" % board)
    owners = {c for cands in named.values() for c in cands}
    assert len(owners) == 1, (
        "the boards reach for %d ESP-IDF checkouts (%s) -- one of them is "
        "nobody's, and a CMake cache that pins it cannot be re-pointed"
        % (len(owners), ", ".join(sorted(owners)) or "none"))
    owner = owners.pop()
    assert owner in named, (
        "%s is named as the shared ESP-IDF owner but builds nothing here"
        % owner)
    assert not named[owner], (
        "%s owns the shared ESP-IDF checkout and also borrows one" % owner)
    for board, cands in named.items():
        if board != owner:
            assert cands == [owner], (
                "%s reaches past the owner (%s): %s" % (board, owner, cands))


# -- the vendored synth and its two feeders ------------------------------------------

def test_native_moy_audio_is_vendored_libmoy():
    """The device synth is not ours: libmoy is vendored into
    native/moy_audio/libmoy/ and COMPILED IN, so the boards are conformant by
    construction. The vendoring is checked by hash in
    tests/test_libmoy_vendor.py; what this pins is that the kernel's audio
    (moy_aud.c) drives libmoy's verbs and carries no synth of its own, that the
    binding is a binding, and that both build systems compile the vendored
    source."""
    aud = (NATIVE / "moy_audio" / "moy_aud.c").read_text(encoding="utf-8")
    c = (NATIVE / "moy_audio" / "modmoy_audio.c").read_text(encoding="utf-8")
    cmake = (NATIVE / "moy_audio" / "micropython.cmake").read_text(encoding="utf-8")
    mk = (NATIVE / "moy_audio" / "micropython.mk").read_text(encoding="utf-8")

    assert "MP_REGISTER_MODULE(MP_QSTR_moy_audio" in c
    assert '#include "moy_audio.h"' in aud
    for fn in ("moy_bank_parse(", "moy_audio_init(", "moy_audio_render(",
               "moy_audio_sfx(", "moy_audio_beep(", "moy_audio_music(",
               "moy_audio_music_stop(", "moy_audio_sound_stop("):
        assert fn in aud, fn
    # ...and no synth of its own: the giveaways of the reimplementation this
    # replaced. If one comes back, the boards have two synths again and only
    # one of them is the spec.
    for src in (aud, c):
        code = "\n".join(ln for ln in src.splitlines()
                         if not ln.lstrip().startswith("//"))
        for gone in ("moy_sample_wave", "moy_mix_block", "moy_advance_step",
                     "voice_set", "voice_read", "active_mask", "set_master"):
            assert gone not in code, gone
    # The binding converts arguments; the libmoy calls are moy_aud.c's.
    assert "moy_audio_render(" not in c and "moy_bank_parse(" not in c

    assert "libmoy/moy_audio.c" in cmake and "moy_aud.c" in cmake
    assert "target_link_libraries(usermod INTERFACE usermod_moy_audio)" in cmake
    assert "libmoy/moy_audio.c" in mk and "moy_aud.c" in mk
    assert "SRC_USERMOD_C += $(MOY_AUDIO_MOD_DIR)/modmoy_audio.c" in mk


def test_web_runner_audio_pulls_the_kernels_mix():
    """The wasm runner builds the SAME module (its build.sh stages
    native/moy_audio, which ships its own micropython.mk), so the browser's
    synth is libmoy too -- one audible behaviour across every target. The page
    pulls the kernel's mix once a frame; no per-frame marshalling came back."""
    web = Path("firmware/web_runner")
    boot = (web / "web_boot.py").read_text(encoding="utf-8")
    build = (web / "build.sh").read_text(encoding="utf-8")
    assert "native/moy_audio" in build
    assert not (web / "moy_audio_micropython.mk").exists()
    assert "moy_audio_micropython.mk" not in build
    assert "class _RunnerPump(PcmPump):" in boot
    assert "na.render_out(" in boot
    assert "audio_out=_RunnerPump()" in boot
    for gone in (".voice_set(", ".voice_read(", "._advance_music(", "bank_load("):
        assert gone not in boot, gone


def test_the_feeder_task_is_pinned_lazy_and_chunked():
    """The I2S feed is a native C task PINNED TO THE BOARD'S MOY_AUDIO_CORE
    (core 1 unless named; the P4s, the T-Deck and the CoreS3 name 0, off the
    VM's core) that owns the IDF
    i2s_std channel and feeds it continuously, decoupled from the frame: the VM
    cannot run Python there, only a pure-C task can. It is created at the
    first focus of a session or the first stream (moy_aud_focus,
    moy_audio_snd_open -> moy_aud_out_start), never at boot, and renders in chunks, so a verb waits tens of microseconds, not a
    block. C-side facts no host test reaches; the mix itself is executed by
    tests/test_audio_session.py."""
    out = (NATIVE / "moy_audio" / "moy_aud_out.c").read_text(encoding="utf-8")
    aud = (NATIVE / "moy_audio" / "moy_aud.c").read_text(encoding="utf-8")

    tasks = (NATIVE / "moy_kernel" / "moy_tasks.h").read_text(encoding="utf-8")

    assert "moy_task_spawn_as(MOY_TASK_AUDIO, NULL, 4096 + OUT_SAMPLES * 2" in out
    # The table's row: its priority and the core, unless the board names one.
    assert 'X(AUDIO, "moy_audio", MOY_TASK_GIVEN, MOY_AUDIO_PRIO, MOY_AUDIO_CORE, 1)' in tasks
    assert "#define MOY_AUDIO_CORE 1 " in tasks
    # Under the esp_timer task where the two share a core.
    assert "#define MOY_AUDIO_PRIO (ESP_TASK_TIMER_PRIO - 1)" in tasks
    for board in ("esp32_p4_wifi6_touch_lcd_7b/boards/MOYBYTE_P4",
                  "guition_jc8012p4a1c/boards/MOYBYTE_GUITION_P4",
                  "elecrow_crowpanel_p4_10_1/boards/MOYBYTE_ELECROW_P4",
                  "lilygo_t_deck_plus_mainline/boards/MOYBYTE_TDECK",
                  "m5stack_cores3_se/boards/MOYBYTE_CORES3"):
        h = (Path("firmware") / board / "mpconfigboard.h").read_text(encoding="utf-8")
        assert re.search(r"#define MOY_AUDIO_CORE\s+\(0\)", h), board
    for fn in ("i2s_new_channel(", "i2s_channel_init_std_mode(",
               "i2s_channel_write(", "xSemaphoreCreateMutex(",
               "xSemaphoreTake(", "xSemaphoreGive("):
        assert fn in out, fn
    assert "off += MIX_CHUNK" in out
    assert "moy_aud_render(block + off, MIX_CHUNK)" in out
    # The lazy start: only a live session's focus and a stream's open reach it.
    rest = aud
    for opens in ("int moy_aud_focus(", "int moy_audio_snd_open("):
        fn = aud[aud.index(opens):]
        fn = fn[:fn.index("\n}\n")]
        assert "moy_aud_out_start()" in fn
        rest = rest.replace(fn, "")
    assert "moy_aud_out_start" not in rest
    # No fallback feed: a board whose output cannot start has no audio.
    for gone in ("machine.I2S", "i2s.irq", "legacy"):
        assert gone not in out, gone


def test_the_mix_reads_one_copy_of_each_sessions_state():
    """THE OVERLAPPING-SFX DROP, and why it cannot recur (#41 -> #97).

    The feeder used to mix from a SNAPSHOT of a shared voice array and fold
    its advanced cursor back afterwards, which meant deciding whose copy was
    authoritative; a same-SFX retrigger fooled the first arbiter and sound 2
    never played. libmoy owns the state and each session holds exactly ONE
    copy of it, so there is no snapshot and no fold-back. If a second copy of
    the voice state ever reappears, so does the bug."""
    aud = (NATIVE / "moy_audio" / "moy_aud.c").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in aud.splitlines()
                     if not ln.lstrip().startswith("//"))
    for gone in ("moy_voice_t", "snap[", "memcpy(snap", "->seq", "shared->"):
        assert gone not in code, gone
    assert "moy_audio_render(r->a, out, n)" in code


# -- one Lua runtime ---------------------------------------------------------------------

def test_one_lua_runtime_wired():
    """ONE Lua runtime, and moy_lua is the VM under it: the VM target exports
    no module, moycore binds it through libmoy's own binding, and every tier
    reaches moycore with no chooser in front of it. The factory is executed in
    tests/test_moycore_glue.py."""
    lua_dir = NATIVE / "moy_lua" / "lua"
    assert not (NATIVE / "moy_lua" / "modmoy_lua.c").exists(), \
        "the second Lua runtime is back"
    # The VM survives, library sources only, no standalone mains.
    assert (lua_dir / "lvm.c").exists() and not (lua_dir / "lua.c").exists()
    cmake = (NATIVE / "moy_lua" / "micropython.cmake").read_text(
        encoding="utf-8")
    assert "MP_REGISTER_MODULE" not in cmake and "modmoy_lua" not in \
        cmake.split("# ")[-1], "the VM target must export no module"

    mod = (NATIVE / "moycore" / "modmoycore.c").read_text(encoding="utf-8")
    vm = (NATIVE / "moycore" / "moycore_lua.c").read_text(encoding="utf-8")
    assert "MP_REGISTER_MODULE(MP_QSTR_moycore" in mod
    assert "MP_REGISTER_ROOT_POINTER" in mod       # gc-rooted callables list
    assert "moy_lua_open" in vm and "moy_lua_update" in vm     # libmoy's loop
    assert "py/" not in vm, "the VM half includes nothing of MicroPython"

    # No chooser on any tier: one import, one factory, an ImportError floor.
    # The BOARDS reach it through the shared boot spine -- runtime/boot/device_boot.py
    # holds ONE probe where there used to be two hand-kept copies -- so the
    # import lives there. Each board still has to CALL it, and the second loop
    # is what pins that: a spine nobody invokes is a feature that quietly does
    # not exist, exactly like the web console on the T-Deck.
    for src_path in (runtime_file("device_boot.py"),
                     (Path("firmware/web_runner") / "web_boot.py")):
        src = src_path.read_text(encoding="utf-8")
        assert "from moycore_glue import make_runtimes" in src, src_path
        assert "make_lua_runtime" not in src, "%s still builds the old runtime" % src_path
        assert "except ImportError" in src, src_path
    for src_path in ((ROOT / "modules" / "moy_runtime.py"),
                     (Path("firmware/esp32_p4_wifi6_touch_lcd_7b") / "modules"
                      / "moy_runtime.py")):
        src = runtime_text(src_path)
        assert "boot.runtimes(ws" in src, src_path
        assert "make_lua_runtime" not in src, "%s still builds the old runtime" % src_path
    assert not (ROOT / "modules" / "moy_lua_glue.py").exists()
    api_src = (DEVICE / "device_api.py").read_text(encoding="utf-8")
    assert "moy_lua_glue" not in api_src


def test_moycore_hardware_learned_constraints_pinned():
    """The S3-measured taxes and the safety contracts, on moycore.

    Each of these cost real hardware time to find, and none of them is
    executable by a host test -- allocator caps, a per-file pragma, an
    nlr guard, a build-time VM option -- so they are greps, and they moved with
    the code rather than being retired with it.
    """
    # The binding and the VM it binds (moycore_lua.c: the allocator, the
    # open, the p8 helpers), read as one source.
    mod = "\n".join((NATIVE / "moycore" / name).read_text(encoding="utf-8")
                     for name in ("moycore_lua.c", "modmoycore.c"))
    lua_dir = NATIVE / "moy_lua" / "lua"
    # 1) lua_Alloc is internal-SRAM-first with a headroom floor and a PSRAM
    #    fallback (all-PSRAM measured ~2x slower on the S3's 120MHz-OCT bus),
    #    and the floor is a RUNTIME knob -- the desk's spine sets a board's
    #    [lua] desk_floor_kib (the T-Deck's 24KB) once the boot-time internal
    #    claims are taken; left at 48KB a cart is ~97% PSRAM on the T-Deck,
    #    i.e. the 2x regime. (The knob itself is executed in
    #    tests/test_moycore_loop.py, its declaration in test_board_toml.py.)
    assert "MOY_KMEM_SRAM_CAPS" in mod                 # internal SRAM, one spelling
    assert "MALLOC_CAP_INTERNAL" in (NATIVE / "moy_kernel" / "moy_kmem.h").read_text()
    assert "48 * 1024" in mod                          # the WiFi/DMA headroom floor
    assert mod.index("MOY_KMEM_SRAM_CAPS") < mod.index("MALLOC_CAP_SPIRAM")
    spine = (DEVICE / "desktop_spine.py").read_text(encoding="utf-8")
    assert 'moycore.set_sram_floor(kb)' in spine, \
        "the boot-time floor drop must reach moycore by name"
    # 2) every vendored Lua source carries the in-source -O2 pragma (usermods
    #    compile at -Os, which halved the VM -- the #77 moy_gfx lesson; cmake
    #    source-file properties never reach the linked objects). lrom.c is
    #    Moybyte's own and runs at an install and a state's making, with no
    #    dispatch loop: it keeps the port's -Os (MODIFICATIONS.md, item 7).
    missing = [q.name for q in sorted(lua_dir.glob("*.c"))
               if q.name != "lrom.c"
               and "#pragma GCC optimize" not in q.read_text(encoding="utf-8")]
    assert missing == [], "vendored lua sources missing the -O2 pragma: %s" % missing
    # 3) MP exceptions never longjmp through Lua frames: the trampoline's call
    #    into Python is nlr-protected.
    assert "nlr_push" in mod
    # 4) LUA_32BITS is ON (#67 owner decision 2026-07-18): both boards' FPUs are
    #    single-precision, so doubles are soft-float; 32-bit floats/ints use the
    #    HW FPU and halve TValue. The host builds this same header, so the
    #    parity harnesses run the cart the boards run.
    conf = (lua_dir / "luaconf.h").read_text(encoding="utf-8")
    assert "#define LUA_32BITS\t1" in conf
    # 5) the upcall marshalling diet (#107): small-ints integer args and
    #    interned names back as qstrs. mp_obj_new_int_from_ll unconditionally
    #    heap-allocates an mpz, and paying it per coordinate was 11KB/frame of
    #    garbage in celeste -- a 160-200ms auto-collect every ~6s of play (P4
    #    on glass 2026-07-27). from_ll survives only as the >31-bit fallback.
    tramp = mod[mod.index("static mp_obj_t lua_to_mp"):]
    assert "mp_obj_new_int((mp_int_t)v)" in tramp
    assert "mp_obj_new_int_from_ll" in tramp           # the >31-bit fallback
    # NB: #107's other half -- interning returned names as qstrs -- was the old
    # runtime's and did not come across, deliberately. It paid for itself there
    # because every verb was a trampoline; here the only string-taking verbs
    # left are image/table/text, which carts call once and cache.
    # 6) rnd is SEEDED per run. libmoy's xorshift32 treats con->rng == 0 as a
    #    fixed constant, so leaving it zero gave every run of every cart the
    #    same sequence -- invisible under the old runtime, whose prelude
    #    shadowed rnd with Lua's per-state math.random.
    assert "RUN.c.con.rng    = (uint32_t)mp_hal_ticks_us()" in mod
    # 7) the p8 shim's masked map walk came across with the cart (#66 M0):
    #    4.5ms of celeste's S3 render, and the shim nil-guards the names, so
    #    losing them costs performance silently.
    assert "__moy_map_masked" in mod and "__moy_map_flags" in mod


def test_each_p4_board_says_what_its_layers_in_place_shift_costs():
    """A layer's in-place shift costs what the engine that makes it costs:
    the 2D-DMA's, which each P4 board's board.toml states (`[canvas]
    layer_shift_cost`), or, on a screen turned onto its glass, whose rotate
    holds that engine, the CPU's, the same on every board. The board's runtime
    hands its own to the shared P4 body, which gives the screen's to the
    system canvas its layers come from; measured in #58."""
    body = (_REPO / "device" / "p4_desktop.py").read_text()
    assert ("sys_canvas.shift_costs(None, shift_cost(layer_shift_cost, moy_kernel.screen_rot()))"
            in body)
    tree = ast.parse(body)
    names = {}
    exec(compile(ast.Module([n for n in tree.body if getattr(n, "name", "") == "shift_cost"
                             or isinstance(n, ast.Assign) and n.targets[0].id == "TURNED_SHIFT_COST"],
                            []), "p4_desktop", "exec"), names)
    for board in ("esp32_p4_wifi6_touch_lcd_7b", "guition_jc8012p4a1c",
                  "elecrow_crowpanel_p4_10_1"):
        cost = board_config.board_values(_REPO / "firmware" / board)["LAYER_SHIFT_COST"]
        assert 0 < cost <= 500, "%s states a cost that is not the 2D-DMA's" % board
        assert names["shift_cost"](cost, 0) == cost
        for rot in (90, 270):
            assert names["shift_cost"](cost, rot) == names["TURNED_SHIFT_COST"] > cost
        src = (_REPO / "firmware" / board / "modules" / "moy_runtime.py").read_text()
        assert "layer_shift_cost=LAYER_SHIFT_COST" in src, board


def test_the_vm_going_closes_an_open_lua_run():
    """A soft reset ends the Player's runs and closes moycore's open runtime
    first: without the call, a Lua run a Ctrl-C left open outlives its VM,
    keeps its internal SRAM and refuses the next VM's first run. Executed on
    glass by `on_glass.a_ctrl_c_ends_a_front_run`."""
    src = (NATIVE / "moy_play" / "modmoy_play.c").read_text()
    body = src.split("void moy_play_vm_stop(void) {", 1)[1].split("\n}\n", 1)[0]
    assert "moycore_vm_stop();" in body
    assert "void moycore_vm_stop(void)" in (NATIVE / "moycore" / "modmoycore.c").read_text()


def test_every_tier_takes_one_libm_without_fused_multiply_adds():
    """The kernel's float functions (native/moy_kernel/README.md, THE FLOAT
    FUNCTIONS): the boards' cmake and the unix and wasm ports' make name the
    same lib/libm files, and both compile them with -ffp-contract=off. The
    answers are executed in tests/test_web_lockstep_floats.py (the R32 build
    against the wasm) and on every console by tests/glass/test_carts.py."""
    kernel = Path("native/moy_kernel")
    mk = (kernel / "micropython.mk").read_text()
    cmake = (kernel / "micropython.cmake").read_text()
    make_list = re.search(r"^MOY_LIBM := (.*?[^\\])$", mk, re.M | re.S).group(1)
    cmake_list = re.search(r"^set\(MOY_LIBM (.*?)\)", cmake, re.M | re.S).group(1)
    names = make_list.replace("\\", " ").replace(".c", "").split()
    assert names and names == cmake_list.split()
    assert "-ffp-contract=off" in mk.split("MOY_LIBM_O):", 1)[1].splitlines()[0]
    assert re.search(r"target_compile_options\(moy_libm PRIVATE[^)]*-ffp-contract=off", cmake)
    # log2 is the math module's own on every tier, not the C library's.
    assert "INTERFACE MP_NEED_LOG2=1)" in cmake
    assert "CFLAGS_USERMOD += -DMP_NEED_LOG2=1" in mk
