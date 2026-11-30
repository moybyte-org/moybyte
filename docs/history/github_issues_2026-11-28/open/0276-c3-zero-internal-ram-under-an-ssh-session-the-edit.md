# #276 — C3 Zero: internal RAM under an SSH session — the editor's buffer, IRAM to flash, a small-block zone, a stack audit

- **State:** OPEN
- **Labels:** maturity:spec, area:hardware
- **Author:** nikola-j
- **Created:** 2026-11-24
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/276

## Description

**Relates to:** #41 (the Zeros), PR #274 (the shell from moyterm, which measured this).

## The gap

The ESP32-C3 Zero has no PSRAM. During a pty SSH session about 13 KB of internal RAM is free (PR #274's measurement). `edit`, `top` and `vi` all exit with `out of memory` there. SFTP stays refused for the same reason.

## Four levers, cheapest first

1. **The editor needs twice the file in one contiguous block** (`native/moy_sh/moy_sh_edit.c`).
   - Opening a file reads it whole into a `moy_buf`, then allocates `n + GROW` and copies.
   - `room()` grows by allocating `cap + need + 1 KB` while the old buffer is still live.
   - So a file of n bytes needs about 2n contiguous bytes. With ~13 KB free, anything over about 5–6 KB fails, and fragmentation makes it worse.
   - **Cheap fix:** read the file straight into the gap buffer's tail. That halves the peak at open, and is about 20 lines.
   - **Real fix:** keep the text as a list of fixed 512 B–1 KB blocks, each with its own gap. No allocation is then large or contiguous, and growth adds one block instead of copying everything. vi shares the buffer; `top` needs its own check.
2. **Move IRAM code to flash through sdkconfig.** On the C3 the IRAM/DRAM split comes from one SRAM at link time, so code moved to flash becomes heap.
   - The C3 build still has these unset (in IRAM): `CONFIG_FREERTOS_PLACE_FUNCTIONS_INTO_FLASH`, `CONFIG_HEAP_PLACE_FUNCTION_INTO_FLASH` and `CONFIG_RINGBUF_PLACE_FUNCTIONS_INTO_FLASH`. `CONFIG_LIBC_LOCKS_PLACE_IN_IRAM=y` is still set. The Wi-Fi and lwIP IRAM options are already off.
   - Candidates as well: `CONFIG_MBEDTLS_DYNAMIC_BUFFER` (the TLS in-buffer is 16 KB), and the `esp_timer` task's stack once its high-water mark is measured.
   - **Do not** take `CONFIG_SPI_FLASH_ROM_IMPL`: it changes the flash mmap path that `moy_plog.c`'s `esp_partition_mmap` uses.
   - Anything an ISR reaches while the flash cache is off must stay in IRAM.
   - Cost: a few lines in the C3's `sdkconfig.board`, then a board pass plus a heap and Wi-Fi A/B.
3. **A small-block heap zone against fragmentation.** Long-lived small allocations (FreeRTOS mutexes created lazily, about 84 bytes each) can wall in the holes that large blocks leave, so the largest free block shrinks while total free stays the same.
   - Wrap `heap_caps_malloc_base` and its siblings at link time, so requests up to ~128 B come from one block reserved at boot. The tree already link-wraps `esp_panic_handler` (`native/moy_kernel/micropython.cmake`).
   - **Measure first:** heap-trace who holds the small long-lived blocks on the C3 during an SSH session, and record the largest free block before and after.
4. **A stack audit.** Read every task's high-water mark on the C3 under an SSH session: `esp_timer` (3584), the FreeRTOS timer task (2048), main, and the kernel's own tasks. Any slack goes back to the heap.

## How to measure

Every lever is judged on the C3 Zero under the same session: an SSH pty open, Wi-Fi up, the webhost serving. Measure free internal RAM and the largest free block (`free`, or `heap_caps_get_largest_free_block`), and check whether `edit` opens a 4 KB, 8 KB and 16 KB file. Numbers go here as comments.

## Comments (10)

### nikola-j — 2026-11-24

The image side, for when the C3's firmware slot runs out (2026-11-24: 1.82 MB of 1.90 MB, 4% free; parts in docs/perf/image.md):
- **Bluetooth stays linked** (owner, 2026-11-24): nothing on the C3 uses BLE today, but users must be able to.
- **The first lever is the partition split.** The C3 is online-only since the loader (its 2.2 MB store no longer holds the console add-on), so moving 256 KB from `vfs` to `factory` in `partitions-moybyte-c3-zero.csv` is the cheap fix. It wipes the board's files once at that flash.
- Next: trim mbedTLS to the ciphers in use.

### nikola-j — 2026-11-24

**Wi-Fi join on the SuperMini antenna (2026-11-24, branch `c3txp`: 1a675014f, 797daa82f)**

Found on glass: Improv's join got "no answer". By hand, at the default 20 dBm both bench networks failed within ~1.25 s with reason 2 (`AUTH_EXPIRE`), then 201; after `txpower=8.5` both joined in 1–5 s. The known SuperMini antenna mismatch.

The kernel's driver (`native/moy_net/moy_wifi.c`, policy in `moy_net.h`) now steps the max TX power 20 → 15 → 8.5 dBm (and round to full) after a garbled handshake (2, 15, 204, 205), and remembers per network, in NVS, the power that got an address. Full power is always the first try with nothing remembered; a remembered power that fails a weak way (200, 201 or the handshake family) walks back up to full and is replaced by whatever works.

Measured on this C3 (image from `c3txp`, saved networks and the remembered power cleared first, Improv's join over the cable):

| | before | after |
|---|---|---|
| Improv join, Jovicic_RPT | fails (reason 2, then 201) | joined in 5.8 s, at 15 dBm; RESULT carries the URL |
| Improv join, Jovicic | fails (reason 2, then 201) | joined in 7.0 s, at 15 dBm; RESULT carries the URL |
| boot rejoin, Jovicic, power remembered | n/a | joined 2.4 s after the boot line, 5 of 5 boots |

One boot on the first cut of the change failed its 15 s window: a remembered 15 dBm failed, the walk went back to full, and full answered 201, which then held at full. Full now steps on 201/200 too while the join is searching (the network needed less before, or this join saw a garbled handshake), and a board that never needed less still stays at full. Pinned in `tests/test_wifi_txpower.py`.

### nikola-j — 2026-11-24

**C3 Zero internal RAM: the survey and five levers (2026-11-24, branch `c3ram`: 30744e9d7, e748d7526, 4b83d726f, ce01d355a, f1d11daec)**

How it was measured: a temporary probe in a debug image (not committed) printed the internal heap's free bytes, largest block and per-second low-water every second, and every 20 s each task's stack high-water mark and the heap's block map. Its stack and table are static (4.6 KB of .bss), so every free figure below is about 4.6 KB lower than the same image without it. One session per image, the image flashed first: boot and idle serving on `Jovicic` (30 s), headless Chrome booting the console through the loader plus 10 GETs of `/` and `/sync` (75 s), then over the REPL (the serve loop stopped, its C state kept) two https fetches back to back (moybyte-org.github.io/carts/index.json, 22,373 B; the release's carts-c3_zero.json through github.com's redirect, 46,419 B) and the store's `official` check. The TLS half needs a CA bundle, which the base image lacks (every https fetch failed ETLS 93), so the "before" image carries ESP-IDF's common bundle.

Not measured: an SSH pty session, the live socket and the page's Get Carts. All three are sealed behind the board's password: the board had none when I started, and the permission system refused my writing a bench password onto it. Later another worker set one (unknown to me), so the last run (V6) had the SSH server up and saw one SSH login from this machine during its boot phase; those figures are below.

### Static (the base image, origin/land f0e406639, no probe, no bundle)

D/IRAM used 106,930 of 321,296 B.

| section | bytes | biggest |
|---|---|---|
| IRAM .text | 68,282 | FreeRTOS 9,386; spi_flash 8,952 (must stay); MicroPython's VM 8,200 (vm.c 5,876, runtime.c 1,426, map.c 694: mpconfigport.h's IRAM_ATTR wraps); esp_hw_support 7,230; hal 6,918; heap 5,202; phy 4,464; ringbuf 2,872; newlib 2,742; uart 1,804 |
| .bss | 27,144 | net80211 7,763; lwip 3,790; moybyte's own C 3,179 (improv 786, vmq 545, evq 540); libmain 2,627 (mpstate 1,232); freertos 2,240; mdns 1,910; wpa_supplicant 1,359; pp 1,270 |
| .data | 11,504 | spi_flash 3,252 (the flash chip drivers); pp 2,644; phy 1,315; net80211 938 |

### Runtime, before (V0: base + common CA bundle + probe), biggest first

Free internal at idle serving 75.3 KB, largest block 65.5 KB.

| consumer | bytes | note |
|---|---|---|
| Python heap | 67,584 | a 32 KB first area and a 34.8 KB area grown before WiFi started; 63.9 KB usable, 39 KB used at idle, 25 KB free; it can never grow again while serving: free (75 KB) is under MOYBYTE_GC_SPLIT_RESERVE (100 KB), so `max new split` is 0 |
| mp_task stack | 16,384 | high-water 4,744 used (sampled every 20 s, so a TLS handshake's peak on this task may be missed) |
| WiFi static RX buffers | 16,640 | 10 x 1,664 |
| other blocks of 1.5 KB and up | ~52,000 | 9,216; 8,192 x2 (one is the kernel log ring, MOY_LOG_BYTES); 6,144; 4,608; 4,352 x3; 4,096; 2,304 x2; 2,176; 1,728. A heap trace by caller needs CONFIG_ESP_SYSTEM_USE_FRAME_POINTER on RISC-V, which grows the image past its slot, so these stay unattributed by caller |
| task stacks (system) | 20,800 | wifi (used ~2.2 KB), mdns 4,096 (used 1,076), esp_timer 3,584 (444), tiT 3,072 (940), sys_evt 2,304 (552), timer service 2,048 (268), idle 1,536 (228) |
| blocks under 1 KB | 24,800 | 149 of up to 64 B (3.2 KB), 72 up to 256 B (8.0 KB), 25 up to 1 KB (13.6 KB) |
| SSH server, no session (V6) | ~28,000 | free at idle 104.4 KB -> 76.3 KB once a password starts it; moy_ssh used 4,772 of 10,240, the face 2,912 of 12,288 |

Transients, before:

| event | low-water | cost |
|---|---|---|
| Chrome page load through the loader | 60.3 KB | ~15 KB; `/` median 63 ms, `/sync` 26 ms |
| two https fetches | **3.0 KB** | ~72 KB at the handshake: one fetch alone takes the heap to within 3 KB of empty |
| the store's `official` check | fails | "Not enough memory free to unpack it": a Python MemoryError, not TLS (below) |

Config: WiFi STATIC_RX 10, DYNAMIC_RX 32, DYNAMIC_TX 32, RX_BA_WIN 6, MGMT_SBUF 32; lwIP TCP WND/SND 5,760, MSS 1,440, 10 sockets, IPv6 on; mbedTLS IN 16,384 / OUT 4,096 static per connection, peer certificate kept, DTLS on (MicroPython's base), no dynamic buffers.

### The levers, each against the same session

| image | idle free | idle largest | page low-water | TLS low-water | TLS largest (min) | image bytes (probe build) |
|---|---|---|---|---|---|---|
| V0 before | 75.3 KB | 65.5 KB | 60.3 KB | 3.0 KB | 3.6 KB | 1,872,112 |
| V1 IRAM to flash (FreeRTOS, heap, ringbuf, libc locks) | 91.8 KB | 77.8 KB | 78.3 KB | 20.8 KB | 15.9 KB | 1,868,960 |
| V2 + mbedTLS dynamic buffers, no kept peer cert, DTLS off | 91.8 KB | 77.8 KB | 78.3 KB | 42.9 KB | 45.1 KB | 1,862,976 |
| V3 + WiFi static RX 10 -> 4 | 101.4 KB | 94.2 KB | 87.9 KB | 51.3 KB | 53.2 KB | 1,862,976 |
| V4 + stacks (esp_timer 2,560, timer svc 1,536, idle 1,024, mdns 3,072) | 104.4 KB | 94.2 KB | 91.9 KB | 55.8 KB | 49.2 KB | 1,862,976 |
| V5 + the custom CA bundle in place of the common one | 104.4 KB | 94.2 KB | 90.5 KB | 55.5 KB | 55.3 KB | 1,848,544 |

- Throughput held: the 46 KB https read 488 / 318 / 328 / 354 / 360 ms (V1..V5), `/` median 72 / 69 / 61 / 65 / 70 ms, `/sync` 35 / 33 / 31 / 29 / 26 ms.
- Stack high-water after V4: esp_timer 2,148 B spare of 2,560, timer service 1,268 of 1,536, idle 796 of 1,024, mdns 1,992 of 3,072.
- Static D/IRAM, final clean image: 92,714 B (from 106,930).
- **Image after, clean build: 1,844,976 B of 1,900,544, 55,568 B headroom** (the base had 53,360 with no bundle). The custom bundle costs about 7 KB over none; ESP-IDF's common one cost about 21 KB. No partition split needed.

### Concurrency

- Before: idle 75 KB free; one https fetch costs ~72 KB at its handshake, so a fetch beside the SSH server (~28 KB) cannot fit, and an SSH session left ~13 KB (PR #274).
- After: idle 104 KB free; a fetch's handshake costs ~49 KB. V6 (the SSH server up, a password set by another worker) held the webhost, the SSH server, one SSH login, a Chrome page load and both https fetches: low-water 24.3 KB through the boot phase with the login, 28.1 KB through the fetches.

### The SSH baselines to beat (#41's last comment, PR #274's sizes)

The shell runner's stack 12 KB, peaking at ~5 KB; the session arena 12 KB, peaking at 4.2 KB; the largest free block at rest ~100-112 KB, so a 128 KB arena is impossible; with SSH open ~17 KB free for `ssh host CMD` and ~13 KB interactive with Dropbear's 2 KB window; the 8 KB window failed `m_malloc` at the first key; SFTP with 4 KB requests fails even with no shell; `MOYBYTE_GC_GROW_MAX` at 16 KB made the boot's release fetch raise MemoryError. The levers here add ~29 KB of free heap at rest and ~29 KB to the largest block, before #274's sizes land; `MOY_SH_RUN_STACK` and the session arena (about 5 KB used of 12 KB each) are the next stack-audit candidates once #274 is on dev and an SSH session can be measured.

### What is still in the way

- **Get Carts' check fails in every variant** with "Not enough memory free to unpack it". It is the Python heap: the check reads each index whole into a growing `bytearray` (`cart_index.Fetch`), then `json` parses it, inside a 63.9 KB heap with 21-25 KB free that cannot grow while internal free sits under the 100 KB reserve. V6 lowered the reserve to 64 KB: still failing (not committed). The fix is the read, not RAM: stream the index into its parse, or read it into a C-side buffer.
- Not taken: mp_task's 16 KB stack (its peak during a TLS handshake, which runs on it, is not sampled yet); MicroPython's VM in IRAM (8.2 KB, a port patch: the `MICROPY_WRAP_*` IRAM_ATTR defines); IPv6 off; the editor's buffer and a small-block zone (#276's levers 1 and 3: need an SSH session to measure).

### jovan-vuceljic — 2026-11-24

I'll take lever 1, the editor's buffer. First the cheap fix: read the file straight into the gap's tail. Then the block list, so `edit` and `vi` never need one large contiguous allocation (open, grow, save and vi's undo). It builds on #274's vi, so it starts from that branch until #274 lands.

I can open an SSH session on a C3 here, so once it's ready I'll measure on `c3ram` + #274 + the new buffer under a pty session: free and largest block, and whether `edit`/`vi` open a 4, 8 and 16 KB file. The numbers will go here.

### jovan-vuceljic — 2026-11-25

**Lever 1 measured on the C3 Zero under an SSH session (2026-11-25)**

Setup:
- One board and one store. Both images were built from dev at aa6a94474 (#274 and `c3ram` in it) and flashed by cable.
- WiFi up, the webhost serving, and one interactive (pty) SSH session.
- **Before** is dev as it is. **After** adds branch `editor-buffer`: the editor's text in 1 KB blocks, and the store reading and publishing a file in pieces (PR to follow).
- The test files are made of 64-byte lines.

| | dev (before) | + `editor-buffer` (after) |
|---|---|---|
| image headroom | 36,864 B | 34,336 B |
| internal free, with a session open (`free`) | ~40 KB | ~38–40 KB |
| `vi` opens 4 KB | yes | yes |
| `vi` opens 8 KB | `out of memory` | yes |
| `vi` opens 16 KB | `Not enough space` | yes |
| `edit` opens 4 KB | yes | yes |
| `edit` opens 8 KB | `out of memory` | yes (typed a line and saved: 8,202 B) |
| `edit` opens 16 KB | `Not enough space` | yes (typed and saved: 16,385 B) |
| `vi`: `dd` then `u`, then `:w` to a new file | 4 KB: restored | 4 KB and 8 KB: restored; 16 KB: "nothing to undo" |

- **The 16 KB undo:** vi's undo step is a second copy of the text, and two 16 KB copies don't fit beside the session. The change stands, as with the old buffer.
- **The free figure:** with `c3ram` a session has ~38–40 KB of internal free, against ~13 KB in #274's measurement. That is why 4 KB already opened before this change.
- **Not measured:** the largest free block (`free` shows totals only).

### nikola-j — 2026-11-25

## C3 Zero on glass after batch 3 (dev aa6a94474), and #286's text tools

Bench: the C3 Zero on WiFi with the webhost serving. SSH runs only while a password is set, so the "idle" numbers below are given both with and without the SSH server. The heap numbers come from a measurement image that is not committed: a hidden `hwm` shell builtin (face stack high-water, mp_task stack high-water, the session arena's peak, and the internal heap's free / largest / local low-water) and a `ZHEAP` serial line every 2 s from the store host's loop.

### Board pass (`tools/board.py pass c3_zero tdeck`, image aa6a9447)

| board | passed | skipped | failed |
|---|---|---|---|
| c3_zero | 9 | 9 (the XIAO's half) | 1: `test_the_tdeck_atan2_is_the_wasm_s`, a strict xfail that now passes (64 of 64 agree) |
| tdeck | 110 | 1 | 1: `test_a_field_reads_the_matrix_and_mic_cancels_it` (`settings_layer.typing()` False), unrelated to the C3 |

The first run errored all five browser tests because port 8321 was serving another worktree's pack. I rebuilt with `MOYBYTE_WEB_MIRRORS` on port 8331, and those tests then passed. C3 perf record: improv join 9.5 s, page root 78 ms, `/sync` 61 ms, reload boot 1.77 s, live echo median 13.9 ms (p90 142 ms over 30 beats).

### Internal heap (free / largest block)

| state | free | largest | low-water |
|---|---|---|---|
| idle, no password (no SSH server) | 110 KB | 100 KB | |
| idle, SSH server up | 84.9 KB | 77.8 KB | |
| idle after any page visit (sign-in) | 69.0 KB | 49 KB | stays: the fetch worker's 6 KB stack and more are kept |
| `ssh host CMD` | 40.5-41.8 KB | 26-30 KB | 38.2 KB |
| interactive SSH session | 37.7 KB | 26.6 KB | 26.9 KB (`ls /`) |
| live socket open (page) | 68-72 KB | 25-30 KB | |
| live socket + interactive SSH | 28.7 KB | 13.3 KB | 16.2 KB |
| match vs T-Deck, Brick Siege Lua | ≥ 53.8 KB | ≥ 45 KB | |
| match vs T-Deck, Brick Siege | ≥ 58 KB | ≥ 38.9 KB | |
| Get Carts install (release shelf, Bullet Storm 15 KB) | 29.2 KB | 13.3 KB | 11.05 KB |
| Get Carts install (carts shelf, Moy Mesh, after the fix below) | 25.4 KB | 7.4 KB | 7.25 KB |

Interactive SSH has about 37 KB free, against #41's 13 KB before the levers. With the socket open (no SSH) the heap is 58 KB free / 50 KB largest in the pass's live test, against 33-34 / 23-24 KB before. Python heap: 24.4 KB free at idle (after a collect), 10.6 KB at the install's low.

### Match against the T-Deck (stall ticks / stalls, page | T-Deck)

| cart | plain dev image | measurement image* | before (pre-levers) |
|---|---|---|---|
| Brick Siege Lua | (cart not on the store) | 111/319 \| 74/323 | 198/1374 \| 179/1336 |
| Brick Siege | 255/655 \| 159/518 | 162/395 \| 40/269 | 265/747 \| 160/612 |

\* The measurement image runs a `gc.collect` 5 times a second, so its stall counts are not the plain image's. No desync in any run, 18 world checks each.

### Get Carts end to end (page in headless Chrome, signed in)

- Release shelf: Bullet Storm installed (about 20 s), then was removed again through the page.
- moybyte-org/carts shelf: every install failed with "Not enough memory free to unpack it" and **leaked about 43 KB of internal heap** (72.7 KB free with the page open before, 35.2 KB after, then 40.9 KB 10 min later; the next SSH exec was refused).
  - Cause, the leak: `EntryRead` and `Fetch` closed their response only on an `InstallError`, and `OfficialCarts._end` dropped the fetch without closing it, so a `MemoryError` left the transport's request (socket and TLS buffers) held.
  - Cause, the failure: `_Scan` captured every index entry whole, doubling its buffer. The shelf's index is indented, and Doom's and Jet Teapot's entries are 6-7 KB, so reading past Doom needed an 8 KB allocation next to the 4 KB one.
  - Fixed on `c3glass` (c096be2c5, 5e951adf0). The reads close on any exception. An entry whose own `folder` names another cart stops being captured once it fills the buffer. Indentation is never held, the buffer grows by what is needed, and the entry asked for is parsed in place.
  - Result on glass: Moy Mesh now downloads, and the install prompt's consent check then refuses it ("can't be installed on this console": no LoRa radio). A failed install now leaves the idle heap where it was (69.0 KB before, 68.8 KB after).
  - Still failing: Jet Teapot's 6.4 KB entry runs the Python heap out beside a page's session. The board model needs about 22 KB free for that entry read alone; it needed more than 26 KB before.
- mp_task's stack during these https installs peaked at **5,864 B of 16,384** (high-water free 10,520 B), against 4,744 B before any TLS.

### The shell's slack: none to take

- `MOY_SH_RUN_STACK` and `MOY_SH_ARENA` are not allocated on the Zero at all: no serial session, cron, at or screens run there. What the C3 holds is the SSH face: `FACE_STACK` 12 KB, made when the server starts and kept, and the face's 12 KB `ARENA` per session. They run the same shell, so they are sized together.
- With today's commands, the face stack peaked at 5,388 B (the 1,500-line loop, grep, sort/uniq pipelines, `edit`/`vi`/`top`). The session arena peaked at 5.5-5.9 KB, and at 8.86 KB with a 480-byte variable and a shell function.
- **On #286's branch (59de26a52), `find` over a deep tree overflows the 12 KB face stack and resets the board** ("A stack overflow in task moy_tty has been detected"). It takes about 176 B of stack per folder level: 11 levels used 7.45 KB, 31 levels left 1.3 KB, and 51 levels crashed. The store held 224 levels (8 KB of littlefs per folder), and the path buffer allows about 250, so the 24 KB stack on the consoles overflows too, at roughly 100 levels. `du` recurses the same way (`du_at`).
- So the worst case is not bounded by any stack size. Keep 12 KB, and bound `find_at`/`du_at` (a depth cap, or an explicit stack) in #286 before it lands.
- The arena's 8.9 KB peak leaves 3 KB, so it stays 12 KB.

### Other findings

- `edit` and `vi` open a 550 B file beside an SSH session and save it; `top` runs. `edit` on an 8 KB file says "out of memory" (lever 1, already taken).
- **A shell file write stops at 8 KB on the C3**: `echo` or `cat` into a file fails with "I/O error" at 8,159-8,163 B. The file is buffered whole (`moy_sh_sys.c`, `buf_add`), and growing it to 16 KB needs a contiguous block the heap does not have while a session runs. Pipelines through `tr` hit the same ceiling.
- After any page visit about 16 KB of internal heap stays held: `moy_fetch`'s worker task (6 KB stack, kept after first use) and more. That is the next lever for idle RAM.

### nikola-j — 2026-11-25

**C3 Zero: where the idle heap goes in the minute after a boot (2026-11-25, branch `c3boot` on `c3mem`, fa3ff21ba)**

PR #305 found the C3's internal heap falling from ~82.4 KB free at boot to ~74.7 KB 60 s later with no page visit. There was a page visit. Four headless Chromes leaked by killed browsershot runs (the oldest 4 h 44 min old, parents gone) each held `http://192.168.1.163/?handheld=1&dev=1`. With `?dev=1` the page polls `/stamp` every 400 ms (`page_tail.js`), which makes a new TCP connection each time. The board's own image takes nothing after its boot.

**Method.** A temporary probe image (not committed) ran a static-stack task printing the internal heap's free and largest block every second. It printed task stacks every 30 s and, at 10/20/30/50/60/90/120/180/300 s, the heap's block map (`heap_caps_walk`). It also ran an alloc/free hook (`CONFIG_HEAP_USE_HOOKS`) that records the task behind every block allocated after t = 4 s and still live. One run also printed lwIP's TCP PCB lists. The probe's statics lower every probe figure by its own size (~11 KB, or ~5 KB for the small hook-only probe). `CONFIG_HEAP_TASK_TRACKING` was tried first and dropped: it allocates a record per allocation from the biggest region and floods the log when that fails.

**What the TCP list showed.** From t = 3 s to the end of the run, about 2.5 connections a second to port 80 came from 192.168.1.208 (this machine). The four Chromes' DevTools lists name the C3 page with `dev=1`. They answer every boot within a few seconds.

**Blocks allocated after boot and still live**, by the hook (two runs, bench password set so SSH is up):

| at | task | bytes | what |
|---|---|---|---|
| 120 s, 300 s | tiT | 2,496 | 12 × 208 B: lwIP's TCP PCBs, the visitor's connections active or in TIME_WAIT. `CONFIG_LWIP_MAX_ACTIVE_TCP=12` caps it; they drain 2×MSL (120 s) after the polling stops |
| 120 s, 300 s | moy_ssh | 112 | |
| 20 s, 60 s (transient) | tiT | 10–19 KB | the in-flight requests' pbufs (4–9 × 1,532 B), plus 352/200/196/192 B per connection |
| — | mp_task, wifi, mdns, sys_evt, esp_timer | 0 | no Python heap growth (gc free 23.6 KB at boot and after); nothing left by SNTP, mDNS or DNS after the serving line |

**The boot's own network work after the serving line: none.** The C3 is a factory image, so `SlotHealth._confirm` returns `mark_valid()`'s False. `confirm_when_serving` never returns True, and the serving loop never queues `boot_check_once`. So there is no OTA manifest check at boot: no TLS, no PSA/DRBG state and no CA-bundle parse. The add-on step is None because the console is online (`console_online`). SNTP and mDNS start in `connect()`, before the serving line, so they are part of the "at boot" figure, not the drop.

**Probe time series** (free KB, probe-lowered): no password 99.2 at t = 3 s, then 96.7 from 20 s to 300 s. Password 71.1, then 68.7. Small probe 76.0, then 70.0–74.1 at 300 s. The sawtooth is the visitor's in-flight requests. The step down from boot is the 12 PCBs.

**The clean image, #305's method** (raw REPL after a collect, a fresh boot per reading, bench password, the four Chromes still polling), free / largest KB:

| boot | at boot | 60 s | 5 min |
|---|---|---|---|
| 1 | 82.6 / 73.7 | 72.6 / 63.5 | 72.6 / 65.5 |
| 2 | 84.8 / 77.8 | 74.7 / 63.5 | 70.7 / 63.5 |
| 3 | 78.3 / 69.6 | 72.6 / 65.5 | 72.6 / 65.5 |

The "at boot" read comes 0.9 s after the serving line, before the page's first reconnect lands. A later read catches the 12 PCBs plus whatever request is in flight. On the 11 KB probe image the same method gave 61.2 → 58.9 KB, so the step is the visitor's, not the image's.

**Fixed (ours):** fa3ff21ba. browsershot's Chrome is exec'd through `setpriv --pdeathsig KILL`, so it dies with the node run that started it. A caller's timeout (SIGKILL) or the Zero suite's `proc.kill()` no longer leaves a page polling a board. `tests/test_web_persist_e2e.py` (9 e2e tests) passes. Checked by SIGKILLing node mid-run: Chrome went with it.

**Not ours, left alone:** lwIP holding a PCB for 2×MSL after the board closes a connection. Under a polling client that is at most 12 × 208 B, so the pool's cap bounds it. The Wi-Fi driver's sawtooth is from the visitor's traffic.

**Left:** the four orphaned Chromes (pids 346113, 691887, 908745, 1070580; profiles `/tmp/moy-browsershot-{36909,43115,38717,38197}`) are still running; I was not allowed to kill them. Once they are gone, a clean idle read should show no step after boot beyond the PCBs draining. A `?dev=1` page aimed at a board polls a `/stamp` the board answers 404, forever; the poller could stop on a 404, but that changes the page pack's digest, so it waits for a release.

### nikola-j — 2026-11-26

In flight (2026-11-26), please don't pick up: a worker is measuring the C3's internal RAM breakdown on the board (every task's stack and high-water mark, Wi-Fi's buffers, the Python heap) and starting the shell, the SSH listener and the radio ring only while needed, plus capping Wi-Fi's peak buffers. The table lands here as a comment.

### nikola-j — 2026-11-26

## Who holds the C3's internal RAM (2026-11-26, branch `c3ram` on 3199d855a)

Measured on the C3 Zero with a temporary trace image (not committed): a full `heap_caps_walk` of the internal heap, every task's stack and high-water mark (`uxTaskGetSystemState`), and a ring in `moy_kalloc` naming each native block's caller (resolved with addr2line). The trace image costs about 2 KB of .bss, so its free figures sit about 2 KB under a plain image's. Heap total 299,064 B in four regions.

### Lasting blocks (every state)

| holder | bytes | note |
|---|---:|---|
| Python heap (the one GC block) | 65,536 | |
| VM task `mp_task` stack | 16,384 | most used over the whole Zero suite: 6,312 |
| webhost (`moy_webhost.c` `ensure`) | 23,627 | chunk 8,222, head 4,097, io 4,100, b64 4,100, state 1,208 |
| sign-in state (`moy_wa_config`) | 8,088 | **the "unexplained 8 KB block"**: the keys, challenges, sessions and the keys file's text |
| OS log (`moy_log.c`) | 12,545 | ring 8,192, records 2,304 + 2,049 |
| kernel loop (`moy_loop_init`) | 2,296 | |
| loader page (`moy_page.c`) | 1,108 | |
| Wi-Fi driver | ~20,500 | 4 static RX buffers 4×1,664, a 4,608 and a 1,728 block, about 8 KB small |
| `wifi` stack | 6,144 | used 1,720 |
| `tiT` (lwIP) stack | 3,072 | used 936 |
| `mdns` stack | 3,072 | used 1,088 |
| `esp_timer` stack | 2,560 | used 448 |
| `sys_evt` stack | 2,304 | used 556 |
| `Tmr Svc` stack | 1,536 | used 268 |
| `IDLE` stack | 1,024 | used 292 |
| TCBs, 8 tasks | ~2,800 | |
| small blocks (lwIP, netif, NVS, FreeRTOS objects) | ~21,000 | |

### Per state (trace image, baseline code)

| state | free | largest | low-water | what it adds over the state above |
|---|---:|---:|---:|---|
| boot idle, no password | 109,116 | 98,304 | 105,076 | |
| page held (password set, signed in) | 67,884 | 47,104 | 45,836 | SSH server stack 10,240 (used 944) + globals 1,480; face task stack 12,288 (used 288); live bridge stack 4,096 (used 1,388) + its buffers 5,074 |
| page + Terminal | 38,540 | 29,696 | 23,000 | shell session's arena 12,304 + 1,480; face record 6,696; PAKE task stack 8,192 (used 3,108, gone 10 s after the sign-in) |
| https + Terminal (fast console) | 56,100 | 25,600 | 12,732 | door task stack 4,096 (used 2,588), door state 2,304, PUMP 2,048, two connections' mbedTLS contexts |

The radio's ring (`MOY_LIVE_RING`, 2,048) appears only after a match.

### The fast console's 12 KB split (found and fixed)

After the door closed the free heap came back but the largest block did not. A walk before the door and after it closed showed exactly one new used block, 92 bytes, in the middle of the free run; its bytes are a FreeRTOS mutex, and a heap hook named `moy_tls` (the door's task) as its maker: ESP-IDF makes each crypto engine's lock at its first use and keeps it, and the door's first handshake was the bignum engine's first use. The station's first start now takes each lock once (`moy_wifi.c`, THE CRYPTO ENGINES' LOCKS); on the trace image the door test then ends with its largest block where it began (65,536 → 65,536, where three runs before the fix gave 65,536 → 53,248 each time). Where the lock lands depends on the heap at the first handshake: the plain baseline image's run below happened to keep its run whole.

### Levers, before and after (plain images, the C3 suite's own readings)

Before = 3199d855a, after = the branch's head; page held is three runs each.

| reading | before | after |
|---|---:|---:|
| idle free / largest (two boots) | 113,676 / 102,400; 113,600 / 106,496 | 117,952 / 106,496; 117,856 / 106,496 |
| page held free | 72,416–72,440 | 77,832–78,244 |
| page held largest | 51,200–55,296 | 59,392–63,488 |
| page held low-water | 50,276–50,556 | 58,872–60,552 |
| page + Terminal free / largest / low-water | 43,132 / 32,768 / 29,200 | 51,588 / 43,008 / 34,740 |
| https + Terminal low-water | 18,928 | 28,556 |
| door closed: largest before → after | 77,824 → 77,824 | 81,920 → 81,920 |
| page boot (socket arm), ms | 2,597, 2,544, 2,572 | 2,587, 2,523, 2,563 |
| https reload boot, ms | 3,515 | 3,602 |
| `/` served, median of 10, ms | 92 | 114 |
| `/sync` served, median of 10, ms | 63 | 73 |

Levers taken (one commit each): the VM stack 16 KB → 12 KB; the live bridge's stack 4 KB → 3 KB and the PAKE's 8 KB → 5 KB; Wi-Fi dynamic buffers 32 → 12 each way (bounds a burst's take at about 19 KB a way where it was about 51 KB); the radio's ring freed when a match ends; the crypto locks made at the station's start.

Levers measured and rejected:
- **The face task and the SSH server only while a session runs** (a 2 KB listener, each connection on its own 10 KB task, the face ending when nothing holds it): page held went to 90,260 free / 69,632 largest, but over the whole Zero suite the per-session stacks churned the heap: SSH sessions after the first few found no block for the shell (`moybyte: no shell`) or for the session's task (the connection reset at key exchange), and the soak lost 30 KB of its largest block by round 4. The C3's rule (a lasting block is made at start) stands; dropped.
- **The webhost's buffers per request** (about 20 KB of the 23.6 KB above): the same churn on every request; not tried.
- **CONFIG_ESP_COREDUMP_LOGS**: does not apply, the image has no core dump (`ESP_COREDUMP_ENABLE_TO_NONE`).
- **RX_BA_WIN under the static RX count**: Espressif's own minimum rank for the C3 keeps a window of 6 over 3 static buffers; kept at 6 over 4.
- **`tiT`, `wifi`, `sys_evt`, `mdns` stacks**: each under 1.8 KB used but under 1 KB to gain each, on tasks the IDF sizes for paths the suite does not reach; left.

`/` and `/sync` were each ten requests on one boot; the 22 ms and 10 ms differences are within what Wi-Fi gives between boots, but a Wi-Fi buffer cap is the lever that could cost serve time, so it is the one to back out first if a later A/B confirms them.

The two password-gated tests ran on the plain after image with the fixture's bench password: `test_the_page_signs_in_and_asks_on_its_live_socket_alone` passed three times out of three and `test_the_fast_console_runs_through_the_secure_door` passed (with `test_the_terminal_runs_on_the_page` and `test_root_and_what_it_names_are_served`). The store holds no password afterwards; `tls.der` and `tls.key` are kept.

### nikola-j — 2026-11-27

Batch 27 (648ac49f8, #349) keeps more of the C3's internal RAM free, and the fast console's heap now comes back whole. In the after-suite pass, internal free is 114 KiB idle and 72 KiB live, and the largest free block is 100 KiB idle and 64 KiB live. The numbers are in docs/perf/ledger.md.
