"""The SDK's build cache (.build/sdk/, tools/elf_cart.py `cached`) holds
under builders running at once: parallel test workers start on an empty
cache together, each must get the one published entry, and none may see
another's half-built directory."""

import os
import subprocess
import sys
import threading

from tools import elf_cart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BUILD = """
import sys
sys.path.insert(0, %r)
from tools import elf_cart
elf_cart.CACHE = sys.argv[1]
print(elf_cart.libmoyos("host"))
print(elf_cart.moycart("host"))
""" % ROOT


def test_builders_at_once_share_one_entry(tmp_path):
    made, out = [], []
    go = threading.Barrier(4)

    def make(tmp):
        made.append(tmp)
        with open(os.path.join(tmp, "lib.a"), "w") as f:
            f.write("x")

    def one():
        go.wait()
        out.append(elf_cart.cached(str(tmp_path / "chip" / "abc"), "lib.a", make))

    workers = [threading.Thread(target=one) for _ in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert len(made) == 1
    assert out == [str(tmp_path / "chip" / "abc" / "lib.a")] * 4
    assert sorted(os.listdir(tmp_path / "chip")) == ["abc", "abc.lock"]


def test_the_host_sdk_builds_once_under_parallel_workers(tmp_path):
    cache = str(tmp_path / "sdk")
    procs = [subprocess.Popen([sys.executable, "-c", BUILD, cache], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) for _ in range(4)]
    results = [p.communicate(timeout=300) + (p.returncode,) for p in procs]
    for _out, err, code in results:
        assert code == 0, err
    paths = {r[0] for r in results}
    assert len(paths) == 1
    for path in paths.pop().split():
        assert os.path.isfile(path)
    assert not [n for n in os.listdir(os.path.join(cache, "host")) if n.endswith(".tmp")]
