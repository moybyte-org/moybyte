"""A person's own files in a page that keeps its own store: a rename, a move, a
delete and what a program writes stand at the next start, whatever the file
holds. Page loads of the REAL console (dist/worker.js and its wasm) over one
fake OPFS (firmware/web_runner/files_test.mjs, which says the cases); the
sweep's half is tests/test_moy_sync.py's.

Needs a built dist/ (firmware/web_runner/build.sh) and node; skipped without
them, like the worker protocol suite.
"""

import os
import shutil
import subprocess

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_RUNNER = os.path.abspath(os.path.join(_HERE, os.pardir, "firmware", "web_runner"))


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.skipif(not all(os.path.isfile(os.path.join(_RUNNER, "dist", n))
                            for n in ("worker.js", "carts.json", "micropython.mjs")),
                    reason="web_runner dist/ not built")
def test_a_persons_files_stand_at_the_next_start():
    p = subprocess.run(["node", "files_test.mjs"], cwd=_RUNNER,
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout[-6000:] + p.stderr[-3000:]
