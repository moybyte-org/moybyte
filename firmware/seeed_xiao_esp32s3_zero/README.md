# Zero — Seeed XIAO ESP32-S3, the headless cart-store companion (#41)

The re-based Zero (moycore plan §3.2, owner call 2026-08-12; tree re-provisioned
2026-08-25 on the sync RPC's landing): the **browser runs the whole console**
(the wasm head), and this board is the piece a browser cannot be — the kid's
cart store on real flash. It serves the wasm bundle + `carts.json` and applies
`POST /sync` write-backs through the same `moy_webhost`/`moy_sync` every
console board runs, so a cart made in the browser lands on this flash within a
second of its commit and comes back on the next visit. Console in your pocket;
the screen is whatever browser is nearby.

The predecessor tree (the "browser is the GPU" streaming port) died with the
2026-08 streaming sunset and was deleted 2026-08-17 (`931ede6`); git history
has it. Nothing here descends from it except the hardware facts below.

## A real board since 2026-08-29 — and what that replaced

This board spent 2026-07..2026-08 running **stock MicroPython** with the shared
modules PUSHED here as plain files by `provision.sh`. There was no ESP-IDF
build, no frozen image and no OTA, and `board.toml` said so in capitals:
*"DELIBERATELY NOT A BUILD TARGET … If this board ever earns a frozen image, it
graduates to the ordinary port-kit shape and this file grows the sections."*

That was the right shape for a spike. A push is a sub-minute dev loop, an
ESP-IDF build is not, and nothing needed freezing that a `cp` could not deliver.
**The owner reversed it on 2026-08-29**, and the graduation is the one that
paragraph predicted: `build.sh` over `tools/esp32_build_lib.sh`, a
`boards/MOYBYTE_ZERO/` board def, and `board.toml` grown its `[modules]` /
`[native]` / `[flash]` sections.

What ended the no-build arrangement is that the board stopped being a spike and
became the thing a kid's carts actually live on. Three properties a pushed tree
cannot have started to matter:

- **The browser console is the page the image names.** The image carries
  the digests of the pack it was built with, so the page a board serves
  cannot drift behind the board serving it. Its console is online (board.toml's
  `[web] console`, owner, 2026-11-26, as the C3 Zero's): `/` serves the loader
  (`docs/web_console_online_2026-11.md` §3), which boots that pack from the
  browser's cache or a mirror, and the store keeps no copy unless its owner
  chose Works offline in the page's Settings (the board then installs the
  add-on its image fits and serves its own pack:
  `docs/web_console_online_2026-11.md`'s owner paragraph of 2026-11-26).
  The add-on is nearly the whole of the store's room beside its seed carts
  (`tools/store_image.py --check`), so an installed app or two more and the
  row says it does not fit, with both sizes.
  This board had
  no image, so it was the last place the drift survived — its bundle was only
  ever a copy somebody pushed.
- **A second app slot**, so the board can be updated by anyone who is not
  holding a cable. It is headless and lives on a shelf; a cable is a real cost.
- **One declaration of what it runs.** The module set was a `cp` list in a shell
  script — the exact thing that falls behind the code it is a list of, which had
  already happened here once (`moy_store.mjs` became an asset the worker
  imports and the hand-list missed it the same day, which is a
  console that cannot boot). `board.toml` is the declaration now, and
  `tests/test_staging_closure.py` derives this board's frozen set from it and
  asserts every import of every staged module resolves on this target — the same
  net every console board rides.

`provision.sh` survives and **changed jobs**: it provisions the credentials and,
with `--password`, the password browsers pair with, installs the official
carts, and keeps the module push as an opt-in dev loop. The image carries its seed carts (the core carts, every app,
five games and Pin Light) and seeds them as a console seeds its own; every other system
cart but a test fixture is an official cart its release publishes, which the browser console
the board serves adds and removes: its Get Carts asks the board through the
sealed `/official` (`zero_host.make_official`), and the board fetches the
cart from its release and writes its own store. The same page lists and
installs the carts of moybyte-org/carts beside them (owner, 2026-11-18), or
of the indexes the board's `/moy/system/sources` names, through the same
installer and checks a console's Get Carts makes (`docs/os_2026-11/system.md`
§6): the licence of an external file, the install prompt, and room in this
store. A cart that, with its external files, needs more room than the store
has free is refused before anything is fetched, the page saying both sizes
("Not enough room: needs …, … free."); Doom, with its WAD, does not fit.
Those fetches are https, so the image carries ESP-IDF's common CA bundle as
the consoles do (its `sdkconfig.board`): every https request but the
updater's verifies the server's certificate. See "Provisioning" below.

## Build, flash, look

```bash
make firmware-build-zero                             # -> dist/zero/
make firmware-flash-zero PORT=/dev/ttyACM0           # merged image at 0x0
make firmware-monitor-zero PORT=/dev/ttyACM0         # the only way to watch it
tools/board.py pass xiao_zero c3_zero                # build, flash, reset, both Zeros' suite
```

The Zeros run the one on-glass suite (`tests/glass`), their checks in
`tests/glass/test_web.py`: Improv over the cable to a bench network
(`MOYBYTE_BENCH_WIFI`), the browser console this board serves, the live
socket's echo and the RAM it costs; with a console in the same pass, the
pair stage (`tests/glass/test_pair.py`) plays a page's match against it,
beams with it each way, and runs Moy Mesh over LoRa with a T-Deck. It reaches the
board over Improv and the raw REPL (Ctrl-C stops the store host, a soft
reset starts it again) and gives the store back as it found it.

`tools/board_flash.py` reads the offsets from this board's `board.toml`
`[flash]` block and erases otadata first, so a board that has taken an OTA boots
the slot the cable flash just wrote.

**The website flashes this same image**, since 2026-08-29 — `site/build.py`'s
`BOARDS` carries the card, and `tools/publish_firmware_release.py` reads that
same table to publish the asset the page serves. Both tables read the reset
pair off this board's `[flash]` block, so the page asks for the default reset
(esptool-js takes its USB-Serial/JTAG path off the `303a:1001` PID and drives
this board into the loader exactly as it does the Guition) and the hard
reset after it (`site/build.py` `HARD_RESET_LINES`), so nobody replugs the
board; holding BOOT while plugging in is the escape hatch on the card.

**A table-changing flash WIPES THE STORE.** The partition table puts `vfs` at
`0x720000` (since 2026-11-07; `0x6A0000` from 2026-10-18, `0x620000` from
2026-10-07); a board flashed under
an older table, or the stock MicroPython one, has its filesystem elsewhere, so
the new image comes up on a freshly formatted store (`tools/board_flash.py`
erases the moved store's first blocks and says so). A table change needs a USB
flash, and an OTA'd Zero keeps the table it was last cabled with: OTA writes
the app slot, never the table. Run
`./provision.sh` afterwards to put the credentials and the password back; the
carts the image carries seed themselves on the next boot. A kid's browser-made
carts are not lost by this — the browser keeps its own copy in OPFS and syncs
them back on the next visit — but anything that existed *only* here is.

### The image

- **8MB flash, two OTA slots** (`boards/MOYBYTE_ZERO/partitions-moybyte-zero.csv`).
  The console S3 layout does not fit 8MB, and the failure is not a build error:
  the bootloader rejects the table and the board boot loops with no console at
  all. That was learned here — see the hardware facts below — so this table is
  authored, not inherited. It has no coredump partition, where every console
  board's has one (2026-11-09; the CSV says why), and the image builds with
  `CONFIG_ESP_COREDUMP_ENABLE_TO_NONE`.
- **What makes two slots fit** is that the image is headless: no console, no
  canvas, and only one shared native module. Measured on the first build,
  2026-08-29: **2,158,384 B of a 2,883,584 B slot, 708 KB headroom**, against
  the Guition's 3,668,096 B the day before. The baked browser console grew
  the image past its first headroom floor, 256 KiB (`[image]` in
  `board.toml` says why each floor), so on 2026-10-07 the slots became
  **3 MiB** (`0x300000`) and the store
  the 1.875 MiB `vfs` at `0x620000`, sized for the kernel's native modules to
  cross onto this board. The console kept growing: at 2,913,328 B the image
  had ~226 KB of headroom against the 200 KB floor, so on 2026-10-18 (owner)
  the slots became **3.25 MiB** (`0x340000`, at `0x20000` and `0x360000`) and
  the store the **1.375 MiB** `vfs` at `0x6A0000`: 494,544 B (483 KB) of
  headroom. The byte arithmetic that sized the store (seed carts ~820 KB, so
  ~600 KB left for a kid's own) is not its capacity: the store is littlefs on
  4 KiB blocks, a file under ~128 B inlines and every other file costs a whole
  block, a folder two, and each seeded cart keeps its manifest's backup (`.manifest.json.moybak`). The
  full roster's ~180 files and ~37 folders filled the 352 blocks of the
  1.375 MiB `vfs` (measured on glass 2026-10-23: the 31st cart's `mkdir` got
  ENOSPC and a kid's cart had no room), so this board's build leaves the two
  speed-test carts out of its roster (`--skip` in `build.sh`; owner,
  2026-10-23). The boot line says `the store is FULL` when a seed fails that
  way. On 2026-11-07 (owner) each slot grew by 256 KiB to **3.5 MiB**
  (`0x380000`, at `0x20000` and `0x3A0000`) for the terminal (below), and the
  store became the **896 KiB** `vfs` at `0x720000`, 224 blocks, with no backup
  of the store: the table change wipes it and the roster seeds the empty one.
  The whole roster overfilled it (on glass that day: 17 carts in, no block left
  for the system folder), so the same day (owner) the roster was cut to the
  apps, one desktop and five games, the shell's own carts first (board.toml's
  `[roster]`), and the seed stops while `zero_host.SEED_RESERVE` (96 KiB) is
  still free, so
  the system folder (`/moy/system`: the password, the SSH host key, the
  browsers' keys) and a kid's carts always fit. The CSV carries the byte arithmetic and what would falsify it; the build prints the headroom on every run and fails on an
  overflow (#168); the board's headroom floor (`[image] headroom_floor_kib` in
  `board.toml`) is an alarm that fails the build while there is still room, and
  the board.toml says why.
  On 2026-11-17 the browser console left the image for its add-on cart and
  the slots became 2 MiB. Since 2026-11-26 (owner) they are **2,496 KiB**
  (`0x270000`, at `0x20000` and `0x290000`), for the Lua tier the apps'
  services run on (#256), and the store is the **3 MiB** `vfs` at
  `0x500000`, the carts': the console is online, so neither the
  website's install nor the cable flash puts an add-on in it, only its
  owner's Works offline
  (`tools/store_image.py --check` gives the room the carts take). A board flashed with an
  older table takes the new one only by cable (OTA writes an app slot,
  never the table, and the new image does not fit the old slot): the cable
  flash erases the moved store, the image seeds its carts on the first
  boot, and the browser's sync brings back the carts it holds.
  The image's roster is the core carts (`moy_seed.CORE`), every app, the
  five games (board.toml's `[roster] image`; owner, 2026-11-17) and Pin Light
  (2026-11-18), seeded as a
  console seeds its own (`zero_host.seed_carts`): present unless the kid
  removed one (`system/removed`, which the page's delete and Get Carts'
  remove write), a newer one in a new image replacing the store's with its
  saves and config kept. Before the seed the store opens through the
  consoles' door (`zero_host.sweep_carts`, `moy_seed.sweep_store`), which
  takes the folders of retired seeds once per generation, and holds
  `installed.json` to the carts folder (`moy_seed.keep_record`), so the
  entry of a cart the page deleted goes with it. The other system carts, but the test fixtures,
  are official carts the release publishes in `carts-xiao_zero.json`, which the page this board
  serves installs (`/official`, beside moybyte-org/carts'); after an update the board brings the ones
  it holds to the new release (`runtime/carts/web_addon.py`). The image's headroom is in
  `docs/perf/image.md`.
- **The seed roster is in the image, COMPRESSED** (2026-08-30). This board
  carried no carts at all until then, and both forms were **built** to find out
  why. With the plain `carts_data.py` the console boards freeze, this image is
  **2,830,672 B of the 2,883,584 B slot — 51 KB left**: it fits, under the
  board's headroom floor and so a failed build, in a slot paid for twice. With
  the same 35 carts as one raw-deflate stream each it is **2,399,232 B — 473 KB
  left**, against **2,194,112 B / 673 KB** for the image that carried no roster
  at all. `tools/gen_device_carts.py --packed` emits it (201,716 B of blobs
  against 731,592 B of plain source); `zero_host.seed_carts()` inflates it
  into the store one cart at a time, through MicroPython's built-in
  `deflate`.
- **The frozen set is `board.toml`.** This is the one board whose
  `[modules.shared]` is an ALLOWLIST rather than a denylist, and its board file
  argues the case at length: a denylist is right when the source tree's default
  answer is yes, `runtime/` IS the console, and this board is not one.
- **The shared C modules are the store, the kernel's floor, the links,
  `moy_web` and the terminal (`moy_sh`, `moy_tty`, `moy_ssh`).** Every other one is denied with the hardware or the workload that
  is missing. The driver halves with no caller here are off in the board's own
  files: wired Ethernet, WPA-Enterprise, the port's `espnow` module and I2S
  (`sdkconfig.board`, `mpconfigboard.h`), because every slot byte comes off
  the store twice and the headroom floor is not the lever. The radio's
  ESP-NOW is the kernel's link, which the live socket relays (below).

## Provisioning (the store, not the modules)

```bash
./provision.sh [--modules] [--no-carts] [--no-console] [--clean] [--password] [/dev/ttyACM0] [wifi.json]
```

Default: make the directories, install the official carts (`--no-carts` skips them), optionally write the credentials and
(`--password`) the board's password, reboot, and print where to pair. Every
write is checked on the board: one it refuses (a full store) stops the script,
non-zero, with what the board said. The official carts are
`tools/board_flash.py`'s `install_carts`, which a cable flash runs too: every
official cart the store holds at an older version that the image does not
carry (the image's own are its seed's), the kid's saves and config kept; the
store's reserve (`zero_host.SEED_RESERVE`) stays free, and a cart it does not
fit is named. Every `mpremote` call it makes has a deadline, and a board that
stops answering is named with the cure (unplug and replug it).

`wifi.json` is the console's own store shape
(`{"networks": [{"ssid", "password"}]}`) and is a secret — never in the repo.
Reading one off a console board over its dev channel works. **Omitting it is a
supported answer**: a board with no credentials hosts its own setup AP (below),
and re-running the script without the argument leaves an existing
`/moy/wifi.json` alone.

`--password` asks for the board's password twice, never echoed, hashes it on
this machine (`ssh_service.hashed`, the console's `passwd` form) and writes
`/moy/system/password`; the plain password never reaches the board. It is
what a browser pairs with (below), and a board with none can pair no browser:
the script says so at the end, and a board that kept one from an earlier run
keeps it.

### The flags, and the one hazard they exist for

`--modules` pushes the image's own module set as plain files: a **dev loop**,
a push is a second, a reflash is minutes. The browser console is not among
them — the loader boots it from a mirror.

The hazard is that MicroPython searches `/` before `.frozen`, so a pushed `.py`
outranks the image's own copy **on every boot after it**, silently and forever,
while every diagnostic still points at the firmware. Three things answer that:
the push is a flag rather than the default, `--clean` removes exactly what
`--modules` put there, and `zero_host.serve()` prints a loud
`ZERO NOTE: pushed copies are SHADOWING the image for: …` line at boot.

Neither list is written in the script. The module list comes from `board.toml`
(the same call the build stages from) and the asset list from the webhost's
own table (`native/moy_net/moy_webhost.c`); a hand-list is what broke this board once already.

## Updates, on a board with no screen

Every other board triggers and reports an update on its own glass — Settings →
UPDATE ONLINE, a progress bar, and a banner naming what the last install did.
This one has no glass, so the same `moy_ota.OtaUpdater` is driven by
`zero_host.ZeroUpdate` and reported as JSON.

**The two routes are `device/moy_webhost.py`'s, on every board** (2026-08-29).
They lived here alone until then, which made "the browser can update the board
that serves it" true on exactly one board of four. What stays this board's own
is the BACKEND behind them: `ZeroUpdate` drives the install slice by slice in
the poll loop, where a board with a screen instead hands its glass back
(`console_webhost.ConsoleUpdate`) and lets its own update screen do the work. The
two are not one class behind a flag, for the reason `confirm_when_serving` is
not one with `confirm_when_healthy`: the backend is where the claim about this
hardware lives.

**The trigger is a request, not a timer.**

```
GET  /update            → the running version/label/channel/slot, the PREVIOUS
                          install's verdict, and live progress
POST /update            → {"action": "check" | "install" | "cancel", ...}
                          answers immediately; the work runs in the poll loop
```

Both methods are sealed to a paired browser's session. There is deliberately **no read-half exemption**: what a
GET reveals is which firmware a specific board on somebody's home network is
running, which is a shopping list for whoever wants to hand it an image — the
same call `/gpio`'s GET was brought under on 2026-08-25. The doctrine and its
reasoning live in `device/moy_webhost.py`'s SECURITY docstring; this endpoint is
an instance of it.

**A boot-time check runs, and installs nothing.** Once the running image has
certified itself (below), the board checks the manifest once, prints the result
on serial, and caches it for `GET /update`. Installing takes a paired browser's
request — the same act of consent that gates every other write here.

**There is no auto-install, and there was one for a day.** `"ota_auto": true`
in `/moy/zero.json` made the boot check install what it found, off by default;
the owner deleted it on 2026-08-29. It was a one-board divergence — no other
board in this tree has any auto-install concept, and a console board takes two
deliberate human acts, opening the update screen in Settings and confirming —
and nothing ever wrote the flag, so reaching it meant hand-editing a JSON file
over the cable. Unattended firmware replacement, on the board holding the only
local copy of a kid's carts, down a path that had never run on hardware, is not
a thing to carry even switched off. **Where the request comes from instead: the
browser console this board serves** (landed 2026-08-29). The browser is this
board's screen, so the page carries a firmware strip that shows the running
version and the previous install's verdict, asks the board to look, offers what
it found, and then displays the download and the flash as they happen. Two
taps, which are this board's spelling of the two the other boards take on
glass.

**How a human learns it happened**, three ways, none of them a UI:

- **serial** — every transition prints a `ZERO ota:` line, and the boot line
  names the running label.
- **`GET /update`** from a paired page — including `last`, the previous install's verdict:
  `ok` (the slot we pointed the bootloader at is the one running) or
  `rolled_back` (the bootloader gave up on it). That is the headless replacement
  for the console's notice banner, and it is why the pending marker is cleared
  at the CONFIRM rather than at the read.
- **the page itself** — the loader boots the pack the running image names, so
  a board that updated is serving a different console the next time it is
  opened.

**The rollback confirm is the one piece of OTA that could not be reused.**
`confirm_when_healthy` waits for frames on the glass, and this board paints
none: a constant there would certify every image unconditionally, and a zero
would roll every image back. So `moy_ota.confirm_when_serving` takes the
evidence this hardware can give — the store host is up and listening on a joined
network — and counts poll iterations survived after it. An image whose host
never comes up never confirms, which is exactly the image the bootloader should
take back.

The board id inside a signed manifest is **`xiao_zero`**, which is also the
name every tool takes and the `latest-xiao_zero.json` a device asks for. Channels are the
repo's two: `dev` → beta/`unstable`, `master` → stable.

## First setup over the cable: Improv (2026-11-24)

The flasher on os.moybyte.com, My consoles or any other Improv Wi-Fi client
names this board, puts it on a network and gets its address back over the
USB cable; `docs/web_console_online_2026-11.md` §7 is the authority. What
is this board's: `MOY_IMPROV` in its mpconfigboard.h, the store host's
answers in `device/zero_improv.py` (from the setup access point too, which
a join over the cable ends without a reset), and the REPL kept as the
recovery console, Ctrl-C included.

## First-run setup, with no cable (`zero_setup.py`, #41)

The radio is the kernel's WiFi driver (`native/moy_net/moy_wifi.c`): the
station, the access point beside it (its provisioning mode) and the mDNS name
are C, and so are the setup form's HTTP transport (the kernel's webhost, every
path parked for `zero_setup`'s `SetupServer`) and the portal's DNS responder.
What stays Python is the form itself: the page, the parse, the validation and
the two files it writes.

A board that cannot join anything does **not** print and give up — it becomes
its own network for as long as it takes to be told about a real one:

```
boot → connect() finds nothing joinable
     → SoftAP `moybyte-zero-XXXX`  (open; the suffix is the AP MAC's tail)
     → join it from a phone; the form opens by itself (or open http://192.168.4.1/)
     → name + the board's password + a network from the scan + its password
     → saved → reboot → STA, as normal
```

The form is one small self-contained page on **port 80** (a phone types
`192.168.4.1`, not `192.168.4.1:8080`) — the same argument that moved the
serving half onto 80 on 2026-08-29, so both are there now and never collide,
because a board either serves or hosts this AP and never both. It is a plain
`<form>` — the page's only script fills the network list, offers the reveal on
the password field and tells you what the scan found, so a phone with a broken
script still has a page with a correct static state to type into. The AP is
**open on purpose**: there is nothing behind it but the form, it comes up
whenever no saved network answers, and the secrets that cross it belong to the
person standing next to the board. On a board with no password yet, what it
costs is that a neighbour in range during that minute could configure the board
first; what it buys is a setup that needs no printed key and no instructions. A
board that already has a password asks for it on the form too, and takes five
wrong answers a boot (`zero_setup.CURRENT_TRIES`).

**It is a captive portal since 2026-08-29, reversing this port's own recorded
decline** (the argument, its price and what would reverse it back live in
`zero_setup.py`'s docstring, which quotes the decline verbatim). The kernel's
responder (`native/moy_net/moy_dns.c`) answers every name on :53 with the AP's address and every unserved `GET` is a
302 to `http://192.168.4.1/`, so a phone's connectivity probe reaches this board
and gets an answer it did not expect — which is what makes both platforms open
the form without anybody typing an address. It works because ESP-IDF's SoftAP
DHCP already hands out the AP's own address as the DNS server
(`CONFIG_LWIP_DHCPS_ADD_DNS`, `y` in this board's generated sdkconfig), so
nothing has to be configured for the queries to arrive. **The portal is optional at every step**: a responder that
cannot bind :53 prints one line and setup serves exactly as it did before, and
answers carry TTL 0 so nothing this board says about a name outlives the phone's
stay on the AP.

Setup writes three files: the network into `/moy/wifi.json` (**merged** — the
new one goes first, since `connect()` walks the list in order, and older ones
are kept so a board set up elsewhere still comes up at home), the name into
`/moy/zero.json` and the password's record into `/moy/system/password`. From
then on the name is the mDNS label and the password is how a browser pairs.

## Its Wi-Fi, from its page (2026-11-25)

Once it serves, the page is where its networks are managed: the console's
own Wi-Fi panel, the bar's glyph and the Settings row are this board's
(`firmware/web_runner/wifi_link.py` over its sealed `/wifi`,
`device/page_wifi.py`; both Zeros). The page lists the saved networks by
name only (a password never leaves the board), scans by asking and polling,
and saves or forgets one without leaving the network it is on. Choosing
another network MOVES the board, and the page reaches it over the one it
leaves, so the panel asks first (Cancel, Save for a new network, Move); the
board answers, then gives the new network 15 s, saves it first in the list
only once it has an address, and otherwise goes back to the old one for up
to 15 s and says why there. A move that worked leaves the page with no
board: it says where the console went (`<name>.local` on the new network),
its card's Open goes there, and its Wi-Fi reads "moved to" that network. A board that reaches neither network walks
every saved one and resets into setup with none.

## Its backup, from its page (2026-12-28)

Settings, About, Backups on the page keeps this board's store on the
computer: the archive a console writes to its card, made as the browser takes
it (`device/page_backup.py` through `zero_host.Backup`, both Zeros), so the
store needs no room for it. Nothing is put back here: a restore is confirmed
at a console's own screen.

## The sign-in gates everything (2026-11-07)

The browser sign-in is the console's (`docs/os_2026-11/system.md` §3; the
protocol `native/moy_net/moy_seal.h`), and this board's host is an instance of
it, its keys file `/moy/system/webkeys`. What is true *here*:

- **A browser pairs with the board's password.** A console pairs by its QR
  too; this board has no screen to draw one, so a board with no password pairs
  no browser. Setup's form takes one; `provision.sh --password` sets one for a
  board that never saw that form; and a board set up over the cable takes
  its first from the browser its Improv answer's claim reaches (below), and
  a new one the same way at any time (My consoles' "Manage by cable",
  `docs/web_console_online_2026-11.md` §7). Pairing runs SPAKE2+ against the stored
  record, so the password never crosses the network, a copy of the record
  pairs no browser, and the browser keeps a key of its own from then on.
- **Every route but the boot files, `GET /sync` and the live socket's probe
  and upgrade is sealed** to a paired browser's session: the store's pulls
  and pushes, and `/gpio` and `/update` on both methods — see the Pins and
  Updates sections for why neither `GET` is free.
- **The page signs in on its live socket and asks there alone**
  (2026-11-26; `native/moy_net/moy_live.c`, THE SIGN-IN and THE REQUESTS): a
  socket opened with no session carries the sign-in and nothing else until
  it is sealed under the session that sign-in made, and over HTTP this
  board refuses `POST /auth` and every sealed route 410 `{"error":"live"}`.
  The backoff counts the socket's source as it counts a connection's.
- **Forgetting a browser** is `passwd -r ID|all` over SSH (below), or deleting
  `/moy/system/webkeys` over the cable (every browser pairs again). Changing
  the password forgets no browser.
- **What stays open is the console's own boot files, `GET /sync` and the
  live socket's probe and upgrade.** A browser has to load the page before it
  can ask for anything, the page has to know a board is here before it knows
  to ask, and it signs in on the socket the probe names. `/sync` also names the
  pack's two digests and whether the board serves its copy, which the page's
  own address already names to anyone who asks for `/`.

## The terminal (2026-11-07)

The consoles' C shell (`native/moy_sh`), its face over a stream
(`native/moy_tty`) and the SSH server (`native/moy_ssh`), with SFTP
(`docs/os_2026-11/system.md` sections 3 and 4). The browser is this board's
only screen, so the browser console's Terminal on the page it serves is the
shell's first face (the live socket's terminal channel, sealed to a browser
paired with the board's password, `native/moy_tty/README.md`); SSH is the
other:

```bash
ssh moybyte-zero-e55d.local            # any user name; the board's password
sftp moybyte-zero-e55d.local           # the files tree, the store at /moy
scp file moybyte-zero-e55d.local:/moy/ # scp -s before OpenSSH 9.0
```

The name is the board's (`zero_host.board_name`): the one its owner gave it
(the setup form, Improv, Settings' Name), else its own, `moybyte-zero-` and
the last four hex digits of its access point's MAC, as its setup network is
named, so two Zeros on one network never share one and it never changes
across boots. The mDNS responder probes for the name before it claims it.
The boot prints it (`ZERO ssh: serving as NAME.local`), and Improv's
answer is its URL.

- **The password is the board's one** (`/moy/system/password`): the one a
  browser pairs with, set by the setup form or `provision.sh --password`, and
  changed with `passwd` in the shell (asked twice, unseen). With none set no browser pairs, so
  there is no Terminal, and there is no SSH.
  `ssh-copy-id` keys go to `/etc` (`/moy/system/authorized_keys`).
- **The C built-ins only**: a WASI command needs the wasm engine, which
  this board denies (board.toml says why). `zero_shell.py` is the
  door into Python: `passwd` (its `-l` and `-r` over this board's webhost),
  `df`, `mem` and `ps`. The other role commands (`python` among them) say
  "not served here", `settings` and `pkg list` being the store's C; what
  only a console answers (its processes, `/proc`'s and `/dev`'s rows)
  answers as a console's shell does with its VM stopped.
- **No WiFi lease**: the station and the board's `.local` name are up
  while the board serves, so the server rides them
  (`runtime/system/ssh_service.py`).
- **`wifi` is the page's Wi-Fi panel over SSH**: the door serves it over
  the panel's backend (`device/page_wifi.py`): the station, a scan and the
  saved networks; `join` moves the board as the panel does, its way back
  included, and asks first (`-y` says yes), since the session ends with the
  move; `forget` refuses the network in use, which the next boot would not
  find.
- **No frame**: what a session must do on the VM's task (the store's files,
  the door) is served by the serve loop's `zero_shell.tail()` each turn
  (`moy_tty.tail()`), about every 10 ms.
- **The console's palette without the toolkit**: the shell links the palette
  alone (`native/moy_sh/moy_sh_palette.c`, 256 bytes), so `neofetch` draws Moy
  in colour and a full-screen app's colours reach the client as the console's.

## Local multiplayer (2026-11-24)

The browser console this board serves plays a match with a console, or with
the page another Zero serves, on this board's radio (`docs/netplay_v1.md`
section 5). The page runs the cart and the match; this board runs no game.
It keeps one sealed WebSocket from the page (`GET /live`, the live socket of
#256, `native/moy_net/moy_live.h`), served on a task of its own, and moves
the link channel's frames between it and its ESP-NOW unchanged. The page's
sign-in and its sealed requests ride that socket too, and only that socket
(`native/moy_net/moy_live.c`, THE SIGN-IN and THE REQUESTS), answered by the
webhost in its poll, so an open page is one connection to this board.

- **The radio is up while the page holds it**: a match's run brings it up
  over the station and its end, or the socket's, takes it down. The station
  runs with no power save from its start (`native/moy_net/moy_wifi.c`), as
  every board's does; a board with a screen rests it only while its idle
  ladder has the panel dark, and a Zero has no ladder. Modem sleep is what
  held a page's frames to the router's beacons. The station stays associated, so the match plays on the
  router's channel, where a free console finds it by its probes.
- **The page's address on the air is this board's MAC.**
- **Its link's frames leave at 1 Mbps**, whatever rate the page asks
  (`MOY_LINK_DSSS` in `mpconfigboard.cmake`): at the station's full power a
  console hears none of this board's OFDM beam chunks, and every 1 Mbps one
  (`docs/netplay_v1.md` section 4).
- **Python carts play matches here as Lua carts do**: the browser's VM
  computes floats as the consoles' does (REPR_C singles), which the netplay
  doc makes part of the lockstep contract.
- **One page at a time, the newest** (owner, 2026-11-25): a second signed-in
  page's socket takes the board, and the page that held it closes 4001
  `taken` and shows "Another browser signed in to this console, so this one
  was disconnected" with one button that takes it back. Neither page asks by
  itself, so two never take it from each other in turn
  (`native/moy_net/moy_webauth.c`, `moy_wa_take`; `firmware/web_runner/worker.js`,
  TAKEN). Sessions are several at once on every board; the live socket and
  the web terminal are one page's.
- What a match costs this board (internal RAM, the largest block, the
  round trip with power save and without) is on #256.

## Button Mode (`device/zero_button.py`)

Three taps of `BOOT` (GPIO0) within 1.5 s turn the board into a one-button
wireless controller, as on the C3 Zero: the store host stops, which ends the
page's socket and drops the pin leases it held, and the radio speaks the
console link's port 42 (the module's header has the frames), the user LED
(GPIO21) showing what the host asks. GPIO21 is on the pin allowlist below,
so a service that leased it holds a pin Button Mode drives; Button Mode runs
until a 5 s hold of `BOOT` or `RST`, and its end is a reset, which returns
every lease.

## Pins (`native/moy_net/moy_gpio.c`, #9)

The other half of "the browser is the console, this board is what a browser is
not". A cart running in the browser calls `pin_write` / `pin_read`; while
the page's live socket is open they ride its device channel as the kind
`pins` (`native/moy_net/moy_live.c`, THE PINS): each frame's writes leave
right after it, and this board pushes a watched pin's level when it
changes. With the socket shut, the page batches them and POSTs to whoever
served it. Both are one op (`moy_gpio_op`), so the allowlist and the leases
below are the same either way.

```
GET  /gpio   → {"v": 1, "pins": [...]}             the allowlist
POST /gpio   → {"v": 1, "ops": [...]}
             → {"ok": n, "reads": {"<pin>": 0|1}, "err": [...]}
```

Both are sealed to a signed-in session (`docs/os_2026-11/system.md` §3). The `GET` was open until 2026-08-25 on the reasoning that it
changes nothing; what it hands over is this board's wiring, which is a fact
about somebody's house — and the page never needed it, because it probes with
an empty `POST`, which was always gated.

Digital in and out only. **The allowlist is the security model** — `1, 2, 4, 5,
6` (the pads `D0 D1 D3 D4 D5`) plus `21`, the on-board user
LED. A pin outside it is refused and never touched, because the pins left out
are the ones the board is running on: `26–37` (flash + octal PSRAM), `19/20`
(the USB device this board is reached through), `7/8/9` (`D8`–`D10`, the LoRa
radio's SPI, with `38–42` behind the board-to-board connector: see LoRa
below), `43/44` (`D6`/`D7`, UART0,
where MicroPython keeps the REPL that is the recovery path), `0/45/46`
(boot-mode and VDD_SPI strapping) and `3` (`D2`, JTAG-source strapping — the
one *exposed* pad held back, on the strict reading; the allowlist's comment in
`boards/MOYBYTE_ZERO/mpconfigboard.h` carries the argument for re-admitting it).
The list itself is board.toml's `gpio` lease row, which the build emits as
`MOY_LEASE_GPIO_PINS`.

Two behaviours worth knowing, both in `moy_gpio.c`'s header: **a read never
reconfigures a pin** (so `pin_write(21, 0)` then `pin_read(21)` answers 0 and
leaves the LED lit — the other way round, reading a light turns it off), which
means a written pin stays an output while the page holds it; and **an input is
pulled up**, so an unwired pin reads 1 and a button to ground reads 0.

**The page's pins are leases** (`moy_gpio.c`'s header, `native/moy_kernel/moy_lease.h`):
a write takes the pin's lease for a process named `web`, which `pins` and `ps`
show, and the webhost's stop drops them. A pin a cart on this board leased is
refused `pin N: busy`, a read as a write, and never touched; a pin the page
holds is busy to a cart.

## LoRa (`native/moy_net/moy_lora.h`)

This Zero carries a Wio-SX1262 on the XIAO's board-to-board connector (the
XIAO ESP32-S3 & Wio-SX1262 kit), declared as the `lora` row of `board.toml`'s
`[hardware]`: SPI on `7/8/9` (SCK, MISO, MOSI — the `D8`–`D10` pads, which is
why they left the pin allowlist), CS `41`, RESET `42`, BUSY `40`, DIO1 `39`
and the module's receive switch on `38`. The SX1262 runs off its 1.8 V TCXO
(DIO3), DIO2 switches its transmit path and the driver drives `38` high while
it listens.

The driver is the T-Deck's (`moy_lora.c`), built for a radio that owns its
bus: it brings SPI2 up at the open and frees it at the close, with no band-gap
gate (there is no panel), and `gate_stats()` answers `None`. This board runs
no apps, so the `moybyte.lora` face is not here. It relays the radio to the
browser console it serves instead: the live socket's device channel
(`native/moy_net/moy_live.c`'s header, `moy_live_dev.c`) serves the page's
`lora` handles from the kernel's handle table under the page session's own
process, whose event queue the driver posts to, so a Lua or compiled cart on
the page (Moy Mesh) holds the radio through `moybyte.dev_*`. From the REPL
the module is reached by owner number, and `recv` is polled:

```python
import moy_lora as L
from array import array
L.open(1)                                              # -EIO: no radio fitted
L.config(1, 868100000, 9, 125000, 5, 14, 0x12, 8)      # freq sf bw cr dBm sync preamble
L.send(1, b"hello")                                    # -EBUSY while one is on the air
L.listen(1, 1)
buf, meta = bytearray(255), array("i", [0, 0, 0])
n = L.recv(1, buf, meta)                               # meta: RSSI dBm, SNR x4, port
L.close(1)                                             # before a soft reset: the
                                                       # driver outlives the VM
```

## Verified where

**The frozen image has never run on hardware.** It was built on 2026-08-29 —
that is a real build, with real numbers (the sizes above come out of it), and it
is the *only* thing about the image that has been checked. No Zero has been
flashed with it. Everything in the two lists below that is dated 2026-08-25 was
measured on the **pushed** arrangement this build replaces; the modules are the
same files, so what those runs prove about `moy_sync` and the files layer
still holds (the pin they ran behind is gone since 2026-11-07), and what they
say nothing about is the image: the
partition table, the console arrangement, WiFi with this sdkconfig, the OTA
endpoints on real flash, and the rollback confirm.

Host tests cover the rest: `tests/test_zero_setup.py`, `tests/test_zero_gpio.py`
(the kernel's /gpio route and portal over `runtime/host/net_binding.py`)
and `tests/test_zero_update.py` (140-odd cases over the parsing, the refusals,
the persisted shapes, the captive portal's packets, the browser-side queue, the
update state machine and one whole first run end to end), plus
`tests/test_zero_provision.py` and this board's row in
`tests/test_staging_closure.py`.

**On glass (2026-08-25, on the pushed arrangement):**

- The whole seed roster: `provision.sh` then `carts.json` → **36 cart folders /
  132 files** (all 35 in `system_carts/`, plus one made in the browser on an
  earlier session and synced back — which is the pull and push halves both
  still working), 763KB in 11.6s over the LAN.
- **The pin gate**: `GET /carts.json`, `GET /files.json`, `GET /gpio` and
  `POST /sync` each 403 `{"error":"pin"}` with no pin and answer with one;
  `GET /sync` and `GET /` stay open. **And the prompt**, in real headless
  Chrome against this board: a page opened at `http://<ip>/?handheld=1`
  refuses to boot, shows the in-page prompt, and after four digits reloads with
  `?pin=` and comes up on the launcher (`mode: board`, 30 tiles).
- **The files layer and the journal**: a `{"v":2,"root":"files"}` batch put a
  drawing in `/moy/files/drawings/` and `files.json` served it back; two carts
  pushes left a real `journal/` on the board (`journal.jsonl` + `cursor.json` +
  per-commit snapshots under `s/`, the identical second manifest correctly
  deduped to no entry), and `journal_undo`/`journal_redo` walked the live
  `main.py` back and forward between the two browser-era commits. Both test
  artifacts removed afterwards through the same endpoint.
- All nine pushed modules imported cleanly on-device.
- `GET /gpio` and the empty-batch probe answer the allowlist; a write→read
  round trip on GPIO 2 reports `1` then `0`; an untouched pin reads `1` through
  its pull-up; GPIO 21 (the LED) takes both levels; `44 / 30 / 19 / 3` are each
  refused **by name** in one batch whose fifth op still applied; junk is 400
  and `PUT` is 405.
- First-run setup, with `/moy/wifi.json` moved aside: the board came up on
  `ZERO SETUP  join 'moybyte-zero-973d' (open) then open http://192.168.4.1/`,
  and an on-device threaded loopback against that AP IP got `GET /` → 200 (the
  real form, naming the AP), `GET /scan` → 200 listing the real networks around
  the desk (an STA scan running beside a live AP, which is the part that could
  only be tested here), `POST /setup` → 200 with the pinned url and the parsed
  fields, and a bad pin → 400 saying "4 digits" with nothing saved.
  Credentials restored afterwards.

**Verified on this board on 2026-08-29/30**, which is most of what the list
below used to hold:

- **The image, end to end.** The authored dual-OTA table boots — no silent
  bootloader loop — and the board comes up on WiFi, serves the bundle, and
  answers `GET /update` with a real verdict (`no build published on this channel
  yet`, which is the correct answer to a channel with nothing on it, and proves
  the endpoint rather than the install).
- **A phone joins the setup AP and the portal opens itself.** The sign-in sheet
  appeared on association with no address typed, the form was usable one-handed,
  and submitting it rebooted the board onto the home network — the whole
  first-run leg, on a real phone, which is the one thing no host could cover.
- **The LED is ACTIVE-LOW**, confirmed by looking at the board rather than by
  reading the schematic: `{"p":21,"v":0}` lights it. So a cart writing 1 to
  "turn it on" turns it off, which is why `Pin Light`'s `_apply()` inverts.
- **A freshly flashed board is not an empty board.** The compressed roster
  (`carts_data.CARTS_Z`) inflated on first boot with no cable step: 36 carts
  served from `GET /carts.json` on a board that had just been erased. This was
  the last thing standing between "flashed" and "usable" and it is gone.
- **The seed adds what is missing and leaves a kid's carts alone.** A later image carrying
  one new cart (`Pin Light`) was flashed onto a board holding 43: all 36 roster
  carts ended up present, the new one among them, and the eight browser-made
  carts beside them — an imported PICO-8 Celeste included — were untouched.
- **The rollback confirm fires on real flash** (checklist step 7): `ZERO ota:
  this image confirmed itself -- rollback cancelled`, once, right after the
  store host comes up.
- **A COMPLETE OTA, over WiFi, end to end** (2026-08-30). `0.8` on `ota_0` ->
  `beta 2026-08-30 15:16` on `ota_1`, and every stage of it observed:
  - check on the `unstable` channel: manifest fetched through GitHub's 302 to
    release-assets, parsed, **signature verified**;
  - download **streamed straight into the inactive slot** — 2,384,304 bytes in
    ~48s (≈50 KB/s, the MicroPython TCP ceiling this board has always had);
  - install in ~2 seconds, because there was nothing left to flash: the bytes
    were already in the slot, so the whole install is the `set_boot`;
  - reboot into `ota_1`, and the new image **confirmed itself** —
    `"last": {"result": "ok", "detail": "0.8 -> beta 2026-08-30 15:16"}`, which
    is the rollback being cancelled by an image that came up healthy.
  - the store came through untouched: 44 carts after, including the
    browser-made ones. The slots and the vfs are different partitions and this
    is what that buys.
  That is checklist steps 6 and 7, the last two that needed hardware.
- **The online OTA check reaches the internet**, not merely the endpoint: DNS,
  TLS to github.com, the request, and a real `http status=404` read back for a
  channel with nothing on it — which is the correct answer, and every layer
  under it had to work to produce it.

- **LoRa round-trips with the T-Deck** (2026-11-04): raw packets at 868.1 MHz,
  SF9, 125 kHz, sync `0x12`, 25 of 25 intact each way with the T-Deck at its
  desk and with it running Brick Siege (its radio inside the band-gap gate), the
  far end both this driver and an SX1262 script written apart from it; and a
  ping-pong, the T-Deck listening between its own sends, 20 of 20.
- **Moy Mesh talks to the T-Deck's** (2026-11-27,
  `test_moy_mesh_on_the_page_and_on_a_tdeck_talk_over_lora`): the service on
  this board and the T-Deck's on one Meshtastic setup (MediumFast, EU_868),
  a direct message each way under the nodes' keys, each delivered, the
  board's typed into its window on the page.

**NOT verified on hardware**, and each for its own reason:

- **A cart in a browser driving this board's PINS.** The console half is
  proven against this board (a real Chrome session pulled its store and came up
  on the launcher) and the LED takes both levels over `POST /gpio`, but nothing
  has yet called `pin_write` from a running cart, so `gpio_link` + the worker's
  pump remain host-checked. The wire shape between the two ends is pinned by a
  test that runs a real batch out of the browser queue and into
  the kernel's /gpio route, and `Pin Light` (`system_carts/moybyte.pin_light.moy`) is the cart
  that closes it — step 5 below.

**The reboot-into-STA leg LEFT this list on 2026-08-29**, and it is worth
saying how, because the same move is available to the rest of it. The on-glass
loopback saved into a list and never called `machine.reset()` — running the
genuine `run()` on the desk would have overwritten that board's real
credentials with a made-up network — so four pieces were each proven and the
SEQUENCE was not, which is the half that reboots a board. It is now covered on
the host by `test_a_whole_first_run_lands_on_flash_and_reboots_in_that_order`:
the real `run()`, the real transport over a real socket, real files in a tmp
dir, with only the radio and the reset injected. It pins that a refusal writes
nothing and does not arm the reboot, that the phone has the whole answer
**before** the reset (the files are read inside the fake `machine.reset()`, so
"before" is a fact and not an inference), that the new network goes first and
the old one is kept, and the order the AP and both sockets come down in. What
is left on this board is the radio: that the association happens and that the
reboot comes back up on STA, which is item 1 of the checklist below.

## The bench checklist (one board, one phone, one afternoon)

What the two lists above leave is genuinely hardware-only. This is the order to
do it in — each step's failure would otherwise be mistaken for the next step's
— with what a PASS looks like and what a FAILURE looks like, because on a board
with no screen those are easy to confuse. Attach the monitor first and leave it
attached for all of it:

```bash
make firmware-build-zero
make firmware-flash-zero PORT=/dev/ttyACM0
make firmware-monitor-zero PORT=/dev/ttyACM0
```

**0. The image boots at all.** *Pass:* the monitor prints a MicroPython banner
and then a `ZERO ...` line within a few seconds. *Fail:* a repeating
`rst:0x3 (RTC_SW_SYS_RST)` / bootloader banner loop with nothing after it —
that is the partition table being rejected, this board's worst failure mode,
and it is a build-side fix (the CSV), not anything below. Silence with no
banner at all is usually the DTR rule, not a dead board: a raw pyserial client
must set `dtr=True`.

**1. A phone joins the setup AP and the form opens itself.** A board straight
off the migration flash has no credentials and is already here — the flash
wipes the store. On a board that has since been provisioned, move them aside
over the cable and reset:

```bash
mpremote connect /dev/ttyACM0 fs cp :/moy/wifi.json wifi.json.bak
mpremote connect /dev/ttyACM0 fs rm :/moy/wifi.json
mpremote connect /dev/ttyACM0 reset
```

*Pass:* the monitor prints `ZERO no wifi -- hosting the setup AP` and then
`ZERO SETUP  join 'moybyte-zero-XXXX' (open) and the form opens itself -- or
open http://192.168.4.1/`; the phone's WiFi list shows that SSID; joining it
pops the sign-in sheet within ~10s showing the form, with the AP name in the
subtitle. *Fail, and which is which:*
- the line says `-- or open http://192.168.4.1/` **without** "and the form
  opens itself" → the :53 bind failed and a `no captive portal (dns: …)` line
  says why. Everything else still works; type the address.
- the SSID never appears → the AP itself, not the portal.
- the phone joins, says "no internet", and no sheet appears → the probe is not
  reaching us. Test the responder directly from a laptop on the same AP:
  `dig @192.168.4.1 connectivitycheck.gstatic.com +short` should answer
  `192.168.4.1`. If it does, the phone is not asking us (a private-DNS
  setting); if it times out, the responder is not answering.
- the sheet appears but is blank → the page, not the portal. `curl -v
  http://192.168.4.1/` from the laptop.

**2. The page is usable one-handed.** *Pass:* nothing needs pinch-zoom to read,
tapping a field does not zoom the page, the network list shows real SSIDs as tappable chips, tapping one fills
the field, and "show password" reveals what was typed. *Fail:* the page zooms
on focus (an input smaller than 16px slipped in); the chips are absent and the
hint still reads "Looking for networks..." (the `/scan` fetch never resolved —
check `ZERO SETUP scan failed:` on the monitor); the hint reads "No networks in
range" while the phone can see plenty (the STA scan beside a live AP is what
that means, and it is the one thing only this hardware can test).

**3. The reboot-into-STA leg.** Fill the form in with a real network and submit.
*Pass:* the "saved" page names the network and `http://<name>.local/`; the
monitor prints `ZERO SETUP saved: name=… -- rebooting` and then, after
the reset, `ZERO wifi: joined, at <ip>` and `ZERO serving http://<ip>/`. Then check what landed:
`mpremote connect /dev/ttyACM0 fs cat :/moy/wifi.json` — the network just typed
must be **first** and any older one still there — and `… fs cat :/moy/zero.json`
→ `{"name": …}`, and `… fs cat :/moy/system/password` → `$moy2$…`. *Fail:* the board reboots straight back into the
setup AP → it saved but cannot join (a wrong password: the whole reason for the
reveal in step 2); the page hangs on submit with nothing on the monitor → the
POST never arrived; `ZERO SETUP save failed:` → the filesystem, and the board
stays on the AP so it can be retried. Restore the real credentials afterwards
(`mpremote connect /dev/ttyACM0 fs cp wifi.json.bak :/moy/wifi.json`) or run
`./provision.sh`.

**4. The LED's polarity.** ANSWERED 2026-08-30: it is **active-low**, confirmed
by watching the board rather than by reading the schematic. Kept here because it
is the check to repeat on a board that behaves oddly. From a paired page, run
a cart that calls `pin_write(21, 0)` (step 5's `Pin Light` does).

*Pass:* the on-board user LED **lights** on `v:0` and goes out on `v:1` —
that is active-low, and it means a cart writing 1 to "turn it on" turns it off.
*Fail:* the opposite, in which case this board differs from the one this was
measured on and the allowlist's note about pin 21 needs correcting. Note
`pin_write(21, 0)` then `pin_read(21)` answers 0 and leaves the LED as it is —
a read never reconfigures a pin.

**5. A cart in a browser drives a pin.** `Pin Light` is the cart for exactly
this, in this board's roster (board.toml's `[roster] image`) since
2026-11-18: open the paired url, open it from the launcher, tap the button.
(Or write your own calling `pin_write(21, 0)` / `pin_write(21, 1)` on a timer.) *Pass:* the LED blinks in step with the cart, and the network tab shows
sealed `POST /gpio` batches. *Fail:* 401 `{"error":"session"}` → the page is
not signed in; batches leaving with no LED → step 4's polarity;
no batches at all → `gpio_link` or the worker's pump, which is the half that
has only ever been host-checked.

**6. The OTA endpoints on real flash.** Both methods are sealed, so the check
runs from a paired page's firmware strip: *Pass:* it names the running
version/label/channel/slot and, once an install has happened, the previous
one's verdict; "check" answers at once and the monitor prints a `ZERO ota:`
line a moment later. *Fail:* the strip says the board refused the session →
pair again; `no updater` → `make_updater` failed at boot and printed why; a
check that hangs for tens of seconds → it is doing the download inline, which
is exactly the shape it is written not to have.

**7. The rollback confirm.** After an install, watch for `ZERO ota: this image
confirmed itself -- rollback cancelled`. *Pass:* it appears once, shortly after
the store host comes up. *Fail:* it never appears and the next reset comes back
on the old label — which is the bootloader doing exactly its job, and means the
new image's host did not come up.

## Hardware facts (learned the painful way — respect these)

- **Flashing needs no button dance any more** (2026-08-30). This board took the
  USB-Serial/JTAG promotion the console boards use, so
  `make firmware-flash-zero PORT=…` resets it into the loader and back out with
  nothing to hold. `tools/board.py ports` prints which port it is.

  Everything below about the BOOT hold is what that replaced, and is kept
  because the BOOT hold is still the RECOVERY. Three ways in were tried on the
  hardware and all three failed, which is what settled the switch:
  - **`machine.bootloader()`** — upstream MicroPython implements it fully only
    for `ARDUINO_NANO_ESP32`; on other boards it enters an endless loop. That is
    exactly what was seen: unresponsive, never re-enumerating, three times.
  - **`esptool --before default_reset` against a HEALTHY board** — a pySerial
    write timeout. Espressif's own troubleshooting says the reset activation
    works over UART, not over the OTG/USB interface.
  - **the 1200-baud touch** (the Arduino/TinyUSB convention) — not implemented
    by MicroPython's CDC; the board ignored it entirely.

  And the failed attempt COST the power cycle it was trying to avoid: an esptool
  DTR dance against a running CDC wedges the USB device.

- **The DTR rule inverted with the peripheral, and the value did not.** On CDC,
  DTR had to be asserted or the REPL was silent. On USB-Serial/JTAG, opening
  with both lines LOW is a chip reset and both HIGH attaches cleanly. Still
  `dtr = true, rts = true` in `board.toml`, for the opposite reason.

- **It now shares `303a:1001` with the two console S3 boards**, and unlike them
  it has no dev channel to answer "which board are you". `tools/board.py`
  matches its USB serial (the chip's MAC) in this machine's learned map: read
  yours with `udevadm info -q property -n /dev/ttyACM0 | grep ID_SERIAL_SHORT`
  and record it once with `tools/board.py ports --remember <serial>=xiao_zero`.

- **(Historical) Software entry into the loader is NOT reliable, and the failure wedges USB**
  (2026-08-30, THREE times in one session). `mpremote exec "import machine;
  machine.bootloader()"` succeeded once, on a board that had just been
  power-cycled with BOOT held, and failed every time after — including on the
  first mpremote command of a fresh session, so "once per session" is not the
  rule; if there is one, a flash's watchdog reset does not restore whatever the
  power cycle does. Treat it as unreliable and do not build a flow on it. It
  leaves the board answering
  neither HTTP nor the REPL, with esptool getting a pySerial **write timeout**
  on every `--before` mode. Nothing software-side recovers it: a `USBDEVFS_RESET`
  ioctl needs root and the CDC endpoint is already gone. **Hold BOOT while
  power-cycling** — that is the recovery, and because the failure is repeatable
  it is also the way to get IN when a flash matters.
  - One consequence worth planning around: an mpremote command leaves the
    console STOPPED (below), so a wedge after one leaves the board not running.
    That is the safe side to fail on if you were about to reflash — anything you
    changed in the store stays changed, and the old image is not running to
    undo it — but it means the board is off the network until it is power-cycled.
  - **So do store surgery from a paired page, not over the cable.** The sync protocol has
    a whole-cart delete, which is the one store edit this board needs:
    deleting the cart from a paired page's launcher sends it, it takes the
    journal with it, and a seed cart's removal is recorded, so the seed does
    not bring it back (Get Carts installs it again). A built-in that shipped
    broken is replaced by the next image's seed, a newer version. No stopped
    console, and nothing that can wedge USB.
- **`mpremote` of any kind STOPS the console.** `exec`, `fs cat`, `fs cp` all
  interrupt `main.py`, which kills `zero_host.serve()` — the board then answers
  nothing on the network and looks dead while being perfectly healthy. Follow
  any `mpremote` with `mpremote connect <port> reset`. This is how a
  "the board's `.local` refused to connect" was self-inflicted twice.
- **Getting OUT of the ROM loader is esptool's `hard_reset`** (2026-11-17),
  an RTS pulse through the USB-Serial/JTAG that boots the app with the USB
  device kept. `--after watchdog_reset`, this board's exit since its CDC days
  (when `hard_reset` did nothing), resets the USB too: the host enumerates
  the board again under a new ttyACM number while it boots, and a port
  opened in that window wedged the USB until a replug, twice on 2026-11-17.
  Getting IN is esptool's default reset, since the USB-Serial/JTAG promotion; `machine.bootloader()` is
  an endless loop on this chip and is never the way. The BOOT button is the last
  resort: hold it while powering on.
- **The console dual-OTA partition table does not fit this 8MB flash**, and the
  failure is silent: the bootloader REJECTS the table and the board boot loops
  with no console. That is why this board has its own CSV rather than the
  siblings', and it is why the first flash of a new table deserves a monitor.
  (The stock MicroPython single-app 8MB table this board used to run had no such
  problem, and no second slot either.)
- **STA, not SoftAP.** The old streaming port measured SoftAP throughput as
  the cause of its multi-second stalls. Serving a ~630KB gzipped bundle wants
  the router; a board with no saved network hosts the setup AP instead.
- **No BLE in this image, and it is not a preference.** Dropping
  `boards/sdkconfig.ble` removes the IDF component but not MicroPython's nimble
  sources, so `MICROPY_PY_BLUETOOTH` has to be cleared in `mpconfigboard.h` as
  well — measured on this board's first build, which failed at
  `nimble/nimble_port.h: No such file or directory`. The two are halves of one
  decision, and the payoff is the internal RAM the Guition's fragment records
  BLE eating (that board had four bytes free with the stack active, and WiFi
  could not initialise at all).

## What is deliberately absent

- **No QR of its own.** It has no screen, so a browser pairs by the password
  set in setup or by `provision.sh --password`. A QR on a sticker would be a
  token that never expires, which the sign-in does not keep.
- **No `files/` UI of its own** — this board *stores* the #108 layer and
  serves it; the browsing, editing and undo of those files happen in the
  console that pairs with it. Note the asymmetry the sync stack carries: the
  carts root has a real journal here, the files root's `.history/` sidecars
  are a different mechanism and are neither synced nor written by the
  receiver.
- **No on-glass suite.** Every console board has one
  (`tests/test_*_on_glass.py` over the shared dev channel); this board has no
  console, no `DevChannel` and no frames to assert about. Its equivalent is
  `GET /update` and `GET /carts.json` over the network, which is what a person
  would check by hand anyway.
