# #227 — Native carts: per-chip code behind Unknown sources, for engines wasm cannot serve

- **State:** CLOSED
- **Labels:** area:perf, maturity:idea, area:carts, build:device
- **Author:** nikola-j
- **Created:** 2026-09-30
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/227

## Description

Compiled (wasm) carts are sandboxed, and the sandbox costs speed. For an engine someone hand-tuned for these chips, the cost is too high. Jet on the ESP32-S3 draws about 53 fields a second natively. Our wasm teapot in the same mode (half width, interlaced, Phong), with both cores, draws 26. The sandbox itself costs 1.5–1.9× per core on the S3, and native also keeps its hot buffers in internal SRAM (#158 has the measurements).

**Native carts:** a cart built as per-chip machine code, run behind Settings → Unknown sources.

That switch already grants native-level trust. The module a board runs for a compiled cart is machine code, and only its signature proves our compiler made it from the wasm. So an unsigned module can already do anything. The store stays signed wasm; native carts are for developers and for owners who opt in.

**To decide before building:**
- **The interface.** The console's functions passed as a versioned, append-only table, kept stable across firmware updates.
- **The loader.** ESP-IDF's ELF loader, with one build per chip (S3, P4) and the fit notice when a board's chip build is missing.
- **Memory.** A cart gets the cart-runtime reserve, plus internal SRAM on request.
- **Both cores.** A cart gets both.
- **Crashes.** A native crash reboots the board. The console has to remember the cart that crashed and not relaunch it.
- **moy-spec.** Probably no part of this belongs there: how a host runs a cart is host policy.

**First proof:** a native Jet teapot on the T-Deck, measured against the wasm cart.

**The other route:** Jet built into libmoy behind 3D functions in moy-spec. That gives native speed with the sandbox kept, and 3D for Lua carts too, but it only helps Jet; it is #228.

## Comments (5)

### nikola-j — 2026-11-07

**Phase 5 spike: `elf_loader` on the S3, GO** (Guition S3, IDF 5.5.1, branch `elfspike` b52c7efc7, not for dev). Espressif `elf_loader` 2.1.0, Xtensa subset vendored. A module loads from the store into PSRAM, runs on core 1, calls back into the firmware by an ordinal-table row and by a resolver name, and unloads with every byte back.

| | hello (1,704 B file) | big (3,000 functions, 140 KB text, 3,006 relocations, 250,328 B file) |
|---|---|---|
| PSRAM while loaded | 656 B | 245,768 B |
| file read | 2.2–4.3 ms | 152–155 ms (SD) |
| relocate + cache sync | 443–453 µs | 17.3–17.5 ms |
| call | 26–34 µs | 1.8 ms |
| internal SRAM per loaded module | 0 B | 0 B (about 100 B transient during validation) |

- **Image cost:** loader plus spike binding 9,552 B (loader 84 B IRAM, 20 B DRAM).
- **Frame:** the load runs inside one frame. The big module gave one HITCH of 158 ms, all in the tail stage; hello stayed under the threshold.
- **Unload stress:** 5 + 20 load/unload cycles under a running compiled cart with WiFi held: no crash, PSRAM back every time.
- **Fault:** a NULL write in a module gives a StoreProhibited panic on core 1, and the board reboots to the launcher. The crash record has kind, PC, address, task and role, and the strike ledger counts it.
- **Two upstream bugs, silent at load and fatal at the first call, fixed in our copy; none reported upstream:**
  1. text size rounded up, so a byte-aligned `.rodata` in the slack is treated as text (LoadStoreError on a string read);
  2. `R_XTENSA_RELATIVE`: a pointer one past a section's end relocates to 0, so a `p != tab + N` loop calls 0.
- **The real tier, compared with the spike:**
  - a pinned fork with host tests for both bugs;
  - the load off the frame, on the module's own task;
  - every load allocation in PSRAM;
  - the resolver's name map generated from the ordinal source;
  - the crash record names the module (content hash plus load base) and strikes go to that hash;
  - its own named exports for the hooks, `.init_array` on every path, and the entry's return value.

### nikola-j — 2026-11-07

**P4 U-mode isolation spike: GO** (Waveshare P4, silicon rev v1.3 with 16 PMP entries, IDF 5.5.1, 360 MHz; branch `p4isol` de54cc97d, not for dev).

- **Stock IDF cannot isolate:** its locked PMP entries bind U-mode too. With the stock layout a U-mode store to internal DRAM succeeds, and so does a GPIO read.
- **U-aware boot layout** (a `--wrap` of `esp_cpu_configure_region_protection`: ROM and flash locked RX, nothing else matched): M-mode keeps everything it had, and 14 of 16 entries are free.
  - In U-mode, each of these traps with the console surviving: DRAM store, peripheral load, firmware PSRAM store, NULL, flash store, CPU-subsystem store, `csrr mstatus`, and a jump outside the window.
- **Costs:**
  - ecall round trip about 109 cycles (0.30 µs), against about 8 for a direct call;
  - U-mode enter plus exit 1.5–3.4k cycles (first-touch misses on PSRAM code);
  - interrupts keep arriving in U-mode.
- **Silicon notes:**
  - `mret` restores the level from `mcause.MPIL`: a stale value masked core 1 until the watchdog reset the chip;
  - `mintstatus` and `mintthresh` are illegal CSRs on v1.3, although the TRM lists them; the threshold is memory-mapped at 0x20800008.
- **Entry budget:** one process block `[text RX | data RW | stack RW]` is a TOR chain of 4 entries, and each lent buffer is 2, so 14 free entries fit one process plus 5 lent buffers.
- **The real tier needs:**
  - the boot layout;
  - three IDF patches: per-task MPP in `rtos_int_exit`, the `mscratchcsw` stack switch with gp/tp, and coprocessor lazy-enable from U-mode;
  - the ecall table door and a kill path with quiesce-before-free;
  - a one-block loader;
  - syscall pointer checks.

Decision (owner, 2026-11-07, in `docs/os_2026-11/tiers.md` §1): the P4 boards get isolation, and the S3s don't.

### nikola-j — 2026-11-08

P4 U-mode isolation, measured on the Waveshare by the branch p4umode (2d5e2ed74, landing pending):

**Row cost**, timed from inside the module (`wild rows 20000`, ns per call). `__errno` has an essentially empty body, so its time is the crossing itself:

| row | ns per call |
|---|---|
| empty loop | 14 |
| `__errno` | 1,570 |
| `pthread_self` | 1,384 |
| `clock_gettime` | 3,656 |
| `time` | 13,503 |
| mutex lock + unlock | 14,446 |
| `write` of 0 bytes | 88,329 |

- The crossing costs about 1.4–1.6 µs, against the spike's bare ecall of about 109 cycles. Re-arming the stack guard costs 0.16 µs of that (`__errno` measured 1,410 ns with the re-arm compiled out).
- There is no M-mode figure for the same rows on the P4.

**Frame cost**, same image and same boot. The vectors only change when the first module loads:

| | before vectors | after vectors |
|---|---|---|
| Idle desk (PERF diag) | busy 1 ms, draw 7, chrome 7, 63 fps | busy 1 ms, draw 8, chrome 8, 62–63 fps |
| Brick Siege, diag on | 56.0 fps (10/0/1/4/5 ms) | 55.0 fps (10/0/1/4/5 ms) |
| Brick Siege, diag off | 62.1 fps | 62.1 fps |

**Image cost:** Waveshare +14,672 bytes on the old base (7,408,784 → 7,423,456). On b21f78c06: Waveshare 7,430,560, Guition 7,440,944 (797 KB headroom). Plain b21f78c06 was not built, so there is no clean A/B on the new base.

**Bootloader:** `CONFIG_BOOTLOADER_REGION_PROTECTION_ENABLE=n` on both P4s. A board updated only by OTA keeps its old bootloader and refuses modules until it is cable-flashed.

### nikola-j — 2026-11-08

U-mode isolation is landed on dev (54d975c65). Re-measured on that base (Waveshare, ns per call):

| row | ns per call |
|---|---|
| `__errno` (the crossing itself) | 1,485 |
| `pthread_self` | 1,444 |
| `clock_gettime` | 3,733 |
| `time` | 14,216 |
| mutex lock + unlock | 14,399 |
| `write` of 0 bytes | 89,370 |

Images: p4 7,439,792 bytes (926 KB headroom), guition_p4 7,450,160 bytes (788 KB headroom). The frame-cost figures from the earlier comment stand.

### nikola-j — 2026-11-11

Landed: native (ELF) programs run on every console board as commands, services and games, behind a full_access consent and isolated in U-mode on the P4s (4e9e94f82, 3b81a69bb, b3bb7dc9e, 54d975c65). The native-vs-wasm Jet teapot measurement was never recorded; it belongs in #158 if it is wanted.
