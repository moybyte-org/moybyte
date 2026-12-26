"""A program's text and copy in C (native/moy_store, tree_text and tree_clone)
are json.dumps' and a deep copy's, on the boards' MicroPython."""
import subprocess

from unix_mp import require_unix_mp

SCRIPT = r'''
import json
import moy_store
t = {"vars": ["a", "caf\u00e9"], "e": {}, "l": [], "n": [0, -1, 70000, 1 << 40, 1.5, -0.25],
     "s": "q\"b\\n\nr\rt\tz\x01\x1f end", "o": [True, False, None, {"p": {"q": [[]]}}],
     "long": "x" * 5000}
assert moy_store.tree_text(t) == json.dumps(t)
assert json.loads(moy_store.tree_text(t)) == t
c = moy_store.tree_clone(t)
assert c == t and c["o"][3]["p"]["q"] is not t["o"][3]["p"]["q"] and c["e"] is not t["e"]
c["o"][3]["p"]["q"].append(1)
c["e"]["x"] = 1
assert t["o"][3]["p"]["q"] == [[]] and t["e"] == {}
for bad in ({1: 2}, {"a": 1}):
    try:
        moy_store.tree_text(bad)
        print("ok" if "a" in bad else "a key that is no str passed")
    except TypeError:
        print("refused")
deep = []
for _ in range(20000):
    deep = [deep]
for fn in (moy_store.tree_text, moy_store.tree_clone):
    try:
        fn(deep)
        print("deep passed")
    except RuntimeError:
        print("deep")
'''


def test_a_trees_text_and_copy(tmp_path):
    exe = require_unix_mp("moy_store", board_model=True,
                          why="the C is the boards'; the host's binding is Python.")
    (tmp_path / "t.py").write_text(SCRIPT)
    out = subprocess.run([exe, "-X", "heapsize=32M", str(tmp_path / "t.py")],
                         capture_output=True, text=True, timeout=120)
    assert out.stdout.split() == ["refused", "ok", "deep", "deep"], out.stdout + out.stderr
