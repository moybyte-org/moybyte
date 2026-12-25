"""Play the built Retro-Go cart on the host console, headless, and save frames.

    python3 experiments/retro_go/run_host.py ROM... [--frames N] [--every K]
        [--press FRAME:BUTTON ...] [--wasm] [--fast] [--out DIR]

Puts retro_go.moy in a fresh carts folder and the ROMs in its console's Roms
folder, opens the cart (its library) in the host Player, its full access
consented, and steps N frames of 1/60 s in real time (--fast: unpaced),
writing every K-th frame as DIR/frame_<n>.png, the console's own canvas read
as RGB565. A press holds BUTTON (left, right, up, down, a, b, run) for the
twelve frames from FRAME: the library's first row is Multiplayer, so DOWN
then A opens its first ROM, which runs its system's module, native, or its
wasm one with --wasm. --module runs a module
straight, the first ROM its own rom.<ext>.
"""

import argparse
import itertools
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "runtime")]

from PIL import Image  # noqa: E402

BUTTONS = ("left", "right", "up", "down", "a", "b", "run")


def png(canvas, path):
    buf = bytes(canvas._buf)
    w, h = canvas.w, canvas.h
    rgb = bytearray(w * h * 3)
    hi, lo = (0, 1) if getattr(canvas, "swapped565", False) else (1, 0)
    for i in range(w * h):
        v = buf[2 * i + hi] << 8 | buf[2 * i + lo]
        r, g, b = v >> 11, (v >> 5) & 63, v & 31
        rgb[3 * i:3 * i + 3] = bytes(((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)))
    Image.frombytes("RGB", (w, h), bytes(rgb)).save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roms", nargs="+",
                    help="a ROM, or FOLDER/=ROM for one in a folder of Roms")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--every", type=int, default=0)
    ap.add_argument("--press", action="append", default=[])
    ap.add_argument("--wasm", action="store_true", help="the wasm module, not the native one")
    ap.add_argument("--module", help="run this module as the cart's main, the first ROM its "
                                     "own rom.<ext>, instead of the library")
    ap.add_argument("--beside", metavar="FILE", help="a file put in the cart's folder")
    ap.add_argument("--pull", type=int, metavar="FRAME", help="the module's ROM is gone from that frame on, as with "
                    "its card pulled out")
    ap.add_argument("--secs", type=float, help="as many frames as come unpaced in so long, not --frames")
    ap.add_argument("--fast", action="store_true", help="unpaced, as fast as the host runs")
    ap.add_argument("--out", default=os.path.join(HERE, "build", "frames"))
    args = ap.parse_args()

    from runtime import host_app
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    import app_perms

    tmp = tempfile.mkdtemp(prefix="retro_go_")
    root = os.path.join(tmp, "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = os.path.join(root, "retro_go.moy")
    shutil.copytree(os.path.join(HERE, "retro_go.moy"), dst)
    from moy_store_base import files_root
    roms = os.path.join(files_root(root), "Roms")
    os.makedirs(roms, exist_ok=True)
    for rom in args.roms:
        sub, _, path = rom.rpartition("/=")
        os.makedirs(os.path.join(roms, sub), exist_ok=True)
        shutil.copy(path, os.path.join(roms, sub))
    with open(os.path.join(dst, "manifest.json")) as f:
        man = json.load(f)
    if args.module:
        m = man["moybyte"]["modules"][args.module]
        man["main"] = "%s.host.elf" % args.module
        man["moybyte"]["native"] = m["native"]
        shutil.copy(args.roms[0], os.path.join(dst, "rom" + os.path.splitext(args.roms[0])[1]))
        with open(os.path.join(dst, "manifest.json"), "w") as f:
            json.dump(man, f)
    if args.beside:
        shutil.copy(args.beside, dst)
    if args.wasm:
        for f in os.listdir(dst):
            if f.endswith(".elf"):
                os.remove(os.path.join(dst, f))
        for m in man["moybyte"]["modules"].values():
            m["native"] = [c for c in m["native"] if c != "host"]
            m.pop("wasm", None)         # the host stands in for the browser
        with open(os.path.join(dst, "manifest.json"), "w") as f:
            json.dump(man, f)
    os.makedirs(args.out, exist_ok=True)

    ws = no_unlock_banner(host_app.build_workstation(root))
    presses = {}
    for p in args.press:
        at, name = p.split(":")
        for k in range(12):
            presses.setdefault(int(at) + k, []).append(name)
    try:
        ws.consent.opt(app_perms.app_id(man), "full_access", True)
        quiesce(ws)
        open_cart(ws, man["title"])
        drv = make_drv(ws)
        t0 = time.monotonic()
        for n in itertools.count():
            if time.monotonic() - t0 >= args.secs if args.secs else n >= args.frames:
                break
            if n == args.pull:
                gone = os.path.join(dst, "rom" + os.path.splitext(args.roms[0])[1])
                os.truncate(gone, 0)            # a run that has it open reads nothing more
                os.remove(gone)
            held = presses.get(n, [])
            for name in BUTTONS:
                ws.input.set_button(name, name in held)
            drv.frame(1.0 / 60.0)
            if not (args.fast or args.secs):
                wait = t0 + (n + 1) / 60.0 - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
            player = ws.run.player
            if player.cart_error is not None:
                sys.exit("cart error: %s" % player.cart_error)
            if args.every and (n + 1) % args.every == 0:
                png(ws.run.canvas, os.path.join(args.out, "frame_%04d.png" % (n + 1)))
        dt = time.monotonic() - t0
        print("%d frames in %.2f s (%.1f fps), Player: %s" % (
            n, dt, n / dt, type(player.lua).__name__))
        png(ws.run.canvas, os.path.join(args.out, "last.png"))
        ws.input.cart_quit = True
        drv.frame(1.0 / 60.0)
    finally:
        import moy_log
        got = moy_log.read(0, 64)
        while got:
            for e in got:
                print("log:", e)
            got = moy_log.read(got[-1][0] + 1, 64)
        ws.spine.exit()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
