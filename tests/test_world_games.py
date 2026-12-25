"""The seed games of the 2D event world (docs/moy_cart_api.md, "The event
world"): Star Catcher's twin in Lua is the same game, and Harpoon Pop plays
through its games."""

import json
from pathlib import Path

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


def test_harpoon_pop_plays_itself_from_game_to_game(tmp_path):
    """Its autopilot pops bubbles, is hit and starts over, and no actor is left
    behind."""
    ws, frame = started(tmp_path, seeded("harpoon_pop"), 3, autoplay=1)
    st = ws.ns["stage"]
    best = lives = 0
    was = None
    for _ in range(9000):
        frame(1)
        if st.mode == "play":
            now = st.hunters[0].lives
            lives += was is not None and now < was
            was = now
            best = max(best, st.score)
    assert ws.cart_error is None and lives > 3 and best > 0, (lives, best)
    assert len(things(ws, "bubble")) < 20
