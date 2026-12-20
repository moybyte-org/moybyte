"""Play a built Retro-Go cart on the host console, headless, and save frames.

    python3 experiments/retro_go/run_host.py gbc ROM [--frames N] [--every K]
        [--press FRAME:BUTTON ...] [--out DIR]

Copies <core>.moy with ROM as its rom file into a fresh carts folder, opens
it in the host Player as the native module (its full access consented) or,
with --wasm, as the wasm module,
steps N frames of 1/60 s in real time (--fast: unpaced) and writes every K-th frame as DIR/frame_<n>.png,
the console's own canvas read as RGB565. A press holds BUTTON (left, right,
up, down, a, b, run) for the twelve frames from FRAME.
"""

import argparse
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
    ap.add_argument("core")
    ap.add_argument("rom")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--every", type=int, default=0)
    ap.add_argument("--press", action="append", default=[])
    ap.add_argument("--wasm", action="store_true", help="the wasm module, not the native one")
    ap.add_argument("--fast", action="store_true", help="unpaced, as fast as the host runs")
    ap.add_argument("--out", default=os.path.join(HERE, "build", "frames"))
    args = ap.parse_args()

    from runtime import host_app
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    import app_perms

    tmp = tempfile.mkdtemp(prefix="retro_go_")
    root = os.path.join(tmp, "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = os.path.join(root, args.core + ".moy")
    shutil.copytree(os.path.join(HERE, args.core + ".moy"), dst)
    shutil.copy(args.rom, os.path.join(dst, "rom." + args.core))
    if args.wasm:
        for f in os.listdir(dst):
            if f.endswith(".elf"):
                os.remove(os.path.join(dst, f))
    with open(os.path.join(dst, "manifest.json")) as f:
        man = json.load(f)
    if args.wasm:
        man["moybyte"]["native"] = [c for c in man["moybyte"]["native"] if c != "host"]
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
        player = ws.run.player
        drv = make_drv(ws)
        t0 = time.monotonic()
        for n in range(args.frames):
            held = presses.get(n, [])
            for name in BUTTONS:
                ws.input.set_button(name, name in held)
            drv.frame(1.0 / 60.0)
            if not args.fast:
                wait = t0 + (n + 1) / 60.0 - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
            if player.cart_error is not None:
                sys.exit("cart error: %s" % player.cart_error)
            if args.every and (n + 1) % args.every == 0:
                png(ws.run.canvas, os.path.join(args.out, "frame_%04d.png" % (n + 1)))
        dt = time.monotonic() - t0
        print("%d frames in %.2f s (%.1f fps), Player: %s" % (
            args.frames, dt, args.frames / dt, type(player.lua).__name__))
        png(ws.run.canvas, os.path.join(args.out, "last.png"))
        ws.input.cart_quit = True
        drv.frame(1.0 / 60.0)
    finally:
        import moy_log
        for e in moy_log.read(0, 64):
            print("log:", e)
        ws.spine.exit()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
