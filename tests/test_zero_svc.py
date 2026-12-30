"""The Zero's on-board services (device/zero_svc.py, #256): an installed
app's Lua service, started by the board's service host as the console
starts one, under its grant and the board's budget for services.

The host runs the same host as the board over the host's twins (moycore's
services stepped at each turn, moy_app's state over the kernel's settings
rows), with Moy Mesh (tests/fixtures/apps/moymesh.moy) as the app: the
service the board is for. The host has no radio, so its service runs with
none; what it holds is the start, its chunks' order, the grant's prefs and
keys, the budget's refusal and the page's hook (scheduler.on_board)."""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest

import runtime  # noqa: F401 -- registers the twins' module names
from runtime import moy_evq, moycore, scheduler as S
from unix_mp import require_unix_mp, runtime_tree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "device"))
import zero_svc  # noqa: E402

MESH = os.path.join(ROOT, "tests", "fixtures", "apps", "moymesh.moy")


def _said_yes(root, app_id="moymesh", **rec):
    """The record an install on this board's page leaves (app_perms.Consent)."""
    from runtime import moy_docs
    rows = moy_docs.load_system(root) or {}
    rows["consent"] = {app_id: dict({"perms": ["autostart"], "off": []}, **rec)}
    moy_docs.save_system(rows, root)


def _install(root, autostart=True, kib=None, yes=True):
    dst = os.path.join(root, "moymesh.moy")
    shutil.copytree(MESH, dst)
    with open(os.path.join(dst, "manifest.json")) as f:
        m = json.load(f)
    if autostart:
        m["moybyte"]["permissions"].append("autostart")
    if kib is not None:
        m["moybyte"]["service_kib"] = kib
    with open(os.path.join(dst, "manifest.json"), "w") as f:
        json.dump(m, f)
    if yes:
        _said_yes(root)
    return dst


@pytest.fixture
def carts(tmp_path):
    root = tmp_path / "carts"
    root.mkdir()
    yield str(root)
    moycore.svc_reset()
    moy_evq.reset()


def test_moy_mesh_s_service_starts_at_boot_with_its_shared_script_first(carts):
    _install(carts)
    host = zero_svc.Services(carts)
    m = json.load(open(os.path.join(carts, "moymesh.moy", "manifest.json")))
    got = zero_svc.chunks(os.path.join(carts, "moymesh.moy"), m, zero_svc.entry_of(m))
    assert [n for _s, n in got] == ["@mesh.lua", None], "mesh.lua ahead of service.lua"
    assert host.boot() == ["moymesh"]
    for _ in range(20):
        host.turn()
    (app_id, _pid, state, heap, why), = host.info()
    assert app_id == "moymesh" and state != zero_svc.SVC_EXITED, why
    assert heap > 50 << 10, "its state's bytes, counted"
    print("Moy Mesh's service on the host: %d B" % heap)


def test_a_service_that_does_not_ask_for_autostart_waits(carts):
    _install(carts, autostart=False)
    host = zero_svc.Services(carts)
    assert host.boot() == []
    assert host.running == {}


def test_a_service_that_came_as_files_waits_for_a_yes(carts, capsys):
    """`autostart` alone started one nobody had said yes to: copied in, it
    ran at the next boot. A yes recorded or a switch set starts it, before
    the check came as after; one revoked, or its autostart turned off, waits."""
    _install(carts, yes=False)
    host = zero_svc.Services(carts)
    assert host.boot() == [] and host.running == {}
    assert "moymesh: " + zero_svc.UNASKED in capsys.readouterr().out
    for rec in ({"revoked": True}, {"off": ["autostart"]}):
        _said_yes(carts, **rec)
        assert zero_svc.Services(carts).boot() == [], rec
    _said_yes(carts, perms=None)                # opened once on the page, or made there
    assert zero_svc.Services(carts).boot() == ["moymesh"]
    moycore.svc_reset()
    from runtime import moy_docs
    moy_docs.save_system({zero_svc.RUN_KEY: {"moymesh": True}}, carts)
    assert zero_svc.Services(carts).boot() == ["moymesh"], "the switch is a yes"


@pytest.mark.parametrize("said", [
    {"moybyte": []}, {"moybyte": 5}, {"moybyte": ["entries"]}, {"id": 5}, {"title": ["x"], "id": None},
    {"main": 7}, {"sources": 5}, {"sources": [1, None]}] + [
    {"moybyte": {"entries": {"service": "service.lua"}, "permissions": p}}
    for p in (5, "autostart", {"autostart": 1}, [1], None, ["autostart", ["x"]])])
def test_a_manifest_that_says_nonsense_starts_nothing_and_the_boot_goes_on(carts, said):
    """One folder on the card must not take the boot with it, nor run."""
    _install(carts, yes=False)
    at = os.path.join(carts, "moymesh.moy", "manifest.json")
    with open(at) as f:
        m = json.load(f)
    with open(at, "w") as f:
        json.dump(dict(m, **said), f)
    host = zero_svc.Services(carts)
    assert host.boot() == [] and host.running == {}


def test_a_service_the_budget_cannot_hold_is_refused_with_the_reason(carts, monkeypatch):
    _install(carts, kib=4096)
    host = zero_svc.Services(carts)
    monkeypatch.setattr(host.svc, "svc_budget", lambda: (1024 << 10, 0))
    assert host.boot() == []
    m = json.load(open(os.path.join(carts, "moymesh.moy", "manifest.json")))
    assert host.room(zero_svc.need(m)) == ("not enough memory: it needs 4096 KB and this "
                                           "board gives its services 1024 KB, 1024 KB of it free")
    assert host.refused == {"moymesh": host.room(zero_svc.need(m))}


def test_a_start_that_would_take_the_floor_is_refused_and_tried_again(carts, monkeypatch):
    """THE FLOOR (moycore_svc.h): a start is charged its COST, the first
    start's FIRST and the budget's whole room against the internal heap's
    free bytes, and refused "not enough memory" where the page's floor
    would not stay free; the refusal is said in THE REPORT, and the service
    starts once memory comes back (`retry`, the SSH server switched off)."""
    _install(carts)
    host = zero_svc.Services(carts)
    budget, held = host.svc.svc_budget()
    budget = budget or 40 << 10
    monkeypatch.setattr(host.svc, "svc_budget", lambda: (budget, 0))
    room = {"free": 70 << 10}
    monkeypatch.setattr(host.svc, "svc_room",
                        lambda: (room["free"], 40 << 10, 12 << 10, 8 << 10), raising=False)
    assert host.boot() == []
    why = host.refused["moymesh"]
    assert why.startswith(zero_svc.NO_MEMORY + ": it would take %d KB of the 70 KB free"
                          % ((budget + (20 << 10)) >> 10)), why
    report = json.loads(host.report((29 << 10, False)))
    assert report == {"ram": {"ssh": 29}, "no": ["moymesh"], "free": 70}
    assert json.loads(host.report((29 << 10, True)))["no"] == ["moymesh", "ssh"]
    assert host.retry() == [] and "moymesh" in host.refused
    room["free"] = budget + (61 << 10)
    assert host.retry() == ["moymesh"] and host.refused == {}
    for _ in range(5):
        host.turn()
    report = json.loads(host.report())
    assert report["no"] == [] and report["ram"]["moymesh"] > 12, report
    host.stop("moymesh")


def test_a_refused_service_switched_off_is_not_tried_again(carts, monkeypatch):
    _install(carts)
    host = zero_svc.Services(carts)
    monkeypatch.setattr(host.svc, "svc_room", lambda: (0, 40 << 10, 0, 0), raising=False)
    assert host.boot() == [] and "moymesh" in host.refused
    _switch(host, carts, {"moymesh": False})
    assert host.refused == {}
    monkeypatch.setattr(host.svc, "svc_room", lambda: (1 << 20, 40 << 10, 0, 0), raising=False)
    assert host.retry() == [] and host.running == {}


def test_scripts_the_heap_cannot_hold_are_refused_and_the_boot_goes_on(carts, monkeypatch):
    # The C3's Python heap is one 64 KB block: a long service's scripts
    # raise MemoryError on read, which must leave the service to the page.
    _install(carts)
    host = zero_svc.Services(carts)

    read = zero_svc._read

    def full(path):
        if path.endswith(".lua"):
            raise MemoryError
        return read(path)

    monkeypatch.setattr(zero_svc, "_read", full)
    assert host.boot() == []
    assert host.running == {}


def test_its_console_calls_are_the_board_s(carts):
    _install(carts)
    host = zero_svc.Services(carts)
    host.boot()
    pid = host.running["moymesh"].pid
    pub = host.call(pid, "moybyte.key_make", ["node"])
    assert len(pub) == 64 and host.call(pid, "moybyte.key_public", ["node"]) == pub
    assert abs(host.call(pid, "moybyte.clock", [0]) - time.time()) <= 2
    with pytest.raises(ValueError):
        host.call(pid, "moybyte.notify", ["x"])


def test_its_clock_is_unix_seconds_where_time_counts_from_2000():
    """A board's `time.time()` counts from 2000; the service's
    `moybyte.clock()` is Unix seconds, as a console's, so a record a service
    stamps reads on the page's clock."""
    class Board:
        @staticmethod
        def time():
            return 849078670

        @staticmethod
        def gmtime(t):
            return (2000, 1, 1, 0, 0, 0, 5, 1)
    assert zero_svc.unix_now(Board) == 849078670 + 946684800
    assert abs(zero_svc.unix_now() - time.time()) <= 2


def test_the_page_starts_no_service_of_an_app_its_board_runs():
    S.on_board(("moymesh",))
    try:
        cart = {"id": "moymesh", "title": "Moy Mesh", "type": "service", "runtime": "lua",
                "src": "", "permissions": [], "required": []}
        assert S.SCHED.start(cart) is None
    finally:
        S.on_board(())


def test_the_restart_rule_is_the_console_s():
    assert (zero_svc.RESTART_WAITS_MS, zero_svc.RESTART_HEAL_MS, zero_svc.RESTART_KEY, zero_svc.POLICIES) == (
        S.MOY_RESTART_WAITS_MS, S.MOY_RESTART_HEAL_MS, S.RESTART_KEY, S.POLICIES)


def _crash(host, app_id="moymesh"):
    """The running service ended as a crash would leave it, then reaped."""
    s = host.running[app_id]
    host.svc.svc_stop(s.h)
    for _ in range(50):
        host.turn()
        if app_id not in host.running:
            return
    raise AssertionError("the service did not end")


def test_an_unasked_end_restarts_by_its_policy_ever_more_seldom(carts, monkeypatch):
    _install(carts)
    host = zero_svc.Services(carts)
    now = [0]
    monkeypatch.setattr(zero_svc, "_ticks", lambda: now[0])
    host.boot()
    _crash(host)
    assert host.pending == {}, "never (the default) leaves it down"
    host.set_policy("moymesh", zero_svc.ALWAYS)
    assert host.policy("moymesh") == zero_svc.ALWAYS
    host.start_by_hand("moymesh")
    for wait in (1000, 60000, 300000, 1800000, 1800000):
        _crash(host)
        due = host.pending["moymesh"][0]
        assert due == now[0] + wait
        host.turn()
        assert "moymesh" not in host.running, "it waits its back-off"
        now[0] = due
        host.turn()
        assert "moymesh" in host.running, "then it starts again"
    _crash(host)
    assert host.start_by_hand("moymesh") is not None and host.down == {}, \
        "a start by hand forgets the ends in a row"


def test_the_manifest_asks_and_the_person_decides(carts):
    _install(carts)
    host = zero_svc.Services(carts)
    m = {"moybyte": {"restart": "on-crash"}}
    assert host.policy("moymesh", m) == zero_svc.ON_CRASH
    assert host.policy("moymesh", {"moybyte": {"restart": 1}}) == zero_svc.NEVER
    host.set_policy("moymesh", zero_svc.NEVER)
    assert host.policy("moymesh", m) == zero_svc.NEVER


def test_what_waits_starts_as_it_is_then(carts, monkeypatch):
    """The wait may be half an hour: a policy set to `never` ends it, and an app updated meanwhile
    starts under the manifest it has now, never the permissions of the one before."""
    _install(carts)
    host = zero_svc.Services(carts)
    now = [0]
    monkeypatch.setattr(zero_svc, "_ticks", lambda: now[0])
    host.set_policy("moymesh", zero_svc.ON_CRASH)
    host.set_policy("moymesh", zero_svc.ALWAYS)
    host.boot()
    _crash(host)
    host.set_policy("moymesh", zero_svc.NEVER)
    assert host.pending == {}
    host.set_policy("moymesh", zero_svc.ALWAYS)
    host.start_by_hand("moymesh")
    _crash(host)
    folder = host.pending["moymesh"][1]
    with open(folder + "/manifest.json") as f:
        m = json.load(f)
    m["moybyte"]["permissions"] = ["prefs"]
    with open(folder + "/manifest.json", "w") as f:
        json.dump(m, f)
    got, start = [], host.start
    monkeypatch.setattr(host, "start", lambda app_id, folder, m: got.append(m) or start(app_id, folder, m))
    now[0] = 1000
    host.turn()
    assert [m["moybyte"]["permissions"] for m in got] == [["prefs"]]


def test_an_asked_stop_does_not_restart(carts):
    _install(carts)
    host = zero_svc.Services(carts)
    host.set_policy("moymesh", zero_svc.ALWAYS)
    host.boot()
    host.stop("moymesh")
    for _ in range(50):
        host.turn()
    assert "moymesh" not in host.running and host.pending == {}


def test_the_page_says_where_a_service_too_big_for_its_board_runs():
    m = {"moybyte": {"entries": {"service": "service.lua"}, "service_kib": 160}}
    assert S.service_need(m) == 160
    assert S.service_need({"moybyte": {"entries": {"service": "s.lua"}}}) == 40
    assert S.service_need({"moybyte": {}}) is None
    assert S.board_reason(m, (1024, 900)) is None
    assert S.board_reason(m, (128, 128)) == (
        "Its service runs in the page on this board: it needs 160 KB and this board "
        "gives its services 128 KB.")
    assert S.board_reason(m, (1024, 100)).endswith("gives its services 1024 KB, 100 KB of it free.")
    assert S.board_reason(m, None) is None


# -- on and off: the switches the page sets (owner, 2026-12-04) ----------------


def _cart(m):
    """Manifest `m` as the console's shelf holds a cart (its `moybyte` keys
    on top), for the console's functions."""
    return dict(m, **(m.get("moybyte") or {}))


def _switch(host, carts, run):
    """`service_run` set from the page: a system batch through the Zero's
    system root over the services' rows (zero_host.make_system)."""
    import moy_webhost
    from runtime import moy_sync
    from runtime.moy_carts import settings_text
    system = moy_webhost.StoreSystem(carts, host.rows, host.keys_changed)
    doc = {"theme": "dusk", "service_run": run}
    assert system.apply([{"p": moy_sync.SYSTEM_SETTINGS, "t": settings_text(doc)}]) == (1, [])


def test_the_switch_is_the_console_s_keyed_by_the_cart_id():
    m = json.load(open(os.path.join(MESH, "manifest.json")))
    assert zero_svc.RUN_KEY == S.RUN_KEY
    assert zero_svc.service_name(m) == S.service_name(_cart(m)) == "moymesh"
    m2 = dict(m, id=None)
    assert zero_svc.service_name(m2) == S.service_name(_cart(m2)) == "Moy Mesh"


def test_a_switch_outranks_the_manifest_at_boot(carts):
    """On starts a service whose app does not ask for `autostart`; off
    leaves one that does down; with no choice kept the manifest decides
    (scheduler.wants_autostart)."""
    _install(carts, autostart=False)
    host = zero_svc.Services(carts)
    host.rows.set(zero_svc.RUN_KEY, {"moymesh": True})
    assert host.boot() == ["moymesh"]
    moycore.svc_reset()
    shutil.rmtree(os.path.join(carts, "moymesh.moy"))
    _install(carts, autostart=True)
    host = zero_svc.Services(carts)
    host.rows.set(zero_svc.RUN_KEY, {"moymesh": False})
    assert host.boot() == []
    host.rows.set(zero_svc.RUN_KEY, {"someone.else": False})
    assert host.boot() == ["moymesh"]


def test_a_switch_the_page_moves_starts_and_stops_the_service_at_once(carts):
    """As a console's Services page turns one (console_services.turn): the
    page's batch lands in the services' rows, kept across a reset, and the
    service starts or stops on it; an off is an asked end, so no restart
    policy brings it back."""
    _install(carts, autostart=False)
    host = zero_svc.Services(carts)
    host.set_policy("moymesh", zero_svc.ALWAYS)
    assert host.boot() == []
    _switch(host, carts, {"moymesh": True})
    assert "moymesh" in host.running
    _switch(host, carts, {"moymesh": False})
    for _ in range(50):
        host.turn()
    assert "moymesh" not in host.running and host.pending == {}
    moycore.svc_reset()
    again = zero_svc.Services(carts)
    assert again.choice(json.load(open(os.path.join(carts, "moymesh.moy", "manifest.json")))) \
        is False, "the switch is the store's"
    assert again.boot() == []


def test_a_switch_left_where_it_was_starts_nothing_again(carts, monkeypatch):
    """Only a switch that moved is acted on: a service switched on that its
    restart cap left down stays down when the page changes anything else."""
    _install(carts, autostart=False)
    host = zero_svc.Services(carts)
    host.rows.set(zero_svc.RUN_KEY, {"moymesh": True})
    assert host.boot() == ["moymesh"]
    _crash(host)
    _switch(host, carts, {"moymesh": True})
    assert "moymesh" not in host.running
    assert host.switched() == []


def test_a_boot_makes_the_services_host_only_where_an_app_declares_a_service(carts, monkeypatch):
    # Owner, 2026-12-08 (#320): zero_svc's module costs the C3's Python heap
    # about 1.9 KB, so a store with no service app makes no host at all.
    import zero_host
    monkeypatch.setattr(zero_host, "CARTS_DIR", carts)
    os.makedirs(os.path.join(carts, "game.moy"))
    with open(os.path.join(carts, "game.moy", "manifest.json"), "w") as f:
        json.dump({"runtime": "lua", "title": "Game"}, f)
    assert zero_host.wants_services(carts) is False
    assert zero_host.make_services() is None
    _install(carts, autostart=False)
    assert zero_host.wants_services(carts) is True
    assert isinstance(zero_host.make_services(), zero_svc.Services)


class _CodeArea:
    """moy_code's face the removal reads: the live extents (at, bytes, kind,
    key, sig, seq, held), and the ones dropped."""

    def __init__(self, keys):
        self.live = [(at, 4096, 0, key, 1, at, False) for at, key in enumerate(keys, 1)]
        self.dropped = []

    def area(self):
        return (0, 1 << 20)

    def entries(self):
        return [x for x in self.live if x[0] not in self.dropped]

    def drop(self, at):
        self.dropped.append(at)
        return 0


def test_a_removal_drops_the_extents_of_the_cart_it_took(carts, monkeypatch):
    # #320: an app's Lua chunks are filed under its id, a C module under its
    # folder; what a removal left is found by nobody, so it goes with the cart.
    import zero_host
    _install(carts, autostart=False)
    os.makedirs(os.path.join(carts, "elf.xip"))
    code = _CodeArea(["moymesh/service.lua", "moymesh/mesh.lua", "pinlight/service.lua",
                      "pinlight.moy/main.esp32c3.elf", "elf.xip/main.esp32c3.elf"])
    monkeypatch.setitem(sys.modules, "moy_code", code)
    assert zero_host.drop_gone(carts, ["moymesh.moy"]) == 0
    assert code.dropped == [], "a batch that left its folders walked the area"
    assert zero_host.drop_gone(carts, ["pinlight.moy"]) == 2
    assert code.dropped == [3, 4]
    shutil.rmtree(os.path.join(carts, "moymesh.moy"))
    zero_host._ZeroInstall(None).rescan(carts + "/moymesh.moy")
    assert code.dropped == [3, 4], "a rescan reads the board's own store"
    monkeypatch.setattr(zero_host, "CARTS_DIR", carts)
    zero_host._ZeroInstall(None).rescan(carts + "/moymesh.moy")
    assert code.dropped == [3, 4, 1, 2]
    assert [x[3] for x in code.entries()] == ["elf.xip/main.esp32c3.elf"]


def test_the_host_s_start_never_imports_the_services_modules_itself(monkeypatch):
    import builtins
    import zero_host
    seen = []
    real = builtins.__import__

    def spy(name, *a, **k):
        seen.append(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", spy)
    zero_host.lasting()
    assert set(zero_host.SERVICE_MODULES) <= set(zero_host.LASTING)
    assert not set(seen) & set(zero_host.SERVICE_MODULES), seen



# -- the need: a start that ended for memory (THE NEED) --------------------------

# Its table's array part doubles past the cap in a millisecond. A hog of
# strings spent ~400 ms in its collector before it ran out, and on a loaded
# machine its start passed its limit (MOYCORE_SVC_STOP_MS) first: an abort,
# which records no need.
HOG = """
local t = {}
for i = 1, 1000000 do t[i] = i end
moybyte.every(1000, function() end)
"""


def _hog(root, version=1):
    """An app whose service asks for more than a service's cap
    (moycore_svc.h's MOYCORE_SVC_HEAP_MAX) at its start."""
    dst = os.path.join(root, "hog.moy")
    os.makedirs(dst, exist_ok=True)
    with open(os.path.join(dst, "service.lua"), "w") as f:
        f.write(HOG)
    with open(os.path.join(dst, "main.lua"), "w") as f:
        f.write("function _draw() end\n")
    with open(os.path.join(dst, "manifest.json"), "w") as f:
        json.dump({"id": "hog", "title": "Hog", "runtime": "lua", "main": "main.lua",
                   "version": version, "moybyte": {"entries": {"service": "service.lua"},
                                                   "permissions": ["autostart"]}}, f)


def _ended(host, app_id):
    for _ in range(200):
        host.turn()
        if app_id not in host.running:
            return
    raise AssertionError("the service did not end")


def test_a_start_that_ended_for_memory_is_refused_before_it_allocates(carts, monkeypatch):
    """Its state's "not enough memory" keeps what it asked for, and every
    later boot refuses it by the budget's rule with its state never made,
    until its app changes or a person starts it."""
    _hog(carts)
    _said_yes(carts, "hog")
    host = zero_svc.Services(carts)
    assert host.boot() == ["hog"]
    _ended(host, "hog")
    (asked, _stamp), = host.rows.get(zero_svc.NEED_KEY, None).values()
    assert asked > moycore.svc_budget()[1] and asked > 1 << 20, asked
    made = []
    start = host.svc.svc_start
    monkeypatch.setattr(host.svc, "svc_start", lambda *a: made.append(a) or start(*a))
    host.rows.flush()
    again = zero_svc.Services(carts)                    # the next boot, from the store
    monkeypatch.setattr(again.svc, "svc_start", lambda *a: made.append(a) or start(*a))
    assert again.boot() == [] and made == [], "refused before its state is made"
    m = json.load(open(os.path.join(carts, "hog.moy", "manifest.json")))
    assert again.room(zero_svc.need(m), asked).startswith(
        "not enough memory: it ran out at its last start")
    monkeypatch.setattr(again.svc, "svc_budget", lambda: (48 << 10, 0))
    assert again.room(zero_svc.need(m), asked).startswith(
        "not enough memory: it needs %d KB" % ((asked + 1023) >> 10))
    assert again.boot() == [] and made == []
    shutil.rmtree(os.path.join(carts, "hog.moy"))
    _hog(carts, version=2)
    assert again.needs("hog", os.path.join(carts, "hog.moy"),
                       json.load(open(os.path.join(carts, "hog.moy", "manifest.json")))) == 0, \
        "a new version of the app is tried again"
    shutil.rmtree(os.path.join(carts, "hog.moy"))
    _hog(carts)
    assert again.boot() == []
    assert again.start_by_hand("hog") is not None and len(made) == 1, "a person's start is not refused"
    assert "hog" not in again.rows.get(zero_svc.NEED_KEY, {})
    _ended(again, "hog")


def test_an_end_for_any_other_reason_records_no_need(carts):
    _install(carts)
    host = zero_svc.Services(carts)
    host.boot()
    _crash(host)
    assert not host.rows.get(zero_svc.NEED_KEY, None)


SAVES = r'''
import gc, os, sys
sys.path[:0] = [@TREE@, @DEVICE@]
import moy_docs, zero_svc
root = @ROOT@
real = moy_docs.prefs_path


def deep(n):
    return [n] if n == 0 else deep(n - 1)


def path(ns, root):
    at = real(ns, root)
    deep(20)                # what the calls before it left on the stack is gone
    gc.collect()            # as any allocation on a full heap does
    return at


host = zero_svc.Services(root)
host.prefs.rows("moymesh").set("log", "kept", False)
moy_docs.prefs_path = path
host.prefs.flush()
moy_docs.prefs_path = real
got = moy_docs.load_prefs(root)
print("WROTE", [r[0] for r in got], *[r[1] for r in got])
'''


@pytest.mark.parametrize("board_model", (False, True))
def test_a_service_s_prefs_are_whole_where_the_heap_is_collected_in_the_save(tmp_path, board_model):
    """The file's text is the kernel's until its rows let it go: a save that
    held the view alone lost them to a collect, and removed the file."""
    root = tmp_path / "carts"
    root.mkdir()
    script = tmp_path / "saves.py"
    script.write_text(SAVES.replace("@TREE@", repr(runtime_tree())).replace("@DEVICE@", repr(os.path.join(ROOT, "device")))
                      .replace("@ROOT@", repr(str(root))))
    run = subprocess.run([require_unix_mp(board_model=board_model), str(script)], capture_output=True, text=True,
                         timeout=60)
    assert "WROTE ['moymesh']" in run.stdout and 'log = "kept"' in run.stdout, run.stdout + run.stderr


@pytest.mark.parametrize("running", [True, False])
def test_a_removal_takes_the_services_settings_and_an_update_keeps_them(carts, monkeypatch, running):
    """By a page's delete and by Get Carts' (`_ZeroInstall`), over the
    services' own rows or, where this start made no services, the file."""
    import moy_webhost
    import zero_host
    from runtime import moy_docs
    _install(carts, autostart=False)
    rows = {"theme": "dusk", "service_run": {"moymesh": True, "other": True},
            "service_restart": {"moymesh": "always"}, "service_need": {"moymesh": [1, "x"]},
            "autorun_off": ["service:moymesh", "service:other"]}
    moy_docs.save_system(rows, carts)
    host = zero_svc.Services(carts) if running else None
    heard = []
    system = moy_webhost.StoreSystem(carts, host.rows if running else None, heard.append)
    monkeypatch.setattr(zero_host, "CARTS_DIR", carts)
    monkeypatch.setattr(zero_host, "SERVICES", [host, system])
    zero_host.drop_gone(carts, ["moymesh.moy"])
    zero_host.drop_gone(carts, None)
    assert moy_docs.load_system(carts) == rows and not heard, "a cart written again is an update"
    shutil.rmtree(os.path.join(carts, "moymesh.moy"))
    zero_host._ZeroInstall(None).rescan(carts + "/moymesh.moy")
    assert moy_docs.load_system(carts) == {"theme": "dusk", "service_run": {"other": True},
                                           "autorun_off": ["service:other"]}
    assert heard == [["service_run"]]


def test_a_removal_takes_the_settings_of_an_app_whose_folder_has_another_name(carts, monkeypatch):
    import moy_webhost
    import zero_host
    os.rename(_install(carts, autostart=False), os.path.join(carts, "radio.moy"))
    host = zero_svc.Services(carts)
    host.rows.set("service_run", {"moymesh": False})
    assert host.boot() == []
    system = moy_webhost.StoreSystem(carts, host.rows, host.keys_changed)
    monkeypatch.setattr(zero_host, "SERVICES", [host, system])
    shutil.rmtree(os.path.join(carts, "radio.moy"))
    zero_host.drop_gone(carts, ["radio.moy"])
    assert host.rows.get("service_run", None) is None


def test_a_removal_by_another_hand_reaches_the_running_services(carts, monkeypatch):
    """The C shell's `pkg remove` over SSH: it writes the settings' file, and
    tells the web host, whose loop has the services' host stop the service
    and drop its own copy of the rows, which its next save would write back."""
    import moy_webhost
    import zero_host
    from net_ports import free_port
    from runtime import app_keys, moy_docs, net_binding
    _install(carts, autostart=False)
    rows = {"theme": "dusk", "consent": {"moymesh": {"perms": [], "off": []}, "other": {"perms": [], "off": []}},
            "service_run": {"moymesh": True}}
    moy_docs.save_system(rows, carts)
    host = zero_svc.Services(carts)
    assert host.boot() == ["moymesh"]
    for _ in range(50):
        host.turn()
    app_keys.make(carts, "moymesh", "node")
    system = moy_webhost.StoreSystem(carts, host.rows, host.keys_changed)
    monkeypatch.setattr(zero_host, "SERVICES", [host, system])
    web = moy_webhost.WebHost(carts, port=free_port(), system=system,
                              on_sync=lambda folders: zero_host.drop_gone(carts, folders))
    web.start(ip="127.0.0.1")
    try:
        web.poll()
        assert web.serving
        shutil.rmtree(os.path.join(carts, "moymesh.moy"))
        moy_docs.save_system({"theme": "dusk", "consent": {"other": {"perms": [], "off": []}}}, carts)
        net_binding._lib().moy_web_shelf_gone(b"moymesh.moy")
        web.poll()
        for _ in range(50):
            host.turn()
        assert not host.running, host.info()
        assert app_keys.public(carts, "moymesh", "node") is None
        host.rows.set("theme", "dawn")
        assert moy_docs.load_system(carts) == {"theme": "dawn", "consent": {"other": {"perms": [], "off": []}}}
    finally:
        web.stop()
