#!/usr/bin/env python3
"""The board pass's PICO-8 bench: demanding BBS carts, played by a script.

    python3 tools/p8_bench.py                list the bench and which carts
                                             this machine's corpus holds
    python3 tools/p8_bench.py --build DIR    import each present cart, with
                                             its driver, into DIR

THE CARTS ARE NOT OURS (.claude/rules/testing.md, owner 2026-09-01). A PICO-8
cart is other people's work and the BBS asks that no script fetch from it, so
nothing here downloads one and no cart file enters this repository or an
image. The bench reads the carts a person downloaded by hand into moy-spec's
corpus folder (`$MOY_P8_CORPUS`, else ~/.cache/moy/p8: moy-spec's
conformance/p8_corpus.py), imports each with the vendored importer
(tools/import_p8.py) into a scratch folder, and the pass pushes it, measures
it and removes it. A cart the folder lacks is ABSENT: its metrics are not
measured (None), and nothing fails. Only the carts' ids and their numbers
reach the repository, through the perf records and the ledger.

THE SCENARIO. Each cart is driven into play by a fixed input timeline counted
in LOGIC TICKS, not seconds, so it does the same thing on a fast board and a
slow one: the driver (`driver_lua`) is a source file the scratch cart loads
between the p8 shim and the cart's own code, which binds `btn` and `btnp` as
it loads. It wraps them (a scripted button reads held over its span of ticks
and pressed on its first), counts the shim's `_update` calls into the global
`p8bench_tick`, runs the scenario's `steps` on their ticks, and pins the two
things a cart reads from the board's pace. `rnd` is seeded from SEED and the
tick before each tick's update and each draw, so the draws an uncapped board
makes between two ticks (a number its pace decides) take nothing from the
logic's sequence. `time()` and `t()` read the ticks at the cart's own rate,
as PICO-8's frame clock does, never the wall clock. The logic a scenario
reaches is then the same run to run and board to board. A step is one Lua
statement against the cart's own globals, where a timeline of buttons alone
would not hold a scene: the cart's AI driving the player's car, a survivor
game's player unhurt, its wave clock moved on, and what the cart's own `_draw`
decides of its logic taken out of the pace's hands. The pass reads `p8bench_tick`
to start measuring once the scene is reached (perf_pass's `_p8_play`), and the
scenario holds past anything a measurement can take.

THE PICTURE. A cart that draws wrong is timed like one that draws right, so
the pass looks at each too, once it is measured (perf_pass's `_p8_look`): the
colours the board's canvas holds against those this checkout's own engine
draws of the same build at its `play` tick (`picture`), as the share of pixels
the two have in common by colour (`alike`). Colours and not places: two
machines reach a tick with their cars elsewhere on the track, and the track is
the same brown on both. Nothing of a cart is kept.

BENCH is the one table: the cart, its scenario and why it is on the bench.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# The seed every scenario's `rnd` starts from.
SEED = 1

# A span held for the rest of the run.
FOREVER = 1 << 30

# p8's button numbers (the shim's BTN table).
BUTTONS = {"left": 0, "right": 1, "up": 2, "down": 3, "o": 4, "x": 5}

# The slowest rate a p8 cart declares, ticks a second: what the pass allows a
# scenario to reach its `play` tick in.
RATE = 30

# The least share of its pixels a board's picture has in common with this
# checkout's. The bench's own scenes keep 0.8 of theirs minutes apart, and one
# on another sheet or with no map had 0.15.
ALIKE = 0.6

# The driver's tick count and the run's error, read on the board between two
# frames.
TICK_READ = ("(lambda p: (p.lua.get_global('p8bench_tick') if p.lua else None, "
             "p.cart_error))(ws.run.player)")

# lid: the cart's BBS id, its file `<lid>.p8.png` in the corpus (`source`).
# hold: [(button, from, ticks, every)]: the button held `ticks` ticks from
#   tick `from` and pressed on the first, again each `every` ticks (0: once);
#   o is p8's O (z, the console's A), x its X (the console's B).
# steps: [(tick, Lua)]: a statement run before that tick's update, against the
#   cart's own globals (its autopilot, its god mode, its wave clock).
# play: the tick the measured scene has begun by.
# scene: counted up from 2 when a cart's scenario changes what is measured
#   (`label`).
# why: what the cart loads that the roster does not, and its scene.
BENCH = (
    {"lid": "mossmoss-17",
     "hold": [("right", 60, 90, 180), ("left", 150, 90, 180), ("o", 75, 2, 30)],
     "play": 120,
     "why": "logic: every room's actors and coroutines updated each tick in "
            "the cart's own Lua; the first room walked and jumped, its moss "
            "growing"},
    {"lid": "picooffroad-5",
     "hold": [(b, t, 2, 0) for b, t in (
         ("down", 20), ("down", 26), ("down", 32), ("o", 40), ("o", 50),
         ("down", 60), ("down", 66), ("down", 72), ("o", 80))],
     "steps": [(100, "car_player = car_ai")],
     "play": 240,
     "why": "drawing: a 3D race of filled polygons, fillp and palette "
            "shadows; Single Race, 4 laps, 3 opponents, the player's car "
            "driven by the cart's own AI"},
    {"lid": "dank_tomb-0",
     "hold": [("left", 60, 40, 80), ("right", 100, 40, 80)],
     "play": 120,
     "why": "lighting: a per-pixel light loop over level data read as raw "
            "memory; the first room paced, its floor lit"},
    {"lid": "bunnysurvivor-9",
     "hold": [("down", 30, 6, 0), ("x", 40, 110, 0),
              ("right", 300, 60, 240), ("down", 360, 60, 240),
              ("left", 420, 60, 240), ("up", 480, 60, 240)],
     # its _draw ends the start screen and ages the gems and items, so each
     # would end on a tick the board's pace picks: a step does the first (the
     # map at the size its 26 draws give it), the last stops the rest
     "steps": [(1, "damage_player = function() end level_up = function() end "
                   "draw_manual = function() end"),
               (200, "start = false map_size = 268 setup_enemy_waves() "
                     "timer = 300"),
               (420, "wave_update = function() end"),
               (510, "while #bugs > 64 do remove_enemy(bugs[#bugs]) end "
                     "deal_damage = function() end "
                     "for e in all(bugs) do e.life_time = 1000000 end "
                     "for g in all(gems) do g.time = 1000000 end "
                     "for i in all(items) do i.time = 1000000 end")],
     "play": 520,
     "scene": 2,
     "why": "Lua: a 60 fps survivor wave, its actors' update the frame; the "
            "start skull shot, the wave clock moved to the first big bat "
            "wave's and its spawning stopped once that crowd is out, "
            "64 of it held alive, the player unhurt and circling; its "
            "level-up off, whose upgrade menu pauses the game and made the "
            "scene unsteady"},
    {"lid": "crimson_night-5",
     "hold": [("x", 30, 2, 30)],
     "steps": [(150, "player_health = 100000 enemy_spawn_delay = 2")],
     "play": 300,
     "why": "drawing and trigonometry: its fifty-enemy cap filled around the "
            "player, who stands unhurt and fires"},
)


def corpus_dir():
    """moy-spec's corpus folder (conformance/p8_corpus.py's default_dir)."""
    return (os.environ.get("MOY_P8_CORPUS")
            or os.path.join(os.path.expanduser("~"), ".cache", "moy", "p8"))


def source(lid, corpus=None):
    """The cart file of `lid` in the corpus (`<lid>.p8.png`, or a `.p8`),
    or None where it is absent."""
    for ext in (".p8.png", ".p8"):
        p = os.path.join(corpus or corpus_dir(), lid + ext)
        if os.path.isfile(p):
            return p
    return None


def title(lid):
    """The scratch cart's title: what `run` matches it by on the board."""
    return "P8 Bench %s" % lid


def folder(lid):
    """The scratch cart's store folder."""
    return "p8bench_%s.moy" % "".join(c if c.isalnum() else "_" for c in lid)


def label(lid):
    """The perf metrics' prefix: `p8 <lid> fps`, `p8 <lid> frame`, and
    `p8 <lid> scene N fps` for a cart whose scenario was changed: another
    scene is another metric, with a history of its own."""
    scene = next((e["scene"] for e in BENCH if e["lid"] == lid and "scene" in e), None)
    return "p8 %s" % lid + (" scene %d" % scene if scene else "")


def driver_lua(hold, steps=(), seed=SEED):
    """The scenario's driver (THE SCENARIO), as Lua source."""
    spans = ", ".join("%d, %d, %d, %d" % (BUTTONS[b], a, n, e)
                      for b, a, n, e in hold)
    at = "".join("    if tick == %d then %s end\n" % (n, lua) for n, lua in steps)
    return """-- the board pass's bench driver (moybyte tools/p8_bench.py)
do
  local HOLD = {%s}
  local tick = 0
  local B, BP, U = btn, btnp, _update
  local function on(i, edge)
    for k = 1, #HOLD, 4 do
      local d = tick - HOLD[k + 1]
      if HOLD[k] == i and d >= 0 then
        local e = HOLD[k + 3]
        if e > 0 then d = d %% e elseif d >= HOLD[k + 2] then d = -1 end
        if d >= 0 and d < HOLD[k + 2] and (not edge or d == 0) then
          return true
        end
      end
    end
    return false
  end
  local function mask(m, edge)
    for i = 0, 5 do
      if on(i, edge) then m = m | (1 << i) end
    end
    return m
  end
  btn = function(i, p)
    if i == nil then return mask(B(), false) end
    return on(i, false) or B(i, p)
  end
  btnp = function(i, p)
    if i == nil then return mask(BP(), true) end
    return on(i, true) or BP(i, p)
  end
  local SR, D = srand, _draw
  local function rate()
    return rawget(_G, "p8_update60") and 60 or 30
  end
  t = function() return tick / rate() end
  time = t
  _update = function(dt)
    tick = tick + 1
    p8bench_tick = tick
    SR(%d + 2 * tick)
%s    return U(dt)
  end
  _draw = function()
    SR(%d + 2 * tick + 1)
    return D()
  end
  SR(%d)
end
""" % (spans, seed, at, seed, seed)


def build(entry, out, corpus=None):
    """`entry`'s cart imported into the folder `out` with its driver, titled
    `title(lid)`. Returns `out`, or None where the corpus lacks the cart."""
    import import_p8
    import io
    import contextlib
    src = source(entry["lid"], corpus)
    if src is None:
        return None
    if os.path.isdir(out):
        shutil.rmtree(out)
    with contextlib.redirect_stdout(io.StringIO()):
        import_p8.import_p8(src, out)
    path = os.path.join(out, "manifest.json")
    with open(path, encoding="utf-8") as f:
        man = json.load(f)
    shim = man["sources"].index("p8.lua")
    man["sources"].insert(shim + 1, "p8bench.lua")
    man["title"] = title(entry["lid"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(man, f, indent=2)
    with open(os.path.join(out, "p8bench.lua"), "w", encoding="utf-8") as f:
        f.write(driver_lua(entry["hold"], entry.get("steps", ())))
    return out


def alike(a, b):
    """The share of the pixels of `a` and `b` (two lists of RGB565 words) that
    pair up by colour, 0.0 to 1.0."""
    from collections import Counter
    mine, other = Counter(a), Counter(b)
    return sum(min(n, other[c]) for c, n in mine.items()) / max(len(a), len(b), 1)


def picture(folder, tick):
    """The RGB565 words of the canvas of the built cart in `folder` at logic
    tick `tick`, on this checkout's engine in a process of its own; None where
    it has none (no C compiler). RuntimeError with what stopped the cart."""
    with tempfile.TemporaryDirectory(prefix="moy_p8_picture_") as work:
        out = os.path.join(work, "frame")
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--picture",
                            folder, str(tick), out], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError("no picture of %s here: %s"
                               % (os.path.basename(folder), (r.stdout + r.stderr)[-400:].strip()))
        if not os.path.isfile(out):
            return None
        with open(out, "rb") as f:
            raw = f.read()
    return [raw[i] << 8 | raw[i + 1] for i in range(0, len(raw), 2)]


def _picture(folder, tick, out):
    """`picture`'s process: the cart on the host's Player, a tick a frame."""
    sys.path.insert(0, os.path.dirname(HERE))
    from runtime import host_app, lua_binding, moy_catalogue
    if not lua_binding.HostLuaRun.available():
        return 0
    with tempfile.TemporaryDirectory(prefix="moy_p8_console_") as work:
        ws = host_app.build_workstation(os.path.join(work, "carts"))
        there = os.path.join(ws.carts_root, os.path.basename(os.path.normpath(folder)))
        shutil.copytree(folder, there)
        drv = host_app.ConsoleDriver(ws)
        ws.open(moy_catalogue.load(moy_catalogue.handle(there)))
        player = ws.run.player
        for _ in range(4 * tick + 60):
            if player.cart_error or player.lua is None:
                break
            if (player.lua.get_global("p8bench_tick") or 0) >= tick:
                cv = ws.run.canvas
                with open(out, "wb") as f:
                    f.write(bytes(cv._buf)[:cv.w * cv.h * 2])
                return 0
            drv.frame(1.0 / RATE)
        print("stopped short of tick %d: %s" % (tick, player.cart_error))
        return 1


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", metavar="DIR",
                    help="import each present cart, with its driver, into DIR")
    ap.add_argument("--picture", nargs=3, metavar=("CART", "TICK", "OUT"),
                    help="a built cart's canvas at a tick, big-endian RGB565, into OUT")
    a = ap.parse_args(argv)
    if a.picture:
        return _picture(a.picture[0], int(a.picture[1]), a.picture[2])
    corpus = corpus_dir()
    for e in BENCH:
        where = source(e["lid"], corpus)
        line = "%-18s %-8s %s" % (e["lid"], "present" if where else "ABSENT",
                                  e["why"])
        if a.build and where:
            line += "  -> " + build(e, os.path.join(a.build, folder(e["lid"])),
                                    corpus)
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
