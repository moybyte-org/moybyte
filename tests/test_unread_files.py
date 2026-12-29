"""A FILE THAT IS THERE AND WILL NOT READ IS NO EMPTY FILE.

What a person cannot get back is read, changed and written whole: the
settings with their consent records, an app's prefs and keys, the record of
installed carts and of removed ones. One read of each fails here (EACCES, as
a card's error or no memory for the open would), a change is asked meanwhile,
and the file still holds everything after. "No such file" alone starts one
anew. A FOLDER THAT WILL NOT LIST IS NO EMPTY FOLDER either: what deletes,
replaces or copies by what a listing lacks stops there. The paired browsers' file is tests/test_web_signin.py's, the Wi-Fi
networks' tests/test_wifi.py's and tests/test_page_wifi.py's, the store's
readers' tests/test_moy_store.py's.
"""

import contextlib
import os
from pathlib import Path

import pytest

from runtime import moy_carts, moy_docs
from ws_helpers import build_ws

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")


@contextlib.contextmanager
def unread(path):
    """`path` and its backup unreadable for the block."""
    path = Path(path)
    both = [p for p in (path, path.parent / (".%s.moybak" % path.name)) if p.exists()]
    for p in both:
        p.chmod(0)
    try:
        yield
    finally:
        for p in both:
            if p.exists():
                p.chmod(0o600)


@contextlib.contextmanager
def unlisted(folder):
    """The folder there, and neither listed nor looked into for the block, as
    a damaged one on a card is."""
    folder = Path(folder)
    folder.chmod(0)
    try:
        yield
    finally:
        folder.chmod(0o700)


@pytest.fixture
def root(tmp_path):
    r = str(tmp_path / "carts")
    moy_docs.ensure_dirs(r)
    return r


@pytest.mark.parametrize("save", ["now", "behind", "steps"])
def test_the_settings_keep_what_a_failed_read_did_not_give(root, save):
    kept = {"theme": "blocks", "consent": {"app": ["mic"]}, "volume": 3}
    moy_docs.save_system(kept, root)
    path = moy_docs.system_store_path(root)
    before = Path(path).read_bytes()

    def write(rows):
        text = moy_docs.settings_text(rows)
        if save == "now":
            moy_docs.save_system_file(text, root)
        elif save == "behind":
            moy_docs.save_system_behind(text, root)
            assert moy_docs.system_saved(root, True)
        else:
            for _ in moy_docs.save_system_steps(lambda: text, root):
                pass

    with unread(path):
        assert moy_docs.load_system(root) == {}
        moy_docs.mark_setup(root)
        with pytest.raises(OSError):
            write({"volume": 7})
    assert Path(path).read_bytes() == before
    write({"volume": 7})
    assert moy_docs.load_system(root) == dict(kept, volume=7)
    write({"volume": 7})
    assert moy_docs.load_system(root) == {"volume": 7}, "read again, a save is the whole file"


def test_a_console_started_on_unread_settings_saves_its_change_over_none_of_them(tmp_path):
    ws = build_ws(tmp_path)
    ws.system.set("theme", "blocks")
    assert ws.prefs._flush()
    root = ws.carts_root
    path = moy_docs.system_store_path(root)
    had = moy_docs.load_system(root)
    assert had["theme"] == "blocks"
    with unread(path):
        ws.prefs.load()
        assert ws.system.get("theme") is None
        ws.system.set("volume", 2)
        assert not ws.prefs._flush(), "kept to be saved later"
    assert moy_docs._read(path) == moy_docs.settings_text(had)
    ws.system.set("volume", 5)
    assert ws.prefs._flush()
    assert moy_docs.load_system(root) == dict(had, volume=5)


@pytest.mark.parametrize("save", ["now", "behind", "steps", "prefs"])
def test_a_text_lost_on_its_way_to_a_save_leaves_the_file(root, save):
    """A rows file goes by a call of its own alone: an empty text is a save
    that lost it."""
    text = moy_docs.settings_text({"best": 9})
    if save == "prefs":
        path = moy_docs.prefs_path("app", root)
        moy_docs.save_prefs_file("app", text, root)
        write, clear = lambda t: moy_docs.save_prefs_file("app", t, root), lambda: moy_docs.clear_prefs("app", root)
    else:
        path = moy_docs.system_store_path(root)
        moy_docs.save_system_file(text, root)
        write = {"now": lambda t: moy_docs.save_system_file(t, root),
                 "behind": lambda t: moy_docs.save_system_behind(t, root),
                 "steps": lambda t: list(moy_docs.save_system_steps(lambda: t, root))}[save]
        clear = lambda: moy_docs.clear_system(root)
    for lost in ("", b"", memoryview(b"")):
        with pytest.raises(OSError):
            write(lost)
        assert Path(path).read_text() == text
    clear()
    assert not Path(path).exists() and moy_docs.load_system(root) == {} and moy_docs.load_prefs(root) == []


def test_rows_that_were_cleared_take_their_file_with_them(tmp_path):
    ws = build_ws(tmp_path)
    root = ws.carts_root
    rows = ws.app_prefs.rows("me.game")
    rows.set("best", 9)
    path = Path(moy_docs.prefs_path("me.game", root))
    assert path.exists()
    rows.delete("best")
    assert not path.exists() and not rows.dirty()
    ws.system.set("volume", 3)
    assert ws.prefs._flush() and Path(moy_docs.system_store_path(root)).exists()
    for key in list(ws.system.keys()):
        ws.system.delete(key)
    assert ws.prefs._flush() and moy_docs.load_system(root) == {}


def test_an_app_s_prefs_keep_what_a_failed_read_did_not_give(root):
    moy_docs.save_prefs_file("app", moy_docs.settings_text({"best": 9, "name": "Moy"}), root)
    path = moy_docs.prefs_path("app", root)
    before = Path(path).read_bytes()
    with unread(path):
        assert moy_docs.load_prefs(root) == []
        with pytest.raises(OSError):
            moy_docs.save_prefs_file("app", moy_docs.settings_text({"name": "New"}), root)
        with pytest.raises(OSError):
            moy_docs.clear_prefs("app", root)
    assert Path(path).read_bytes() == before
    moy_docs.save_prefs_file("app", moy_docs.settings_text({"name": "New"}), root)
    (_ns, text), = moy_docs.load_prefs(root)
    assert moy_docs.parse_settings(text) == {"best": 9, "name": "New"}


def test_an_app_s_key_is_never_made_anew_over_one_that_will_not_read(root):
    from runtime import app_keys
    mine = app_keys.make(root, "mesh", "node")
    path = Path(app_keys._path(root, "mesh", "node"))
    with unread(path):
        with pytest.raises(OSError):
            app_keys.make(root, "mesh", "node")
    assert app_keys.make(root, "mesh", "node") == mine
    path.rename(str(path) + app_keys.PART)      # a cut between the remove and the rename
    assert app_keys.make(root, "mesh", "node") == mine


def test_the_shelf_s_records_are_never_begun_anew_over_ones_that_will_not_read(root):
    from runtime import cart_index, moy_seed
    cart_index.save_record(root, {"a.moy": {"id": "a"}})
    path = moy_docs._sibling_path(root, cart_index.RECORD_NAME)
    with unread(path):
        with pytest.raises(OSError):
            cart_index.load_record(root)
    assert cart_index.load_record(root) == {"a.moy": {"id": "a"}}
    moy_seed.note_removed(root, "moybyte.sakura_lua.moy")
    before = moy_seed.load_removed(root)
    assert before
    with unread(moy_docs._sibling_path(root, "system/removed")):
        with pytest.raises(OSError):
            moy_seed.note_removed(root, "moybyte.coin_quest.moy")
        assert moy_seed.unremoved([{"title": "Sakura Lua"}], root) == []
    assert moy_seed.load_removed(root) == before
    assert moy_carts.addon_removed(root) is False


def test_the_apps_prefs_are_kept_where_their_folders_would_not_list(root):
    rows = moy_docs.settings_text({"best": 9, "name": "Moy"})
    moy_docs.save_prefs_file("app", rows, root)
    apps = Path(moy_docs.prefs_path("app", root)).parents[1]
    with unlisted(apps):
        assert moy_docs.load_prefs(root) == []
        with pytest.raises(OSError):
            moy_docs.save_prefs_file("app", moy_docs.settings_text({"name": "New"}), root)
    moy_docs.save_prefs_file("app", moy_docs.settings_text({"name": "New"}), root)
    (_ns, text), = moy_docs.load_prefs(root)
    assert moy_docs.parse_settings(text) == {"best": 9, "name": "New"}


def _user_cart(root, name="me.game.moy"):
    cart = Path(root) / name
    (cart / "images").mkdir(parents=True)
    (cart / "manifest.json").write_text('{"id": "me.game", "title": "Game", "type": "game", "runtime": "lua", "main": "main.lua"}')
    (cart / "main.lua").write_text("x = 1")
    (cart / "images" / "a.txt").write_text("art")
    return cart


def _whole_store(root):
    """A store with something in each place, in format 1: its base folder."""
    from runtime import moy_seed
    _user_cart(root)
    old = Path(root) / "moybyte.old.moy"
    old.mkdir()
    (old / "manifest.json").write_text('{"title": "Old", "type": "game", "version": 1}')
    (old / "main.py").write_text("x = 1")
    (old / "pmem.bin").write_bytes(b"save")
    base = Path(root).parent
    (base / "files" / "docs").mkdir(parents=True, exist_ok=True)
    (base / "files" / "docs" / "a.txt").write_text("note")
    (base / "apps" / "x").mkdir(parents=True, exist_ok=True)
    (base / "apps" / "x" / "save").write_text("9")
    moy_docs.save_system({"theme": "blocks", "me.game_best": 9}, root)
    moy_seed._save_store_version(root, 1, moy_seed.RETIRED_GEN)
    return base


PLACES = ["carts/me.game.moy", "carts/me.game.moy/images", "carts/me.game.moy/main.lua",
          "carts/moybyte.old.moy", "files/docs", "apps", "apps/x", "apps/x/save"]


@pytest.mark.parametrize("where", PLACES)
def test_a_backup_says_what_would_not_read_and_replaces_no_whole_one(root, where, capsys):
    from runtime import moy_backup
    from runtime.moy_fs import _native as store
    base = _whole_store(root)
    dest = str(base / "b.zip")
    path, n = moy_backup.archive(root, dest)
    assert path == dest and n >= 8 and capsys.readouterr().out == ""
    before = Path(dest).read_bytes()
    with unlisted(base / where):
        path, short = moy_backup.archive(root, dest)
        if where.startswith("carts/me.game.moy"):
            with pytest.raises(OSError):        # a cart handed on is whole or not at all
                store.pack(root + "/me.game.moy", "me.game.moy", str(base / "c.zip"), False)
    assert path == str(base / "b-partial.zip") and 0 < short < n
    assert "moybyte/" + where in capsys.readouterr().out
    said = (base / "b-partial.txt").read_text()
    assert said.startswith("This backup is not whole.") and "b-partial.zip does not have" in said
    assert "\n  %s\n" % where in said, said
    assert Path(dest).read_bytes() == before
    assert not [p for p in base.iterdir() if p.suffix == ".part"]
    if where.startswith("carts/me.game.moy"):
        assert store.pack(root + "/me.game.moy", "me.game.moy", str(base / "c.zip"), False) == 3


def _start(root, seed):
    """What a console's start does with its store (boot_carts._attempt): the
    shelf's names, and the files the start wrote or took away."""
    from runtime import cart_index, moy_catalogue
    base = Path(root).parent

    def files():
        out = {}
        for d, _dirs, names in os.walk(base):
            for n in names:
                p = os.path.join(d, n)
                with contextlib.suppress(OSError):
                    out[os.path.relpath(p, base)] = (os.stat(p).st_mtime_ns, os.path.getsize(p))
        return out

    had = files()
    moy_carts.ensure_dirs(root)
    moy_carts.sweep_store(root, seed)
    shelf = moy_catalogue.seed(seed, root, moy_catalogue.catalogue(root))
    moy_carts.load_system(root)
    moy_carts.load_prefs(root)
    cart_index.recover(root)
    now = files()
    return sorted(os.path.basename(e["path"]) for e in shelf), \
        sorted(f for f in set(had) | set(now) if had.get(f) != now.get(f))


SEED = [{"title": "Star", "type": "game", "src": "def _draw(): pass", "cfg": {}, "version": 1}]


@pytest.mark.parametrize("where", PLACES + ["install", "install/a.moy.gone", "carts/moybyte.star.moy"])
def test_a_console_whose_folder_stays_damaged_starts_the_same_each_time(root, where, capsys):
    """The first start steps the store's format with an export that says what
    it lacks; the next ones find nothing to do. The rest of the shelf and the
    settings are there each time, and nothing the damaged folder holds goes."""
    from runtime import moy_seed
    base = _whole_store(root)
    gone = base / "install" / "a.moy.gone"
    gone.mkdir(parents=True)
    (gone / "main.lua").write_text("x")
    with unlisted(gone):
        _start(root, SEED)                  # a console that has started before
    moy_seed._save_store_version(root, 1, moy_seed.RETIRED_GEN)
    hurt = base / where
    inside = sorted(p.name for p in hurt.iterdir()) if hurt.is_dir() else None
    with unlisted(hurt):
        shelf, _wrote = _start(root, SEED)
        assert moy_seed.load_store_version(root)[0] == moy_seed.STORE_FORMAT
        assert "moybyte.star.moy" in shelf or where == "carts/moybyte.star.moy"
        assert "me.game.moy" in shelf or where in ("carts/me.game.moy", "carts/me.game.moy/main.lua")
        assert moy_docs.load_system(root)["theme"] == "blocks"
        capsys.readouterr()
        for _ in range(3):
            again, wrote = _start(root, SEED)
            assert again == shelf and wrote == [], "a start with nothing to do wrote"
        said = capsys.readouterr().out.splitlines()
        assert len(said) <= 3, "one line a start: %r" % (said,)
    if inside is not None and hurt not in (gone, gone.parent):
        assert sorted(p.name for p in hurt.iterdir()) == inside


def test_a_carts_folder_that_will_not_list_is_neither_stepped_nor_archived(root):
    from runtime import moy_seed
    base = _whole_store(root)
    (base / "installed.json").write_text('{"version": 1, "carts": {"me.game.moy": {"id": "me.game"}}}')
    had = (base / "installed.json").read_text()
    with unlisted(root):
        for _ in range(2):
            assert moy_seed.sweep_store(root) == 0
            assert moy_seed.load_store_version(root)[0] == 1
    assert not list(base.rglob("*.zip")) and (base / "installed.json").read_text() == had
    moy_seed.sweep_store(root)
    assert moy_seed.load_store_version(root)[0] == moy_seed.STORE_FORMAT


def test_a_folder_that_is_not_there_is_an_empty_one(tmp_path, capsys):
    """A fresh store has none of its folders: nothing raises, nothing is said."""
    from runtime import cart_index, moy_backup, moy_seed
    root = str(tmp_path / "new" / "carts")
    (tmp_path / "new").mkdir()
    assert moy_seed.keep_record(root, {}) == 0 and cart_index.recover(root) == 0
    assert moy_docs.load_prefs(root) == [] and moy_carts.trash_list(root) == []
    moy_carts.empty_trash(root)
    assert moy_backup.members(root) == ["backup.json", "store.ver", "apps", "installed.json"]
    assert moy_backup.archive(root, str(tmp_path / "e.zip"))[0] == str(tmp_path / "e.zip")
    shelf, _wrote = _start(root, SEED)
    assert shelf == ["moybyte.star.moy"]
    assert capsys.readouterr().out == ""
    assert _start(root, SEED) == (shelf, [])
    assert not list(tmp_path.rglob("*partial*"))


def test_an_old_copy_comes_back_only_where_its_cart_is_gone(root):
    """`install/`'s `.old` is put back for a cart that is not there, and never
    for one a lookup could not reach."""
    from runtime import cart_index
    cart = _user_cart(root)
    old = Path(cart_index.stage_root(root)) / "me.game.moy.old"
    old.mkdir(parents=True)
    (old / "main.lua").write_text("x = 0")
    with unlisted(root):
        cart_index.recover(root)
    assert (old / "main.lua").exists() and (cart / "main.lua").read_text() == "x = 1"
    cart_index.recover(root)
    assert not old.exists() and (cart / "main.lua").read_text() == "x = 1"


def test_a_scan_that_missed_a_cart_drops_no_record_of_it(root):
    from runtime import cart_index, moy_seed
    _user_cart(root)
    rec = {"me.game.moy": {"id": "me.game"}, "me.away.moy": {"id": "me.away"}}
    cart_index.save_record(root, rec)
    with unlisted(root):                    # a card's root that will not read: the scan finds none
        assert moy_seed.keep_record(root, {}) == 0
    install = Path(cart_index.stage_root(root))
    install.mkdir(exist_ok=True)
    with unlisted(install):
        assert moy_seed.keep_record(root, {}) == 0
    assert cart_index.load_record(root) == rec
    assert moy_seed.keep_record(root, {}) == 1, "the folder that is gone"
    assert cart_index.load_record(root) == {"me.game.moy": rec["me.game.moy"]}


def test_a_seed_leaves_a_cart_it_could_not_read(root):
    """A manifest that would not read is no seed the power cut: the saves
    beside it stay. One that is not there is."""
    from runtime.moy_fs import _native as store
    cart = Path(root) / "moybyte.old.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text('{"title": "Old", "type": "game", "version": 1}')
    (cart / "pmem.bin").write_bytes(b"save")
    with unread(cart / "manifest.json"):
        assert not store.seed_room(str(cart), 9)
    with unlisted(cart):
        assert not store.seed_room(str(cart), 9)
    with unlisted(root):
        assert not store.seed_room(str(cart), 9)
    assert (cart / "pmem.bin").read_bytes() == b"save"
    assert store.seed_room(str(cart), 9) and (cart / "pmem.bin").read_bytes() == b"save"
    (cart / "manifest.json").unlink()
    assert store.seed_room(str(cart), 9) and not cart.exists()


def test_a_page_deletes_nothing_on_the_board_for_a_folder_it_could_not_list(tmp_path):
    from test_moy_sync import _Page
    p = _Page(tmp_path, {"Roms/a.bin": b"a", "Documents/a.md": b"a", "Documents/b.md": b"b"})
    whole = p.on_board()
    for where in ("Documents", "."):
        with unlisted(p.here / where):
            p.push()
        assert p.on_board() == whole
    p.push()
    assert p.on_board() == whole
    (p.here / "Documents/b.md").unlink()
    p.push()
    assert sorted(p.on_board()) == ["Documents/a.md", "Roms/a.bin"]


def test_a_cart_writes_over_no_file_it_could_not_list(tmp_path):
    """moy_files.h: a cart whose written files would not list is told of none
    of them, so what it writes "anew" would go over its own save."""
    moy_play = pytest.importorskip("runtime.moy_play")
    cart = tmp_path / "carts" / "game.moy"
    cart.mkdir(parents=True)
    c = moy_play.Files(str(cart))
    assert c.write(b"save", b"level 9") == 0
    c.close()
    written = tmp_path / "apps" / "game"
    with unlisted(written):
        c = moy_play.Files(str(cart))
    assert c.write(b"save", b"level 1") != 0
    c.close()
    assert (written / "save").read_bytes() == b"level 9"
    c = moy_play.Files(str(cart))
    assert c.write(b"save", b"level 10") == 0
    c.close()
    assert (written / "save").read_bytes() == b"level 10"


def test_the_trash_drops_nothing_while_a_folder_of_it_will_not_list(root):
    """Which items are the oldest is not known: `prune_trash` says so, and a
    delete lands with nothing dropped for it."""
    for i in range(4):
        moy_carts.save_file("drawings", "d%d" % i, "x", root)
        moy_carts.delete_file("drawings", "d%d" % i, root)
    moy_carts.save_file("docs", "a", "x", root)
    moy_carts.delete_file("docs", "a", root)
    had = moy_carts.trash_list(root)
    assert len(had) == 5
    trash = Path(root).parent / "files" / ".Trash"
    with unlisted(trash / "docs"):
        with pytest.raises(OSError):
            moy_carts.prune_trash(root, keep=2)
        with pytest.raises(OSError):
            moy_carts.empty_trash(root)
    assert moy_carts.trash_list(root) == had
    moy_carts.prune_trash(root, keep=2)
    assert moy_carts.trash_list(root) == had[:2]


def test_a_store_that_will_not_list_is_no_empty_store_to_a_page(tmp_path):
    """A page seeds itself from the pull: a root there and unread answers 503,
    where a root that is not there is an empty one."""
    import json
    wh = pytest.importorskip("moy_webhost")
    carts = tmp_path / "carts"
    _user_cart(str(carts))

    def pull():
        return wh.WebHost(str(carts)).handle_http("GET", "/carts.json", b"")

    with unlisted(carts):
        assert pull().split(b"\r\n", 1)[0].endswith(b" 503 Service Unavailable")
    assert b"200 OK" in pull() and b"main.lua" in pull()
    with unlisted(carts / "me.game.moy"):
        assert b'"me.game.moy":null' in pull(), "a folder that would not list, by its name"
    assert json.dumps({}).encode() in wh.WebHost(str(tmp_path / "none")).handle_http(
        "GET", "/carts.json", b"")


def test_the_browser_s_error_numbers_become_the_store_s():
    """emscripten numbers its errors its own way (ENOENT is 44): each the
    store names is translated where it comes in (`px_err`), or a browser
    takes every file never written for one that will not read, and saves
    nothing."""
    import re
    root = Path(__file__).resolve().parents[1] / "native" / "moy_store"
    named = set(re.findall(r"^#define MOY_(E[A-Z]+) \d+$", (root / "moy_vol.h").read_text(), re.M))
    text = (root / "moy_vol.c").read_text()
    body = text[text.index("static int px_err(void) {"):]
    body = body[:body.index("\n}\n")]
    assert "ENOENT" in named
    assert set(re.findall(r"case (E[A-Z]+): return MOY_\1;", body)) == named
