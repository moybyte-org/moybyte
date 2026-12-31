# Porting Moybyte to a new board

A walk from an empty folder to a board whose `tools/board.py pass` row is
green, written for someone who has a board on their desk and has not seen
this repository before. Every step names the file to make or edit, shows the
real file of a shipped board, gives the command that checks it, and says what
passing and the usual failure look like.

The worked example is the **M5Stack CoreS3 SE** (`cores3`,
`firmware/m5stack_cores3_se/`): an ESP32-S3 handheld with a 320×240 SPI
panel, a power-management chip and an IO expander that must be up before the
panel has power, a TF card on the panel's SPI bus, I2S audio, and a gamepad
on an expansion connector. Your board is called `example` below (its
`[board] ota` id), in `firmware/<dir>/`, with the MicroPython board name
`MOYBYTE_<BOARD>`. Where a P4 or a board without PSRAM does a step
differently, the step says so in a line and points at the board that shows
how.

`docs/board_ports_2026-08.md` is the direction this guide serves: why boards
are data, what was promoted into shared code and when, and what was declined.
Each board directory's README is the authority on that board's hardware.

## What the review holds a port to

A port is merged when it keeps these, and they are what a reviewer reads
for first:

1. **Shared bodies are taken, never copied.** The panel compositor, the
   flush engine, the frame loop, the touch and pad drivers, the boot spine,
   the PERF line and the on-glass suite each exist once (the list is
   [What to take](#what-to-take)). A board passes its hardware into them. A
   second copy of any of them in a board tree is the first thing a review
   sends back; a shared driver that cannot express your part grows a board
   define or a profile key, once, for every board.
2. **A lever a board lacks is absence, never 0.** A meter the board cannot
   read is `None` in Python, `-` on the PERF line, a missing attribute on a
   panel module (`fold_supported`), `MOY_SHARE_ABSENT` in a C table, and an
   absent key in `board.toml`. A zero is a measurement, and a reader acts on
   it.
3. **No driver registry, no ABI, no sdkconfig codegen.** A board is a
   `board.toml`, a few board defines and a short `moy_runtime.py`; the
   registry and sdkconfig codegen were each declined with reasons
   (`docs/board_ports_2026-08.md`, "Declined"), and `tools/new_board.py`
   copies a board rather than generating one.
4. **One canvas class.** Every tier draws through `DeviceCanvas`
   (`device/device_canvas.py`), so one cart looks the same on every board. A
   board supplies a buffer and a compositor; it never draws.
5. **Every GPIO in exactly one `[[hardware.resource]]` row**, and every row
   a driver or a process uses names the check that covers it on glass.
6. **Docs say what IS**, and numbers live in the generated ledgers
   (`docs/perf/`), never in prose. `CONTRIBUTING.md` has the rest of the
   house rules, the sign-off among them.

## Who does what

You can do every numbered step below alone, with your board on your desk:
the build, the flash, the bring-up, the on-glass suite, the perf history and
the image records are all local.

A maintainer does what needs the project's keys or its servers: signs and
publishes release images and OTA channels (`make release`), offers the board
on the project site's flasher, builds and signs the official carts for its
chip, regenerates the committed ledgers from their records, and merges. Your
pull request hands them what they need ([Step 19](#19-hand-the-port-in)).

## 0. Set up a clone

```bash
git clone https://github.com/moybyte-org/moybyte && cd moybyte
git checkout dev && git checkout -b port-example
make setup                                   # .venv, editable install, dev + sim extras
. .venv/bin/activate                         # every command below runs in it
python -m pip install -e '.[device]'         # esptool and pyserial, for the cable
tools/ci_image/board.sh --check              # is Docker installed and reachable?
```

The host side needs Python 3.10 or newer, a C compiler, CMake, git and
Docker (`CONTRIBUTING.md`'s "Development" names the packages). A
board image builds in Docker: `tools/ci_image/board.sh` builds the board
image (ubuntu, Python 3.11, ESP-IDF at the release `tools/upstream_pins.env`
names, with this tree's ESP-IDF patches) the first time, a large download
that takes many minutes and prints nothing until the image is built, and
every `firmware/*/build.sh` enters it on its own.
`MOYBYTE_BUILD_NATIVE=1` builds on your own ESP-IDF install instead.

Passing: `make setup` ends without an error and `board.sh --check` exits 0
with nothing to say; without Docker, or with a daemon your user cannot
reach, it says which and how to fix it. Check the tree builds as it is
before you change it, with the nearest board
([Step 1](#choosing-the-nearest-board-by-hand)):

```bash
tools/board.py pass cores3 --build-only
```

The pass builds in your clone as it is. (It refuses one kind of checkout:
a main checkout that worktrees hang off, which on a machine several people
or agents share holds whatever was built there last; `--main` overrides it.)
The first run is slow: it builds the board image, the browser
console (whose wasm toolchain it fetches into `firmware/web_runner/.build/`)
and every object; later builds reuse the image and share one compiler
cache.

## 1. Run `tools/new_board.py`

`tools/new_board.py` does steps 1 to 5 and step 18 from your answers about
the hardware:

```bash
tools/new_board.py                          # one question at a time
tools/new_board.py --answers example.toml   # the answers from a file
```

It asks for the board's id, directory and name; the chip, the flash size and
the PSRAM; the panel's controller, size, write clock and pins; the touch
controller; the keys on the I2C bus (a keyboard or a gamepad module, Step
12); and the card, the audio and the power chip. Each list of choices is
read from the shared drivers in the tree, and a part with none stops the
tool with the step that adds its driver. The answer file's format, with
every field commented, is `tests/fixtures/new_board/cores3_twin.toml`, a
CoreS3's answers under the id `example`.

Then it:

1. picks the twin, the shipped board with your chip and tier that shares the
   most answers ([by hand](#choosing-the-nearest-board-by-hand));
2. copies the twin's tracked files to `firmware/<dir>/` under the new names
   (Step 2);
3. edits only what an answer decides. That covers the identity, the PSRAM
   fragments, the panel and input defines, and the power hooks. On a board
   whose panel is `native/moy_lcd`'s (the S3 handhelds), it also writes the
   `[profile.*]` tables and the `[hardware]` rows, with every pin no answer
   names in `unused` (Steps 3 and 4). The `sdkconfig.board` stays the twin's,
   with its prose, and a flash size other than the twin's stops the tool,
   because the partition table is yours to write (Step 5);
4. checks `board.toml` the way the build reads it, writes a README of your
   answers, and adds the board to the host tables (Step 18);
5. runs `git add` on all of it (the rule in Step 2), and offers the first
   build (Step 9).

What it leaves to you, and prints: a board whose panel is not `moy_lcd`'s
keeps the twin's `[hardware]` and `[profile]`, to edit (Step 3); the
modules in `modules/` are the twin's, to rewrite (Step 7); and a copied
board-own C module moves to the shared tree before the merge (Step 8). Read
steps 1 to 5 below anyway: they are what the tool did, and why.

### Choosing the nearest board by hand

Start from the shipped board that is most like yours, and read its README
and its `board.toml` whole before writing anything. The roster is the root
`README.md`'s; by what decides the most code:

| your board | start from | why |
|---|---|---|
| ESP32-S3, 320×240 SPI panel, keys or a pad | `cores3` (`firmware/m5stack_cores3_se/`) or `tdeck` (`firmware/lilygo_t_deck_plus_mainline/`) | the handheld tier, the shared SPI panel driver, a card on the panel's bus. The CoreS3 has a gamepad and its own power chips; the T-Deck a keyboard and a trackball |
| ESP32-S3, QSPI panel, touch only | `guition_s3` (`firmware/guition_jc3248w535/`) | the QSPI panel driver, a card on a bus of its own |
| ESP32-P4, MIPI-DSI panel | `p4` (`firmware/esp32_p4_wifi6_touch_lcd_7b/`) or `elecrow_p4` (`firmware/elecrow_crowpanel_p4_10_1/`); `guition_p4` for portrait glass | the desktop tier over `native/p4/` |
| no screen | `xiao_zero` (`firmware/seeed_xiao_esp32s3_zero/`); `c3_zero` (`firmware/esp32c3_zero/`) for a chip with no PSRAM | the headless tier: the browser is the console |

A port of the same chip and tier is mostly data. A new panel controller, a
new touch or pad part, or a new power chip is where the code goes, and
steps 8 to 10 say where it lands.

## 2. Make the board directory

A board directory holds only what is the board's:

```
firmware/<dir>/
  README.md                    the hardware authority: parts, pins, sources, traps
  board.toml                   the board as data (Step 3)
  build.sh                     the shared build lib plus this board's patch ladder (Step 6)
  .gitignore                   the generated trees, and modules/ but its own files
  boards/MOYBYTE_<BOARD>/
    mpconfigboard.cmake        which sdkconfig fragments, the board's name (Step 4)
    mpconfigboard.h            what decides which C is compiled in (Step 4)
    sdkconfig.board            the chip and flash facts, each with its reason (Step 4)
    partitions-moybyte-<id>.csv  the partition table (Step 5)
  native/micropython.cmake     includes the staged shared modules (and the board's own)
  modules/                     boot.py, main.py, moybyte_shell.py, moy_runtime.py (Step 7)
```

Copy the nearest board's tracked files and rename, never its build output:

```bash
git ls-files firmware/m5stack_cores3_se      # what to copy; .build/, dist/ and native/.staged/ are output
```

Then rename the board everywhere it is named: `[board] name` and `ota` and
the `[flash] image` path in `board.toml`; `BOARD`, `DIST_DIR`, the manifest
name, `moybyte_ota_identity` and the image names in `build.sh`; the
`boards/` directory; the partition CSV's file name and
`CONFIG_PARTITION_TABLE_CUSTOM_FILENAME` in `sdkconfig.board`.

The `.gitignore` is the CoreS3's shape: the build trees, and `modules/`
except the files the board writes itself:

```
.build/
native/.staged/
modules/*
!modules/boot.py
!modules/main.py
!modules/moybyte_shell.py
!modules/cores3_smoke.py
!modules/moy_runtime.py
```

**`git add` the board's files before its first build.** The build stages
the shared modules into `modules/` and prunes every untracked `.py` there
that it did not stage, so a `moy_runtime.py` git does not know is deleted
by the build, and the image boots to a bare REPL that looks like a dead
port. The host tests read the board through git too: an unadded tree fails
them with `FileNotFoundError` instead of a message about your board.

```bash
git add firmware/<dir>
```

## 3. Write `board.toml`, section by section

`board.toml` is the board as data: which modules cross into its image, its
flash and serial facts, its hardware rows and the values its drivers read at
boot. `tools/board_config.py` reads it for the build, `tools/board_caps.py`
for the tests and `tools/board.py` for driving the board, and no tool
restates it. Every decision carries its reason beside it (`why`), so the
next person can check it.

**`[board]`**, the identity:

```toml
[board]
name    = "m5stack_cores3_se"
chip    = "esp32s3"
ota     = "cores3"          # the board id inside a signed OTA manifest (#53)
tier    = "handheld"
tier_why = """
320x240, ONE canvas: the system surface IS the game surface, the T-Deck's tier
(its board.toml has the why), so `wm.FullscreenStackWM` and no windowed desk."""
```

`ota` is the one name every tool takes (`tools/board.py cores3 ...`), the
name stamped into the image and the name its update manifest is published
under; once a board has shipped it never changes. `tier` is `handheld` (one
canvas, fullscreen), `desktop` (a big system canvas and a 320×240 game
window) or `headless`. `chip` is `esp32s3`, `esp32p4` or `esp32c3`.

**`[panel]` and `[canvas]`**, optional: the glass's diagonal in inches
(`diagonal_in`, which picks the desk's metrics), which ways up Settings'
Screen offers (`orientations`, the board's own first; `flips`, each the other way
up too, where the panel's MADCTL turns its own scan) and the canvas's measured
costs. The CoreS3 has `flips` alone and says why in a comment; the Elecrow P4 has
both. They reach the board's Python as `board_values.py`, which the staging
writes, so `moy_runtime.py` imports them and never restates them.

**`[modules]` and `[modules.shared]`**, what Python crosses into the image.
A console board stages every module under `runtime/` and denies the ones
that must not cross, each with a kind and a reason:

```toml
[modules.shared]
source   = "runtime"
strategy = "denylist"

[[modules.shared.deny]]
file = "one_buffer.py"
kind = "tier"
why  = """
The one-buffer compositor: the browser's and the host's presentation tier,
one RGB565 buffer and no flush. A board's compositor is its panel's
(native/moy_glass), so nothing on a board constructs this class."""
```

Take your twin's list as it is: it is the tier's, not the board's. A
headless board inverts it (`strategy = "allowlist"`, one group per
capability; the XIAO's `board.toml` says why). `[modules] keep` names the
files the build generates into `modules/`, which the prune must leave.

**`[modules.device]`**, an allowlist over `device/`: the boot spine
(`desktop_spine.py` and its providers), the canvas and cart API, the store,
the updater. Take your twin's groups; a group your board does not need is
left out with nothing to explain.

**`[native]` and `[native.shared]`**, which C modules are compiled in: every
directory under `native/` with a `micropython.cmake`, less the ones denied.
A take or a deny names the module and why:

```toml
[[native.shared.take]]
module = "moy_usbdisk"
why = """
USB mass storage (docs/os_2026-11/between_apps.md section 2): ..."""
```

A board takes what its hardware drives; a module it has no hardware for is a
deny with the reason. A P4 board also declares `[native.p4]` (`source =
"native/p4"`, the DSI panel, the pixel accelerator and the C6 radio's shim;
the Elecrow's `board.toml` is the example).

**`[flash]`**, read by `tools/board_flash.py` for every cable flash:

```toml
[flash]
image          = "dist/cores3/moybyte_cores3.bin"
offset         = "0x0"
baud           = 460800
otadata_offset = "0x1d000"
otadata_size   = "0x2000"
before         = "usb_reset"
```

`image` is the merged image the build writes (bootloader, table and app),
`offset` where it goes (an S3's is `0x0`, a P4's `0x2000`), and the otadata
region is erased first so a board that has taken an update boots the image
just written. `before`/`after` are esptool's reset strategies, where the
default does not reach the ROM loader.

**`[serial]` and `[monitor]`**, how a tool opens the board's port. This is
the setting that bites hardest: **the line state at open is per board and
opposite between the two kinds of USB.**

```toml
[serial]
dtr         = true
rts         = true
attach_only = true
usb         = "303a:1001"
chunk       = 768
window      = 16384
```

A board whose USB is the chip's own USB-Serial/JTAG (the S3s, the C3, the
Guition P4) opens with both lines HIGH. Opened with both low, the chip
resets while the port is held, and the port then stays silent: a live board
that reads exactly like a dead one. A board behind an external USB-UART bridge (the Waveshare
and Elecrow P4s' CH34x) rests both lines LOW, and its auto-reset circuit
turns the wrong open order into a reset (`dtr = false`, `rts = false`, the
Elecrow's). `attach_only = true` means no tool pulses the lines to reset it;
it is reset through esptool instead. `usb` is the bridge's or chip's USB id
(`vid:pid`, from `lsusb`). `chunk` and `window` size a cart push; take your
twin's.

**`[image]`**, the image's guards: `headroom_floor_kib` (the room its app
slot must keep; 0 on every board until the first release), and on a board
without PSRAM `static_dram_max`, the static internal RAM the image's C may
keep ([Step 17](#17-the-image-and-dram-ledgers)).

**`[lua]`, `[store]`, `[installer]`**, take your twin's values and their
comments: the Lua heap's internal-RAM floor, the code area's floor in the
store, and the installer that lives in the `factory` partition (its text
screen's driver, its network source, and the board's own C it links, which
on the CoreS3 is the power-up of [Step 8](#8-the-boards-own-c-power-and-expanders)).

**`[profile.*]`**, what a driver reads at boot beside its pins, one table a
device; a device with no table is absent. `tools/board_config.py`'s
`PROFILE` lists every key it accepts:

```toml
[profile.bus]          # the kernel's I2C bus, on the i2c0 row's pins
port = 0
hz = 400000

[profile.panel]        # native/moy_lcd's write clock
pclk_hz = 40000000

[profile.speaker]      # native/moy_audio/moy_aud_out.c
codec = "aw88298"
i2s = 0
rate = 22050
mclk_whole = true

[profile.mic]          # native/moy_audio/moy_mic.c: a mic row with an ADC
adc = "es7210"         # or es8311, the speaker codec's own; a PDM mic has none

[profile.touch]        # leave this table out on a board with no touch
kind = "ft6x36"
swap = false
flip_x = false
flip_y = false
raw_w = 320
raw_h = 240
```

**`[hardware]`**, every GPIO of the chip in exactly one row
(`docs/os_2026-11/hardware.md` section 1). A row is `os` (the OS drives it),
`class` (a device API an app reaches, `api = ...`), `lease` (pins a process
may hold) or `never` (pads nothing touches: the flash, the USB, straps).
Every row but a `never` one names its on-glass `check`
([Step 13](#13-the-capability-set-and-the-boards-glass-tests)):

```toml
[hardware]
chip_gpio = "esp32s3"
unused = [15, 16, 38, 39, 40, 41, 42, 45, 46, 47, 48]

[[hardware.resource]]
name = "spi2"
check = ["panel", "card"]
check_canvas = [320, 240]
class = "os"
pins = {sck = 36, mosi = 37, miso = 35, tft_cs = 3, sd_cs = 4}
why = "the panel and the TF card share it, the panel's D/C on the MISO pad ..."

[[hardware.resource]]
name = "i2c0"
check = "own"
class = "os"
pins = {sda = 12, scl = 11, sys_int = 21, pad_int = 10}
why = "the internal bus: the AXP2101, the AW9523, the FT6336U, ..."
```

The row names are what the drivers look up: `spi2` with `tft_cs`/`sd_cs` is
the shared SPI panel and its card, `sdmmc0` a card on an SDMMC bus, `i2c0`
the kernel's bus, `speaker` the I2S pins, `backlight` a light (`pins = []`
where a power chip drives it).

**Check it.** None of this needs the board:

```bash
make board-modules BOARD=firmware/<dir>        # the Python and the C that cross
tools/board_config.py headroom-floor firmware/<dir>
tools/board_caps.py example                    # the capability set (Step 13)
python -m pytest -q tests/test_board_toml.py tests/test_board_profile.py \
    tests/test_board_caps.py tests/test_staging_closure.py
```

Passing: `board-modules` prints the module list and, after `-- native --`,
the C modules; `board_caps.py` prints one line of names. The usual failures
are a GPIO in two rows or in none ("[hardware]: GPIO13 is in ['speaker',
'mic']", "GPIO [14] in no row and not unused"), a profile key the table does
not know ("[profile.touch] has no 'bogus'", with the keys it takes), a row
with no `check` (`tests/test_board_caps.py`), and a staged module whose
import cannot resolve on the board (`tests/test_staging_closure.py` names the
import).

## 4. The board's MicroPython config and sdkconfig facts

**`mpconfigboard.cmake`** picks the target and the sdkconfig fragments, the
stock ones first and the board's last:

```cmake
set(IDF_TARGET esp32s3)

set(SDKCONFIG_DEFAULTS
    boards/sdkconfig.base
    boards/sdkconfig.ble
    boards/sdkconfig.spiram_sx
    boards/sdkconfig.240mhz
    ${MICROPY_BOARD_DIR}/sdkconfig.board
)
```

The CoreS3's PSRAM is quad, so it takes `sdkconfig.spiram_sx` without the
octal fragment; a T-Deck-class octal PSRAM takes both (its file). A P4 board
puts its panel define here (`MOY_DSI_PANEL_EK79007=1` and its pins, the
Elecrow's).

**`sdkconfig.board`** is the store of the chip's facts, each with the
reason beside it, and nothing restates it:

```
# 16MB flash. The generic S3 board assumes 4MB.
CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y

CONFIG_PARTITION_TABLE_CUSTOM=y
CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions-moybyte-cores3.csv"

CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y
```

Take your twin's fragment and change only what your hardware changes: the
flash size and mode, the PSRAM's kind and speed, the console's port (the
chip's USB-Serial/JTAG, or UART0 behind a bridge), and the partition file.
The build reads its list of required options from this file
(`tools/board_config.py sdkconfig-required firmware/<dir>`) and reports each
one the generated config does not carry, as `!! sdkconfig: ... asks for
CONFIG_X=..., and the build does not have it` with the reason written beside
it: ESP-IDF's Kconfig refused the value (out of range, a dependency off, a
renamed option). It warns on your machine and fails under
`MOYBYTE_REQUIRE_SDKCONFIG=1`; treat it as a failure, because the comment
beside the line says the board is tuned when it is not.
`tools/board_config.py sdkconfig-why firmware/<dir> CONFIG_X` prints the
reason for one option.

**`mpconfigboard.h`** decides which C is compiled in. The CoreS3's lines
that a handheld on the shared SPI panel needs:

```c
#define MOY_LCD_PANEL_ILI9342               (1)   // the panel part; the ST7789 is the default
#define MOY_LCD_BOARD_HOOKS                 (1)   // the board's own C brings the rails up (Step 8)
#define MOY_KERNEL_PANEL(fn)                moy_lcd_k##fn   // the recovery floor draws through moy_lcd
#define MOY_KERNEL_PANEL_W                  (320)
#define MOY_KERNEL_PANEL_H                  (240)
#define MOY_GLASS_BANDED                    (1)   // the kernel's banded compositor
#define MOY_INPUT_TASK                      (1)   // a frame's bus reads run on the kernel's input task
#define MOY_INPUT_PAD3                      (1)   // the Faces Gamepad3's and Keyboard3's driver
#define MOY_INPUT_BLE                       (1)   // a BLE keyboard beside it
#define MOY_SHARES_BOARD                    "cores3"
#define MOY_UI_PAD_TABS                     "Select dpad_lr"
```

`MOY_SHARES_BOARD` names the board's line of the memory shares a run may
take (`native/moy_play/moy_play.h`, `MOY_SHARES_LINES`): a new console board
adds its line there, usually its twin's numbers, and `tests/test_shares.py`'s
`CONSOLES`. The `MOY_UI_PAD_*` strings are the chords the hints draw on a
board whose keys are a pad. The values (pins, clocks, the touch part) are
the profile's, never a define: `mpconfigboard.h` carries only what decides
which C exists.

## 5. The partition table

The CoreS3's, the S3 consoles' table on 16 MB of flash:

```
nvs,      data, nvs,     0x9000,   0x14000,
otadata,  data, ota,     0x1D000,  0x2000,
phy_init, data, phy,     0x1F000,  0x1000,
factory,  app,  factory, 0x20000,  0x140000,
ota_0,    app,  ota_0,   0x160000, 0x800000,
coredump, data, coredump, 0x960000, 0x20000,
pmem,     data, 0x40,    0x980000, 0x20000,
vfs,      data, fat,     0x9A0000, 0x660000,
```

The installer lives in `factory` (`native/moy_installer/README.md`) and the
OS in `ota_0`; an update is staged and the installer copies it in. `otadata`
here is what `[flash] otadata_offset` names. `coredump` takes a panic's core
dump, `pmem` a cart's saves, and `vfs` is the internal store. On a 16 MB
chip of a tier already in the fleet, take the twin's table as it is.

The table decides how the board is published: otadata with two OTA slots,
or with `factory` and one OTA slot, takes updates over the air; anything
else installs by cable only (the C3 Zero's one `factory` slot on 4 MB, its
CSV). `tests/test_firmware_release.py` reads the CSV and holds the
publisher's lists to it ([Step 18](#18-the-host-tables-a-board-joins)).

A changed table on a board that has run Moybyte moves its store, so the
next cable flash formats the store (saved Wi-Fi included).

## 6. `build.sh` and the Makefile

`build.sh` is the shared lib (`tools/esp32_build_lib.sh`) plus the board's
patch ladder. Copy your twin's, change only its names, and keep its ladder
call for call unless you know why your board differs. Its shape, the
CoreS3's:

```bash
BOARD="MOYBYTE_CORES3"
DIST_DIR="${REPO_ROOT}/dist/cores3"
source "${REPO_ROOT}/tools/esp32_build_lib.sh"
moybyte_resolve_build_python
moybyte_clone_micropython
moybyte_setup_idf esp32s3 ...
moybyte_patch_repr_c                 # the patch ladder: one line each,
moybyte_patch_gc_ledger              # every patcher idempotent from stock
...
moybyte_stage_native
"${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" stage "${SCRIPT_DIR}"
...
moybyte_ota_identity cores3 "${REPO_ROOT}/device/moy_ota.py"
moybyte_frozen_manifest "${MANIFEST}"
moybyte_sdkconfig_guard "${BOARD_DIR}" "${MPY_DIR}/ports/esp32/build-${BOARD}/sdkconfig"
moybyte_build_and_collect "${BOARD_PARTITION_CSV}" moybyte_cores3 "full image, cable flash at 0x0"
moybyte_build_installer moybyte_cores3
```

A patch the board does not take is a comment saying why
(`# DECLINED moybyte_patch_x: ...`, the C3 Zero's `build.sh`). Add three
Makefile targets beside your twin's (`firmware-build-<x>`,
`firmware-flash-<x>`, `firmware-monitor-<x>`, the CoreS3's are
`firmware-build-cores3` and kin): build is `build.sh`, flash and monitor are
`tools/board_flash.py` over the board's directory.

## 7. The board's modules

Four small files and a smoke module, each a declaration over a shared body.

`modules/main.py` imports the boot shell and runs it; `modules/boot.py` puts the frozen
modules first on the path and prints the boot line (take your twin's).
`modules/moybyte_shell.py` is the boot ladder, `device/boot_shell.py`'s,
over three declarations:

```python
import boot_shell

BOARD = "CoreS3 SE"
SMOKE = "cores3_smoke"

MODE = "desktop"

MODES = ("panel", "touch", "pad", "desktop")


def main():
    boot_shell.main(BOARD, MODE, MODES, SMOKE)
```

Every mode but `desktop` is a self-terminating smoke: it paints or reads,
prints, and returns to the REPL. The smokes live in a module of the board's
(`modules/cores3_smoke.py`, which the `.gitignore` whitelists and git
tracks), one question each. During bring-up an image boots a smoke by its
`MODE`, or the REPL runs one:

```python
import moybyte_shell as s; s.MODE = "panel"; s.main()
```

`modules/moy_runtime.py` is the board's hardware handed to the shared boot
spine, `device/desktop_spine.py`'s `build_desktop`, which owns the boot
order, the services and the hand-over to the kernel's frame loop. The
CoreS3's whole `run_desktop`:

```python
def run_desktop(fps_cap=60):
    import moy_cores3
    import moy_glass
    import moy_input
    import moy_lcd
    from battery import PmicBattery

    comp = moy_glass.BandedCompositor(moy_lcd, nfbs=2)
    canvas = SystemCanvas(comp)
    if not moy_cores3.clock_restore():
        print("Moybyte CoreS3: the clock chip has no time")

    inp = moy_input.kernel()
    pads = CoreS3Input()
    store = BusStore(comp, CARTS, CARTS_ROOT, OTA_UPDATE_DIR)

    def _before_slim(ws):
        ws.with_sd = store.session
        store.ws = ws

    d = build_desktop("Moybyte CoreS3", BOARD, comp, canvas, comp.set_backlight, inp,
                      inputs=lambda: pads.build(canvas.w, canvas.h),
                      keyboard=None, ble_keyboard=pads.ble_keyboard,
                      load_carts=store.load, with_sd=store.session,
                      before_slim=_before_slim,
                      input_kinds=INPUT_KINDS, fps_cap=fps_cap)
    d.ws.battery = PmicBattery(moy_cores3.pmic)
    return d.run(kick_at_tail=True)
```

What a board passes is its compositor and canvas, its input sources, its
store (`device/bus_store.py` where the card shares the panel's bus,
`device/card_store.py` where it has its own) and its constants; the
parameters are documented at the top of `device/desktop_spine.py`. A P4
board calls `device/p4_desktop.py`'s `run_desktop` instead, which wraps the
spine for the DSI tier (the Elecrow's `moy_runtime.py`).

`git add` each of these the moment it exists (Step 2).

## 8. The board's own C: power and expanders

A part no other board has, and which no shared driver covers, is the
board's own C module, in its own tree: `firmware/<dir>/native/<module>/`,
included by the board's `native/micropython.cmake` beside the staged
modules. The CoreS3's is `moy_cores3` (the AXP2101 power chip, the AW9523 IO
expander, the clock chip and the LED bar):

```cmake
include(${CMAKE_CURRENT_LIST_DIR}/moy_cores3/micropython.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/.staged/micropython.cmake)
```

On the CoreS3 the panel and the card have no power until the AXP2101's
rails and the AW9523's outputs are up, so the power-up runs inside the
shared panel driver's bring-up, through its two board hooks:
`MOY_LCD_BOARD_HOOKS` in `mpconfigboard.h` makes `native/moy_lcd` call the
board's `moy_lcd_board_up()` (the rails, the panel's reset, light off)
before it touches the bus, and `moy_lcd_board_light(level)` for the light.
The CoreS3 keeps them in plain C with no MicroPython in it
(`native/moy_cores3/moy_cores3_power.c` in its tree), so the installer links
the same file (`[installer] board_c` in `board.toml`) and powers the panel
the same way. Every register value comes from a named source; the CoreS3's
README lists each with M5Stack's library it was read from, which is the
pattern to follow.

A board whose panel rail is a plain GPIO needs no module: `power poweron` in
a `[hardware]` row is a rail the panel driver raises before the bus (the
T-Deck's).

## 9. The first Docker build

```bash
tools/board.py pass example --build-only
```

or the board's own script, which is what the pass runs:

```bash
bash firmware/<dir>/build.sh
```

The first build clones MicroPython at the pinned tag into
`firmware/<dir>/.build/` and compiles everything; later builds share one
compiler cache. Passing ends with the slot it fits and the images written:

```
App image: 6282352 bytes of a 8388608-byte ota_0 slot -- 2106256 bytes headroom (2056 KB), floor 0 KB (cores3)
OK ->.../dist/cores3/moybyte_cores3.bin (full image, cable flash at 0x0)
OK -> .../dist/cores3/moybyte_cores3_app.bin (OTA payload, app partition)
```

and `pass --build-only` prints one row with the image's commit and its
headroom. The pass builds the browser console first, because every image
names the digest of this tree's console and carries it into the store.

| the failure | what it means |
|---|---|
| `docker: ... permission denied` or "no Docker" | your user cannot reach Docker; `tools/ci_image/board.sh --check` says which |
| `!! sdkconfig: ... and the build does not have it` | Kconfig refused a value in `sdkconfig.board` (Step 4); fix the value or delete the line |
| `BUILD FAILED` with a slot size | the image does not fit its slot: a smaller module set, or a bigger slot in the CSV |
| `!! hot64: ... calls __divdi3 in ...` | a 64-bit divide or multiply crept into hot C (the raster, the presenters, the audio, the frame loop); `tools/hot64.py list` names every one |
| the board boots to `>>>` after an `ImportError` naming `moy_runtime` | the module was untracked and the stage pruned it (Step 2) |
| `Unable to create index.lock` | two builds configured at once; the pass runs a build that lost the race again |

A build is reproducible: two builds of one commit write byte-identical
files, on any machine (`tools/repro_check.py example` builds it twice from
clean and compares).

## 10. The first flash, the serial, and bring-up

Flash the cable image and watch the boot, before the console exists:

```bash
make firmware-flash-<x> PORT=/dev/ttyACM0      # tools/board_flash.py with [flash]'s facts
make firmware-monitor-<x> PORT=/dev/ttyACM0    # the boot line, then the console's lines
```

If esptool cannot reach the ROM loader, put the board in download mode by
hand (the CoreS3: hold reset about 3 s until the green LED lights) and say
how in your README.

Bring the hardware up one subsystem at a time, each image differing from
the last by the thing under test, through the smokes of Step 7:

1. **Panel.** A board that pushes frames over SPI takes `native/moy_lcd`
   under the kernel's `moy_glass.BandedCompositor` and writes no panel
   code; a new controller is a `MOY_LCD_PANEL_<PART>` block in `moy_lcd`
   (its init sequence and its MADCTL), shared, beside the ST7789 and the
   ILI9342C. The smoke paints colour bars over a checker in C; the wrong
   way up or the wrong colours is the MADCTL, which
   `moy_lcd.set_madctl(...)` turns over the REPL without a rebuild (the
   CoreS3's `panel()` smoke lists the bits). A QSPI panel is
   `native/moy_axs` (the Guition S3), and a P4's DSI panel scans
   continuously and has no flush at all (`native/p4/`, the Waveshare's
   README).
2. **Input.** Keys and pads are [Step 11](#11-a-board-without-touch) and
   [Step 12](#12-input-on-an-expansion-connector). A touch controller is
   named in `[profile.touch]` (its kind, and its address where the part
   has two), its pins on the `i2c0` row; read the raw coordinates before
   trusting any mapping, tap the corners with the board's touch smoke (the
   CoreS3's `touch()`, `run_touch_calibrate` on a P4), and write the swap
   and flips that make them land into the profile. A part the kernel does
   not know joins `native/moy_input/moy_touchdev.c`, shared.
3. **Storage.** A card on the panel's SPI bus is `device/bus_store.py`'s
   (the T-Deck's rules: the card is attached after the panel is up and never
   torn down between operations; a teardown hangs the board with no panic).
   A card on its own SDMMC or SPI host is `device/card_store.py`'s. No card,
   or one the console cannot read, boots on the internal store. A board that
   stages neither `native/moy_sd` nor `native/moy_usbdisk` mounts no FAT
   volume and takes `MICROPY_VFS_FAT` back in its `mpconfigboard.h`, as the
   Zeros do (`tests/test_staging_closure.py` holds the two together).
4. **Audio.** The `speaker` row and `[profile.speaker]`;
   `native/moy_audio/moy_aud_out.c` lists what it reads, and a codec that
   must be set up over I2C is a `codec` it knows (`moy_codec_aw88298.c` is
   the CoreS3's).
5. **The console.** `MODE = "desktop"`: the launcher on the glass, the pad
   moving its focus.

Once the console is up the board has a dev channel, and `tools/board.py`
drives it:

```bash
tools/board.py ports                                   # every port, which board, who holds it
tools/board.py --port /dev/ttyACM0 example state       # the first time: name the port
tools/board.py ports --remember <usb-serial>=example   # or record its USB serial without opening it
tools/board.py example flash --build                   # build, cable-flash, wait for the desk
tools/board.py example shot /tmp/example.png           # the glass as a PNG
tools/board.py example py "ws.screen"                  # evaluate on the live console
```

A port is settled by its USB serial against this machine's learned map, so
name it once. A port another process holds is refused, with the holder
named: two readers on one port each lose half the replies.

If the board stops answering: `tools/board.py example state` names what it
sees; at `>>>`, `reboot --soft`; silent, `reboot`; still silent, flash again.
A board that prints `KERNEL recovery reason=...` is on the kernel's recovery
floor (`native/moy_kernel/`): the VM failed to start. Read the crash it
shows; `retry`, `safe` or `repl` sent as a line each restart it.

## 11. A board without touch

Leave touch out everywhere it is declared, and the rest follows:

- No `[profile.touch]` table and no touch pins in a `[hardware]` row. The
  kernel's `moy_input.touch(w, h)` then answers `None`, and the board's
  `inputs()` (Step 7) returns `None` or nothing; the spine and the kernel's
  input stage take a board with no pointer source.
- The capability set holds no `touch` and no `check:touch`, so the two
  on-glass checks that need a touch controller skip with "board.toml
  declares no `check:touch`": `test_the_touch_controller_answers`
  (`tests/glass/test_input.py`) and `test_a_held_stick_keeps_the_front`
  (`tests/glass/test_carts.py`). That skip is by design, and it is the
  absence rule at work: the suite says what was not checked.
- The pointer still exists. The console's pointer is a software feed, and
  the dev channel's `tap` and `swipe` drive it, so every on-glass check that
  taps (the first-run journey, the panel's checks, the swipe through the
  pointer feed) runs on a board with no touch.
- The keys are the net. The console is driven by its buttons on every
  surface; the host suites that hold a pad- or key-only console are
  `tests/test_gamepad_input.py`, `tests/test_editor_pad_keys.py`,
  `tests/test_desk_bar_keys.py` and `tests/test_input_hint.py`, and on glass
  your board's own module checks that each key reaches the console's held
  set (the CoreS3's `test_a_press_on_the_pad_reaches_the_console`).
- Name what the board has in `INPUT_KINDS` (Step 7) without a touch row: the
  hints then draw your keys' names. A pad with no X and Y declares its
  chords (`MOY_UI_PAD_*`, Step 4).

## 12. Input on an expansion connector

Every input source is a driver in the kernel (`native/moy_input/`), whose
protocol is plain C over the kernel's I2C bus (`moy_drivers.h` is the
contract), read at each frame's start or, on a slow bus, on the kernel's
input task (`moy_input_task.c`), and written into one input table. A driver never reaches Python, and the host runs the same C against
a fake bus. Two shipped patterns:

- **A keyboard behind its own microcontroller** (the T-Deck's ESP32-C3,
  `native/moy_input/moy_kbd.c`, `MOY_INPUT_KBD_TDECK`): read as its raw
  matrix, its interrupt pin on the `i2c0` row (`kbd_int`), a slow part's
  clock stretch bounded by `[profile.bus] stretch_us`. The board passes it
  as `keyboard=` to `build_desktop`. Its host test is
  `tests/test_tdeck_input.py`.
- **A gamepad on an expansion bus** (the CoreS3's Faces Gamepad3,
  `native/moy_input/moy_pad3.c`, `MOY_INPUT_PAD3`): one byte of buttons at
  an address, read only while its IRQ line is low (`pad_int` on the `i2c0`
  row), mapped bit by bit onto the table's buttons. The board holds it as
  `moy_input.gamepad()` and hands it to `build_desktop` as `face=`: the
  driver (`native/moy_input/moy_face.c`) also takes the Faces Keyboard3 at
  the same address (`native/moy_input/moy_kb3.c`), which becomes the
  T-Deck's matrix, and the console then has a keyboard of its own. Its host
  tests are `tests/test_cores3_input.py`, `tests/test_faces_keyboard.py` and
  `tests/test_gamepad_input.py`.

A new part is a new `moy_<part>.c` beside these, under its own
`MOY_INPUT_<PART>` define, with a host test that drives it over the fake
bus. It joins the shared tree from the first board that carries it, because
the next board with the same module on its connector takes it as it is.

## 13. The capability set and the board's glass tests

The on-glass suite is one, `tests/glass`, for every board. A check says what
it needs (`@glass.needs("wasm")`, `@glass.check("touch")`) and runs on every
board whose capability set holds it; the set is derived from `board.toml`,
so a new board has one the day its file lands:

```bash
tools/board_caps.py cores3
cores3: alloc app attach_only audio backlight bar battery ble brightness caches check:backlight check:battery check:card check:lease check:leds check:mic check:own check:panel check:radio code_area console elf esp32s3 flush fullscreen gfx glass gpio handheld http i2c0 index input kernel lcd lease:gpio leds lua media mic moycore net pages play png prof radio sd serial sh speaker spi2 spine ssh store tty ui uitree usb usbdisk vm_stop wasm web web_addon
```

`tools/board_caps.py`'s header lists where each name comes from: the tier,
the chip, each native module taken, each hardware row and device API, each
row's `check`, and a few board defines.

A row's `check` names the generic check that covers it, with the facts it
reads as `check_<fact>` keys (`check_canvas = [320, 240]` for the panel,
`check_count = 10` for an LED bar); `tools/board_caps.py`'s `CHECKS` lists
them. `check = "none"` with a `check_why` says no check can reach the row.
`check = "own"` says the board's own module holds it:
`tests/glass/boards/test_<id>.py`, which the suite collects only on that
board. The CoreS3's checks its power chip's light, its gamepad, its clock
chip, its amplifier and its LED bar:

```python
C3 = "__import__('moy_cores3')"

def test_the_gamepad_answers_on_its_irq_line(board):
    g = board.pyval("(lambda g: (g.available, g.gate, g.raw, g.errors))"
                    "(__import__('moy_input').gamepad())", strict=True)
    assert g[0] is True and g[1] is True, g
    assert g[2] == 0xFF, "a button reads held at rest: 0x%02x" % g[2]
```

The board's numbers, where a check holds it to one, are
`tests/glass/floors/<id>.py`: a store too small for every fixture at once
(`STORE_ROOM_BLOCKS`), or a compiled cart's frame-rate floor with how it was
measured (`tests/glass/floors/elecrow_p4.py` is a full one). A board with no
floors file runs those checks without the bound.

**The glass map.** `tests/glass_map.json` records where every on-glass check
went when the per-board suites were folded into one, and
`tests/test_glass_map.py` fails a board test it does not know. Each test of
your `tests/glass/boards/test_<id>.py` is one pair whose test and target are
itself:

```json
{"test": "tests/glass/boards/test_example.py::test_the_gamepad_answers", "board": "example", "target": "glass:tests/glass/boards/test_example.py::test_the_gamepad_answers"}
```

A shared check needs no pair for a new board.

**A check new to your board that fails there** lands as a strict xfail
naming its issue, never a skip, so the day it starts to pass the suite says
so: `@glass.xfail_on("example", reason="#N: ...")` on the check.

```bash
python -m pytest -q tests/test_board_caps.py tests/test_glass_map.py
```

## 14. The first board pass

```bash
tools/board.py pass example                 # build, flash, boot, the whole suite, its perf checks
tools/board.py pass example --skip-build    # flash what dist/ has
tools/board.py pass example --no-flash      # a restart, then the suite, on the image the board runs
tools/board.py pass example --no-flash -k touch   # -k goes to pytest, for one area
```

The pass runs a long time; it prints one table at the end, a row a board,
and writes every step's log under the directory it names first:

```
board   image     headroom  passed  skipped  failed  wait  build  flash  boot  suite  total  failing / stopped at
cores3  64460b3d  2056 KB   ...
```

The columns are the commit the image was built from (`+` when tracked
changes sit on top), the headroom the build printed, the suite's counts, the
time each step took and the failing tests by name. Passing is `failed` 0,
no `perf WORSE` or `LOST` on the row, and a skip list you can explain from
the capability set. The suite resets a resettable board at its start and
attaches to an attach-only one as it is, gives the store back at its end,
and leaves the board at its launcher.

`--all` passes the console boards; a headless board is passed by name, and
its checks are `tests/glass/test_web.py` (the browser console it serves,
its live socket, its Wi-Fi setup over the cable), with its numbers as its
perf record. A pass that holds a T-Deck and a headless board adds a pair
stage after the suites (a match between the two); a port needs neither.

The usual failures on a first pass:

- **Every test errors "did not answer `state`".** The suite started before
  the desk was up, or the serial line state is wrong (Step 3's `[serial]`):
  `tools/board.py example wait`, then `state`.
- **A gesture check fails on a board you have been driving by hand.** A
  leftover menu or cart is a dirty desk before it is a regression:
  `tools/board.py example desk`, then run it again.
- **The add-on check fails.** The image was built without the browser
  console it names; build through the pass, which builds the console first.
- **A check fails that cannot pass on this board.** Either the capability
  set claims hardware the board lacks (fix `board.toml`), or the check is
  new to the board (a strict xfail with its issue, Step 13).

## 15. Perf baselines

The suite's perf checks measure the boot, the idle desk, memory at the
start and after the run, and each cart of the roster, and write one record
(`<id>.perf.json` in the pass's log directory). A pass run with `--record`
appends it to the board's history on your machine
(`~/.cache/moybyte-perf/<id>.jsonl`); every other pass gates against that
history and adds nothing.

A new board warms: until it has five records it reports its numbers and
gates nothing, and from its sixth pass each metric is held to the median of
its last runs, inside a band read from their noise
(`docs/testing_2026-12.md` section 5 has the rule). So run the whole pass,
from a clean boot, with `--record` five times on a tree you trust, and
attach the last one's perf block to your pull request.

A metric the board cannot measure is absent, `None` in the record, never 0;
a metric that had a value and measured nothing is `LOST` and fails. A
change meant to move a number is accepted with its issue, never by a wider
band:

```bash
tools/perf_accept.py example "Brick Siege fps" --why "#N: why it moved"
```

`docs/perf/ledger.md` is generated from the maintainers' records by
`tools/perf_ledger.py`; your numbers reach it when a maintainer passes your
board on their bench.

## 16. Reproducibility

```bash
tools/repro_check.py example
```

builds the board twice from clean in two fresh worktrees and compares every
file of its `dist/`. Exit 0 means every file is identical. A difference is
almost always a path or a time leaking into the image from the board's own
files; the build lib's own sources of either are already fixed.

## 17. The image and DRAM ledgers

Every build appends a record of its image, by part, C module and frozen
module, to `~/.cache/moybyte-image/<id>.jsonl`, and prints the move against
the board's last build of another commit:

```bash
tools/image_ledger.py diff example          # what moved between its last two builds
tools/image_ledger.py diff example --all    # every mover, not the top few
```

`docs/perf/image.md` is generated from the maintainers' records
(`tools/image_ledger.py`); put the build's `App image:` and `Image ledger:`
lines in your pull request.

**A board without PSRAM** (the C3 Zero) builds without `MOY_HAS_PSRAM`
(`native/moy_kernel/moy_platform.h`): every PSRAM placement in the kernel is
served from the one internal heap, and a block a PSRAM board hides costs
this one internal RAM. So its image's static internal RAM is pinned:
`[image] static_dram_max` in `board.toml`, which the build checks
(`tools/image_ledger.py dram firmware/<dir> <build dir>`) and fails over the
pin, and also more than its slack under it until the pin is lowered. On
such a board every resident task or buffer is measured there before it
ships; `firmware/esp32c3_zero/README.md` has what that cost and how.

## 18. The host tables a board joins

Some host tests carry a row per board on purpose: a board missing from one
is a decision nobody made. `tools/new_board.py` adds the board to each
table beside its twin, as the twin is; check each row it wrote, and on a
board made by hand, run the host suite and add the row each failure names:

```bash
make test
```

A copy of the CoreS3 under a new id, added to git and run through the
board-reading host tests, fails exactly these until the board joins them:

| the failing test | what to add |
|---|---|
| `tests/test_board_caps.py` (an own check with no module) | `tests/glass/boards/test_<id>.py`, where a row says `check = "own"` (Step 13) |
| `tests/test_board_routing.py` (the gc mark stack) | the board's directory in `GC_STACK`: `"psram"` on a board with PSRAM, the depth its `mpconfigboard.h` sets on one without |
| `tests/test_board_pass.py` (every board builds at once) | the count of console boards per chip in that test |
| `tests/test_licences.py` | the board's id in `tools/make_licences.py` for each vendored part its image compiles in, then `tools/make_licences.py build` to write `runtime/system/licences.py` |
| `tests/test_firmware_release.py` (every board publishes by its partition table) | the app image's name in `tools/publish_firmware_release.py`'s `OTA_IMAGES`, or `NO_OTA` for a table with one app slot and no OTA |
| `tests/test_site_flash.py` (every board and only the boards) | the board in `no_site_card`, with why, until a maintainer gives it a card on the site's flasher |
| `tests/test_installer_layout.py` (the one-slot boards) | the board's directory, where its table is `factory` beside one OTA slot |
| `tests/test_store_image.py` (a pack that outgrows a store) | the board in its `BOARDS` |
| `tests/test_tools_smoke.py` (`check_docs.py`) | a README of the board's own: `tools/check_docs.py` fails one copied from its twin |

Three more the tests do not catch, which a console board needs all the
same: its name in `device/moy_ota.py`'s `BOARD_NAMES` (what About and the
terminal call the board), its memory shares line in
`native/moy_play/moy_play.h`'s `MOY_SHARES_LINES` beside
`tests/test_shares.py`'s `CONSOLES` (Step 4; a board whose
`MOY_SHARES_BOARD` names no line runs with no shares, and nothing says so),
and its Makefile targets (Step 6). The failing test names its table; read
the comment above it, which says why the table exists.

## 19. Hand the port in

Update the docs that list the boards: the board's own `README.md` (its
hardware, every pin with its source, how to reach download mode, and what
is not yet confirmed), the root `README.md`'s "What it runs on" table and
its flash commands, and `CLAUDE.md`'s list of `firmware/` directories. Then:

```bash
tools/check_docs.py          # every backticked path resolves, no prose copied
tools/preflight.sh           # the host suite in CI's image, and every board's image
```

Preflight is the gate a pull request is merged on; say in the pull request
what it reached.

Open a pull request against `dev` (GitHub offers `master`; switch the base),
every commit signed off (`git commit -s`), with:

- the board's `tools/board.py pass example` table from a full pass, and its
  perf block;
- the build's `App image:` and `Image ledger:` lines;
- what the board does not do yet, and each strict xfail's issue;
- where each hardware fact came from (the README carries it).

The maintainers then pass the board on their own bench, give it a card on
the site's flasher (`site/build.py`'s `BOARDS` and
`tools/fetch_ci_firmware.py`'s `BOARDS`, removing its `no_site_card` entry),
publish its images in a release, and regenerate the ledgers.

**How the board gets its updates.** The build stamps the board's `[board]
ota` id into the image (`moybyte_ota_identity`), and the image asks its
channel for `latest-<id>.json`, a manifest signed with the project's release
key. A release (`make release`, a maintainer's) builds every board from one
commit, signs each board's app image named in
`tools/publish_firmware_release.py`'s `OTA_IMAGES`, and publishes the images,
the manifests and the board's official carts. The suite's OTA checks
(`tests/glass/test_ota.py`) run on your bench like every other check: they
hold the verifier, the rollback confirm and the pending marker under the
key the image carries, and need nothing published.

## What to take

These are the shared bodies a port takes as they are; a board that
re-derives one has found a bug the shared copy already fixed:

- **The panel compositor**: the kernel's `moy_glass.BandedCompositor` for a
  panel the board pushes (`native/moy_glass/`), `DsiCompositor` and
  `RotatedCompositor` for a P4's DSI panel. A board constructs one over its
  native panel module. On a 320×240 panel the games draw into its buffers, and
  it keeps a game's last picture under the next frame: `dma_copy=True` puts
  that copy on the GDMA engine, for a board whose panel DMA reads internal
  SRAM alone and has shown it on glass. A lever the board lacks is the attribute's absence on
  that module, never a zero.
- **The flush engine**, `native/moy_flush`: the feeder, the bounce slots,
  the handoff and the meters, behind three transport hooks a panel module
  supplies. Its header is the authority, and `tests/moy_flush_harness/`
  compiles it on a host with no board attached.
- **The frame loop**, `native/moy_kernel/moy_loop.c`: the board's
  `run_desktop` builds its hardware and hands the console to it.
- **A second kind of the same board**, where one image cannot serve both chips
  it is sold with (an ESP32-P4 of v1.x and of v3.x): a `[variant]` table in its
  `board.toml` and one call in its `build.sh`, never a second directory
  (`native/p4/v3.md`).
- **The boot spine**, `device/desktop_spine.py` (and `device/p4_desktop.py`
  over it on a P4).
- **The input drivers**, `native/moy_input/`: one mapping and no-news body
  for every touch controller (`moy_touch.c`), each part's protocol in one
  file.
- **The PERF line**: the kernel writes it (`native/moy_kernel/moy_perf.c`)
  and `runtime/system/perf_line.py` is its field table. A board emits the
  same fields as every other and `-` for what it cannot measure.
- **The on-glass suite**, `tests/glass`: the board's capabilities choose its
  checks, and its own hardware's checks are its one module.
- **A chip's platform mechanics**: a port on a chip already in the fleet
  takes its rows of `docs/chip_divergences_2026-12.md`, and a new branch on
  the chip in `native/` is named there (`tests/test_chip_divergences.py`).
