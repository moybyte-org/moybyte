"""What a suite that never closed left on a board's store: our own test
fixtures there, told from the owner's carts.

A folder is taken off for one of two reasons, each by a fixture's exact
folder name and never where the store's install record has it:
  * the name is one only a suite gives (BENCH);
  * the last session never closed, and its list of what it found on this
    same store (`since`) lacks it.
REAL are fixtures under the name a person's own install or push has, so
neither proves one of them ours. A fixture's name nothing proves is told, and
stays: its bytes prove nothing, for a cart left on a board to try is left as
it was pushed. One with a journal was edited, by a page or on the glass, and
stays under any name."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The folders tests/glass/test_web.py makes: its `_bench_cart` stems, BACKUP_CART
# and MANY.
BENCH = tuple("zbench.%s.moy" % s for s in (
    "backup", "files", "full", "keep", "many0", "many1", "many2", "many3", "many4", "many5",
    "many6", "many7", "reboot", "saves", "second", "soak", "wifidrop"))
# moybyte-org/carts' own, which tests/glass/test_pair.py plays.
REAL = ("moymesh.moy", "partypack.moy")


def fixtures():
    """The folder names of the carts a suite pushes and no image carries:
    tests/fixtures' and system_carts' own fixtures. A store under store_trial
    is no cart a suite pushes."""
    import gen_device_carts as gen
    src = ROOT / "system_carts"
    out = {p.name for p in (ROOT / "tests" / "fixtures").rglob("*.moy")
           if "store_trial" not in p.parts and (p / "manifest.json").is_file()}
    return out | {f + ".moy" for f, m in gen.read_manifests(str(src)) if gen.is_fixture(m)}


def sort_out(found, recorded, since=None, edited=()):
    """(the folders to take off, the fixtures' names that stay) of `found`, a
    store's folder names. `recorded` are the install record's folders;
    `since` what the last session found, None where it closed; `edited` the
    ones with a journal."""
    known = fixtures()
    off, stay = [], []
    for f in sorted(found):
        if f in recorded or (f not in known and f not in BENCH):
            continue
        ours = f not in edited and (
            f in BENCH or (since is not None and f not in since and f not in REAL))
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
