#!/usr/bin/env python3
"""How fast each of Retro's systems plays on a board: one game a system, timed.

    python3 tools/retro_speed.py build [--systems gbc,nes]
    python3 tools/retro_speed.py run BOARD [--games FILE] [--psram] [--out FILE]
    python3 tools/retro_speed.py table FILE...
    python3 tools/retro_speed.py put BOARD

`build` makes Retro's modules (experiments/retro_go/build.py) for both chips
and signs them, as a published cart's are, so a board runs them from its code
area: into build/signed/ the ones that ship, and into build/stats/ the same
ones whose log line of frames run and drawn comes every STATS frames and not
every 3600 (`--stats`, one constant).

`run` pushes the second kind as a cart of its own (FOLDER) beside the board's
Retro, which it leaves alone with its saves, and for each system the board's
chip runs opens the game, presses it past its title, and lets it play RUNS
times SECS seconds with nothing asked of the board meanwhile. A figure is a
sum over the module's own lines that began and ended inside the window. The
cart, its saves and the games it put there go after. `--psram` plays each
game once more with the code area off (`moy_elf.area(False)`), so the module
runs from its copy in PSRAM.

A game is retro_bench.BENCH's homebrew, or `--games`' own: a JSON object
{system: {"rom": path, "kind": what it is, in words, "press": [[seconds
after the open, button], ...], "hold": [button, ...]}}. A figure names the
game by `kind` alone, so a file of one's own games is kept out of the
repository and its names out of the table.

`put` replaces the board's Retro with the modules that ship; a file the cart
had beside them, its saves and the games in `Roms/` stay.
"""

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [p for p in (ROOT, HERE) if p not in sys.path]

import retro_bench  # noqa: E402

STATS = 300
RUNS, SECS = 2, 40.0
CHIPS = ("esp32p4", "esp32s3")
OUT = os.path.join(retro_bench.RETRO, "build")
FOLDER, TITLE, ID = "retro_speed.moy", "RetroSpeed", "local.retrospeed"
SETTLE_S = 5.0                          # after the last press, before the first window...
START_S = 25.0                          # ...which no game's loading reaches: a disc's is silent
OPEN_S = 60.0                           # a disc's start from a card is slow

# The presses that take each homebrew into play, seconds after it opened.
PRESS = {
    "gbc": [[6, "run"], [9, "down"], [11, "a"], [14, "a"], [17, "a"], [20, "a"]],
    "nes": [[4, "run"], [7, "run"], [10, "a"], [12, "a"], [14, "a"], [16, "a"]],
    "sms": [[4, "b"], [7, "b"], [10, "b"]],
    "gba": [[5, "run"], [8, "down"], [10, "a"], [13, "a"], [16, "a"], [19, "a"]],
    "gen": [[5, "run"], [8, "run"]],
}

_LINE = re.compile(r"\b(gbc|nes|sms|pce|gba|gen|ps1): (\d+) frames, (\d+) drawn in (\d+) ms")


def lines_of(log, system):
    """[(frames, drawn, ms)] of `system`'s lines in `log`, oldest first."""
    return [tuple(int(x) for x in m.groups()[1:])
            for m in (_LINE.search(s) for s in log) if m and m.group(1) == system]


def speed(log, system):
    """(emulated a second, drawn a second, seconds) over the lines that began
    in the window: the first one ended there but began before it. None where
    fewer than two came."""
    got = lines_of(log, system)[1:]
    ms = sum(g[2] for g in got)
    if not ms:
        return None
    return (round(sum(g[0] for g in got) * 1000.0 / ms, 1),
            round(sum(g[1] for g in got) * 1000.0 / ms, 1), round(ms / 1000.0, 1))


def games(path=None):
    """{system: {rom, kind, press, hold}}: `path`'s games, the bench's
    homebrew for the systems it leaves out."""
    out = {}
    for e in retro_bench.BENCH:
        out[e["system"]] = {"rom": os.path.join(retro_bench.ROMS, e["rom"]),
                            "kind": "homebrew: " + e["rom"], "press": PRESS.get(e["system"], []),
                            "hold": []}
    if path:
        with open(path) as f:
            for system, g in json.load(f).items():
                if system not in out:
                    raise SystemExit("%s: no system %r" % (path, system))
                if not g.get("kind"):
                    raise SystemExit("%s: %s has no `kind` to name it by" % (path, system))
                out[system] = {"rom": os.path.expanduser(g["rom"]), "kind": g["kind"],
                               "press": g.get("press", []), "hold": g.get("hold", [])}
    return out


def name_of(rom):
    """The game's name on the board, which says nothing of the file's own. A
    `.md` is a note's extension too, a `.gen` a Mega Drive's alone."""
    ext = os.path.splitext(rom)[1].lower()
    return "speed" + (".gen" if ext == ".md" else ext)


def manifest(chip):
    """The cart's, as a cart of its own with the systems `chip` runs."""
    with open(os.path.join(retro_bench.CART, "manifest.json")) as f:
        man = json.load(f)
    man["id"], man["title"] = ID, TITLE
    mods = man["moybyte"]["modules"]
    man["moybyte"]["modules"] = {s: m for s, m in mods.items() if chip in m["native"]}
    return man


# -- the modules -----------------------------------------------------------------

def sign(src, dst, chip):
    """The built module `src` as a signed one at `dst`. The key is read by the
    signer and goes nowhere else."""
    import elf_cart
    from tools import wasm_module
    key = wasm_module.signing_key()
    if key is None:
        raise SystemExit("no signing key on this machine: a board runs a module from its "
                         "code area only when it is signed with the key its image trusts")
    with open(src, "rb") as f:
        data = f.read()
    scheme = elf_cart.sig_scheme()
    data = wasm_module.sign(data, chip, key, scheme=scheme)
    why = wasm_module.verify(data, chip, scheme=scheme)
    if why is not None:
        raise SystemExit("%s: a board would refuse it: %s" % (os.path.basename(src), why))
    with open(dst, "wb") as f:
        f.write(data)


def build(systems):
    man = json.load(open(os.path.join(retro_bench.CART, "manifest.json")))["moybyte"]["modules"]
    script = os.path.join(retro_bench.RETRO, "build.py")
    subprocess.check_call([sys.executable, script, "library", "--chip", "wasm"])
    for kind, more in (("stats", ["--stats", str(STATS)]), ("signed", [])):     # the ones that ship last
        os.makedirs(os.path.join(OUT, kind), exist_ok=True)
        for chip in CHIPS:
            names = [s for s in systems if chip in man[s]["native"]]
            subprocess.check_call([sys.executable, script, "library", *names, "--chip", chip, *more])
            for stem in ["main"] + names:
                name = "%s.%s.elf" % (stem, chip)
                sign(os.path.join(retro_bench.CART, name), os.path.join(OUT, kind, name), chip)
                print("%-7s %-18s %8d bytes" % (
                    kind, name, os.path.getsize(os.path.join(OUT, kind, name))))


def cart(chip, kind, man, dst):
    """The cart folder `dst` for `chip` with `kind`'s signed modules; the
    systems whose module is not built are left out of `man` and answered."""
    missing = [s for s in man["moybyte"]["modules"]
               if chip in man["moybyte"]["modules"][s]["native"]
               and not os.path.isfile(os.path.join(OUT, kind, "%s.%s.elf" % (s, chip)))]
    os.makedirs(dst)
    for name in ("main.wasm", "SOURCE.txt", "LICENSES.txt"):
        shutil.copy(os.path.join(retro_bench.CART, name), dst)
    for stem in ["main"] + [s for s, m in man["moybyte"]["modules"].items()
                            if chip in m["native"] and s not in missing]:
        shutil.copy(os.path.join(OUT, kind, "%s.%s.elf" % (stem, chip)), dst)
    with open(os.path.join(dst, "manifest.json"), "w") as f:
        json.dump(man, f)
    return missing


# -- the board -------------------------------------------------------------------

_OPEN = ("(lambda I, item: (lambda g: (setattr(g, 'by', I.SHELL), I.INTENTS._give("
         "[c for c in ws.carts.all if c.get('title') == %r][0], g))[1])"
         "(I.INTENTS.grant_for(item)))(__import__('intents'), %r)")
_LOG = "[(e[0], e[-1]) for e in __import__('moy_log').read(%d, 60)]"
# What a run is read by: the sound's (queued, played, starved, ...), the
# output's frames written and underruns, None where the image has no audio, and the heap's
# (internal free, largest, PSRAM free, largest).
_HELPER = """
def _speed_read():
    try:
        import moy_audio as a
        snd = (a.snd_counts(),) + a.stats()[1:3]
    except (ImportError, AttributeError):
        snd = None
    return [snd, __import__('moy_elf').mem()]
"""
_READ = "ws._g['_speed_read']()"
_WAY = {0: "PSRAM (relocated)", 1: "PSRAM (in place)", 2: "flash"}


class Board:
    def __init__(self, b, name, board_dir):
        from tools import board_config
        self.b, self.name, self.dir = b, name, board_dir
        self.cfg = board_config.load(board_dir)
        self.chip = self.cfg["board"]["chip"]
        self.seen = 0
        self.root = str(b.pyval("__import__('moy_store_base').files_root(str(ws.carts_root))",
                                timeout=20, strict=True)).rstrip("/")

    def log(self):
        got = self.b.pyval(_LOG % self.seen, timeout=30) or []
        new = [text for at, text in got if at > self.seen]
        self.seen = max([at for at, _t in got] + [self.seen])
        return new

    def leave(self):
        for _ in range(3):
            if self.b.state().get("cart") is None:
                return
            self.b.leave_cart()
            self.b.drain(1.0)
        raise RuntimeError("a run is still open")

    def desk(self):
        self.leave()
        self.b.drain(3.0)
        return self.b.pyval("__import__('moy_elf').mem()", timeout=20)

    def wait(self, t0, at):
        while time.monotonic() - t0 < at:
            self.b.drain(min(0.5, max(0.05, at - (time.monotonic() - t0))))

    def play(self, system, game, runs, secs, shot=None):
        """The game opened, played and left; one record of what it did."""
        b = self.b
        desk = self.desk()
        self.log()
        item = "Roms/%s/%s" % (TITLE, name_of(game["rom"]))
        rec = {"board": self.name, "system": system, "game": game["kind"], "runs": [], "desk": desk}
        held = []
        try:
            if not b.pyval(_OPEN % (TITLE, item), timeout=OPEN_S):
                raise RuntimeError("the console did not open it")
            t0 = time.monotonic()
            for at, button in sorted(game["press"]):
                self.wait(t0, at)
                import p4_perf
                p4_perf.press(b, button)
            for button in game["hold"]:
                b.pyexec("ws.input.source('perf').set_button(%r, True)" % button, strict=True)
                held.append(button)
            self.wait(t0, max(START_S, time.monotonic() - t0 + SETTLE_S))
            rec["where"] = _WAY.get((b.pyval("__import__('moy_elf').load()", timeout=20) or
                                     [None] * 7)[5], "?")
            for _ in range(runs):
                rec["said"] = self.log()[-3:]
                s0 = b.pyval(_READ, timeout=20)
                t = time.monotonic()
                # a line of STATS frames more, for the one that began before the window
                self.wait(t, secs + STATS / 60.0)
                s1 = b.pyval(_READ, timeout=20)
                log = self.log()
                err = b.pyval("ws.run.player.cart_error", timeout=20)
                if err:
                    raise RuntimeError(err)
                rec["runs"].append(self.window(speed(log, system), s0, s1, time.monotonic() - t))
            if shot:
                import board as bt
                px, w, h = bt.grab(b, "screen", deflate=False)
                with open(shot, "wb") as f:
                    f.write(bt.png_of(px, w, h))
        except Exception as exc:  # noqa: BLE001 -- the other systems still play
            rec["error"] = str(exc)[:300]
            rec["said"] = self.log()[-6:]
        finally:
            for button in held:
                b.pyexec("ws.input.source('perf').set_button(%r, False)" % button)
            rec["after"] = self.desk()
        return rec

    @staticmethod
    def window(got, s0, s1, took):
        out = {"emulated": got[0] if got else None, "drawn": got[1] if got else None,
               "secs": got[2] if got else None, "psram_free": s1[1][2], "psram_block": s1[1][3],
               "internal_free": s1[1][0]}
        a, z = s0[0], s1[0]
        # The game's own sound: the output's frames mixed with its stream
        # empty, of the frames written ("played" counts the game's samples, at
        # its own rate). The output's underruns say nothing of that.
        opened = a and z and a[0] and z[0]
        if opened and z[1] > a[1]:              # an output that writes: none on a board without one
            out["sound_short"] = round(100.0 * (z[0][2] - a[0][2]) / (z[1] - a[1]), 2)
            out["underruns"] = z[2] - a[2]
        else:
            out["sound_short"] = out["underruns"] = None
        return out


def run(a):
    import board as bt
    import board_session
    import push_cart
    dirs = bt.boards()
    want = games(a.games)
    recs = []
    with board_session.take(a.board):
        b = bt.attach(a.board, dirs)
        bd = Board(b, a.board, dirs[a.board])
        work = tempfile.mkdtemp(prefix="retro_speed_")
        consent = push_cart.consent_take(b)
        area = b.pyval("__import__('moy_elf').area()[0]", timeout=20)
        put = []
        folder = bd.root + "/Roms/" + TITLE
        try:
            bd.leave()
            man = manifest(bd.chip)
            systems = [s for s in man["moybyte"]["modules"]
                       if not a.systems or s in a.systems.split(",")]
            man["moybyte"]["modules"] = {s: man["moybyte"]["modules"][s] for s in systems}
            missing = cart(bd.chip, "stats", man, os.path.join(work, FOLDER))
            push_cart.push_folder(b, bd.dir, os.path.join(work, FOLDER), FOLDER)
            b.pyval("[ws.consent.opt(%r, 'files:roms', True)] and 1" % ID, timeout=20, strict=True)
            b.pyval("ws._g['_mkdirs'](%r)" % ([bd.root + "/Roms", folder],), timeout=30, strict=True)
            b.pyexec(_HELPER, strict=True)
            link = push_cart.raw_link(b, bd.cfg["serial"])
            for system in systems:
                if system in missing:
                    recs.append({"board": a.board, "system": system, "error": "no module built"})
                    continue
                g = want[system]
                dst = folder + "/" + name_of(g["rom"])
                push_cart.push_file_raw(b, g["rom"], dst, link)
                put.append(dst)
                for ways in ((True, False) if a.psram else (True,)):
                    b.pyval("__import__('moy_elf').area(%r)" % ways, timeout=20)
                    shot = a.shots and os.path.join(a.shots, "%s_%s_%s.png" % (
                        a.board, system, "area" if ways else "psram"))
                    recs.append(bd.play(system, g, a.runs, a.secs, shot))
                    print(row(recs[-1]), flush=True)
                b.pyval("ws._g['_drop'](%r)" % dst, timeout=30)
                put.remove(dst)
        finally:
            b.pyval("__import__('moy_elf').area(%r)" % bool(area), timeout=20)
            bd.leave()
            for dst in put:
                b.pyval("ws._g['_drop'](%r)" % dst, timeout=30)
            b.pyval("__import__('os').rmdir(%r)" % folder, timeout=20)
            push_cart.drop_folders(b, [FOLDER])
            push_cart.consent_give_back(b, consent)
            shutil.rmtree(work, ignore_errors=True)
            if a.out:
                with open(a.out, "w") as f:
                    json.dump(recs, f, indent=1)
            b.close()
    return 1 if any("error" in r for r in recs) else 0


def put(a):
    import board as bt
    import board_session
    import perf_pass
    import push_cart
    dirs = bt.boards()
    with board_session.take(a.board):
        b = bt.attach(a.board, dirs)
        bd = Board(b, a.board, dirs[a.board])
        work = tempfile.mkdtemp(prefix="retro_put_")
        try:
            bd.leave()
            with open(os.path.join(retro_bench.CART, "manifest.json")) as f:
                man = json.load(f)
            local = os.path.join(work, retro_bench.FOLDER)
            missing = cart(bd.chip, "signed", man, local)
            if missing:
                raise SystemExit("not built: %s" % ", ".join(missing))
            fresh = push_cart.push_folder(b, bd.dir, local, retro_bench.FOLDER)
            b.pyval(perf_pass.RETRO_OPT % retro_bench.FOLDER, timeout=10)
            print("%s: Retro %s, API %d" % (a.board, "put" if fresh else "replaced",
                                            man["moybyte"]["api"]))
        finally:
            shutil.rmtree(work, ignore_errors=True)
            b.close()
    return 0


# -- the table -------------------------------------------------------------------

HEAD = ("board", "system", "game", "code runs from", "emulated/s", "drawn/s", "sound missing",
        "underruns", "PSRAM free in play", "largest block")


def _both(runs, key, fmt="%s"):
    """The runs' figures beside each other, one where they agree, a dash for
    one the board has not."""
    got = ["-" if r.get(key) is None else fmt % r[key] for r in runs]
    return got[0] if len(set(got)) == 1 else " / ".join(got)


def cells(rec):
    if "error" in rec:
        return [rec["board"], rec["system"], rec.get("game", ""), "failed: " + rec["error"]] + [""] * 6
    runs = rec["runs"]
    mb = [dict(r, psram_free=r["psram_free"] / 1048576.0, psram_block=r["psram_block"] / 1048576.0)
          for r in runs]
    return [rec["board"], rec["system"], rec["game"], rec["where"], _both(runs, "emulated"),
            _both(runs, "drawn"), _both(runs, "sound_short", "%s %%"), _both(runs, "underruns"),
            _both(mb, "psram_free", "%.1f MB"), _both(mb, "psram_block", "%.1f MB")]


def row(rec):
    return "| " + " | ".join(str(c) for c in cells(rec)) + " |"


def change(recs):
    """A line a system that ran both ways on a board: what flash costs it in
    the pictures drawn, the runs' median against the median."""
    out = []
    for r in recs:
        if r.get("where") != "flash" or "error" in r:
            continue
        for p in recs:
            if (p.get("where", "").startswith("PSRAM") and "error" not in p
                    and (p["board"], p["system"], p["game"]) == (r["board"], r["system"], r["game"])):
                f, m = (statistics.median(x[k] or 0 for x in q["runs"])
                        for q, k in ((r, "drawn"), (p, "drawn")))
                if m:
                    out.append("- %s %s: %.1f drawn/s from flash, %.1f from PSRAM (%+.1f %%)" % (
                        r["board"], r["system"], f, m, 100.0 * (f - m) / m))
    return out


def table(paths):
    recs = []
    for p in paths:
        with open(p) as f:
            recs += json.load(f)
    lines = ["| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)] + [row(r) for r in recs]
    both = change(recs)
    return "\n".join(lines + ([""] + both if both else []))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    systems = [e["system"] for e in retro_bench.BENCH]
    p = sub.add_parser("build")
    p.add_argument("--systems", default=",".join(systems))
    p = sub.add_parser("run")
    p.add_argument("board")
    p.add_argument("--games")
    p.add_argument("--systems")
    p.add_argument("--runs", type=int, default=RUNS)
    p.add_argument("--secs", type=float, default=SECS)
    p.add_argument("--psram", action="store_true")
    p.add_argument("--shots", help="a folder for a picture of each game as its run ends")
    p.add_argument("--out")
    p = sub.add_parser("table")
    p.add_argument("files", nargs="+")
    p = sub.add_parser("put")
    p.add_argument("board")
    a = ap.parse_args(argv)
    if a.verb == "build":
        return build(a.systems.split(","))
    if a.verb == "table":
        print(table(a.files))
        return 0
    return {"run": run, "put": put}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
