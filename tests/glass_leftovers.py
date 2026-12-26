"""What a suite that never closed left on a board's store: our own test
fixtures there, told from the owner's carts.

A folder is taken off for one of three reasons, each by a fixture's exact
folder name and never where the store's install record has it:
  * the name is one only a suite gives (BENCH);
  * the last session's list of what it found (`since`) lacks it;
  * its manifest is the fixture's, byte for byte.
REAL are fixtures that copy a cart a person installs, so the bytes prove
nothing: only the list takes one off. A fixture's name none of them proves is
told, and stays."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# tests/glass/test_web.py's `_bench_cart` stems.
BENCH = tuple("zbench.%s.moy" % s for s in (
    "files", "full", "keep", "reboot", "saves", "second", "soak", "wifidrop"))
# moybyte-org/carts' own, which tests/glass/test_pair.py plays.
REAL = ("moymesh.moy", "partypack.moy")


def digest(manifest):
    """A manifest's bytes as push_cart's `_sha` names them on a board."""
    return hashlib.sha256(manifest).hexdigest()[:12]


def fixtures():
    """{folder: its manifests' digests} of the carts a suite pushes and no
    image carries: tests/fixtures' and system_carts' own fixtures. A store
    under store_trial is no cart a suite pushes."""
    import gen_device_carts as gen
    src = ROOT / "system_carts"
    dirs = [p for p in (ROOT / "tests" / "fixtures").rglob("*.moy")
            if "store_trial" not in p.parts]
    dirs += [src / (f + ".moy") for f, m in gen.read_manifests(str(src)) if gen.is_fixture(m)]
    out = {}
    for d in dirs:
        man = d / "manifest.json"
        if man.is_file():
            out.setdefault(d.name, set()).add(digest(man.read_bytes()))
    return out


def sort_out(found, recorded, since=None, known=None):
    """(the folders to take off, the fixtures' names that stay) of `found`,
    {folder: its manifest's digest}. `recorded` are the install record's
    folders; `since` what the last session found, None where it closed."""
    known = fixtures() if known is None else known
    off, stay = [], []
    for f in sorted(found):
        if f in recorded or (f not in known and f not in BENCH):
            continue
        ours = (f in BENCH or (since is not None and f not in since)
                or (f not in REAL and found[f] in known[f]))
        (off if ours else stay).append(f)
    return off, stay


def say(off, stay):
    """The line a session prints, "" where the store held none."""
    said = []
    if off:
        said.append("an earlier session's fixtures taken off the store: " + ", ".join(off))
    if stay:
        said.append("a fixture's name, not ours to take off: " + ", ".join(stay))
    return "; ".join(said)
