"""A program's text and copy in C (native/moy_store, tree_text, tree_is and
tree_clone) are json.dumps' and a deep copy's, on the boards' MicroPython, the
text outside its heap."""
import subprocess

from unix_mp import require_unix_mp

SCRIPT = r'''
import gc
import json
import moy_store
t = {"vars": ["a", "caf\u00e9"], "e": {}, "l": [], "n": [0, -1, 70000, 1 << 40, 1.5, -0.25],
     "s": "q\"b\\n\nr\rt\tz\x01\x1f end", "o": [True, False, None, {"p": {"q": [[]]}}],
     "long": "x" * 5000}
text = moy_store.tree_text(t)
assert str(memoryview(text), "utf-8") == json.dumps(t) and len(text) == len(memoryview(text))
assert json.loads(text) == t and moy_store.tree_text(t) != text
assert moy_store.tree_is(t, text) and moy_store.tree_is(t, json.dumps(t))
for other in (json.dumps(t)[:-1], json.dumps(t) + " ", "", json.dumps(t).replace("70000", "70001")):
    assert not moy_store.tree_is(t, other)
try:
    memoryview(text)[0] = 0
    print("a text was written")
except TypeError:
    pass
kept = [moy_store.tree_text(["y" * 100000]) for _ in range(20)]     # 2 MB
gc.collect()
free = gc.mem_free()
kept = [moy_store.tree_text(["y" * 100000]) for _ in range(20)]
gc.collect()
assert abs(gc.mem_free() - free) < 4096, "a text stands in Python's heap"
parts = ["# one\\n", "", "caf\\u00e9 = 1\\n", "x" * 5000, "\\nend\\n"]
text = moy_store.text_of(parts, "")
assert str(text, "utf-8") == "".join(parts) and len(text) == len("".join(parts).encode())
for sep in ("\\n", ", "):
    assert str(moy_store.text_of(parts, sep), "utf-8") == sep.join(parts)
assert text and not moy_store.text_of([], "x") and moy_store.text_of(tuple(parts), "x")
for word in ("# one", "caf\\u00e9", "x\\nend\\n", "", "end\\n"):
    assert word in text, word
for word in ("end\\n\\n", "one#", "y", "x" * 5001):
    assert word not in text, word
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
