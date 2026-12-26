"""A signing key is used only where somebody named it: no tool looks for a
key file by itself (tools/key_source.py). The OTA key signs what every console
trusts, and a default path once let a bench script sign with it unasked."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CODE = (".py", ".sh", ".mk", ".toml", ".cmake", ".c", ".h", ".js", ".json", ".yml", ".yaml", "")
KEY_FILE = re.compile(r"\.moybyte-\w+-signing-key")

READERS = {
    "ota_sign": "from tools import ota_sign as m; got = m.read_key()",
    "lua_sign": "from tools import lua_sign as m; got = m.signing_key()",
    "gen_device_carts, lua": "from tools import gen_device_carts as m; got = m.lua_key()",
    "wasm_module": "from tools import wasm_module as m; got = m.signing_key()",
}


def test_no_code_names_a_key_file():
    """Only the release skill, which says how the key is named for a release,
    writes the path down."""
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True,
                             check=True, text=True).stdout.split("\0")
    found = []
    for name in filter(None, tracked):
        path = ROOT / name
        if path.suffix not in CODE or path == Path(__file__).resolve() or not path.is_file():
            continue
        if KEY_FILE.search(path.read_text(encoding="utf-8", errors="ignore")):
            found.append(name)
    assert not found, "a key's path in code is a default waiting to be used: %s" % found


@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_key_in_the_home_folder_is_not_picked_up(reader, tmp_path):
    """With every conventional key file there and no variable set, a reader
    answers None; named by its variable, the same file is read."""
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_SIGNING_KEY", "_BENCH_KEYS"))}
    env["HOME"] = str(tmp_path)
    for kind in ("ota", "lua"):
        (tmp_path / (".moybyte-%s-signing-key.pem" % kind)).write_text("-----BEGIN %s" % kind)

    def read(**more):
        return subprocess.run([sys.executable, "-c", READERS[reader] + "; print(got)"],
                              cwd=ROOT, env=dict(env, **more), capture_output=True, text=True,
                              check=True).stdout.strip()
    assert read() == "None"
    kind = "lua" if "lua" in reader else "ota"
    path = str(tmp_path / (".moybyte-%s-signing-key.pem" % kind))
    assert read(**{"MOYBYTE_%s_SIGNING_KEY" % kind.upper(): path}) == repr(
        ("-----BEGIN %s" % kind).encode())
