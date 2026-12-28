"""What anybody saves while a restore (backup_job.Restore, Settings' Backups
page) is under way is never lost: right before each swap the store must hold
what the before archive took, or nothing where it had nothing. A table of who
writes against when, each against a file the restore replaces and one it only
brings back."""

import json
import os
import zipfile
from pathlib import Path

import pytest
from test_backups_page import _elsewhere, _frames, _open_named, _page, _press, _s, _until
from ws_helpers import build_desktop_ws

from runtime import moy_backup

NEWS = b"saved meanwhile"
CART = {"title": "Mine", "main": "main.py", "runtime": "python"}


def _app(ws, title, over):
    """The app `title` opened over the page, `over` done in it, and closed."""
    ws.open(next(c for c in ws.carts.all if c.get("title") == title))
    _frames(ws, 3)
    over()
    kind = ws.wm.top_kind()
    ws.spine.exit_to_caller()
    if kind in ws.wm.windows and kind != "settings":
        ws.wm.close_window_kind(kind)
    _frames(ws, 1)


def _put(ws, rel):
    p = Path(ws.carts_root).parent / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(NEWS)


def _game(ws, rel):
    _app(ws, "Mine", lambda: _put(ws, rel))


def _paint(ws, rel):
    _app(ws, "Paint", lambda: _put(ws, rel))


def _files_move(ws, rel):
    def over():
        p = Path(ws.carts_root).parent / rel
        (p.parent / "from.txt").write_bytes(NEWS)
        (p.parent / "from.txt").replace(p)
    _app(ws, "Files", over)


def _get_carts(ws, rel):
    """A cart's folder swapped whole, as an install lands (moy_store's adopt)."""
    import moy_fs
    cart = Path(ws.carts_root).parent / rel
    stage = cart.parent.parent / "install" / "new"
    stage.mkdir(parents=True)
    (stage / "manifest.json").write_text(json.dumps(dict(CART, id=cart.stem)))
    (stage / "main.py").write_bytes(NEWS)
    moy_fs._native.adopt(str(stage), str(cart))


def _shell(ws, rel):
    from test_terminal import run
    app = ws.app("terminal")
    app.open()
    app.draw(0)
    p = Path(ws.carts_root).parent / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    run(app, "printf '%s' > %s" % (NEWS.decode(), "/" + rel))
    assert p.read_bytes() == NEWS, "the shell wrote elsewhere"
    app.close_session()


def _browser(ws, rel):
    import moy_sync
    done, errors, _shelf = moy_sync.apply_ops(ws.carts_root, [{"p": rel.split("/", 1)[1], "t": NEWS.decode()}])
    assert done == 1 and not errors, errors


WHO = {"game": (_game, "carts/me.game.moy/pmem.bin"),
       "paint": (_paint, "files/Pictures/art.moyimg"),
       "files": (_files_move, "files/Documents/a.txt"),
       "get_carts": (_get_carts, "carts/me.shop.moy"),
       "shell": (_shell, "files/Documents/b.txt"),
       "service": (_put, "apps/me.game/state"),
       "browser": (_browser, "carts/me.game.moy/notes.txt")}


@pytest.fixture
def store(tmp_path):
    ws = build_desktop_ws(tmp_path)
    base = Path(ws.carts_root).parent
    for cid in ("me.game", "me.shop"):
        d = base / "carts" / (cid + ".moy")
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps(dict(CART, id=cid, title="Mine" if cid == "me.game" else "Shop")))
        (d / "main.py").write_text("def _draw():\n    cls(1)\n")
    for _who, rel in WHO.values():
        if not rel.endswith(".moy"):
            p = base / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"archived")
    ws.carts.rescan()
    _elsewhere(ws)
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    _frames(ws, 1)
    return ws


def _held(path):
    """The bytes at `path`: a cart's are its program's."""
    path = path / "main.py" if path.is_dir() else path
    return path.read_bytes() if path.exists() else None


def _kept(ws, rel):
    """What the before archives hold of `rel`."""
    name = "moybyte/" + rel + ("/main.py" if rel.endswith(".moy") else "")
    out = []
    for z in Path(moy_backup.backups_dir(ws.carts_root)).glob("before-restore-*.zip"):
        with zipfile.ZipFile(z) as f:
            out += [f.read(n) for n in f.namelist() if n == name]
    return out


@pytest.mark.parametrize("had", [True, False], ids=["replaced", "new"])
@pytest.mark.parametrize("when", ["asks", "undo", "swap"])
@pytest.mark.parametrize("who", sorted(WHO))
def test_what_is_saved_meanwhile_is_kept(store, monkeypatch, who, when, had):
    import shutil
    import backups_ui
    ws, (write, rel) = store, WHO[who]
    path = Path(ws.carts_root).parent / rel
    if path.is_dir():
        (path / "main.py").write_text("changed") if had else shutil.rmtree(path)
    elif had:
        path.write_bytes(b"changed")
    else:
        path.unlink()
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("def _draw():\n    cls(2)\n")
    ws.carts.rescan()
    _open_named(ws, "z.zip")
    _until(ws, "found")
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    if when != "asks":
        _press(ws, "all_of_it")
        job = _page(ws).job
        for _ in range(4000):
            if (job.kept is not None) if when == "swap" else (job._job is not None and job._job._out is not None):
                break
            _frames(ws, 1)
        else:
            raise AssertionError("never came to it")
    ws.consent.made("me.game")
    write(ws, rel)
    monkeypatch.setattr(backups_ui, "SLICE_MS", 10 ** 6)
    if when == "asks":
        _press(ws, "all_of_it")
        for _ in range(3000):               # looked at again, and asked about again
            _frames(ws, 1)
            if _s(ws, "view") != "busy":
                break
        if _s(ws, "view") == "found":
            _press(ws, "all_of_it")
    _until(ws, "list")
    assert _held(path) == NEWS or NEWS in _kept(ws, rel), _s(ws, "said")
    for _ in range(3):
        if not _s(ws, "half"):
            break
        _press(ws, "go_on")
        _until(ws, "list")
    assert _s(ws, "half") == "" and _s(ws, "said") in ("Restored.", "")
    assert _held(path) != NEWS and NEWS in _kept(ws, rel), "gone on over it, and no copy kept"


@pytest.mark.parametrize("when", ["undo", "swap"])
def test_a_save_still_in_the_flash_s_log_is_kept(store, monkeypatch, when):
    """A board's game saves into a log (native/moy_store/moy_plog.h), and its
    file has it once that is settled: nothing on the card says it played."""
    import backup_job
    import backups_ui
    ws, rel = store, WHO["game"][1]
    path = Path(ws.carts_root).parent / rel
    path.write_bytes(b"x" * len(NEWS))
    (path.parent / "main.py").write_text("changed")
    log = []

    def settle(at):
        if log and str(path).startswith(str(at)):
            st = path.stat()
            path.write_bytes(log.pop())     # as long, and with no clock as old
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    monkeypatch.setattr(backup_job._store, "pmem_settle", settle)
    _open_named(ws, "z.zip")
    _until(ws, "found")
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    if when == "undo":
        log.append(NEWS)                    # played since the look
    _press(ws, "all_of_it")
    job = _page(ws).job
    while when == "swap" and job.kept is None:
        _frames(ws, 1)
    if when == "swap":
        log.append(NEWS)
    monkeypatch.setattr(backups_ui, "SLICE_MS", 10 ** 6)
    _until(ws, "list")
    if when == "swap":
        assert path.read_bytes() == NEWS and _s(ws, "said") == backups_ui.MEANWHILE
        _press(ws, "go_on")
        _until(ws, "list")
    assert _s(ws, "said") == "Restored." and path.read_bytes() == b"archived" and NEWS in _kept(ws, rel)


def test_a_page_long_without_a_turn_stops_its_restore(store, monkeypatch):
    """Whatever covered it and whether it is known to anyone (`was_opened`):
    a page that draws again after a while asks before it goes on."""
    import backups_ui
    ws = store
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("changed")
    _open_named(ws, "z.zip")
    _until(ws, "found")
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _press(ws, "all_of_it")
    _frames(ws, 3)
    page = _page(ws)
    page._turn -= 1500                      # a slow card's turn is no absence
    _frames(ws, 1)
    assert page.busy()
    page._turn -= 2500
    _frames(ws, 1)
    assert not page.busy() and _s(ws, "said") == backups_ui.AWAY
    assert _s(ws, "half").endswith(" stopped early. Nothing was changed.")


def test_a_game_opened_while_the_page_asks_brings_the_question_back(store):
    """What the person said yes to was looked up before it: the page looks
    again, says what it found and asks again."""
    ws, rel = store, WHO["game"][1]
    path = Path(ws.carts_root).parent / rel
    path.unlink()
    _open_named(ws, "z.zip")
    _until(ws, "found")
    title, first = _s(ws, "title"), _page(ws).job
    ws.consent.made("me.game")
    _game(ws, rel)
    _press(ws, "all_of_it")
    assert first._f is None or first._f.closed, "the first look's archive is still open"
    _until(ws, "found")
    assert _s(ws, "title") == title and path.read_bytes() == NEWS and not _kept(ws, rel)
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and NEWS in _kept(ws, rel)


def test_the_prefs_of_a_replaced_app_are_gone_at_the_next_start_too(store):
    """Another console's cart under the same id reads none of them: not from
    the copy the atomic save keeps beside the file (moy_fs) either."""
    import moy_docs
    ws = store
    root = ws.carts_root
    rows = ws.app_prefs.rows("me.game")
    rows.load(json.dumps({"token": "of the first"}))
    moy_docs.save_prefs_file("me.game", rows.file_view(), root)
    assert "of the first" in str(dict(moy_docs.load_prefs(root)))
    (Path(root) / "me.game.moy" / "main.py").write_text("changed")
    _open_named(ws, "z.zip")
    _until(ws, "found")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored."
    assert ws.app_prefs.rows("me.game").get("token", None) is None
    assert "me.game" not in dict(moy_docs.load_prefs(root))
