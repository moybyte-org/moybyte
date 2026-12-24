"""The event world's carts as whole folders, for the checks on the host
(tests/test_world2d.py, tests/test_world_games.py) and on a board
(tests/glass/test_world2d.py): the seed games of the world, each beside the
game it was in the classic verbs, Star Catcher's twin in Lua, and the parity
cart in either language."""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
# a seed game of the world: its classic main.py, and that one's manifest's rate
CLASSICS = {
    "coin_quest": (FIXTURES / "blocks_classic" / "coin_quest.py", 30),
    "star_catcher": (FIXTURES / "world2d" / "classic" / "star_catcher.py", "free"),
    "harpoon_pop": (FIXTURES / "world2d" / "classic" / "harpoon_pop.py", "free"),
}


def seed_title(name):
    return name.replace("_", " ").title()


def _seed(name, dest, title):
    """The seed `name` as a cart of its own called `title`, with no code: its
    folder and its manifest."""
    cid = "moybyte." + title.replace(" ", "_").lower()
    out = Path(dest) / (cid + ".moy")
    shutil.copytree(ROOT / "system_carts" / ("moybyte.%s.moy" % name), out,
                    ignore=shutil.ignore_patterns("cover.png", "blocks.json", "config.json", "main.py"))
    man = json.loads((out / "manifest.json").read_text())
    man["title"], man["id"] = title, cid
    del man["moybyte"]["system"]
    return out, man


def classic(name, dest):
    """Seed game `name` as it was in the classic verbs, "Classic ..." under
    `dest`; answers its folder."""
    main, fps = CLASSICS[name]
    out, man = _seed(name, dest, "Classic " + seed_title(name))
    shutil.copyfile(main, out / "main.py")
    del man["extensions"]
    man["moybyte"].pop("world", None)
    man["fps"] = fps
    man["moybyte"]["permissions"] = ["graphics", "input"]       # nothing to ask a board's owner
    (out / "manifest.json").write_text(json.dumps(man))
    return out


def lua_twin(dest):
    """Star Catcher in Lua, "Star Catcher Lua" under `dest`; answers its folder."""
    out, man = _seed("star_catcher", dest, "Star Catcher Lua")
    shutil.copyfile(FIXTURES / "world2d" / "star_catcher.lua", out / "main.lua")
    man["runtime"], man["main"] = "lua", "main.lua"
    (out / "manifest.json").write_text(json.dumps(man))
    return out


def parity(lang, dest):
    """The parity cart in `lang` ("python", "lua") as a folder under `dest`."""
    src = FIXTURES / "world2d" / "parity"
    main = "main.lua" if lang == "lua" else "main.py"
    out = Path(dest) / ("moybyte.world_parity_%s.moy" % lang)
    (out / "scenes").mkdir(parents=True)
    shutil.copyfile(src / main, out / main)
    shutil.copyfile(src / "map.moymap", out / "map.moymap")
    shutil.copyfile(src / "room.moyscene", out / "scenes" / "room.moyscene")
    (out / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": parity_title(lang), "id": "moybyte.world_parity_" + lang,
        "runtime": lang, "main": main, "canvas": "320x240", "fps": 60,
        "extensions": ["moybyte.world"], "scenes": ["room"],
        "moybyte": {"type": "game", "api": 21, "config": {}, "world": {"view": "side", "actors": 64},
                    "assets": {"scenes": ["room"]}}}))
    return out


def parity_title(lang):
    return "World Parity " + lang


def digests(lang, ticks):
    """This host's world digest after each of the parity cart's first `ticks`
    ticks with no button pressed, read off a console of its own."""
    import os
    import subprocess
    import sys
    got = subprocess.run([sys.executable, os.path.abspath(__file__), lang, str(ticks)],
                         capture_output=True, text=True, timeout=300)
    assert got.returncode == 0, got.stdout[-500:] + got.stderr[-2000:]
    return [int(n) for n in got.stdout.splitlines()[-ticks:]]


def _play(lang, ticks):
    import sys
    import tempfile
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    from runtime import host_app
    import moy_world
    import moycore
    from ws_helpers import make_drv, open_cart
    with tempfile.TemporaryDirectory() as tmp:
        parity(lang, tmp)
        ws = host_app.build_workstation(tmp)
        ws.consent.made("moybyte.world_parity_" + lang)
        open_cart(ws, parity_title(lang))
        drv, pl = make_drv(ws), ws.run.player
        for _ in range(ticks):
            drv.frame(1 / 60)
            assert pl.cart_error is None, pl.cart_error
            print(moycore.world2d_digest() if lang == "lua" else moy_world.digest(pl.world.w))


if __name__ == "__main__":
    import sys
    _play(sys.argv[1], int(sys.argv[2]))
