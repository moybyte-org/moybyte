"""The saver's lock and the store's are always taken in one order.

A settings save comes with the store's lock held and takes the saver's own
(native/moy_store/moy_save.c, THE ORDER). The saver gave its texts back under
its own lock, which takes the store's: with PSRAM full the settings write runs
on the VM's task for as long as the flash takes, the saver's idle end fell in
it, and each waited for the other until the task watchdog restarted the
console. Built here as a board builds it, its task a thread
(tests/moy_save_harness/), a lock waited for three seconds a deadlock.
"""
import os
import shutil
import subprocess

import pytest

pytestmark = pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, "tests", "moy_save_harness")
STORE = os.path.join(ROOT, "native", "moy_store")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    out = str(tmp_path_factory.mktemp("saver") / "saver")
    subprocess.run(["cc", "-std=gnu11", "-O1", "-g", "-Wall", "-Werror", "-Wno-unknown-pragmas",
                    "-D_GNU_SOURCE", "-DMOY_ON_BOARD", "-DMOY_KERNEL_PANEL(x)=",
                    "-I" + os.path.join(HARNESS, "stubs"), "-I" + STORE,
                    "-I" + os.path.join(ROOT, "native", "moy_kernel"),
                    os.path.join(STORE, "moy_save.c"), os.path.join(HARNESS, "harness.c"),
                    "-o", out, "-lpthread"], check=True)
    return out


@pytest.mark.parametrize("scene", ["refused", "longer", "ahead"])
def test_a_save_never_waits_on_a_saver_that_waits_on_it(harness, scene):
    r = subprocess.run([harness, scene], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
