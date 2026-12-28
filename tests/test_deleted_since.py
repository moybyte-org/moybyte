"""A page that slept writes nothing into a cart that took a deleted one's folder.

The console keeps the list of the carts deleted last (native/moy_store/
moy_gone.h), a page's pull brings it, every batch of the page says how far it
has read, and an op on a cart deleted since is refused "deleted since"
(moy_sync_apply.c). The page then reads the store again and takes the deleted
cart out of its own copy before the new one comes in (web_boot.store_deleted)."""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for _d in ("device", "firmware/web_runner", "tests"):
    sys.path.insert(0, str(ROOT / _d))

import moy_webhost as wh                                       # noqa: E402
from runtime import moy_carts, moy_catalogue, moy_store_base, net_binding as nb  # noqa: E402
from seal_client import split                                   # noqa: E402
from ws_helpers import no_unlock_banner                         # noqa: E402

GONE = [[0, "deleted since"]]


@pytest.fixture(autouse=True)
def _kernel_host():
    nb._bake({})
    yield
    nb.web_stop()
    nb.web_events()


def _cart(carts, name, text="x = 0\n"):
    d = carts / name
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"title": name, "id": name[:-4], "main": "main.py"}))
    (d / "main.py").write_text(text)
    return d


class Console:
    def __init__(self, at):
        self.carts = at / "carts"
        self.list = at / "deleted.json"
        (at / "apps").mkdir(parents=True)
        for name in ("hop.moy", "jump.moy"):
            _cart(self.carts, name)
        self.h = wh.WebHost(str(self.carts), port=0)

    def pull(self):
        _st, _h, body = split(self.h.handle_http("GET", "/carts.json", b""))
        doc = json.loads(body)
        self.doc = doc.pop("%deleted")
        assert all(isinstance(v, (str, type(None))) for v in doc.values())
        return "%s.%d" % (self.doc["id"], self.doc["n"])

    def push(self, at, *ops, root=None):
        d = {"v": 1, "ops": list(ops)} if root is None else {"v": 2, "root": root, "ops": list(ops)}
        if at is not None:
            d["at"] = at
        st, _h, body = split(self.h.handle_http("POST", "/sync", json.dumps(d).encode()))
        assert st == 200, body
        return json.loads(body)

    def main(self, name="hop.moy"):
        return (self.carts / name / "main.py").read_text()


@pytest.fixture()
def con(tmp_path):
    return Console(tmp_path)


def _write(name="hop.moy", text="old\n"):
    return {"p": name + "/main.py", "t": text}


def _by_delete(con):
    moy_carts.delete({"path": str(con.carts / "hop.moy")})


def _by_shelf(con):
    moy_store_base._store.shelf_remove(str(con.carts), "hop.moy", None)


def _by_steps(con):
    shutil.rmtree(moy_store_base._store.shelf_take(str(con.carts), "hop.moy"))


def _by_another_page(con):
    assert con.push(None, {"p": "hop.moy", "dc": 1})["ok"] == 1


@pytest.mark.parametrize("delete", [_by_delete, _by_shelf, _by_steps, _by_another_page])
def test_a_cart_deleted_since_takes_no_write_of_the_page(con, delete):
    at = con.pull()
    assert con.push(at, _write(text="mine\n"))["ok"] == 1 and con.main() == "mine\n"
    delete(con)
    assert con.push(at, _write())["err"] == GONE and not (con.carts / "hop.moy").exists()
    _cart(con.carts, "hop.moy", "new\n")
    con.h.stop()
    con.h = wh.WebHost(str(con.carts), port=0)          # and across a restart
    for op in (_write(), {"p": "hop.moy/main.py", "d": 1}, {"p": "hop.moy", "dc": 1},
               {"p": "hop.moy/main.py", "t": "ol", "part": 0}, {"p": "hop.moy/pmem.bin", "b": "AAAA"}):
        assert con.push(at, op)["err"] == GONE, op
    assert con.main() == "new\n"
    assert con.push(at, _write("jump.moy"))["ok"] == 1, "another cart is as it was"
    now = con.pull()
    assert con.doc["carts"] == {"hop.moy": con.doc["n"]}
    assert con.push(now, _write(text="new too\n"))["ok"] == 1 and con.main() == "new too\n"


def test_what_a_deleted_cart_had_saved_does_not_come_back_either(con):
    at = con.pull()
    op = {"p": "hop/save", "b": "AAAA"}
    assert con.push(at, op, root="apps")["ok"] == 1
    _by_shelf(con)
    assert con.push(at, op, root="apps")["err"] == GONE
    assert con.push(at, {"p": "jump/save", "b": "AAAA"}, root="apps")["ok"] == 1


def test_a_page_s_own_new_cart_of_the_name_is_its_own(con):
    at = con.pull()
    a = con.push(at, {"p": "hop.moy", "dc": 1}, _write(text="mine\n"))
    assert a["ok"] == 2 and a["at"] == con.doc["n"] + 1
    at = "%s.%d" % (con.doc["id"], a["at"])
    assert "at" not in con.push(at, _write(text="mine 2\n")) and con.main() == "mine 2\n"
    a = con.push(at, {"p": "hop.moy", "dc": 1}, {"p": "jump.moy", "dc": 1}, _write(), _write("jump.moy"))
    assert a["ok"] == 4 and a["at"] == con.doc["n"] + 3


def test_a_page_s_own_deletion_does_not_hide_the_console_s(con):
    at = con.pull()
    moy_carts.delete({"path": str(con.carts / "jump.moy")})
    _cart(con.carts, "jump.moy", "new\n")
    a = con.push(at, {"p": "hop.moy", "dc": 1}, _write(text="mine\n"), _write("jump.moy"))
    assert a["ok"] == 2 and a["err"] == [[2, "deleted since"]] and "at" not in a
    assert con.main("jump.moy") == "new\n" and con.main() == "mine\n"


def _burn(con, n):
    for i in range(n):
        moy_carts.delete({"path": str(_cart(con.carts, "t%d.moy" % i))})


def test_a_page_older_than_the_oldest_kept_is_refused(con):
    first = con.pull()
    _burn(con, 64)
    assert con.push(first, _write(text="a\n"))["ok"] == 1
    _by_delete(con)                                     # the 65th drops the first
    _cart(con.carts, "hop.moy", "new\n")
    now = con.pull()
    assert len(con.doc["carts"]) == 64 and con.doc["from"] == 1 and "t0.moy" not in con.doc["carts"]
    assert con.push(first, _write("jump.moy"))["err"] == GONE, "it knows nothing of what is dropped"
    assert con.push("%s.1" % con.doc["id"], _write("jump.moy"))["ok"] == 1
    assert con.push(now, _write())["ok"] == 1
    _by_delete(con)                                     # a cart deleted again moves up, dropping none
    con.pull()
    assert len(con.doc["carts"]) == 64 and con.doc["from"] == 1 and list(con.doc["carts"])[-1] == "hop.moy"


@pytest.mark.parametrize("harm", ["missing", "cut short", "nothing", "another", "a directory"])
def test_a_list_that_does_not_read_is_unknown_not_empty(con, harm):
    at = con.pull()
    _by_delete(con)
    _cart(con.carts, "hop.moy", "new\n")
    text = con.list.read_text()
    con.list.unlink()
    if harm == "a directory":
        con.list.mkdir()
    elif harm != "missing":
        con.list.write_text({"cut short": text[:-9], "nothing": "", "another": text.replace(at[:4], "zzzz")}[harm])
    for name in ("hop.moy", "jump.moy"):
        assert con.push(at, _write(name))["err"] == GONE
    assert con.main() == "new\n"
    if harm != "a directory":
        now = con.pull()
        assert harm == "another" or (now[:16] != at[:16] and now.endswith(".0"))
        assert con.push(now, _write())["ok"] == 1


def test_a_deletion_that_cannot_be_written_leaves_no_list(con):
    at = con.pull()
    con.list.write_text("{")
    _by_delete(con)
    assert not con.list.exists() and con.push(at, _write("jump.moy"))["err"] == GONE


def test_another_card_never_matches_by_chance(tmp_path):
    a, b = Console(tmp_path / "a"), Console(tmp_path / "b")
    at, other = a.pull(), b.pull()
    assert at[:16] != other[:16] and at.endswith(".0") and other.endswith(".0")
    assert b.push(at, _write())["err"] == GONE and b.push(other, _write())["ok"] == 1
    for bad in ("x", at[:17], at + "9", at[:17] + "-1", at[:17] + "1.5", at[:17] + "null"):
        assert a.push(bad, _write())["err"] == GONE, bad


def test_a_store_no_page_reads_keeps_no_list_and_a_page_without_a_number_writes_as_before(con):
    _by_delete(con)
    assert not con.list.exists()
    assert con.push(None, _write())["ok"] == 1
    con.pull()
    moy_carts.delete({"path": str(_cart(con.carts, 'od"d \u00fc.moy'))})
    con.pull()
    assert list(con.doc["carts"]) == ['od"d \u00fc.moy']


# -- the page -------------------------------------------------------------------------


def _page(con, tmp_path, monkeypatch):
    """The page's VM over its own copy of the store."""
    from runtime import host_app
    from web_host import import_web_boot
    wb = import_web_boot()
    root = tmp_path / "vfs" / "carts"
    root.parent.mkdir()
    shutil.copytree(con.carts, root)
    (tmp_path / "vfs" / "apps").mkdir()
    ws = host_app.build_workstation(str(root))
    no_unlock_banner(ws)
    monkeypatch.setitem(wb._S, "ws", ws)
    monkeypatch.setitem(wb._S, "root", str(root))
    monkeypatch.setitem(wb._S, "gone", None)
    monkeypatch.setitem(wb._S, "store_mode", "board")
    monkeypatch.setitem(wb._S, "watchers", wb._build_watchers(str(root), False))
    monkeypatch.setitem(wb._S, "sync_took", None)
    con.pull()
    assert wb.store_deleted(json.dumps(con.doc)) == 0
    return wb, ws, root


def _handle(root):
    return next((c["h"] for c in moy_catalogue.catalogue(str(root)) if c["path"].endswith("/hop.moy")), None)


def _sweep(wb, con):
    body = wb.sync_poll_json()
    if not body:
        return None, None
    doc = json.loads(body)
    st, _h, answer = split(con.h.handle_http("POST", "/sync", body.encode()))
    assert st == 200
    wb.sync_ack(True, answer.decode() if isinstance(answer, bytes) else answer)
    return doc, json.loads(answer)


def _touch(path, text):
    import os
    path.write_text(text)
    t = path.stat().st_mtime + 5
    os.utime(path, (t, t))


def test_the_page_that_slept_is_refused_and_opens_the_new_cart_as_another(con, tmp_path, monkeypatch):
    wb, ws, root = _page(con, tmp_path, monkeypatch)
    h = _handle(root)
    editor = ws.carts.writable
    cart = moy_catalogue.load(h)
    assert editor(cart)
    _touch(root / "hop.moy" / "main.py", "typed\n")
    doc, a = _sweep(wb, con)
    assert doc["at"] == "%s.0" % con.doc["id"] and a["ok"] == 1 and con.main() == "typed\n"

    _by_delete(con)
    _cart(con.carts, "hop.moy", "new\n")
    _touch(root / "hop.moy" / "main.py", "typed in its sleep\n")
    doc, a = _sweep(wb, con)
    assert a["err"] == GONE and con.main() == "new\n"

    con.pull()
    assert wb.store_deleted(json.dumps(con.doc)) == 1
    assert not (root / "hop.moy").exists() and (root / "jump.moy").exists()
    assert _handle(root) is None and not editor(cart)
    shutil.copytree(con.carts / "hop.moy", root / "hop.moy")            # the worker's writePull
    wb.store_pulled()
    assert _handle(root) not in (None, h), "another cart, for whoever holds the old one"
    assert not editor(cart)
    assert wb.sync_poll_json() == "", "nothing of it is sent as a change"
    _touch(root / "hop.moy" / "main.py", "mine now\n")
    assert _sweep(wb, con)[1]["ok"] == 1 and con.main() == "mine now\n"


def test_the_page_s_own_deletion_moves_its_number(con, tmp_path, monkeypatch):
    wb, _ws, root = _page(con, tmp_path, monkeypatch)
    shutil.rmtree(root / "hop.moy")
    doc, a = _sweep(wb, con)
    assert doc["ops"] == [{"p": "hop.moy", "dc": 1}] and a["at"] == 1
    _cart(root, "hop.moy", "again\n")
    while _sweep(wb, con)[0]:
        pass
    assert con.main() == "again\n"


def test_another_list_takes_the_whole_copy_and_no_list_none_of_it(con, tmp_path, monkeypatch):
    wb, _ws, root = _page(con, tmp_path, monkeypatch)
    assert wb.store_deleted("") == 0 and (root / "hop.moy").exists()
    _touch(root / "hop.moy" / "main.py", "typed\n")
    assert "at" not in _sweep(wb, con)[0]
    con.pull()
    wb.store_deleted(json.dumps(con.doc))
    assert wb.store_deleted(json.dumps(dict(con.doc, id="0" * 16))) >= 2
    assert not (root / "hop.moy").exists() and not (root / "jump.moy").exists()
