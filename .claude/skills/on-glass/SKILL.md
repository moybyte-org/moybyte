---
name: on-glass
description: Drive an attached Moybyte board -- find its port, check who holds it, run a board pass (build, flash, suite, perf, one table), flash it, push and run a cart, take a screenshot, read state/pmem/heap, run its on-glass suite, and get the desk back when it is wedged. Use before opening any serial port or writing a script that talks to a board.
---

# On glass

One command per step: `tools/board.py BOARD VERB`. BOARD is the board.toml
`[board] ota` id: `tdeck`, `guition_s3`, `cores3` (the ESP32-S3 consoles), `p4` (Waveshare, the
only CH343), `guition_p4`, `elecrow_p4` (a CH340K UART like the Waveshare's, resettable), and the headless `xiao_zero` and `c3_zero` — read from the tree,
so a new board is drivable the day its board.toml lands. Do not write a pyserial
script: each board opens with its own, opposite line state, and `P4Board`
(`tools/p4_autotest.py`), which every verb goes through, is what gets it right.

## Which port

```bash
tools/board.py ports                 # every port: board, usb id, serial, and who holds it
tools/board.py tdeck port            # its /dev/serial/by-id path; exit 1 if held
```

Nothing is opened. A port is settled by its USB serial (the chip's MAC, read
from sysfs) against this machine's learned identities
(`~/.config/moybyte/boards.json`) or a usb id only one board declares; no
board file names a unit. A board that answers its identity on a port is
learned, so the first time name the port once — `tools/board.py tdeck --port
/dev/ttyACM2 state` — or record what you already know without opening anything:
`tools/board.py ports --remember <serial>=tdeck` (a headless Zero, which
cannot answer, is always recorded so). `ports --probe` asks
each unclaimed, unheld port once.

**A port another process holds is somebody's session** — an on-glass suite,
another agent's measurement. Every verb refuses it and names the pid; a second
reader splits the replies and both sides fail ("multiple access on port" on one,
"no STATE reply" on the other). `--force` is for your own stale process only.

**A board belongs to one session at a time** (`tools/board_session.py`).
A pass, a `tests/glass` run and each `tools/board.py` verb hold their boards
for their whole life (an flock on `~/.cache/moybyte/board-<board>.lock`
that names its holder), and what they start runs inside it; any other
session is refused, naming the holder's pid, command and checkout, the way a
held port is, and `tools/board.py BOARD port` says so too. It frees itself
when its process exits. A port alone said only who had the tty open at that
moment, so a second worker once flashed its own image between another's
runs (2026-11-26) and two drove one T-Deck at once (2026-11-28). A refusal
is someone else's session: wait for it, or work on another board.

**A new partition table formats the store**, Wi-Fi included. Provision the
home network from `MOYBYTE_BENCH_WIFI` (a `wifi.json`, kept outside the tree),
never by reading a password out
of this machine's network manager or printing one.

**A console on a wall has no cable: `--net`** (`tools/board_net.py`). Pair it
once by the cable, `tools/board.py guition_p4 pair`, then on the console add
this PC in Settings, Computers, and turn on Developer access there. Pairing
leaves the console to its computers' keys: its password signs in over SSH no
more (`--keep-password`, or that page, says otherwise). From then
on `tools/board.py guition_p4 --net state` and the other verbs that file names
(state, log, shot, mem; run, push, py, tap, swipe, open, sh, reboot) answer as
by the cable; a flash, a pass and a perf reading stay the cable's. It refuses
every verb while somebody has used the console in the last five minutes or
music, a cart with sound or a match with another console is on, and
one that changes something between 07:00 and 22:00. `--asked` is for a change
its owner said yes to, this one, now; `--in-use` for a console you know is
only on. Never pass either to get past a refusal. The console's address, this
PC's key and the pinned host key live in `~/.config/moybyte`, and no address
goes into a file, a commit or a report.

**A new OS there: `--net update`** (`tools/board_update.py`). `update try IMAGE
MANIFEST` takes a pair that is signed already (you never sign, nor ask for a
key), installs it on trial, and the old version comes back by itself after ten
minutes; `update keep` runs seven checks and keeps it when all pass; `update
back` puts the old one back at once; `update status` says where it stands. `--skip CHECK` needs the owner's word, as
`--asked` does. An image that changes the partition table or the store's format
goes on by the cable.

## The loop

```bash
tools/board.py tdeck state                    # stack, cart, error, diag, wifi (--json: all)
tools/board.py tdeck push path/to/cart.moy    # copy to the store, rescan the shelf (refused on a card board whose console is on its internal store: the card did not mount, or its store failed; --internal pushes anyway)
tools/board.py tdeck remove cart.moy          # take a folder back off, as the console removes a cart
tools/board.py tdeck run "Brick Siege"        # by title; checks it came up without an error
tools/board.py tdeck shot /tmp/tdeck.png      # then Read the PNG to see it
tools/board.py tdeck leave                    # end the cart, reopen the desk it had
tools/board.py tdeck py "ws.screen" "len(ws.carts.all)"   # eval on the live console
tools/board.py tdeck py --exec "ws._x = 1"    # statements, in the shared ws._g namespace
tools/board.py tdeck pmem [--text]            # the running cart's 256 cells (--text: a string)
tools/board.py tdeck mem                      # python heap, internal SRAM, PSRAM
tools/board.py tdeck psram                    # the kernel allocator's PSRAM blocks of 2 KB and up, by the function that asked
tools/board.py p4 sh "cd /proc" "ls" "pkg update"   # lines in the C shell's serial session
tools/board.py tdeck tail 3 --send heapcaps --grep HEAPCAPS  # every heap's total/free/largest/low-water, one line
tools/board.py tdeck tail 3 --send room --grep ROOM      # each heap's free, largest and room (PSRAM's: the whole pages its free blocks hold)
tools/board.py tdeck tail 4 --send "heapwalk gaps"        # PSRAM's free blocks that can hold a page and the used blocks parting them (THE GAPS)
tools/board.py tdeck soak --rounds 12                     # the soak (tests/glass/test_soak.py, #389): booted, then rounds of every runtime, the Editor, a beam and Wi-Fi, a row a round
tools/board.py tdeck tap 160 120              # swipe X0 Y0 X1 Y1 [FRAMES] / open settings
tools/board.py p4 touches 30                  # each contact's sizes while a person presses (palm bounds)
tools/board.py tdeck tail 10 --send "diag 1" --grep PERF
tools/board.py tdeck perf "Brick Siege"       # see the perf skill
```

**`sh`** sends each line as the kernel's `sh` word (`native/moy_sh/moy_sh_board.h`,
THE SERIAL FACE) and prints its `SH` lines as they come, the status of the
last line its exit code (`SH end N`). It is the board's one serial session:
`cd` and variables carry from one line, and one call, to the next. A line
that waits (`sleep`, `http get`, `pkg update`) parks while the console's
frames go on; Ctrl-C sends the channel's 0x03, which stops it. `--timeout`
(60 s) bounds each line; `--also REGEX` prints the board's other lines that
match as they come (`--also HITCH` with `diag 1`: a line's worst frames). It works with the VM stopped too (an S3 running a
cart without one), where a console command answers "needs the console".
A test may set or change a board's SSH password (`passwd`; owner,
2026-11-07); the hand-back names which board was left with which.

**`py`** evaluates each expression in a fresh scope, so a name one `py`
defines is gone by the next: a wrapper installed in one call that calls an
original saved in an earlier one raises on every frame until a reset. State
that spans calls goes on `ws`, or through `--exec`, whose `ws._g` namespace
persists. MicroPython takes no attribute on a function (`AttributeError`)
and drops one set on a closure without a word, so a `fn._wrapped` re-arm
guard never sticks; an instance's `__dict__` is read-only (`setdefault` or
an item store raises `TypeError`), so set an attribute with `setattr`.

`perf` ends its cart and puts diag and uncap back, `push` changes only the
store and `remove` undoes it (`pkg.removed`: the record, the folder, the files
the cart wrote, its consent), `shot`/`pmem`/`state`/`mem` change nothing, and `desk` returns a board
to where it boots (no cart, launcher on top, the desk
open on a windowed tier). **A tool takes off only what a push made**: a folder a push makes holds the
mark `.on_glass`, which names it, its session and what was pushed, and a session, a perf run or
`remove --pushed` removes a folder its own mark names and no other; "it was not there when I started" proves
nothing, since a card that misses one start leaves the console on its internal store, nor does a mark
that names another folder, since the console's copy of a cart carries it along
(push_cart.py, WHAT A TOOL MAY TAKE OFF A STORE). A script that makes a cart on
the console marks it itself (`on_glass.mark_pushed`), and restarts a board
through `on_glass.reboot`, which refuses to go on when the store is another. **Leave a board the way you found it** — a leftover
menu or cart is what the next suite trips on.

**`shot`**: `--source screen` (default) is the buffer the panel last took; on
the Guition P4 that is the portrait scan buffer, turned back to the landscape
desk. `--source game` is the cart's canvas, cropped to its view. On the two S3
boards a small-canvas game and a compiled cart present straight from their own
buffer (the fold), so the screen buffer shows the desk under them: use
`--source game` for a Python or Lua cart there. A compiled cart's frame skips
the canvas on every console board (a P4's palette frame aside), so the canvas
holds no frame of it: shoot the screen on a P4, and on an S3 nothing shows
one. The frame is taken in one command between two frames, then sent
deflated in bands.

**Carts.** A folder cart pushes as it is (over the cable; `tools/push_cart_wifi.py` hands the board a URL it pulls the folder from over Wi-Fi). A compiled cart needs its per-chip
module, built and signed on the host — the chip is `[board] chip` (`esp32s3`
for tdeck/guition_s3, `esp32p4` for p4/guition_p4):

```bash
python3 tools/wasm_cart.py tests/fixtures/wasm/hello.moy /tmp/hello.moy --chip esp32s3
python3 tools/jet_cart.py /tmp/carts --cart teapot --chip esp32s3
python3 experiments/wasm_aot/doom/build_cart.py --out /tmp/carts   # never committed or pushed to a store
```

## A board pass

```bash
tools/board.py pass tdeck p4          # build each image from THIS tree, flash, boot, suite (its perf checks)
tools/board.py pass --all -k wasm     # every console board; -k goes to pytest
tools/board.py pass tdeck --skip-build   # flash what dist/ has, or not with --no-flash; a restart, then the suite
tools/board.py pass --all --build-only    # every image, the Zero's too, no board: preflight's firmware lane
tools/board.py pass --all --shot      # ...and a screenshot of each at the end
tools/board.py pass tdeck --no-perf   # the suite writes no perf record (a -k run writes none either)
tools/board.py pass --all --record    # the landing pass: each record joins the board's perf history
tools/board.py perf-baseline tdeck --image COMMIT   # the perf phases by hand on a just-booted board (`fresh`), on the image it has (built from COMMIT)
tools/board.py tdeck tail 1 --send sram --grep SRAM   # internal SRAM by part: radio, usb, audio, display, vm, kernel, system, unnamed
tools/board.py tdeck sram                             # the same, and the kernel allocator's internal blocks named by the function that asked
```

It is one job, however many boards: run it in the background and take its
one notice; the table, each board's perf block and the pass's wall time are
its last lines. One row a
board: the commit its image was built from (`+`: tracked changes on top), the
headroom the build printed, passed/skipped/failed, the time each step took
(`wait` is the build's wait for the machine's configure lock) and the failing tests by
name; every step's log is a file under the directory it prints.

**The perf checks** are the suite's (`tests/glass/test_perf.py`; the `perf`
skill has the gate): the boot animation first, of the boot the pass gave the board, then a start
probe on the desk as it booted, the roster late, the drift checks
last, each cart measured under that cart's perf lock (two consoles in one
two-player cart form a match, and a LINKED cart is not measured), so the
boards measure the roster one cart behind another. The suite
writes one record, `<board>.perf.json` in the log directory, which only a
pass run with `--record` (the main session's landing pass, owner
2026-12-05) appends to `~/.cache/moybyte-perf/<board>.jsonl`; any other pass
gates against that history and adds nothing to it. The block under the table
sets each metric beside the median of the board's last `pass` runs and marks
`<<< WORSE` a move past its band and `<<< LOST` a metric with a baseline
that measured nothing (a window drag that drew no frame is an error, never
0 fps). Either fails its check after a second reading, once the board has
five `pass` runs, and the board's row names each such metric
(`perf WORSE: ...`); a failed metric is never a later run's baseline, so it
fails every pass until fixed or accepted. A number is published
by regenerating `docs/perf/ledger.md` with the command the pass prints. A
pass that builds builds the browser console first, because every image names
the tree's own (a board built without one fails its suite's add-on check), and
a pass that flashes installs the add-on that fits (`tools/board.py BOARD
addon`). Run it
from a worktree (`tools/worktree.py new NAME`): in a main checkout worktrees hang off a build and
a flash are refused without `--main`, because its `dist/` holds whatever was
built there last. It skips a board whose port is held, naming the holder, and leaves
each board at its launcher, every console at volume 0 (set before its flash, so no reset in the pass plays the boot chime). `--all` is the console
boards; the two Zeros are passed by name (`pass xiao_zero c3_zero`: build,
flash, a reset to the boot line, and the suite), whose numbers (internal RAM
idle and with the live socket open, the echo's round trip, the Improv join,
the page load) are the board's perf record, appended (under `--record`) and
printed as a console's stage's. Every board's suite runs at once. With a
console in the same pass the PAIR STAGE follows every suite:
`tests/glass/test_pair.py` on each Zero with that console its peer (the
first of `board_pass.PAIR_CONSOLES` in the pass, the T-Deck where it is
there), one Zero at a time, a row each (`xiao_zero+tdeck`): a match against
it from the page, a file beamed each way and a cart from the page, and Moy
Mesh's direct messages over LoRa (the XIAO, with a T-Deck). The Improv
join uses the network the Zero is on, by the password the Zero holds;
`MOYBYTE_BENCH_WIFI` names another, for a board that knows none. No password
and no network's name is printed (`tests/glass_secrets.py`). The
`board-pass` agent (`.claude/agents/board-pass.md`) runs it and reports the
table and the perf blocks.

**Where the time goes.** A pass, every board's `build.sh` and
`tools/preflight.sh` print their steps' times as they end and append them to
one log every checkout and worktree shares, `~/.cache/moybyte/timings.csv`
(one line a lane: date, checkout, rev, tool, lane, seconds, status, and for a
build the machine-wide ccache hits and misses over it). A build's lanes are its
phases: toolchain, patches, stage-native, web-blob, stage, mpy-cross, then
configure, compile, link and image (one `port` phase when its output is a
terminal) and collect. `tools/timings.py` prints the recent runs and each
lane's median of its last ten passing runs, flagging a last run 1.25× over it;
`--tool pass`, `--lane tdeck` narrow it. The numbers stay in the log: an
optimisation's before and after go in its issue.

## Flash, reboot, wait

```bash
tools/board.py p4 flash --build     # build.sh, board_flash.py with its [flash] facts, wait for the desk
tools/board.py p4 flash --wipe-nvs  # a flash keeps NVS (BT pairings, Wi-Fi); this resets it too
tools/board.py p4 flash --image-of 3178ae9f   # dist/ holds another commit's image: say whose
tools/board.py p4 flash --new-table # the image's partition table is not the board's: its store is made new
tools/board.py p4 addon             # the browser console add-on this image names, into its store
tools/board.py guition_s3 reboot    # attach-only: esptool --after hard_reset; P4: the RTS pulse
tools/board.py tdeck reboot --soft  # Ctrl-C, then Ctrl-D: for a board sitting at >>>
tools/board.py guition_s3 wait      # until `state` answers (default 120 s)
```

Two builds may run at once, by hand or in a pass: every ESP32 build races on
the component manager's cache while it configures, so each holds one
machine-wide lock for its configure (`.claude/rules/boards.md`), and `pass`
reruns a build that lost anyway. A cable flash leaves the store alone, the
browser console add-on included: only an update over the air brings the one
its new image names, so after a flash of a new build the page says "needs its
page updated" until `addon` installs it. A board takes most of a minute to reach the desk after a
reset — the Guition S3 from its card the longest — and `wait` is what knows
when it has; a suite started earlier errors every test with "did not answer
`state`". `flash` prints a console's serial lines from the reset to the desk
(`boot   3.2s| …`; a pass keeps them in `<board>.flash.log`), and any wait that
finds no desk prints the last ones it heard. What the board sends before the
port is open again after esptool is not in them.

## When it will not answer

1. `tools/board.py X state` names what it sees. `desk` when the stack is wrong.
2. It sits at `>>>` (somebody sent `quit`, which leaves the DESKTOP for the
   REPL, not the cart): `reboot --soft`. Only once `>>>` is up — a Ctrl-D sent
   before it is swallowed and the board then answers nothing, Ctrl-C included.
3. Silent: `reboot`. On the S3/Guition P4 that is esptool driving the SoC's
   USB-JTAG (the port node survives it); never an RTS pulse under an open
   handle there. A T-Deck wedged for esptool connects with `--before
   usb_reset`, which its `[flash]` block declares and `reboot` uses.
4. Still silent after a reboot: the image. Hold the T-Deck's trackball (GPIO0)
   while powering on to reach the ROM loader, then `flash`.
5. It prints `KERNEL recovery reason=...` lines and answers nothing else: the
   board is on the kernel's recovery floor (`native/moy_kernel/`) -- the VM
   failed to start or crashed into a boot loop. `reboot` and `wait` fail on
   it; `flash` sends it `retry` once and says so. Read the crash it shows, then
   send `retry`, `safe` (boots on default settings, `system/settings` neither
   read nor written, no wallpaper cart) or `repl` (skips `main.py`) as a line; each is a restart. A console that cannot start
   its VM can still take a release there: `update` says what this build's
   channel offers, `update install` installs it and restarts, over the
   network the WiFi driver kept from its last address.
   `tools/kernel_gate.py BOARD` drives the floor end to end.

When a suite fails on a board you have just been driving, suspect your own
leftovers first: `desk`, check `state`'s stack, reboot if unsure.

## The suites

There is one, `tests/glass`, for every board, over the harness in
`tests/on_glass.py` (`tools/board.py pass --no-flash BOARD` runs it and
prints the table). It runs on the board its id names, and the board's
capabilities (`tools/board_caps.py BOARD`, read from its board.toml) choose
the checks: a check its board lacks skips, saying which name the board.toml
does not declare.

```bash
MOYBYTE_GLASS_BOARD=tdeck MOYBYTE_GLASS_PORT=$(tools/board.py tdeck port) .venv/bin/python -m pytest tests/glass
MOYBYTE_GLASS_BOARD=c3_zero MOYBYTE_GLASS_PORT=$(tools/board.py c3_zero port) .venv/bin/python -m pytest tests/glass
# the pair stage: a Zero against a console (the T-Deck here)
MOYBYTE_GLASS_BOARD=xiao_zero MOYBYTE_GLASS_PORT=... MOYBYTE_GLASS_PEER=tdeck \
  MOYBYTE_GLASS_PEER_PORT=$(tools/board.py tdeck port) .venv/bin/python -m pytest tests/glass/test_pair.py
```

An online console (the Zeros) boots the pack its build names from this
machine's port 8321: the `moybyte-packs` user unit serves every local
build's pack there from `~/.cache/moybyte/console/` (`tools/packsrv/README.md`;
`systemctl --user status moybyte-packs` when a Zero's page says the console
could not be loaded), or a `serve.py` that took the port.

The Zeros' checks (`tests/glass/test_web.py`) reaches its board over Improv and the raw REPL (Ctrl-C
stops the store host; the soft reset after starts it again) and gives the
store back at its end: what it made goes, what it changed (the networks,
the password, the paired browsers) is written back. A board with no
password gets a bench one for the run; one with a password is signed into
with `MOYBYTE_XIAO_ZERO_PASSWORD` / `MOYBYTE_C3_ZERO_PASSWORD`.

The Waveshare's and the Elecrow's suites reset their boards at the start; the attach-only boards
are attached to as they are, so their desk must be clean. Every suite gives the
store back when its session closes: each folder it pushed goes, the way
`remove` takes one, and the next session removes what a killed one left. A
folder somebody may have worked on since (a journal, or other files than were
pushed) stays: the pass's log and table name it with every folder taken off,
and no push goes over it until `board.py BOARD remove FOLDER`. `.claude/rules/testing.md`
has the rules that bite when you write one.
