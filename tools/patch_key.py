"""The key a MicroPython patcher's "already applied" check reads.

A patcher leaves its MARKER in every file it patches and skips a tree that
carries it. Keyed on the bare marker, a patcher whose hunks changed skips a
tree patched by its older text, and the build compiles the old patch
silently. So the marker a keyed patcher writes carries a digest of its
hunks (`key`), and a tree that carries the bare marker without this key is
another version, which the patcher refuses, naming the reset: it cannot
apply over it, since its anchors are gone.

A patcher writes `keyed(marker, hunks)`'s hunks and asks `state` before it
applies them.
"""

from __future__ import annotations

import hashlib
import re
import sys


def key(marker, hunks):
    """`marker` with a digest of `hunks` (each (file, name, old, new))."""
    digest = hashlib.sha256(repr([tuple(h) for h in hunks]).encode("utf-8")).hexdigest()
    return "%s [%s]" % (marker, digest[:12])


def keyed(marker, hunks):
    """(the key, `hunks` with the marker in each new text the key)."""
    k = key(marker, hunks)
    return k, [(f, name, old, new.replace(marker, k)) for f, name, old, new in hunks]


def state(texts, marker, k, mpy_dir, patcher):
    """'applied' where every file in `texts` carries the key `k`, 'stock'
    where none carries `marker`; any other tree exits, naming the reset."""
    bare = re.compile(re.escape(marker) + r"(?![\w,])")
    if all(k in t for t in texts.values()):
        return "applied"
    if not any(bare.search(t) for t in texts.values()):
        return "stock"
    sys.exit("!! %s: the tree at %s carries another version of this patch (%r without "
             "the key %r): reset the tree to stock and build again -- git -C %s checkout "
             "-- . -- every patcher applies from stock" % (patcher, mpy_dir, marker, k,
                                                           mpy_dir))
