"""The bench keys (tools/bench_keys.py): a worker's image trusts a pair of this
machine's own beside the release keys, its modules and Lua chunks are signed
with it, and no release tool publishes such an image."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import bench_keys  # noqa: E402
import board_config  # noqa: E402
import deploy_dev  # noqa: E402
import lua_sign  # noqa: E402
import ota_sign  # noqa: E402
import release_publish  # noqa: E402
from test_esp32_build_lib import _ota_py, _stamp  # noqa: E402
from test_firmware_release import STAMP, _artifacts_with_ota, publish, web_pack  # noqa: E402
from tools import wasm_module  # noqa: E402

pytest.importorskip("cryptography")


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return bench_keys.make(str(tmp_path_factory.mktemp("k") / "bench"))


@pytest.fixture
def named(folder, monkeypatch):
    for env in (ota_sign.ENV_KEY, lua_sign.ENV_KEY):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv(bench_keys.ENV, folder)
    return folder


def test_the_pair_is_its_own_and_private(folder):
    assert os.stat(folder).st_mode & 0o777 == 0o700
    for name in ("ota.pem", "lua.pem"):
        assert os.stat(os.path.join(folder, name)).st_mode & 0o777 == 0o600
    env = {bench_keys.ENV: folder}
    real = {h.lower() for h, _e in ota_sign.public_keys()} | {lua_sign.PUBLIC_KEY}
    assert not {bench_keys.public("ota", env), bench_keys.public("lua", env)} & real
    with pytest.raises(SystemExit, match="there already"):
        bench_keys.make(folder)


def test_the_bench_keys_sign_modules_and_chunks_and_nothing_that_is_published(named, tmp_path,
                                                                              monkeypatch):
    """The board's own admission takes a module signed with the bench key
    where it trusts that key, and refuses it under the release's alone; with
    the keys named it asks as a bench image does."""
    assert ota_sign.read_key() is None
    module = b"\x7fELF" + b"m" * 60
    signed = wasm_module.sign(module, "esp32p4", wasm_module.signing_key())
    assert wasm_module.verify(signed, "esp32p4") is None
    assert "bad signature" in wasm_module.verify(signed, "esp32p4", keys=ota_sign.public_keys())
    assert "bad signature" in wasm_module.verify(signed[:4] + b"x" + signed[5:], "esp32p4")
    assert wasm_module.verify(module, "esp32p4") is not None
    with monkeypatch.context() as bare:
        bare.delenv(bench_keys.ENV)
        assert "bad signature" in wasm_module.verify(signed, "esp32p4")
    chunk = lua_sign.sign(b"chunk", lua_sign.signing_key())
    assert lua_sign.holds(b"chunk", chunk[-64:], [lua_sign.PUBLIC_KEY, bench_keys.public("lua")])
    assert not lua_sign.holds(b"chunk", chunk[-64:], [lua_sign.PUBLIC_KEY])


def test_a_real_key_beside_the_bench_keys_is_refused(named, monkeypatch):
    monkeypatch.setenv(ota_sign.ENV_KEY, "-----BEGIN x")
    monkeypatch.setenv(lua_sign.ENV_KEY, "-----BEGIN x")
    for read in (wasm_module.signing_key, lua_sign.signing_key):
        with pytest.raises(SystemExit, match="unset one"):
            read()


def test_an_image_trusts_the_bench_keys_only_where_they_are_named(named, monkeypatch, tmp_path):
    def staged(name):
        board = tmp_path / name
        board.mkdir()
        src = ROOT / "firmware" / "guition_jc3248w535" / "board.toml"
        (board / "board.toml").write_text(src.read_text())
        board_config.stage_native(board, quiet=True)
        return next(board.rglob("native/.staged/micropython.cmake")).read_text()
    got = staged("bench")
    assert '"MOY_OTA_BENCH_KEY=\\"%s\\""' % bench_keys.public("ota") in got
    assert "MOY_CODE_LUA_BENCH_PUB=0x" in got and "MOY_CODE_LUA_PUB=0x2a,0xb9" in got
    monkeypatch.delenv(bench_keys.ENV)
    assert "BENCH" not in staged("plain")


def test_the_build_marks_a_bench_image(folder, tmp_path):
    ota = _ota_py(tmp_path)
    _r, ns, stamp = _stamp(tmp_path, ota, MOYBYTE_BENCH_KEYS=folder)
    assert stamp["bench"] is True and ns["BENCH"] is True
    _r, ns, stamp = _stamp(tmp_path, ota, MOYBYTE_BENCH_KEYS="")
    assert stamp["bench"] is False and "BENCH" not in ns


def test_no_release_tool_takes_a_bench_image(tmp_path, monkeypatch):
    """By the image's mark, each at its own door."""
    monkeypatch.delenv(bench_keys.ENV, raising=False)
    artifacts = _artifacts_with_ota(tmp_path, stamp=dict(STAMP, bench=True))
    out = tmp_path / "release"
    out.mkdir()
    with pytest.raises(web_pack.PageError, match="bench keys"):
        publish.stage_ota("firmware-beta", "unstable", str(artifacts), str(out))

    tree = tmp_path / "tree"
    for board, bench in (("p4", True), ("tdeck", False)):
        (tree / "dist" / board).mkdir(parents=True)
        (tree / "dist" / board / "ota_build.json").write_text(json.dumps({"bench": bench}))
    assert release_publish.bench_images(str(tree)) == ["p4"]
    with pytest.raises(deploy_dev.Refused, match="no published image is: p4"):
        deploy_dev.check_bench(str(tree))
    monkeypatch.setattr(release_publish, "ROOT", str(tree))
    monkeypatch.setattr(release_publish, "run", lambda *a: pytest.fail("ran %r" % (a,)))
    monkeypatch.setattr(lua_sign, "signing_key", lambda source=None: b"k")
    with pytest.raises(SystemExit, match="no published image is: p4"):
        release_publish.main(["--channel", "unstable", "--skip-build", "--dry-run"])


def test_no_release_tool_runs_with_the_bench_keys_named(named, tmp_path):
    with pytest.raises(web_pack.PageError, match="unset it"):
        web_pack.official_entries(str(tmp_path))
    with pytest.raises(SystemExit, match="unset it"):
        release_publish.main(["--channel", "unstable", "--dry-run"])
    with pytest.raises(deploy_dev.Refused, match="unset it"):
        deploy_dev.check_key(dict(os.environ))
