"""The store's cart interface (runtime/carts/moy_catalogue.py): carts by handle.

What the native store exposes in sprint 1b, call for call, so these are the
host half of its parity tests: the boot, the shelf, the roles and the undo
walk reach a cart only through these calls, and each says here what it does
with a handle -- including the stale one, which must fail loudly rather than
name another cart. tests/test_semantic_traces.py replays the same vocabulary
on the boards' VM.

The last test is the line itself: no module outside the store reads, makes,
copies or removes a cart through moy_carts' path-level bodies. A caller that
did would hold a cart the index does not name, which is the dict a native
store cannot give back.
"""

import ast
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from runtime import moy_carts
from runtime import moy_catalogue as cat
from runtime.boot_carts import BootCarts
from runtime.moy_index import StaleHandle

ROOT = Path(__file__).resolve().parent.parent
SRC = "def _draw():\n    cls(1)\n"


def _store(tmp_path, titles=("Beta", "Alpha")):
    root = str(tmp_path / "carts")
    cat.ensure_dirs(root)
    made = [cat.create(t, root, src=SRC) for t in titles]
    return root, made


def test_every_cart_the_interface_returns_carries_its_handle(tmp_path):
    root, made = _store(tmp_path)
    assert all(c["h"] == cat.handle(c["path"]) for c in made)
    entries = cat.catalogue(root)
    assert [e["title"] for e in entries] == ["Alpha", "Beta"]   # folder order
    for e in entries:
        assert cat.valid(e["h"]) and cat.path(e["h"]) == e["path"]
        assert cat.entry(e["h"])["h"] == e["h"]
        whole = cat.load(e["h"])
        assert whole["h"] == e["h"] and whole["src"] == SRC
        assert "src" not in e                        # an entry has no payloads
    assert cat.new(root)["h"] == cat.handle(root + "/local.new_cart.moy")


def test_a_rescan_keeps_a_folders_handle(tmp_path):
    root, made = _store(tmp_path)
    first = {e["path"]: e["h"] for e in cat.catalogue(root)}
    again = {e["path"]: e["h"] for e in cat.catalogue(root)}
    assert first == again == {c["path"]: c["h"] for c in made}


def test_a_deleted_cart_is_a_stale_handle(tmp_path):
    root, made = _store(tmp_path)
    h = made[0]["h"]
    cat.delete(h)
    assert not os.path.exists(made[0]["path"])
    assert not cat.valid(h)
    for call in (cat.load, cat.entry, cat.path, cat.delete):
        with pytest.raises(StaleHandle):
            call(h)
    with pytest.raises(StaleHandle):
        cat.duplicate(h, root)
    assert [e["title"] for e in cat.catalogue(root)] == ["Alpha"]


def test_a_folder_removed_behind_the_store_goes_stale_at_the_next_scan(tmp_path):
    """The sync wire or a card swap removes a folder the index names: the row
    answers None (no cart there) until a scan reconciles it away."""
    root, made = _store(tmp_path)
    h = made[1]["h"]
    shutil.rmtree(made[1]["path"])
    assert cat.valid(h) and cat.load(h) is None and cat.entry(h) is None
    cat.catalogue(root)
    assert not cat.valid(h)
    with pytest.raises(StaleHandle):
        cat.load(h)


def test_a_root_that_will_not_list_changes_nothing(tmp_path):
    root, made = _store(tmp_path)
    assert cat.catalogue(str(tmp_path / "no-such-root")) == []
    assert all(cat.valid(c["h"]) for c in made)


def test_a_catalogue_reconciles_its_own_root_alone(tmp_path):
    """A row's key is its root and its folder: a second store's catalogue
    leaves the first one's rows, and the same folder name in each is two
    rows."""
    root, made = _store(tmp_path)
    other = str(tmp_path / "other" / "carts")
    cat.ensure_dirs(other)
    twin = cat.create("Alpha", other, src=SRC)
    assert [e["title"] for e in cat.catalogue(other)] == ["Alpha"]
    assert all(cat.valid(c["h"]) for c in made)
    assert twin["h"] != made[1]["h"]
    assert cat.path(twin["h"]) == twin["path"] == other + "/local.alpha.moy"
    assert cat.path(made[1]["h"]) == root + "/local.alpha.moy"
    assert cat.handle(other + "/local.alpha.moy") == twin["h"]
    back = cat.catalogue(root)
    assert [e["h"] for e in back] == [made[1]["h"], made[0]["h"]]
    assert cat.valid(twin["h"])


def test_a_full_root_table_gives_up_the_root_named_longest_ago(tmp_path):
    roots = []
    for i in range(cat.ROOTS + 1):
        r = str(tmp_path / ("s%d" % i) / "carts")
        cat.ensure_dirs(r)
        roots.append((r, cat.create("Cart", r, src=SRC)["h"]))
    first, rest = roots[0], roots[1:]
    assert not cat.valid(first[1])
    with pytest.raises(StaleHandle):
        cat.load(first[1])
    assert all(cat.valid(h) for _r, h in rest)
    assert [e["title"] for e in cat.catalogue(first[0])] == ["Cart"]
    assert not cat.valid(rest[0][1]) and cat.valid(rest[1][1])


def test_duplicate_copies_the_cart_the_store_holds(tmp_path):
    """The copy is read from the card under the handle, not from a dict a
    caller holds -- a native store has no dict to read."""
    root, made = _store(tmp_path)
    src = made[1]                                    # Alpha
    src["src"] = "an edit that never reached the card"
    dup = cat.duplicate(src["h"], root)
    assert dup["title"] == "Alpha copy" and dup["src"] == SRC
    assert cat.valid(dup["h"]) and dup["h"] != src["h"]


def test_a_handle_is_never_a_type_the_store_guesses_at(tmp_path):
    _store(tmp_path)
    for junk in (None, "1", 4096.0):
        assert not cat.valid(junk)
        with pytest.raises(TypeError):
            cat.load(junk)
    with pytest.raises(StaleHandle):
        cat.load(0)


def test_the_boot_reads_the_shelf_through_the_interface(tmp_path):
    """BootCarts is handed the interface on every board (desktop_spine), and the
    shelf it returns is handle-carrying entries."""

    class Boot(BootCarts):
        def say(self, msg):
            pass

        def note(self, msg, frac=None):
            pass

    root = str(tmp_path / "carts")
    seed = [{"title": "Seeded", "type": "game", "src": SRC, "cfg": {},
             "edit": []}]
    carts, got_root = Boot().load_carts(cat, seed, root=root)
    assert got_root == root and [c["title"] for c in carts] == ["Seeded"]
    assert cat.path(carts[0]["h"]) == carts[0]["path"]


def test_a_store_out_of_room_keeps_its_shelf_and_gets_its_core_carts(tmp_path,
                                                                    monkeypatch):
    """The boot over the real store when its seed runs out of room: the
    kid's carts stay on the shelf (never the read-only floor), the core cart
    the store lacks is written alone (`seed_core`) where it fits, and the
    built-in that did not fit waits for a later boot."""

    class Boot(BootCarts):
        def say(self, msg):
            pass

        def note(self, msg, frac=None):
            pass

    root = str(tmp_path / "carts")
    cat.ensure_dirs(root)
    cat.create("Mine", root)
    core = {"title": "Files", "type": "app", "src": SRC, "cfg": {}, "edit": []}
    game = {"title": "Big Game", "type": "game", "src": SRC, "cfg": {}, "edit": []}
    assert moy_carts.is_core(moy_carts.cart_folder("Files", "moybyte"))
    real = moy_carts.seed_any
    calls = []

    def seed_any(seed, root_, present, progress=None):
        calls.append(len(seed))
        if len(calls) == 1:
            raise OSError(28, "No space left on device")   # the whole roster: no room
        return real(seed, root_, present, progress)
    monkeypatch.setattr(moy_carts, "seed_any", seed_any)
    boot = Boot()
    carts, got_root = boot.load_carts(cat, [game, core], root=root)
    assert got_root == root and boot.card_trouble is None
    assert boot.seed_full and "No space left" in boot.seed_full
    titles = sorted(c["title"] for c in carts)
    assert "Files" in titles and "Big Game" not in titles, titles
    assert calls == [2, 1], "the roster, then the core cart alone"
    assert "Mine" in titles, "the kid's cart stays on the shelf"


def test_the_seed_runs_after_the_scan_and_reads_only_what_it_writes(tmp_path,
                                                                  monkeypatch):
    """The scan's entries carry each present built-in's version, so a seed
    with nothing to write opens no file; one that writes reads back only the
    folders it wrote, and its shelf is the one a catalogue would read."""
    import sys

    root = str(tmp_path / "carts")
    cat.ensure_dirs(root)
    seed = [{"title": t, "type": "game", "version": 2, "src": SRC, "cfg": {},
             "edit": []} for t in ("One", "Two", "Three")]
    shelf = cat.seed(seed, root, cat.catalogue(root))
    assert [e["title"] for e in shelf] == ["One", "Three", "Two"]
    assert ([(e["path"], e["h"]) for e in shelf]
            == [(e["path"], e["h"]) for e in cat.catalogue(root)])

    # Every read of a cart: the store's (native/moy_store) entry, load and scan.
    opened = []
    store = sys.modules["moy_store"]
    for n in ("entry", "load", "catalogue"):
        monkeypatch.setattr(store, n, (lambda n, f: lambda p, *a: (
            opened.append("%s %s/" % (n, p)), f(p, *a))[1])(n, getattr(store, n)))
    assert cat.seed(seed, root, shelf) is shelf
    assert opened == []

    seed[1]["version"] = 3          # Two
    again = cat.seed(seed, root, shelf)
    assert any("/moybyte.two.moy/" in p for p in opened)
    assert not [p for p in opened
                if "/moybyte.one.moy" in p or "/moybyte.three.moy" in p]
    assert [(e["title"], e["version"], e["h"]) for e in again] == [
        ("One", 2, shelf[0]["h"]), ("Three", 2, shelf[1]["h"]),
        ("Two", 3, shelf[2]["h"])]


# -- the line -----------------------------------------------------------------

# moy_carts' path-level bodies a cart passes through, the journal's included:
# the shell walks and appends to a cart's journal by its handle. Reading a
# cart's FILES by path (save_*, load_pmem) is not on this list: those
# leave nothing in the store between calls. The sync wire and Files' project
# files start from a path and reach moy_journal itself.
_CART_BODIES = {"catalogue", "entry", "load", "scan", "create",
                "new_from_template", "duplicate", "delete", "journal_append",
                "journal_undo", "journal_redo", "journal_can_undo",
                "journal_can_redo", "journal_compact"}
# The store itself; and moy_seed, which writes the seed roster's folders.
_STORE = {"runtime/carts/moy_carts.py", "runtime/carts/moy_catalogue.py",
          "runtime/carts/moy_seed.py"}


def _production_sources():
    """Every tracked Python file a console, the Zero, the browser or a host
    tool runs -- never a build-staged copy."""
    out = subprocess.run(
        ["git", "ls-files", "--", "runtime/*.py", "device/*.py", "tools/*.py",
         "firmware/*.py"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / line for line in out.splitlines() if line]


def _names_the_store(node):
    """True when `node` is `moy_carts`, `<x>.moy_carts` or `<x>.carts_store`."""
    if isinstance(node, ast.Name):
        return node.id == "moy_carts"
    if isinstance(node, ast.Attribute):
        return node.attr in ("moy_carts", "carts_store")
    return False


def test_no_caller_reaches_a_cart_around_the_interface():
    bad = []
    for path in _production_sources():
        rel = path.relative_to(ROOT).as_posix()
        if rel in _STORE:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and node.attr in _CART_BODIES
                    and _names_the_store(node.value)):
                bad.append("%s:%d %s" % (rel, node.lineno, node.attr))
            elif (isinstance(node, ast.ImportFrom) and node.module
                    and node.module.split(".")[-1] == "moy_carts"):
                bad += ["%s:%d %s" % (rel, node.lineno, a.name)
                        for a in node.names if a.name in _CART_BODIES]
    assert not bad, ("a cart reached around moy_catalogue (use its handle "
                     "calls): " + ", ".join(bad))


def test_the_line_sees_a_caller_that_crosses_it():
    """The guard above is only worth its silence if it can fire."""
    tree = ast.parse("ws.carts_store.load(p)\nmoy_carts.catalogue(r)\n"
                     "host_app.moy_carts.scan(r)\n")
    hits = [n.attr for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and n.attr in _CART_BODIES
            and _names_the_store(n.value)]
    assert sorted(hits) == ["catalogue", "load", "scan"]


def test_the_time_machine_reads_the_journal_and_restores_forward(tmp_path):
    """#136: a file's timeline is its journal entries, each snapshot reads by
    its seq, and a restore publishes an old snapshot as a NEW commit -- the
    history only grows, and the restore is itself undoable."""
    root = str(tmp_path / "carts")
    cat.ensure_dirs(root)
    h = cat.create("Clock", root, src=SRC)["h"]
    main = cat.path(h) + "/main.py"
    texts = [SRC + "# %d\n" % i for i in range(3)]
    for t in texts:
        from runtime import moy_fs
        moy_fs._write_atomic(main, t)
        cat.journal_append(h, "main.py", t)
    tl = cat.journal_list(h, "main.py")
    assert [e["seq"] for e in tl] == [1, 2, 3]
    assert cat.journal_list(h, "sprites.moygfx") == []
    assert [cat.journal_snap(h, e["seq"]) for e in tl] == texts
    assert cat.journal_snap(h, 99) is None
    assert cat.journal_restore(h, 1) == 4
    assert cat.load(h)["src"] == texts[0]
    assert [e["seq"] for e in cat.journal_list(h)] == [1, 2, 3, 4]
    assert cat.journal_undo(h)["files"] == ["main.py"]
    assert cat.load(h)["src"] == texts[2]
    assert cat.journal_restore(h, 99) is None
