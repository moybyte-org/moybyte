"""The seed games of the 2D event world that were classic carts (docs/moy_cart_api.md,
"The event world"): each keeps the rules it had, against its classic main.py
(world2d_ports.CLASSICS), and Star Catcher's twin in Lua is the same game."""

import json
from pathlib import Path

import pytest

import world2d_ports
from blocks_helpers import stepper
from runtime import host_app
from ws_helpers import open_cart, things

# The games' numbers from one stream both of a pair read, a shake (up to 10) from none.
DICE = {
    "main.py": '''
_dice = [%d]
def rnd(n=1):
    if 0.6 != n <= 10:
        return n / 2
    _dice[0] = (_dice[0] * 1103 + 12345) & 0xFFFFFF
    return (_dice[0] >> 6) %% 1000 / 1000 * n
''',
    "main.lua": '''
local _dice = %d
function rnd(n)
  if n ~= 0.6 and n <= 10 then return n / 2 end
  _dice = (_dice * 1103 + 12345) & 0xFFFFFF
  return (_dice >> 6) %% 1000 / 1000 * n
end
''',
}


def started(tmp_path, folder, seed, fps=60, **config):
    """The cart `folder(carts)` run on a console of its own, its dice loaded
    and `config` its own: the console and what steps it a tick."""
    carts = tmp_path / "carts"
    carts.mkdir(parents=True)
    out = Path(folder(carts))
    main = next(out / m for m in DICE if (out / m).exists())
    man = json.loads((out / "manifest.json").read_text())
    man["moybyte"]["config"].update(config)
    (out / "manifest.json").write_text(json.dumps(man))
    main.write_text(DICE[main.name] % seed + main.read_text())
    ws = host_app.build_workstation(str(carts))
    cart = next(c for c in ws.carts.all if c.get("path") == str(out))
    ws.consent.made(man["id"])
    open_cart(ws, cart["title"])
    assert ws.cart_error is None, ws.cart_error
    return ws, stepper(ws, fps)


def seeded(name):
    """Seed game `name` as `started` takes it."""
    def folder(carts):
        host_app.moy_carts.ensure_dirs(str(carts))
        host_app.build_workstation(str(carts))
        return carts / ("moybyte.%s.moy" % name)
    return folder


def _star_catcher(ws, frame, ticks):
    """What happens in the game, in order: every catch, miss, game over and
    new game while a player goes to the lowest star two thirds of the time."""
    world = "stage" in ws.ns
    said, was = [], None
    held = ()
    for i in range(ticks):
        frame(1, held)
        if world:
            st = ws.ns["stage"]
            now = (st.score, st.combo, max(st.lives, 0), st.best, st.over > 0)
            x, stars = st.basket.x, [(s.y, s.x) for s in things(ws, "star")]
        else:
            now = tuple(ws.ns[k] for k in ("score", "combo", "lives", "best")) + (ws.ns["game_over"] > 0,)
            x, stars = ws.ns["basket_x"], [(s.y, s.x) for s in ws.ns["stars"]]
        if now != was:
            said.append(now)
            was = now
        gap = max(stars)[1] - (x + 22)
        held = () if len(said) % 6 > 3 or abs(gap) < 6 else ("right",) if gap > 0 else ("left",)
    return said


@pytest.mark.parametrize("seed", (3, 77, 4001))
def test_star_catcher_keeps_its_rules(tmp_path, seed):
    """One fast star, so no two fall in one tick's order."""
    one = dict(star_count=1, fall_speed=200)
    was = _star_catcher(*started(tmp_path / "was", lambda d: world2d_ports.classic("star_catcher", d), seed, **one), 7200)
    now = _star_catcher(*started(tmp_path / "now", seeded("star_catcher"), seed, **one), 7200)
    n = min(len(was), len(now))
    assert n > 60 and was[:n] == now[:n] and abs(len(was) - len(now)) < 2


def test_star_catcher_in_lua_is_the_python_one(tmp_path):
    """Call for call, so picture for picture, to the end of a game over: its
    1.2 seconds run down in Lua's short floats a tick apart."""
    seen = []
    for tag, folder in (("py", seeded("star_catcher")), ("lua", world2d_ports.lua_twin)):
        ws, frame = started(tmp_path / tag, folder, 5)
        cv = ws.run.canvas
        shots = []
        for i in range(480):
            frame(1, (("left", "right", None)[i // 40 % 3],))
            shots.append(bytes(cv._buf[:cv.w * 2 * 180]))       # above the console's toast
        seen.append(shots)
        if tag == "py":
            assert ws.ns["stage"].best > 0 and ws.ns["stage"].over > 0
    apart = [i for i, (a, b) in enumerate(zip(*seen)) if a != b]
    assert not apart, (len(apart), apart[:10])


def test_harpoon_pop_keeps_its_rules_tick_by_tick(tmp_path):
    """Both carts play themselves, the world's put where the classic one is
    before every tick: the hunter then steps alike, the bubbles are where
    they were but for the tick a new half is late, and what a harpoon pops and who a bubble hits
    is the same but for a tick at the edge of a touch."""
    old, step_old = started(tmp_path / "was", lambda d: world2d_ports.classic("harpoon_pop", d), 3, autoplay=1)
    new, step_new = started(tmp_path / "now", seeded("harpoon_pop"), 3, autoplay=1)
    was, ns = old.ns, new.ns
    st, world, radii = ns["stage"], ns["world"], ns["RADII"]
    step_old(3)
    step_new(3)
    ticks = apart = hits = pops = 0
    while ticks < 4000:
        a, b = was["hunters"][0], st.hunters[0]
        if was["mode"] != "play" or a.down > 0:
            step_old(1)
            continue
        if st.mode != "play" or b.down:         # out of step with the classic: in play again
            ns["_init"]()
            step_new(1)
            continue
        for actor in list(world.each("bubble")) + list(world.each("harpoon")):
            ns["remove_actor"](actor)
        for bub in was["bubbles"]:
            ns["blow"](bub.size, bub.x, bub.y, bub.vx).vy = bub.vy
        b.x, b.safe, b.lives, b.harpoon = a.x, a.safe, a.lives, None
        if a.shooting:
            b.harpoon = ns["spawn"]("harpoon", a.harpoon_x, a.harpoon_y)
            b.harpoon.vy = -300
        n, lives, safe = len(was["bubbles"]), a.lives, a.safe
        step_old(1)
        step_new(1)
        ticks += 1
        mine = sorted((x.size_no, x.x + radii[x.size_no], x.y + radii[x.size_no]) for x in things(new, "bubble"))
        its = sorted((x.size, x.x, x.y) for x in was["bubbles"])
        if a.lives < lives:
            hits += 1
            assert ns["hit"](b), "the bubble that hit the one hunter is not on the other"
        elif safe <= 0:
            assert not ns["hit"](b)
        assert a.lives < lives or abs(a.x - b.x) < 0.1 or a.shooting != ns["shooting"](b), (a.x, b.x)
        if len(mine) != len(its) or not all(
                any(p[0] == q[0] and abs(p[1] - q[1]) < 2.5 and abs(p[2] - q[2]) < 7 for p in mine) for q in its):
            apart += 1                          # a pop one tick on, or at a bubble's very edge
        else:
            pops += len(its) != n
    assert hits > 3 and pops > 60 and apart < ticks // 40, (apart, hits, pops)
