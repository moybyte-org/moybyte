"""The event world's carts as whole folders, for the checks on the host
(tests/test_world2d.py) and on a board (tests/glass/test_world2d.py): two games
in the classic verbs and in the world, and the parity cart in either
language."""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# a seed game: the title of its world cart, and of its classic one
PORTS = {
    "coin_quest": ("Coin Quest", "Classic Coin Quest"),
    "star_catcher": ("World Star Catcher", "Star Catcher"),
}


def seed_title(name):
    return name.replace("_", " ").title()


def build(name, dest):
    """The one of game `name`'s two that is no seed, as a whole cart folder
    under `dest`; answers its path. Star Catcher's is written by hand for the
    world (tests/fixtures/world2d), Coin Quest's what the blocks made before it
    was (tests/fixtures/blocks_classic)."""
    made = "moybyte.%s_%s" % ("classic" if name == "coin_quest" else "world", name)
    out = Path(dest) / (made + ".moy")
    seed = ROOT / "system_carts" / ("moybyte.%s.moy" % name)
    fixtures = ROOT / "tests" / "fixtures"
    shutil.copytree(seed, out, ignore=shutil.ignore_patterns("cover.png", "blocks.json", "config.json"))
    if name == "coin_quest":
        shutil.copyfile(fixtures / "blocks_classic" / "coin_quest.py", out / "main.py")
        man = json.loads((out / "manifest.json").read_text())
        del man["extensions"]
        man["title"], man["id"] = PORTS[name][1], made
        (out / "manifest.json").write_text(json.dumps(man))
    else:
        shutil.copytree(fixtures / "world2d" / (name + ".moy"), out, dirs_exist_ok=True)
    return out


def parity(lang, dest):
    """The parity cart in `lang` ("python", "lua") as a folder under `dest`."""
    src = ROOT / "tests" / "fixtures" / "world2d" / "parity"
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
