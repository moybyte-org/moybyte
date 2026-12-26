"""A game's save, through Retro on the host console as a person meets it
(README.md, Saves): each system's ROM of save_roms.py is opened from the
library, played, and closed or killed, one process a run, the console's
folders kept between them, and the save file is read after each.

    python3 experiments/retro_go/save_check.py [gb nes sfc sms gba md iso] [--wasm] [--keep]

With no system it plays every one whose module is built.

What a system must show, in order:
  killed      a run killed two and a half seconds in has its save, written
              by nothing but the game's memory having come to rest
  unsettled   a change made a third of a second before a kill (a tenth for
              a wasm module, which writes sooner) is the one thing lost: the
              file is the last one that rested
  closed      a change made a third of a second before the console closes
              the game is kept
  left        a change made a third of a second before the game is left by
              the pause card's Quit, by its Choose another game or by
              another cart opened over it is on the storage by the time the
              next cart opens, and the game opened again from there has it
  same name   another ROM under the same file name starts its own save and
              leaves the first's alone
  moved       the first ROM, in another folder and under another name,
              finds its save
  restless    memory that changes every frame is still written, every few
              seconds
  torn        a write a power cut left half done is not the save: the one
              before it is
  refused     storage that takes no write is said on the screen, for as
              long as ever once a pause card that opened over it closes,
              and the save is kept once it takes one again (the folder is
              made read-only, and writable again 200 frames in);
              a game left while it takes none ends in a notification
and the Game Boy besides, on save_roms.py's MBC3:
  clock       the cartridge's clock is kept after its RAM and goes on from
              there, by the console's clock too in a native module
"""

import argparse
import glob
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "runtime"), HERE]

import save_roms  # noqa: E402

BUTTONS = ("left", "right", "up", "down", "a", "b", "run")
MODULE = {"gb": "gbc", "nes": "nes", "sfc": "snes", "sms": "sms", "gba": "gba", "md": "gen", "iso": "ps1"}
# The console's button a system's ROM reads as its first (save_roms.py's "A")
# and its second.
FIRST = {"gb": "a", "nes": "a", "sfc": "a", "sms": "b", "gba": "a", "md": "a", "iso": "a"}
SECOND = {"gb": "b", "nes": "b", "sfc": "b", "sms": "a", "gba": "b", "md": "b", "iso": "b"}
# What a cartridge's fresh save memory holds, which the ROM counts up from.
FRESH = {"gb": 0xFF, "nes": 0x00, "sfc": 0x00, "sms": 0x00, "gba": 0xFF, "md": 0x00, "iso": 0x00}
# Where the ROM counts in its save: a disc in a sector of its memory card.
AT = {"iso": save_roms.CARD_SECTOR * 128}
LEAVES = ("Quit", "Choose another game", "another cart")
NOTICE_ROWS = (226, 240)
PAUSED = 400            # draws: a notice stands for 300 (port/moy_rg_save.c)


def session(args):
    """One run of the console on args.root: Retro's library, its one ROM
    opened, args.frames frames of the game, then closed or killed."""
    from runtime import host_app
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    import app_perms

    root = os.path.join(args.root, "carts")
    dst = os.path.join(root, "retro_go.moy")
    with open(os.path.join(dst, "manifest.json")) as f:
        man = json.load(f)
    ws = no_unlock_banner(host_app.build_workstation(root))
    ws.consent.opt(app_perms.app_id(man), "full_access", True)
    quiesce(ws)
    open_cart(ws, man["title"])
    drv = make_drv(ws)
    presses = {}
    for p in args.press:
        at, name, n = p.split(":")
        for k in range(int(n)):
            presses.setdefault(int(at) + k, []).append(name)

    def frame(held):
        for name in BUTTONS:
            ws.input.set_button(name, name in held)
        drv.frame(1.0 / 60.0)
        if ws.run.player.cart_error is not None:
            sys.exit("cart error: %s" % ws.run.player.cart_error)

    # The library: DOWN to the ROM where its list opens on the Multiplayer
    # row (it opens on the ROM last picked), then A until the console runs
    # the ROM's module.
    down = []
    for n in range(600):
        if n == 10 and ws.run.canvas.pix(318, 16 + 9) != 2:     # library.c's bar
            down = ["down"]
        if (ws.cart or {}).get("opened"):
            break
        frame(down if 10 <= n < 14 else ["a"] if n >= 30 and n % 8 == 0 else [])
    else:
        sys.exit("the library did not open the ROM")
    for _ in range(8):
        frame([])

    def notice():
        c = ws.run.canvas
        row = bytes(c._buf)[2 * c.w * NOTICE_ROWS[0]:2 * c.w * NOTICE_ROWS[1]]
        return row[:2 * c.w] == bytes(2 * c.w) and any(row)

    said, paused = 0, -1
    for n in range(args.frames):
        if args.allow and n == args.allow:
            os.chmod(os.path.join(args.root, "apps", "retro_go"), 0o755)
        if args.pause and paused < 0 and notice():
            # The pause card over the notice, for longer than one stands
            drv.system_key()
            for _ in range(PAUSED):
                frame([])
            if not ws.pause.open or not notice():
                sys.exit("under the pause card: open %r, said %r" % (ws.pause.open, notice()))
            if args.png:
                from run_host import png
                png(ws.sys_canvas, args.png)
            ws.pause.close()
            paused = said
        frame(presses.get(n, []))
        if n >= args.frames - 60:
            time.sleep(1.0 / 60.0)      # the module's writer polls by the wall's clock
        said += notice()
    print("SAID %d" % (said - max(paused, 0)))
    if args.png and not args.pause:
        from run_host import png
        png(ws.run.canvas, args.png)
    sys.stdout.flush()
    if args.end in LEAVES:
        leave(args, ws, drv, frame, man["title"])
    if args.end in LEAVES + ("kill",):
        sys.stdout.flush()
        os._exit(0)
    ws.input.cart_quit = True
    drv.frame(1.0 / 60.0)
    ws.spine.exit()


def leave(args, ws, drv, frame, title):
    """The game left the way args.end says; the save's bytes as the next cart
    opens, a LEFT line; then the game opened again from the library."""
    from ws_helpers import open_cart
    saves = os.path.join(args.root, "apps", "retro_go")
    seen, opens = [], ws.open

    def opened(*a, **k):
        for f in sorted(os.listdir(saves)):
            if not f.endswith("~part"):
                with open(os.path.join(saves, f), "rb") as h:
                    seen.append(h.read().hex())
        return opens(*a, **k)

    def library():
        c = ws.cart
        return c is not None and c.get("title") == title and not c.get("opened")

    def press(name):
        for held in ([name], [], []):
            frame(held)

    if args.end == "another cart":
        open_cart(ws, "Star Catcher")       # ends the game itself: read after it
        ws.open = opened
        open_cart(ws, title)
    else:
        ws.open = opened
        drv.system_key()
        frame([])
        frame([])
        rows = ws.pause.rows
        if not ws.pause.open or args.end not in rows:
            sys.exit("the pause card: %r" % (rows,))
        for _ in range(rows.index(args.end)):
            press("down")
        press("a")
    for n in range(300):
        if library():
            break
        frame([])
        time.sleep(0.005)
    else:
        sys.exit("%s did not end at the library" % args.end)
    ws.open = opens
    print("LEFT " + (seen[0] if seen else ""))
    for _ in range(10):
        frame([])
    print("TOLD %d" % (ws.run.canvas.pix(318, 226) == 8))      # library.c's `said`
    if args.png:
        from run_host import png
        png(ws.sys_canvas, args.png)
    for n in range(300):
        if (ws.cart or {}).get("opened"):
            break
        frame(["a"] if n % 8 == 0 else [])
    else:
        sys.exit("the library did not open the ROM again")
    for _ in range(150):
        frame([])
        time.sleep(1.0 / 60.0)


class Console:
    """The folders one console keeps between runs, and a run of it."""

    def __init__(self, wasm):
        from runtime import host_app
        from moy_store_base import files_root
        self.tmp = tempfile.mkdtemp(prefix="retro_save_")
        self.wasm = wasm
        root = os.path.join(self.tmp, "carts")
        host_app.moy_carts.ensure_dirs(root)
        dst = os.path.join(root, "retro_go.moy")
        shutil.copytree(os.path.join(HERE, "retro_go.moy"), dst)
        if wasm:
            with open(os.path.join(dst, "manifest.json")) as f:
                man = json.load(f)
            for f in glob.glob(os.path.join(dst, "*.elf")):
                os.remove(f)
            for m in [man["moybyte"], *man["moybyte"]["modules"].values()]:
                m["native"] = [c for c in m["native"] if c != "host"]
                m.pop("wasm", None)     # the host stands in for the browser
            with open(os.path.join(dst, "manifest.json"), "w") as f:
                json.dump(man, f)
        self.roms = os.path.join(files_root(root), "Roms")
        self.saves = os.path.join(self.tmp, "apps", "retro_go")

    def rom(self, data, path):
        """`data` as the console's one ROM, at `path` under Roms."""
        shutil.rmtree(self.roms, ignore_errors=True)
        full = os.path.join(self.roms, path)
        os.makedirs(os.path.dirname(full))
        with open(full, "wb") as f:
            f.write(data)

    def run(self, frames, end, press=(), allow=0, pause=False):
        cmd = [sys.executable, os.path.abspath(__file__), "--session", self.tmp,
               "--frames", str(frames), "--end", end, "--allow", str(allow)]
        cmd += ["--pause"] if pause else []
        for p in press:
            cmd += ["--press", p]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            sys.exit("the run failed:\n%s\n%s" % (r.stdout[-2000:], r.stderr[-4000:]))
        left = [line for line in r.stdout.splitlines() if line.startswith("LEFT ")]
        self.left = bytes.fromhex(left[-1].split()[1]) if left else None
        told = [line for line in r.stdout.splitlines() if line.startswith("TOLD ")]
        self.told = int(told[-1][5:]) if told else None
        said = [line for line in r.stdout.splitlines() if line.startswith("SAID ")]
        return int(said[-1].split()[1])

    def files(self):
        """The save files, {name: bytes}."""
        out = {}
        for f in sorted(glob.glob(os.path.join(self.saves, "*"))):
            with open(f, "rb") as h:
                out[os.path.basename(f)] = h.read()
        return out


def check(system, wasm, keep):
    with open(os.path.join(HERE, "roms", "save." + system), "rb") as f:
        rom = f.read()
    other = rom[:-1] + bytes([rom[-1] ^ 0x5A])         # another ROM: its last byte differs
    con = Console(wasm)
    a, b = FIRST[system], SECOND[system]
    at = AT.get(system, 0)
    name = "save." + system
    done = []

    def expect(what, got, want):
        if got != want:
            sys.exit("%s%s, %s: %r, not %r\n%s" % (
                system, " (wasm)" if wasm else "", what, got, want, con.tmp))
        done.append(what)

    def only():
        files = con.files()
        assert len(files) == 1, files.keys()
        return next(iter(files.values()))[at:]

    def counted(n):
        return (FRESH[system] + n) & 0xFF

    try:
        con.rom(rom, system + "/" + name)
        con.run(150, "kill")
        expect("killed", only()[0], counted(1))
        first = next(iter(con.files()))
        expect("its name", first.startswith("saves%2fsave.") and first.endswith(".sav"), True)

        con.run(140, "kill", ["%d:%s:4" % (134 if wasm else 120, a)])
        expect("unsettled", only()[0], counted(2))

        con.run(140, "clean", ["120:%s:4" % a])
        count = 4
        expect("closed", only()[0], counted(count))

        for way in LEAVES:
            con.run(170, way, ["150:%s:4" % a])
            count += 2
            expect("left by %s" % way, con.left[at], counted(count))
            expect("...with nothing to tell", con.told, 0)
            count += 1                      # it counts as it boots
            expect("...and opened again", only()[0], counted(count))

        con.rom(other, "elsewhere/" + name)
        con.run(150, "kill")
        files = con.files()
        expect("same name: two saves", len(files), 2)
        expect("same name: the first's", files[first][at], counted(count))
        expect("same name: its own", next(v for k, v in files.items() if k != first)[at], counted(1))

        con.rom(rom, "moved/Renamed (v2)." + system)
        con.run(150, "kill")
        files = con.files()
        expect("moved: no third save", len(files), 2)
        expect("moved", files[first][at], counted(count + 1))

        con.run(480, "kill", ["100:%s:370" % b])
        expect("restless", con.files()[first][at + 1] != FRESH[system], True)

        with open(os.path.join(con.saves, first + "~part"), "wb") as f:
            f.write(b"\xEE" * 100)
        con.run(150, "kill")
        files = con.files()
        expect("torn: the half is gone", sorted(files), sorted(set(files) - {first + "~part"}))
        expect("torn", files[first][at], counted(count + 3))

        # The save's file alone cannot be written: a folder is where it is staged.
        part = os.path.join(con.saves, first + "~part")
        os.makedirs(os.path.join(part, "x"))
        for way in LEAVES[1:2] if wasm else LEAVES:     # a wasm module hears of no other end
            con.run(40, way)
            expect("lost by %s: the library says so" % way, con.told, 1)
        shutil.rmtree(part)

        os.chmod(con.saves, 0o555)
        said = con.run(500, "kill", pause=True)
        expect("refused: said on after the pause card", said > 250, True)
        said = con.run(900, "kill", allow=200)
        expect("refused: said", said > 0, True)
        expect("refused: kept once storage takes it", con.files()[first][at], counted(count + 4))
        print("%s%s: %s" % (system, " (wasm)" if wasm else "", ", ".join(done)))
    finally:
        if os.path.isdir(con.saves):
            os.chmod(con.saves, 0o755)
        if not keep:
            shutil.rmtree(con.tmp, ignore_errors=True)


def check_clock(wasm, keep):
    """The Game Boy cartridge's clock, kept after its RAM: it goes on from
    where the save left it, and by the console's clock too in a native
    module, whose clock is the wall's."""
    with open(os.path.join(HERE, "roms", "save-clock.gb"), "rb") as f:
        rom = f.read()
    con = Console(wasm)
    try:
        con.rom(rom, "gb/save-clock.gb")
        con.run(150, "kill")
        (name, first), = con.files().items()
        assert len(first) == 8192 + 48 and first[2] == 0, (len(first), first[2])
        s, m, h, d = struct.unpack("<4I", first[8192:8208])
        stamp, = struct.unpack("<Q", first[8232:8240])
        assert (m, h, d) == (0, 0, 0) and (0 if wasm else 1) <= s <= 3, (s, m, h, d)
        if not wasm:
            assert abs(stamp - time.time()) < 60, stamp
            time.sleep(3)
        con.run(150, "kill")
        again = con.files()[name]
        went = (again[2] - s) % 60      # the clock as the second run started, against the save's
        assert again[3] == 0 and (went == 0 if wasm else 3 <= went <= 10), (again[2], s)
        print("gb%s: clock" % (" (wasm)" if wasm else ""))
    finally:
        if not keep:
            shutil.rmtree(con.tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("systems", nargs="*", default=[])
    ap.add_argument("--wasm", action="store_true", help="the wasm modules, not the native ones")
    ap.add_argument("--keep", action="store_true", help="leave the console's folders")
    ap.add_argument("--session", dest="root", help=argparse.SUPPRESS)
    ap.add_argument("--frames", type=int, default=150, help=argparse.SUPPRESS)
    ap.add_argument("--press", action="append", default=[], help=argparse.SUPPRESS)
    ap.add_argument("--end", default="clean", help=argparse.SUPPRESS)
    ap.add_argument("--allow", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--pause", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--png", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.root:
        return session(args)
    kind = "wasm" if args.wasm else "host.elf"
    built = [s for s, m in MODULE.items()
             if os.path.exists(os.path.join(HERE, "retro_go.moy", "%s.%s" % (m, kind)))]
    for system in args.systems or built:
        check(system, args.wasm, args.keep)
        if system == "gb":
            check_clock(args.wasm, args.keep)


if __name__ == "__main__":
    main()
