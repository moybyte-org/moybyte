"""Whose sign-in it is (native/moy_net/moy_proof.h): an app has one while every
script it runs is one the console holds for it, by the bytes the loaders read."""

import hashlib
import json
import shutil

import pytest

from runtime import app_perms, app_secrets, front, pkg, signin, ssh_computers
from runtime import moy_http as N
from test_signin import lib  # noqa: F401 -- a fixture
from test_signin_token import T, srv  # noqa: F401 -- fixtures
from ws_helpers import build_ws, make_drv, no_unlock_banner, open_cart

NAME = "home"
ID = "t.house"
P_NONE, P_OTHER, P_YES, P_CHECKED = range(4)
MAIN = """
n = 0
function _update() n = n + 1 end
function _draw() end
function signin(a) local ok, r = pcall(moybyte.sign_in, a[1], a[2]); OUT = ok and (r == true and 1 or r == false and 0 or r) or "BAD" end
function state(a) OUT = moybyte.signed_in(a[1]) end
function get(a)
    local ok, r, why = pcall(moybyte.http.request, a[1], "GET", "", "", 1024, "home")
    OUT = ok and r and "sent" or "refused"
end
"""
CALLS = "function _x() end\n"


def _args(*a):
    return json.dumps([list(a)])


class App:
    """The app in its folder, on a console."""

    def __init__(self, tmp_path, ws, srv):  # noqa: F811
        self.dir = tmp_path / "carts" / "house.moy"
        self.ws, self.srv = ws, srv
        self.drv = make_drv(ws)
        self.drv.frame(1 / 30)

    def files(self):
        return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in self.dir.iterdir()}

    def open(self):
        open_cart(self.ws, "House")
        for _ in range(3):
            self.drv.frame(1 / 30)
        pl = self.ws.run.player
        assert pl.cart_error is None, pl.cart_error
        self.pid = pl.pid
        return N.proof_of(pl.pid)

    def cart(self):
        return next(c for c in self.ws.carts.all if c["title"] == "House")

    def again(self):
        was = self.pid
        self.ws.home.go_home()
        self.drv.frame(1 / 30)
        got = self.open()
        assert self.pid != was
        return got

    def ask(self, verb, *a):
        lua = self.ws.run.player.lua
        assert lua.call(verb, _args(*a)) is None
        for _ in range(2):
            self.drv.frame(1 / 30)
        return lua.get_global("OUT")

    def edit(self, name="part.lua", text="-- changed\n"):
        with open(self.dir / name, "a") as f:
            f.write(text)


@pytest.fixture
def ws(tmp_path):
    folder = tmp_path / "carts" / "house.moy"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({
        "title": "House", "id": ID, "runtime": "lua", "main": "main.lua", "type": "app",
        "sources": ["part.lua", "main.lua"],
        "moybyte": {"api": 30, "permissions": ["signin", "http"]}}))
    (folder / "main.lua").write_text(MAIN)
    (folder / "part.lua").write_text(CALLS)
    w = no_unlock_banner(build_ws(tmp_path))
    if "lua" not in w.runtimes:
        pytest.skip("no host Lua tier")
    N.vault_reset()
    signin._left.clear()
    signin._wants.clear()
    signin._said.clear()
    signin._changed.clear()
    yield w
    w.signin.leave()
    signin.stop()
    if signin._radio[0] is not None:
        signin._let_go()
    N.vault_reset()
    N.reset()


@pytest.fixture
def A(tmp_path, ws, T, srv):  # noqa: F811
    return App(tmp_path, ws, srv)


def _signed_in(T, app=ID):  # noqa: F811
    T.signed_in(app)


def test_the_version_an_index_listed_is_signed_in_and_a_changed_one_is_not(A, T):  # noqa: F811
    signin.vouch(ID, A.files())
    _signed_in(T)
    assert A.open() == P_CHECKED
    assert A.ask("state", NAME) in (1, 2)
    T.go()
    assert A.ask("state", NAME) == 1 and A.ask("get", A.srv.url + "/api/") == "sent"
    A.edit()
    assert N.proof_of(A.pid) == P_CHECKED, "what runs is what was read"
    assert A.again() == P_OTHER
    assert A.ask("state", NAME) == 0 and A.ask("get", A.srv.url + "/api/") == "refused"
    assert "isn't signed in" in str(A.ws.notice_up) and "Get Carts" in str(A.ws.notice_up)
    A.ws.notices.withdraw(A.ws.notice_up[0])
    assert A.again() == P_OTHER and A.ws.notice_up is None, "said once"
    assert signin.lost(ID)


def test_the_listed_scripts_back_on_the_shelf_end_the_mark(A, T):  # noqa: F811
    signin.vouch(ID, A.files())
    _signed_in(T)
    was = (A.dir / "part.lua").read_text()
    A.edit()
    assert A.open() == P_OTHER and signin.lost(ID)
    (A.dir / "part.lua").write_text(was)
    assert A.again() == P_CHECKED and not signin.lost(ID)


@pytest.mark.parametrize("how", ("one more", "in its place", "main", "left out"))
def test_a_script_nobody_listed_ends_it(A, T, how):  # noqa: F811
    signin.vouch(ID, A.files())
    man = json.loads((A.dir / "manifest.json").read_text())
    if how == "main":
        A.edit("main.lua")
    else:
        (A.dir / "more.lua").write_text("extra = 1\n")
        man["sources"] = {"one more": ["part.lua", "more.lua"], "in its place": ["more.lua"],
                          "left out": []}[how] + ["main.lua"]
        (A.dir / "manifest.json").write_text(json.dumps(man))
    assert A.open() == (P_CHECKED if how == "left out" else P_OTHER), \
        "a script fewer is none that was changed (moy_proof.h)"


def test_an_app_nobody_checked_needs_developer_access_and_a_yes(A, T, monkeypatch):  # noqa: F811
    assert A.open() == P_OTHER
    page = A.ws.signin
    assert A.ask("signin", NAME, A.srv.url) == 1
    assert page.step == "over" and "can't check" in page.why[0] and "Developer access" in page.why[2]
    page.leave()
    assert A.ask("signin", NAME, A.srv.url) == 0, "not again at once"
    signin._left.clear()
    ssh_computers.set_dev(A.ws, True)
    monkeypatch.setattr(page, "_show", lambda: setattr(page, "step", "phone"))
    assert A.ask("signin", NAME, A.srv.url) == 1 and page.step == "look" and page.pushed
    # The phone and the home are test_signin_page's; the yes is this one's.
    T.phone()
    assert T.begin(ID) == 0
    T.go()
    page.step = "yes"
    page.answer(True)
    assert page.good and N.proof_of(A.pid) == P_YES
    page.leave()
    A.drv.frame(1 / 30)
    assert A.ask("state", NAME) in (1, 2)
    ssh_computers.set_dev(A.ws, False)
    assert A.ask("state", NAME) == 0 and A.ask("get", A.srv.url + "/api/") == "refused"
    ssh_computers.set_dev(A.ws, True)
    assert A.ask("state", NAME) in (1, 2)
    A.edit()
    assert A.again() == P_OTHER and A.ask("state", NAME) == 0


def test_an_update_signs_nobody_out_wherever_it_is_cut(A, T):  # noqa: F811
    signin.vouch(ID, A.files())
    old = str(A.dir) + ".kept"
    shutil.copytree(A.dir, old)
    A.edit()
    new = A.files()
    signin.vouch(ID, new)                       # before the new files land
    now = str(A.dir) + ".new"
    A.dir.rename(now)
    shutil.copytree(old, A.dir)
    assert A.open() == P_CHECKED, "cut before the rename: the old one"
    shutil.rmtree(A.dir)
    shutil.copytree(now, A.dir)
    assert A.again() == P_CHECKED, "cut after it: the new one"
    shutil.rmtree(A.dir)
    shutil.copytree(old, A.dir)
    assert A.again() == P_OTHER, "a start found the new one: the old one's time is over"


def _put(A, folder):
    shutil.rmtree(A.dir)
    shutil.copytree(folder, A.dir)


def _version(A, tmp_path, name):  # noqa: F811
    """Another version of the app, in a folder beside the shelf: its files."""
    A.edit(text="-- %s\n" % name)
    shutil.copytree(A.dir, tmp_path / name)
    return A.files()


def test_an_update_tried_again_or_followed_by_another_forgets_no_shelf(A, T, tmp_path):  # noqa: F811
    v = [_version(A, tmp_path, "v%d" % k) for k in range(4)]
    _put(A, tmp_path / "v0")
    signin.vouch(ID, v[0])
    for k in (1, 1, 2, 1):                      # cut before the rename, every one
        signin.vouch(ID, v[k])
        assert A.open() == P_CHECKED, k
        A.ws.home.go_home()
    _put(A, tmp_path / "v2")                    # one of them landed after all
    assert A.open() == P_CHECKED
    signin.vouch(ID, v[2])
    assert A.again() == P_CHECKED
    _put(A, tmp_path / "v0")
    assert A.again() == P_OTHER


def test_the_copy_that_runs_while_an_update_lands_stays_signed_in(A, T):  # noqa: F811
    signin.vouch(ID, A.files())
    _signed_in(T)
    A.open()
    T.go()
    A.edit()
    signin.vouch(ID, A.files())
    signin.started(A.ws, A.pid, A.cart())       # one more start of the old one
    assert N.proof_of(A.pid) == P_CHECKED and A.ask("state", NAME) == 1


def test_an_app_the_flash_knows_nothing_of_is_fetched_again_for_its_sign_in(A, T):  # noqa: F811
    """A new flash under an old card, another console's backup, a fifth app."""
    class Inst:
        def find(self, folder):
            return A.cart()
    assert pkg.again(Inst(), "house.moy")
    signin.vouch(ID, A.files())
    assert not pkg.again(Inst(), "house.moy") and A.open() == P_CHECKED
    A.edit()
    assert A.again() == P_OTHER and pkg.again(Inst(), "house.moy")
    signin.vouch(ID, A.files())
    assert not pkg.again(Inst(), "house.moy")
    A.cart()["permissions"] = []
    assert not pkg.again(Inst(), "house.moy")


def test_a_withdrawn_older_version_put_back_on_the_card_is_signed_out(A, T, tmp_path):  # noqa: F811
    """An update landed and was never started, and the index withdraws the version before it."""
    class Inst:
        root = consent = op = None

        def find(self, folder):
            return A.cart()

        def revoke(self, app, on):
            return False
    inst = Inst()
    inst.root = lambda: "/x"
    inst.consent = lambda: inst
    v = [_version(A, tmp_path, "v%d" % k) for k in range(2)]
    signin.vouch(ID, v[0])
    signin.vouch(ID, v[1])
    for has, want in ((v[0], P_CHECKED), (v[1], P_OTHER)):     # the record names what is on the shelf
        inst.op = lambda fn: {"bad.moy": {"index": "u", "id": ID, "version": 2, "files": {"main.lua": "zz"}},
                              "house.moy": {"index": "u", "id": ID, "version": 2, "files":
                                            {n: h for n, h in has.items()}}}  # noqa: B023
        assert pkg.revocations(inst, {"u": {ID: [1]}}) == []
        _put(A, tmp_path / "v0")
        A.ws.home.go_home()
        assert A.open() == want


@pytest.mark.parametrize("shelf", ("asks for nothing", "gone"))
def test_a_withdrawn_app_is_signed_out_whatever_its_folder_says(A, T, shelf):  # noqa: F811
    class Inst:
        def find(self, folder):
            return None if shelf == "gone" else dict(A.cart(), permissions=[])

        def consent(self):
            return self

        def revoke(self, app, on):
            return True
    signin.vouch(ID, A.files())
    _signed_in(T)
    signin.stop()
    signin._shown[0] = None
    pkg._mark(Inst(), "house.moy", ID, True)
    assert [r[3] for r in signin.rows()] == [False] and signin._timer[0] is not None, "taken back at the home too"
    assert A.open() == P_OTHER


def test_an_app_a_person_said_yes_to_stays_signed_in_once_an_index_lists_it(A, T):  # noqa: F811
    """A cart pushed by hand and signed in by a yes: a signed index's version of it over it needs no new
    sign-in, and no Developer access from then on."""
    ssh_computers.set_dev(A.ws, True)
    assert A.open() == P_OTHER
    assert N.code_put(ID, 1, N.proof_sums(A.pid)) == 0      # (the page's yes: MOY_VAULT_SAID_YES)
    _signed_in(T)
    T.go()
    assert N.proof_of(A.pid) == P_YES and A.ask("state", NAME) in (1, 2)
    A.edit()                                                # the new version
    pkg.vouch(str(A.dir), {"folder": "house.moy", "reviewed": True}, A.files())
    ssh_computers.set_dev(A.ws, False)
    assert A.again() == P_CHECKED
    assert [r[3] for r in signin.rows()] == [True] and A.ask("state", NAME) in (1, 2)
    A.edit()
    signin.vouch(ID, A.files())                             # and the one after it
    assert A.again() == P_CHECKED and A.ask("state", NAME) in (1, 2)


def test_an_install_vouches_only_for_a_signed_index(A, T):  # noqa: F811
    stage = str(A.dir)
    pkg.vouch(stage, {"folder": "house.moy", "reviewed": True}, A.files())
    assert A.open() == P_CHECKED
    pkg.vouch(stage, {"folder": "house.moy"}, A.files())
    assert N.proof_of(A.pid) == P_OTHER


def test_a_withdrawn_version_and_a_removed_app_are_signed_out(A, T):  # noqa: F811
    for gone in (lambda: signin.unvouched(ID, A.ws), lambda: app_secrets.forget(ID)):
        signin.vouch(ID, A.files())
        _signed_in(T)
        assert [r[3] for r in signin.rows()] == [True]
        gone()
        assert not any(r[3] for r in signin.rows())
        assert A.open() == P_OTHER
        T.go()


def test_only_the_app_in_front_opens_the_page(A, T, monkeypatch):  # noqa: F811
    signin.vouch(ID, A.files())
    A.open()
    monkeypatch.setattr(front.FRONT, "on_screen", lambda: A.pid + 1)
    assert signin.ask(A.pid, NAME, A.srv.url) == 0
    monkeypatch.setattr(front.FRONT, "on_screen", lambda: A.pid)
    for name, address in (("Home", A.srv.url), (NAME, "ftp://x"), ("", A.srv.url)):
        with pytest.raises(ValueError):
            signin.ask(A.pid, name, address)
    assert A.ws.signin.step == ""


def test_text_that_is_no_file_of_the_folder_is_never_known(A, T):  # noqa: F811
    signin.vouch(ID, A.files())
    A.open()
    N.proof_watch(A.pid)
    assert N.proof_of(A.pid) == P_NONE and N.proof_sums(A.pid) == ""


def test_the_permission_asks_in_plain_words():
    assert app_perms.row("signin")[app_perms.PROMPT] == "Ask you to sign in to Home Assistant"


SERVICE = """
function moy_start() moybyte.every(1000, function() end) end
"""


def _yes(A, T, monkeypatch):  # noqa: F811
    """The sign-in page's yes for the app in front (the phone and the home are test_signin_page's)."""
    page = A.ws.signin
    signin._left.clear()
    monkeypatch.setattr(page, "_show", lambda: setattr(page, "step", "phone"))
    assert A.ask("signin", NAME, A.srv.url) == 1 and page.pushed
    if signin.rows():                   # (the one it has makes way, as `SignIn.poll` has it)
        assert N.signin_out(ID, NAME) == 0
        for _ in range(9):
            T.c.moy_token_tick()
            T.c.moy_fetch_run()
    T.phone()
    assert T.begin(ID) == 0
    T.go()
    page.step = "yes"
    asked = page.serves
    page.answer(True)
    assert page.good, page.why
    page.leave()
    A.drv.frame(1 / 30)
    return asked


def _service(A):
    from scheduler import SCHED, start_cart
    row = SCHED.find(ID)
    if row is not None:
        SCHED.stop(row.pid)
    pid = start_cart(A.ws, A.cart())
    assert pid is not None
    return N.proof_of(pid)


def _with_service(A, may=("autostart",)):
    man = json.loads((A.dir / "manifest.json").read_text())
    man["moybyte"]["entries"] = {"service": "service.lua"}
    man["moybyte"]["permissions"] += may
    (A.dir / "manifest.json").write_text(json.dumps(man))
    (A.dir / "service.lua").write_text(SERVICE)
    A.ws.carts.rescan()
    ssh_computers.set_dev(A.ws, True)


def test_a_yes_holds_for_the_app_s_own_service_and_nothing_is_said(A, T, monkeypatch):  # noqa: F811
    """A cart put on by hand, a yes, its scripts changed and a yes again: its service, which loads a
    script its window doesn't, is signed in at each of its starts."""
    _with_service(A)
    assert A.open() == P_OTHER
    assert _yes(A, T, monkeypatch), "the page says that it works in the background"
    assert N.proof_of(A.pid) == P_YES and _service(A) == P_YES
    A.edit()
    A.edit("service.lua")
    A.ws.carts.rescan()
    assert A.again() == P_OTHER and "sign in again" in str(A.ws.notice_up)
    assert _service(A) == P_OTHER
    A.ws.notices.withdraw(A.ws.notice_up[0])
    _yes(A, T, monkeypatch)
    for _ in range(2):
        assert _service(A) == P_YES
        assert A.again() == P_YES
    assert A.ws.notice_up is None
    A.edit("service.lua")
    A.ws.carts.rescan()
    assert _service(A) == P_OTHER, "a script nobody said yes to"


def test_a_service_is_signed_in_only_where_it_may_work_in_the_background(A, T, monkeypatch):  # noqa: F811
    from scheduler import SCHED
    _with_service(A)
    A.open()
    _yes(A, T, monkeypatch)
    assert _service(A) == P_YES
    pid = SCHED.find(ID).pid
    A.ws.consent.turn(ID, "autostart", False)
    assert N.proof_of(pid) == P_NONE and N.proof_of(A.pid) == P_YES, "taken away under one that runs"
    assert _service(A) == P_NONE
    A.ws.consent.turn(ID, "autostart", True)
    assert _service(A) == P_YES


def test_a_yes_covers_no_service_that_may_not_work_in_the_background(A, T, monkeypatch):  # noqa: F811
    _with_service(A, ())
    A.open()
    assert not _yes(A, T, monkeypatch) and N.proof_of(A.pid) == P_YES
    assert N.proof_sums(A.pid) == A.ws.signin.sums, "the window's scripts alone"
    assert _service(A) == P_NONE


def test_a_listed_app_s_service_goes_by_the_same_rule(A, T):  # noqa: F811
    _with_service(A)
    signin.vouch(ID, A.files())
    _signed_in(T)
    assert A.open() == P_CHECKED and _service(A) == P_CHECKED
    A.ws.consent.turn(ID, "autostart", False)
    assert _service(A) == P_NONE and A.again() == P_CHECKED


def test_a_yes_covers_the_script_the_manifest_names_and_no_other(A, T, monkeypatch):  # noqa: F811
    """Neither another script of the folder nor one the entry names outside it."""
    _with_service(A)
    (A.dir / "other.lua").write_text("-- another\n" + SERVICE)
    A.open()
    _yes(A, T, monkeypatch)
    man = json.loads((A.dir / "manifest.json").read_text())
    man["moybyte"]["entries"]["service"] = "other.lua"
    (A.dir / "manifest.json").write_text(json.dumps(man))
    A.ws.carts.rescan()
    assert _service(A) == P_OTHER
    cart = dict(A.cart(), entries={"service": "../out.lua"})
    (A.dir.parent / "out.lua").write_text(SERVICE)
    assert not signin.serves(A.ws, cart)
