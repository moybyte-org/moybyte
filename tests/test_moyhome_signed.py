"""Moy Home pushed by hand with a yes for its page's scripts alone, then its
next version from a signed index: its service has the sign-in, with no new yes."""

import json
import time
from pathlib import Path

import pytest

from cart_store_fixtures import MemNet, Repo
from runtime import cart_index as ci, signin, ssh_computers
from runtime.host import moy_http as N
from runtime.scheduler import SCHED
from test_moyhome_pages import Hand
from test_pkg import BASE, _role, _sign, keys  # noqa: F401
from test_signin import lib  # noqa: F401
from test_signin_proof import P_CHECKED, P_YES
from test_signin_token import T, srv  # noqa: F401

ID = "moyhome"


@pytest.fixture
def home(tmp_path):
    N.vault_reset()
    signin._changed.clear()
    a = Hand(tmp_path)
    yield a
    a.ws.spine.exit()
    a.home.close()
    signin.stop()
    N.vault_reset()


@pytest.fixture
def ws(home):
    return home.ws


def _serving(home):
    """The pid of Moy Home's service, started when it is not running."""
    if SCHED.find(ID) is None:
        home.lua("moybyte.service_start()")
    for _ in range(200):
        home.frames()
        p = SCHED.find(ID)
        if p is not None:
            return p.pid
    raise AssertionError("no service")


def test_a_signed_next_version_gives_the_service_the_sign_in(home, ws, T, keys):  # noqa: F811
    pid = lambda: ws.run.player.pid
    ssh_computers.set_dev(ws, True)
    folder = Path(next(c["path"] for c in ws.carts.all if c.get("id") == ID))
    if SCHED.find(ID) is not None:
        SCHED.stop(SCHED.find(ID).pid)
        home.frames(5)
    assert N.code_put(ID, 1, N.proof_sums(pid())) == 0 and N.proof_of(pid()) == P_YES
    T.signed_in(ID)
    before = signin.rows()
    home.lua("moybyte.service_start()")
    t = time.time()
    while home.value("home_now().shown.link") != "out" and time.time() - t < 15:
        home.frames()
        time.sleep(0.005)
    assert home.value("home_now().shown.link") == "out", "the yes was for the page's scripts: the service is let in nowhere"

    files = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    man = json.loads(files["manifest.json"])
    man["version"] += 1
    files["manifest.json"] = json.dumps(man).encode()
    repo = Repo(BASE)
    repo.add(ID, version=man["version"], runtime="lua", name="Moy Home", files=files, moybyte=man["moybyte"])
    repo.files["index.json"] = _sign(repo.index())
    ci.save_sources(ws.carts_root, [repo.url("index.json")])
    ws.cart_net = MemNet(repo.routes())
    ws.spine.exit()
    home.drv.frame(1 / 30)
    code, out, err = _role(ws, "pkg", "install", "-y", ID)
    assert code == 0, (out, err)
    ssh_computers.set_dev(ws, False)
    ws.home.launch_named("Moy Home")
    home.frames(30)
    assert N.proof_of(pid()) == P_CHECKED
    assert N.proof_of(_serving(home)) == P_CHECKED
    assert signin.rows() == before and ws.signin.step in (None, ""), "and nobody was asked again"
