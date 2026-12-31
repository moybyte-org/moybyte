# moybyte

**A small operating system for ESP32 boards. Its software is cartridges: games,
wallpapers and tools. You can open most of them and change them on the board
itself, without a computer.** It's made for kids, and makers can change all of it.

<p align="center">
  <img src="docs/media/readme/hero.png" width="1024" height="600"
       alt="The Moybyte desktop: the dock of apps on the left, and the Editor as a window on Star Catcher, its code on one side and the game playing in its Game pane on the other">
  <br><em>Star Catcher open in the Editor, with the game running beside its code.</em>
</p>

<p align="center">
  <b><a href="https://os.moybyte.com/">Try it in the browser</a></b> &nbsp;·&nbsp;
  <b><a href="https://os.moybyte.com/#flash">Put it on a board</a></b>
</p>

If you know TIC-80 or Picotron, it's that kind of thing: a fantasy console with
the editors built in. For kids and parents there's [moybyte.com](https://moybyte.com).

| ![The sprite editor beside the running game in the Editor's window](docs/media/readme/paint.png) | ![A block program beside the game it drives in the Editor's window](docs/media/readme/blocks.png) |
|:--:|:--:|
| Sprites beside the game | Blocks turn into Python |

## What it runs on

| board | |
|---|---|
| **LilyGO T-Deck Plus** (ESP32-S3) | 320×240 handheld with keyboard, trackball and touch |
| **Waveshare ESP32-P4 7B** | 7″ 1024×600 touch screen, with a desk and windows |
| **Guition JC8012P4A1C** (ESP32-P4) | 10.1″ 1280×800 touch screen, with a desk and windows |
| **Elecrow CrowPanel Advance 10.1″** (ESP32-P4) | 10.1″ 1024×600 touch screen, with a desk and windows |
| **Guition JC3248W535** (ESP32-S3) | 3.5″ 320×480 touch screen, held upright |
| **M5Stack CoreS3 SE** (ESP32-S3) | 2″ 320×240 touch screen with the Faces Gamepad3 or Keyboard3 |
| **Seeed XIAO ESP32-S3** | No screen. It keeps your carts, and you use it from a browser over Wi-Fi |
| **ESP32-C3** (4 MB, e.g. Super Mini) | The same on the smallest chip, updated by cable |

| ![The code editor on the 320x240 handheld](docs/media/readme/handheld_code.png) | ![The sprite editor on the 320x240 handheld](docs/media/readme/handheld_paint.png) |
|:--:|:--:|
| Code on the T-Deck | Sprites on the T-Deck |

## What's in it

Tap a tile to read about it.

<table>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/windows.gif" width="192" height="144" alt="Three windows taking turns in front"><br><b>Windows</b></summary>Small screens show one thing at a time. Big ones have a desk, with your games, the editor and the apps in windows.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/editors.gif" width="192" height="144" alt="An editor switching from code to a sprite to music"><br><b>Editors on the device</b></summary>Code, blocks, sprites, maps, scenes and music, on the board itself. It saves as you go and has undo. If your game crashes, it shows you the line that broke.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/apps.gif" width="192" height="144" alt="A page turning into a calculator, then a canvas"><br><b>Apps</b></summary>Paint, Files, Notes, Storybook, Calc and more. A drawing from Paint can go in your game. You can write your own apps too (<a href="docs/app_api_v1.md">app API</a>).</details></td>
</tr>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/multiplayer.gif" width="192" height="144" alt="A ball crossing between two handheld consoles"><br><b>Local multiplayer</b></summary>Two consoles in the same room play one game on two screens. No router, no cables. Not on the 10″ boards yet.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/pico8.gif" width="192" height="144" alt="A PICO-8 cart coming apart into its pieces and becoming a folder"><br><b>PICO-8 import</b></summary>Drop a <code>.p8</code> or <code>.p8.png</code> cart on the browser console and it becomes a Lua cart you can open in the editors.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/browser.gif" width="192" height="144" alt="A console's screen lifting off into a browser window"><br><b>In the browser</b></summary>The same console runs in a tab and keeps your carts there. You can also open a board's own page over Wi-Fi and edit its carts from a phone or laptop.</details></td>
</tr>
<tr>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/updates.gif" width="192" height="144" alt="A chip taking an update, glitching, and rewinding"><br><b>Updates</b></summary>Most boards update over Wi-Fi, on a stable or a beta channel. With an SD card in, they can go back to the old version if the new one won't start.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/getcarts.gif" width="192" height="144" alt="A cartridge dropping from a cloud onto a shelf as a progress bar fills"><br><b>Get Carts</b></summary>Download more carts, over Wi-Fi or in the browser. Some are other people's work, and each one shows its licence before you get it. They live in <a href="https://github.com/moybyte-org/carts">moybyte-org/carts</a>.</details></td>
<td width="33%" valign="top"><details><summary><img src="docs/media/features/yours.gif" width="192" height="144" alt="A window's wallpaper cycling through patterns while an icon is repainted"><br><b>Make it yours</b></summary>Pick a wallpaper, or run a cart as one. You can make your own colours for the windows too.</details></td>
</tr>
</table>

## Put it on a board

Plug the board in and open the [project site](https://os.moybyte.com/#flash) in
Chrome, Edge or Opera on a computer.

**A fresh install erases everything on the board itself: carts, saves, Wi-Fi and
password.** It doesn't touch an SD card. A board that already runs Moybyte
updates in its own Settings and keeps its carts. The ESP32-C3 updates from the
site: pick Update there, not Fresh install.

To build it yourself, see [`CONTRIBUTING.md`](CONTRIBUTING.md#build-and-flash-a-board).

## Run it on your computer

```bash
make setup
.venv/bin/python tools/simulate_desktop.py
```

You need Python 3.10 or newer, git, a C compiler and CMake. The packages, and
Windows, are in [`CONTRIBUTING.md`](CONTRIBUTING.md#development).

Arrows or WASD move, Z or Space is A, X is B, Enter runs and Esc quits. The mouse
is the touch screen. Pick **Make** to open the editor.

## Write a cart

A cart is a folder with a manifest, a script and a `config.json`, and sprites, a
map and sounds if you want them. There's no build step. `world.kind` names a kind
of thing, `spawn` makes one, and the console moves it by its `vx` and `vy`.

```python
# a tiny cart: move a ball with the D-pad
world.kind("ball")

def _init():
    stage.ball = spawn("ball", W // 2, H // 2)

def _update(dt):
    ball = stage.ball            # 120 pixels a second
    ball.vx = 120 * (btn("right") - btn("left"))
    ball.vy = 120 * (btn("down") - btn("up"))

def _draw():
    cls(col("dark_blue"))
    ball = stage.ball
    circ(ball.x, ball.y, 6, col("yellow"))
    print("MOVE ME", 8, 8, col("white"))
```

Save it as `main.py` in a folder, with a `config.json` of `{}` and this
`manifest.json`:

```json
{"format": "moy-1", "id": "me.ball", "title": "Ball", "runtime": "python", "main": "main.py",
 "fps": 30, "extensions": ["moybyte.world"], "moybyte": {"type": "game"}}
```

Then run `.venv/bin/python tools/simulate_desktop.py --cart <folder>`. The console
asks once before it opens a Python cart, because Python can reach the whole
console. **It runs a copy, so later edits to your folder don't show up.** Keep a
cart you're working on in `~/.moybyte/projects/`.

- [`docs/handbook/first_game.md`](docs/handbook/first_game.md) makes a whole game, step by step.
- [`docs/moy_cart_api.md`](docs/moy_cart_api.md) is the guide, and
  [`docs/api_reference.md`](docs/api_reference.md) lists every name.

For Lua, write `main.lua` and set `"runtime": "lua"`. C, C++ and Rust work too:
see moy-spec's [COMPILED.md](https://github.com/moybyte-org/moy-spec).

## The spec

The cart format is a public spec, [moy-spec](https://github.com/moybyte-org/moy-spec)
(MIT). This repo is the reference implementation of moy core 0.4.

## Security

An app asks for its permissions when you install it. Lua and compiled apps get
only those. A Python app isn't sandboxed: it can do anything on the console, and
so can a C app on an ESP32-S3. Updates are signed. Nothing protects a board from
somebody who has it in their hands. [`docs/os_2026-11.md`](docs/os_2026-11.md) §4
has the details.

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md), and open an issue before you start a
feature.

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
