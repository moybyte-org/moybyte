"""The carts repository's copy of Moy Home (tools/ship_moyhome.py): the app changed here is another version,
or is copied there again."""

import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ship_moyhome as S  # noqa: E402


def test_what_was_shipped_is_what_stands_here_or_the_version_is_another():
    was, now = S.load(S.STAMP), S.stamp_of(S.APP)
    assert now["version"] >= was["version"]
    off = S.differs(was["files"], now["files"]) if now["version"] == was["version"] else []
    assert not off, ("Moy Home %d was copied to the carts repository without these changes: %s. Not published yet: "
                     "tools/ship_moyhome.py CARTS copies it again. Published: give its manifest another version."
                     % (now["version"], ", ".join(off)))


@pytest.fixture
def carts(tmp_path):
    shutil.copytree(S.APP, tmp_path / "app")
    there = tmp_path / "carts" / "moyhome"
    there.mkdir(parents=True)
    (there / "cart.json").write_text(json.dumps({"id": "moyhome", "version": 1, "release": "moyhome-v1", "channel": "beta"}))
    (there / "README.md").write_text("its own")
    (there / "gone.lua").write_text("--")
    return tmp_path


def _ship(carts):
    S.ship(str(carts), str(carts / "app"), str(carts / "stamp.json"))


def _list(carts, version, files):
    (carts / "beta.json").write_text(json.dumps({"carts": [{"id": "moyhome", "version": version, "assets": [
        {"files": {n: {"sha256": h} for n, h in dict(files, **{"README.md": "x", "main.luac": "y"}).items()}}]}]}))


def test_the_copy_is_the_app_and_keeps_the_repository_s_own_files(carts):
    _ship(carts)
    there, now = carts / "carts" / "moyhome", S.stamp_of(S.APP)
    assert S.sums(there) == now["files"] and S.load(carts / "stamp.json") == now
    assert (there / "README.md").read_text() == "its own"
    cart = S.load(there / "cart.json")
    assert (cart["version"], cart["release"], cart["channel"]) == (now["version"], "moyhome-v%d" % now["version"], "beta")


def test_a_version_that_is_out_takes_no_other_files(carts):
    now = S.stamp_of(S.APP)
    _list(carts, now["version"], now["files"])
    _ship(carts)                                    # the same files
    (carts / "app" / "main.lua").write_text("-- changed")
    with pytest.raises(SystemExit, match="other files .main.lua."):
        _ship(carts)
    _list(carts, now["version"] + 1, now["files"])
    with pytest.raises(SystemExit, match="is listed, and this is"):
        _ship(carts)
