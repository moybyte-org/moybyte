"""Moy Home pushed by hand, its home signed in by a person's yes and its page arranged, then its next
version from a signed index (Get Carts' install): the sign-in, the arrangement and what else it keeps stay."""

import json
from pathlib import Path

import pytest

from cart_store_fixtures import MemNet, Repo
from runtime import cart_index as ci, signin, ssh_computers
from runtime.host import moy_http as N
from test_moyhome_pages import Hand
from test_pkg import BASE, _role, _sign, keys  # noqa: F401
from test_signin import lib  # noqa: F401
from test_signin_proof import P_CHECKED, P_YES
from test_signin_token import T, srv  # noqa: F401

ID = "moyhome"


@pytest.fixture
def home(tmp_path):
    N.vault_reset()
    a = Hand(tmp_path)
    yield a
    a.ws.spine.exit()
    a.home.close()
    signin.stop()
    N.vault_reset()


@pytest.fixture
def ws(home):
    return home.ws


def _next(folder):
    """The cart's files as its next version has them: one script changed, the manifest's version one up."""
    files = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    man = json.loads(files["manifest.json"])
    man["version"] += 1
    files["manifest.json"] = json.dumps(man).encode()
    files["main.lua"] += b"\n-- the next version\n"
    return files, man


def test_the_next_version_from_a_signed_index_keeps_the_sign_in_and_the_arrangement(home, ws, T, keys):  # noqa: F811
    pid = lambda: ws.run.player.pid
    ssh_computers.set_dev(ws, True)
    folder = Path(next(c["path"] for c in ws.carts.all if c.get("id") == ID))
    assert N.code_put(ID, 1, N.proof_sums(pid())) == 0 and N.proof_of(pid()) == P_YES       # (the page's yes)
    T.signed_in(ID)
    kept = {"tree_up": ["col", [2, 1], "weather", "clock"], "things": [{"id": "light.lamp", "name": "Lamp"}], "talker": "x"}
    home.lua("for k, v in pairs(JSON.read([==[%s]==])) do prefs.set(k, v) end" % json.dumps(kept))
    home.frames(3)
    files, man = _next(folder)
    repo = Repo(BASE)
    repo.add(ID, version=man["version"], runtime="lua", name="Moy Home", files=files, moybyte=man["moybyte"])
    repo.files["index.json"] = _sign(repo.index())
    ci.save_sources(ws.carts_root, [repo.url("index.json")])
    ws.cart_net = MemNet(repo.routes())
    ws.spine.exit()
    home.drv.frame(1 / 30)
    before = signin.rows()
    assert [r[3] for r in before] == [True]
    code, out, err = _role(ws, "pkg", "install", "-y", ID)
    assert code == 0, (out, err)
    assert (folder / "main.lua").read_bytes().endswith(b"-- the next version\n")
    assert [c["path"] for c in ws.carts.all if c.get("id") == ID] == [str(folder)], "one Moy Home"
    ssh_computers.set_dev(ws, False)
    ws.home.launch_named("Moy Home")
    home.frames(30)
    assert N.proof_of(pid()) == P_CHECKED
    assert signin.rows() == before
    assert json.loads(home.value("JSON.text({ tree_up = prefs.get('tree_up'), things = prefs.get('things'), "
                                 "talker = prefs.get('talker') })")) == kept


def test_home_says_that_nobody_warns_while_it_is_away_where_its_service_is_not_let_in(home, ws):
    from runtime.scheduler import SCHED
    assert home.value("#(prefs.get('calls') or {}) > 0") == "true" and home.value("home_now().shown.deaf") == "false"
    svc = SCHED.find(ID)
    if svc is not None:
        SCHED.stop(svc.pid)
        home.frames(5)
    N.vault_reset()
    home.lua("moybyte.service_start()")
    for _ in range(300):
        home.frames()
        if home.value("home_now().shown.deaf") == "true":
            break
    assert home.value("home_now().shown.deaf") == "true" and SCHED.find(ID) is None, "it ends quietly"
    assert ws.notice_up is None
