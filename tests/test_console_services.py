"""Settings' Access group on the host: the Console password page
(runtime/system/password_ui.py) and the Services page
(runtime/system/services_ui.py over runtime/system/console_services.py),
SSH's switch (ssh_service.SWITCH) and an app service's (the scheduler's
ON AND OFF), each kept across a reboot."""

import os
import shutil
import sys

import pytest

from runtime import app_perms
from runtime import host_app
from runtime import ssh_service
from runtime import scheduler as S
from runtime import console_services as CS
from test_shell_goldens import MESH_APP
from test_settings_layer_pixels import _SshServer

DT = 1 / 30


@pytest.fixture
def ssh(monkeypatch):
    server = _SshServer()
    monkeypatch.setattr(ssh_service, "_N", server)
    monkeypatch.setitem(ssh_service._state, "serving", False)
    return server


@pytest.fixture
def ws(tmp_path):
    w = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(320, 240))
    yield w
    S.SCHED.reset()


@pytest.fixture
def mesh(ws):
    from runtime.host import lora_sim
    shutil.copytree(MESH_APP, os.path.join(str(ws.carts_root), "moymesh.moy"))
    ws.carts.rescan()
    lora_sim.install()
    yield [c for c in ws.carts.all if c.get("id") == "moymesh"][0]
    lora_sim.remove()


def frames(ws, n=3):
    for _ in range(n):
        ws.frame(DT)


def rows(ws):
    return {r["id"]: r for r in CS.listed(ws)}


# -- SSH's switch ---------------------------------------------------------------

def test_ssh_is_listed_only_where_the_image_carries_the_server(ws, monkeypatch):
    monkeypatch.setattr(ssh_service, "_N", None)
    assert CS.SSH not in rows(ws)


def test_ssh_without_a_password_is_off_and_says_what_turning_it_on_needs(ws, ssh):
    r = rows(ws)[CS.SSH]
    assert not r["on"] and r["need"] == CS.SSH_NEEDS
    CS.turn(ws, CS.SSH, True)
    assert not ssh.on and ws.system.get(ssh_service.SWITCH) is True


def test_the_ssh_switch_is_kept_and_a_password_set_while_off_serves_nothing(ws, ssh):
    CS.turn(ws, CS.SSH, False)
    assert ssh_service.set_password(ws, "moonbeam42")
    assert not ssh.on and not rows(ws)[CS.SSH]["on"]
    assert not ssh_service.start(ws)
    CS.turn(ws, CS.SSH, True)
    assert ssh.on and rows(ws)[CS.SSH]["on"] and rows(ws)[CS.SSH]["need"] == ""
    CS.turn(ws, CS.SSH, False)
    assert not ssh.on
    ws.spine.load_system()                         # the rows as a reboot reads them
    assert ws.system.get(ssh_service.SWITCH) is False


def test_the_switches_cross_only_from_a_zero_s_page():
    """A console's switches are its glass's; a Zero's services' and its SSH
    server's are its page's, its only screen (moy_sync.HEADLESS_KEYS), where
    its person chooses what to turn off when they do not fit together
    (owner, 2026-12-09)."""
    from runtime import moy_sync
    assert moy_sync.key_class(ssh_service.SWITCH) == moy_sync.BOARD
    assert moy_sync.key_class(S.RUN_KEY) == moy_sync.BOARD
    assert moy_sync.key_class(S.RUN_KEY, headless=True) == moy_sync.PORTABLE
    assert moy_sync.key_class(ssh_service.SWITCH, headless=True) == moy_sync.PORTABLE


# -- an app's service -----------------------------------------------------------

def test_an_app_service_is_listed_where_the_console_has_what_it_requires(ws, mesh):
    r = rows(ws)["app:moymesh"]
    assert r["title"] == "Moy Mesh" and not r["on"]
    from runtime.host import lora_sim
    lora_sim.remove()
    assert "app:moymesh" not in rows(ws)          # no radio: Moy Mesh's lora is required


def test_an_app_service_turned_on_starts_and_starts_at_boot(ws, mesh, monkeypatch):
    started = []
    monkeypatch.setattr(S, "start_cart", lambda w, c, sched=None: started.append(c["id"]))
    CS.turn(ws, "app:moymesh", True)
    assert started == ["moymesh"]
    assert S.SCHED.choice("moymesh") is True and rows(ws)["app:moymesh"]["on"]
    assert S.wants_autostart(ws, mesh)            # its manifest asks no autostart: the choice does


def test_a_row_says_its_service_runs_and_what_it_holds(ws, mesh, monkeypatch):
    p = S.Proc(41, S.SERVICE, "moymesh", None)
    assert rows(ws)["app:moymesh"]["ram"] == ""
    was = CS.live(ws)
    monkeypatch.setitem(S.SCHED.procs, 41, p)
    assert rows(ws)["app:moymesh"]["ram"] == CS.RUNNING and CS.live(ws) != was
    p.mem, p.held = 20 * 1024, 36 * 1024 + 1
    r = rows(ws)["app:moymesh"]
    assert r["ram"] == "Running, with 37 KB of memory" and r["on"] and not r["fixed"]
    p.state = S.STOPPING
    assert rows(ws)["app:moymesh"]["ram"] == "" and CS.live(ws) == was


def test_a_console_s_page_lists_its_service_with_no_switch(ws, mesh):
    """A console with a screen names no budget: its own Settings has the
    switch of a service that runs there."""
    try:
        S.on_board(("moymesh",))
        r = rows(ws)["app:moymesh"]
        assert r["fixed"] and r["on"] and r["line"] == CS.CONSOLE_LINE
    finally:
        S.on_board(())


def test_a_page_is_told_which_services_run_on_this_console(ws, mesh, monkeypatch):
    """Its windows reach them over the live socket, and it starts none of
    its own; an ended one is no longer the console's."""
    from runtime import net_binding
    said = []
    monkeypatch.setattr(net_binding, "live_serve", lambda app, on: said.append((app, on)),
                        raising=False)
    monkeypatch.setitem(sys.modules, "moy_net", net_binding)
    cart = {"id": "io.example.t", "title": "T", "type": "service", "runtime": "python",
            "src": "import moybyte\nmoybyte.every(1000, lambda: None)\n", "permissions": [],
            "required": [], "path": "/carts/t.moy"}
    S.attach(ws)
    pid = S.SCHED.start(cart, None, app_perms.services(ws), None, ws, cart)
    app = S.SCHED.app_id(pid, cart)
    assert pid and said == [(app, True)]
    S.SCHED.stop(pid)
    S.SCHED.tick()
    assert said == [(app, True), (app, False)]


def test_an_app_service_turned_off_is_refused_its_app_s_start(ws, mesh, monkeypatch):
    CS.turn(ws, "app:moymesh", False)
    assert S.SCHED.choice("moymesh") is False and not rows(ws)["app:moymesh"]["on"]
    assert not S.wants_autostart(ws, mesh)
    S.attach(ws)
    monkeypatch.setattr(S.SCHED, "_own_cart", lambda pid: mesh)
    assert S.SCHED.own(5, "start") == 0
    assert "moymesh" not in S.SCHED.asked
    ws.system.set(S.RUN_KEY, {})                  # no choice: as its manifest asks
    assert S.SCHED.own(5, "start") == 0 and S.SCHED.asked["moymesh"][1] == "start"


@pytest.fixture
def zero():
    """This page served by a Zero that runs services (its live socket's 'H',
    scheduler.on_board), none of them yet."""
    S.on_board((), budget=(256, 200))
    yield
    S.on_board(())
    S.BOARD_BUDGET = None
    S.TOLD.clear()


def test_a_zeros_page_lists_its_services_and_leaves_their_start_to_it(ws, mesh, zero,
                                                                      monkeypatch):
    """The page a Zero serves lists that Zero's apps' services though it has
    no radio of its own, as running on the board; a switch turned there is
    kept (it crosses to the Zero, which starts or stops the service:
    tests/test_zero_svc.py) and the page starts nothing of its own."""
    from runtime.host import lora_sim
    lora_sim.remove()
    started = []
    monkeypatch.setattr(S, "start_cart", lambda w, c, sched=None: started.append(c["id"]))
    r = rows(ws)["app:moymesh"]
    assert not r["on"] and r["line"] == CS.BOARD_LINE % "Moy Mesh" and r["need"] == ""
    CS.turn(ws, "app:moymesh", True)
    assert S.SCHED.choice("moymesh") is True and started == []
    S.on_board(("moymesh",), budget=(256, 100))
    ws.system.set(S.RUN_KEY, {})
    assert rows(ws)["app:moymesh"]["on"], "with no choice kept, on while the Zero runs it"
    S.on_board((), budget=(16, 8))
    assert "app:moymesh" not in rows(ws), "one the Zero cannot hold needs what the page lacks"
    lora_sim.install()                            # a page with the radio relayed
    CS.turn(ws, "app:moymesh", True)
    assert started == ["moymesh"], "one the Zero's budget cannot hold runs in the page"


REPORT = {"free": 21, "ram": {"ssh": 29, "moymesh": 0}, "no": ["moymesh"]}


def test_a_zeros_page_shows_the_ram_each_takes_and_what_it_refused(ws, mesh, zero,
                                                                   monkeypatch):
    """The Zero's report (scheduler.BOARD_RAM, device/zero_svc.py's THE
    REPORT): each row the RAM it holds there and the page what is free; a
    service the Zero refused for memory is listed though the page lacks its
    radio, says "Can't start Moy Mesh: not enough memory", and the person
    is told once, the notice opening Settings, Running in the background, where they choose
    what to turn off (owner, 2026-12-09). The Zero's SSH server has its
    row, its switch crossing to the Zero."""
    import services_ui as V
    from notifications import NOTES
    from runtime.host import lora_sim
    lora_sim.remove()
    monkeypatch.setattr(ssh_service, "_N", None)
    S.on_board((), budget=(40, 40), report=REPORT)
    r = rows(ws)
    assert r["app:moymesh"]["need"] == "Can't start Moy Mesh: not enough memory."
    assert r["app:moymesh"]["ram"] == "" and r["app:moymesh"]["line"] == CS.BOARD_LINE % "Moy Mesh"
    assert r[CS.SSH]["ram"] == "Running, with 29 KB of memory" and r[CS.SSH]["need"] == ""
    assert r[CS.SSH]["on"] and r[CS.SSH]["line"] == CS.BOARD_SSH_LINE
    assert CS.free_line() == "The board has 21 KB of memory free."
    assert S.board_reason({"id": "moymesh", "title": "Moy Mesh"}) == \
        "Can't start Moy Mesh: not enough memory."
    S.tell_refused(ws)
    S.tell_refused(ws)
    told = [n for n in NOTES.list if n.summary == "Can't start Moy Mesh: not enough memory"]
    assert len(told) == 1, "told once"
    NOTES.act(told[0].id)
    frames(ws)
    sl = ws.settings_layer
    assert sl.page == "services"
    eng = sl.services.page
    assert _page_state(eng)["free"] == "The board has 21 KB of memory free."
    CS.turn(ws, CS.SSH, False)
    assert ws.system.get(ssh_service.SWITCH) is False, "the switch the Zero reads"
    S.on_board(("moymesh",), budget=(40, 16), report={"free": 40, "ram": {"ssh": 0, "moymesh": 37},
                                                     "no": []})
    r = rows(ws)
    assert r["app:moymesh"]["ram"] == "Running, with 37 KB of memory" and r["app:moymesh"]["need"] == ""
    S.tell_refused(ws)
    assert S.TOLD == set(), "a refusal that passed may be told again"
    S.on_board(())


@pytest.mark.first_run
def test_an_app_never_opened_says_it_asks_first(ws, mesh):
    assert rows(ws)["app:moymesh"]["need"] == CS.APP_UNASKED


@pytest.mark.first_run
def test_a_zeros_service_that_waits_for_a_yes_says_so_and_its_switch_is_one(ws, mesh, zero):
    """The Zero starts none by itself without a yes (zero_svc.asked), so its
    row is off and says why; turned on, the Zero runs it."""
    mesh_cart = next(c for c in ws.carts.all if c["id"] == "moymesh")
    mesh_cart["permissions"] = list(mesh_cart.get("permissions") or ()) + ["autostart"]
    r = rows(ws)["app:moymesh"]
    assert not r["on"] and r["need"] == CS.BOARD_UNASKED
    CS.turn(ws, "app:moymesh", True)
    r = rows(ws)["app:moymesh"]
    assert r["on"] and r["need"] == ""


# -- the pages ------------------------------------------------------------------

def _page_state(eng):
    return eng.s._v


def _put(eng, **v):
    import password_ui as P
    import uitree as ui

    def fn():
        for k, x in v.items():
            setattr(P.s, k, x)
    eng.run(fn, action=None)
    ui.commit(eng)


def _act(eng, fn, name):
    import uitree as ui
    eng.run(fn, action=name)
    ui.commit(eng)


def test_the_password_page_sets_changes_and_removes_it(ws, ssh):
    import password_ui as P
    assert not ssh_service.switched_on(ws), "a console's SSH is off until turned on (#256)"
    ws.system.set(ssh_service.SWITCH, True)         # turned on in Services
    ws.open_settings()
    sl = ws.settings_layer
    frames(ws)
    assert sl._pw_word == "Not set"
    sl.open_page("password")
    frames(ws)
    eng = sl.password.page
    _put(eng, pw="short", again="short")
    _act(eng, P.save, "save")
    assert _page_state(eng)["msg"] == P.SHORT and not ssh_service.is_set(ws)
    _put(eng, pw="moonbeam42", again="moonbeam43")
    _act(eng, P.save, "save")
    assert _page_state(eng)["msg"] == P.DIFFER and not ssh_service.is_set(ws)
    _put(eng, again="moonbeam42")
    _act(eng, P.save, "save")
    assert ssh_service.is_password(ws, "moonbeam42") and ssh.on
    assert _page_state(eng)["pw"] == "" and _page_state(eng)["again"] == ""
    assert sl._pw_word == "Set" and sl.pw_gen == 1
    _act(eng, P.remove, "remove")
    assert _page_state(eng)["asking"]
    assert sl.back() and not _page_state(eng)["asking"] and sl.page == "password"
    _act(eng, P.remove, "remove")
    _act(eng, P.remove_yes, "remove_yes")
    assert not ssh_service.is_set(ws) and not ssh.on and sl._pw_word == "Not set"


def test_turning_ssh_on_with_no_password_opens_the_password_page(ws, ssh):
    import services_ui as V
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("services")
    frames(ws)
    eng = sl.services.page
    CS.turn(ws, CS.SSH, False)

    class Row:                                      # the toggle flipped: its row hands its new value
        id, on = CS.SSH, True
    eng.run(V.turn, Row(), action="turn")
    frames(ws)
    assert sl.page == "password" and sl.showing("services")
    assert ssh_service.switched_on(ws) and not ssh.on
    ssh_service.set_password(ws, "moonbeam42")
    sl._pw_done("set")
    sl.close_page()
    frames(ws)
    assert ssh.on
    assert [r.on for r in _page_state(eng)["svcs"] if r.id == CS.SSH] == [True]


def test_a_console_served_page_keeps_no_password_row(ws):
    ws.open_settings()
    sl = ws.settings_layer
    keys = [r[0] for r in sl._settings_rows()]
    assert "password" in keys and "services" in keys
    ws.cart_board = object()
    assert "password" not in [r[0] for r in sl._settings_rows()]


# -- THE SRAM BUDGET (native/moy_play/moy_play.h) ----------------------------------

def test_a_service_start_that_would_cross_the_floor_is_refused_and_told(ws, mesh):
    """On a console with a line, a service's start that would take the
    internal heap under the board's floor is refused before anything is
    made, the person told "not enough memory", the notice opening Settings,
    Services; with room again it starts."""
    from runtime import moy_play as mp
    from notifications import NOTES
    mp.share_use("tdeck")
    try:
        line = mp.sram()
        floor, need = line[0], line[1 + mp.SRAM_SVCS]
        mp.sram_free(floor + need - 1)
        assert S.start_cart(ws, mesh) is None
        assert S.SCHED.find(S.service_name(mesh)) is None
        told = [n for n in NOTES.list if n.summary == S.NO_MEMORY % "Moy Mesh"]
        assert len(told) == 1
        NOTES.act(told[0].id)
        frames(ws)
        assert ws.settings_layer.page == "services"
        mp.sram_free(floor + need)
        assert S.start_cart(ws, mesh) is not None
    finally:
        mp.sram_free(None)
        mp.share_use(None)
