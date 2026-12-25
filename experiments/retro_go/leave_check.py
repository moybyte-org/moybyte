"""Leaving a game for the library, on the host console: the cart's library
picks a homebrew ROM, the game's pause card holds its own row (Choose
another game), that row and Quit each land on the library again with its
list on the ROM picked, and Quit there leaves the cart.

    python3 experiments/retro_go/build.py library gbc
    python3 experiments/retro_go/leave_check.py [--out DIR]
    python3 experiments/retro_go/build.py library gbc --chip wasm
    python3 experiments/retro_go/leave_check.py --wasm
    python3 experiments/retro_go/leave_check.py --roms arm.gba,ucity-advance.gba
    python3 experiments/retro_go/leave_check.py --roms arm.gba,dragons-castle.md

`--out` keeps a picture of the pause card and of the library after it;
`--wasm` plays the wasm module, as the browser does, which reads the row's
choice itself (port/moy_rg_match.c); `--roms A,B` names two of fetch.sh's
ROMs, and the game played is B.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")]

ROMS = ("cgb-acid2.gbc", "ucity.gbc")       # fetch.sh's homebrew
PICK = 2                                    # the list's row of the ROM played
DT = 1.0 / 60.0


def png(canvas, path):
    import pixel_goldens
    import pngwrite
    pngwrite.write_png(path, pixel_goldens.rgb565_rows(canvas._buf, canvas.w, canvas.h),
                       canvas.w, canvas.h)


def main():
    global ROMS, PICK
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--wasm", action="store_true", help="the wasm module, not the native one")
    ap.add_argument("--roms", default=",".join(ROMS), help="two of roms/; the last is played")
    args = ap.parse_args()
    ROMS = tuple(args.roms.split(","))
    PICK = sorted(ROMS).index(ROMS[-1]) + 1     # the list is in the names' order
    from runtime import host_app
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    import app_perms

    tmp = tempfile.mkdtemp(prefix="retro_leave_")
    root = os.path.join(tmp, "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = os.path.join(root, "retro_go.moy")
    shutil.copytree(os.path.join(HERE, "retro_go.moy"), dst)
    from moy_store_base import files_root
    roms = os.path.join(files_root(root), "Roms")
    os.makedirs(roms, exist_ok=True)
    for rom in ROMS:
        shutil.copy(os.path.join(HERE, "roms", rom), roms)
    with open(os.path.join(dst, "manifest.json")) as f:
        man = json.load(f)
    if args.wasm:
        for f in os.listdir(dst):
            if f.endswith(".elf"):
                os.remove(os.path.join(dst, f))
        for m in [man["moybyte"], *man["moybyte"]["modules"].values()]:
            m["native"] = [c for c in m["native"] if c != "host"]
            m.pop("wasm", None)         # the host stands in for the browser
        with open(os.path.join(dst, "manifest.json"), "w") as f:
            json.dump(man, f)
    ws = no_unlock_banner(host_app.build_workstation(root))
    drv = make_drv(ws)

    def frames(n=4):
        for _ in range(n):
            drv.frame(DT)
            if ws.run.player.cart_error is not None:
                sys.exit("cart error: %s" % ws.run.player.cart_error)

    def key(name):
        drv.press(name)
        frames(3)

    def on_library():
        c = ws.cart
        return c is not None and not c.get("opened") and ws.wm.top_is_player()

    def row():
        """The library's selected row, by its bar (library.c's draw)."""
        cv = ws.run.canvas
        for r in range(24):
            if cv.pix(318, 16 + r * 9) == 2:
                return r
        return None

    def pick():
        assert on_library(), "not on the library"
        while row() != PICK:
            key("down")
        key("a")
        frames(30)
        c = ws.cart
        assert c.get("opened", "").endswith(ROMS[-1]), c.get("opened")
        kind = type(ws.run.player.lua).__name__
        assert kind == ("WasmRun" if args.wasm else "ElfGame"), kind

    def choose(label):
        drv.system_key()
        frames(2)
        card = ws.pause
        assert card.open and label in card.rows, card.rows
        while card.focused() != label:
            key("down")
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            png(ws.glass_canvas, os.path.join(args.out, "pause_%s.png" % label.split()[0].lower()))
        key("a")
        frames(20)

    try:
        ws.consent.opt(app_perms.app_id(man), "full_access", True)
        quiesce(ws)
        open_cart(ws, man["title"])
        frames(10)
        assert row() == 0, "a first run's list starts at its top"
        pick()
        rows = ws.run.player.menu_rows()
        assert rows == [(1, "Choose another game")], rows
        choose("Choose another game")
        assert on_library() and row() == PICK, (ws.screen, row())
        if args.out:
            png(ws.glass_canvas, os.path.join(args.out, "library_after.png"))
        pick()
        choose("Quit")
        assert on_library() and row() == PICK, (ws.screen, row())
        choose("Quit")
        assert ws.screen == "launcher", ws.screen
        print("leave_check: the row and Quit land on the library, on the ROM picked; "
              "Quit there leaves the cart")
    finally:
        ws.spine.exit()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
