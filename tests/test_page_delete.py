"""A page's delete on a console ends where Get Carts' Remove and Delete end
(`pkg.removed`, `pkg.departed`): nothing the console kept for the app stays.
An app written again in the same batch keeps everything."""

import json
import os

import pytest

from runtime import app_keys, app_perms, app_secrets, cart_files, cart_index, cart_manager, moy_carts
from runtime import moy_http as N
from runtime import scheduler as S
from runtime.editors import junior_hints
from test_moy_webhost import wh
from ws_helpers import build_ws

AID, OTHER = "kenny.bell", "kenny.other"
SRC = "import moybyte\nmoybyte.every(1000, lambda: None)\n"
AT = "http://home.example:8123"
ROWS = {"service_run": {AID: False, OTHER: True}, "service_restart": {AID: "always", OTHER: "never"},
        "autorun_guard": {"service:" + AID: 1, "service:" + OTHER: 1},
        "autorun_off": ["service:" + AID, "service:" + OTHER]}


def _app(root, folder, aid):
    path = os.path.join(root, folder)
    os.makedirs(path)
    with open(path + "/manifest.json", "w") as f:
        json.dump({"format": "moy-1", "title": aid.title(), "id": aid, "runtime": "python", "main": "main.py",
                   "moybyte": {"type": "service", "permissions": ["prefs"]}}, f)
    with open(path + "/main.py", "w") as f:
        f.write(SRC)
    return path.replace("\\", "/")


# What the console keeps for an app, each by whether it is there.
KEPT = {
    "its consent": lambda ws, path, aid: ws.consent.get(aid) is not None,
    "its keys": lambda ws, path, aid: app_keys.public(ws.carts_root, aid, "node") is not None,
    "its secrets": lambda ws, path, aid: N.vault_has(aid, "ha") == 1,
    "its prefs": lambda ws, path, aid: bool(getattr(ws.app_prefs.rows(aid, False), "keys", list)()),
    "its service": lambda ws, path, aid: S.SCHED.find(aid) is not None,
    "its service's switch": lambda ws, path, aid: aid in (ws.system.get("service_run") or {}),
    "its service's policy": lambda ws, path, aid: aid in (ws.system.get("service_restart") or {}),
    "its service's strikes": lambda ws, path, aid: "service:" + aid in (ws.system.get("autorun_guard") or {}),
    "why its service is off": lambda ws, path, aid: "service:" + aid in (ws.system.get("autorun_off") or []),
    "its stars": lambda ws, path, aid: path in (ws.system.get(junior_hints.STARS) or {}),
    "its install record": lambda ws, path, aid: path.rsplit("/", 1)[-1] in cart_index.load_record(ws.carts_root),
    "the files it wrote": lambda ws, path, aid: os.path.exists(cart_files.folder_of(path) + "/save.dat"),
}


class Console:
    def __init__(self, tmp_path):
        N.vault_reset()
        self.ws = ws = build_ws(tmp_path)
        self.root = root = str(ws.carts_root)
        S.boot(ws)
        self.paths = {AID: _app(root, "kenny.bell.moy", AID), OTHER: _app(root, "kenny.other.moy", OTHER)}
        ws.carts.rescan()
        rec = {}
        for aid, path in self.paths.items():
            rec[path.rsplit("/", 1)[-1]] = {"id": aid, "version": 1}
            os.makedirs(cart_files.folder_of(path))
            with open(cart_files.folder_of(path) + "/save.dat", "w") as f:
                f.write("1")
            ws.consent.record(aid, ["prefs"])
            app_keys.make(root, aid, "node")
            assert app_secrets.call(aid, "set", "ha", AT, "Authorization: Bearer not-a-real-one") is not None
            ws.app_prefs.rows(aid, True).set("volume", 3)
            assert S.start_cart(ws, next(c for c in ws.carts.all if c["path"] == path)) is not None
        cart_index.save_record(root, rec)
        for key in ROWS:
            ws.system.set(key, ROWS[key])
        ws.system.set(junior_hints.STARS, {p: [1] for p in self.paths.values()})
        self.h = wh.WebHost(root, port=0, on_sync=ws.carts.synced, on_died=ws.carts.died)
        self.h.handle_http("GET", "/carts.json", b"")
        assert self.keeps(AID) == self.keeps(OTHER) == set(KEPT)

    def keeps(self, aid, path=None):
        return {name for name, there in KEPT.items() if there(self.ws, path or self.paths[aid], aid)}

    def batch(self, *ops, poll=True):
        r = self.h.handle_http("POST", "/sync", json.dumps({"v": 1, "ops": list(ops)}).encode())
        assert json.loads(r.partition(b"\r\n\r\n")[2])["ok"] == len(ops), r
        if poll:
            self.h.poll()

    def written(self, folder, aid=AID):
        """The ops that write app `aid` into `folder`."""
        with open(self.paths[OTHER] + "/manifest.json") as f:
            m = dict(json.load(f), id=aid, title="Again")
        return [{"p": folder + "/manifest.json", "t": json.dumps(m)}, {"p": folder + "/main.py", "t": SRC}]


@pytest.fixture
def console(tmp_path):
    c = Console(tmp_path)
    yield c
    S.SCHED.reset()
    N.vault_reset()


GONE = {"p": "kenny.bell.moy", "dc": 1}


@pytest.mark.parametrize("what", sorted(KEPT))
def test_a_page_s_delete_takes(console, what):
    console.batch(GONE)
    assert what not in console.keeps(AID), "a page's delete left " + what
    assert what in console.keeps(OTHER), "it took another app's"


def test_it_ends_where_the_console_s_own_delete_ends(console, tmp_path):
    console.batch(GONE)
    left = console.keeps(AID)
    pkg, install = cart_manager._removal()
    for _ in pkg.removed(install(console.ws), "kenny.other.moy"):
        pass
    assert left == console.keeps(OTHER) == set()


def test_an_app_deleted_and_written_again_in_one_batch_keeps_everything(console):
    console.batch(GONE, *console.written("kenny.bell.moy"))
    assert next(c for c in console.ws.carts.all if c["id"] == AID)["title"] == "Again"
    assert console.keeps(AID) == set(KEPT)


def test_an_app_moved_to_another_folder_keeps_what_goes_by_its_id(console):
    console.batch(GONE, *console.written("bell.moy"))
    assert {"its consent", "its keys", "its secrets", "its prefs", "its service",
            "its service's switch"} <= console.keeps(AID)


def test_another_app_in_the_same_folder_starts_with_nothing_of_the_old_one(console):
    console.batch(GONE, *console.written("kenny.bell.moy", "kenny.new"))
    assert console.keeps(AID) == {"its install record", "the files it wrote"}, "the folder's own"
    assert not console.ws.consent.get("kenny.new")


def test_one_the_store_does_not_answer_for_waits_for_the_next_look(console, monkeypatch):
    no_folder = console.ws.carts._no_folder
    monkeypatch.setattr(console.ws.carts, "_no_folder", lambda path: False)
    console.batch(GONE)
    assert console.keeps(AID) == set(KEPT)
    monkeypatch.setattr(console.ws.carts, "_no_folder", no_folder)
    console.batch(*console.written("kenny.third.moy", "kenny.third"))
    assert console.keeps(AID) == set()


def test_one_deleted_while_no_console_ran_goes_by_its_record_and_folder(console):
    """A console back from a game that had its memory never listed it."""
    console.batch(GONE, poll=False)
    console.ws.carts.rescan()
    assert not any(c["id"] == AID for c in console.ws.carts.all)
    console.h.poll()
    assert console.keeps(AID) == set()
    assert console.keeps(OTHER) == set(KEPT)


def test_a_store_that_fails_partway_is_asked_again(console, monkeypatch):
    pkg = cart_manager._removal()[0]
    departed = pkg.departed

    def fails(inst, carts):
        raise OSError(5, "EIO")
        yield
    monkeypatch.setattr(pkg, "departed", fails)
    console.batch(GONE)
    monkeypatch.setattr(pkg, "departed", departed)
    console.batch(*console.written("kenny.third.moy", "kenny.third"))
    assert console.keeps(AID) == set()
