# Chip divergences: S3, P4 and C3 doing the same thing differently (2026-12)

Where the three chips the boards run on behave differently in platform
mechanics, not in features: where code and heaps live, how a cache is synced,
which core a task runs on, what a watchdog does. Each row says what each chip
does, whether that was a DECISION (and where it is written) or INHERITED from
MicroPython's, ESP-IDF's or a vendored component's defaults, and what it costs.
The chips: the ESP32-S3 (`tdeck`, `guition_s3`, `cores3`, `xiao_zero`), the
ESP32-P4 (`p4`, `guition_p4`, `elecrow_p4`) and the ESP32-C3 (`c3_zero`).
The work on the inherited ones is tracked on #371.

Board parity (every feature on every board its hardware allows) is the
standing rule this audit reads against: a row a chip's hardware explains is
not a gap; a row nobody chose is.

## The table

| area | S3 | P4 | C3 | decided? where | cost / risk |
|---|---|---|---|---|---|
| A Python cart's machine code (`@micropython.native`, auto-native) | committed to internal SRAM by the port's `esp_native_code_commit`; moved to PSRAM by the natpsram branch | stays in the gc heap (PSRAM): MicroPython defines no commit where the PMP split is off; the I-cache is never invalidated over new code | committed to internal SRAM (`MALLOC_CAP_EXEC`), written through the instruction bus, no `fence.i` | INHERITED from MicroPython's esp32 `mpconfigport.h`; S3 and P4 handled by the natpsram and p4icache branches | P4: stale lines execute as old code (p4icache). C3: inert, no cart runs there |
| A saved copy's machine code in the code area (`MOY_CODE_SAVE`) | run where it lies, through the instruction-bus alias of the store's own flash mapping (no page mapped for it), its I-cache lines dropped first | run where it lies, at the mapping's address, the loader's assign dropping the I-cache lines | no copy is saved (the board has no `MOY_CODE_SAVE`) | DECIDED: `moy_code_exec` (`native/moy_store/moy_code.h`), `tools/patch_native_in_place.py`, `native/moy_store/code_area.md` §3 | a copy the hook refuses is copied as RAM-compiled code is |
| A native module (`moy_elf`) | text in PSRAM, fetched through the instruction-bus alias; ranged D-cache write-back and I-cache invalidate; a big one in place: its text and rodata in its code-area extent, mapped after a PSRAM page that holds its literal pool (written back, both buses' lines dropped with the caches frozen), or its file's copy in PSRAM with the pool written into it; data and bss in a PSRAM block | run in U-mode; in place where its build rewrote it: text and rodata in its code-area extent at the mapping's address (`moy_code_elf` drops the I-cache lines and fences) or in its file's copy in PSRAM (written back, the I-cache lines dropped, `fence.i`), data, bss and GOT in a PSRAM block reached through s11, the text a PMP window RX; a module the rewrite refuses, one segment in PSRAM at its data address, ranged write-back and I-cache invalidate under IDF's cache lock, then `fence.i` | in place from the code area: text and rodata where the extent lies, run through the instruction-bus alias of the store's mapping, its I-cache lines dropped and `fence.i` (`moy_code_elf`); data, bss and GOT in one internal block, reached through s11; no relocating loader | DECIDED for S3/P4: `native/moy_elf/micropython.cmake`, `native/moy_elf/patches/moybyte.patch`, `docs/os_2026-11/tiers.md` §1; the C3's and the P4s' in place DECIDED in `native/moy_elf/moy_xip.h` and `native/moy_store/code_area.md` §5 (owner, 2026-12-09, #320; `native/moy_elf/README.md`, In place on the P4s), the S3s' for big modules (owner, 2026-12-15; In place on the S3s), its fence held by `tests/test_native_cache_sync.py` | a C3 module's every reference to data is one instruction off s11, and rodata goes through the GOT though the C3's I-bus answers data loads |
| A compiled cart's AOT text (WAMR) | an XIP module in place from the code area through the instruction-bus alias of the store's mapping (`os_get_ibus_mirror`), its I-cache lines dropped by `moy_code_aot`; from its file, PSRAM through the bus mirror, the load's closing `os_icache_flush` writing the text back and dropping its I-cache lines; an `xip 0` module relocated into PSRAM, `os_icache_flush` scoped to the text | in place at the mapping's address, the I-cache lines dropped and `fence.i`; else PSRAM, scoped sync and `fence.i`; the tools build its XIP modules with every float constant in registers (`-riscv-lower-fpimm-cost=3`), the constant pool's small data being a text relocation | the board denies `moy_wasm` | DECIDED: `native/moy_store/code_area.md` §5, `native/moy_wasm/moy_wasm_key.h` (XIP), the fork's `espidf_memmap.c` and `platform_internal.h` | none |
| The Python heap | PSRAM (the 64 KB first area is over `SPIRAM_MALLOC_ALWAYSINTERNAL`); growth capped at 512 KB; 1 MB kept outside it (`MOYBYTE_GC_SPLIT_KEEP`, the PSRAM ledger's reserve) | PSRAM; growth cap per board (#96's soaks); the split reserve DECLINED | one internal block of 66 KB, never grown | DECIDED: each `mpconfigboard.h`, each `build.sh`'s `# DECLINED moybyte_patch_gc_split_reserve` | P4's reserve is unmeasured, and says so |
| The Lua heap's internal-SRAM floor | internal first above a floor: 48 KB at boot; at desk-up the spine sets each board's `[lua] desk_floor_kib`: 24 KB on the T-Deck, 48 KB on the Guition S3 and the CoreS3 | the same allocator, internal caps include `MALLOC_CAP_DMA`; `desk_floor_kib` 48 KB | no carts' Lua; a service's state is the one internal heap's (moycore's services part, #320) | caps DECIDED (`native/moy_kernel/moy_kmem.h`); the floor DECIDED per board in its board.toml, which every board that builds the desk states (`tests/test_board_toml.py`); the T-Deck's 24 KB is `39e482a84`'s | a Lua cart on the Guition S3 or the CoreS3 runs with 24 KB less internal SRAM than the same cart on the T-Deck. `.claude/rules/boards.md` settles that 16 KB starves the drivers, so 24 KB is a measurement per board, not a copy |
| A Lua service's task | core 1, 12 KiB stack in PSRAM | core 0, 12 KiB stack in internal SRAM | core 0 (its only core), 8 KiB stack in internal SRAM, its state collected at a pause of 100 (`moycore_svc.h`, THE PACE) | S3 DECIDED (`5ca20087d`, `native/moy_kernel/moy_tasks.h`); P4 INHERITED from the first services build (a WASI service's stack is PSRAM on both); C3 DECIDED (2026-12-09: Moy Mesh's deepest is under 3 KB, and its state at the default pause held twice what it used) | internal SRAM per live Lua service on a P4 |
| `malloc`'s internal/PSRAM split | `ALWAYSINTERNAL` 8 KB, `RESERVE_INTERNAL` 32 KB | 16 KB and 50 KB | no PSRAM | INHERITED: MicroPython's `sdkconfig.spiram_sx` (S3), ESP-IDF's default and MicroPython's `sdkconfig.p4` (P4) | more small blocks land internal on a P4; low |
| Hot code in internal RAM | the Lua VM's loop and lookups in `.iram1` (`MOY_HOT`); FreeRTOS's and the ring buffer's non-ISR code in flash on the consoles | `MOY_HOT` is empty (it keys on `__XTENSA__`); FreeRTOS in IRAM (IDF default) | FreeRTOS, heap and ring buffer in flash | `MOY_HOT` DECIDED for the S3 (`600810c35`, A/B'd on the T-Deck: flash and PSRAM share one bus there), unmeasured on the P4; the IRAM diet DECIDED per board (#276) | an unmeasured lever on the P4 (its flash and PSRAM have separate controllers but share the L2 cache) |
| The frame's hot flash code and data | packed first in flash text and rodata (`native/moy_kernel/moy_hot.ld`, the linker's section ordering); on the T-Deck and the Guition S3 their pages are served from PSRAM (`MOY_HOT_PSRAM`, `moy_hot.c`) | not packed: the ordering is the S3's link alone, and a P4's flash MMU maps only flash, so its code reaches PSRAM only at link time (`docs/perf/levers.md`, code and rodata from PSRAM on the Guition P4) | none | DECIDED, A/B'd (#77): T-Deck 2026-12-18, Guition S3 2026-12-27; the CoreS3 packs and serves from flash | the octal PSRAM of both boards pays; the CoreS3's quad PSRAM is as slow as its flash |
| The speaker's I2S interrupt with the cache off | `CONFIG_I2S_ISR_IRAM_SAFE` and `on_ovf` in IRAM on the T-Deck and the CoreS3 | the same on all three | no speaker | DECIDED: the P4s in `bee9efd8f` (measured on the Waveshare), the S3s in each `sdkconfig.board` (#371) | none |
| PSRAM and caches | octal 120 MHz (T-Deck, Guition S3, with the #169 retune), quad 120 MHz (CoreS3), octal 80 MHz (XIAO); I/D cache 32/64 KB on the consoles, 16/32 KB on the XIAO | hex 200 MHz (the DSI scan-out's floor); linked for an L2 cache of 512 KB, which each start sets to 256 KB (#159, `native/moy_kernel/moy_l2.c`) | none | DECIDED in each `sdkconfig.board`; the XIAO's cache sizes are ESP-IDF's defaults | none on a console; the XIAO runs no frame |
| PSRAM memtest at boot | off | off (`sdkconfig.p4`) | none | DECIDED in each `sdkconfig.board` ("closes an inherited asymmetry"; the XIAO's #371) | the boot's bad-PSRAM detector |
| Optimisation level | `-O2`; the XIAO `-Os` | `-O2` | `-Os` with `-msave-restore` | consoles and XIAO DECIDED (`sdkconfig.board`); C3's `-Os` INHERITED from MicroPython's `sdkconfig.riscv`, which the P4 does not take, its shared register saves DECIDED for its one 2.125 MB slot; per-module `-Os` (shell, SSH, loaders) is chip-agnostic | none; the C3's matches the XIAO's reason |
| Core pinning | the VM core 1; audio feeder core 0 on the T-Deck and the CoreS3 (A/B'd 2026-12-13), core 1 on the Guition S3; a native module and a service core 1; input, flush, radio core 0 | the VM core 1; audio feeder core 0 (A/B'd 2026-11-05); modules and services core 0 | one core | DECIDED: `native/moy_kernel/moy_tasks.h`, each P4 `mpconfigboard.h`, `native/moy_elf/moy_os_proc.c` | none |
| The BLE host task (NimBLE) | core 0, at `configMAX_PRIORITIES - 4` | core 0 | no BLE | DECIDED (#371) in each S3 console's `sdkconfig.board`, over MicroPython's `sdkconfig.ble`, which pins it to core 1 for its `bluetooth` module (off on every board: `MICROPY_PY_BLUETOOTH 0`); the priority is NimBLE's own on both chips | none |
| Task watchdog | 15 s, panics, armed by the console's frame feed (`native/moy_kernel/moy_wd.c`), and 60 s over a console's start before its first frame; the XIAO's by its serving loop's turn | the same | 15 s, panics, armed by the serving loop's turn | consoles DECIDED (#160); the Zeros DECIDED (#371): `device/zero_host.py`'s `pump` feeds it, each Zero's `sdkconfig.board` panics, `tests/glass/test_web.py` hangs a turn on glass | none |
| Interrupt watchdog | 800 ms | 800 ms | 300 ms | INHERITED: ESP-IDF's default rises with PSRAM | none |
| Stack overflow detection | canary at a context switch only | hardware stack guard (IDF default) | canary only | INHERITED: the C3's guard is off by MicroPython's `sdkconfig.c3usb` (ESP-IDF issue 14456) | an S3 overflow is caught later, or as corruption |
| A crash record's backtrace | four frames | `ra` only | `ra` only | INHERITED from the RISC-V ABI (no frame walk without `eh_frame`); the P4s also keep a core dump in flash | a P4 or C3 crash record names less |
| Floats | single-precision FPU; soft double from libgcc | single-precision FPU; soft double from ROM `rvfplib` | no FPU; libgcc | INHERITED: `CONFIG_COMPILER_FLOAT_LIB_FROM_RVFPLIB` is ESP-IDF's default where the ROM has it ("a few exceptions from IEEE 754") | see the lockstep row |
| Float determinism across chips | `-ffp-contract=off` on the kernel's libm set only | the same | the same | libm DECIDED (`native/moy_kernel/README.md`, THE FLOAT FUNCTIONS); the rest of the C (the Lua VM, MicroPython's float ops, libmoy) compiles with GCC's default contraction, and the P4's soft doubles are another library | unguarded outside libm: a fused multiply-add or an rvfplib corner in a cart-visible path desyncs a lockstep match between an S3 and a P4 |
| Unboxed floats (`REPR_C`) | consoles yes, XIAO no | yes | no | DECIDED (each `build.sh`'s `# DECLINED moybyte_patch_repr_c`) | none |
| The VM's thread state in TLS | consoles yes, XIAO no | yes | no | DECIDED (each Zero's `# DECLINED moybyte_patch_thread_state_tls`: it draws no frame) | none |
| Process isolation | none | a native module runs in U-mode under the kernel's PMP layout | none | DECIDED (`native/moy_elf/moy_umode.h`, `docs/os_2026-11/tiers.md` §1) | the hardware's |
| PSRAM page mapping (`moy_pages`) | `mmu_ll_write_entry` | the PSRAM MMU's registers with its entry flags | none | DECIDED (`native/moy_pages/moy_pages_esp.c`); both invalidate the window after a map | none |
| A PSRAM buffer handed to DMA | 64-byte aligned | 64-byte aligned and `MALLOC_CAP_CACHE_ALIGNED` (64-byte L1 lines) | none | DECIDED (`native/moy_alloc/modmoy_alloc.c`) | none |
| The patch ladder | every patch in `tools/esp32_build_lib.sh` and `tools/esp32_idf_patches.sh` is called or `# DECLINED` with its reason in every `build.sh` | the same | the same | DECIDED, board by board | none |

## Every chip branch in `native/`

Each file outside the vendored trees that branches on the chip
(`CONFIG_IDF_TARGET_*`, `__XTENSA__`, `__riscv`), and what the branch is.
`tests/test_chip_divergences.py` fails a new one until it is named here.

- `native/moy_sd/moy_sd.c`: the P4's boot check for an AXI interconnect
  deadlock left by a restart (THE AXI DEADLOCK in its header), which resets
  the chip once through the LP watchdog; the S3 and the C3 have no such bus.
- `native/moy_elf/micropython.cmake`, `native/moy_elf/modmoy_elf.c`,
  `native/moy_elf/moy_os_proc.c`, `native/moy_elf/modmoy_xip.c`,
  `native/moy_elf/moy_xip.h`: the loader's per-chip placement, the chip a
  module names, a module's core (the table's second row), and the RISC-V
  call that sets s11 for a module in place.
- `native/moy_exec/moy_exec.c`, `native/moy_exec/moy_exec.h`,
  `native/moy_exec/micropython.cmake`: code a native module publishes
  (`moy_code_publish`) runs at its own address on a P4, writable or executable
  and never both, and at the instruction bus's alias of the PSRAM on an S3,
  where a module is unconfined and the code stays writable;
  `moy_code_entry` answers the address. The C3 has no PSRAM to make it in.
- `native/moy_wasm/micropython.cmake`, `native/moy_wasm/modmoy_wasm.c`: the
  WAMR target and its text placement, the provenance key's chip, a service's
  core.
- `native/moy_kernel/moy_l2.c`: the P4's cache size and line, set by the start,
  and the SRAM a smaller cache leaves given to the heap; no other chip's cache
  shares its SRAM that way.
- `native/moy_kernel/moy_l2.h`: a P4's start of one game with no console, and
  its line; every other chip has the console's start alone.
- `native/moy_gfx/moy_gfx_dma.c`: the S3's layer copies and colour fills share
  one GDMA pair of their own; a P4's layer copies are its PPA module's
  (`moy_ppa_k_layer`), and no other image has one.
- `native/moy_kernel/moy_tasks.h`: a Lua service's core and stack.
- `native/moy_kernel/moy_kmem.h`: the P4's internal caps carry DMA.
- `native/moy_kernel/moy_kmem_who.c`: how a block's maker is named, by the
  windowed frames on an S3, by the call sites left on the stack on RISC-V.
- `native/moy_kernel/modmoy_kernel.c`: the test hook that restarts a P4 inside
  a cache sync (`moy_kernel.test('sync')`); no other chip syncs its cache
  across both cores that way.
- `native/moy_ui/moy_ui_faces.h`: the outline faces an S3's image leaves out
  (`tools/make_outline_faces.py` writes the file and says which).
- `native/moy_audio/moy_aud_out.c`: an S3 makes the speaker's channel at the
  boot with its clocks off until the first sound, since a later start would
  split its internal SRAM; a P4 makes it at the first sound.
- `native/moy_kernel/moy_kernel.c`, `native/moy_kernel/moy_kernel_int.h`: the
  crash record's exception frame (the backtrace row).
- `native/moy_kernel/moy_cold.h`: `-Os` for cold units on either compiler.
- `native/moy_lua/lua/luaconf.h`: `MOY_HOT` (the hot-code row).
- `native/moy_kernel/moy_hot.c`, `native/moy_kernel/micropython.cmake`,
  `native/moy_prof/moy_prof_xip.c`: the S3's hot pages from PSRAM, over the
  packing `moy_hot.ld` orders (an S3 link alone), and `moy_prof.xip`'s A/B
  of a page's placement through the S3's MMU table (None elsewhere).
- `native/moy_prof/moy_prof_cache.c`: the `cachecnt` dev word's cache
  counters, each chip's own registers (the S3's EXTMEM access and miss
  counts, the P4's L1 and L2 counters); the C3 reports none.
- `native/moy_alloc/modmoy_alloc.c`: the P4's cache-aligned PSRAM buffers.
- `native/moy_pages/moy_pages_esp.c`: the PSRAM MMU's write path.
- `native/moy_store/moy_code.c`: the code-save saver (`MOY_CODE_SAVE`, on
  every console board) reads an S3's committed native functions at their
  D-bus alias, because they lie in PSRAM at the I-bus alias, which a byte
  load faults on (the machine-code row); a P4's stay in the gc heap and are
  read where they are. Code in the area executes at the I-bus alias on an S3
  and a C3 and at its address on a P4 (`exec_at`).
- `native/moy_prof/modmoy_prof.c`, `native/moycore/modmoycore_int.h`: the
  sampler's backtrace and the performance counters each core has.
- `native/moy_play/moy_play_stop.c`: the chip a compiled cart's footprint
  names.
- `native/moy_serial/modmoy_serial.c`: the P4's baud setter under its atomic
  clock-reset scope.
- `native/moy_usbdisk/modmoy_usbdisk.c`, `native/moy_usbdisk/moy_tusb_config.h`:
  the USB OTG peripheral each chip has.
- `native/moy_usb/moy_usb_phy.c`, `native/moy_usb/moy_usb_phy.h`: the one owner
  of the S3's single USB PHY (USB-Serial/JTAG or OTG, for the USB drive and the
  USB gamepad host); a P4's host has a PHY of its own (DECIDED: s3padhost, !132).
- `native/moy_usb/moy_usb_keep.c`: the USB host library's blocks kept across a
  stop, on the P4s, whose host runs from the boot; an S3 gives them back.
- `native/moy_sh/moy_sh_cmds.c`: the machine name the shell prints.

The vendored trees (`native/moy_wasm/wamr/`, `native/moy_elf/elf_loader/`,
`native/p4/moy_dsi/vendor/`, both `libmoy/`) branch too; their placement and
sync are the rows above, and a fix goes to their upstream or fork.

## The inherited ones, ranked, with the fix each wants

Handled elsewhere: the P4's native code runs without an I-cache invalidate
(the p4icache branch), and the S3's native code moves from
internal SRAM to PSRAM (the natpsram branch).

1. **The S3s' BLE host shares the VM's core, above it.** DECIDED: the three
   S3 consoles pin it to core 0 (`CONFIG_BT_NIMBLE_PINNED_TO_CORE_0=y` in
   each `sdkconfig.board`, which says why `sdkconfig.ble`'s reason does not
   hold here); the A/B is on #371.
2. **Float determinism across chips is guarded for libm alone.** Either
   compile the cart-visible C (the Lua VM, libmoy's binding, MicroPython's
   float ops) with `-ffp-contract=off` on every board, or prove with a
   lockstep trace that no cart-visible path fuses; and take
   `CONFIG_COMPILER_FLOAT_LIB_FROM_GCCLIB` on the P4s unless a double never
   reaches cart state. `tests/test_web_lockstep_floats.py` is where the
   check belongs.
3. **The Lua heap's desk floor is each board's `[lua] desk_floor_kib`**,
   which `device/desktop_spine.py` sets at desk-up. The Guition S3 was
   measured at 24 and 48 KB (2026-12-05, #371): no Lua cart's frame moved,
   and at 24 KB its internal DMA-capable pool's low-water fell to under a
   kilobyte, the drivers' pool, so it states 48 KB. The CoreS3 (whose quad
   PSRAM makes internal SRAM worth more) and the T-Deck's own 24 KB want the
   same low-water read before either value moves.
4. **The S3s' speaker drops samples across an internal-flash write.**
   DECIDED: the T-Deck and the CoreS3 take `CONFIG_I2S_ISR_IRAM_SAFE`, as the
   P4s did; the A/B and its price are on #371.
5. **A Zero's loop is never watched.** DECIDED: `device/zero_host.py`'s
   loop feeds the kernel's watchdog once a turn, and both Zeros take the
   consoles' panic and timeout, so a hung store host restarts and leaves a
   crash record.
6. **The XIAO tests its PSRAM at every boot.** DECIDED: it takes the
   consoles' `CONFIG_SPIRAM_MEMTEST=` line.
7. **`MOY_HOT` is Xtensa-only by its guard, not by a measurement.** A/B the
   Lua VM's hot loop in `.iram1` on a P4.
8. **A P4 Lua service's stack is internal SRAM.** Put it in PSRAM, as the S3s'
   and every WASI service's, once a P4 service's frame cost is read under it.
9. **The C3's module loader has no `fence.i`.** DECIDED: a C3 module runs
   in place, and `moy_code_elf`'s answer of its execution address
   (`native/moy_store/moy_code.c`) fences after it drops the I-cache lines;
   `tests/test_native_cache_sync.py` holds it, the P4's loader's, and a P4
   module's run in place from its file's copy (`modmoy_elf.c`'s
   `text_sync`).
10. **An S3 stack overflow is found late, a RISC-V crash record names one
    frame.** Neither has a cheap fix; recorded so nobody looks for one twice.
