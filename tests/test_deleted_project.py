"""A project deleted while the Editor holds it: nothing of it is written into
the cart that comes to stand in its folder, whichever tab, run or file door
holds it (`CartManager.writable`). Deleted by the person, its Editor closes; by
a sync, it stays and says that it can't save; and one the card only failed to
read for a moment is saved as soon as it reads again. A deleted game that plays
on keeps its save to itself."""

import hashlib
import json
import shutil
import struct
from pathlib import Path

import pytest

import test_undo_everywhere as U
from runtime import moy_carts, moy_catalogue, open_guard
from ws_helpers import make_drv, no_unlock_banner


def _bytes(folder):
    return {str(f.relative_to(folder)): hashlib.md5(f.read_bytes()).hexdigest()
            for f in sorted(Path(folder).rglob("*")) if f.is_file()}


def _another(path, copy):
    """Another cart in folder `path`, as an install or a new game makes it."""
    shutil.copytree(copy, path)
    (Path(path) / "NOTES.txt").write_text("another cart")


def _open(tmp, kind):
    tab, base, change, more = U.KINDS[kind]
    ws = U._open(tmp, base, tab)
    no_unlock_banner(ws)
    path = ws.cart["path"]
    shutil.copytree(path, tmp / "copy")
    return ws, path, change, more


@pytest.mark.parametrize("kind", U.KINDS)
def test_nothing_is_saved_into_the_cart_that_took_its_folder(tmp_path, kind):
    ws, path, change, more = _open(tmp_path, kind)
    more(ws)
    shutil.rmtree(path)                         # a browser deleted it
    ws.carts.synced([Path(path).name])
    assert ws.cart["gone"] and ws.spine.editor_holds(), "the Editor stays"
    assert ws.notice_up is not None and "deleted" in str(ws.notice_up)
    change(ws)
    _another(path, tmp_path / "copy")
    ws.carts.synced([Path(path).name])
    new = next(c for c in ws.carts.all if c["path"] == path)
    was = _bytes(path)
    U._idle(ws)
    p = ws.run.project
    for verb in (p.commit_flags, p.finish_code, lambda: p.commit_image("bg", "x"),
                 lambda: p.drop_scene("main"), lambda: p.commit_manifest("Mine", "me")):
        try:
            verb()
        except OSError:
            pass
    U._save(ws)
    ws.open_in_editor(new)
    U._frames(ws, 4)
    assert _bytes(path) == was
    assert not ws.cart.get("gone") and ws.carts.writable(ws.cart)


@pytest.mark.parametrize("kind", U.KINDS)
def test_a_card_that_did_not_answer_for_a_moment_loses_nothing(tmp_path, monkeypatch, kind):
    ws, path, change, _more = _open(tmp_path, kind)
    was, h, entry = U._holds(ws), ws.cart["h"], moy_carts.entry
    monkeypatch.setattr(moy_carts, "entry", lambda p: None if p == path else entry(p))
    ws.carts.rescan([path])
    assert not moy_catalogue.valid(h) and not ws.cart.get("gone")
    assert all(c["path"] != path for c in ws.carts.all), "the shelf has lost it"
    change(ws)
    U._save(ws)
    assert not ws.cart.get("gone") and ws.spine.editor_holds()
    monkeypatch.setattr(moy_carts, "entry", entry)
    U._idle(ws)
    U._save(ws)
    assert ws.carts.writable(ws.cart) and ws.cart["h"] != h
    assert U._holds(ws) != was, "the change is on the card"
    assert ws.history.can_both()[0]


def test_an_undo_taken_back_goes_to_the_card_that_reads_again(tmp_path, monkeypatch):
    ws, path, change, _more = _open(tmp_path, "code")
    was = U._holds(ws)
    change(ws)
    U._save(ws)
    assert ws.history.undo()
    entry = moy_carts.entry
    monkeypatch.setattr(moy_carts, "entry", lambda p: None if p == path else entry(p))
    ws.carts.rescan([path])
    monkeypatch.setattr(moy_carts, "entry", entry)
    ws.carts.rescan([path])
    U._save(ws)
    assert U._holds(ws) == was


def _console(tmp_path, windowed):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600), windowed=windowed,
                                    panel_diagonal_in=7.0)
    no_unlock_banner(ws)
    return ws, make_drv(ws)


@pytest.mark.parametrize("how", ["desk", "console", "parked", "handheld"])
def test_deleted_by_the_person_its_editor_closes(tmp_path, how):
    ws, drv = _console(tmp_path, how != "handheld")
    a, b = ws.carts.new("python"), ws.carts.new("python")
    if how == "console":
        ws.home.open_library()
    ws.open_in_editor(b)
    U._frames(ws, 3)
    ws.text.set_menu_view("code")
    drv.type_char(ord("Q"))
    U._frames(ws, 2)
    if how == "parked":
        ws.home.open_library()
        U._frames(ws, 3)
        assert ws.wm.is_parked("menu")
    ws.carts.delete(b)
    U._frames(ws, 4)
    assert not ws.spine.editor_holds()
    c = ws.carts.new("python")
    assert c["path"] == b["path"], "the name is free again"
    was = _bytes(c["path"])
    if how == "parked":
        ws.home.open_desk()
        U._frames(ws, 3)
        assert not ws.wm.stack.has("menu")
    ws.open_in_editor(c)
    U._frames(ws, 3)
    assert _bytes(c["path"]) == was and _bytes(a["path"])


def test_removed_and_installed_again_keeps_what_was_installed(tmp_path):
    """Get Carts' Remove of the cart the Editor holds, then its install under the same id."""
    import pkg
    from shell_servers import ShellInstall
    ws, path, change, _more = _open(tmp_path, "code")
    change(ws)
    for _ in pkg.removed(ShellInstall(ws), Path(path).name):
        U._frames(ws, 1)
    _another(path, tmp_path / "copy")
    (Path(path) / "main.py").write_text("def _draw():\n    cls(9)\n")
    was = _bytes(path)
    ws.carts.rescan([path])
    U._frames(ws, 3)
    assert not ws.spine.editor_holds()
    ws.open_in_editor(next(c for c in ws.carts.all if c["path"] == path))
    U._frames(ws, 3)
    assert _bytes(path) == was
    assert "cls(9)" in ws.cart["src"]


def test_what_a_browser_holds_is_not_deleted_on_the_glass(tmp_path, monkeypatch):
    ws, path, _change, _more = _open(tmp_path, "code")
    ws.home.go_home()
    cart = U._cart(ws)
    monkeypatch.setattr(open_guard, "_theirs", lambda: ("carts/" + Path(path).name,))
    assert ws.confirm.ask(cart) is False and not ws.confirm.open
    assert "browser" in str(ws.notice_up)
    ws.carts.delete(cart)
    assert Path(path).is_dir()
    monkeypatch.setattr(open_guard, "_theirs", lambda: ())
    assert ws.confirm.ask(cart) is not False


@pytest.mark.parametrize("name", ["main.py", "cover"])
def test_a_projects_own_file_open_in_text_or_paint(tmp_path, name):
    ws, path, _change, _more = _open(tmp_path, "a stroke")
    folder = Path(path).name
    if name == "cover":
        assert ws.open_image("cover", cart=ws.cart)
    else:
        assert ws.open_project_file(ws.cart, name)
    U._frames(ws, 4)
    assert folder in open_guard.carts()
    shutil.rmtree(path)
    ws.carts.synced([folder])
    _another(path, tmp_path / "copy")
    ws.carts.synced([folder])
    was = _bytes(path)
    if name == "cover":
        assert not ws.artwork.save(bytes(128 * 128), 128, 128)
        assert "deleted" in ws.artwork.last_error
    else:
        ed = ws.run.player.editors[0]
        ed.key(ord("Q"))
        ok, why = ed.save()
        assert not ok and "deleted" in why
    ws.spine.exit_to_caller()
    U._frames(ws, 4)
    ws.home.go_home()
    U._frames(ws, 2)
    assert _bytes(path) == was


# -- a deleted game that plays on -------------------------------------------------

PLAYS = "function _init() n = 0 end\nfunction _update() n = n + 1 pmem(3, 7000 + n) end\nfunction _draw() cls(1) end\n"


def _game(path, title, src):
    p = Path(path)
    p.mkdir()
    (p / "manifest.json").write_text(json.dumps({
        "title": title, "id": p.name[:-4], "runtime": "lua", "main": "main.lua", "moybyte": {"type": "game"}}))
    (p / "main.lua").write_text(src)


def _saved(path):
    cells = bytearray(1024)
    moy_carts.load_pmem(str(path), cells)
    return struct.unpack("<256i", cells)[3]


@pytest.mark.parametrize("ends", ["left", "played on", "closed behind"])
@pytest.mark.parametrize("by", ["browser", "person"])
def test_a_deleted_game_that_plays_on_saves_into_no_other(tmp_path, by, ends):
    """A Lua or compiled run saves its pmem itself, by its folder's path."""
    from runtime import host_app
    carts = tmp_path / "carts"
    moy_carts.ensure_dirs(str(carts))
    path = carts / "local.table.moy"
    _game(path, "Table", PLAYS)
    ws = host_app.build_workstation(str(carts))
    no_unlock_banner(ws)
    ws.home.launch_named("Table")
    U._frames(ws, 30)
    run = ws.run.player
    assert run.lua.pmem_saves and run.lua.pmem_cells()[3] > 7000
    if ends == "closed behind":
        assert ws.procs.minimise()
    cart = U._cart(ws)
    if by == "person":
        ws.carts.delete(cart)
    else:
        shutil.rmtree(path)
        ws.carts.synced([path.name])
    assert not path.exists()
    _game(path, "Table Two", "function _update() end\nfunction _draw() end\n")
    ws.carts.synced([path.name])
    was = _bytes(path)
    if ends == "played on":
        U._frames(ws, 330)                      # past the ten seconds a run saves after
    assert run.lua.pmem_cells()[3] > 7000, "the old game plays on with its own"
    if ends == "closed behind":
        ws.procs.switch(ws.procs.list[0])
        U._frames(ws, 2)
    ws.home.go_home()
    U._frames(ws, 3)
    assert run.lua is None or run.lua.pmem_cells() is None, "it has ended"
    assert _bytes(path) == was and _saved(path) == 0


@pytest.mark.parametrize("others", [0, 6, 20])
def test_a_batch_that_deletes_a_game_and_makes_another_of_its_name(tmp_path, others):
    """The shell looks once, after both: the run and the Editor that have the
    old one open keep nothing in the new one, however many the batch changed
    besides (the kernel's list of them holds 256 bytes)."""
    from runtime import host_app
    from test_moy_webhost import wh
    carts = tmp_path / "carts"
    moy_carts.ensure_dirs(str(carts))
    path = carts / "local.table.moy"
    _game(path, "Table", PLAYS)
    ws = host_app.build_workstation(str(carts))
    no_unlock_banner(ws)
    h = wh.WebHost(str(carts), port=0, on_sync=ws.carts.synced, on_died=ws.carts.died)
    ws.home.launch_named("Table")
    U._frames(ws, 30)
    names = ["local.a_long_enough_name_%02d_.moy" % i for i in range(others)]
    for name in names:
        _game(carts / name, name, PLAYS)
    assert b"%deleted" in h.handle_http("GET", "/carts.json", b""), "a page reads before it writes"
    ops = [{"p": name, "dc": 1} for name in names] + [
           {"p": path.name, "dc": 1},
           {"p": path.name + "/manifest.json", "t": (path / "manifest.json").read_text().replace("Table", "Table Two")},
           {"p": path.name + "/main.lua", "t": "function _update() end\nfunction _draw() end\n"}]
    r = h.handle_http("POST", "/sync", json.dumps({"v": 1, "ops": ops}).encode())
    assert json.loads(r.partition(b"\r\n\r\n")[2])["ok"] == 3 + others, r
    h.poll()
    run = ws.run.player
    U._frames(ws, 330)
    assert run.lua.pmem_cells()[3] > 7000 and ws.run.project.cart.get("gone"), "the old game plays on with its own"
    ws.home.go_home()
    U._frames(ws, 3)
    assert _saved(path) == 0
    new = next(c for c in ws.carts.all if c["path"] == str(path))
    assert new["title"] == "Table Two" and not new.get("gone")


def test_a_game_that_is_only_unread_for_a_moment_keeps_its_save(tmp_path, monkeypatch):
    from runtime import host_app
    carts = tmp_path / "carts"
    moy_carts.ensure_dirs(str(carts))
    path = carts / "local.table.moy"
    _game(path, "Table", PLAYS)
    ws = host_app.build_workstation(str(carts))
    no_unlock_banner(ws)
    ws.home.launch_named("Table")
    U._frames(ws, 30)
    entry = moy_carts.entry
    monkeypatch.setattr(moy_carts, "entry", lambda p: None if p == str(path) else entry(p))
    ws.carts.rescan([str(path)])
    monkeypatch.setattr(moy_carts, "entry", entry)
    ws.home.go_home()
    U._frames(ws, 3)
    assert _saved(path) > 7000


def test_the_kernels_list_keeps_the_deleted_when_it_is_full(tmp_path):
    from test_moy_webhost import wh
    from runtime import net_binding as nb
    carts = tmp_path / "carts"
    moy_carts.ensure_dirs(str(carts))
    h = wh.WebHost(str(carts), port=0)

    def batch(*ops):
        for op in ops:
            if "dc" in op:
                _game(carts / op["p"], "One", PLAYS)
        h.handle_http("POST", "/sync", json.dumps({"v": 1, "ops": list(ops)}).encode())

    def made(n):
        return [{"p": "local.a_new_one_%02d.moy/main.lua" % (i % 99), "t": ""} for i in range(n)]

    batch({"p": "local.gone.moy", "dc": 1}, *made(3))
    names = nb.web_shelf()
    assert names[0] == "local.gone.moy/" and len(names) == 4 and nb.web_shelf() == ()
    batch(*made(30), {"p": "local.gone.moy", "dc": 1})
    assert "/" in nb.web_shelf()
    for f in carts.iterdir():
        shutil.rmtree(f)
    batch(*made(30), {"p": "local.gone.moy", "dc": 1})
    batch(*made(30))
    names = nb.web_shelf()
    assert "local.gone.moy/" in names and "/" in names and "//" not in names
    batch(*[{"p": "local.gone_%02d.moy" % i, "dc": 1} for i in range(30)])
    names = nb.web_shelf()
    assert "/" in names and "//" in names and len(names) > 8
    assert sum(len(n) + 1 for n in names) + 1 <= 256


@pytest.mark.parametrize("again", [False, True])
def test_a_page_s_delete_takes_the_apps_services_settings(tmp_path, again):
    """Written whole again in the same batch, it is the app still, and what
    was chosen for its service stays."""
    from runtime import host_app
    from test_moy_webhost import wh
    carts = tmp_path / "carts"
    moy_carts.ensure_dirs(str(carts))
    path = carts / "local.table.moy"
    _game(path, "Table", PLAYS)
    ws = host_app.build_workstation(str(carts))
    cid = next(c["id"] for c in ws.carts.all if c["path"] == str(path))
    ws.system.set("service_run", {cid: False, "other": True})
    ws.system.set("autorun_off", ["service:" + cid[:23]])
    h = wh.WebHost(str(carts), port=0, on_sync=ws.carts.synced, on_died=ws.carts.died)
    h.handle_http("GET", "/carts.json", b"")
    ops = [{"p": path.name, "dc": 1}]
    if again:
        ops += [{"p": path.name + "/" + n, "t": (path / n).read_text()} for n in ("manifest.json", "main.lua")]
    r = h.handle_http("POST", "/sync", json.dumps({"v": 1, "ops": ops}).encode())
    assert json.loads(r.partition(b"\r\n\r\n")[2])["ok"] == len(ops), r
    h.poll()
    assert ws.system.get("service_run") == ({cid: False, "other": True} if again else {"other": True})
    assert (ws.system.get("autorun_off") is not None) is again
