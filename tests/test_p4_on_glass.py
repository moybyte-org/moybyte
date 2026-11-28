"""On-glass P4 console tests (#58): drive the REAL board over serial.

Gated: they run only when MOYBYTE_P4_PORT is set (e.g.
`MOYBYTE_P4_PORT=/dev/ttyACM0 .venv/bin/python -m pytest
tests/test_p4_on_glass.py -v`), so the normal host suite never needs
hardware. One board reset per module; tests share the session and are
ordered (file order == execution order), each leaving the console in the
state the next one expects -- an on-glass tour, not isolated units.

The device half is the serial dev-command set in
firmware/esp32_p4_wifi6_touch_lcd_7b/modules/moy_runtime.py (`swipe` feeds
the real pointer path, `state` answers with a JSON snapshot); the driver is
tools/p4_autotest.P4Board. This is the only one of the three suites whose
board may be RESET -- its `[serial]` block does not declare `attach_only`,
because the CH343 is an external USB-UART that survives a chip reset. The
handful of checks it shares with the two fullscreen-tier boards live in
tests/on_glass.py; everything below that is windowed-desk or OTA is this
board's alone.
"""

import pytest

import on_glass
from on_glass import ROOT

PORT, pytestmark = on_glass.gate("MOYBYTE_P4_PORT", "the P4")


@pytest.fixture(scope="module")
def board():
    with on_glass.session(
            PORT,
            board_dir=ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b") as b:
        b.cmd("diag 1")            # this suite asserts PERF lines flow
        yield b
        # Leave the board freshly booted on the desk for a human -- the one
        # board this may be done to (see the module docstring).
        b.ser.write(b"\r\x03")
        b.drain(0.5)
        b.ser.write(b"\x04")
        b.drain(1.0)


# The engine's idle cost (docs/history/wasm_tier_plan_2026-09.md, guard 1). FIRST in
# the file on purpose: the comparison is against a fresh boot, and the wasm
# block at the end brings the radios up. Measured 2026-09-30 on a module-free
# image of the same tree, at the launcher right after boot: (free, largest)
# internal SRAM -- less TF_CARD_SRAM, what the card driver holds once the card
# is the cart store (2026-10-05, same image and same fresh boot: 275143 free
# with the engine and no card code, 274299 with the card mounted). The engine's
# own cost stays the bound the guard measures.
TF_CARD_SRAM = 844
# And less KERNEL_SRAM, the kernel's static share (native/moy_kernel: its
# panic wrapper in IRAM and its statics), which every console image carries
# and native/moy_play/moy_play.h bounds on its own: measured
# 2026-10-06 on the Waveshare P4; the Guition P4 runs the same code, the internal heap an image that takes
# the module has against the same tree denying it.
# Plus the glass's statics (native/moy_glass: its tables' roots and the
# present engine), 48 bytes of .dram0.bss by the link map against dev
# 82144715, 2026-10-07.
# And the links' statics (native/moy_net/moy_link.c: the link's ring header,
# its latch and its flag), 40 bytes of .bss and .data by the objects' sizes,
# 2026-10-07; the port's espnow module they replace held its ring in the heap.
# And the WiFi driver's (native/moy_net/moy_wifi.c: its state, latch and
# connect flag), 56 bytes of .bss and .data by the object's sizes, 2026-10-07.
# Plus the kernel's audio (native/moy_audio, which this
# board takes since #82: its table roots, counters and output state), 304 bytes
# of .dram0.data and .bss by the link map against dev cafae3a2, 2026-10-07; the
# feeder's stack, ring and lock are allocated at the first cart, not at boot.
# Plus input's statics (native/moy_input: the kernel table's latches, the
# drivers' state, the kernel's I2C bus, which the carve compiled as a stub, and
# NimBLE's bond cache, ble_store_config, in place of MicroPython's bluetooth),
# 1455 bytes of .dram0.bss and .data by the objects' sizes, 2026-10-07.
# And the webhost's (native/moy_net/moy_webhost.c: the pointer to its state,
# which with its buffers is PSRAM), 4 bytes of .bss by the link map, 2026-10-07.
# And the WiFi driver's reconnect timer handle and backoff, 5 bytes of .bss by
# the link map, 2026-10-07 (the esp_timer it creates is the heap's).
# And the updater's (native/moy_net/moy_ota.c: the pointers to its state, its
# clients, its keys and the trusted set, which are PSRAM), its slot's position
# (moy_net_port.c) and the WiFi driver's kept-network flag, 38 bytes of .bss by
# the objects' sizes, 2026-10-07.
# And the web-console switch's (native/moy_net/moy_webconsole.c: the pointer
# to its state, which is PSRAM), 4 bytes of .bss by the object's size,
# 2026-10-07.
# And the setup portal's responder (native/moy_net/moy_dns.c: the pointer to
# its state, PSRAM) and the WiFi driver's access-point interface, 8 bytes of
# .bss by the objects' sizes, 2026-10-08.
# And the internal flash volume's (native/moy_store/moy_kvfs.c: the pointer to
# the kernel's littlefs instance, whose config and caches are PSRAM), 4 bytes
# of .bss by the object's size, 2026-10-08.
# And the frame's (native/moy_kernel: the loop's, the reader's and the
# ladder's statics and the VM-side stage table; the meters, the PERF window
# and the line buffer are PSRAM), 756 bytes of idle internal heap measured
# 2026-10-08 against the same tree's dev image on a fresh boot.
# Less what moy_alloc's registry gave back, its nodes moved to PSRAM beside
# their buffers (native/moy_alloc), net of first light, the board's
# dev-channel words and the kernel's HITCH and LOOP lines: 312 bytes of idle
# internal heap measured 2026-10-08 against dev 326a147f, fresh boots.
# And the cart path's statics (native/moy_play: the run's pointer, whose state
# is PSRAM, and the binding's two root pointers; native/moycore: the frame's
# split, which replaced the binding's own), 16 bytes of internal heap by the
# heap's total against dev 502be7fd, fresh boots, 2026-10-08.
# And the kernel's screens in the look (native/moy_kernel, native/moy_gfx/
# moy_path.c: the floor's view at 64 columns and its geometry's band and
# scratch, the splash palette, the faces' lent scratch and the screens'
# PSRAM block's pointer), 270 bytes of .bss by the objects' sizes,
# 2026-10-26; the scratch and the band themselves are PSRAM.
# And the terminal's shell (native/moy_sh: moy_sh_g, the running or parked
# session's pointer; every session is PSRAM), 4 bytes of .bss by the
# link map, 2026-11-05.
# Less the floor's state (native/moy_kernel: the recovery view and its
# geometry, k_floor_t), PSRAM since 2026-11-05 where it was .bss: 640 bytes
# by the link map.
KERNEL_SRAM = 1288 + 48 + 40 + 56 + 304 + 1455 + 4 + 5 + 38 + 4 + 8 + 4 + 756 - 312 + 16 + 270 + 4 - 640
# And less TEXT_SRAM, the text view's statics (native/moy_ui/moy_ui_text.c,
# moy_ui_api_text.c, modmoy_ui.c: the code tones and the pointers to the
# block the views share, which is PSRAM, with the compiled face's line
# cursor, whose moy_ui_wasm.c the clean cut removed): 44 bytes of .bss and
# .data by the objects' sizes, 2026-10-28.
TEXT_SRAM = 44
# And less LATE_SRAM, the statics that landed while this guard was skipped
# (from 2026-11-06 a password on the card served SSH, which held the radio at
# boot), by the link maps of 26fe07bc5 and of a 2026-10-20 build:
# U-mode's (native/moy_elf/moy_umode.S and .c, a3e255c43: the trap entry, the
# vector table and the kernel side of a U-mode call, in IRAM because a trap
# taken with the cache off must reach them, and their statics), 5206 bytes;
# and the USB device stack's, net: MicroPython's TinyUSB CDC device, 3130
# bytes of statics in the module-free image, went with the `usb` host
# (cce0e58f2, 2026-11-04), and native/moy_usbdisk's TinyUSB MSC device
# (2ac0cbc09, 2026-11-08) keeps 1107, its endpoint buffer PSRAM
# (tools/patch_tinyusb_msc_psram.py). A static moves the end of the internal
# heap's low region, and the boot's allocations that no longer fit there
# land ahead of the high region's largest block, so the largest block's
# baseline takes them too.
LATE_SRAM = 5206 + 1107 - 3130
# Less CORE_DUMP_SRAM, what the core dump keeps internal (8fa65650d,
# 2026-11-09), all of it reached by a panic with the cache off: its own
# 1792-byte stack (the IDF's floor while task stacks may be PSRAM), 1892 with
# what the IDF adds to it; the ISR stacks, which an ELF dump needs at 2096
# bytes a core where they were 1536, 1120; the kernel's table of loaded
# modules, which the dump carries (native/moy_elf/moy_elf_maps.h,
# .dram2.coredump), and its keys, 240; and the panic's registers,
# frames, ELF notes and flash config, with the flash, port and log functions
# the writer calls with the cache off, 809 by the objects' sizes.
# 4040 bytes by the heap's start against dev eb0498275 less the other objects'
# growth, link maps, 2026-11-09.
# And BATCH6_SRAM, the statics of the kernel's alarms (native/moy_kernel/
# moy_evq.c: the woken pids and the timer counters, the timers themselves
# PSRAM in their queues), the media service's last run's end and key time
# (native/moy_media/moy_media.c, its state PSRAM) and the VM queue's flag,
# 70 bytes of .bss, and 2 bytes of IRAM the compiler's output moved: 72 by
# the link map against dev eb0498275, 2026-11-09; and 48 bytes more of the
# idle heap in use, which no allocation in the batch names: fresh boots read
# 269731 free at eb0498275 and 265571 at 65e7e49ae, 4160 against the heap
# start's 4112.
CORE_DUMP_SRAM = 4040
BATCH6_SRAM = 72 + 48
# Plus MOVED_SRAM, internal statics moved to PSRAM against them, each made at
# its first use: the per-verb profiler's counters (native/moycore/
# moycore_prof.c, 2304 bytes, made when LUAPROF installs), the compiled face's
# shape scratch (native/moy_ui/moy_ui_run.c, 1236, made while a compiled
# app's theme names another shape) and the dev channel's `state` line while a
# run is in front (native/moy_kernel/moy_devch.c, 1024): 4560 bytes by the
# heap's start against 65e7e49ae, link maps, 2026-11-09. With them the
# heap's start sits where it was at eb0498275 or lower, and the largest
# block with it.
MOVED_SRAM = 4560
# And TAP_FONTS_SRAM, the tap floor's two font roles in the UI's font tables
# (native/moy_ui/moy_ui.c's `s_font`, 8, and the main instance's `font_from`
# and `font_local`, native/moy_ui/moy_ui_api.h, 16): ids the draw path reads
# every row, so they stay internal. 24 bytes of .bss by the link map against
# dev 57dfc2d20, 2026-11-11.
TAP_FONTS_SRAM = 24
WASM_IDLE_BASELINE = (276743 - TF_CARD_SRAM - KERNEL_SRAM - TEXT_SRAM - LATE_SRAM
                      - CORE_DUMP_SRAM - BATCH6_SRAM + MOVED_SRAM - TAP_FONTS_SRAM,
                      188416 - LATE_SRAM)
WASM_BOARD_DIR = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"


def test_the_wasm_engine_costs_the_idle_desk_at_most_a_constant(board):
    on_glass.wasm_idle_cost_is_bounded(board, WASM_IDLE_BASELINE,
                                       ble_at_boot=True)

@pytest.fixture(scope="module")
def wasm(board):
    return on_glass.wasm_push(board, WASM_BOARD_DIR)


# The rest of the engine's checks that bring no radio up, while the desk is
# still fresh: the Lua guard in particular needs an internal heap the radios
# have not spent, or its control run falls back to PSRAM by itself.


def test_the_hello_module_runs_and_foreign_modules_are_refused(board, wasm):
    on_glass.wasm_hello_runs_and_foreign_modules_are_refused(
        board, WASM_BOARD_DIR, wasm)


def test_consent_lets_only_a_missing_signature_through(board, wasm):
    on_glass.wasm_consent_lets_only_a_missing_signature_through(
        board, wasm)


def test_a_misaligned_load_or_store_of_any_width_is_exact(board, wasm):
    on_glass.wasm_misaligned_access_is_exact(board, wasm)


def test_a_saturating_float_to_int_conversion_is_exact(board, wasm):
    on_glass.wasm_saturating_conversions_are_exact(board, wasm)


def test_the_run_stack_works_in_psram_and_internal_sram(board, wasm):
    on_glass.wasm_run_stack_placements(board, wasm)


def test_terminate_reaches_a_runaway_only_at_its_end(board, wasm):
    on_glass.wasm_runaway_runs_to_its_end(board, wasm)


def test_a_lua_cart_after_a_wasm_run_keeps_its_sram(board, wasm):
    on_glass.wasm_lua_after_wasm_keeps_its_sram(board, wasm)


# -- the Player path (docs/history/wasm_tier_plan_2026-09.md, phase 3) ---------------
# Compiled carts from the launcher, WiFi off -- the state a cart plays in, so
# before the radio guards. The floors are this board's median drawn fps
# measured on 2026-09-25, less a margin; the measurements are the owner's to
# post, and native/moy_wasm/README.md states the per-board ceiling.
WASM_HELLO_FPS_FLOOR = 27
WASM_BLIT_FPS_FLOOR = 50


@pytest.fixture(scope="module")
def wasm_carts(board):
    return on_glass.wasm_carts_push(board, WASM_BOARD_DIR)


def test_a_compiled_app_reaches_its_roles_through_imports(board):
    root = on_glass.wasm_app_push(board, WASM_BOARD_DIR)
    try:
        on_glass.wasm_app_reaches_its_roles(board, root)
    finally:
        on_glass.remove_carts(board, on_glass.WASM_APPS)


def test_a_compiled_app_draws_the_toolkits_widgets(board):
    root = on_glass.wasm_app_push(board, WASM_BOARD_DIR)
    try:
        on_glass.wasm_app_draws_the_toolkit(board, root)
    finally:
        on_glass.remove_carts(board, on_glass.WASM_APPS)


def test_the_hello_wasm_cart_holds_its_floor(board, wasm_carts):
    on_glass.wasm_cart_holds_its_floor(board, wasm_carts["hello"],
                                       WASM_HELLO_FPS_FLOOR,
                                       check=on_glass.hello_read_its_greeting)


def test_a_full_frame_blit_cart_holds_its_floor(board, wasm_carts):
    on_glass.wasm_cart_holds_its_floor(board, wasm_carts["blit"],
                                       WASM_BLIT_FPS_FLOOR)


# par (moy-spec SPEC.md §16.10): a compiled cart's items on this board's
# second core leave exactly what running them in order leaves, each on its
# own stack, and the board's one lane runs some of them.
def test_par_items_across_the_cores_match_them_in_order(board, wasm_carts):
    on_glass.wasm_par_matches_items_in_order(board, lanes=1)


# A palette frame stays the blit's on a P4 (ESP-IDF disables the PPA's
# palette mode); a direct-colour one goes to the glass from the cart's memory
# (the Jet section below), and the board says it lacks the frame fold by
# absence.
def test_a_compiled_carts_palette_frames_are_written_into_the_canvas(board, wasm_carts):
    on_glass.p4_palette_frames_keep_the_blit(board, wasm_carts["blit"])


def test_a_compiled_cart_with_no_module_runs_on_the_interpreter(board, wasm_carts):
    on_glass.wasm_no_module_at_all_runs_on_the_interpreter(board, WASM_BOARD_DIR)


def test_a_compiled_cart_whose_module_was_tampered_with_is_refused(board, wasm_carts):
    on_glass.wasm_tampered_module_is_refused(board, WASM_BOARD_DIR)


def test_an_unsigned_cart_runs_natively_only_with_native_granted(board, wasm_carts):
    on_glass.wasm_unsigned_cart_follows_its_consent(board, WASM_BOARD_DIR)


def test_a_compiled_cart_too_big_for_the_board_opens_the_notice(board, wasm_carts):
    on_glass.wasm_too_big_cart_opens_the_notice(board, WASM_BOARD_DIR)


def test_a_trap_in_init_is_the_carts_own_error(board, wasm_carts):
    on_glass.wasm_init_trap_is_the_carts_own_error(board, WASM_BOARD_DIR)


def test_a_compiled_cart_out_of_native_stack_traps_with_its_numbers(board, wasm_carts):
    on_glass.wasm_deep_recursion_traps_with_its_numbers(board, WASM_BOARD_DIR)


def test_a_folder_in_the_cart_reads_as_a_missing_file(board, wasm_carts):
    on_glass.wasm_read_of_a_folder_reads_nothing(board, WASM_BOARD_DIR)


def test_a_compiled_carts_written_files_outlive_its_session(board, wasm_carts):
    on_glass.wasm_written_files_outlive_the_session(board, WASM_BOARD_DIR)


# The compiled tier's showcase, Jet Teapot (ports/jet/README.md), from the
# launcher: uncapped with WiFi off, in Phong -- the costliest of its three
# shadings and the steadiest to measure -- at half and at full width. The
# floors sit about a fifth under what this board drew, its raster on both
# cores, when they were set (2026-10-01); the figures are #158's. The cart stays installed as it ships.
JET_HALF_FPS_FLOOR = 27
JET_FULL_FPS_FLOOR = 22


def test_the_jet_showcase_holds_its_floor_at_half_width(board):
    on_glass.jet_holds_its_floor(board, WASM_BOARD_DIR, JET_HALF_FPS_FLOOR,
                                 width="half", shading="phong")


def test_the_jet_showcase_holds_its_floor_at_full_width(board):
    on_glass.jet_holds_its_floor(board, WASM_BOARD_DIR, JET_FULL_FPS_FLOOR,
                                 shading="phong")


# Its blit565 frames go to the glass from the cart's memory: the PPA scales
# them from there and the GDMA snapshots each into the run's scratch, and
# nothing writes them into the game canvas (device/p4_canvas.py).
def test_the_showcases_frames_go_to_the_glass_from_the_cart(board):
    on_glass.jet_push(board, WASM_BOARD_DIR)
    on_glass.p4_compiled_frames_go_to_the_glass_from_the_cart(
        board, on_glass.JET_TITLE, glass=True)


# A fullscreen compiled play runs in the kernel's front with the VM up: the
# same scale and snapshot, in C (moy_glass.front's frame op), and the glass
# holds the scale of the copy the front kept, byte for byte.
def test_a_compiled_run_shows_its_frames_in_front(board):
    on_glass.jet_push(board, WASM_BOARD_DIR)
    on_glass.a_compiled_run_shows_its_frames_in_front(board, on_glass.JET_TITLE, "dsi")


# Doom, built by the recipe (experiments/wasm_aot/doom/): its frames are the
# host's, and the run's median drawn fps holds a floor about a fifth under
# what this board drew when it was set (2026-09-28, the figures are #158's).
# Skips until the developer has built the cart, which is never in the
# repository or CI.
DOOM_FPS_FLOOR = 32


def test_doom_frames_match_the_host(board):
    on_glass.doom_frames_match_the_host(board, WASM_BOARD_DIR,
                                        floor=DOOM_FPS_FLOOR)


# A file doom1.wad's size (4196020 bytes): the regression for "the board did
# not arm the raw upload (no reply)" on this UART. Slow by design (this
# board's ack is its only backpressure) -- measured ~8 minutes for the send.
def test_a_doom_sized_file_is_skipped_when_current_and_sent_when_not(board):
    on_glass.big_push_skips_when_current_and_sends_when_changed(
        board, WASM_BOARD_DIR)


def test_wifi_status_is_readable(board):
    on_glass.wifi_status_is_readable(board)


def test_the_kernel_verifies_a_signed_manifest(board):
    on_glass.the_kernel_verifies_a_signed_manifest(board)


def test_the_internal_volume_is_the_kernels(board):
    on_glass.the_internal_volume_is_the_kernels(board)


def test_wifi_is_off_at_rest(board):
    on_glass.wifi_is_off_at_rest(board)


def test_leaving_paint_saves_a_stroke(board):
    """A stroke on a blank page, then home: saved, read back, no reset."""
    on_glass.paint_saves_a_stroke_on_leaving(board)


def test_draw_gates_are_installed(board):
    on_glass.draw_gates_are_installed(board, windowed=True)


def test_draw_gates_take_the_traffic(board):
    on_glass.draw_gates_take_the_traffic(board, windowed=True)


def test_the_log_word_reads_the_ring(board):
    on_glass.the_log_word_reads_the_ring(board)


def test_the_shell_answers_over_serial(board):
    on_glass.the_shell_answers_over_serial(board)


def test_wasi_commands_run_in_the_shell(board):
    on_glass.wasi_commands_run(board, WASM_BOARD_DIR)


def test_elf_commands_run_in_the_shell(board):
    on_glass.elf_commands_run(board, WASM_BOARD_DIR)


def test_elf_modules_run_isolated_in_u_mode(board):
    on_glass.elf_umode_isolates(board, WASM_BOARD_DIR)


def test_pkg_installs_a_cart_from_the_carts_repo(board):
    on_glass.pkg_installs_a_cart_from_the_carts_repo(board)


def test_the_clock_syncs_when_the_network_comes_up(board):
    on_glass.the_clock_syncs_when_the_network_comes_up(board)


def test_an_alarm_wakes_the_screen_and_at_logs(board):
    on_glass.an_alarm_wakes_the_screen_and_at_logs(board)


def test_the_event_rings_keep_their_records(board):
    on_glass.the_event_rings_keep_their_records(board)


def test_a_gpio_lease_loses_no_tap(board):
    on_glass.a_gpio_lease_loses_no_tap(board, "esp32_p4_wifi6_touch_lcd_7b")


def test_a_lease_runs_a_driver_and_a_crash_leaves_it_safe(board):
    on_glass.a_lease_runs_a_driver_and_a_crash_leaves_it_safe(board, "esp32_p4_wifi6_touch_lcd_7b")


def test_the_scheduler_stops_a_runaway_service(board):
    on_glass.the_scheduler_stops_a_runaway_service(board)


def test_a_lua_service_runs_on_a_task_of_its_own(board):
    on_glass.a_lua_service_runs_on_a_task_of_its_own(board)


def test_a_lua_app_s_every_runs_beside_a_python_app_s(board):
    on_glass.a_lua_app_s_every_runs_beside_a_python_app_s(board)


def test_the_painter_matches_the_host(board):
    on_glass.painter_matches_host(board)


def test_the_sprites_match_the_host(board):
    on_glass.sprites_match_host(board)


def test_the_picker_kernel_matches_sspr(board):
    on_glass.picker_kernel_matches_sspr(board)


def test_shift_last_and_copy_last_into_match_the_reference(board):
    on_glass.shift_last_matches_the_reference(board, p4=True)


def test_a_fuzzed_font_corpus_loads_as_on_the_host(board):
    on_glass.fonts_match_host(board)


def test_a_fuzzed_layout_corpus_reads_as_on_the_host(board):
    on_glass.layouts_match_host(board)


def test_custom_themes_derive_as_on_the_host(board):
    on_glass.theme_custom_matches_host(board)


def test_the_theme_font_is_installed(board):
    on_glass.the_theme_font_is_installed(board)


def test_the_glyph_lane_draws_the_hosts_bytes(board):
    on_glass.glyph_lane_matches_host(board, 'desktop')


def test_a_stale_handle_is_refused_loudly(board):
    on_glass.stale_handle_is_refused_loudly(board)


def test_mem_reports_the_heap(board):
    on_glass.mem_reports_the_heap(board)


def test_a_quiet_console_collects_its_garbage(board):
    on_glass.a_quiet_console_collects_its_garbage(board)


def test_a_quiet_console_leaves_a_live_heap_alone(board):
    on_glass.a_quiet_console_leaves_a_live_heap_alone(board)


def test_the_saver_comes_and_its_wake_repaints(board):
    on_glass.idle_saver_and_wake(board)


def test_internal_flash_commits_under_a_running_cart(board):
    ms = on_glass.internal_flash_commits_under_a_cart(board)
    print("\nlongest internal-flash commit under a cart: %d ms" % ms)


def test_the_frame_is_the_kernels(board):
    on_glass.the_frame_is_the_kernels(board)


def test_no_display_underruns(board):
    on_glass.display_underruns_are_zero(board)


def test_perf_lines_flow(board):
    """One format on every board (#206 item 2), plus the column only this one
    can fill: the async-PPA overlap counters.

    The windowed WM's pass split (wmr/wmw/wms) moved to its own test below. It
    was asserted here as "not None" against whatever line an IDLE desk happened
    to emit, and since `c95bf89` those meters are TAKEN -- so a sample in which
    the WM drew nothing reads `-`, which is the honest answer and was being read
    as a regression."""
    got = on_glass.perf_line_is_the_one_format(board)
    assert isinstance(got["ppa"], tuple) and len(got["ppa"]) == 5, got
    assert got["ppa"][4] == 0, "PPA timeouts must stay 0: %r" % (got["ppa"],)


def test_the_wm_meters_answer_for_the_frame_they_measured(board):
    on_glass.wm_meters_answer_for_the_frame_they_measured(board)


def test_a_drag_touches_no_storage_and_rebuilds_no_cache(board):
    on_glass.a_drag_touches_no_storage_and_rebuilds_no_cache(board)


def test_idle_screen_blank_and_wake(board):
    """The #58 power save: the panel blanks after an idle timeout and any input
    wakes it, while the loop, the cart and this very serial channel stay live.

    The shared body is the blank/wake/`power off` trio every board runs; what
    is this board's is the tail -- 0 disables the timer outright, which the S3
    suites do not pin."""
    on_glass.idle_blank_and_wake(board)

    # 0 disables it outright: no blank, however long the silence.
    board.cmd("power 0", wait_for="REMOTE power")
    board.drain(6.0)
    line = board.cmd("power", wait_for="REMOTE power")
    assert "asleep=False" in line, "a disabled timer still blanked: %r" % line
    board.cmd("power 300", wait_for="REMOTE power")     # restore the default


# -- the OTA manifest verifier, in the kernel (#53, #224) ----------------------
#
# The verifier is native/moy_net/moy_ota.c's: the canonical text, SHA-256 and
# the RSA-2048 modexp in C. The host suite runs the same C over net_binding;
# every console's suite runs the image's own build of it
# (on_glass.the_kernel_verifies_a_signed_manifest), and this one times it.

def test_verification_is_fast_enough_to_not_think_about(board):
    on_glass.ota_verification_is_fast_enough(board)


def test_the_ota_updater_is_live_on_this_board(board):
    on_glass.ota_updater_is_live(board, "p4")


def test_the_rollback_confirm_comes_from_the_frame_loop(board):
    on_glass.rollback_confirm_comes_from_the_frame_loop(board)


def test_a_pending_marker_becomes_a_verdict_on_this_board(board):
    on_glass.pending_marker_becomes_a_verdict(board)


# -- the browser console baked into the image (moy_web) -----------------------


def test_the_cart_store_is_the_card_when_one_mounted(board):
    on_glass.cart_store_follows_the_card(board)


def test_a_card_transfer_takes_no_memory_of_its_own(board):
    on_glass.sd_card_io_allocates_nothing(board, on_glass.SD_PSRAM, saves=False)


def test_the_web_console_add_on_fits_this_image(board):
    on_glass.web_console_add_on_fits_the_image(board)


def test_a_lua_cart_runs_and_exits(board):
    """The Lua tier reaches every board by default; pin it with a real run."""
    on_glass.cart_runs_and_exits(board, "sakura lua", title="Sakura Lua",
                                 door="shell", clear=3)


def test_a_cart_runs_and_exits(board):
    """The desk tier's door: ws.spine.exit() out, not the cart-quit flag. A `run`
    from the tour's projects arrangement opens the cart under it, where the
    first draft's cart-quit exit did not pop -- so this board pins the launch
    and the shell's own close, while the fullscreen tiers pin the kid-facing
    flag."""
    on_glass.cart_runs_and_exits(board, "star", door="shell", clear=3)


@pytest.mark.parametrize("spec,title", on_glass.VM_FREE_SEEDS)
def test_a_vm_free_frame_makes_no_crossing(board, spec, title):
    on_glass.a_vm_free_frame_makes_no_crossing(board, spec, title, door="shell",
                                               clear=3)


@pytest.mark.parametrize("spec,title", on_glass.VM_FREE_SEEDS)
def test_a_front_run_makes_no_crossing(board, spec, title):
    on_glass.a_front_run_makes_no_crossing(board, spec, title, clear=3)


# The compiled half of the same check: the blit fixture's frames run in the
# kernel's Player on the engine's thread, and neither its frames nor its run's
# books since launch hold an APP, SERVICE or REFUSED crossing; the hello
# fixture reads its greeting from its own folder at _init, in C.
@pytest.mark.parametrize("which", ("blit", "hello"))
def test_a_compiled_frame_makes_no_crossing(board, wasm_carts, which):
    title = wasm_carts[which]
    on_glass.a_vm_free_frame_makes_no_crossing(board, title.lower(), title,
                                               door="shell", clear=3, runtime="wasm")


# The runaway watch (native/moy_play/moy_play.h): a frame that never comes
# back is ended, Lua on its line and a compiled cart at its next import call.
@pytest.fixture(scope="module")
def stuck_carts(board):
    on_glass.stuck_carts_push(board, WASM_BOARD_DIR)


@pytest.mark.parametrize("runtime", ("lua", "wasm"))
def test_a_frame_that_never_ends_is_ended(board, stuck_carts, runtime):
    on_glass.a_stuck_run_is_ended(board, runtime)


# A Lua app on the UI tree: the image's frozen layer over the C engine.
@pytest.fixture(scope="module")
def tree_form(board):
    on_glass.tree_form_push(board, WASM_BOARD_DIR)


def test_a_lua_tree_app_runs_on_the_engine(board, tree_form):
    on_glass.a_lua_tree_app_runs_on_the_engine(board)


# The timed lanes (native/moy_wasm/moy_wasm_session.h): moy_audio and moy_timer
# run on their own core, AOT and interpreted, and a lane that spins is struck
# at its deadline, the ring muted, the cart running on.
@pytest.fixture(scope="module")
def lanes_carts(board):
    on_glass.lanes_carts_push(board, WASM_BOARD_DIR)


@pytest.mark.parametrize("runaway", (False, True))
@pytest.mark.parametrize("tier", ("aot", "interp"))
def test_a_cart_s_timed_lanes_run_and_a_runaway_is_struck(board, lanes_carts, tier, runaway):
    on_glass.timed_lanes_run(board, tier, runaway)


# -- the engine's radio guards (docs/history/wasm_tier_plan_2026-09.md, phase 1) ------
# LAST in the file: both bring WiFi up (released again) and the second starts
# BLE, and the WiFi driver keeps its internal RAM for the rest of the boot.


def test_load_unload_loop_under_a_live_cart_and_wifi(board, wasm):
    on_glass.wasm_load_unload_under_flush_and_wifi(board, wasm)


def test_a_run_with_wifi_and_ble_up_costs_at_most_a_constant(board, wasm):
    on_glass.wasm_low_water_with_radios_up(board, wasm)


def test_the_kernel_lit_the_logo_before_any_vm(board):
    on_glass.the_kernel_lit_the_logo(board)


def test_heapcaps_mem_and_hush_are_the_kernels_words(board):
    on_glass.board_words_are_the_kernels(board)


def test_loop_is_the_kernels_line_with_every_stage(board):
    on_glass.loop_line_is_the_kernels(board)


def test_a_ctrl_c_ends_a_run_in_front_and_reaches_the_repl(board):
    on_glass.a_ctrl_c_ends_a_front_run(board, clear=3)


def test_bluetooth_stops_and_starts_again(board):
    on_glass.ble_stops_and_starts_again(board)


# LAST in the file: twenty soft resets end on a freshly started VM.
def test_twenty_soft_resets_leave_psram_flat(board):
    on_glass.soft_resets_leave_psram_flat(board, n=20)
