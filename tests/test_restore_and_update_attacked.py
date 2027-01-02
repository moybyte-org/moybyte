"""What an attack on a restore and on a cart's update found."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from cart_store_fixtures import MemNet, Repo
from test_backups_page import _page, _press, _s, _until, held  # noqa: F401
from test_cart_store import BASE, _cart, _install, _session
from ws_helpers import build_ws

from runtime import cart_index as ci
from runtime import moy_fs, moy_seed

ROOT = Path(__file__).resolve().parent.parent


def _started_again(root):
    """The console's next start, as far as the store's first read goes."""
    subprocess.run([sys.executable, "-c", "import sys; from runtime import moy_store_base as b; "
                    "b.ensure_dirs(sys.argv[1])", root], cwd=ROOT, check=True)


def test_a_restored_note_stays_as_it_was_restored_at_the_next_start(tmp_path):
    """A note backed up, more written at its end as the last save, the note put
    back: the save's backup (`.zz.txt.moybak`) and the marker outlive the
    rename, and the start takes the restored text for a write the power cut."""
    ws = build_ws(tmp_path)
    docs = tmp_path / "files" / "Documents"
    docs.mkdir(parents=True, exist_ok=True)
    note = docs / "zz.txt"
    moy_fs._write_atomic(str(note), "Dear diary")
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    ws.frame(1 / 30)
    _press(ws, "now")
    _until(ws, "ask")
    _press(ws, "everything")
    _until(ws, "list")
    moy_fs._write_atomic(str(note), "Dear diary, and then I spoiled it")
    import backups_ui
    _page(ws)._say(lambda: backups_ui.restore(_s(ws, "kept")[0]))
    _until(ws, "found")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and note.read_text() == "Dear diary"
    _started_again(ws.carts_root)
    assert note.read_text() == "Dear diary"


def _installed(tmp_path):
    root = tmp_path / "moybyte" / "carts"
    root.mkdir(parents=True)
    root = str(root)
    repo = Repo(BASE)
    repo.add("dm", name="Dungeon", modules=(), extra={"level.txt": b"one"})
    assert _install(_cart(repo, "dm"), root, MemNet(repo.routes())).error is None
    repo.add("dm", version=2, name="Dungeon", modules=(), extra={"level.txt": b"two"})
    return root, _cart(repo, "dm"), MemNet(repo.routes())


def _refused(*_a, **_k):
    raise OSError(5)


def test_an_update_whose_last_rename_is_refused_leaves_the_old_copy_on_the_shelf(tmp_path, monkeypatch):
    """The old copy is set aside, the card refuses the rename that follows."""
    root, cart, net = _installed(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(ci._shelf, "adopt", _refused)
        job = _install(cart, root, net)
    assert job.error == ci.NO_WRITE
    assert (Path(root) / "dm.moy" / "manifest.json").exists(), "gone, and nothing says so"


@pytest.mark.parametrize("what", ["the record", "the record of a first install", "the saves between",
                                  "the old copy's end", "the way back too"])
def test_a_landing_the_store_refuses_leaves_what_was_there(tmp_path, monkeypatch, what):
    root, cart, net = _installed(tmp_path)
    here = Path(root) / "dm.moy"
    record = Path(ci._sibling_path(root, ci.RECORD_NAME))
    if what.endswith("first install"):
        ci.remove(root, "dm.moy")
    else:
        (here / "pmem.bin").write_bytes(b"saves")
    was = record.read_text()
    with monkeypatch.context() as m:
        if what == "the old copy's end":
            m.setattr(ci, "discard_steps", _refused)
        elif what == "the way back too":
            renames = []

            def rename(a, b, real=os.rename):
                renames.append(a)
                if len(renames) > 1:
                    raise OSError(5)
                real(a, b)
            m.setattr(ci._shelf, "adopt", _refused)
            m.setattr(ci.os, "rename", rename)
        else:
            def refused(*_a):
                if what == "the saves between":     # the running game's, in the new copy
                    (here / "pmem.bin").write_bytes(b"newer")
                raise OSError(28)
            m.setattr(ci, "_write_atomic_steps", refused)
        job = _install(cart, root, net)
    left = sorted(os.listdir(ci.stage_root(root)))
    if what == "the old copy's end":            # it is in: what is left is recover's
        assert job.error is None and job.path and (here / "level.txt").read_bytes() == b"two"
        assert ci.load_record(root)["dm.moy"]["version"] == 2
        ci.recover(root)
        assert (here / "level.txt").read_bytes() == b"two"
        return
    if what == "the way back too":
        assert job.error == ci.BACK_LATER and not here.exists()
        moy_seed.settle_install(root)           # the next start
        assert (here / "level.txt").read_bytes() == b"one"
        return
    assert job.error == ci.FULL and not job.path and not job.took and left == []
    assert record.read_text() == was
    if what.endswith("first install"):
        assert not here.exists()
    else:
        assert (here / "level.txt").read_bytes() == b"one"
        assert (here / "pmem.bin").read_bytes() == (b"newer" if what == "the saves between" else b"saves")
        assert _install(cart, root, net).error is None


def test_an_old_copy_that_goes_first_comes_back_where_its_record_is_refused(tmp_path, monkeypatch):
    """`over`: nothing of it is deleted yet, so the page's "Nothing changed."
    is true. The settings put by for the new copy go too, or the next look at
    Get Carts would put them over later ones."""
    from test_cart_store import PartNet
    root, cart, _net = _installed(tmp_path)
    here = Path(root) / "dm.moy"
    (here / "config.json").write_text('{"speed": 9}')
    was = {str(p.relative_to(here)): p.read_bytes() for p in here.rglob("*") if p.is_file()}
    plan = ci.plan(cart, "esp32s3", 2)
    plan["over"] = True
    job = ci.Install(cart, plan, PartNet(_net.routes), root, _session, ())
    monkeypatch.setattr(ci, "_write_atomic_steps", _refused)
    while job.step():
        pass
    assert job.error == ci.NO_WRITE and not job.took
    assert {str(p.relative_to(here)): p.read_bytes() for p in here.rglob("*") if p.is_file()} == was
    assert ci.load_record(root)["dm.moy"]["version"] == 1 and os.listdir(ci.stage_root(root)) == []


def test_a_folder_that_will_not_move_in_leaves_the_one_it_was_to_replace(tmp_path):
    """`moy_store.adopt`, a restore's and an import's: the one there is aside
    when the second rename is refused."""
    import moy_store
    here = tmp_path / "carts" / "a.moy"
    here.mkdir(parents=True)
    (here / "main.py").write_text("mine")
    (tmp_path / "install").mkdir()
    with pytest.raises(OSError):
        moy_store.adopt(str(tmp_path / "install" / "none"), str(here))
    assert (here / "main.py").read_text() == "mine"


def _next(tmp_path, version):
    repo = Repo(BASE)
    repo.add("dm", version=version, name="Dungeon", modules=(), extra={"level.txt": b"v%d" % version})
    return _cart(repo, "dm"), MemNet(repo.routes())


def _cut(job, when):
    """`job` stepped until `when()`, and the power gone there."""
    while not when():
        assert job.step()


def test_an_update_the_record_did_not_follow_is_no_change_of_the_person_s(tmp_path):
    """The power gone between the new copy's place and its record: nobody
    touched the game, and the same version and a later one may take its place."""
    root, cart, net = _installed(tmp_path)
    level = Path(root) / "dm.moy" / "level.txt"
    _cut(ci.Install(cart, ci.plan(cart, "esp32s3", 2), net, root, _session, (), step_ms=0),
         lambda: level.exists() and level.read_bytes() == b"two")
    assert ci.load_record(root)["dm.moy"]["version"] == 1
    moy_seed.settle_install(root)
    assert ci.load_record(root)["dm.moy"] == ci.record_entry(cart, ci.plan(cart, "esp32s3", 2))
    ci.recover(root)
    assert os.listdir(ci.stage_root(root)) == []
    assert _install(cart, root, net).error is None
    assert _install(*_next(tmp_path, 3)[:1], root, _next(tmp_path, 3)[1]).error is None


def test_a_console_whose_record_fell_behind_before_it_was_kept_takes_the_same_version(tmp_path):
    root, cart, net = _installed(tmp_path)
    old = ci.load_record(root)
    assert _install(cart, root, net).error is None
    ci.save_record(root, old)
    assert _install(cart, root, net).error is None
    ci.save_record(root, old)
    (Path(root) / "dm.moy" / "level.txt").write_bytes(b"mine")
    assert _install(cart, root, net).error == ci.CHANGED


@pytest.mark.parametrize("first", [False, True])
def test_every_cut_of_a_landing_leaves_a_record_of_the_copy_there(tmp_path, first):
    import shutil
    root, cart, net = _installed(tmp_path)
    if first:
        ci.remove(root, "dm.moy")
    base, keep = Path(root).parent, tmp_path / "keep"
    shutil.copytree(base, keep)
    at = done = 0
    while not done:
        shutil.rmtree(base)
        shutil.copytree(keep, base)
        job = ci.Install(cart, ci.plan(cart, "esp32s3", 2), net, root, _session, (), step_ms=0)
        done = not all(job.step() for _ in range(at))
        at += 1
        moy_seed.settle_install(root)
        ci.recover(root)
        here = Path(root) / "dm.moy" / "level.txt"
        rec = ci.load_record(root).get("dm.moy")
        assert os.listdir(ci.stage_root(root)) == [] and here.exists() == (rec is not None), at
        if rec is not None:
            assert (rec["version"], here.read_bytes()) in ((1, b"one"), (2, b"two")), at
    assert at > 8 and here.read_bytes() == b"two"


def test_the_update_that_waits_for_a_restart_does_not_say_nothing_changed(tmp_path, monkeypatch):
    """The new version is installed and the next boot is its, a full card keeps
    a change of the Editor's, and the person says no to losing it."""
    from test_ota_health import _ws_with
    ws = _ws_with(tmp_path, None)
    u = ws.update_ui
    u.open_update()
    monkeypatch.setattr(ws, "keep_everything", lambda *a, **k: ["Star Catcher"])
    u._upd_phase, u._upd_at = "done", -5000        # `finish()` pointed the boot there
    u._pump(0)
    assert ws.confirm.open
    ws.confirm.cancel()
    ws.frame(1 / 30)
    _cap, lines, go, _leave = u._screen()
    assert "restart to finish the update" in lines
    assert not [ln for ln in lines if "just as it was" in str(ln)], lines
    import update_ui
    monkeypatch.setattr(ws, "keep_everything", lambda *a, **k: [])
    went = []
    monkeypatch.setattr(ws.updater, "reset", lambda: went.append(1) or 1 / 0, raising=False)
    monkeypatch.setattr(update_ui, "_owner", lambda: u)
    assert go == "Restart"
    update_ui.go()                                  # and a reset that is refused says so too
    _cap, lines, go, _leave = u._screen()
    assert went and "reset failed" in lines and go == "Restart"
    assert not [ln for ln in lines if "just as it was" in str(ln)], lines
