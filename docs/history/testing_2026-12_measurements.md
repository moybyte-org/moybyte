# Testing, 2026-12: the measurements of 2026-11-27

Appendix A of `docs/testing_2026-12.md`, moved here because it is a dated record,
not a description of how testing works. Each table says when and where it was
taken; the live numbers are `~/.cache/moybyte/timings.csv` (`tools/timings.py`),
the perf records in `~/.cache/moybyte-perf/` and `docs/perf/ledger.md`.

### A1. Suite and stage times

From `tools/timings.py --tool pass`: the median of the last ten passing
runs of each lane (fewer where marked), read 2026-11-27 17:20.

| board | suite | perf stage | flash | boot |
|---|---|---|---|---|
| tdeck | 16m42s | 2m24s | 47s | 8s |
| guition_s3 | 15m36s | 2m28s | 1m18s | 6s |
| cores3 | 55s (n=5) | 2m19s (n=5) | 45s | 6s |
| p4 | 22m10s | 2m54s | 57s | 10s |
| guition_p4 | 19m03s | 2m51s | 46s | 10s |
| elecrow_p4 | 28m23s (n=5) | 3m39s (n=3) | 1m20s | 10s |
| xiao_zero | 21m15s (n=9) | (in its suite) | 2m59s | 0s |
| c3_zero | 1h05m (n=4; last 1h33m) | (in its suite) | 38s | 0s |

Whole passes (`timings.csv`, lane `pass/pass`):

- **2026-11-25 12:00** (`9dc2b57f4`): six boards (the T-Deck, the three
  P4s and both Zeros), 48 min wall. The C3's suite took 47 min of it.
- **2026-11-26 01:44** (`656f37fd5`): every image built, the C3's suite
  alone, 96 min. The suite took 95 min.
- **2026-11-27 04:20** (`648ac49f8`): the C3 alone, 93 min.

### A2. Suite minutes by kind

From the junit files of the 2026-11-27 16:56 pass (`land`, `cb4fdba2f`),
`/tmp/board-pass/land-20261127-165630/`.

| kind | tdeck | guition_p4 |
|---|---|---|
| compiled tier (wasm, elf, wasi, fixtures, traps, front runs) | 8.3 | 10.1 |
| shell and UI flows | 2.0 | 1.8 |
| VM soft resets and stops | 2.0 | 1.5 |
| perf floors (Jet, hello, blit) | 1.6 | 1.8 |
| C-build conformance against the host | 1.3 | 1.8 |
| network (pkg, clock, Wi-Fi, BLE) | 1.1 | 0.8 |
| other | 0.6 | 1.1 |
| **total** | **16.9** | **18.9** |

### A3. The slowest tests (seconds)

**The consoles.** The 2026-11-27 16:56 pass. The CoreS3's whole suite
summed to 0.7 min (47 cases), its longest 8.8 s (the idle blank).

| tdeck | s | guition_p4 | s |
|---|---|---|---|
| twenty_soft_resets_leave_psram_flat | 98.9 | twenty_soft_resets_leave_psram_flat | 89.4 |
| the_scheduler_stops_a_runaway_service (failed) | 33.0 | elf_modules_run_isolated_in_u_mode | 60.2 |
| pkg_installs_a_cart_from_the_carts_repo | 32.8 | shift_last_and_copy_last_into_match_the_reference | 53.3 |
| custom_themes_derive_as_on_the_host | 29.4 | jet_showcase_…_half_width | 32.8 |
| jet_showcase_…_full_width | 29.3 | jet_showcase_…_full_width | 31.5 |
| jet_showcase_…_half_width | 29.2 | an_unsigned_cart_runs_natively_only_with_native_granted | 28.5 |
| the_picker_kernel_matches_sspr | 27.7 | a_drag_touches_no_storage_and_rebuilds_no_cache | 27.0 |
| a_doom_sized_file_is_skipped_when_current… | 24.3 | elf_commands_run_in_the_shell | 24.5 |
| an_unsigned_cart_runs_natively_only_with_native_granted | 23.4 | the_hello_wasm_cart_holds_its_floor | 24.4 |
| a_blit565_frame_goes_to_the_glass… | 22.6 | a_compiled_run_shows_its_frames_in_front | 24.1 |
| a_compiled_blit565_run_shows_its_frames_in_front | 21.9 | a_compiled_carts_written_files_outlive_its_session | 24.0 |
| the_pause_menu_dims_the_game_and_holds_the_heap | 21.5 | a_lua_cart_after_a_wasm_run_keeps_its_sram | 23.4 |
| the_hello_wasm_cart_holds_its_floor | 21.4 | the_picker_kernel_matches_sspr | 23.0 |
| a_compiled_cart_too_big_for_the_board_opens_the_notice | 19.3 | a_full_frame_blit_cart_holds_its_floor | 22.1 |
| a_compiled_app_reaches_its_roles_through_imports | 19.0 | the_showcases_frames_go_to_the_glass_from_the_cart | 21.7 |
| a_compiled_cart_for_a_newer_console_opens_the_notice | 18.2 | the_wm_meters_answer_for_the_frame_they_measured | 20.5 |
| vm_stops_leave_psram_flat_and_the_routes_read_back (failed) | 16.7 | a_frame_that_never_ends_is_ended[wasm] | 20.3 |
| a_full_frame_blit_cart_holds_its_floor | 16.7 | a_compiled_cart_too_big_for_the_board_opens_the_notice | 19.3 |
| a_frame_that_never_ends_is_ended[lua] | 15.5 | a_compiled_cart_out_of_native_stack_traps… | 18.8 |
| elf_commands_run_in_the_shell | 15.5 | a_compiled_cart_for_a_newer_console_opens_the_notice | 18.7 |

**The C3 Zero.** The 2026-11-27 02:46 pass (`land`, `648ac49f8`), 31
passed and 44 skipped in 93 min:

| test | s |
|---|---|
| zy_a_session_soak_keeps_the_board_s_ram | 891 |
| get_carts_installs_and_reinstalls_on_the_board | 520 |
| a_cart_uploaded_from_the_page_reads_back_byte_exact | 409 |
| the_fast_console_runs_through_the_secure_door | 330 |
| a_game_s_pmem_saves_are_back_after_a_reboot | 299 |
| a_second_browser_signing_in_displaces_the_first | 299 |
| the_page_reconnects_after_the_board_s_wifi_drops | 290 |
| the_page_reconnects_after_the_board_reboots | 288 |
| an_imported_cart_and_a_setting_survive_a_reset | 282 |
| the_page_manages_the_boards_wifi | 272 |
| chrome_boots_the_console | 252 |
| a_full_store_refuses_a_cart_says_so_and_corrupts_nothing | 189 |
| the_update_screen_shows_what_the_channel_offers… | 174 |
| a_closed_terminal_lets_ssh_in_while_the_page_stays | 156 |
| the_page_s_terminal_runs_the_board_s_shell | 152 |
| the_page_signs_in_and_asks_on_its_live_socket_alone | 151 |
| the_live_socket_answers_without_power_save | 149 |
| the_console_signs_in_and_syncs_a_cart | 138 |
| the_page_has_the_devices_its_board_relays | 127 |
| a_second_ssh_session_ends_the_first | 46 |

The XIAO's page scenarios cost the same order: `chrome_boots_the_console`
took 290 s and `the_page_has_the_devices_its_board_relays` 130 s
(2026-11-26 13:00, `livesvc`).

### A4. Noise, from the perf history

Read from `~/.cache/moybyte-perf/*.jsonl`, `after-suite` records,
2026-11-15..27, the last 15 a metric.

- **runMAD%** is the median absolute deviation between runs, relative to
  the median.
- **withinMAD%** is the median, over runs, of the same statistic across a
  run's own samples.

| board | metric | runs | runMAD% | withinMAD% |
|---|---|---|---|---|
| tdeck | Star Catcher fps | 15 | 0.2 | 0.0 |
| tdeck | Brick Siege fps | 15 | 0.7 | 0.7 |
| tdeck | Letter Blitz frame ms | 15 | 1.6 | 0.5 |
| tdeck | Jet Teapot uncapped fps | 15 | 0.3 | 0.9 |
| tdeck | Jet Teapot uncapped frame ms | 15 | 0.1 | 7.9 |
| tdeck | desk idle loop ms | 15 | 8.7 | 1.0 |
| tdeck | heap sram free | 15 | 0.0 | – |
| guition_s3 | Brick Siege fps | 15 | 0.7 | 0.5 |
| guition_s3 | Sky Run fps | 12 | 2.1 | 0.4 |
| guition_s3 | heap gc live | 15 | 11.5 | – |
| p4 | Star Catcher frame ms | 15 | 7.2 | 1.2 |
| p4 | Jet Teapot uncapped frame ms | 15 | 0.3 | 6.7 |
| p4 | window drag frame ms | 15 | 0.2 | 0.2 |
| guition_p4 | Brick Siege fps | 15 | 1.8 | 0.5 |
| guition_p4 | desk idle loop ms | 15 | 10.5 | 2.4 |
| elecrow_p4 | Jet Teapot uncapped fps | 5 | 0.3 | 7.7 |
| cores3 | heap sram largest | 8 | 37.0 | – |
| cores3 | Brick Siege fps | 8 | 0.2 | 0.1 |
| c3_zero | zero live rtt p90 | 7 | 34.1 | 26.0 |
| c3_zero | zero page root | 10 | 15.3 | 8.9 |
| xiao_zero | zero internal free idle | 5 | 0.4 | – |

More from the same history:

- **The desk idle.** Drawn fps, gc collections and longest pause read 0 in
  every record on every console.
- **The perf stage's phases** (the 2026-11-27 T-Deck record): about 18 s a
  roster cart, 36 s for Jet Teapot, 13 s for the desk idle, 142 s in all.

### A5. How often a band would have failed

Every `after-suite` metric reading from its sixth record on, against the
median of the ten before it, with the band of section 5 (unit floor, 4×
runMAD). This is the same history as A4.

| metrics | readings | past the band |
|---|---|---|
| fps and frame ms | 1,792 | 23 |
| heap | 641 | 39 |

Of the fps and frame-ms flags:

- Most are the 2026-11-22 steps that persisted. The Guition P4's window
  drag fps moved −37% and its frame ms +47%, and the Guition S3's PSRAM
  and gc-held moved in steps.
- The one-off readings just past the floor were Brick Siege fps −5.9% (the
  Guition P4), Letter Blitz fps −5.9% and Sky Run fps −6.3% (the Guition
  S3).

The heap flags are mostly gc live and gc held moving in whole-area steps.

### A6. Fresh against after-suite, same commit

`perf-baseline` records against the pass's records at the same image.
Relative change from fresh to after the suite:

| board, commit | sram free | sram largest | psram free | gc held | largest fps/ms change |
|---|---|---|---|---|---|
| tdeck `151c7c45` | −20.8% | −63.1% | −6.3% | 0.0% | +2.2% (Brick Siege frame) |
| tdeck `b909d0d9` | −20.3% | −63.1% | −14.4% | +50.0% | +6.2% (Letter Blitz frame) |
| tdeck `560f81f7` | −20.7% | −63.8% | −16.9% | +50.0% | −3.3% (Brick Siege fps) |
| tdeck `88eb2136` | −11.4% | −9.4% | −8.2% | 0.0% | +10.8% (Letter Blitz frame) |
| guition_s3 `667ef4d5` | −16.6% | −41.7% | −21.8% | +50.0% | +3.8% (Letter Blitz frame) |
| guition_s3 `b909d0d9` | −16.6% | −41.7% | −21.6% | +50.0% | +4.8% (Brick Siege fps) |
| p4 `667ef4d5` | −30.3% | −52.3% | −2.9% | 0.0% | +3.7% (Brick Siege frame) |
| p4 `b909d0d9` | −30.3% | −50.0% | −2.9% | 0.0% | −8.5% (window drag frame, better) |
| guition_p4 `667ef4d5` | −37.6% | −52.0% | −5.2% | 0.0% | −9.1% (window drag frame, better) |
| guition_p4 `b909d0d9` | −37.7% | −52.0% | −5.2% | 0.0% | +3.8% (Brick Siege Lua frame) |

### A7. The host suite

CI's run of dev on 2026-11-27 15:56 (`ci.yml`, run 46029259487):

- **Shards.** Four shards × Python 3.10 and 3.11. The 3.11 shards ran 694,
  638, 836 and 524 s serially, 14,421 tests passed between them, and each
  job took 11–19 min.
- **Preflight.** Its xdist lane, "suite (redraw excluded)", has a median of
  7m09s (`tools/timings.py --tool preflight`).

The slowest host tests in CI's 3.11 shards:

| test | s |
|---|---|
| test_frame_alloc.py::test_the_compiled_cart_is_the_run_being_measured (setup) | 160.9 |
| test_moy_ssh.py::test_a_large_exec_s_output_arrives_whole_to_a_fast_and_a_slow_reader | 66.6 |
| test_board_ports.py::test_a_rejected_chunk_names_the_chunk | 60.0 |
| test_moy_ssh.py::test_an_exec_that_leaves_its_stdin_unread_still_sends_its_output_whole | 51.7 |
| test_zero_heap.py::test_a_session_leaves_the_heap_as_the_start_left_it | 34.8 |
| test_uitree_aot.py::test_staging_compiles_the_staged_pages_and_names_a_stale_one | 26.7 |
| test_uitree_c_memory.py (setup) | 21.3 |
| test_uitree_c_micropython.py (setup) | 20.4 |

### A8. A Zero page scenario, split

The XIAO, 2026-11-27 20:40, `browsershot.mjs`'s `TIME` lines (each phase
and step) and the suite's reset lines:

| step | s |
|---|---|
| Chrome's start, to its debug port | 0.1 |
| the page's load to the pairing card (the pack from this machine's mirror: fetch 0.07, hash 0.07) | 0.7 |
| the boot wait at the pairing card, to its ceiling | 120 |
| the password typed, to the console live (the board's pairing) | 5.2–6.0 |
| a reload, signed in by its key, to the console live | 4.4 |
| a reset through esptool, the boot, the Wi-Fi join, to serving | 5.4–7.5 (the C3: 2–5) |
| `Zero.look()`, with the suite's page left first | 1.5 |

A page the suite's paired browser loads goes live in 5–10 s on the XIAO
and 3–4 s on the C3 (Get Carts' page, 25 s on the XIAO; a full store's,
75 s).

### A9. The Zero suite's tests, before and after the fast suite

Every test of the Zero suite at `land32` (then test_zero_on_glass.py,
gone since P2 into `tests/glass/test_web.py`) (`6d845ee2b`) and
where its checks are now. "Same" keeps its name and its checks.

| test | now |
|---|---|
| improv_over_the_cable_joins_a_board_with_no_network | same |
| sync_names_the_pack_the_image_names | same |
| the_root_and_what_a_page_load_costs_the_board | same |
| chrome_boots_the_console | same, a browser of its own per address |
| the_console_signs_in_and_syncs_a_cart | same, on the suite's browser |
| a_claim_sets_the_password_and_ssh_answers_at_once | same, a browser of its own |
| the_live_socket_answers_without_power_save | same; the RAM with the socket open read with `look` |
| the_page_signs_in_and_asks_on_its_live_socket_alone | same, a browser of its own (the pairing in the low-water) |
| a_pin_write_reaches_the_pin_and_comes_back | same |
| moy_mesh_s_window_on_the_page_reaches_its_service_on_the_board | same, a browser of its own, closed before the after-page checks |
| moy_mesh_on_the_page_and_on_a_tdeck_talk_over_lora | same |
| the_page_s_terminal_runs_the_board_s_shell | same; the RAM read with `look` |
| a_closed_terminal_lets_ssh_in_while_the_page_stays | same; the live socket read after SSH ran |
| the_fast_console_runs_through_the_secure_door | same, a browser of its own; the grace counted from its close |
| the_page_manages_the_boards_wifi | same; a withheld Forget skips before the moves, not after them |
| edit_and_vi_save_what_was_typed_over_ssh | same; the RAM after read with `look` |
| a_pipe_carries_a_stream_past_its_memory_whole | same; the RAM after read with `look` |
| find_du_and_rm_walk_a_deep_folder | same |
| cat_of_a_64_kb_file_arrives_whole | same; the RAM after read with `look` |
| a_second_ssh_session_ends_the_first | same |
| a_cart_uploaded_from_the_page_reads_back_byte_exact | same; the read-back and the shelf after the removal in browsers of their own |
| a_game_s_pmem_saves_are_back_after_a_reboot | same; the second run in a browser of its own |
| a_full_store_refuses_a_cart_says_so_and_corrupts_nothing | same; waits for the page to say so |
| the_update_screen_shows_what_the_channel_offers_without_installing | same; waits for the board's verdict line |
| an_imported_cart_and_a_setting_survive_a_reset | same; the shelf after the reset in a browser of its own |
| the_page_reconnects_after_the_board_reboots | same; waits for the socket to open again |
| the_page_reconnects_after_the_board_s_wifi_drops | same; waits for the socket to open again |
| a_second_browser_signing_in_displaces_the_first | same; the two pages driven in turn |
| the_board_answers_at_its_mdns_name | same |
| the_board_s_clock_is_set_from_the_network | same |
| get_carts_installs_and_reinstalls_on_the_board | same; waits for the board's install line |
| the_page_has_the_devices_its_board_relays | same |
| moy_mesh_holds_the_board_s_radio_from_the_page | same, a browser of its own; the radio's release read with the board not reset; the board's copy asks no `autostart`, so the page runs the app's service (the release's asks it, and the board then runs it) |
| the_page_plays_a_match_against_a_console | same |
| the_console_s_atan2_is_the_wasm_s | same |
| zy_a_session_soak_keeps_the_board_s_ram | by hand (`MOYBYTE_ZERO_SOAK_S`); its checks over the whole suite in **zy_the_suite_keeps_the_board_s_ram** (owner, #351) |
| works_offline_installs_the_console_and_remove_takes_it_back | same; the boot from the board in a browser of its own; on a store with no room for the add-on, the press is refused with no choice kept, and the rest skips naming both sizes |
| zz_the_board_is_given_back | same |
