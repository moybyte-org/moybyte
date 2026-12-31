---
paths:
  - "firmware/**"
  - "device/**"
  - "native/**"
  - "tools/board.py"
  - "tools/board_*.py"
  - "tools/p4_*.py"
---

<!-- Boards: the constraints that hang one, and the decisions not to redo. -->

Each board dir's README is the authority on its hardware; the procedures —
ports, flash, push, reboot, screenshots — are the `on-glass` skill
(`tools/board.py`). What follows is what bites whoever touches `firmware/`,
`device/` or `native/`.

## One build system, six boards

- **The shared half of every `build.sh` is `tools/esp32_build_lib.sh`**: the
  toolchain and its self-heal, IDF components, native staging, the browser
  console's pack and the digest the image names (generated into the STAGED
  copy and `dist/` — a build never writes into `native/`), the
  OTA identity stamp from `device/moy_ota.py`, the frozen manifest and its
  fingerprint, the stale-sdkconfig guard, the #168 size guard, the hot C's
  64-bit helper guard (`tools/hot64.py`: a new `__divdi3` and kin in the
  raster, presenters, audio or frame loop fails the build), the static
  DRAM pin of a board that sets one (`[image] static_dram_max`, the C3's:
  `tools/image_ledger.py dram` fails an image over it, or under it by more
  than its slack until the pin is lowered), the P4s' limit on static code
  and data in SRAM (`SRAM_MAX` there: over it a build fails and names what
  grew) and, outside
  CI, the one ccache every checkout and worktree shares (`moybyte_ccache`). What stays per
  board is its patch ladder and its sdkconfig facts. **Every build runs in
  the board image** (the `board` stage of `tools/ci_image/Dockerfile`, entered
  by each `build.sh` itself through `tools/ci_image/board.sh`): ubuntu 26.04,
  Python 3.11, and ESP-IDF at the release and commit `tools/upstream_pins.env`
  names with every board's ESP-IDF patch applied (`moybyte_idf_patches` in
  `tools/esp32_idf_patches.sh`, the file the image is named for, so a lib
  edit leaves the image alone; a patcher of the ESP-IDF tree anywhere else
  fails `tests/test_ci_image.py`)
  and only the Xtensa and RISC-V compilers, CMake, Ninja and the ROM ELFs. No Docker fails
  the build; `MOYBYTE_BUILD_NATIVE=1` (preflight's `--native`) builds on the
  machine's own toolchain, and a board's `.build/` starts its configured trees
  again when it moves between the two (`moybyte_toolchain_guard`). Two
  image builds of one commit are byte-identical, every file in the board's
  `dist/`, on any machine and from a checkout at any path (`tools/repro_check.py BOARD` builds it twice from clean and
  compares; `--c6` adds the P4's C6 slave): the build's epoch is the commit's time (`SOURCE_DATE_EPOCH`,
  `moybyte_build_epoch`, which a beta's version is too) and a path under the
  tree compiles as a relative one (`-ffile-prefix-map`, in the staged
  `micropython.cmake`, the installer's project and the C6 slave's), the
  firmware's debug lines keep no columns (`-gno-column-info`: GCC stops
  tracking them past a source size, and the frozen content's moves with the
  tree's path), and the frozen manifests name their modules in byte order, never in a directory
  walk's, which differs between machines (`moybyte_frozen_files`). Builds
  clone mainline MicroPython at the tag the pin file names into the board's
  `.build/` (and, natively, ESP-IDF into the Waveshare P4's), and an
  oversized image, or one under its board's headroom floor (`[image]
  headroom_floor_kib` in board.toml), is a build FAILURE on every board. Every
  floor is 0 since 2026-11-07 (owner): with no users the slots are still ours
  to resize, so only the slot fit holds until the first release.
- **What crosses into an image is board.toml DATA** (#161), staged by
  `tools/board_config.py`: a denylist over every module under `runtime/`
  (each `[[deny]]` names a kind and a `why`; subfolders stage FLAT, one
  basename each, and a `host/` folder never stages), an allowlist over
  `device/*.py`, and a
  `[native.shared]` denylist over `native/` (a P4 board also declares
  `[native.p4]`). A new shared module reaches every board by default; staying
  off one is a written decision. The headless Zero inverts the runtime default
  (`strategy = "allowlist"`, one group per capability), and which shape a board
  uses is declared (`board_config.shared_strategy`) and pinned both ways. `make board-modules BOARD=...` answers
  what crosses; `tests/test_staging_closure.py` derives every frozen set.
- **The stager prunes untracked files** from the gitignored `modules/` tree the
  freeze takes whole, so a new board module is `git add`ed (and whitelisted in
  `.gitignore`) before its first build.
- **A board's sdkconfig facts are DATA the build reads**:
  `boards/<BOARD>/sdkconfig.board`, prose and all, and nothing restates it.
  `moybyte_sdkconfig_guard` stamps the fragment, `mpconfigboard.cmake` and
  `MPY_TAG` (so a deleted line counts), and only on a matching stamp greps the
  generated config — where a missing option means Kconfig REFUSED it, reported
  and fatal under `CI`/`MOYBYTE_REQUIRE_SDKCONFIG`. It caught
  `CONFIG_BT_CTRL_BLE_ADV_REPORT_FLOW_CTRL_NUM=20` below IDF's `range 50 1000`
  on both S3s (now 50), after `082fb9e` had twice fed the old guard a
  hand-typed subset. A disable (`CONFIG_X=` or `CONFIG_X=n`) is fingerprinted,
  never grepped: a disabled bool renders "is not set" and a hidden choice
  member is absent from a generated config, so a grep false-alarms (the `=n`
  spelling joined 2026-08-25, after `CONFIG_BT_HCI_LOG_DEBUG_EN=n` failed every
  CI P4 build while local builds only warned). Full codegen of the fragment is DECLINED
  (`docs/board_ports_2026-08.md`).
- **Flash and serial facts are board.toml data too**: `[flash]`/`[monitor]`
  (image, offset, baud, the otadata region erased FIRST so a board that has
  taken an OTA boots the slot just written, the reset strategy — the T-Deck
  declares `usb_reset` — and the flasher stub — the Waveshare P4 declares the
  second-generation one) for `tools/board_flash.py`; `[serial]` (the line state
  at open, `attach_only`, the `py` chunk, the `recv` window and, on the
  Waveshare P4, the `recv_baud` its payload crosses at) for `P4Board` and
  `tools/push_cart.py`. No tool restates them, and a board's Makefile targets
  are three lines over them.
- **The frame loop is the kernel's** (`native/moy_kernel/moy_loop.c`,
  #224): inputs → dev channel → idle ladder → pointer → present → the three
  console upcalls → backlight gate → pump tail → tail → pace → account, once,
  pinned by `tests/test_moy_loop.py` and the loop trace. A board's
  `run_desktop` builds its hardware and hands the console over
  (`Desktop.run` registers the upcalls and returns); the VM service runs the
  loop as its task's outermost frame. Every touch driver's no-news contract (hold / stale-mark / bound)
  and mapping is one copy in `native/moy_input/moy_touch.c`.
- **Never reset ONE patched file in a board's `.build/micropython` by hand.**
  `moybyte_patch_native_code_free` patches the esp32 port's `main.c` and
  `mpconfigport.h` as one unit and keys "already applied" on the header; a
  `git checkout` of the header alone (2026-09-23) left `main.c` patched, a
  `.rej` behind, and the build stopped before REPR_C re-applied. Reset the two
  together, delete any `.rej`, rebuild: every patcher is idempotent from stock.
- **`MPY_TAG` is a property of the tree, checked every build.** Each `build.sh`
  (and `make unix-micropython`) runs `tools/mpy_tree.sh`: a tree at another
  commit than the tag's is reset to stock at the tag (patches gone, the
  patchers re-apply them), so is one other patchers (`tools/patch_*.py`) than
  this tree's last patched, and a tag it cannot get fails the build. Same tag
  and patchers: a silent no-op, patches and objects kept.
- **The tag and the ESP-IDF release are named once, in
  `tools/upstream_pins.env`.** The build lib, the web runner's `build.sh`, the
  Makefile and CI read it, and `tests/test_upstream_pins.py` fails a build
  script or workflow that spells a release. CI's board builds then run
  `tools/patch_check.py`, which tries every `patches/*.patch` with `git apply
  --check --cached` against the pinned trees' indexes; a bump runs it first.
- **A build runs in a worktree, never the main checkout.** The main
  checkout's `dist/` and board `.build/` trees are the images every other
  session flashes, and a build there overwrites them (it happened twice before
  2026-10-03). `tools/worktree.py new NAME` makes a worktree that builds as it
  is: its own MicroPython trees, local clones of the main checkout's, over the
  one shared ESP-IDF, and its own browser console, whose digest every image
  names (an image built with none fails the suites' add-on check).
  `tools/board.py pass` and `flash` refuse a main checkout that worktrees hang
  off without `--main`; a clone with no worktree (a contributor's) builds where
  it is.
- **A flash writes this checkout's image or says whose it is.** An image not
  built from HEAD is refused before the port opens (`--image-of COMMIT` names
  it, an old release's too), and one that would replace a Moybyte board's
  partition table before anything is erased (`--new-table`):
  `tools/board_flash.py`, THE IMAGE IS THIS CHECKOUT'S.
- **Every ESP32 build checks out micropython's tinyusb fork from the component
  manager's one git cache** (`~/.cache/Espressif/ComponentManager`) while it
  configures, so two builds configuring at the same moment race on its
  `index.lock`: "Unable to create index.lock: File exists" (two P4s
  2026-09-22, the T-Deck and a P4 2026-10-03), and a retry passes. So every
  build holds one machine-wide flock while it configures and lets go at its
  first compiled step (`moybyte_configure_lock` in `tools/esp32_build_lib.sh`):
  the compiles of two builds overlap, their configures never do, and
  `tools/board.py pass` still runs a build that lost the race again.

## Settled

- **The lvgl_micropython fork is DELETED (2026-08-17).** The mainline port
  measured faster on the Bench referee — the gap was the console floor, not the
  raster (numbers in #66) — and is the only build whose serial dev channel
  works; the fork's `MOYBYTE_REPL=jtag` mode, with its three bugs fixed, printed
  but never took input on identical config and symbols. A recorded verdict, not
  a TODO. LVGL went with it: `native/moy_lcd` under the kernel's banded compositor
  (`native/moy_glass`) is the only panel driver, and what was never board-specific lives at the root
  (`native/`, `patches/`, `device/`). The MicroPython console is the only
  firmware; the Arduino smoke firmware and the LVGL `.moyproj` boot path are in
  git history.
- **Do NOT use the USB product id as the T-Deck's RX tell**: `303a:1001` IS
  the working arrangement (USB-Serial/JTAG as the primary console), and CDC's
  `303a:4001` is the one without input. The board's README tells the
  three-part fix.
- The P4's PPA verdicts: it only helps UPSCALE composites (a 1:1 full-screen
  copy is the same CPU or PPA, PSRAM-bound against the scan-out; the AXI
  GDMA, `moy_ppa.copy`, moves whole rows at about twice either, which is what
  `copy_last` and a full-screen window's stamp take; the 2D-DMA,
  `moy_ppa.fbcpy` (esp_lcd's `esp_async_fbcpy`), moves a block inside a
  framebuffer's stride as one transfer, which is what `shift_last` takes,
  queued, its destination rows the CPU's again only after its fence), and FILLS, which skip
  the write-allocate read (cls, a big rect, an rrect's middle rows); sprite
  BATCHING on it is a dead end (~10× worse than `spr_batch`: per-op submit
  dwarfs a tiny blit); its scaler is fixed BILINEAR in silicon, so pixel art
  goes through Settings → Game picture, Sharp (`moy_ppa_k_crisp`, a banded SRAM
  bounce byte-exact against the CPU kernel, #204), one choice in one C body
  for the canvas, the rotated paint route and the kernel's front
  (`native/moy_glass/moy_present_game.c`). The triple framebuffer
  shipped; the double game canvas was built, measured and REVERTED (`26e1f9f` —
  the game fence was already ~free and the retention memcpy cost more); #159's
  L2 cache 128→256 KB closed the game chapter (512 KB leaves too little
  internal SRAM: `docs/perf/levers.md`).
- **Do NOT give the S3 VM more internal SRAM**: lowering the floor 48 → 16 KB
  made the tick SLOWER (the drivers starve). The VM's win in internal memory is
  instruction placement (`MOY_HOT`); its allocator is a small-object pool
  (`native/moycore/README.md`).
- **Do NOT turn on `CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY` on the S3s**
  (A/B'd on both and declined, 2026-11-06, #246). ESP-IDF's own fragments then
  move the .bss of lwIP, wpa_supplicant, the WiFi driver's net80211 and pp and
  the BT host to PSRAM, which frees internal RAM at an idle desk, but the WiFi
  driver's start then takes more internal RAM than the move freed, for as
  long as the driver is up. A component's static scratch moves to PSRAM
  by a patch that allocates it while the component runs instead
  (`moybyte_patch_mdns_psram`, `tools/patch_mdns_psram.py`), or one that
  lives for good is made in PSRAM at the start (the TCP pcb slots,
  `tools/patch_lwip_pcb_pool.py`). The no-init option
  (`CONFIG_SPIRAM_ALLOW_NOINIT_SEG_EXTERNAL_MEMORY`) is no way round it:
  ESP-IDF refuses `CONFIG_SPIRAM_IGNORE_NOTFOUND` beside either option, and
  without it the WiFi and lwIP defaults turn to their PSRAM-only profile
  (static and cached TX buffers, no out-of-order pbufs), under which the
  T-Deck's BLE did not start beside WiFi (2026-11-28, `test_radio.py`).

## Hard constraints — each one hung or bricked a board

- **Line state at open is per board and OPPOSITE** (`[serial]`). The Waveshare
  P4's CH343 rests both lines LOW, and the open ORDER matters: the kernel raises
  both on open and pyserial lowers DTR first, and RTS-high-DTR-low is the
  auto-reset EN pulse — a plain open power-cycles the board into a 60 s boot.
  `P4Board` opens with DTR raised, drops RTS, then DTR (`1725d40`). Every other
  board's USB serial is on the SoC: open with both HIGH, because both LOW is a
  chip reset under the open handle, after which every read returns nothing,
  forever. The console boards among them are `attach_only`: never pulsed,
  reset through esptool.
- **On the S3 boards the Python heap and the C side share one 8 MB PSRAM**, and
  the Python heap grows by adding areas and gives one back only when a sweep
  finds it wholly empty, which one surviving object prevents
  (`docs/history/native_kernel_2026-09.md` §1.3). The stock step doubles the
  heap, so a 20 KB request a collect cannot place added a megabyte that stayed;
  `MOYBYTE_GC_GROW_MAX` (`moybyte_patch_gc_grow_step`) caps a growth, a bigger
  request still getting its own size: 512 KB on the S3s, and on the P4s the
  value each board's soak chose (#363), because every area lengthens every
  collection. A request of `MOYBYTE_GC_SOLO_MIN` (64 KB) or more grows an area
  of its own size that no smaller request is placed in
  (`moybyte_patch_gc_solo`), so the sweep after it dies frees it whole: a big
  transient late in a session gives its growth back (#389).
  A heap free only in pieces grows by a page on the S3s
  (`MOYBYTE_GC_GROW_GAP`, `docs/os_2026-11.md`), which takes no request under
  2 KB, and the collect a request
  makes keeps the empty area it fits (`moybyte_patch_gc_empty_area`): given
  back there, the same request grew it again at once.
  A block grown in place to its area's end keeps the collect inside the area
  (`moybyte_patch_gc_last_block`).
  Every area is a block of the PSRAM ledger's HEAP row, taken as 64 KB pages
  where it can be (`moybyte_patch_gc_ledger`; `native/moy_kernel/moy_mem.h`,
  THE HEAP; the design is `native/moy_kernel/memory_budget.md`), and a growth
  leaves the C side the board's reserve: `MOYBYTE_GC_SPLIT_KEEP` (1 MB on the
  S3s) at the desk, `MOYBYTE_GC_SPLIT_LENT` (1 MB) plus what a compiled or
  native cart's run has still to take of the need it reserved while it runs
  (`moy_mem.h`, THE RUNS), none at the P4s' desk; without it
  one fragmented allocation takes every byte and every big cart fails to load
  until a hard reset.
- **The WiFi radio is a LEASE (2026-09-07)**: off unless something holds it.
  The holds are the lease table's radio rows (`native/moy_kernel/moy_lease.h`,
  THE RADIO), and the station's power follows them in C
  (`native/moy_net/moy_net.h`, THE BOOK): the first holder powers the STA up
  and the last out powers it down (`esp_wifi_stop`), from whichever task
  changed the rows, which keeps the S3's WLAN-vs-LCD-DMA internal-RAM fight to
  when the network is needed. Python's `Spine.wifi_hold(tag, pid=None)`
  and `wifi_release(tag, pid=None)` take and drop rows of that table; a
  compiled program's http handle and the media service take theirs in C. The
  holders are `web` (released when the webhost's socket closes), `update` (taken before
  the hand-off releases `web`; the update screen lets it go on every way
  out, going home included, and on a failure or nothing to install,
  `update_ui._RESTS`), `settings` (the WIFI panel), `cart` (a run with
  the "network" permission), `link` (a match; taken before `link.start()`),
  `carts` (the Get Carts app while it fetches an index or a cart), `http`
  (an app's `moybyte.http` request while it runs: `runtime/system/dev_http.py`
  for a Python app, the kernel's http handle for a compiled one),
  `media` (the media service's run while a URL of its list may play, held
  under the run's own pid and let go by its end in C,
  `runtime/system/dev_media.py`), `ssh` (the SSH server while a password
  is set, `runtime/system/ssh_service.py`), `native` (a native command
  from its first socket to its end, `runtime/run/elf_run.py`) and `sh`
  (the shell's network commands while one runs: `ping`, `nslookup` and
  `ssh`, the last for its session's length, in C, `native/moy_sh/moy_sh_cmds.c`,
  which works with no VM, and `wifi scan` and `join`,
  `runtime/shell/sh_roles.py`; the one counted tag, each command letting go
  its own hold). `cart`,
  `http`, `media` and `native` are a process's (`console_spine.PROC_TAGS`):
  held under its pid in a lease row it owns, so its end (`moy_lease_sweep`)
  lets exactly its holds go and another process's survive.
  A new network consumer takes a tag and releases it on every way out, or the
  radio never goes off again — `tests/test_wifi.py`'s lease section is the
  guard and `state`'s `wifi_held` names the holders (a process's as
  `tag:pid`). On the consoles the
  station is the kernel's driver (`native/moy_net/moy_wifi.c`, reached through
  `device_wifi.kernel_wlan`; Python never constructs the port's `network.WLAN`),
  it outlives a soft reset, and a new VM puts it down unless the kernel's
  ESP-NOW link rides it. The Zeros use the same driver through `moy_net.wifi_*`
  (`device/zero_host.py`); WiFi is their only I/O.
- **The station's power save is the idle ladder's alone (2026-11-24, #256)**:
  `moy_wifi_on` starts every board's station with none, and the kernel's loop
  rests it (modem sleep) only while the ladder has the panel dark and no
  computer is signed in over SSH
  (`moy_wifi_rest`, `native/moy_net/moy_net.h`). No feature sets it: modem
  sleep holds a frame for the station until the next beacon, and each
  latency path that flipped it for itself (a match, the live socket) was a
  holder fighting the others. The tests' stations refuse a `pm`.
- **A process's devices are the kernel's handle table**
  (`native/moy_kernel/moy_dev.h`), answered on the calling program's own task:
  leases, pins (gpio, pins, uart, spi, i2c, pwm, adc), lora, mic, midi, http,
  usb, ble and media are C (`moy_dev.c`, `moy_dev_kinds.c`, media's
  `native/moy_media/moy_media_dev.c`); camera and net are Python
  (`runtime/system/dev_handles.py`).
- **The frame never waits on the radio (2026-11-06)**: on a P4 every
  `esp_wifi_*` call is a round trip to the C6, and a blocking scan, a join's
  poll or a link wait held the whole desk for seconds. The console asks and
  polls: `DeviceWifi.scan_poll()`/`join()`/`joined()` (Settings'
  wake), `CartNet.ready()` (Get Carts) and `dial()` (an http request, a
  stream), whose worker task waits for the link (`moy_net_dialing`, and a
  stream's `moy_net_await`); nothing reaches lwIP before the link is up
  (`moy_net_online`, moy_net.h's THE NETWORK'S GATE). A cart's
  `wifi.scan()`/`connect()` still waits: its own to spend. A shell command
  does not hold the frame either (2026-11-06): its run parks on the session's
  runner while a role command waits, stepped across the door a frame at a
  time (`native/moy_sh/moy_sh_board.h`, THE RUNNER).
- **On the T-Deck SD shares the SPI host with the display, and getting it wrong
  HANGS the board** — gray screen, dead USB, no panic (the P4 boards' and the
  Guition S3's cards have a host of their own, mounted by
  `device/card_store.py`, whose failed-mount `deinit()` is the teardown this
  board must never do, so it stays off the T-Deck). Every S3 card is the
  store's own volume (`native/moy_store/moy_card.c`: a FATFS over a C block
  device with the sector cache, `moy_store.card`), read through `moy_sd`:
  - nothing touches SD before the panel is up (#56): a pre-display mount
    re-runs `spi_bus_initialize()` and leaves the host claimed on a populated
    card (`PREFETCH_SD_BEFORE_DISPLAY=False`; carts load after init and fall
    back to the built-ins on any SD failure). `moybyte_sd` has one lifecycle;
  - after the panel is live, never `machine.SDCard`: live SD goes through the
    native `moy_sd` ATTACH (`sdspi_host_init_device`, no bus re-init), and
    `moybyte_sd.with_sd_live(fn)` mounts once and keeps the card RESIDENT —
    once resident a session is `fn()` and nothing else, not even an `import`
    (`test_the_resident_session_imports_nothing`);
  - never tear the SD device down between ops, never re-create a `Pin` on
    `TFT_CS`/`SD_CS` (driver-owned; park only the LoRa `RADIO_CS`), never flush
    the panel inside a session. `tests/test_moybyte_sd.py` pins which lifecycle
    touches which pin.
- **The Guition S3's TF card is on SPI3, the panel's QSPI on SPI2**, so
  `moy_runtime.tf_card` opens it with `moy_sd.up()` on host 2 (the bus
  initialised once, never torn down) and mounts the store's card volume over
  it under `device/card_store.py`, once at boot. Host 2 is SPI3; host 1 is the
  PANEL's SPI2 (as `machine.SDCard` slots, the numbers run opposite: slot 3 is
  the panel's and dies with `ESP_ERR_INVALID_STATE`). The store
  is `/sd/moybyte/carts` and its sibling documents `/sd/moybyte/*`; no card, a
  dead one or a filesystem the build cannot read all boot on the internal store
  (`/moy/carts`) with one line, and `card_store.STATUS` is the verdict; an
  unreadable filesystem, or a mounted card whose store then fails, also opens
  a desk dialog that says so (`card_store.WHY`). FAT12/16/32
  and exFAT both mount (`MICROPY_FATFS_EXFAT` in `mpconfigboard.h`, the T-Deck's
  too). The OTA directory and the BLE bond store stay internal. A card that
  answers with nothing readable gets the console's one question once the
  desktop is up (`runtime/system/card_format.py`), and only its Format
  formats; never format or erase a card from a tool or a test.
- **On the S3 boards a play frame can skip the root canvas.** The #190 fold
  (`native/moy_flush/moy_fold`, shared C: the latch, the fence and both boards'
  gathers) scales a small game canvas into the panel bands on the feeder,
  skipping the root composite and its read-back, and no bounce slot crosses
  into Python. A compiled cart's frame folds straight from the cart's memory
  (blit's palette or blit565's byte swap resolved per band), so no canvas holds
  it -- from the console's frame, or in C from the kernel's front, which
  takes a fullscreen compiled play with the VM up (`moy_glass.front`). A
  native game's frame takes the same road from its screen's slot, its
  colours little-endian as a cart's blit565 (`moy_screen_slot.h`). The
  game WINDOW is the Guition S3's alone — it needs a panel whose GRAM
  keeps the bezels. `moy_fold.h` is the authority.
- **The panel rules live in `native/moy_lcd`'s C**: DMA only from internal
  SRAM, only the first band carries a command (what "a full-screen flush must
  be a single `tx_color`" meant), and a band fits one SPI DMA transaction — a
  compile-time assert.
- **The T-Deck's input task is paced by the FRAME, never a timer alone.** The
  kernel's input task (`native/moy_input/moy_input_task.c`, core 0) owns every
  I2C0 transaction -- keyboard, GT911, the mode writes -- and runs one pass per
  `moy_input.kick()`, which the frame's tail calls after present, so a C3
  clock-stretch blocks that task and never the loop (#69). A frame past 30 ms
  gets passes of the task's own beside the kick's, so a tap shorter than the
  frame is read (`OWN_MS`). A timer in place of the kick
  would read keys the frame never merges; under Brick Siege on 2026-09-23 the
  thread this replaced read a key twice a second, and lockstep netplay shipped
  that stale mask. Every other board has the task too, for its long frames; one
  that does not say `MOY_INPUT_TASK` reads its controllers in the kick itself.
- **The T-Deck keyboard (a separate ESP32-C3) is read as its raw matrix on
  every surface**: a game reads the held key and its buttons, a text surface
  the press edges as typed bytes. Its ASCII mode is only for firmware that
  ignores `0x03` (or raw turned off), where the `0x04` revert drains — the
  README has the mechanism. **Mic is the console's key** (`start`,
  2026-10-18), seen only in the matrix (ASCII sends the idle byte for a bare
  Mic), inside a text field too, whose cancel is Mic+Backspace (owner,
  2026-12-07); which mode the keyboard is in is the input
  policy's, derived from the focused surface (`runtime/shell/input_policy.py`). Backspace is a
  plain key.
- **Serial reads are unreliable ACROSS a reset** on the SoC-USB boards: a reset
  removes the device node from under an open handle, and a reader that opens
  early sees nothing, which reads as a dead board. Attach after the boot
  settles (`tools/board.py X wait`).
- **A line written in a USB-Serial/JTAG board's first half second is not a
  line.** Before the console's ISR is up the bytes sit in the endpoint, and a
  close and reopen meanwhile delivers the host's line-state request as data:
  0x03, Ctrl-C to the boot, which put the T-Deck at the REPL (2026-10-02).
  `moybyte_patch_usj_rx_init` makes the console take them when it starts,
  `wait_for_desk` writes nothing to a board just reset until it has printed a
  line, and the dev channel reads bytes, so noise of 0x80 and up costs a line
  instead of parking the frame on a UTF-8 read.

## The P4 boards

- **`native/p4/` is the shared P4 silicon tier (2026-09-06)**: `moy_dsi`
  (parameterized by the board's `MOY_DSI_PANEL_*` define), `moy_ppa`,
  `moy_c6`, declared by a P4 board as a second `[native.p4]`
  source — never seen by the S3 scan — plus the kernel's DSI compositors
  (`native/moy_glass/moy_present.h`: `moy_glass.DsiCompositor` and
  `RotatedCompositor`, over the modules each board passes in), `device/p4_canvas.py` and
  `device/p4_desktop.py` over `device/desktop_spine.py`. The P4's silicon
  patches are `patches/p4_esp_lcd_dsi_underrun_hook.patch` behind
  `moybyte_patch_p4_dsi_underrun` and `patches/p4_ppa_srm_mb_order_bypass.patch`
  (the SRM deadlock a rotate with a sub-FIFO last unit hits) behind
  `moybyte_patch_p4_ppa_srm_mb_order`. Four more patch ESP-IDF v5.5.6 for
  a rev < v3 chip: `p4_coredump_dram_mapped_once.patch`
  (`moybyte_patch_p4_coredump_dram`), `p4_heap_low_sram_priority.patch`
  (`moybyte_patch_p4_heap_low_sram`: the low SRAM serves plain internal
  allocations first, or the high SRAM loses its large blocks),
  `p4_one_sram_region.patch` (`moybyte_patch_p4_one_sram_region`: the link
  uses the whole of its one SRAM region) and
  `p4_ppa_trans_context_internal_only.patch`
  (`moybyte_patch_p4_ppa_trans_context`). `p4_clk_switch_out_of_line.patch`
  (`moybyte_patch_p4_clk_switch`) keeps the startup CPU clock switch, which
  runs with the external memory cache suspended, an IRAM function of its own:
  inlined into flash-resident `esp_clk_init` it cache-faulted at the first
  boot step of a Guition P4 image, silently, every boot (2026-11-17), and the
  build refuses an image where it is inlined again.
  `p4_usb_host_fsls_only.patch` and `p4_usb_host_fsls_reset.patch`
  (`moybyte_patch_p4_usb_fsls_only`, the two boards with a USB host) run the
  high-speed OTG host at full speed at most, set at power-on and again as
  each port reset starts (the power-on's write did not hold through a
  replug): the controller has no split transactions, so a keyboard behind a
  high-speed hub is never reached. `p4_usb_hcd_buffer_flash.patch`
  (`moybyte_patch_p4_usb_hcd_buffer_flash`, the same two boards) moves the
  host controller's buffer fill and exec out of IRAM: their callers are flash
  code, so the placement only held internal SRAM.
  `p4_restart_idles_the_sdmmc_dma.patch` (`moybyte_patch_p4_restart_system`,
  every P4) brings the SDMMC host's DMA to idle before a restart resets it:
  a write burst cut there deadlocks the AXI interconnect's CPU port through
  every CPU reset, and both of the host's slots, the TF card and the C6,
  then fail. `native/moy_sd`'s boot check (THE AXI DEADLOCK) resets the chip
  through the LP watchdog when it finds one. Each is in `patches/`, and each
  patcher is in `tools/esp32_idf_patches.sh`. Status and numbers: #58, #202.
- **A native module runs in U-mode on a P4, and the boot PMP layout and the
  vectors are the kernel's** (`native/moy_elf/moy_umode.h`): both P4 boards
  build with `CONFIG_BOOTLOADER_REGION_PROTECTION_ENABLE=n` and
  `moy_u_layout` writes each core's PMP at start (IDF's PMA table as it is,
  the ROM locked in entry 15, nothing else locked: a locked entry binds U-mode
  too, and a P4 lock holds until reset, so the bootloader's own on core 0
  could never be undone). A board whose bootloader predates that (an OTA
  keeps the bootloader) refuses every module; a cable flash fixes it. The
  first module's load points both cores' `mtvt` and `mtvec` at
  `moy_umode.S`'s stubs, which hand every M-mode trap on to IDF's handler for
  its line. No IDF file is patched for it. A change to `vectors_clic.S`'s
  table (an IDF bump) makes every module refuse to load until the stubs
  follow it (`u_mtvt_want`). Kernel code inside a trap runs only after
  `moy_u_close`'s `mret`: an exception taken before the trap's `mret` (the
  lazy FPU enable is one) locks the core up with no panic, and the interrupt
  watchdog's reset is all that shows.
- **`moy_dsi` scans, it does not push**: DPI mode reads a PSRAM framebuffer
  continuously, so there is no per-frame flush (the P4 boards deny
  `moy_flush`). SD power, the C6's SDMMC slot, the 200 MHz PSRAM floor and the
  VFS shadowing rule (the internal store root is `/moy/carts`) are the
  Waveshare README's.
- **A TF card is the P4 boards' cart store when one mounts**
  (`device/card_store.py` over `p4_desktop.p4_card`: `moy_sd.up()`, the LDO4
  poke and then SDMMC slot 0 brought up once, never torn down (slot 1 is
  ESP-Hosted's), then the store's card volume `moy_store.card` with its read
  cache; FAT32 and exFAT, the latter being `MICROPY_FATFS_EXFAT` in each
  `mpconfigboard.h`). The store is
  `/sd/moybyte/carts` and its sibling documents `/sd/moybyte/*`; no card, a dead
  one or a filesystem the build cannot read all boot on the internal store with
  one line, and `card_store.STATUS` is the verdict (the desk dialog for the last
  two is the Guition S3's paragraph's). Settings' Use SD card off (every board
  with a slot, `device_util.card_on`) boots on the internal store without
  bringing the card up, and says nothing on the desk; the installer reads
  the same kept key and leaves the card alone too. An EMPTY slot surfaces as
  `moy_sd.up()`'s `card_init` error, named the way a failed mount is. The
  bring-up is native/moy_sd's C from each board's board.toml card row
  (`moy_sd.h`), which the kernel's recovery floor calls with no VM.
  The OTA directory and the BLE bond store stay internal. Only the console's
  question's Format formats a card (`runtime/system/card_format.py`).
- **A compiled cart's blit565 frame skips the game canvas**
  (`p4_canvas.present_frame`): the PPA scales it from the cart's memory, or
  from the GDMA snapshot every frame takes into the run's scratch where the
  op outlives the fence before the cart's next hook (the rotated
  compositor's), and the snapshot is what a frame the cart did not replace —
  the windowed desk's re-composite included — is shown again from. It is
  written into the canvas only when something needs it there (the CartFrame
  rules). A palette frame keeps the blit: ESP-IDF disables the PPA's palette
  mode. Sharp is the canvas composite's alone; a direct-colour frame
  is always the bilinear scale. A fullscreen compiled play (console mode, or
  a game full screen on the desk once the glass around it is still) runs in
  the kernel's front with the VM up, and the same scale and snapshot are C
  (`moy_glass.front`'s frame op, `moy_play.h`): no console Python a frame.
  A native game's blit565 frame is the same, from its screen's slot
  (`moycore_glue.SlotFrame`; THE NATIVE GAME IN FRONT).
  A native wallpaper's frame skips the game canvas too, palette or not:
  the desk's cover scale (`blit_cover`'s `frame`) reads it from the
  program's screen slot, which holds the last frame taken between frame
  calls (`moy_screen_slot.h`, `wallpaper._Hosted.kept`).
- **An async PPA op must be the frame's LAST write**, and `moy_ppa` must
  C2M-writeback a CPU-painted destination before submit, because the IDF
  driver invalidates the out window at submit. Both are ROW-SCOPED
  (`pic_w * block_h` from `block_offset_y`), so an op walks the rows it lands
  on; a destination the CPU never writes skips the writeback (`rotate`'s `wb`
  flag). Full paints stay blocking so chrome never races the DMA.
- **A P4's desk held across the way its panel scans is rotated**: the Guition
  P4's landscape default, and the Waveshare's and Elecrow's upright (Settings'
  Screen, board.toml's `[panel] orientations`; held the way it scans, a desk
  takes the plain `DsiCompositor`)
  (`moy_glass.RotatedCompositor`, `native/moy_glass/moy_present_rot.c`, owner
  call 2026-09-06, pinned by `tests/test_p4_display.py`): one persistent buffer the PPA rotates
  onto the panel, with per-buffer stale rects so a ping-pong buffer is never
  shown behind. Up is `mpconfigboard.h`'s `MOY_KERNEL_PANEL_ROT` and
  `MOY_KERNEL_PANEL_ROT_TURNED` (`moy_kernel.screen_rot()`), live as
  `py comp.set_angle(270)`. The Guition's GSL3680 touch is RAM-loaded (the kernel's
  driver uploads `boards/MOYBYTE_GUITION_P4/gsl_fw_jc8012.c` after every reset);
  its serial is the P4's own USB-Serial/JTAG (the S3 rules, and esptool needs
  no BOOT button); its backlight GPIO23 is active-HIGH where the Waveshare's is
  active-low; its C6 runs Guition's ESP-Hosted 2.3.2 slave, whose OTA refuses
  every image, so BLE works and ESP-NOW fails inert until the Waveshare's
  `c6_slave/` image goes on over the C6's UART header (its README's C6
  section; `tools/board.py guition_p4 c6 URL` is the SDIO route for a slave
  that takes an OTA).

- **The Elecrow P4 is the Waveshare's tier on a 16 MB flash**
  (`firmware/elecrow_crowpanel_p4_10_1/`, `elecrow_p4`): the same
  1024x600 desk over the PPA, a GT911, and a UART console through a CH340K
  (`1a86:7522`; both lines LOW at rest, resettable, so its suite resets it as
  the Waveshare's does). It differs in its panel reset pin, a TF slot on a
  1-bit SDMMC bus (a `sdmmc0` row with no `d1`), two I2S amplifiers and a PDM
  microphone with no codec (`[profile.speaker]` `i2s = 1`, `MOY_MIC_PDM`), and a C6
  that took the Waveshare's `c6_slave/` image over SDIO (`tools/board.py
  elecrow_p4 c6 URL`; Elecrow's factory slave takes an OTA), so its
  installer speaks the network (`net = "hosted"`). Its README is
  the authority and lists what is still unconfirmed.

## The Zero (headless, #41)

A build target since 2026-08-29 (its board.toml records the reversal): the
browser is the console and this board is the store behind it, so a port with
stages 1–6 all absent. Its README is the authority; what bites:

- 8 MB of flash: the console table does not fit, and the bootloader rejects an
  oversized table into a silent boot loop. Its partition CSV is authored.
- Its seed carts are board.toml's `[roster] image`, packed into the image
  (`tools/gen_device_carts.py --packed --only`, `CARTS_Z`), and
  `zero_host.seed_carts` keeps the consoles' rule over them (owner,
  2026-11-17): a removal recorded in `system/removed` holds, a newer version
  replaces, `SEED_RESERVE` stays free. Everything else is an official cart
  of the release, which the page asks the board for over `/official` (the
  board is its store's one writer), beside the carts of moybyte-org/carts
  (or its `system/sources`), each refused with the sizes where its store
  has no room. Its README says which carts each Zero
  carries and how a cable flash, provisioning and an update bring the rest.
- Both Zeros' consoles are online (`[web] console`): the store keeps no
  browser console add-on unless its owner chose Works offline in the page's
  Settings (`runtime/carts/console_copy.py` behind
  `/official`), and then the XIAO
  fetches the one that fits from its release after every update
  (`zero_host.make_addon`, `tend_addon`); Remove takes it off and the loader
  is online again. The C3, with no updater, does not offer it. The cable
  install (`tools/board_flash.py`) gives each `mpremote` call a deadline,
  because a wedged USB-Serial/JTAG never answers an open.
- Its patch ladder is the kernel entry's `moybyte_patch_native_code_free`,
  the ones every board takes (`slice_store`, `import_cache`,
  `pwm_ledc_book`, `lwip_pcb_pool`) and the console's two for Improv over the cable
  (`usj_rx_init`, since a browser writes to it while it boots, and
  `usj_improv`, which keeps Improv's frames from the REPL where
  mpconfigboard.h defines `MOY_IMPROV`); every other one says why not
  (`# DECLINED <fn>`). Do not give it the
  #169 retune without the 120 MHz profile; the spike suite refuses the pairing.
- USB-Serial/JTAG since 2026-08-30: opens like the console S3s, reaches the ROM
  loader through esptool's default reset and leaves it with `hard_reset`
  (never `watchdog_reset`: it re-enumerates the USB while the board boots,
  and a port opened then wedged it until a replug; `machine.bootloader()`
  loops forever on this chip). Holding BOOT while plugging in is the recovery. It has no dev
  channel, so `tools/board.py` knows it by its USB serial in this machine's
  learned map (`tools/board.py ports --remember <serial>=xiao_zero`).
- **The Zeros run apps' services** (#256, `device/zero_svc.py`): the XIAO
  takes moycore and moy_lua whole (owner, 2026-11-26), the C3 moycore's
  services part beside moy_lua and moy_app (owner, 2026-12-07, #320:
  `part = "services"` on its take, held by `tests/test_moycore_services.py`),
  and an installed app's Lua service starts with the board, holds its
  devices and is the service the page's window reaches over the live
  socket's channel 'm'. Their RAM is board.toml's `[services] ram_kib`
  (moycore_svc.h's THE BUDGET), and on the C3 a start (and the SSH server)
  must leave the page its `floor_kib` (THE FLOOR); one refused says "not
  enough memory" in the page's Settings, Running in the background, where its person
  chooses what to turn off, and runs in the page. The
  services host is made only in a boot whose store holds an app that
  declares a service (`zero_host.make_services`; owner, 2026-12-08). The app
  slots grew for the Lua tier (each partition CSV), so the stores shrank: a
  table change is a cable flash.
- A pushed `.py` SHADOWS the frozen one (`/` is searched before `.frozen`), so
  its module push is opt-in and undoable, and the board announces it at boot.
- **The C3 Zero (`firmware/esp32c3_zero/`, `c3_zero`) is the Zero on an
  ESP32-C3**: the same store host (`device/zero_*.py`, which both Zeros take)
  and module sets, on a chip with no PSRAM, one core, one I2C controller and
  4 MB of flash. A build without PSRAM (`MOY_HAS_PSRAM` unset,
  `native/moy_kernel/moy_platform.h`) serves every PSRAM placement from the
  internal heap and keeps no kernel pool, so a native block a PSRAM board
  hides costs this one internal SRAM, and a new resident task or buffer on a
  Zero is measured there before it ships: SSH fits only with its stacks,
  arena and receive window sized for it, SFTP refused, the webhost's upload buffer made per
  request and the Python heap one block of 66 KB that never grows (the
  README's SSH and No PSRAM paragraphs). A block that lives for good is made
  at start, beside the others: one made mid-session splits the free heap for
  good, in the C side's heap and in Python's alike, and the one the WiFi
  driver makes at each group-key rekey lands in the hole the start cuts last
  (`native/moy_kernel/moy_kmem.c`, THE LANDING). A module a running host
  imports goes in `zero_host.LASTING`, and `tests/test_zero_heap.py` fails a
  staged module that is in neither it nor the test's reasoned list, and
  plays a page's session at the host's twin in the heap this board has. One factory
  slot and no OTA (owner, 2026-11-17): a new image goes on by cable, and the
  website's card offers the install and the app image as its update. Its
  browser console is ONLINE (owner, 2026-11-23, board.toml's `[web]
  console`): the add-on outgrew its store, so neither the install
  (`tools/store_image.py`) nor the cable flash (`tools/board_flash.py`) puts
  one in it, the board asks its release for none, and its root serves the
  loader (`native/moy_net/moy_page.h`, THE LOADER), which boots the pack its
  image names from the browser's cache or a mirror. Its README is the
  authority.
