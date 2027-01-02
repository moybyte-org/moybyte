"""The power cut at every file change of the store's writers: what the next
start reads is what was there before or what was being saved, whole, and never
a part (runtime/carts/moy_fs.py's story; tests/store_cuts/writers.py is the
list of writers and what is right). The cut at every block write, on the
boards' own file systems, is fuzz_fs.c's (tests/test_moy_store.py)."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent / "store_cuts"
NAMES = re.findall(r'^writer\("([^"]+)"', (HERE / "writers.py").read_text(), re.M)
GROUPS = 6


@pytest.fixture(scope="module")
def cut_so(tmp_path_factory):
    cc = shutil.which("gcc") or shutil.which("cc")
    if cc is None or not sys.platform.startswith("linux"):
        pytest.skip("no C compiler, or no LD_PRELOAD")
    so = tmp_path_factory.mktemp("cut") / "cut.so"
    subprocess.run([cc, "-shared", "-fPIC", "-O1", "-o", str(so), str(HERE / "cut.c"), "-ldl"],
                   check=True)
    return so


@pytest.mark.parametrize("group", range(GROUPS))
def test_a_cut_anywhere_leaves_the_old_or_the_new(cut_so, tmp_path, group):
    names = NAMES[group::GROUPS]
    env = dict(os.environ, LD_PRELOAD=str(cut_so), TMPDIR=str(tmp_path))
    got = subprocess.run([sys.executable, str(HERE / "writers.py")] + names, env=env,
                         capture_output=True, text=True)
    assert got.returncode == 0, got.stderr[-3000:]
    faults = []
    for name, (cuts, wrong) in json.loads(got.stdout.splitlines()[-1]).items():
        if wrong or not cuts:
            faults.append("%s, %d cuts:\n  %s" % (name, cuts, "\n  ".join(wrong)))
    assert not faults, "\n".join(faults)
