"""The store is one body (docs/history/refactor_2026-11.md, phase 13): native/moy_store
on every tier, CPython included (runtime/host/moy_store_binding.py).

  * no module under runtime/carts defines a body for a function the C store
    exports: a def named after one of its rows (or the name runtime/carts'
    store modules call it by) only calls the row;
  * the trial's store (tests/fixtures/store_trial/, STORE_FORMAT 1) opens on
    the current tree, changed by the steps of the formats after it alone (2:
    the apps' prefs leave system/settings for their own folders), and a
    format step goes through the one door with the export before it and the
    warm bar after it;
  * the door's export holds the kid's work, thumbnails aside;
  * a folder copied from another board (#127) drops the rows bound to that
    board and keeps the rest, the same board keeps everything for one small
    read, and the shelf's record is held to the cart folders.
"""

import ast
import json
import os
import shutil
from pathlib import Path

import pytest

from runtime import moy_backup, moy_carts, moy_seed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURE = os.path.join(HERE, "fixtures", "store_trial")

body = """def _draw():
    cls(1)
"""
ROSTER = [{"title": "Bench", "type": "game", "src": body, "cfg": {"speed": 2},
           "edit": [], "version": 3},
          {"title": "Untouched", "type": "game", "src": body, "cfg": {}, "edit": [],
           "version": 1}]


def _rows():
    """Every row of the C store's face, whichever tiers carry it."""
    with open(os.path.join(ROOT, "native", "moy_store", "face.json")) as f:
        rows = json.load(f)["moy_store"]["rows"]
    return {r["py"].split("(")[0] for r in rows}


def _aliases(tree):
    """The names a module binds the C store to: `import moy_store as x`,
    `from moy_fs import _native as x`."""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.asname or a.name for a in n.names if a.name == "moy_store"}
        elif isinstance(n, ast.ImportFrom) and n.module == "moy_fs":
            out |= {a.asname or a.name for a in n.names if a.name == "_native"}
    return out


def _names_alias(node, alias):
    return any(isinstance(x, ast.Name) and x.id in alias for x in ast.walk(node))


def _fallback(node, alias):
    """`if <store> ...:`, or a try over the store that catches its absence."""
    if isinstance(node, ast.If):
        return _names_alias(node.test, alias)
    if isinstance(node, ast.Try):
        absent = any(isinstance(x, ast.Name) and x.id in ("ImportError", "AttributeError")
                     for h in node.handlers if h.type is not None for x in ast.walk(h.type))
        return absent and any(_names_alias(b, alias) for b in node.body)
    return False


def test_no_store_module_keeps_a_body_of_a_row_the_c_exports():
    """A twin is a def that reaches a row through the store AND branches on
    whether the store is there, a name bound to a row that is also def'd, or a
    hasattr gate on a row: none is left for any row of the store's face."""
    rows = _rows()
    bodies = []
    folder = os.path.dirname(os.path.abspath(moy_seed.__file__))
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".py"):
            continue
        with open(os.path.join(folder, f)) as fh:
            tree = ast.parse(fh.read())
        alias = _aliases(tree)
        bound, defs = set(), set()
        for n in tree.body:
            if isinstance(n, ast.FunctionDef):
                defs.add(n.name)
            elif (isinstance(n, ast.Assign) and isinstance(n.value, ast.Attribute)
                  and isinstance(n.value.value, ast.Name) and n.value.value.id in alias
                  and n.value.attr in rows):
                bound |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        bodies += ["%s: %s" % (f, n) for n in sorted(bound & defs)]
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            reaches = any(isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name)
                          and c.value.id in alias and c.attr in rows for c in ast.walk(fn))
            fallback = any(_fallback(b, alias) for b in ast.walk(fn))
            if reaches and fallback:
                bodies.append("%s: %s" % (f, fn.name))
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                    and n.func.id == "hasattr" and len(n.args) == 2
                    and isinstance(n.args[0], ast.Name) and n.args[0].id in alias
                    and isinstance(n.args[1], ast.Constant) and n.args[1].value in rows):
                bodies.append("%s: hasattr(%s)" % (f, n.args[1].value))
    assert bodies == [], "a body of a row the C store exports: %s" % bodies


# A name runtime/carts keeps for what a row computes: its def is the row's call
# and nothing else. `slug` stays a body of its own, since callers name a
# slug without the folder around it and the C has no row for one.
FRONTS = {"cart_folder": "folder"}


def test_a_name_kept_for_a_row_is_the_call_of_that_row():
    """`cart_folder` computes what the store's `folder` row computes: the def
    returns that row's call, whether or not some other body recomputes it."""
    rows = _rows()
    folder = os.path.dirname(os.path.abspath(moy_seed.__file__))
    found, bad = set(), []
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".py"):
            continue
        with open(os.path.join(folder, f)) as fh:
            tree = ast.parse(fh.read())
        alias = _aliases(tree)
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef) or fn.name not in FRONTS:
                continue
            found.add(fn.name)
            row = FRONTS[fn.name]
            assert row in rows
            body = [n for n in fn.body
                    if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
            call = body[0].value if len(body) == 1 and isinstance(body[0], ast.Return) else None
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id in alias and call.func.attr == row):
                bad.append("%s: %s" % (f, fn.name))
    assert found == set(FRONTS), "a front the test names is gone: %s" % (set(FRONTS) - found)
    assert bad == [], "a body of a row the C store exports: %s" % bad


def _tree(base, skip_thumbs=False):
    out = {}
    for d, dirs, files in os.walk(base):
        if skip_thumbs:
            dirs[:] = [x for x in dirs if x != "thumbs"]
        for n in files:
            p = os.path.join(d, n)
            with open(p, "rb") as f:
                out[os.path.relpath(p, base)] = f.read()
    return out


@pytest.fixture
def trial(tmp_path):
    base = str(tmp_path / "moybyte")
    shutil.copytree(FIXTURE, base)
    return base


SETTINGS = "system/settings"
PREFS = {"apps/local.my_game/%prefs": b"best = 12\n",
         "apps/moybyte.achievements/%prefs":
             b'badges = {"system": {"name": "Moybyte", "found": {"first_open": '
             b'[20261115, "First steps", "star", "Open a cart"]}}}\n',
         "apps/moybyte.bench/%prefs": b"speed = 2.5\n",
         "apps/paint/%prefs": b'doc = "sun"\ndoc_kind = "drawings"\n'}


def test_the_trial_store_opens_changed_by_its_steps_alone(trial):
    root = trial + "/carts"
    before = _tree(trial)
    assert moy_seed.load_store_version(root)[0] == 1 and moy_seed.STORE_FORMAT == 2
    moy_carts.ensure_dirs(root)
    moy_seed.sweep_store(root, ROSTER)
    moy_seed.seed_builtins(ROSTER, root)
    shelf = {c["title"] for c in moy_carts.catalogue(root)}
    assert shelf >= {"My Game", "Bench", "Untouched"}
    after = _tree(trial)
    after.pop(".publish", None)
    for k in [k for k in after if k.endswith(".moybak")]:
        after.pop(k)                    # each crash-safe write's backup
    assert after.pop("store.ver").split()[:2] == [b"moystore", b"2"]
    before.pop("store.ver")
    # the export the door wrote before the step, in the user files
    assert [k for k in after if k not in before and k.endswith(".zip")] == [
        moy_backup.backups_dir(root)[len(trial) + 1:] + "/moybyte-format-1.zip"]
    for k in [k for k in after if k.endswith(".zip")]:
        after.pop(k)
    # 1 -> 2: each app's prefs rows in its own folder, the settings keep the rest
    assert {k: after.pop(k) for k in PREFS} == PREFS
    assert after.pop(SETTINGS) == b'brightness = 7\ntheme = "blocks"\n'
    before.pop(SETTINGS)
    assert after == before
    assert "# edited" in moy_carts.load(root + "/moybyte.bench.moy")["src"]


def test_the_app_prefs_step_runs_again_whole_after_a_power_loss(trial, monkeypatch):
    """The step writes every prefs file before the settings lose their rows:
    stopped between the two, the next boot moves the same rows again."""
    root = trial + "/carts"
    from runtime import moy_docs
    real = moy_docs.save_system_file

    def lost(*a):
        raise OSError(5, "power")
    monkeypatch.setattr(moy_docs, "save_system_file", lost)
    with pytest.raises(OSError):
        moy_seed.step_app_prefs(root)
    monkeypatch.setattr(moy_docs, "save_system_file", real)
    moy_seed.sweep_store(root, ROSTER)
    tree = _tree(trial)
    assert {k: tree[k] for k in PREFS} == PREFS
    assert tree[SETTINGS] == b'brightness = 7\ntheme = "blocks"\n'


def test_a_prefs_row_is_its_apps_by_the_longest_namespace(trial):
    spaces = moy_seed.app_namespaces(trial + "/carts")
    assert {"paint", "music", "local.my_game", "moybyte.bench"} <= spaces
    got = {k: moy_seed._prefs_ns(k, spaces | {"moymesh", "moy"}) for k in (
        "moymesh_log", "moy_x", "paint_doc", "moybyte.gone_hiscore", "theme", "service_run",
        "paint_", "music")}
    assert got == {"moymesh_log": "moymesh", "moy_x": "moy", "paint_doc": "paint",
                   "moybyte.gone_hiscore": "moybyte.gone", "theme": None,
                   "service_run": None, "paint_": None, "music": None}


def test_a_format_step_goes_through_the_door_after_the_export(trial, monkeypatch):
    root = trial + "/carts"
    seen = []

    def step(r):
        backups = os.listdir(moy_backup.backups_dir(r))
        seen.append((r, backups))
        with open(r + "/moybyte.bench.moy/stepped", "w") as f:
            f.write("2")

    monkeypatch.setattr(moy_seed, "STORE_FORMAT", 3)
    monkeypatch.setitem(moy_seed.FORMAT_STEPS, 2, step)
    moy_seed.sweep_store(root, ROSTER)
    assert seen == [(root, ["moybyte-format-1.zip"])]
    assert moy_seed.load_store_version(root) == (3, moy_seed.RETIRED_GEN)
    # The bar: a warm store's door is one small read.
    reads = []
    real = moy_seed._read

    def counted(p):
        reads.append(p)
        return real(p)
    monkeypatch.setattr(moy_seed, "_read", counted)
    assert moy_seed.sweep_store(root, ROSTER) == 0
    assert reads == [moy_seed.store_version_path(root)]


def test_an_export_that_cannot_be_written_runs_no_step(trial, monkeypatch):
    root = trial + "/carts"
    monkeypatch.setitem(moy_seed.FORMAT_STEPS, 1, lambda r: pytest.fail("stepped"))

    def full(r, fmt):
        raise OSError(28, "full")
    assert moy_seed.sweep_store(root, ROSTER, export=full) == 0
    assert moy_seed.load_store_version(root)[0] == 1


def test_a_newer_stores_stamp_is_left_alone(trial):
    root = trial + "/carts"
    with open(moy_seed.store_version_path(root), "w") as f:
        f.write("moystore 9 1\n")
    assert moy_seed.sweep_store(root, ROSTER) == 0
    assert moy_seed.load_store_version(root) == (9, 1)


@pytest.mark.parametrize("line", ("", "8", "moystore 1\n", "moystore 1 8", "moystore x 8\n",
                                  "moystore 0 8\n", "moystore 1 8 9\n"))
def test_a_stamp_the_reader_does_not_read_is_no_stamp(tmp_path, line):
    root = str(tmp_path / "carts")
    os.makedirs(root)
    with open(moy_seed.store_version_path(root), "w") as f:
        f.write(line)
    assert moy_seed.load_store_version(root) is None


def test_the_doors_export_holds_the_kids_work(trial):
    import zipfile
    root = trial + "/carts"
    thumbs = root + "/local.my_game.moy/thumbs"
    os.makedirs(thumbs)
    with open(thumbs + "/t.mct", "wb") as f:
        f.write(b"thumb")
    path, n = moy_backup.archive(root)
    assert path == moy_backup.backups_dir(root) + "/" + moy_backup.NAME and n > 0
    assert moy_backup.members(root)[:2] == ["backup.json", "store.ver"]
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        man = json.loads(z.read("moybyte/backup.json"))
    assert man["store"] == 1 and man["carts"] == "carts"      # the trial's stamp
    assert "moybyte/carts/local.my_game.moy/journal/journal.jsonl" in names
    assert "moybyte/carts/moybyte.bench.moy/pmem.bin" in names
    assert not any("/thumbs/" in m or "moybyte.untouched.moy" in m for m in names)


# -- the board stamp (#127): a folder copied onto another board ------------------

ME, THEM = "a0b1c2d3e4f5", "0f1e2d3c4b5a"


def _board_folder(trial, stamp):
    """The trial's store as a whole console folder: settings with the crash
    guard's ledgers among portable rows, the paired browsers, the SSH host
    key, the sign-in and WiFi, and a board stamp (None: none)."""
    root = trial + "/carts"
    moy_carts.save_system({"theme": "night", "volume": 4,
                           "app_guard": {"broken": ["local.x"]},
                           "wallpaper_guard": {"open": "moybyte.w"}}, root)
    for name, text in (("webkeys", "moy-webkeys 1 " + "ab" * 16 + "\n"),
                       (".webkeys.moybak", "#moyfs1 1 1\nx"),
                       ("ssh_host_key", "key"), ("password", "$moy2$x"),
                       ("authorized_keys", "ssh-ed25519 AAAA kid")):
        with open(trial + "/system/" + name, "w") as f:
            f.write(text)
    with open(trial + "/wifi.json", "w") as f:
        f.write('{"home": "secret"}')
    if stamp is not None:
        with open(moy_seed.board_stamp_path(root), "w") as f:
            f.write("moyboard %s\n" % stamp)
    return root


def test_another_boards_folder_drops_exactly_the_device_rows(trial):
    root = _board_folder(trial, THEM)
    before = _tree(trial)
    moy_seed.sweep_store(root, ROSTER, board=ME)
    after = _tree(trial)
    gone = {k for k in before if k not in after}
    assert gone == {"system/webkeys", "system/.webkeys.moybak", "system/ssh_host_key"}
    rows = moy_carts.load_system(root)
    assert rows == {"theme": "night", "volume": 4}
    assert after[moy_seed.BOARD_STAMP_NAME] == b"moyboard %s\n" % ME.encode()
    for kept in ("system/password", "system/authorized_keys", "wifi.json",
                 "carts/moybyte.bench.moy/pmem.bin", "apps/local.my_game/save"):
        assert after[kept] == before[kept]


def test_the_same_boards_folder_keeps_them_for_one_small_read(trial, monkeypatch):
    root = _board_folder(trial, ME)
    moy_seed.sweep_store(root, ROSTER, board=ME)        # the generation's sweep, once
    before = _tree(trial)
    reads = []
    real = moy_seed._read

    def counted(p):
        reads.append(p)
        return real(p)
    monkeypatch.setattr(moy_seed, "_read", counted)
    assert moy_seed.sweep_store(root, ROSTER, board=ME) == 0
    assert reads == [moy_seed.store_version_path(root), moy_seed.board_stamp_path(root)]
    assert _tree(trial) == before


def test_a_folder_with_no_stamp_is_this_boards(trial):
    root = _board_folder(trial, None)
    moy_seed.sweep_store(root, ROSTER, board=ME)
    assert moy_carts.load_system(root)["app_guard"] == {"broken": ["local.x"]}
    assert os.path.exists(trial + "/system/ssh_host_key")
    with open(moy_seed.board_stamp_path(root)) as f:
        assert f.read() == "moyboard %s\n" % ME


def test_a_tier_with_no_board_id_keeps_no_stamp(trial):
    root = _board_folder(trial, THEM)
    moy_seed.sweep_store(root, ROSTER)          # CPython: no machine.unique_id
    assert moy_seed.board_id() is None
    assert os.path.exists(trial + "/system/ssh_host_key")
    assert "app_guard" in moy_carts.load_system(root)


def _record(root, folders):
    rec = {f: {"id": f[:-4], "index": "https://x/index.json", "name": f, "version": 2,
               "module": None, "files": {"main.lua": "00"}} for f in folders}
    moy_carts._write_sibling(root, "installed.json", json.dumps({"version": 1, "carts": rec}))


def test_the_record_is_held_to_the_cart_folders(trial):
    from runtime import cart_index
    root = trial + "/carts"
    _record(root, ["local.my_game.moy", "local.gone.moy"])
    assert moy_seed.keep_record(root, ["local.my_game.moy", "moybyte.bench.moy"]) == 1
    assert sorted(cart_index.load_record(root)) == ["local.my_game.moy"]
    assert moy_seed.keep_record(root, ["local.my_game.moy"]) == 0
    assert cart_index.find_installed(root, "local.gone") is None


def test_the_record_waits_for_an_unfinished_install(trial):
    from runtime import cart_index
    root = trial + "/carts"
    _record(root, ["local.my_game.moy", "local.gone.moy"])
    os.makedirs(trial + "/install/local.gone.moy.old")
    assert moy_seed.keep_record(root, ["local.my_game.moy"]) == 0
    assert "local.gone.moy" in cart_index.load_record(root)


def test_the_boots_seed_holds_the_record(trial):
    from runtime import cart_index, moy_catalogue
    root = trial + "/carts"
    _record(root, ["local.my_game.moy", "local.gone.moy"])
    moy_catalogue.seed(ROSTER, root, moy_catalogue.catalogue(root))
    assert sorted(cart_index.load_record(root)) == ["local.my_game.moy"]


VM = r'''
import sys
sys.path.insert(0, @RUNTIME@)
import moy_backup, moy_seed, moy_docs
root = @BASE@ + "/carts"
path, n = moy_backup.archive(root)
print("archive", path[len(@BASE@):], n)
print("dropped", moy_seed.stamp_board(root, @ME@))
print("rows", sorted(moy_docs.load_system(root)))
print("again", moy_seed.stamp_board(root, @ME@))
'''


def test_the_export_and_the_stamp_run_on_the_boards_vm(trial):
    """MicroPython writes the door's export and checks the board stamp as
    CPython does."""
    import subprocess
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_store", why="the store's door on the VM a board runs")
    _board_folder(trial, THEM)
    script = (VM.replace("@RUNTIME@", repr(runtime_tree())).replace("@BASE@", repr(trial))
              .replace("@ME@", repr(ME)))
    out = subprocess.run([exe, "-c", script], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    # 19: the trial's `<name>.bak` files, an older store's backups, travel as
    # the files they now are (moy_fs.h's THE BACKUP IS THE STORE'S)
    assert out.stdout.split("\n")[:4] == [
        "archive /files/Backups/moybyte-backup.zip 19", "dropped True",
        "rows ['theme', 'volume']", "again False"]
    assert not os.path.exists(trial + "/system/ssh_host_key")


def test_the_door_s_export_and_steps_see_a_cart_a_cut_left_aside(trial):
    """An update that lands on a store whose last install the power cut: the
    cart waits in install/ for its place, and is in it before the door."""
    import zipfile
    from runtime import moy_catalogue
    from runtime.boot_carts import BootCarts

    class Boot(BootCarts):
        def say(self, text):
            print(text)

    root = trial + "/carts"
    base = Path(trial)
    d = base / "install" / "kid.maze.moy.old"
    d.mkdir(parents=True)
    d.joinpath("manifest.json").write_text('{"title": "Maze", "id": "kid.maze", "main": "main.py"}')
    d.joinpath("main.py").write_text("x = 1\n")
    Boot()._try_store(moy_catalogue, [], root, None, "flash")
    zips = list(base.rglob("*.zip"))
    assert len(zips) == 1 and any("kid.maze.moy/main.py" in n for n in zipfile.ZipFile(zips[0]).namelist())
