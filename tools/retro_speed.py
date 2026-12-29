#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   speed        a system's figures out of the module's log lines
#   games        the games to play, from a file and retro_bench's own
#   build        both chips' modules, built and signed
#   cart         the cart a run pushes, from the modules built
#   Clock        the game's own seconds, read from the log
#   Board        one board: push, open, press, time, put back
#   run          the command that times every system on a board
#   put          the command that puts the shipped modules into Retro
#   table        the command that prints runs beside each other
"""How fast each of Retro's systems plays on a board: its games, timed.

    python3 tools/retro_speed.py build [--systems gbc,nes]
    python3 tools/retro_speed.py run BOARD [--games FILE] [--psram] [--keep] [--out FILE]
    python3 tools/retro_speed.py table FILE...
    python3 tools/retro_speed.py put BOARD

`build` makes Retro's modules (experiments/retro_go/build.py) for both chips
and signs them, as a published cart's are, so a board runs them from its code
area: into build/signed/ the ones that ship, and into build/stats/ the same
ones whose log line of frames run and drawn comes every STATS frames and not
every 3600 (`--stats`, one constant).

`run` pushes the second kind as a cart of its own (FOLDER) beside the board's
Retro, which it leaves alone with its saves, and for each system the board's
chip runs opens each game with no save, presses it past its title, and lets it
play RUNS times SECS seconds with nothing asked of the board meanwhile. A
figure is a sum over the module's own lines that began and ended inside the
window. The cart, its saves and the games it put there go after. `--psram`
plays each game once more with the code area off (`moy_elf.area(False)`), so
the module runs from its copy in PSRAM. A play fails, whatever its figures,
where the module holds more memory than the manifest states for it (`heap`,
which the console's fit goes by) or says it left the game to its core's
interpreter.

A system's game is retro_bench.BENCH's homebrew, after those `--games` names:
a JSON object {system: [game, ...]}, a game {"rom": path, "kind": what it is,
in words, "press": [[second, button], ...], "hold": [button, ...], "from": the
second play has begun by, "psram": true for the PSRAM too, "apart": true to be
opened anew for each window, one that is lost before two}. A second is one of
the game's own, 60 frames as the module's lines count them, so the presses
fall on the same pictures on a board that plays it slowly. A figure names the
game by `kind` alone, so a file of one's own games is kept out of the
repository and its names out of the table. One the board has in its `Roms`
under its own name and size is played from there; `--keep` puts the others
there for good.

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
SLOWEST = 0.1                           # of a game's own speed: one below it has stopped
START_S = 25.0                          # ...which no game's loading reaches: a disc's is silent
OPEN_S = 60.0                           # a disc's start from a card is slow

# What a module takes past its `heap` where the console says it has that much
# more (cfg("room_kib")), KB: the PlayStation's larger code cache, and its
# pictures at a game's own size.
BEYOND = {"ps1": 3008}
# How long a press is held, ms, by the board's own timer: one that a game's
# frame looked at (an S3 draws one in 57 ms), and no longer than the shortest
# menu takes for a step (uCity repeats a direction held 10 frames).
PRESS_MS = 60

# The presses that take each homebrew into play, by the game's own seconds:
# uCity's down to Scenario, that and its first map, and no more, since one in
# the city opens a box over it. A disaster, which comes by chance, does too:
# the city stands still under it, and that window draws as a menu does.
PRESS = {
    "gbc": [[6, "run"], [9, "down"], [10, "down"], [12, "a"], [15, "a"]],
    "nes": [[4, "run"], [7, "run"], [10, "a"], [12, "a"], [14, "a"], [16, "a"]],
    "sms": [[4, "b"], [7, "b"], [10, "b"]],
    "gba": [[5, "run"], [8, "down"], [9, "down"], [11, "a"], [14, "a"]],
    "gen": [[5, "run"], [8, "run"]],
}
APART = ("nes",)                        # its cities fall in a minute with nobody at the pad

_LINE = re.compile(r"\b(%s): (\d+) frames, (\d+) drawn in (\d+) ms" % "|".join(
    e["system"] for e in retro_bench.BENCH))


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
    """{system: [{rom, kind, press, hold, from, psram, apart}, ...]}: `path`'s
    games, then the bench's homebrew."""
    plain = {"press": [], "hold": [], "from": 0, "psram": False, "apart": False}
    out = {e["system"]: [] for e in retro_bench.BENCH}
    if path:
        with open(path) as f:
            for system, own in json.load(f).items():
                if system not in out:
                    raise SystemExit("%s: no system %r" % (path, system))
                for g in own:
                    if not g.get("kind"):
                        raise SystemExit("%s: %s has no `kind` to name it by" % (path, system))
                    out[system].append(dict(plain, **dict(
                        g, rom=os.path.expanduser(g["rom"]), own=True)))
    roms = os.path.join(retro_bench.trees() or retro_bench.RETRO, "roms")
    for e in retro_bench.BENCH:
        out[e["system"]].append(dict(
            plain, rom=os.path.join(roms, e["rom"]), kind="homebrew: " + e["rom"],
            press=PRESS.get(e["system"], []), apart=e["system"] in APART, own=False))
    return out


def name_of(rom, stem="speed"):
    """The game's name on the board, which says nothing of the file's own
    where `stem` is not given. A `.md` is a note's extension too, a `.gen` a
    Mega Drive's alone."""
    ext = os.path.splitext(rom)[1].lower()
    return stem + (".gen" if ext == ".md" else ext)


def kept_name(rom):
    return name_of(rom, os.path.splitext(os.path.basename(rom))[0])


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
        raise SystemExit("no signing key: name one in $MOYBYTE_OTA_SIGNING_KEY; a board runs a "
                         "module from its code area only when it is signed with the key its "
                         "image trusts")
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
    env = dict(os.environ, MOYBYTE_RETRO_TREES=retro_bench.trees() or retro_bench.RETRO)
    subprocess.check_call([sys.executable, script, "library", "--chip", "wasm"], env=env)
    for kind, more in (("stats", ["--stats", str(STATS)]), ("signed", [])):     # the ones that ship last
        os.makedirs(os.path.join(OUT, kind), exist_ok=True)
        for chip in CHIPS:
            names = [s for s in systems if chip in man[s]["native"]]
            subprocess.check_call([sys.executable, script, "library", *names, "--chip", chip, *more],
                                  env=env)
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
_LOG = "ws._g['_speed_log'](%d)"
# What a run is read by: the sound's (queued, played, starved, ...), the
# output's frames written and underruns, None where the image has no audio, and the heap's
# (internal free, largest, PSRAM free, largest).
_HELPER = """
def _speed_press(name, ms):
    # The release comes from here: one sent over the line comes as late as the
    # line is slow, and a menu steps again for it.
    from machine import Timer
    pad = ws.input.source('perf')
    pad.set_button(name, True)
    Timer(3, mode=Timer.ONE_SHOT, period=ms, callback=lambda t: pad.set_button(name, False))
def _speed_read():
    try:
        import moy_audio as a
        snd = (a.snd_counts(),) + a.stats()[1:3]
    except (ImportError, AttributeError):
        snd = None
    return [snd, __import__('moy_elf').mem()]
def _speed_held(ws):
    # The bytes the ledger's process rows hold, with the kernel's where those
    # carry a module's mappings (an S3, whose modules have no pages); those the
    # run on screen is stated to take, elf_run's footprint with the part of the
    # opened file this start was given; its module's file's, counted in them;
    # what its load took and which way (moy_elf.load); and the KB it was told
    # there are beyond.
    import moy_mem, os
    held, rt, cart = moy_mem.held(moy_mem.PROCS), ws.runtimes['elf'], dict(ws.cart or {})
    if not rt.pages(): held += moy_mem.held(moy_mem.KERNEL)
    heap = cart.get('heap')
    if not heap: return held, None, 0, 0, 0, 0
    room = cart.get('room_kib', 0)              # footprint puts today's in its place
    rom = min(heap[2], os.stat(cart['opened'])[6], cart.get('opened_kib', 1 << 20) * 1024)
    cart['heap'] = (heap[0], heap[1], 0, 0)
    load = rt.engine.load()
    return held, rt.footprint(cart)[0] + rom, os.stat(rt.module(cart))[6], load[6], load[5], room
def _speed_log(seen):
    # The log from entry `seen` on, and the entry after its last, in printable
    # ASCII: the modules' lines of frames and of an interpreter, and the last
    # few of any, which say why a game stopped. No further than it reached at
    # the call.
    from moy_log import next, read
    ours, last, end = [], [], next()
    while seen < end:
        try: got = read(seen, 1)
        except UnicodeError:            # a game's own bytes, as its header's title
            seen += 1
            continue
        if not got: break
        seen = got[-1][0] + 1
        for e in got:
            t = ''.join(c if ' ' <= c <= '~' else ' ' for c in e[-1][-160:])
            if ' drawn in ' in t or 'interpret' in t: ours.append(t)
            else: last = last[-5:] + [t]
    return seen, ours, last
def _speed_find(top, name, size):
    import os
    def go(d, deep):
        try: here = [d + '/' + n for n in os.listdir(d)]
        except OSError: return None
        if d + '/' + name in here and os.stat(d + '/' + name)[6] == size:
            return d + '/' + name
        for p in here:
            got = go(p, deep - 1) if deep and os.stat(p)[0] & 0x4000 else None
            if got: return got
    return _gated(lambda: go(top, 2))
def _speed_fresh(d):
    import os
    def go():
        try: names = os.listdir(d)
        except OSError: return 0
        for n in names: os.remove(d + '/' + n)
        return len(names)
    return _gated(go)
"""
_READ = "ws._g['_speed_read']()"
_HELD = "ws._g['_speed_held'](ws)"
_WAY = {0: "PSRAM (relocated)", 1: "PSRAM (in place)", 2: "flash"}


class Clock:
    """How many of its own seconds a game has played: the frames its lines
    counted, and since the last of them the clock's, at that line's rate, up
    to one line more."""

    def __init__(self, system):
        self.system, self.secs, self.rate, self.at = system, 0.0, 1.0, time.monotonic()

    def hear(self, log):
        for frames, _drawn, ms in lines_of(log, self.system):
            self.secs += frames / 60.0
            self.rate = min(1.0, frames * 1000.0 / 60.0 / max(ms, 1))
            self.at = time.monotonic()

    def now(self):
        return self.secs + min(STATS / 60.0, (time.monotonic() - self.at) * self.rate)


class Board:
    def __init__(self, b, name, board_dir):
        from tools import board_config
        self.b, self.name, self.dir = b, name, board_dir
        self.cfg = board_config.load(board_dir)
        self.chip = self.cfg["board"]["chip"]
        self.seen, self.said, self.fell = 0, [], []
        self.root = str(b.pyval("__import__('moy_store_base').files_root(str(ws.carts_root))",
                                timeout=20, strict=True)).rstrip("/")
        self.saves = b.pyval("__import__('cart_files').folder_of(str(ws.carts_root) + %r)" % (
            "/" + FOLDER), timeout=20, strict=True)

    def log(self):
        """The modules' lines of frames since the last call; one of an
        interpreter is kept in `fell`."""
        self.seen, lines, last = self.b.pyval(_LOG % self.seen, timeout=30, strict=True)
        self.fell += [t for t in lines if "interpret" in t]
        self.said = last or self.said
        return lines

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

    def wait_game(self, clock, at):
        """Until the game has played `at` of its own seconds."""
        t0 = time.monotonic()
        while clock.now() < at:
            if time.monotonic() - t0 > OPEN_S + at / SLOWEST:
                raise RuntimeError("it played %d s of its own in %d s" % (
                    clock.now(), time.monotonic() - t0))
            self.b.drain(min(0.5, max(0.05, at - clock.now())))
            clock.hear(self.log())

    def picture(self, path):
        """A picture of the game, or a line saying why there is none: the
        figures are taken by now, and stand without it."""
        import board as bt
        try:
            # an S3 paints its game on the glass past the screen's buffer, and
            # leaves its last picture in the game's canvas as it is left
            px, w, h = bt.grab(self.b, "game" if self.chip == "esp32s3" else "screen", deflate=False)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            print("no picture: %s" % exc)
            return
        with open(path, "wb") as f:
            f.write(bt.png_of(px, w, h))

    def press(self, button):
        self.b.pyexec("ws._g['_speed_press'](%r, %d)" % (button, PRESS_MS), strict=True)
        self.b.drain(5 * PRESS_MS / 1000.0)

    def check(self, system, before):
        """What the play did that its figures do not show, raised: a game left
        to the interpreter, or more memory held than its start was let in on.
        `before` is what the console's processes held with no game."""
        if self.fell:
            raise RuntimeError("left to the interpreter: " + self.fell[0])
        held, stated, size, load, way, room = self.b.pyval(_HELD, timeout=20, strict=True)
        held -= before
        if stated is None:                      # a system whose manifest states nothing
            return held, None
        if self.chip == "esp32p4":              # its rows hold the module's data, and its code
            if way != 0:                        # where that is relocated and not run in place
                stated -= size
        else:                                   # an S3's hold what it maps, not its load
            held += load
            if way == 2:
                stated -= size
            else:
                held -= size                    # the file's copy, a mapping and the load's too
        if room >= BEYOND.get(system, room + 1):
            stated += BEYOND[system] * 1024
        if held > stated:
            raise RuntimeError("it holds %d KB, and %d are stated" % (held // 1024, stated // 1024))
        return held, stated

    def play(self, system, game, item, runs, secs, shot=None):
        """`runs` windows of one play, or one of each of `runs` plays where
        the game is played `apart`."""
        if not game["apart"]:
            return self.play_once(system, game, item, runs, secs, shot)
        rec = None
        for _ in range(runs):
            one = self.play_once(system, game, item, 1, secs, shot)
            one["runs"] = (rec["runs"] if rec else []) + one["runs"]
            rec = one
            if "error" in rec:
                break
        return rec

    def play_once(self, system, game, item, runs, secs, shot):
        """The game at `item` in the files opened with no save, played and
        left; one record of what it did."""
        b = self.b
        desk = self.desk()
        b.pyval("ws._g['_speed_fresh'](%r)" % self.saves, timeout=20)
        self.log()
        self.fell, before = [], b.pyval(_HELD, timeout=20, strict=True)[0]
        rec = {"board": self.name, "system": system, "game": game["kind"], "runs": [], "desk": desk}
        held = []
        try:
            if not b.pyval(_OPEN % (TITLE, item), timeout=OPEN_S):
                raise RuntimeError("the console did not open it")
            t0, clock, at = time.monotonic(), Clock(system), 0
            for at, button in sorted(game["press"]):
                self.wait_game(clock, at)
                self.press(button)
            for button in game["hold"]:
                b.pyexec("ws.input.source('perf').set_button(%r, True)" % button, strict=True)
                held.append(button)
            self.wait_game(clock, max(at + SETTLE_S, game["from"]))
            self.wait(t0, START_S)
            rec["where"] = _WAY.get((b.pyval("__import__('moy_elf').load()", timeout=20) or
                                     [None] * 7)[5], "?")
            for _ in range(runs):
                self.log()
                s0 = b.pyval(_READ, timeout=20)
                t = time.monotonic()
                # a line of STATS frames more, for the one that began before the window
                self.wait(t, secs + STATS / 60.0)
                s1 = b.pyval(_READ, timeout=20)
                log = self.log()
                err = b.pyval("ws.run.player.cart_error", timeout=20)
                if err:
                    raise RuntimeError(err)
                rec["held"], rec["stated"] = self.check(system, before)
                rec["runs"].append(self.window(speed(log, system), s0, s1, time.monotonic() - t))
            if shot and self.chip != "esp32s3":
                self.picture(shot)
        except Exception as exc:  # noqa: BLE001 -- the other systems still play
            rec["error"] = str(exc)[:300]
            rec["said"] = self.said
        finally:
            for button in held:
                b.pyexec("ws.input.source('perf').set_button(%r, False)" % button)
            rec["after"] = self.desk()
        if shot and self.chip == "esp32s3" and "error" not in rec:
            self.picture(shot)
        return rec

    def place(self, game):
        """The game's file in the board's own `Roms`, or None."""
        if not game["own"]:
            return None
        return self.b.pyval("ws._g['_speed_find'](%r, %r, %d)" % (
            self.root + "/Roms", kept_name(game["rom"]), os.path.getsize(game["rom"])), timeout=60)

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


def keep_recs(path, recs):
    if path:
        with open(path, "w") as f:
            json.dump(recs, f, indent=1)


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
            b.pyval("setattr(__import__('game_boot'), 'able', lambda: False) or [ws.consent.opt(%r, 'files:roms', True)] and 1" % ID, timeout=20, strict=True)
            b.pyval("ws._g['_mkdirs'](%r)" % ([bd.root + "/Roms", folder],), timeout=30, strict=True)
            b.pyexec(_HELPER, strict=True)
            link = push_cart.raw_link(b, bd.cfg["serial"])
            for system in systems:
                if system in missing:
                    recs.append({"board": a.board, "system": system, "error": "no module built"})
                    continue
                for n, g in enumerate(want[system]):
                    dst, ours = bd.place(g), False
                    if dst is None:
                        ours = not (a.keep and g["own"])
                        dst = (folder + "/" + name_of(g["rom"]) if ours else
                               bd.root + "/Roms/" + kept_name(g["rom"]))
                        if ours:
                            put.append(dst)
                        push_cart.push_file_raw(b, g["rom"], dst, link)
                    for ways in ((True, False) if a.psram or g["psram"] else (True,)):
                        b.pyval("__import__('moy_elf').area(%r)" % ways, timeout=20)
                        shot = a.shots and os.path.join(a.shots, "%s_%s%d_%s.png" % (
                            a.board, system, n, "area" if ways else "psram"))
                        recs.append(bd.play(system, g, dst[len(bd.root) + 1:], a.runs, a.secs, shot))
                        print(row(recs[-1]), flush=True)
                        keep_recs(a.out, recs)
                    if ours:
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
            keep_recs(a.out, recs)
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
    import board as bt
    ids = sorted(bt.boards())
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    systems = [e["system"] for e in retro_bench.BENCH]
    p = sub.add_parser("build")
    p.add_argument("--systems", default=",".join(systems))
    p = sub.add_parser("run")
    p.add_argument("board", choices=ids)
    p.add_argument("--games")
    p.add_argument("--systems")
    p.add_argument("--runs", type=int, default=RUNS)
    p.add_argument("--secs", type=float, default=SECS)
    p.add_argument("--psram", action="store_true", help="every game from PSRAM too")
    p.add_argument("--keep", action="store_true", help="leave the games of --games in Roms/")
    p.add_argument("--shots", help="a folder for a picture of each game as its run ends")
    p.add_argument("--out")
    p = sub.add_parser("table")
    p.add_argument("files", nargs="+")
    p = sub.add_parser("put")
    p.add_argument("board", choices=ids)
    a = ap.parse_args(argv)
    if a.verb == "build":
        return build(a.systems.split(","))
    if a.verb == "table":
        print(table(a.files))
        return 0
    return {"run": run, "put": put}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
