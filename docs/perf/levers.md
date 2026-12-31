# Performance levers

What has been decided about making a cart's frame cheaper: the model a frame is
reasoned in, the levers that shipped, the ones that were measured and reverted,
and the ones still open. Decisions only. The numbers are elsewhere:

- `docs/perf/ledger.md` — each board's per-cart fps and frame ms and its desk,
  generated from the perf records of one protocol, which it names
  (`tools/perf_ledger.py`).
- Issue comments — the story behind a number: a bisect, an A/B, a deep dive.
  #66 for the carts (its moved body sections are indexed in its body), #58 for
  the P4 desk, #158 for the compiled tier, #67 for the Lua tier, #352 for the
  window manager (its frame split per part, `tools/wm_split.py`, and every
  control's tap timed on glass, `tools/tap_monkey.py`).
- `docs/perf_native_gap_v1.md` (#77) — why the boards trail native emulators,
  the per-board frame split, the PPA verdict and the cross-board lever roadmap.

How to measure, and which meter answers which question, is the `perf` skill.

## The frame budget model

A drawn frame is the cart's `_update` (logic), its draw calls (render), the
shell around it (chrome: the bar, the composite, the window stack; and the
loop's own stages: inputs, the dev channel, present) and the flush. The `LOOP`
and `PERF` lines split it by stage, `HITCH` names the stage of a frame over
80 ms, and `ws.stage_meters` splits the loop on a board's dev channel.

- **The panel transfer is hidden.** The S3 boards' flush is double-buffered
  through two internal-SRAM bounce slots and kicked asynchronously, so the SPI
  transfer overlaps the next frame's render and the flush costs its kick,
  unless the render is shorter than the transfer. The P4s scan PSRAM
  continuously and pay a composite instead (`docs/perf_native_gap_v1.md` §2).
- **The pump-gap chain is CLOSED (2026-07-08).** A third bounce slot fed the
  panel perfectly and moved no frame rate: the residual SPI idle always
  overlapped VM work. There is no headroom left in the feed path.
- **Two regimes.** A logic-bound cart (Sakura, moss moss) pays the
  interpreter; its levers are fewer opcodes, the Lua tier and the compiled
  tier, never the shell. A render-bound cart (Brick Siege) pays pixel fill in
  the C kernels; its lever is drawing less (`background()`, layers).
- **Every slice of a frame is accounted for before a lever is chosen.** On
  2026-09-11 a stale `wmw` field and an unsettled `chrome` EMA (`c95bf89`) made
  moss moss on the Guition P4 look chrome-bound when it is logic-bound.
- **Price a shell body in its stage meter, not in a bench (2026-09-11).** An
  isolated timing understates in-frame cost several times over, because the
  composite DMA runs through the input poll by design and a tight-loop probe
  measures an uncontended bus.
- **A loop that spins pays the shell per spin**, not per drawn frame: CPU, not
  fps, on a cart with headroom.
- **The collector's cost is per COLLECTION** (a whole-heap mark and sweep that
  stops the frame and a compiled cart's sound with it), so the lever is how
  often one comes: the console's own garbage rate. A play frame allocates
  nothing on the Python heap (2026-09-30): the loop, inputs, dev channel,
  Player, glue and compositor hand-off allocate zero bytes a frame, and the
  periodic diag text exists only under PERF DIAG. `tests/test_frame_alloc.py`
  pins it on the desktop MicroPython built in the boards' model (32-bit,
  REPR_C, threads under one GIL). What allocates on a board and reads as free:
  set arithmetic, a `getattr` that finds a method (a bound method), a tuple
  returned to be unpacked, `str()` of a str (a copy), a function holding a
  generator or closure (its cells are made on EVERY call, early return or
  not), `select.poll()`'s list, I2C `readfrom`, `"%d" %`, and `id()` of a
  pointer above the 30-bit small int (a P4's PSRAM). On glass `gc.mem_alloc()`
  walks the whole heap, so take it over a window of seconds, never per frame.
- **Per-board verdicts do not transfer.** The `-O3` `moy_gfx` pragma is
  A/B-confirmed on the compute-bound S3 and NULL on the dispatch-bound P4;
  the cart-VM collector's schedule fixed a P4 defect and only trimmed the
  T-Deck's tail.

## Shipped levers

| lever | what it does | landed | where it lives |
|---|---|---|---|
| Native sprite batch | N `spr()` calls in a frame collapse into one C call | `e70779de4` 2026-06-27 (#43) | `spr_batch` in `device/device_canvas.py` |
| Native `spr` gate | a kid's `spr()` lands in C with no Python frame | `93b010640` 2026-07-03 (#63) | `native/moy_gfx/modmoy_gfx.c` |
| Scroll layers | a pre-rendered background and a window copy (`make_layer`/`draw_layer`) | `e11d4bb87` 2026-06-28 (#54) | `device/device_canvas.py` |
| A game's background layer by DMA on a P4 | the window copy of a layer as wide as the game rides the AXI GDMA while the cart's update runs; the Player starts it on the frames the game draws, so a held game's canvas keeps its picture | 2026-12-28 (#54) | `moy_ppa_k_layer` in `native/p4/moy_ppa/modmoy_ppa.c`, `P4SystemCanvas.layer_copy_async` |
| S3 cache geometry | 32 KB icache, 64 KB dcache, 32-byte dcache lines; the icache's lines are 32 bytes, the longest ESP-IDF offers on the S3 | `163de4946` 2026-07-03; 32-byte lines `1e06abb93` (#63) | each S3 board's `sdkconfig.board` |
| SRAM-bounce flush | the panel DMA reads only internal-SRAM bounce slots, never PSRAM: banding gone, and the GDMA layer copy safe again | `2b07f0ea3` 2026-07-03 (#66) | the T-Deck's `native/moy_lcd/modmoy_lcd.c`, the Guition S3's `native/moy_axs/modmoy_axs.c` |
| Async flush overlap | the flush refills a bounce slot while the next frame renders | 2026-07 (#40/#43); on the mainline T-Deck `e3bbd710a` 2026-08-16 | `native/moy_flush/moy_flush.c`; `async_flush=False` on the T-Deck's `BandedCompositor` (`modules/moy_runtime.py`) is the one-flag revert |
| Pump pokes | `pump_if_pending()` after a big native draw, so a heavy frame does not starve the SPI feed | `134008df7` 2026-07-04 (#66) | the S3 panel drivers |
| Kid mode diag gate | Settings → PERF DIAG off by default: no periodic line, sampler or SD write during play; DIAG SD LOG is its own gate | `134008df7` 2026-07-04, `19d65e4e9` 2026-07-08 (#68) | `runtime/shell/console_settings.py` |
| REPR_C unboxed floats | a float is not a heap object, which ended the float-boxing micro-stutter | `3cdfc3056` 2026-07-04 (#66) | every console board's `mpconfigboard.h` / build patch |
| `background()` | a declared backdrop the engine repaints before `_draw`: the no-`cls` idiom as a verb | `d0219623c` 2026-07-07 (#63) | `runtime/run/cart_api.py`; the habits in `docs/moy_cart_api.md` "Make it fast" |
| A colour backdrop's clear by DMA (S3) | `background(colour)` is begun before the update and landed before the draw: the GDMA writes one internal row over the canvas while the cart's `_update` runs, where a CPU fill reads every cache line in before it writes it. Holding the clear back and dropping it where the first draw covers the picture was the simpler idea, and helps only a cart whose first draw is an opaque full-screen map. A cart's own `cls` stays the CPU's: its next draw follows at once, and a Lua or compiled run holds the bare pixels | 2026-12-27 (#77) | `native/moy_gfx/moy_gfx_dma.h`; the door every draw waits at is `native/moy_glass/moy_canvas.h`'s |
| A lent game canvas (S3 fold) | a run with a colour backdrop hands the fold its canvas itself, with no snapshot, and draws the next frame in the scratch, whose clear the DMA starts at the handover and not at the next frame's start | 2026-12-27 (#77) | `device/device_canvas.py` (`blit_game`, `turn`); `native/moy_flush/moy_fold.h`, A LENT CANVAS |
| Pictures drawn, not baked | a cart's `spr(img, ...)` and `sspr(img, ...)` (and a compiled cart's `image_spr`/`image_sspr`) are libmoy's `moy_bitmap_sspr` over the picture's indices on every call, under the palettes of that moment: no per-tint or per-scale RGB565 copy, no first-draw bake, a whole-number scale resolved once per source pixel; it replaced the pal-state variant cache (`dbe6e053c`, #63/#72) | 2026-12-08 | `DeviceCanvas.image` in `device/device_canvas.py`; `moy_bitmap_sspr` in `native/moy_gfx/libmoy/moy_sprite.c` |
| Layer pool | layer buffers are pooled per owner and reclaimed when the cart exits | `e56323dac` 2026-07-07 (#63) | `device/device_canvas.py` |
| Auto-native carts | the loader compiles every cart def with `@micropython.native`, with a probe, a fallback and the crash-line remap; native code checks a local is bound where the compiler cannot prove it (a compare and a branch) and names its lines from a PC-to-line table in its prelude, read only when an exception unwinds it, so its code stays the size of stock (`tools/patch_native_lines.py`) | `f9dac8379` 2026-07-07 (#67) | `runtime/run/player.py` |
| Live-set diet | carts slim to metadata and icon, rehydrate on open, re-slim on switch | `2fa69f801` 2026-07-08 (#66) | `runtime/shell/cart_manager.py` |
| External memory at 120 MHz | flash and PSRAM at 120 MHz on the S3 boards, with the temperature retune | `21158ebd6` 2026-07-09 (#66, #169) | each S3 board's `sdkconfig.board` |
| `-O3` raster kernels | `moy_gfx`'s kernels built at `-O3` (S3: a win; P4: null, kept) | `0580fad56` 2026-07-10 (#77) | `native/moy_gfx/libmoy_kernels.c` |
| P4 L2 cache 256 KB | the P4's L2 cache doubled; this is what closed render-overlap on the P4 | `166542578` 2026-07-27 (#159) | `native/moy_kernel/moy_l2.c` |
| A game's clear on the PPA (P4) | a Python cart's `cls` and its rects of 16,384 pixels or more fill the game's canvas by the PPA, as the glass's own canvas does: the CPU's fill leaves the whole picture in the cache, in place of what the frame reads, for the composite to write back. A paced Lua or compiled cart draws in C, and is as it was (the A/B is on #66) | 2026-12-31 (#66) | `P4SystemCanvas.lend_fill`, `DeviceCanvas.fill_by` |
| Flush-bounce scale fold | a small-canvas game is upscaled inside the bounce bands instead of composited | `1a5f1133f` 2026-08-11 (#190) | `native/moy_flush/moy_fold.c` |
| Map-lookup cache | the index re-aimed for REPR_C, 512 slots on the S3 boards and 1024 on the P4s; neither half moves a frame alone, and in a game 1024 buys nothing over 512, where the shell's scroll gains 0.15 ms on a P4 | `9462e52d3` 2026-09-21, 2026-12-31 (#77) | each board's `mpconfigboard.h`; `docs/perf_native_gap_v1.md` §6 |
| `gc_alloc` run hints | a free-run hint per size class (2–32 blocks), so a multi-block allocation stops re-walking every hole; allocations over 32 blocks still walk, by design | `f4180be09` 2026-09-23 (#66, #77) | `tools/patch_gc_run_hints.py` |
| The walk over used blocks | a call whose frame is on the heap frees it low every frame, and each allocation after it walked from there over everything handed out since the last collection, so a Python cart's frame grew until the next one; each heap area remembers the longest stretch a walk found nothing free in and the next walk steps over it, and the block found is the same (the A/B is on #414) | 2026-12-25 (#414) | `tools/patch_gc_skip_used.py` |
| Map growth at three quarters full | a hash map above twelve slots grows while a quarter of it is empty, so a lookup that misses (a method on an instance, a builtin in a module) stops within a few probes; every console board and the browser console, the Zeros decline it for its heap | 2026-11-18 (#77) | `tools/patch_map_load.py`; `docs/perf_native_gap_v1.md` §6 |
| The qstr pools by hash | every str the interpreter makes asks whether its text is interned; the ROM pools (some 19,000 frozen strings on a console) are written in the order of the hashes they carry and searched by them, a few cache lines of one array, where stock bisected the strings in flash with `strncmp`; no RAM, the same on every board, the browser console and the host's build (the A/B, press to picture, is on #77) | 2026-12-25 (#77) | `tools/patch_qstr_hash_order.py` |
| A name's hash in internal RAM (P4) | a lookup the position cache does not answer hashes its key, as every method call does, and a name's hash lies in flash among some 19,000; the last 1,024 read are kept in 3 KB of internal SRAM. A page's scroll on the Elecrow lost 0.6 ms of 17. The S3 boards decline it for its SRAM, unmeasured | 2026-12-31 (#77) | `tools/patch_qstr_hash_near.py`, `MOY_QSTR_HASHES` in the P4s' `mpconfigboard.h` |
| The VM's thread state read in place | each call's globals swap, global load, stack check, nlr and allocation reads the running thread's state; it is a `__thread` variable read with no call, where the port asked FreeRTOS for a TLS slot with interrupts masked; every console, the Zeros decline it (the P4s' A/B is on #66, the S3's on #77) | P4s 2026-10-27; S3s and in place 2026-12-25 | `tools/patch_thread_state_tls.py` |
| Going home from an app asks no name twice | the frame that goes home lets the closed app's modules go, and looked at every name of every module (thousands) in bytecode for one that still holds them; `in` over a module's values walks them in C (the A/B is on #77) | 2026-12-25 (#77) | `_held` in `runtime/shell/console_spine.py` |
| Split-heap growth step cap | one growth of the Python heap adds at most `MOYBYTE_GC_GROW_MAX`, so a small request no longer adds an area the size of the heap; the value is each board's, because every area lengthens every collection (a candidate pointer walks the area list): 512 KB on the S3s, 2 MB on the 1024x600 P4s, 1 MB on the Guition P4 | S3s 2026-11-04; P4s 2026-12-04 (#363) | `tools/patch_gc_grow_step.py`; each board's `mpconfigboard.h` |
| The mark's heap bounds | a collection takes the lowest and highest address of the split heap's areas once, and the mark rejects a word outside that span with one compare before it walks the area list, so a NULL or a buffer's bytes no longer walk every area; the mark-stack overflow rescan runs the same check; every ESP32 board | 2026-12-04 (#363) | `tools/patch_gc_ptr_bounds.py` |
| The gc mark stack in PSRAM | the mark pushes every child of an object at once, so a collection's depth is the sum of the widths along a path from a root, and a push past the stack ends the collection in a whole-heap rescan, which on MicroPython's 64 entries was most of every collection; on every board with PSRAM the stack is one PSRAM block made at the first `gc_init`, 4096 entries deep (four times the deepest mark measured, Notes on a grown S3 heap), so its depth costs no internal SRAM, which had capped it per board (a deeper internal stack split the Guition P4's largest internal block and cost the CoreS3 its Bluetooth restart); the mark touches only the stack's top and walks a heap that is PSRAM itself, so a collection costs at most a few percent more than one with the stack in internal SRAM, the quad-PSRAM CoreS3 the most (an A/B on one heap per console, on #363), and the depth ends the rescan Notes paid on a grown heap; the C3 Zero, without PSRAM, keeps it in the MP state at 256, which holds its serving heap | 2026-12-04 (#363) | `tools/patch_gc_stack_psram.py`; the C3 Zero's `mpconfigboard.h`; `tests/test_board_routing.py` |
| The collection a press waited for, made on a still screen | a launch and a run's end each made one collection between the press and the picture; the console now makes them once the screen has stood still for some 0.2 s, where a run's end owes one or the heap has given out more than HEAP_STALE since the last, and a launch or a run's start makes only the one still due, so no run starts around the last one's world; what the heap gave out is a count the allocator keeps (`gc.since`), and never a step under a playing game, while an open app does not hold it off (`Procs.ticking`; the A/B is on #77) | 2026-12-25 (#77) | `Workstation.heap_tidy` in `runtime/shell/console.py`; `tools/patch_gc_meters.py` |
| A cart app's page compiled into the image | a cart app on the UI tree (Notes, Calc) built its page from Python at each open; the staging step compiles the page of each one the image seeds, as it does the shell's, filed under its source's length and CRC-32, so an edited copy builds its own; the cart carries nothing (the A/B is on #77) | 2026-12-25 (#77) | `compile_carts` in `tools/uitree_compile.py`; `CartTree._compiled` in `runtime/run/player_tree.py` |
| A page's inflated blob and a Handbook picture off the gc heap | each is one request of tens of KB, and the heap has that much free but no run that long, so it collected and grew between the press and the picture; both are `moy_mem.buf` blocks (the A/B is on #77) | 2026-12-25 (#77) | `uitree_aot.unpack`; `Book.picture` in `runtime/apps/handbook_book.py`; `tests/test_big_alloc.py` |
| A desk at rest round an app behind another | the desk painted every frame while its running set held anything, an app with nothing to draw too, so it never rested and never reached the idle branch's work; only a window with a frame to show keeps it painting | 2026-12-25 (#77) | `Procs.shows` in `runtime/shell/procs.py` |
| Cart-VM collector on the generational schedule | Lua's incremental collector paced itself into one frame; the generational one does not | `4be6cd4de` 2026-09-20 (#107) | `native/moycore/moycore_lua.c` |
| The pointer as the compositor's plane | on the DSI compositors (the three P4s) the kernel stamps the pointer into the buffer it shows and the loop moves it between shows, so a mouse move repaints nothing and a visible cursor no longer holds the windowed WM off its still path; measured per screen and event with `tools/wm_split.py` | 2026-12-02 (#352) | `native/moy_glass/moy_cursor.h`; `docs/surface_model_v1.md` §14.1 |
| The drag's show before its restore | on the DSI compositor's three buffers a drag frame's show waits for its window stamp and takes effect at the panel's next refresh, which the next frame waits out before it draws into the buffer the show leaves; the WM asks for the landed show before the drag's restore as well as after it, since the stamp has landed by then, so fewer frames wait a refresh; with the show after the restore alone the Elecrow P4's drag sat where a frame and the show's delay together make two refreshes, and a small move in a frame's work switched it between three frames in four refreshes and two in three (the per-frame record is on #58) | `fdbff44b9` 2026-12-22 (#58) | `runtime/wm/wm_desk.py`; `native/moy_glass/moy_present.h` |
| The front's frame copied first on the DSI compositor | on the DSI compositor where it keeps three buffers (the Waveshare P4) a compiled or native game's direct-colour frame is copied into the run's scratch by the worker's GDMA and the PPA scales the copy, so the game is let go once the copy lands and works on its next frame while the scale runs; the show of that frame is a late game show, ended once the game's next frame message is posted, never at the pre-frame hook; a frame the worker does not take is scaled from the cart's memory and fenced whole, as before; the split of an update before and after is on #467 | 2026-12-22 (#467) | `moy_ppa_k_copy_scale` in `native/p4/moy_ppa/modmoy_ppa.c`, `front_dsi_frame` in `native/moy_glass/modmoy_glass.c`, `moy_dsi_show_game` in `native/moy_glass/moy_present_dsi.c`, `frame_show` in `native/moy_play/moy_play.h` |
| A native module's frame at its own size | a module whose picture is another size than its screen (the Retro cart's GBA, 240x160) names the size with the OS row `moy_present_size` and presents frames of it; where the board's front has the op (the DSI compositor keeping three buffers, and the rotated one, which scales a snapshot of the frame as it turns it) the PPA scales the frame's own pixels into its rectangle, each way by the largest sixteenth that fits (one with more pixels than the screen too, whose copy's room the front asks the console for as the first comes, `front_want`), so the module's CPU scale to the screen is gone and the copy is the picture's size; the box around the picture is painted black once per buffer (a rotated board's paint buffers); every other reader, and a board with no such op, has the slot's nearest scale of it; the split of an update before and after is on #467 | 2026-12-22 (#467) | `moy_screen_slot_sized` in `native/moy_kernel/moy_screen_slot.c`, `front_dsi_frame_sized` and `front_rot_frame_sized` in `native/moy_glass/modmoy_glass.c`, `frame_sized` in `native/moy_play/moy_play.h`, `moy_cart_blit565_sized` in `sdk/src/moycart.c` |
| A held picture on the S3s | a game that draws in turn into pictures of its own and leaves the one shown alone until its next present returns says so (the OS row `moy_present_hold`, the SDK's `moy_cart_blit_hold`), and the front's bands read it where it lies, with no snapshot of it; a notice, the pause menu, the game's end and a fold the front does not take copy it as before, and the kernel keeps a game's memory until the panel is done with it, for a bounded time (the A/B is on #467) | 2026-12-27 (#467) | THE HOLD in `native/moy_kernel/moy_screen_slot.h`; `moy_fold_arm_held` in `native/moy_flush/moy_fold.c` |
| An emulator's own picture at the canvas's size on the S3s | the console scales a smaller picture (`moy_present_size`) on a CPU there and copies the screen once more, on the emulator's own core; Retro's Mega Drive centres its picture in one of the canvas's size and its Game Boy Advance widens each line as it is drawn, out of the cache, and both are held (the row above), so neither step is left (the A/B is on #467) | 2026-12-27 (#467) | `line_drawn` in `experiments/retro_go/port/gba.c`, A PICTURE THAT IS THE CANVAS in `experiments/retro_go/port/gen.c` |
| An emulator's update that waits for the picture being made, on the S3s | an update that shows nothing holds the console for as long as its last round took, and the picture ready a moment later is a round late; so Retro's Game Boy Advance waits in its update for the one it has begun, as its Super Nintendo and Mega Drive do, and draws its lines on core 0 alone: more pictures for a little of a late game's speed (the A/B is on #467) | 2026-12-29 (#467) | `ahead_update` in `experiments/retro_go/port/ahead.h`, `cores_stay` in `experiments/retro_go/port/cores.h` |
| A guest's own loops many turns at once | where an emulator interprets, the loops that are most of what games run are run as a piece, for as many turns as the cycles have room for, and leave the registers, flags, memory and cycles the interpreter would: the Game Boy Advance's shared sound mixer and its BIOS's copy, fill and division, and a Mega Drive's 68000 and Z80 that only wait; found by a count of what each instruction address runs over a whole library, not over one game (the figures are on #467) | 2026-12-27 (#467) | `Mix`, `Copy` and `Wait` in `experiments/retro_go/port/gba_cpu.cc`; `experiments/retro_go/port/gen_m68k.c`, `experiments/retro_go/port/gen_z80.cpp` |
| A Mega Drive's lines on an S3 | sixteen pixels at a time with the vector unit, from a video memory of the drawer's own, on the second core (the figures are on #467) | 2026-12-27 (#467) | `experiments/retro_go/port/gen_lines.c`, `experiments/retro_go/port/gen_beside.c` |
| A cartridge read ahead of its game | a Mega Drive cartridge an S3 has no room for is held in pages of 8 KB, the next ones read on a thread of their own: the wait is the card's rate, so pages of 32 KB waited several times as long (the figures are on #467) | 2026-12-27 (#467) | `experiments/retro_go/port/gen_pages.c` |
| The quiet game's copy off the engine | on the Guition P4 the game canvas's copy, which the cart's next tick waits for, is the AXI GDMA's on the bounce worker instead of the SRM engine's (which reads PSRAM at a third of its rate), and the scale is submitted from it in the same job; a cart whose tick filled most of its slot had spent the rest at that fence instead of asleep | 2026-12-04 (#354) | `copy_scale` in `native/p4/moy_ppa/modmoy_ppa.c`, `native/moy_glass/moy_present_rot.c` |
| The game window on the 320x240 panels | a folded flush whose bezels the glass already holds ships the game's rect alone on the T-Deck and the CoreS3 too (`moy_fold_window` over a straight panel, `moy_fold_band_game`), as the Guition S3's has since 2026-08: a PICO-8 import's 256x240 of the 320x240 panel, which a flush-bound frame waits out for less (the A/B is on #66) | 2026-12-13 | THE GAME WINDOW in `native/moy_lcd/modmoy_lcd.c` |
| The keyboard in the glass a fold keeps | on the Guition S3 the on-screen keyboard under a game stands in the glass the fold keeps, as the touch pad does: laid in each buffer once and again when a key changes, so a frame between ships the game's rect alone, composites nothing and copies no key | 2026-12-28 (#66) | `_pad` in `runtime/wm/wm.py`; `Osk.strip` in `runtime/shell/console_osk.py` |
| A small canvas in the kernel's front on the 320x240 S3s | a run whose canvas is its own (every PICO-8 import's 128x128) takes the kernel loop's foreground on the T-Deck and the CoreS3, folded into console mode's rect as the Guition S3 folds its game, and a declared view the console shows as a band of rows (the importer's 128x120 trim) goes with it (moy_play.h's `view` op): the console's Python frame, which had driven every such run, is gone from it (the A/B is on #66) | 2026-12-13 | `_front_binder` in `device/desktop_spine.py`; the banded fold's front in `native/moy_glass/modmoy_glass.c` |
| A PlayStation picture by the chip on a P4 | a module's 15-bit rows in PSRAM become RGB565 ones by the BitScrambler between two GDMA channels (the OS row `moy_rows_convert`), where the renderer's core did it pixel by pixel (the A/B is on #467) | 2026-12-27 (#467) | `native/moy_elf/moy_rows565.c`; `picture` in `experiments/retro_go/port/ps1.c` |
| A PlayStation jump through a register with a load beside it | the load lands in generated code where the target's first instruction leaves its register, which the target's head says; each such jump had gone through the dispatcher in C, and a game that passes arguments so did it over a thousand times a frame (the count and the A/B are on #467) | 2026-12-27 (#467) | `emit_jump_reg` and `rv32rec_lands` in `pcsx.patch` |
| The PlayStation's sound mixed by a P4's vector unit | each voice's volumes by pcsx-esp32's kernel (`spu/spu_mix.c`), which its first mix checks against the C, about a third of the C's time. It had shown nothing at 256 KB of L2 cache beside the console, where other waits covered it | 2026-12-27 (#467) | `PCSX_PIE` in `experiments/retro_go/build.py`; `pcsx.patch` |
| A P4 JIT's publish that waits for nobody | a publish into code finds it without the process table's lock; the other core is interrupted only where it has the code in a window, which a game's drawing thread never has; and the publishing core sets that one window and keeps the rest. A racing game publishes 141 times a frame (the counts and the A/B are on #467) | 2026-12-27 (#467) | `moy_u_publish` in `native/moy_elf/moy_umode.c` |
| A module's large blocks in one window | a P4 core has five slots for a module's mappings, and the PlayStation core went over some thirteen in a frame, with a trap at each one a slot was taken from; its blocks of 16 KB and more are pieces of one mapping, where the console has that in one piece | 2026-12-27 (#467) | `moy_rg_window` in `experiments/retro_go/port/moy_rg_room.c` |
| A game's own start at 60 refreshes | each refresh reads a frame of the PSRAM the game runs from; the Waveshare P4's panel is at 60 in such a start in place of its own 70 | 2026-12-27 (#467) | `moy_dsi_line_more` in `native/p4/moy_dsi/moy_dsi_panel.h` |
| A PlayStation picture given as the game switches to it | the command that shows a picture went into the renderer's queue at the next vblank, behind the next picture's drawing, so each was shown a drawing late and a skipped one left two ready together and then none; it goes in at the switch, and again at the vblank only where the picture was drawn on since. With it a picture is skipped where two are to draw and one frame is owed, never two in a row, so a game slower to draw than to run keeps its speed (the trace, the simulation and the A/B are on #467) | 2026-12-27 (#467) | `give_picture` in `pcsx.patch`; `skip_next` in `experiments/retro_go/port/ps1.c` |
| Services behind the game in front, on the S3s | a service's tasks run at idle priority while a game is in front: in the frame's wait, and for a millisecond after a frame that has none, by a clock that stands while the game's frame runs, so a service is not struck for the game's time; a lock one holds still lifts it (the A/B is on #77) | 2026-12-28 (#77) | `native/moy_kernel/moy_behind.c` |
| The keyboard over a game from its own pixels | on the T-Deck and the CoreS3 the touch keyboard's rows go to the panel from the keyboard's face, and only when they changed, where the whole canvas was sent under it (the A/B is on #77) | 2026-12-28 (#77) | THE FOOT in `native/moy_flush/moy_fold.h` |
| The audio feeder off the VM's core | the synth renders on core 0, beside the panel's feeder, so a cart's own sound no longer comes out of its frames; on the P4s first (their stereo stage), then on the T-Deck and the CoreS3, where a PICO-8 cart's music had rendered inside every frame of the cart (the A/B is on #66); the Guition S3 keeps core 1 until it is measured there | P4s `e49ad3c62` 2026-11-05; T-Deck and CoreS3 2026-12-13 | `MOY_AUDIO_CORE` in each board's `mpconfigboard.h`; `native/moy_kernel/moy_tasks.h` |
| A stream's decoder in internal SRAM | REVERTED (owner, 2026-12-10, #320): the media task's stack and decoder state are PSRAM on every board, since a station's start with them internal took a T-Deck's internal SRAM to 8 KB free; a board whose decode does not keep up is measured and decided on its own (the lever was the owner's over QIO flash and an IRAM decoder copy, 2026-11-10) | `28c6bea20` 2026-11-10 (#66) | `native/moy_media/moy_media.h` |
| A cart's machine code in PSRAM | the auto-native compile's code goes to a PSRAM block and runs through the page's I-bus alias, so a Python cart takes no internal SRAM for it; the code runs through the I-cache like flash code, a frame cost within a few percent (the A/B is on #360) | `1ad07d5a1` 2026-12-05 (#360) | `tools/patch_native_code_psram.py`, taken by each S3 board with PSRAM |
| QIO flash | the S3 boards read their flash over four data lines where DIO had two, so every instruction-cache miss (the firmware, frozen bytecode, a saved copy's native code, a compiled cart in place) refills at twice the rate; the second-stage bootloader switches the chip, so a board that took the image by OTA reads in DIO until a cable flash (the A/B is on #320) | 2026-12-09 (#320) | each S3 board's `sdkconfig.board` |
| A lean XIP module | a compiled cart's module runs in place on the chip's own f32, i32 and i64 instructions, its fixed-size memory checked against a constant and its own functions called directly, so in place costs a few percent against a relocated module (the A/B is on #320) | `a543368b2` 2026-12-11, `8d0fcfa92` 2026-12-11 (#320) | `tools/wasm_module.py`'s `XIP_RUNTIME_OPS`, the fork's wamrc (`native/moy_wasm/README.md`) |
| The frame's hot code packed and from PSRAM | the functions a frame runs in flash on an S3 (the sampled profile of the ledger's carts, under 100 KB, which the link order had spread over most of the text) and the read-only data it reads by name (the type objects and their method tables, the qstr pools and hashes, the VM's dispatch table, the theme, the fonts) are linked first in flash text and rodata (`--section-ordering-file`); on the T-Deck and the Guition S3 the few 64 KB pages they fill are copied into PSRAM at boot and their MMU entries pointed at the copy, since the octal PSRAM refills a cache line about twice as fast as the quad flash. The Python carts' frames are shorter, by about what all of the text in PSRAM gave, for a small part of its PSRAM; the Lua and paced carts do not move (the A/B is on #77). The CoreS3 packs, and serves nothing from PSRAM: its quad PSRAM is as slow as its flash | T-Deck 2026-12-18 (#77), Guition S3 2026-12-27 (#77) | `native/moy_kernel/moy_hot.c` and `moy_hot.ld`, written and checked by `tools/hot_code.py`; `MOY_HOT_PSRAM` in the two boards' `mpconfigboard.h` |
| The letters of a large text size, filled once | at text size 2 or 3 a console draws its words from the outline faces, whose fill made every letter of a page anew each frame; a letter's coverage is kept in ledger caches (`moy_mem.h`'s LETTERS, PSRAM only, at most 160 KB) and blended after, the same pixels. Baked fonts at those sizes were declined: twelve faces at size 2 alone are some 590 KB of image beside the outlines' 36 KB | 2026-12-27 | the kept glyphs in `native/moy_gfx/moy_path.c`; `tests/test_outline_faces.py` |
| The card a press moved, alone | a page whose canvas keeps it (an app on the UI tree) drew itself whole on each frame of a tap and of a slider's drag; such a frame now draws one box, the pressed stops and the split or grid cells whose nodes read a state that moved, and the page whole wherever that is in doubt (the Guition P4's figures are on #77) | `b45720a39` 2026-12-28 (#77) | `part_of` in `native/moy_uitree/moy_uitree_walk.c`; `docs/surface_model_v1.md` §14.7 |
| An app's page copied to the glass while its next frame is made | on the P4s the window's copy of a running app's canvas onto the glass is started after the frame's last write and nobody waits for it there: the run waits for its end before its next frame's first pixel, the picture is shown once it has landed, and where something lies over the page, or its pages slide, the copy is made on the spot. It is not the "PPA for 1:1 copies" of `docs/surface_model_v1.md` §8: that asked whether another engine copies faster than the CPU, and it does not. This copy is the 2D-DMA's (`esp_async_fbcpy`), no faster than before, and what is saved is the wait for it, which the app's tick and layout now fill. Two copy engines side by side gained nothing either, since the PSRAM is what both wait for. The numbers are on #58 | 2026-12-28 (#58) | `_page_onto` and `land` in `runtime/wm/wm_paint.py`, `moy_dsi_land_stamp` in `native/moy_glass/moy_present_dsi.c`, `run_begin` in `native/moy_ui/moy_ui_run.c` |
| A grid of covers that scrolls | the engine moves the region's pixels and draws only the strips that changed; three things drew the page whole all the same. A focused card cut by the region's edge took all its rows: its mark is the same whole or clipped, so the card moves with the rest, and its picture draws once for each strip that reaches it. A cover decoded on the way cancelled the frame's move: it is now one more strip, moved as the rest. A lifted finger hovered the cards that coasted by under it: a page that flings is hovered by nothing. No new way to invalidate: all three go through the strips a shift frame has. The numbers are on #58 | 2026-12-28 (#58) | `floor_build` in `native/moy_ui/moy_ui_api.c`, `moy_ui_api_shift_over` and `moy_ui_api_card_piece` in `moy_ui_api_host.c`; `tests/test_scroll_covers.py` |

What is left in `mp_map_lookup` after the map-lookup levers is the kid
idiom's miss-before-hit, a VM question: do not re-price it as a cache size
(`docs/perf_native_gap_v1.md` §6, 2026-09-23). The map growth shortens each
miss; a method cache keyed by (type, name) is what would remove it.

## Tried and reverted (do not retry without reading this)

- **64-byte dcache lines** (2026-07-03, back to 32 in `1e06abb93`): horizontal
  garbage bands (CPU and GDMA coherency granularity against the PSRAM panel
  flush) and slower interpreter heap access.
- **128-byte L2 cache lines on a P4** (A/B'd on the Waveshare 2026-11-18, the
  owner kept 64; the table is on #249): the desk, the window drag and Brick
  Siege, Star Catcher among the carts got slower, and only Jet Teapot gained
  more than a millisecond. ESP-Hosted 2.12 also fails every SDIO send at 128,
  so the radio needs 2.13 first, and the Guition P4's 1600-byte rows are not
  whole 128-byte lines, so its rotated compositor would need rework.
- **A 512 KB L2 cache on a P4** (trials on the Guition P4, 2026-12-25, figures
  on #467, and on the Waveshare P4, 2026-12-28, figures on #77): emulators,
  PICO-8 carts and the console's own games gain, and the console does not take
  it. It takes the 128-byte line (with 64-byte lines the chip does not start),
  ESP-Hosted's frame pool in whole lines (`tools/patch_hosted_rx_psram.py`),
  or the radio is refused, ESP-IDF's internal pool off, ESP-Hosted's task
  stacks in PSRAM and system code run from flash. More stacks and Bluetooth's
  host in PSRAM did not close the gap. What it leaves internal DMA memory is
  under every board's floor (THE SRAM BUDGET, `native/moy_play/moy_play.h`)
  once a game has sound: the rotated desk loses its bounce bands and the
  microphone does not start. The image is linked for 512 KB and a
  console's start sets 256 (`native/moy_kernel/moy_l2.c`). A game that asks
  for a start of its own runs on all 512 with no console beside it
  (`native/moy_kernel/README.md`, "A game's start").
- **A P4's cache prefetch over an emulator's memory** (the data cache's and the
  L2 cache's autoload over the game's RAM, its video memory and the generated
  code; A/B'd with the Retro cart's PlayStation module on the Waveshare P4,
  2026-12-27, the figures are on #467): the data cache's changed nothing at
  512 KB of L2 cache and cost a little at 256 KB, the L2 cache's cost more.
- **The PlayStation's polygons drawn by a P4's vector unit** (pcsx-esp32's
  spans in the encodings of a P4 before v3, every picture the same as the C's
  in a simulator; two commercial games on the Waveshare P4 in a start of their
  own, 2026-12-27, frames 4,201 to 6,000, one run each, the figures are on
  #467): at most 0.3 pictures a second more, and a platformer's emulation
  slightly slower. The rows in assembly are as good.
- **The PlayStation's renderer drawing on while the chip converts a picture**
  (a thread of the module's waits for `moy_rows_convert`, and the commands
  behind the picture that touch none of it are drawn meanwhile; the same games
  and frames, two runs each): a platformer 48.3 without and 49.4 with, a racer
  41.2 and 41.3, and no more pictures shown (15.1 and 14.9, 18.8 and 18.7).
  That is not worth a thread and a patch to the core's queue.
- **The GDMA async layer copy against a flush that reads PSRAM** (disabled
  `1e06abb93`, re-enabled under the SRAM-bounce flush `2b07f0ea3`, both
  2026-07-03): it starves the panel's own PSRAM read. It is safe only while the
  panel reads internal SRAM; `layer_copy_async`, a `DeviceCanvas` argument (`device/device_canvas.py`) the S3 boards' `moy_runtime.py` pass.
- **Fold-2, the automatic `map()` cache** (`2fdf2a32b`, turned off on the first
  flash `45d5ce65c`, 2026-07-07): caching `map()` into a keyed layer LOST on the
  device, because the keyed full-region composite reads every pixel where the
  direct raster skips transparent tiles; x86 hid it, PSRAM exposed it. The
  machinery was deleted with the glass tables' move to C (`702135c03`,
  2026-10-07). The explicit layer idiom (#54) is the cache that works, and
  Brick Siege's field stays one native `map()` call for the same reason.
- **A third bounce slot** (`8d3ed3bf2`, reverted `83debd6f4`, 2026-07-08): it
  closed the SPI idle gap completely and moved no fps, and the extra in-flight
  band intermittently blocked the VM on a full SPI queue. `BOUNCE_SLOTS` is 2.
  The same verdict retired a core-1 present task unbuilt: a perfect feeder buys
  the same zero.
- **A second fold snapshot scratch on the S3s** (declined unbuilt
  2026-12-13, the meter `493743090`): frame N+1's snapshot overlapping frame
  N's feed can give back at most what the fold fence waits (`fencewait=` on
  the PUMP line, `snap_stats()`), and a frame that waits there waits on the
  panel: the present's drain after the fence waits for the wire, which a
  second scratch cannot shorten. The fence read nothing on the p8 bench's
  carts through the console's frame; in the kernel's front (`e028ae7aa`) a
  flush-bound one waits there, and the game window on the 320x240 panels
  (`3201f7c94`) shortened the wire it waits for instead. The A/B is on #66.
- **A held picture's black rows left off the wire** (2026-12-27, #467): a Mega
  Drive's 224 lines are 16 rows short of a 320x240 panel, and a flush of the
  game's rows alone is shorter by just that on the CoreS3. No more pictures were
  drawn for it, since the emulator's core was the limit, so the OS row stayed
  without the rows' numbers.
- **A higher rank for an emulator's threads on the S3s** (2026-12-27, #467,
  branch `s3prio`): raised above the console's task, the emulator and its
  drawing thread no longer waited for a core, but the T-Deck and the CoreS3 drew
  fewer pictures and the CoreS3 lost more sound; only the Guition S3 gained. A
  picture that is late for lack of time is not helped by who goes first. Two
  pictures under way at once were tried with it and alone, and gained nothing
  the held picture did not.
- **A second Game Boy Advance picture drawn ahead** (2026-12-27, #467): one drawn
  while the first waits for the console gained little or nothing on a game with
  time to spare, and one without drew fewer, its emulator falling behind. One
  picture at a time stays, and the update waits for it. A buffer of the
  picture's own under the console's scale, while that scale was still there,
  was no steady gain either.
- **Every second frame of a late game drawn on an S3** (2026-12-28, #467): a game
  behind its clock drew more pictures so, but the heaviest one ran slower and
  went without about twice the sound. Every third is `port/ahead.h`'s step
  while the emulator is late; on time a frame is drawn whenever the console has
  the last picture.
- **A translator for the Game Boy Advance on an S3** (2026-12-29, unmerged; the
  figures and the profile are in #467's comment of that day): Thumb code made
  into the chip's own, the interpreter's equal in qemu, ran a hard game slower
  on the T-Deck and an easier one no faster. A line's events end made code
  twice, so going in and out took most of what it won, and what else runs from
  PSRAM got slower beside it. Making more code was slower still. The wait for
  the picture under way is what gained that day.
- **Overlapping the next logic tick with the frame's send** (declined unbuilt
  2026-12-13): the S3 flush is already asynchronous, so the next frame's tick
  runs while the panel takes the last one, and the p8 bench's split showed the
  VM busy for the whole frame with no flush wait. The idle a panel-bound cart
  has is the panel's (the fold fence's wait, above), not the tick's. The
  split is on #66.
- **The double game canvas on the P4** (`26e1f9f`, 2026-07-27): copy-on-swap
  to make the deferred composite fence-free; the fence was nearly free and the
  swap's retention copy was not (`docs/perf_native_gap_v1.md` §6). The kept
  ground of the T-Deck and the CoreS3 (`native/moy_glass/moy_present.h`, THE
  RUN'S GROUND) is not that: it is there for the picture of a game that paints
  once and adds to it, and copies only for the frames that do not cover.
  Nor is the lent canvas of the Guition S3 (the table above): it changes
  buffers only before a frame that starts with a declared clear, so it retains
  nothing and copies nothing, and what it ends is a copy and a wait measured
  there at about 1 ms each, not a free fence.
- **An app's page drawn straight onto the glass on the P4s** (declined unbuilt
  2026-12-28, #58): the copy it removes already flies while the next frame is
  made ("An app's page copied to the glass", above), so what is left is about 1
  to 3 ms a frame in Moy Home's House and at most 7 in its Apps, worked out from
  the logs, not measured. The move of the scrolled region stays, and an app
  would lose its one kept canvas, on which a tap, a slider and an arriving cover
  draw their own box alone (`docs/surface_model_v1.md` §14.7). Shell apps draw
  this way already (§14.3).
- **A canvas game scaled from a DMA copy on a flat P4** (tried on the Guition
  P4 upright and dropped, 2026-12-26): a Python or Lua game's quiet frame
  waits out what is left of its scale before the next tick, as the scale reads
  the game canvas. Taken from a copy, as a compiled game's front takes it, the
  wait goes, but nothing shows the frame when its scale lands: it is shown at
  the next frame's composite. That locked every game to the panel's refresh,
  so all but the slowest lost frames, and each picture reached the glass most
  of a refresh later. The wait is the scaler's, not the cache's: a writeback
  of the whole buffer with nothing dirty in it is nearly free.
- **The batch verbs for Lua carts** (deleted 2026-08-14): a net loss once Lua's
  draws went direct to C (#66, 2026-08-14).
- **Batching draws on the Python side** (#163, 2026-08-04): an interpreted
  append under `rect()` cost more per op than the native crossing it saved,
  even in pure runs. A batch pays only when the append is C (`make_spr_gate`)
  or the pack is built once and handed whole to one call (`map()`); the C draw
  gates on the root canvas (`7c5c8cfe0`) took the dispatch slice instead.
- **Code and rodata from PSRAM on the Guition P4** (`CONFIG_SPIRAM_XIP_FROM_PSRAM`,
  A/B'd and taken back out 2026-12-17, #77): the startup copies the app's
  text and rodata into PSRAM, and a Python cart's frame is shorter for it,
  with no DSI underrun, but the copy takes the image's size of PSRAM and
  the internal SRAM of the boot code ESP-IDF then keeps in IRAM. The
  compiled carts no longer fit beside the desk: Jet Teapot at full width
  and a blit565 run in front were refused for memory where the flash
  image runs both. It needs that PSRAM found elsewhere first; the
  light-sleep code is the only part of the IRAM cost that is not boot
  code, and a Python cart reaches it through `machine.lightsleep()`.
- **A native module's text in flash on the S3s, for speed** (prototyped
  2026-12-12, measured again 2026-12-15, #320): no faster than its text in
  PSRAM, which the same instruction cache fetches. A big module runs in
  place for its PSRAM instead (`native/moy_elf/README.md`, In place on the
  S3s).
- **The hot set in IRAM on the S3s** (declined unbuilt 2026-12-18, #77):
  the code a frame runs in flash is under 100 KB but past what internal SRAM
  can give beside the drivers (the S3 SRAM rule in
  `.claude/rules/boards.md`), and no few functions carry it: a sampled
  function's share is its run time, not its misses. Packed and served from
  PSRAM (Shipped) it refills faster for PSRAM alone.
- **All of the text, or all of the rodata, from PSRAM on the T-Deck**
  (measured 2026-12-18 with `moy_prof.xip`, #77): each is several MB of the
  8 MB PSRAM, which leaves the heap and a compiled cart too little, and the
  packed pages give most of the text's gain for a small part of it.
- **`-O3` for the Lua VM** (2026-08-11): null on both boards; the VM stays at
  `-O2`.
- **The GIL round-robin divisor and the frame-spill threshold** (declined
  2026-09-21 and 2026-09-23): `docs/perf_native_gap_v1.md` §6 has the reasons.
- **The last stacks and the radios' static data in PSRAM** (measured on the
  Guition S3 and declined 2026-12-28): a task on a PSRAM stack may write the
  internal flash once every flash call is handed to an internal one at the
  link, so the tasks that keep an internal stack for that alone can give it
  up, and lwIP's and NimBLE's static data with them. The desk and most games
  gain a few KB of internal SRAM, the game that leaves the least gains none,
  and a page's save costs the glass the same frames. It would reopen with a
  board or a game whose tightest moment is the desk's.
- **A faster FreeRTOS tick on the S3s** (measured 2026-12-28, #77): the tick is
  10 ms and ends next to no wait of a frame, which wakes on a notification or a
  semaphore, so a shorter one would add its interrupts and shorten nothing.
- **Another scheduler, red-black trees among them** (declined 2026-12-28, #77):
  such a tree finds the next task among very many. FreeRTOS keeps a list per
  priority and finds the highest in constant time, a board has some twenty
  tasks, and a game's frame lost no time to the choice; what it did lose time
  to was which task stood where, which the services' priority (Shipped) is.
- **Dirty rectangles** (dropped 2026-07-04, owner call): static screens skip
  redraw and flush (#44), the transfer hides behind render (#40/#43) and a static
  background is the layer idiom (#54). Revisit only if a real cart profile shows
  static-background redraw dominating after the layer idiom is applied.

## Retired

- **FRAMESKIP and the frame governor** were deleted by the tick model
  (`26dc2717a`, 2026-09-05, #217): `native/moy_play/moy_tick.c` is the one
  scheduler. Its own pin found a free lever: a tick-only frame must beat a
  drawing frame, not the period (2026-09-10).
- **The web view's per-surface deltas** (#76) went with the web view
  (`moy_webserver.py`, deleted `bcd8c1f6d`, 2026-10-08); the browser console is
  `firmware/web_runner/`.
- **Rate-limiting the touch read** (proposed 2026-09-11, when the Guition S3's
  touch read was the loop's dearest stage): the touch controllers are read by
  the kernel's input task now, off the loop (each board.toml's `[[hardware.resource]]` rows).
- **Sakura's repeat-run logic regression** was the native-code exec arena, fixed
  2026-07-11 (#66, "CLOSED 2026-07-11").

## Open

- **A wallpaper that runs code** defeats the redraw-on-change gate, so the home
  or the desk re-renders at the wallpaper's rate. A picture whose colours move
  is the way round it on a windowed desk (docs/surface_model_v1.md §14.8, #482);
  it stands still beside a running game, since on the Waveshare P4 (2026-12-28,
  one run each) Star Catcher's window paid 2.5 ms on each third frame for whole
  pictures, and 0.9 ms on every frame for a third of one.
- **A logic-bound cart's interpreter time.** moss moss on the Guition P4 misses
  its declared tick by a few milliseconds of `_update`; nothing in the shell is
  big enough to hand it those. The lever is fewer opcodes
  (`docs/perf_native_gap_v1.md` §9) or a faster tier (#67 Lua, #158 compiled).
- **The cross-board roadmap's open rows** are `docs/perf_native_gap_v1.md` §6
  ("Open — API-preserving", "Open — model / strategic").
