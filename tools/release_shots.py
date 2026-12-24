#!/usr/bin/env python3
"""The release notes' pictures, rendered from the real shell on the host.

Each shot boots a fresh workstation over the seed carts (a throwaway store),
puts one feature of a release on the glass and writes it beside the notes that
name it, under docs/releases/media/<release>/. The OS bar's clock and the
random seed are pinned, so a rerun on an unchanged shell draws the same pixels.

    .venv/bin/python tools/release_shots.py 0.24/island  # the shots named
    .venv/bin/python tools/release_shots.py --tree DIR 0.22/handbook

A shot is the T-Deck's 320x240 glass at 1x, so every picture of the notes is
one size and the site sets them side by side (site/build.py's whats_new). A
shot belongs to the release whose feature it shows, and is rendered from that
release's own tree: `--tree DIR` runs the shell of a checkout of its tag
(`git worktree add DIR v0.22`, then `make unix-micropython` in DIR, with this
tree's .venv linked there), which keeps a later shell that changed the feature
out of its picture. Each shot is taken once and kept.
"""

import argparse
import os
import random
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The shell the shots render from: this tree's, or --tree's (read before the
# shell is imported).
TREE = (os.path.abspath(sys.argv[sys.argv.index("--tree") + 1])
        if "--tree" in sys.argv[:-1] else ROOT)
sys.path[:0] = [TREE, os.path.join(TREE, "tools")]
os.chdir(TREE)
from runtime import host_app  # noqa: E402
from readme_shots import CLOCK, DT, _frames, _image  # noqa: E402

OUT = os.path.join(ROOT, "docs", "releases", "media")
ISLAND = os.path.join(ROOT, "system_carts", "moybyte.moybyte_island.moy")
ISLAND_FPS = 60                         # the film's frames a second (its main.lua's FPS)


def _handheld(carts, variant="dark"):
    random.seed(1)
    ws = host_app.build_workstation(carts)
    ws.look.set_theme("moy", persist=False, variant=variant)
    ws.bar_layer.clock_text = lambda: CLOCK
    ws.ach.mute = True
    _frames(ws, 3)
    return ws


def handbook_chapters(carts):
    """The Handbook on the handheld as 0.22 brought it: its First game
    chapters."""
    ws = _handheld(carts)
    ws.spine.open_app(ws.app("handbook"))
    _frames(ws, 10)
    return _image(ws)


def handbook(carts):
    """The Handbook on the handheld, on its first page, scrolled to where Moy
    says hello."""
    ws = _handheld(carts)
    app = ws.app("handbook")
    ws.spine.open_app(app)
    _frames(ws, 3)
    app.show("hello", deep=False)
    _frames(ws, 5)
    app.engine.scroll_to("chapter", 70)
    _frames(ws, 10)
    return _image(ws)


def island(carts, frame=45):
    """Moybyte Island on the handheld, `frame` frames into its film (at its
    FPS): the island in the morning, Moy and Zip on their way to the arcade."""
    from array import array
    from runtime import moycore
    there = os.path.join(carts, os.path.basename(ISLAND))
    shutil.copytree(ISLAND, there)
    with open(os.path.join(there, "config.json"), "w") as f:
        f.write('{"frame_cell": 1}')    # each draw writes the film frame it shows to cell 2
    ws = _handheld(carts)
    ws.ach.seed({"first_open": 20261208, "first_run": 20261208})
    cart = next(c for c in ws.home.runnable_items() if c.get("title") == "Moybyte Island")
    ws.home.select_cart(cart)
    ws.open()
    cells = array("i", bytes(1024))
    end = time.monotonic() + 30 + frame / ISLAND_FPS     # the film plays on the wall clock
    while time.monotonic() < end:
        ws.input.begin_frame()
        ws.frame(DT)
        moycore.pmem_image(cells)
        if cells[2] >= frame:
            break
        time.sleep(DT / 2)
    else:
        sys.exit("!! Moybyte Island never reached frame %d" % frame)
    if ws.run.player.cart_error is not None:
        sys.exit("!! Moybyte Island: %s" % ws.run.player.cart_error)
    return _image(ws)


def island_blueprint(carts):
    """Moybyte Island's blueprint scene (its Shot 13), 44 s into the film:
    the plan laid out on paper."""
    return island(carts, frame=44 * ISLAND_FPS)


class _Card:
    """The kernel's kept Use SD card switch, as a board with a slot has it."""

    def __init__(self, on):
        self.on = on

    def __call__(self, *on):
        if on:
            self.on = on[0]
            return True
        return self.on


def sd_card(carts):
    """Settings on the handheld, scrolled to General, Use SD card turned off."""
    ws = _handheld(carts)
    card = _Card(False)
    ws.toggles.card_keep = lambda: card
    ws.spine.load_system()                  # the start's apply reads the kept switch
    ws.open_settings()
    _frames(ws, 3)
    layer = ws.settings_layer
    keys = [r[0] for r in layer._settings_rows()]
    layer.show_row(keys[keys.index("use_card") + 1])      # the line under it shows too
    _frames(ws, 4)
    layer.show_row("use_card")
    _frames(ws, 10)
    return _image(ws)


def _keys(drv, text):
    """`text` typed on the handheld's keyboard, a key a frame."""
    for ch in text:
        drv.key_down(ord(ch))
        drv.frame(DT)
        drv.key_up(ord(ch))
        drv.frame(DT)


def completion(carts):
    """The handheld's Code tab over Star Catcher's draw, a word begun at the
    end of its floor's line: the completion list open on what was typed,
    its first row's signature and doc line under it."""
    from runtime import ui_draw
    ws = _handheld(carts)
    cart = next(c for c in ws.home.runnable_items() if c.get("title") == "Star Catcher")
    ws.home.select_cart(cart)
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ui_draw.input_kind("keys")
    ed = ws.editor
    lines = list(ed.lines)
    at = next(i for i in range(lines.index("def _draw():"), len(lines))
              if lines[i].startswith("    rect("))
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    ed.goto_row(at, len(ed.lines[at]))
    drv.frame(DT)
    _keys(drv, " ci")
    _frames(ws, 10)
    return _image(ws)


class _SshServer:
    """The SSH server's face (native/moy_ssh), which the host's image lacks."""

    def start(self, path):
        pass

    def stop(self):
        pass

    def parked(self):
        return True

    def stats(self):
        return (0,) * 8


class _WebHost:
    """The console's web server's face, over a fixed address."""

    serving = False
    error = None

    def start(self):
        self.serving = True

    def stop(self):
        self.serving = False

    def url(self):
        return "http://192.168.1.42"

    def paired_url(self):
        return self.url() + "/#pair"

    def browsers(self):
        return []


def services(carts):
    """Settings' Services page on the handheld: SSH (a console password set)
    and the Browser console beside it, the Browser console turned on."""
    import console_services
    import ssh_service
    real = ssh_service._N
    ssh_service._N = _SshServer()
    try:
        ws = _handheld(carts)
        ws.webhost = _WebHost()
        ssh_service.set_password(ws, "moybyte-pw")
        console_services.turn(ws, console_services.WEB, True)
        ws.open_settings()
        _frames(ws, 3)
        ws.settings_layer.open_page("services")
        _frames(ws, 10)
        return _image(ws)
    finally:
        ssh_service._N = real


def _edit(ws, title, tab):
    """The seed cart `title` open in the Editor on `tab`."""
    ws.home.select_cart(next(c for c in ws.home.runnable_items() if c.get("title") == title))
    ws.open_in_editor()
    ws.text.set_menu_view(tab)
    _frames(ws, 10)


def blocks(carts):
    """The handheld's Blocks tab over Coin Quest: the Stage's scripts."""
    ws = _handheld(carts)
    _edit(ws, "Coin Quest", "blocks")
    return _image(ws)


def sounds(carts):
    """The handheld's Sounds tab over Moy's Jump, on a song of five rows made
    of the cart's own sounds (4 its chords, 5 its drums)."""
    from runtime import audio
    ws = _handheld(carts)
    _edit(ws, "Moy's Jump", "music")
    ws.run.audio.bank.music[:] = [audio.MusicTrack(
        [[4, -1], [4, 5], [4, 5, 0], [4, 5, 0, 3], [-1, 5, 1]], speed=2)]
    mu = ws.music_ui
    mu.musicedit = None                 # its editor made again over that song
    mu.build()
    mu.set_view("song")
    _frames(ws, 10)
    return _image(ws)


def _upright(carts):
    """The Guition S3's console held upright, under a finger."""
    random.seed(1)
    ws = host_app.build_workstation(carts, sys_size=(320, 480), panel_diagonal_in=3.5)
    ws.use_inputs([("local", "touch")])
    ws.look.set_theme("moy", persist=False, variant="dark")
    ws.bar_layer.clock_text = lambda: CLOCK
    ws.ach.mute = True
    _frames(ws, 3)
    return ws


def upright(carts):
    """The upright glass twice, at half its size: Star Catcher's Code tab, and
    the game over the touch pad."""
    from PIL import Image
    ws = _upright(carts)
    _edit(ws, "Star Catcher", "code")
    code = _image(ws)
    ws = _upright(carts)
    ws.home.select_cart(next(c for c in ws.home.runnable_items()
                             if c.get("title") == "Star Catcher"))
    ws.open()
    _frames(ws, 60)
    out = Image.new("RGB", (320, 240), (0, 0, 0))
    for x, glass in ((6, code), (164, _image(ws))):
        out.paste(glass.resize((150, 225), Image.LANCZOS), (x, 7))
    return out


# name -> its render; the picture's alt text is the notes' (docs/releases/).
SHOTS = {
    "0.22/handbook": handbook_chapters,
    "0.24/handbook": handbook,
    "0.24/island": island,
    "0.24/sdcard": sd_card,
    "0.25/completion": completion,
    "0.25/services": services,
    "0.25/island": island_blueprint,
    "0.26/blocks": blocks,
    "0.26/sounds": sounds,
    "0.26/upright": upright,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="shots to make (default: all of %s)"
                    % ", ".join(SHOTS))
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--tree", default=ROOT, help="the release's own checkout to render from")
    args = ap.parse_args()
    names = args.names or list(SHOTS)
    bad = [n for n in names if n not in SHOTS]
    if bad:
        ap.error("no such shot: %s" % ", ".join(bad))
    for name in names:
        with tempfile.TemporaryDirectory() as tmp:
            carts = os.path.join(tmp, "carts")
            host_app.moy_carts.ensure_dirs(carts)
            img = SHOTS[name](carts)
        path = os.path.join(args.out, name + ".png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img = img.convert("RGB").quantize(colors=256, method=2, dither=0)
        img.save(path, optimize=True)
        print("%s  %dx%d  %d bytes" % (path, img.width, img.height, os.path.getsize(path)))


if __name__ == "__main__":
    main()
