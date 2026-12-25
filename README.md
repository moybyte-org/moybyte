# moybyte

**A small operating system for ESP32 boards. Its software is cartridges — games,
wallpapers and tools — and you can open, change and run any of them on the board
itself, with no computer attached.** The same source tree also runs as a PC
simulator and in a browser.

It is in the family of TIC-80 and Picotron, a fantasy console with its editors
built in, except that the launcher, the editor and the running cart are all
ordinary processes under one window manager. A cart is a folder: a manifest, a
Python or Lua script, a sprite sheet, a tilemap and a sound bank. There is no
build step.

The block editor and the built-in carts are aimed at kids. Underneath is a
MicroPython firmware with C drawing and audio kernels, a Lua VM, over-the-air
updates and a windowing shell, and all of it is open to read and change.

Carts draw in 64 indexed colours on a 320×240 screen on every target. The shell
around them adapts to the screen, from a 320×240 handheld to a 10″ desktop.

This repo is the reference implementation of
[moy core 0.4](https://github.com/moybyte-org/moy-spec), the public spec for the
cart format and its verbs.

<p align="center">
  <img src="docs/media/readme/hero.png" width="1024" height="600"
       alt="The Moybyte desktop: the dock of apps on the left, and the Editor as a window on Star Catcher, its code on one side and the game playing in its Game pane on the other">
  <br><em>The desktop, with Star Catcher open in the Editor: the code beside the game it runs.</em>
</p>

| ![The sprite editor beside the running game in the Editor's window](docs/media/readme/paint.png) | ![A block program beside the game it drives in the Editor's window](docs/media/readme/blocks.png) |
|:--:|:--:|
| The sprite editor beside the running game | Blocks compile to the same Python |

## What it runs on

| target | |
|---|---|
| **LilyGO T-Deck Plus** (ESP32-S3) | 320×240 handheld with keyboard, trackball and touch |
| **Waveshare ESP32-P4 7B** | 7″ 1024×600 touch screen, windowed desktop |
| **Guition JC8012P4A1C** (ESP32-P4) | 10.1″ 1280×800 touch screen, the same desktop as the Waveshare |
| **Elecrow CrowPanel Advance 10.1″** (ESP32-P4) | 10.1″ 1024×600 touch screen, the same desktop as the Waveshare |
| **Guition JC3248W535** (ESP32-S3) | 3.5″ 480×320 touch screen |
| **M5Stack CoreS3 SE** (ESP32-S3) | 2″ 320×240 touch screen with the Faces Gamepad3, the T-Deck's console |
| **Seeed XIAO ESP32-S3** | no screen: it stores carts and serves the browser console over WiFi |
| **ESP32-C3** (4 MB, e.g. Super Mini) | the same screenless store on the smallest chip, updated by cable |
| **PC simulator** | `tools/simulate_desktop.py`, running the same `runtime/` modules as the boards |
| **Browser** | MicroPython compiled to WebAssembly (`firmware/web_runner/`) |

Host and device are one codebase. Each firmware build freezes copies of the
`runtime/` modules, so the simulator runs the same code as the boards.

| ![The code editor on the 320x240 handheld](docs/media/readme/handheld_code.png) | ![The sprite editor on the 320x240 handheld](docs/media/readme/handheld_paint.png) |
|:--:|:--:|
| The code editor on the 320×240 handheld | The sprite editor on the 320×240 handheld |

## What's in it

Tap a tile to read about it.

<table>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/windows.gif" width="192" height="144" alt="Three windows taking turns in front"><br><b>Windows and processes</b></summary>The launcher, the editor and your game are all processes under one window manager: fullscreen on a handheld, overlapping windows on a desktop board.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/editors.gif" width="192" height="144" alt="An editor switching from code to a sprite to music"><br><b>Editors on the device</b></summary>Code, blocks, sprites, maps, scenes and music, on the board itself. Autosave with undo, and a crash opens the code at the failing line.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/apps.gif" width="192" height="144" alt="A page turning into a calculator, then a canvas"><br><b>Apps</b></summary>Paint, Files, Notes, Storybook, Calc and Settings. Drawings and documents go into a shared store that carts can read. Your own apps can be carts too (<a href="docs/app_api_v1.md">app API</a>).</details></td>
</tr>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/languages.gif" width="192" height="144" alt="A snake and a moon meeting to make a star"><br><b>Python and Lua</b></summary>Write carts in either language. The verbs are the same in both, so a cart ports line by line. See <a href="docs/moy_cart_api.md">the verb table</a>.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/multiplayer.gif" width="192" height="144" alt="A ball crossing between two handheld consoles"><br><b>Local multiplayer</b></summary>Two consoles in the same room find each other over ESP-NOW and play one game on two screens. No router, no cables.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/pico8.gif" width="192" height="144" alt="A PICO-8 cart coming apart into its pieces and becoming a folder"><br><b>PICO-8 import</b></summary>Drop a <code>.p8</code> or <code>.p8.png</code> cart on the browser console and it becomes a Lua cart — art, map, sound and code — that opens in the editors.</details></td>
</tr>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/folders.gif" width="192" height="144" alt="A folder dropping into a slot and a new cart appearing on the shelf"><br><b>Carts are folders</b></summary>A manifest, a script, sprites, a map and sounds. There is no build step: a folder in the cart store is a cart on the launcher.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/updates.gif" width="192" height="144" alt="A chip taking an update, glitching, and rewinding"><br><b>Updates</b></summary>Signed over-the-air updates on a stable and a beta channel. If a new image doesn’t boot, the board goes back to the one before.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/browser.gif" width="192" height="144" alt="A console's screen lifting off into a browser window"><br><b>In the browser</b></summary>The same console runs in a tab and keeps your carts there. A board can also serve it over WiFi, so a phone or laptop edits that board’s carts.</details></td>
</tr>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/compiled.gif" width="192" height="144" alt="A spinning wireframe cube"><br><b>Compiled carts</b></summary>C, C++ or Rust compiled to WebAssembly instead of Python or Lua. A board runs it natively for its own chip; the browser console runs it on the browser's own engine. Doom and Jet Teapot are compiled carts (moy-spec's <a href="https://github.com/moybyte-org/moy-spec">COMPILED.md</a>).</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/getcarts.gif" width="192" height="144" alt="A cartridge dropping from a cloud onto a shelf as a progress bar fills"><br><b>Get Carts</b></summary>The console's store installs carts other people publish, over WiFi on a board or in the browser, showing each cart's licence before it fetches. The catalogue is <a href="https://github.com/moybyte-org/carts">moybyte-org/carts</a>.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/yours.gif" width="192" height="144" alt="A window's wallpaper cycling through patterns while an icon is repainted"><br><b>Make it yours</b></summary>Wallpapers — a cart can be one, running live — and window themes are editable on the console, from the Appearance app and its Edit theme….</details></td>
</tr>
</table>

## Try it

```bash
make setup                                       # venv + editable install (dev, sim)
make test                                        # pytest
.venv/bin/python tools/simulate_desktop.py       # boots the launcher
```

You need Python 3.10+ with its `venv` module, git, a C compiler (`cc` or `gcc`
on PATH, or `$CC`) and CMake: the simulator draws, plays audio and runs Lua
through the same C library as the boards, and builds the boards' WebAssembly
engine for compiled carts with CMake (without it, compiled carts do not run on
the host and the tests that play them fail). Debian/Ubuntu
`sudo apt install build-essential cmake git python3-venv`, Fedora
`sudo dnf install gcc cmake git`, macOS `xcode-select --install` and
`brew install cmake`. `make test` builds a desktop MicroPython and runs the
whole host suite, which takes many minutes; `.venv/bin/python -m pytest
tests/<file>.py` runs one file.

Arrows or WASD move, Z or Space is A, X is B, Enter runs, Super (Cmd, the
Windows key) opens the menu, Esc quits the simulator. The mouse is the
touchscreen. Pick **Make** on the launcher to open the editor on any cart.

```bash
# the 1024x600 desktop
.venv/bin/python tools/simulate_desktop.py --size 1024x600 --windowed

# run one cart
.venv/bin/python tools/simulate_desktop.py --cart system_carts/moybyte.star_catcher.moy

# a headless tour, recorded to a GIF (how the GIFs above are made)
.venv/bin/python tools/simulate_desktop.py --demo --gif demo.gif

# the browser build (downloads emsdk on its first run), served at http://localhost:8321/
cd firmware/web_runner && ./build.sh && ../../.venv/bin/python serve.py
```

`--cart` copies a cart from outside the cart store (`~/.moybyte/projects/`) the
first time and runs that copy afterwards, so later edits to the original don't
show up. Keep a cart you are working on inside the store.

**On Windows** the Makefile doesn't work, so set up by hand and use
`.venv\Scripts\python` wherever this README says `.venv/bin/python`:

```bat
py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip setuptools
.venv\Scripts\python -m pip install -e ".[dev,sim]"
```

## Write a cart

A cart is a folder (`manifest.json` + `main.py` + `config.json`, plus optional
sprites, tilemap and sounds). There are no imports; the verbs are globals. The
things in a game are actors the cart makes with `add_actor(tag, tile, x, y)`,
and an actor keeps any field you give it, so a cart needs no `global`:

```python
# a tiny cart: move a ball with the D-pad
def _init():
    ball = add_actor("ball", 0, W // 2, H // 2)
    ball.speed = 120             # pixels a second, kept on the actor

def _update(dt):                 # dt in seconds
    ball = actors("ball")[0]
    step = ball.speed * dt
    if btn("left"):  move_actor(ball, -step, 0)
    if btn("right"): move_actor(ball, step, 0)
    if btn("up"):    move_actor(ball, 0, -step)
    if btn("down"):  move_actor(ball, 0, step)

def _draw():
    cls(col("dark_blue"))
    ball = actors("ball")[0]
    circ(int(ball.x), int(ball.y), 6, col("yellow"))
    print("MOVE ME", 8, 8, col("white"))
```

To play it, save it as `main.py` in a folder beside a `config.json` of `{}`
and this `manifest.json`, then run
`.venv/bin/python tools/simulate_desktop.py --cart <folder>`; the console asks
once whether to open a Python cart, which can reach the whole console.

```json
{"format": "moy-1", "id": "me.ball", "title": "Ball", "runtime": "python", "main": "main.py"}
```

`docs/handbook/first_game.md` builds a whole game this way, step by step.

For Lua, set `"runtime": "lua"` in the manifest and write `main.lua`.
`system_carts/moybyte.sakura_lua.moy` is a Lua copy of `system_carts/moybyte.sakura.moy`, and a
test checks that they draw the same pixels.

A cart can also be compiled, from C, C++ or Rust (see "Compiled carts" above).
A board with no native module for a compiled cart falls back to the
interpreter rather than refusing it, and ESP 88 is a compiled cart besides
Doom and Jet Teapot.

- [`docs/api_reference.md`](docs/api_reference.md) — every name a cart or an app
  can use; [`docs/moy_cart_api.md`](docs/moy_cart_api.md) is the guide to a game's.
- `system_carts/` — the built-in carts, from a blocks game to Brick Siege,
  and the test fixtures (`"fixture": true` in a manifest). Every console is
  seeded with them but the fixtures and those marked `"seed": false`, which
  wait in Get Carts.
- [`docs/blocks_tap_only_red.md`](docs/blocks_tap_only_red.md) — building
  `system_carts/moybyte.tap_only_red.moy` in the block editor, step by step.

## The spec

The cart format and verbs are a public spec,
[moybyte-org/moy-spec](https://github.com/moybyte-org/moy-spec) (MIT), so carts
don't depend on this implementation. It has `SPEC.md`, its own browser player, a
`moy` command-line tool (`new`, `play`, `build`, `push`, `install`, `port`, …)
and a PICO-8 converter. The spec covers what a game uses; the shell, editors,
window manager and app API in this repo are outside it.

## Flash a board

Without a toolchain, the [project site](https://os.moybyte.com/)
flashes a board from Chrome or Edge over Web Serial, using the images from the
`firmware-latest` release (served at `https://os.moybyte.com/releases/firmware-latest/`).

From source, a board's image builds in Docker, so you need Docker and a user
that can reach its daemon (`sudo usermod -aG docker "$USER"`, then log in
again); `tools/ci_image/board.sh --check` says whether you have both. The image
builds inside the board stage of `tools/ci_image/Dockerfile`, which holds
ESP-IDF and its toolchains at the release `tools/upstream_pins.env` pins. The
first build is a large download and takes many minutes, with long quiet
stretches: it builds that Docker image, fetches MicroPython into `.build/`, and
compiles every object. Later builds reuse the image and a shared compiler
cache.

`tools/board.py` builds, flashes and tests a board by its id, the `[board] ota`
name in its `firmware/<board>/board.toml` (`tools/board.py -h` lists them):

```bash
.venv/bin/python -m pip install -e '.[device]'    # esptool and pyserial, for the cable
tools/board.py pass cores3 --build-only           # build the image; no board needed
tools/board.py cores3 flash --port /dev/ttyACM0   # the first flash names the port
tools/board.py cores3 state                       # from then on it finds the board itself
tools/board.py pass cores3                        # build, flash, on-glass suite: one table
```

`pass` builds this tree's browser console first, because every image names
the console it carries into the store (its first run fetches the WebAssembly
toolchain too). A board is found by its USB serial number, which
`tools/board.py` learns the first time the board answers on a port you named;
`tools/board.py ports` lists what is plugged in and who holds each port. On
Linux, opening a serial port needs your user in the `dialout` group. The
`on-glass` skill (`.claude/skills/on-glass/SKILL.md`) has every verb.

The same builds and flashes as make targets. They build the image alone: with
no browser console built first (`firmware/web_runner/build.sh`), the image
says so and carries none.

```bash
make firmware-build-tdeck-mainline && make firmware-flash-tdeck-mainline PORT=/dev/ttyACM0
make firmware-build-p4             && make firmware-flash-p4             PORT=/dev/ttyACM0
make firmware-build-guition-s3     && make firmware-flash-guition-s3     PORT=/dev/ttyACM0
make firmware-build-guition-p4     && make firmware-flash-guition-p4     PORT=/dev/ttyACM0
make firmware-build-elecrow-p4     && make firmware-flash-elecrow-p4     PORT=/dev/ttyACM0
make firmware-build-cores3         && make firmware-flash-cores3         PORT=/dev/ttyACM0
make firmware-build-zero           && make firmware-flash-zero           PORT=/dev/ttyACM0
make firmware-build-c3-zero        && make firmware-flash-c3-zero        PORT=/dev/ttyACM0
```

`master` is the tested branch: its builds go to `firmware-latest` and the stable
update channel. Work happens on `dev`, whose builds go to `firmware-beta` with each deploy of the dev site
and to boards that pick the beta channel in Settings → CHANNEL.

Each `firmware/<board>/` directory has a README with that board's hardware
constraints. Read it before changing the board. To port Moybyte to a board
of your own, `docs/board_port_guide.md` walks it from an empty folder to a
passing board.

## Where things live

| path | |
|---|---|
| `runtime/` | the system: kernel, window managers, Player, Editor. [Its README](runtime/README.md) maps every file. |
| `system_carts/` | the built-in carts |
| `firmware/<board>/` | one directory per board, plus `firmware/web_runner/` for the browser build |
| `native/` | the C modules the boards build in; `native/p4/` is shared by every ESP32-P4 board |
| `tools/` | simulator, GIF recorder, PICO-8 import, on-device test drivers |
| `docs/` | cart API, shell UX, architecture and design docs |
| `CLAUDE.md` | the most complete map of the repo. It is written for AI tools, but it is a good first read for people too. |

## Security

Each app asks for its permissions by name when it installs, Lua and wasm apps
are confined to what they were granted, firmware updates are
signed, and so is the cart index a store publishes. A Python app is trusted rather than sandboxed, a C app on an
ESP32-S3 has full access, and nothing guards a board against whoever holds it.
The threat model, what the console protects against and what it does not, is
[`docs/os_2026-11.md`](docs/os_2026-11.md) §4.

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md): open an issue before starting a
feature, and sign off every commit (`git commit -s`).

The rule that catches people: host and device share one canvas class,
`device_canvas.DeviceCanvas`, which the host runs through
`runtime/host/host_canvas.py`. A drawing change goes there, or carts stop behaving
the same on every target.

## License

You can run it, flash your own boards, modify it, teach with it, and make and
sell your own carts. Selling hardware or a commercial product built on Moybyte
needs a commercial license, and each release becomes MIT two years after it is
published. The system is [FSL-1.1-MIT](LICENSES/FSL-1.1-MIT.md); the cart format
and API are an open spec, and carts you make are yours. Details in
[`LICENSE.md`](LICENSE.md) and [`docs/licensing_v1.md`](docs/licensing_v1.md).

---

*The page for kids and parents is [moybyte.com](https://moybyte.com). Most of
the code here was written with Claude Code, directed and tested on hardware by a
human.*
