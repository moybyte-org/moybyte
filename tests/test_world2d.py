"""The 2D event world a cart opts into (`moybyte.world`): its Python run
through the Player, over native/moy_world (docs/moy_cart_api.md, "The event
world"). tests/test_world2d_core.py holds the core alone."""

import pytest

from runtime import host_app

from cart_verbs import WORLD_DROPS, WORLD_TABLE, WORLD_VERBS
from ws_helpers import build_ws_with_cart, make_drv, open_cart


STAR = '''
world.kind("basket", tile=3, tw=3, scale=2, w=44, h=20, ox=-2)
world.kind("star", tile=2, body="area", leave="event", worth=1)
log = []

def _init():
    stage.score = 0
    stage.lives = 3
    stage.basket = spawn("basket", W / 2 - 22, H - 38)
    for i in range(cfg("star_count", 5)):
        drop(spawn("star", 0, 0))

def drop(star):
    star.x = rnd(W - 8)
    star.y = -8 - rnd(H / 2)
    star.vy = cfg("fall_speed", 70) * (0.7 + rnd(0.6)) * (1 + stage.score * 0.02)

def _update(dt):
    b = stage.basket
    b.vx = 200 if btn("right") else -200 if btn("left") else 0
    b.x = min(max(0, b.x), W - 44)

@on("star", "touch", "basket")
def caught(self, basket):
    stage.score += self.worth
    drop(self)

@on("star", "leave")
def missed(self):
    stage.lives -= 1
    drop(self)
    if stage.lives == 0:
        log.append("over")
        world.reset()
        _init()

def _draw():
    cls(1)
    draw_scene()
    print(stage.score, 8, 8, 7)
'''


def world_ws(tmp_path, src, title="World", world=None, fps=30, type="game", **kw):
    """A workstation with one world cart of source `src` run, and its driver;
    `world` is the manifest's field."""
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    kept = None if world is None else {"world": world}
    host_app.moy_carts.create(title, carts, src=src, type=type, format="moy-1", fps=fps,
                              extensions=["moybyte.world"], vendor_kept=kept, **kw)
    ws = host_app.build_workstation(carts)
    open_cart(ws, title)
    return ws, make_drv(ws)


def test_the_star_catcher_of_the_design_plays(tmp_path):
    ws, drv = world_ws(tmp_path, STAR)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    ns = ws.run.player.ns
    for _ in range(600):
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    st = ns["stage"]
    assert ns["log"] or st.lives < 3
    assert ns["world"].count("star") == 5


def _names(ws):
    return set(k for k in ws.run.player.ns if k[0] != "_")


def test_only_a_world_cart_gets_the_world_s_names(tmp_path):
    ws, _drv = world_ws(tmp_path, "def _draw():\n    cls(0)\n")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    world = _names(ws)
    assert set(WORLD_VERBS) <= world and not set(WORLD_DROPS) & world and "send" not in world
    assert set(k for k in vars(ws.run.player.ns["world"])) == set(WORLD_TABLE)
    ws = build_ws_with_cart(tmp_path / "plain", "def _draw():\n    cls(0)\n", type="game")
    plain = _names(ws)
    assert not set(WORLD_VERBS) & plain and set(WORLD_DROPS) <= plain
    assert plain - set(WORLD_DROPS) == world - set(WORLD_VERBS)
    assert ws.run.player.world is None


@pytest.mark.parametrize("man, why", [
    (dict(fps="free"), 'a world cart runs at "fps": 30 or 60'),
    (dict(type="wallpaper"), 'the world is for a "type": "game" cart'),
    (dict(world={"actor": 5}), 'world: no field is named "actor"'),
    (dict(world={"actors": 5000}), 'world: "actors" is a whole number, 1 to 1024'),
    (dict(world={"view": "iso"}), 'world: "view" is "side" or "top"'),
    (dict(world={"bounds": [0, 0, 0, 9]}), 'world: "bounds" is [x, y, w, h] in pixels'),
    (dict(world=[]), '"world" is an object'),
])
def test_a_manifest_the_world_cannot_honour_is_refused_by_name(tmp_path, man, why):
    ws, _drv = world_ws(tmp_path, "def _draw():\n    cls(0)\n", **man)
    assert ws.run.player.cart_error == why
    assert ws.run.player.world is None


ROOM = '''
world.kind("hero", w=8, h=8, tile=1, hp=3)
world.kind("lamp", body="area", tile=2, layer=-1)
heard = []

@on("hero", "start")
def born(self):
    heard.append((self.tag, self.hp, self.hidden))

@on("hero", "touch", "lamp")
def lit(self, lamp):
    heard.append(lamp.x)

@on(stage, "press", "a")
def again(self, player):
    load_scene("room")

def _init():
    sheet_pixels()
    load_scene("room")

def sheet_pixels():
    for i in range(64):
        sset(8 + i % 8, i // 8, 8)
        sset(16 + i % 8, i // 8, 9)
        sset(24 + i % 8, i // 8, 11)

def _draw():
    cls(0)
    camera(10, 0)
    draw_scene()
    camera()
'''

SCENE = ('[{"tag":"hero","x":50,"y":40,"flags":{"hp":7}},{"tag":"lamp","x":54,"y":40},'
         '{"tag":"bush","tile":3,"x":100,"y":40}]')


def test_a_scene_s_rows_are_spawned_by_kind_and_drawn(tmp_path):
    ws, drv = world_ws(tmp_path, ROOM, scenes={"room": SCENE}, scene_order=["room"])
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    ns = pl.ns
    assert ns["heard"] == [("hero", 7, False), 54.0]
    cv = ws.run.canvas
    # the lamp's layer is under the hero's; the bush has no kind
    assert [cv.pix(x, 44) for x in (41, 46, 50, 91, 100)] == [8, 8, 9, 11, 0]
    ns["world"].boxes(True)
    drv.frame(1 / 30)
    assert cv.pix(40, 40) == 8 and cv.pix(44, 47) == 8


def test_the_log_names_the_event_the_handler_and_its_line(tmp_path, capsys):
    ws, drv = world_ws(tmp_path, ROOM.replace("def _init():", "def _init():\n    world.log(True)"),
                       scenes={"room": SCENE}, scene_order=["room"])
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    said = [ln for ln in capsys.readouterr().out.splitlines() if "Moybyte world:" in ln]
    assert said == ["Moybyte world: tick 1: hero 0 start -> born (line 7)",
                    "Moybyte world: tick 1: hero 0 touch lamp 1 -> lit (line 11)"]


def test_an_error_in_a_handler_is_the_cart_s_at_its_line(tmp_path):
    ws, drv = world_ws(tmp_path, '''world.kind("a")

@on("a", "start")
def born(self):
    self.mana = 1

def _init():
    spawn("a", 0, 0)
''')
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert "declares no field 'mana'" in str(ws.run.player.cart_error)
    assert ws.run.player.world is None or ws.run.player.update is None


def test_the_world_is_in_the_desync_check_s_text_and_goes_with_the_run(tmp_path):
    from runtime.players import world_text
    ws, drv = world_ws(tmp_path, STAR)
    pl = ws.run.player
    a = world_text(pl.ns, (), pl.world)
    assert "\nstage={'basket':?,'lives':3,'score':0}\nworld=" in a
    drv.frame(1 / 30)
    b = world_text(pl.ns, (), pl.world)
    assert b != a and b == world_text(pl.ns, (), pl.world)
    w = pl.world.w
    pl.ns["stage"].basket.x += 1
    assert world_text(pl.ns, (), pl.world) != b
    pl.release_world()
    assert pl.world is None and w.w is None
