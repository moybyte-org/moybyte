"""The event world's carts as whole folders, for the checks on the host
(tests/test_world2d.py) and on a board (tests/glass/test_world2d.py): the seed
games ported by hand, each held against its classic (its folder holds what
differs, its sheet and its scenes are the classic's own), and the parity cart
in either language."""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# a port's folder in tests/fixtures/world2d: (its title, the classic's)
PORTS = {
    "coin_quest": ("World Coin Quest", "Coin Quest"),
    "star_catcher": ("World Star Catcher", "Star Catcher"),
}


def build(name, dest):
    """Port `name` as a whole cart folder under `dest`; answers its path."""
    out = Path(dest) / ("moybyte.world_%s.moy" % name)
    classic = ROOT / "system_carts" / ("moybyte.%s.moy" % name)
    shutil.copytree(classic, out, ignore=shutil.ignore_patterns("cover.png", "blocks.json", "config.json"))
    shutil.copytree(ROOT / "tests" / "fixtures" / "world2d" / (name + ".moy"), out, dirs_exist_ok=True)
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
