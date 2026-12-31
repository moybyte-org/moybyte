"""tools/junior_touched.py: a cart on a board held to the folder it was shipped as."""

import json

from tools import junior_touched as J


def _ship(tmp_path, junior=False):
    d = tmp_path / "moybyte.game.moy"
    (d / "scenes").mkdir(parents=True)
    man = {"id": "moybyte.game", "version": 2, "fps": 30, "moybyte": {}}
    if junior:
        man["moybyte"]["junior"] = {"hero": "moy"}
    (d / "manifest.json").write_text(json.dumps(man))
    (d / "main.py").write_text("x = 1\n")
    (d / "map.moymap").write_text("00\n")
    return J.shipped([str(tmp_path)])[d.name]


def _row(ship, fps=30, junior=False, version=2, **files):
    crcs = {n: c[0] for n, c in ship[2].items()}
    crcs.update({"manifest.json": (9, 9), ".manifest.json.moybak": (8, 8)})
    crcs.update({k.replace("_", "."): v for k, v in files.items()})
    return ("moybyte.game", version, fps, junior, crcs, {"map.moymap": 2})


def test_a_cart_as_it_was_shipped_is_not_named(tmp_path):
    ship = _ship(tmp_path)
    assert J.compare(_row(ship), ship) is None
    assert J.compare(_row(ship, map_moymap=(1, 1)), ship) is None, "changed, but not by Junior"


def test_juniors_marks_and_what_differs_beside_them(tmp_path):
    ship = _ship(tmp_path)
    row = _row(ship, fps=60, junior=True, map_moymap=(1, 1))
    row[4]["scenes/level1.moyscene"] = (3, 3)
    got = J.compare(row, ship)
    assert got == {"fields": {"junior": True, "fps": (60, 30)}, "version": (2, 2),
                   "files": ["map.moymap"], "added": ["scenes/level1.moyscene"]}
    assert ".manifest.json.moybak, journal map.moymap x2" in J.say("moybyte.game.moy", row, got)


def test_a_cart_shipped_for_junior_keeps_its_field(tmp_path):
    ship = _ship(tmp_path, junior=True)
    assert J.compare(_row(ship, junior=True), ship) is None


def test_the_look_is_code_the_console_can_run():
    compile(J.LOOK, "look", "exec")


def test_a_json_as_the_console_stores_it_is_as_it_was_shipped(tmp_path):
    d = tmp_path / "moybyte.game.moy"
    d.mkdir()
    (d / "manifest.json").write_text('{"id": "moybyte.game", "fps": 30}')
    (d / "sounds.json").write_text('{\n  "sfx": []\n}\n')
    ship = J.shipped([str(tmp_path)])[d.name]
    held = {"sounds.json": (11, __import__("binascii").crc32(b'{"sfx": []}'))}
    got = J.compare(("moybyte.game", None, 60, True, held, {}), ship)
    assert got["files"] == [] and got["added"] == []
