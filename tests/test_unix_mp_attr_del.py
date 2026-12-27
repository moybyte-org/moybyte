"""An attribute deleted lets go of what it held (tools/patch_attr_del.py;
the console's input table, native/moy_input/modmoy_input.c, does as an
instance does): the block it named goes at the next collect."""

import subprocess

import pytest

from unix_mp import require_unix_mp

PROBE = r"""
import gc
def held(o):
    # what a deleted attribute still holds; the keys beside it keep the table
    for i in range(6):
        setattr(o, "k%%d" %% i, i)
    gc.collect()
    a = gc.mem_alloc()
    o.big = bytearray(200000)
    del o.big
    gc.collect()
    return gc.mem_alloc() - a
class C:
    pass
%s
"""


@pytest.mark.parametrize("of", ["print(held(C()))", "print(held(C))",
                                "import moy_input\nprint(held(moy_input.InputTable()))"])
def test_a_deleted_attribute_holds_nothing(of):
    exe = require_unix_mp("moy_input", board_model=True,
                          why="A deleted attribute's memory is the boards' MicroPython's.")
    out = subprocess.run([exe, "-c", PROBE % of], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert int(out.stdout) < 1000


SLOTS = r"""
import gc, moy_mem
class C:
    pass
c = C()
for i in range(6):
    setattr(c, "k%d" % i, i)
c.b = moy_mem.buf(5000)
del c.b
gc.collect()
print(len(moy_mem.bufs()))              # a finaliser on the slot ran
c.b = 7
print(c.b, c.k5, hasattr(c, "z"))       # the slot serves again, its neighbours stand
class P:
    said = 0
    v = property(lambda self: self._v, None, lambda self: setattr(self, "said", 1))
p = P()
p._v = 5
del p.v
print(p.said, p.v)                      # a property's deleter runs, and only it
try:
    del c.z
except AttributeError:
    print("none")
"""


def test_a_deleted_attributes_finaliser_runs_and_a_property_keeps_its_own():
    exe = require_unix_mp("moy_mem", board_model=True,
                          why="A deleted attribute's memory is the boards' MicroPython's.")
    out = subprocess.run([exe, "-c", SLOTS], capture_output=True, text=True, timeout=60)
    assert out.stdout.split("\n") == ["0", "7 5 False", "1 5", "none", ""], out.stdout + out.stderr
