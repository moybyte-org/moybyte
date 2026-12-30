# Contributing to Moybyte

Thanks for your interest! First, the promise that governs everything here:

> **Everything you'd do as a person is free, forever.** Run the simulator,
> flash the firmware on your own board, modify it, teach with it, make and
> sell your own carts. The only thing that needs a commercial license is
> selling hardware or a competing commercial product built on the console —
> and even that restriction expires per release after two years. See
> [`LICENSE.md`](LICENSE.md).

## Which branch

**Branch off `dev`, and target `dev` with your pull request.** `dev` is where work lands;
`master` is the tested tree that people's boards actually run — the project
site flashes it and the stable over-the-air channel offers it, so a change gets
there only after a maintainer has tested it on the hardware it touches (the
merge into `master` is the release, and it bumps the firmware version).

Builds off `dev` are published as **beta** firmware, which is how a change can
be tried on a real board before it is anyone's default. GitHub offers
`master` as the base, so switch a pull request's base to `dev`.

## Before you start

- **Bugs / small fixes:** open an issue or a pull request directly.
- **Features:** open an issue first. The console is deliberately small and
  opinionated ("learn to make", not "learn to use": `docs/os_2026-11.md` §2);
  a quick design conversation saves you from building something we can't
  merge.
- **Carts:** carts you author are **yours** — license them however you like.
  To offer one for the console, see
  [moybyte-org/carts](https://github.com/moybyte-org/carts); a store for
  user carts is #122. A game needs only the cart API (moy-spec's SPEC.md,
  Moybyte's page of it `docs/moy_cart_api.md`); an app for the console is
  written against `docs/app_api_v1.md`, whose UI tree is the one way an app
  draws its interface.

## Developer Certificate of Origin (DCO)

Because the console is under a source-available license (FSL) that the project
also licenses commercially, we need to know every contribution is yours to
give. We use the [Developer Certificate of Origin](https://developercertificate.org/)
— no CLA paperwork, just sign off each commit:

```bash
git commit -s
```

This appends `Signed-off-by: Your Name <you@example.com>`, certifying you
wrote the change (or have the right to submit it) and that the project may
distribute it under its licenses, including the FSL's future-MIT grant and
commercial licensing. Pull requests without sign-off can't be merged.

## Development

```bash
make setup          # .venv + editable install (the dev + sim extras)
make test           # pytest, the fast loop
make preflight      # what CI runs, in CI's order: the gate before you push
.venv/bin/python tools/simulate_desktop.py   # the console itself, on your PC
```

The host side needs Python 3.10 or newer with its `venv` module (preflight
tests 3.11), git, a C compiler (`cc` or `gcc` on PATH, or `$CC`) and CMake: the
simulator runs the boards' C library and their WebAssembly engine. Without CMake,
compiled carts don't run on the host and the tests that play them fail.
Debian/Ubuntu `sudo apt install build-essential cmake git python3-venv`, Fedora
`sudo dnf install gcc cmake git`, macOS `xcode-select --install` and
`brew install cmake`. `make test` builds a desktop MicroPython and runs the whole
host suite, which takes many minutes; `.venv/bin/python -m pytest
tests/<file>.py` runs one file. `make preflight` runs `tools/preflight.sh`, which needs Docker: it
runs the host suite in CI's own image (ubuntu 26.04, Python 3.11,
`tools/ci_image/`), and `--native` runs it on your OS instead. It adds the
browser lane when your change reaches the web console and every board's image
when it reaches firmware; its header lists the lanes and why their order
matters. `make test` alone is not the CI job. A board's image builds in Docker
too, in the same Dockerfile's board stage (ESP-IDF and its toolchains, pinned):
each `firmware/*/build.sh` enters it itself, and `MOYBYTE_BUILD_NATIVE=1` builds
on your own ESP-IDF toolchain instead.

`CLAUDE.md` is the map of the repository (for people as much as for AI tools):
which doc is the authority for what you are about to touch, and the rules that
bite there. Three of them catch newcomers:

- **Host and device are one codebase.** Every tier draws through one canvas
  class, `device_canvas.DeviceCanvas` (`device/device_canvas.py`), which the
  host runs through `runtime/host/host_canvas.py`. A drawing change lands
  there, or one cart stops looking the same everywhere.
- **Docs say what IS**, in the present tense, and change with the behaviour
  they describe. A measured number lives in an issue or a generated ledger
  under `docs/perf/`, never in prose. `make test` runs `tools/check_docs.py`.
- **Boards:** each lives in its own directory under `firmware/`, whose README
  is the authority on its hardware, build and flashing. Flashing needs
  `.venv/bin/python -m pip install -e '.[device]'` (esptool, pyserial), and
  `tools/board.py` builds, flashes and tests a board by its id ([below](#build-and-flash-a-board)). Untested on a board is fine for a change that reaches firmware;
  say so in the pull request and the maintainers flash and verify.

Match the surrounding code's style; tests go in `tests/`.

### More of the simulator

```bash
# the 1024x600 desktop
.venv/bin/python tools/simulate_desktop.py --size 1024x600 --windowed

# run one cart
.venv/bin/python tools/simulate_desktop.py --cart system_carts/moybyte.star_catcher.moy

# a headless tour, recorded to a GIF (how the README's GIFs are made)
.venv/bin/python tools/simulate_desktop.py --demo --gif demo.gif

# the browser build (downloads emsdk on its first run), served at http://localhost:8321/
cd firmware/web_runner && ./build.sh && ../../.venv/bin/python serve.py
```

`--cart` copies a cart from outside the cart store (`~/.moybyte/projects/`) the
first time and runs that copy afterwards, so later edits to the original don't
show up. Keep a cart you are working on inside the store. Super (Cmd, the Windows
key) opens the menu.

**On Windows** the Makefile doesn't work, so set up by hand and use
`.venv\Scripts\python` wherever the docs say `.venv/bin/python`:

```bat
py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip setuptools
.venv\Scripts\python -m pip install -e ".[dev,sim]"
```

## Build and flash a board

A board's image builds in Docker, so you need Docker and a user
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

`master` is the tested branch: its builds go to `firmware-latest` and the stable
update channel. Work happens on `dev`, whose builds go to `firmware-beta` with each deploy of the dev site
and to boards that pick the beta channel in Settings → CHANNEL.

Read a board's README in `firmware/<board>/` before you change it. To port
Moybyte to a board of your own, `docs/board_port_guide.md` walks it from an
empty folder to a passing board.

## Opening the pull request

The project's home is GitHub,
[moybyte-org/moybyte](https://github.com/moybyte-org/moybyte). Branch off
`dev`, merge the current `dev` in before you open the pull request
(`git fetch origin && git merge origin/dev`; in a fork, the remote that points
here), and fill in the checklist of the
[pull request template](.github/pull_request_template.md). No CI
runs on a pull request: `make preflight` is the gate, so run it on the branch
with `dev` merged in, because a branch without `dev`'s tip tests a tree that is
not the one being merged, and say in the template what it reached.

## What we're unlikely to merge

Features that fight the positioning (`docs/os_2026-11.md` §2): an account
for local use, a console whose point is consuming rather than making, or
anything that breaks the fixed 320×240 indexed game canvas that lets one cart
run on every tier.
