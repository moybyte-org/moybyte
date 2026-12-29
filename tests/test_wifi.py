"""WiFi (#38): the host fake backend, the credential store, and the radio
lease -- the same console the device runs. No cart holds the station: a cart
reaches the internet through `moybyte.http`. Setting a network up is Settings'
WIFI panel, the one wifi implementation (docs/theme_and_shell_2026-11.md §8.6).
"""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _bak_path(path):
    from runtime import moy_fs
    return moy_fs._native.bak_path(path)


from ws_helpers import open_cart as _open_cart


# -- FakeWifi backend behavior + persistence ----------------------------------

def test_fakewifi_scan_connect_status_forget(tmp_path):
    from runtime import host_app
    from runtime import moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    w = host_app.FakeWifi(moy_carts, carts)

    # scan() returns the canned list of (ssid, signal, locked) tuples.
    aps = w.scan()
    assert aps and all(len(a) == 3 for a in aps)
    ssids = [a[0] for a in aps]
    assert "Home WiFi" in ssids

    # Not connected yet.
    assert w.status() == (False, None, None)
    assert w.known() == []

    # connect() -> status() reports connected + the fake IP; creds persist.
    assert w.connect("Home WiFi", "hunter2") is True
    connected, ssid, ip = w.status()
    assert connected and ssid == "Home WiFi" and ip == host_app.FakeWifi.FAKE_IP
    assert "Home WiFi" in w.known()

    # forget() drops it and disconnects when it's the active link.
    assert w.forget("Home WiFi") is True
    assert w.status() == (False, None, None)
    assert "Home WiFi" not in w.known()


def test_wifi_credentials_persist_and_reload(tmp_path):
    from runtime import host_app
    from runtime import moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)

    w1 = host_app.FakeWifi(moy_carts, carts)
    w1.connect("Coffee Shop", "")           # open net
    w1.connect("Home WiFi", "secretpw")     # locked net (last -> front of store)

    # A fresh backend (e.g. next boot) sees the saved networks via the store.
    w2 = host_app.FakeWifi(moy_carts, carts)
    assert w2.known() == ["Home WiFi", "Coffee Shop"]   # most-recent first

    # The on-disk store round-trips the actual password too.
    nets = moy_carts.load_wifi(carts)
    by_ssid = {n["ssid"]: n["password"] for n in nets}
    assert by_ssid["Home WiFi"] == "secretpw"
    assert by_ssid["Coffee Shop"] == ""


def test_moy_carts_wifi_store_remember_forget(tmp_path):
    from runtime import moy_carts
    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)

    assert moy_carts.load_wifi(carts) == []          # nothing saved yet
    moy_carts.remember_wifi("Net A", "pa", carts)
    moy_carts.remember_wifi("Net B", "pb", carts)
    moy_carts.remember_wifi("Net A", "pa2", carts)   # re-remember moves to front, updates pw
    nets = moy_carts.load_wifi(carts)
    assert [n["ssid"] for n in nets] == ["Net A", "Net B"]
    assert nets[0]["password"] == "pa2"

    moy_carts.forget_wifi("Net A", carts)
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Net B"]
    # Forgetting an unknown ssid is a harmless no-op.
    moy_carts.forget_wifi("Nope", carts)
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Net B"]


# -- reconnect to a SAVED network (the on-glass P4 bug, 2026-07-25) -----------
#
# The Settings wifi panel has no credential access: tapping an already-known
# network calls connect(ssid, "") and lets the SERVICE resolve the stored
# password. The old backends took the "" literally -- they associated with an
# empty password (which fails on a locked net) AND remembered the "", wiping
# the saved password so the network could never be rejoined without retyping.

def _device_wifi_class():
    """The device DeviceWifi loaded under CPython (like the make_api test)."""
    import importlib.util
    # The shared device tier at the repo root -- the board's modules/ dir only
    # holds gitignored build-staged copies, absent on a fresh checkout.
    fw = ROOT / "device" / "device_wifi.py"
    for name in ("device_util",):
        if name not in sys.modules:
            s = importlib.util.spec_from_file_location(
                name, fw.parent / (name + ".py"))
            m = importlib.util.module_from_spec(s)
            s.loader.exec_module(m)
            sys.modules[name] = m
    spec = importlib.util.spec_from_file_location("device_wifi", fw)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DeviceWifi


def test_empty_password_reconnect_keeps_the_saved_one(tmp_path):
    """host == device: connect(ssid, "") on a KNOWN network must resolve the
    stored password, not overwrite it with ""."""
    from runtime import host_app, moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)

    w = host_app.FakeWifi(moy_carts, carts)
    w.connect("Home WiFi", "secretpw")
    w.disconnect()
    w.connect("Home WiFi", "")               # the panel's known-network reconnect
    saved = {n["ssid"]: n["password"] for n in moy_carts.load_wifi(carts)}
    assert saved["Home WiFi"] == "secretpw"

    # ... and the device backend resolves the stored password the same way
    # (no radio here: the store lookup is what this pins).
    dev = _device_wifi_class()(moy_carts, carts)
    seen = []
    dev._ensure_wlan = lambda: None          # no network module under CPython
    dev.connect("Home WiFi", "")
    saved = {n["ssid"]: n["password"] for n in moy_carts.load_wifi(carts)}
    assert saved["Home WiFi"] == "secretpw", seen


def test_device_status_survives_an_unreadable_detail(tmp_path):
    """A port where ifconfig()/essid raises must still report the link UP --
    the old status() swallowed the whole thing and said NOT CONNECTED."""
    from runtime import moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    dev = _device_wifi_class()(moy_carts, carts)

    class _Wlan:
        def isconnected(self):
            return True

        def ifconfig(self):
            raise OSError("no ip yet")

        def config(self, _k):
            raise OSError("essid unavailable")

    dev.wlan = _Wlan()
    dev._ssid = "Home WiFi"
    connected, ssid, ip = dev.status()
    assert connected is True
    assert ssid == "Home WiFi"       # falls back to the ssid we associated with
    assert ip is None

    class _Down(_Wlan):
        def isconnected(self):
            return False

    dev.wlan = _Down()
    assert dev.status() == (False, None, None)


# -- the blank-credential corruption ------------------------------------------
#
# The store is a read-modify-WRITE: every connect()/forget() loads the whole
# known-networks list, edits it and republishes it. That makes the LOADER
# load-bearing for durability -- a read that reports "nothing saved yet" for a
# store that is merely half-published turns the very next save into permanent
# data loss, because _write_atomic's crash safety lives entirely in the backup it
# leaves behind and the save after that deletes it.
#
# These pin the three states that window can leave (missing / truncated / wrong
# shape), the mutations that must not rewrite the store at all, and the rule
# keeping an unverified blank password out of wifi.json in the first place.


def _wifi_files(carts):
    """The wifi.json family actually on disk (store + its .tmp sibling)."""
    import os
    from runtime import moy_carts
    d = os.path.dirname(moy_carts.wifi_store_path(carts))
    return sorted(f for f in os.listdir(d) if f.startswith(moy_carts.WIFI_STORE_NAME))


def _two_saved(tmp_path):
    from runtime import moy_carts
    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    moy_carts.remember_wifi("Home", "secretpw", carts)
    moy_carts.remember_wifi("Work", "workpw", carts)
    return carts


def test_a_store_lost_in_the_write_window_is_recovered_not_reported_empty(tmp_path):
    """_write_atomic rotates the good file to its backup and then publishes the new one.
    A crash between those two renames leaves NO store -- and the previous good copy
    right beside it. The loader must find it."""
    import os
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    p = moy_carts.wifi_store_path(carts)
    os.remove(_bak_path(p))
    os.rename(p, _bak_path(p))            # exactly the state the window leaves

    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Work", "Home"]
    # ... and the recovery is HEALED back onto disk, not re-derived every read:
    # the next save must not be the thing that finally deletes the only copy.
    assert os.path.exists(p)
    os.remove(_bak_path(p))
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Work", "Home"]


def test_a_truncated_store_falls_back_to_the_backup(tmp_path):
    """The publish overwrites `path` in place, so a crash there leaves a HALF file
    rather than none. Garbage must read as "use the backup", never as "no saved
    networks" -- and the backup is the REDO log (#154), carrying the same save's
    bytes, so what comes back is the newest store rather than the one before it."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    with open(moy_carts.wifi_store_path(carts), "w") as f:
        f.write('{"networks": [{"ssi')     # torn mid-write

    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Work", "Home"]
    assert moy_carts.load_wifi(carts)[1]["password"] == "secretpw"


def test_a_wrong_shaped_store_falls_back_to_the_backup(tmp_path):
    """A document that parses but isn't a networks list is as unusable as garbage."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    with open(moy_carts.wifi_store_path(carts), "w") as f:
        f.write('{"networks": "oops"}')

    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Work", "Home"]


def test_a_deliberately_emptied_store_is_not_resurrected(tmp_path):
    """The flip side: forgetting the last network leaves a VALID empty store, and
    the backup still holds the old one. An empty list is an answer, not a failure."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    moy_carts.forget_wifi("Work", carts)
    moy_carts.forget_wifi("Home", carts)
    assert moy_carts.load_wifi(carts) == []


def test_a_save_after_a_corrupt_read_does_not_eat_the_other_networks(tmp_path):
    """The blast radius, end to end: one unreadable read must not be laundered
    into a permanent one-entry store by the next remember."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    with open(moy_carts.wifi_store_path(carts), "w") as f:
        f.write("")                        # empty file: parses to nothing

    moy_carts.remember_wifi("Guest", "guestpw", carts)
    saved = {n["ssid"]: n["password"] for n in moy_carts.load_wifi(carts)}
    assert saved["Home"] == "secretpw"     # NOT wiped by the unrelated save
    assert saved["Guest"] == "guestpw"


def _arm_write_probe(carts):
    """Delete the store's backup and hand back a "did anything republish the store?"
    check. _write_atomic ALWAYS writes the backup beside the store it publishes, so
    a reappeared backup is proof of a rewrite -- an exact signal, where an mtime
    comparison depends on the filesystem's timestamp granularity."""
    import os
    from runtime import moy_carts
    bak = _bak_path(moy_carts.wifi_store_path(carts))
    if os.path.exists(bak):
        os.remove(bak)
    return lambda: os.path.exists(bak)


def test_forgetting_an_unknown_network_writes_nothing(tmp_path):
    """A no-op forget must not rewrite the whole store to prove the absence --
    that is a full atomic rewrite, and another crash window, for nothing."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    p = moy_carts.wifi_store_path(carts)
    before = open(p).read()
    rewrote = _arm_write_probe(carts)

    assert [n["ssid"] for n in moy_carts.forget_wifi("Never Seen", carts)] == ["Work", "Home"]
    assert open(p).read() == before
    assert not rewrote()


def test_a_blank_ssid_is_not_a_network(tmp_path):
    """save_wifi drops a blank ssid, so remembering one can only burn a rewrite
    and return a list whose first entry is not on disk."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    rewrote = _arm_write_probe(carts)

    got = moy_carts.remember_wifi("", "junk", carts)
    assert [n["ssid"] for n in got] == ["Work", "Home"]      # what is really stored
    assert not rewrote()
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Work", "Home"]


def test_re_remembering_the_front_network_writes_nothing(tmp_path):
    """Every panel reconnect and every boot autoconnect re-remembers what is
    already stored. Each rewrite is another window on the crash above."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    rewrote = _arm_write_probe(carts)

    moy_carts.remember_wifi("Work", "workpw", carts)         # already at the front
    assert not rewrote()
    moy_carts.remember_wifi("Home", "secretpw", carts)       # a real reorder
    assert rewrote()
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Home", "Work"]


def test_an_unverified_blank_password_is_never_remembered(tmp_path):
    """host == device: a blank password reaches connect() both for an OPEN network
    and for one the store could not tell us about. Only an association proves which
    -- so a blank the radio never accepted must not reach wifi.json, where it would
    sit at the FRONT of the boot autoconnect list forever."""
    from runtime import moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    moy_carts.remember_wifi("Home", "secretpw", carts)

    dev = _device_wifi_class()(moy_carts, carts)
    dev._ensure_wlan = lambda: None      # no radio under CPython -> connect fails

    # The kid taps CONNECT on a locked network with the password field empty.
    assert dev.connect("Cafe", "") is False
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Home"]

    # A typed password IS kept even though the link didn't come up inside the ~4s
    # poll -- that is the late association moy_ota.poll_online's budget watches for.
    assert dev.connect("Cafe", "cafepw") is False
    saved = {n["ssid"]: n["password"] for n in moy_carts.load_wifi(carts)}
    assert saved == {"Cafe": "cafepw", "Home": "secretpw"}


def test_an_unreadable_store_does_not_blank_the_saved_password(tmp_path):
    """The reported corruption, end to end. The store goes unreadable for one
    read; the panel's known-network reconnect passes "" and the service resolves
    nothing. That "" must not be written back over a real password -- and the
    save must not take every OTHER network with it."""
    import os
    from runtime import host_app, moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    w = host_app.FakeWifi(moy_carts, carts)
    w.connect("Home", "secretpw")
    w.connect("Work", "workpw")

    p = moy_carts.wifi_store_path(carts)
    os.remove(_bak_path(p))
    os.rename(p, _bak_path(p))             # the write window, mid-session
    assert sorted(w.known()) == ["Home", "Work"]

    w.connect("Home", "")                # the panel's known-network reconnect
    saved = {n["ssid"]: n["password"] for n in moy_carts.load_wifi(carts)}
    assert saved == {"Home": "secretpw", "Work": "workpw"}


def test_the_sibling_system_stores_recover_the_same_way(tmp_path):
    """system/settings and wifi.json are the same read-modify-write over the
    same _write_atomic. One loader, one rule -- and the backup carries the LAST
    save, so a publish lost to a crash costs nothing (#154)."""
    import os
    from runtime import moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    moy_carts.save_system({"wallpaper": "moybyte.moy_night"}, carts)
    moy_carts.save_system({"wallpaper": "moybyte.moy_night", "theme": "outline"}, carts)
    os.remove(moy_carts.system_store_path(carts))      # the crash window, again

    assert moy_carts.load_system(carts) == {"wallpaper": "moybyte.moy_night",
                                            "theme": "outline"}


# -- the radio is a LEASE (2026-09-07) ----------------------------------------
#
# Off unless something holds it. `ws.spine.wifi_hold(tag)` powers the radio up and
# the last `ws.spine.wifi_release(tag)` powers it down, so a console on a shelf spends
# nothing on WiFi; what persists is the credential, never the link. The five
# holders each have a test in the suite that owns them (the web console in
# test_moy_webhost, the update screen in test_web_update, the link in
# test_espnow_link); the mechanism, the network-permission run and the Settings
# panel are pinned here, on the host FakeWifi -- the device half, below, is
# DeviceWifi over a fake `network` module.


def test_the_radio_is_off_unless_something_holds_it(tmp_path):
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    w = ws.wifi
    assert w.radio is False, "a fresh console has its radio off"

    # A hold powers it up at once, and a second holder shares it.
    assert ws.spine.wifi_hold("update") is True
    assert w.radio is True
    ws.spine.wifi_hold("settings")
    ws.spine.wifi_hold("settings")                # idempotent per tag
    ws.spine.wifi_release("update")
    assert w.radio is True, "one holder left: the radio stays"
    w.connect("Home WiFi", "hunter2")
    assert w.status()[0] is True

    # The last one out powers it down, link and all.
    ws.spine.wifi_release("settings")
    assert w.radio is False
    assert w.status() == (False, None, None)
    assert ws.leases.holders() == []

    # Releasing what was never held is fine -- every exit path releases
    # without asking -- and it still powers down whatever came up outside a
    # lease: "off in general" is the rule.
    w.scan()
    assert w.radio is True
    ws.spine.wifi_release("link")
    assert w.radio is False


def test_a_console_with_no_wifi_service_takes_no_lease(tmp_path):
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = None
    assert ws.spine.wifi_hold("web") is False
    ws.spine.wifi_release("web")                  # and never raises


def test_the_panel_with_no_radio_says_no_wi_fi_device_alone(tmp_path):
    """An app's way to the panel (`open_wifi_panel`, Get Carts' Wi-Fi) on a
    console with no radio: No Wi-Fi device, and no networks or Scan again."""
    from ws_helpers import build_ws
    import wifi_ui

    ws = build_ws(tmp_path)
    ws.wifi = None
    ws.open_wifi_panel()
    sl = ws.settings_layer
    for _ in range(3):
        ws.input.begin_frame()
        ws.frame(1 / 30)
    assert sl.showing("wifi")
    assert wifi_ui.s.radio is False and sl.wifi_msg == "" and sl.wifi_nets == []
    host = sl.wifi.engine._ui
    assert host.box("rescan") is None and host.box("net0/join") is None
    # with a radio the same page offers it
    ws2 = build_ws(tmp_path / "radio")
    ws2.open_wifi_panel()
    for _ in range(3):
        ws2.input.begin_frame()
        ws2.frame(1 / 30)
    assert wifi_ui.s.radio is True
    assert ws2.settings_layer.wifi.engine._ui.box("rescan") is not None


@pytest.mark.parametrize("exc, says", [
    (OSError(257), "Not enough memory to start Wi-Fi."),
    (OSError(259), "Wi-Fi couldn't start (259).")])
def test_a_radio_that_cannot_start_is_not_an_empty_neighbourhood(tmp_path, monkeypatch, exc, says):
    """The station's start refused (257 is ESP_ERR_NO_MEM, seen on a CoreS3
    after a while of games): the panel says so, and never that there are no
    networks. Once the radio starts, Scan again lists them."""
    from ws_helpers import build_ws
    net = _FakeNetwork()
    dev = _device_wifi_over(net, tmp_path / "dev")
    refuse = [exc]

    class Sta(_FakeSta):
        def active(self, v=None):
            if v and refuse:
                raise refuse[0]
            return _FakeSta.active(self, v)

        def scan(self):
            return [(b"home", b"", 1, -40, 3, False)]

    net._sta = Sta(net.log)
    monkeypatch.setitem(type(dev)._ensure_wlan.__globals__, "kernel_wlan", lambda: net.WLAN(0))
    ws = build_ws(tmp_path)
    ws.wifi = dev
    ws.open_wifi_panel()
    sl = ws.settings_layer

    def frames():
        for _ in range(6):
            ws.input.begin_frame()
            ws.frame(1 / 30)
    frames()
    import wifi_ui
    assert sl.wifi_msg.startswith(says), sl.wifi_msg
    assert len(wifi_ui.s.nets) == 0 and wifi_ui.s.msg
    refuse.clear()
    sl._wifi_rescan()
    frames()
    assert [n[0] for n in sl.wifi_nets] == ["home"] and sl.wifi_msg == ""


def test_a_processs_tag_names_its_process(tmp_path):
    """`http`, `media`, `native` and `net` are held under a pid, so the
    holders name who holds the radio; the console's own tags are bare."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    for tag in ("http", "media", "native", "net"):
        with pytest.raises(ValueError):
            ws.spine.wifi_hold(tag)
    assert ws.spine.wifi_hold("http", 7) and ws.spine.wifi_hold("settings")
    assert sorted(ws.leases.holders()) == ["http:7", "settings"]
    ws.spine.wifi_release("settings")
    assert ws.wifi.radio is True
    ws.spine.wifi_release("http", 7)
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def test_a_plain_cart_never_touches_the_radio(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Star Catcher")
    assert ws.cart_error is None
    assert ws.leases.holders() == []
    assert ws.wifi.radio is False
    ws.home.go_home()
    assert ws.wifi.radio is False


def test_the_settings_wifi_panel_holds_the_radio_while_it_is_open(tmp_path):
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    assert sl.showing("wifi") and "settings" in ws.leases.holders()
    assert ws.wifi.radio is True
    sl.close_page()
    assert ws.leases.holders() == [] and ws.wifi.radio is False

    # Leaving Settings with the panel still open -- the HOME key, or the X --
    # ends the lease too: the panel is closed on the way out, not on the next
    # visit, or the radio would stay on until somebody opened Settings again.
    sl.open_page("wifi")
    assert ws.wifi.radio is True
    ws.home.go_home()
    assert not sl.showing("wifi")
    assert ws.leases.holders() == [] and ws.wifi.radio is False

    ws.open_settings()
    sl.open_page("wifi")
    ws.exit_settings()
    assert not sl.showing("wifi")
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def test_a_station_its_lease_powers_up_is_taken_after_the_panel_shows(tmp_path):
    """A board's station (DeviceWifi.LEASE_AFTER_FRAME): the frame that opens
    the panel answers the tap, Looking, and its tail takes the lease and
    starts the scan; a panel left before that tail takes nothing and lets
    nothing go."""
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi.LEASE_AFTER_FRAME = True
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    assert sl.showing("wifi") and ws.leases.holders() == []
    assert sl.wifi_msg == "Looking for networks..."
    ws.run_deferred()
    assert "settings" in ws.leases.holders() and ws.wifi.radio is True
    assert sl.wifi_nets
    sl.close_page()
    assert ws.leases.holders() == [] and ws.wifi.radio is False

    offs = ws.wifi.radio_offs
    sl.open_page("wifi")
    sl.close_page()                       # before its frame's tail
    ws.run_deferred()
    assert ws.leases.holders() == [] and ws.wifi.radio is False
    assert ws.wifi.radio_offs == offs     # nothing taken, nothing let go


class _FakeNetwork:
    """A `network` module: one STA singleton that logs what is done to it and
    COUNTS constructions, because constructing network.WLAN is what initialises
    the ESP-IDF driver -- the internal-RAM reservation the S3's panel DMA
    fights -- so radio_off must never be the thing that builds one."""

    STA_IF = 0

    def __init__(self):
        self.built = 0
        self.log = []
        self._sta = None

    def WLAN(self, _iface):
        self.built += 1
        if self._sta is None:
            self._sta = _FakeSta(self.log)
        return self._sta


class _FakeSta:
    def __init__(self, log):
        self.log = log
        self.on = False

    def active(self, v=None):
        if v is not None:
            self.on = bool(v)
            self.log.append(("active", self.on))
        return self.on

    def disconnect(self):
        self.log.append(("disconnect",))

    def isconnected(self):
        return False


def _device_wifi_over(fake_net, tmp_path):
    from runtime import moy_carts

    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    cls = _device_wifi_class()
    dev = cls(moy_carts, carts)
    sys.modules["network"] = fake_net
    return dev


def test_the_device_radio_powers_down_with_the_last_holder(tmp_path):
    net = _FakeNetwork()
    dev = _device_wifi_over(net, tmp_path)
    try:
        # Never up: radio_off constructs nothing and touches nothing.
        dev.radio_off()
        assert net.built == 0 and net.log == []

        # The lease's power-up half brings the STA up at once...
        assert dev.radio_on() is True
        assert net.built == 1 and net.log == [("active", True)]
        assert dev.wlan is not None
        # ...idempotently.
        assert dev.radio_on() is True
        assert net.built == 1

        # ...and the power-down half disconnects, stops the driver and drops
        # the handle, so the next holder starts from a clean bring-up.
        net.log[:] = []
        dev.radio_off()
        assert net.log == [("disconnect",), ("active", False)]
        assert dev.wlan is None and dev.status() == (False, None, None)

        # Up again for the next holder: the singleton, re-activated.
        dev.radio_on()
        assert net.built == 2 and net.log[-1] == ("active", True)
    finally:
        sys.modules.pop("network", None)


def test_a_station_that_started_by_itself_is_seen(tmp_path):
    """A hold refused for memory leaves this service without its view of the
    station; once the kernel's frame has started it (moy_net.h,
    moy_wifi_frame), the link's state shows here with nothing asked."""
    dev = _device_wifi_over(_FakeNetwork(), tmp_path)
    room, link, asks = [False], [0], []

    class _Wlan:
        def isconnected(self):
            return True

        def ifconfig(self):
            return ("10.0.0.5",)

        def config(self, _k):
            return "Home"

    def ensure():
        asks.append(1)
        dev.start_error = None if room[0] else OSError(257)
        dev.wlan = _Wlan() if room[0] else None
        return dev.wlan

    dev._ensure_wlan = ensure
    cell = type(dev).status.__globals__["_LINK"]
    was, cell[0] = cell[0], lambda: link[0]
    try:
        assert dev.status() == (False, None, None) and not asks, "nobody asked for it"
        assert dev.radio_on() is False
        assert dev.status() == (False, None, None) and len(asks) == 1
        room[0], link[0] = True, 3
        assert dev.status() == (True, "Home", "10.0.0.5")
        dev.wlan, link[0] = None, 2             # a service's request: joining, then joined
        assert dev.start_error is None and dev.status() == (False, None, None) and len(asks) == 2
        link[0] = 3
        assert dev.status() == (True, "Home", "10.0.0.5")
    finally:
        cell[0] = was
        sys.modules.pop("network", None)


def test_a_device_radio_that_will_not_stop_is_a_diag_line_not_a_crash(tmp_path):
    net = _FakeNetwork()
    dev = _device_wifi_over(net, tmp_path)
    try:
        dev.radio_on()

        def _boom(v=None):
            raise OSError("wifi busy")

        dev.wlan.active = _boom
        dev.radio_off()                     # must not raise
        assert dev.wlan is None
    finally:
        sys.modules.pop("network", None)


def test_the_device_remembers_that_its_driver_came_up(tmp_path):
    """Over the port's network.WLAN `driver_up` is one-way: radio_off() stops
    the radio but the ESP-IDF driver keeps its internal-RAM allocation for the
    rest of the boot, so the on-glass idle-SRAM check (tests/on_glass.py, the
    wasm engine's) refuses a desk that has had it up rather than comparing
    against a fresh boot. The kernel's driver answers for itself
    (test_the_kernel_driver_says_whether_it_is_up)."""
    net = _FakeNetwork()
    dev = _device_wifi_over(net, tmp_path)
    try:
        assert dev.driver_up is False
        dev.radio_off()
        assert dev.driver_up is False
        dev.radio_on()
        assert dev.driver_up is True
        dev.radio_off()
        assert dev.driver_up is True
    finally:
        sys.modules.pop("network", None)


def test_the_kernel_driver_says_whether_it_is_up(tmp_path, monkeypatch):
    """Over the kernel's driver `driver_up` is the driver's own answer
    (moy_net.wifi_status()'s first field): on an S3 the station's stop ends
    the driver and gives its internal RAM back, so a desk whose radio came
    up and went down again reads False."""
    import types
    status = [False, False, False, None, None, 0]
    stub = types.SimpleNamespace(wifi_on=lambda: None,
                                 wifi_status=lambda: tuple(status))
    monkeypatch.setitem(sys.modules, "moy_net", stub)
    dev = _device_wifi_class()(None, str(tmp_path))
    assert dev.driver_up is False
    status[0] = True
    assert dev.driver_up is True
    status[0] = False
    assert dev.driver_up is False


# -- the radio's slow halves are polled, never waited on -----------------------
#
# Through the P4's C6 a scan, a join's poll and a stream's or a request's link
# wait each held the frame for seconds. The console asks and polls: the service's scan_poll()/join()/joined(),
# the Settings panel's wake, the transport's dial()/ready().


class _Clock:
    def __init__(self):
        self.ms = 0

    def install(self, monkeypatch):
        import time
        monkeypatch.setattr(time, "ticks_ms", lambda: self.ms, raising=False)
        monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
        monkeypatch.setattr(time, "sleep_ms", lambda ms: setattr(self, "ms", self.ms + ms),
                            raising=False)


class _Station:
    """The kernel's station as KernelWlan shapes it: a join that associates
    when the test says, a scan that ends when the test says."""

    def __init__(self):
        self.up = False
        self.why = 0
        self.nets = None
        self.asked = []

    def active(self, on=None):
        return True

    def connect(self, ssid, password=""):
        self.asked.append((ssid, password))

    def disconnect(self):
        pass

    def isconnected(self):
        return self.up

    def reason(self):
        return self.why

    def scan_poll(self):
        return self.nets


def _device_wifi(tmp_path, station):
    from runtime import moy_carts
    carts = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts)
    dev = _device_wifi_class()(moy_carts, carts)
    dev.wlan = station
    return dev, carts


def test_forgetting_a_network_leaves_the_link_on_another_up(tmp_path):
    """forget drops the link only when it is on the network forgotten (as the
    host's FakeWifi does): forgetting a saved network the console is not on,
    from Settings or the shell's `wifi forget`, leaves its link alone."""
    from runtime import moy_carts

    class _On(_Station):
        def __init__(self, essid):
            super().__init__()
            self.up, self.essid, self.dropped = True, essid, 0

        def ifconfig(self):
            return ("10.0.0.20", "255.255.255.0", "10.0.0.1", "10.0.0.1")

        def config(self, key=None, **kw):
            return self.essid

        def disconnect(self):
            self.dropped += 1
            self.up = False

    st = _On("Home")
    dev, carts = _device_wifi(tmp_path, st)
    for ssid in ("Home", "Work"):
        moy_carts.remember_wifi(ssid, "pw", carts)
    assert dev.forget("Work") is True
    assert st.dropped == 0 and dev.status()[:2] == (True, "Home")
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Home"]
    assert dev.forget("Home") is True
    assert st.dropped == 1 and moy_carts.load_wifi(carts) == []


def test_a_join_returns_at_once_and_settles_when_the_link_comes(tmp_path, monkeypatch):
    from runtime import moy_carts
    clock = _Clock()
    clock.install(monkeypatch)
    st = _Station()
    dev, carts = _device_wifi(tmp_path, st)
    assert dev.join("Home", "pw1") is None
    assert st.asked == [("Home", "pw1")]
    clock.ms = 3000
    assert dev.joined() is None
    st.up = True
    assert dev.joined() is True
    assert dev.joined() is True                  # the verdict stays
    assert [n["ssid"] for n in moy_carts.load_wifi(carts)] == ["Home"]


def test_a_refused_password_ends_the_join_before_its_budget(tmp_path, monkeypatch):
    clock = _Clock()
    clock.install(monkeypatch)
    st = _Station()
    dev, _carts = _device_wifi(tmp_path, st)
    assert dev.join("Home", "wrong") is None
    st.why = 8                                   # the connect's own leave: not a refusal
    assert dev.joined() is None
    st.why = 15                                  # 4-way handshake timeout
    assert dev.joined() is False


def test_a_join_that_never_associates_fails_after_its_budget(tmp_path, monkeypatch):
    clock = _Clock()
    clock.install(monkeypatch)
    st = _Station()
    dev, _carts = _device_wifi(tmp_path, st)
    join_ms = type(dev).__init__.__globals__["JOIN_MS"]
    assert dev.join("Home", "") is None
    clock.ms = join_ms - 1
    assert dev.joined() is None
    clock.ms = join_ms
    assert dev.joined() is False


def test_the_link_is_the_bars_glyph_state_through_the_ports_station(tmp_path, monkeypatch):
    """`link()` where the board has no kernel driver: down with no station,
    up with nothing asked, joining while a join runs, linked, and refused
    once a join failed (moy_net.h's MOY_WIFI_DOWN .. MOY_WIFI_REFUSED)."""
    clock = _Clock()
    clock.install(monkeypatch)
    st = _Station()
    dev, _carts = _device_wifi(tmp_path, st)
    assert type(dev).link.__globals__["_LINK"][0] is None     # the host: no kernel driver
    dev.wlan = None
    assert dev.link() == 0
    dev.wlan = st
    assert dev.link() == 1
    assert dev.join("Home", "wrong") is None
    assert dev.link() == 2
    st.why = 15
    assert dev.joined() is False and dev.link() == 4
    st.up = True
    assert dev.link() == 3


def test_a_carts_connect_still_waits_its_four_seconds(tmp_path, monkeypatch):
    """`wifi.connect` in a cart keeps its answer: the join waited out."""
    clock = _Clock()
    clock.install(monkeypatch)
    st = _Station()
    dev, _carts = _device_wifi(tmp_path, st)
    assert dev.connect("Home", "pw") is False
    assert 3900 <= clock.ms <= 4100
    assert dev.joined() is False


def test_the_polled_scan_answers_none_until_the_radio_ends_it(tmp_path):
    st = _Station()
    dev, _carts = _device_wifi(tmp_path, st)
    assert dev.scan_poll() is None
    st.nets = [(b"Home", b"", 0, -50, 3, False), (b"", b"", 0, -90, 0, False)]
    assert dev.scan_poll() == [("Home", 100, True)]


def test_a_scan_that_did_not_run_says_why_in_the_panel(tmp_path):
    """The radio off, or busy with its joins, is no empty street: the service
    raises, a cart's scan() stays a list, and Settings says it and keeps the
    saved networks to join."""
    from runtime import moy_carts
    from ws_helpers import build_ws

    class _Off(_Station):
        errno = 100

        def scan_poll(self):
            raise OSError(self.errno)

        scan = scan_poll

    st = _Off()
    dev, carts = _device_wifi(tmp_path, st)
    moy_carts.remember_wifi("Home", "pw", carts)
    with pytest.raises(OSError) as e:
        dev.scan_poll()
    assert e.value.args == (100, "the radio is off")
    assert dev.scan() == []

    ws = build_ws(tmp_path / "ws")
    ws.wifi = dev
    ws.open_settings()
    sl = ws.settings_layer
    for st.errno, words in ((100, "the radio is off"),
                            (16, "the radio is busy joining a network"), (5, "error 5")):
        sl._wifi_rescan()
        assert not sl.wifi_scanning and sl.wifi_msg == "Can't scan: " + words
        assert sl.wifi_nets == [("Home", None, False)]


def test_autoconnect_asks_for_the_last_joined_network_and_returns(tmp_path, monkeypatch):
    from runtime import moy_carts
    clock = _Clock()
    clock.install(monkeypatch)
    st = _Station()
    dev, carts = _device_wifi(tmp_path, st)
    moy_carts.remember_wifi("Old", "a", carts)
    moy_carts.remember_wifi("Home", "b", carts)
    auto = type(dev).__init__.__globals__["autoconnect_wifi"]
    assert auto(dev) is None
    assert st.asked == [("Home", "b")] and clock.ms == 0


def test_a_kernel_that_keeps_no_network_is_handed_the_last_joined(tmp_path, monkeypatch):
    from runtime import moy_carts
    dev, carts = _device_wifi(tmp_path, _Station())
    keep = type(dev).__init__.__globals__["keep_saved"]
    had, given = [0], []
    monkeypatch.setitem(sys.modules, "moy_net", type("N", (), {
        "wifi_kept": staticmethod(lambda: had[0]),
        "wifi_keep": staticmethod(lambda s, p: given.append((s, p)))}))
    keep(dev)
    assert given == []                      # none saved
    moy_carts.remember_wifi("Old", "a", carts)
    moy_carts.remember_wifi("Home", "b", carts)
    keep(dev)
    assert given == [("Home", "b")]
    had[0] = 1
    keep(dev)
    assert given == [("Home", "b")]


class _SlowWifi(object):
    """The Settings panel's service with the board's timing: a scan and a
    join that each end on a later poll."""

    def __init__(self):
        self.polls = 0
        self.verdict = None

    def status(self):
        return (bool(self.verdict), "Cafe" if self.verdict else None, None)

    def known(self):
        return ["Cafe"] if self.verdict else []

    def scan_poll(self):
        self.polls += 1
        return None if self.polls < 3 else [("Cafe", 60, True)]

    def join(self, ssid, password=""):
        return None

    def joined(self):
        return self.verdict

    def radio_on(self):
        return True

    def radio_off(self):
        pass


def test_the_settings_panel_polls_its_scan_and_join(tmp_path):
    from runtime import moybyte, settings_layer
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = w = _SlowWifi()
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    assert sl.wifi_scanning and sl.wifi_msg == settings_layer.WIFI_LOOKING
    wid = sl._wifi_wake
    assert wid in moybyte.WAKES.by_id
    sl._wifi_tick()
    assert sl.wifi_scanning and sl.wifi_nets == []
    sl._wifi_tick()
    assert not sl.wifi_scanning and sl.wifi_nets == [("Cafe", 60, True)]
    assert sl.wifi_msg == "" and sl._wifi_wake is None
    assert wid not in moybyte.WAKES.by_id

    sl._wifi_connect("Cafe", "secret", True)
    assert sl.wifi_busy() and sl.wifi_msg.startswith("Connecting to Cafe")
    sl._wifi_tick()
    assert sl.wifi_busy()
    w.verdict = True
    sl._wifi_tick()
    assert not sl.wifi_busy() and sl.wifi_msg == "Connected to Cafe"
    assert sl.wifi_known == ["Cafe"] and sl._wifi_wake is None

    # Leaving the panel mid-scan lets the poll go with the lease.
    sl._wifi_rescan()
    w.polls = 0
    sl._wifi_rescan()
    assert sl._wifi_wake is not None
    sl.close_page()
    assert sl._wifi_wake is None and not sl.wifi_busy()


def test_a_saved_locked_network_that_fails_asks_for_its_password_again(tmp_path):
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = w = _SlowWifi()
    w.polls = 10
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_known = ["Cafe"]
    sl.wifi_sel = 0
    sl._wifi_activate()
    assert sl.wifi_joining == ("Cafe", "", True) and sl.wifi_pick is None
    w.verdict = False
    sl._wifi_tick()
    assert sl.wifi_pick == "Cafe"


class _WeakWifi(_SlowWifi):
    """Two saved networks, the second not heard by the scan."""

    def __init__(self):
        super().__init__()
        self.polls = 10
        self.saved = ["Cafe", "Attic"]
        self.asked = []

    def known(self):
        return list(self.saved)

    def forget(self, ssid):
        self.saved.remove(ssid)

    def join(self, ssid, password=""):
        self.asked.append(ssid)
        return None


def test_a_saved_network_the_scan_missed_is_listed_joined_and_forgotten(tmp_path):
    from runtime import wifi_ui
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = w = _WeakWifi()
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    ws.frame(1 / 30)
    assert [n[0] for n in sl.wifi_nets] == ["Cafe", "Attic"]
    assert [(r.name, r.saved) for r in wifi_ui.s.nets] == [("Cafe", "Saved"), ("Attic", "Not heard")]
    sl.wifi_sel = 1
    sl._wifi_activate()
    w.verdict = False
    sl._wifi_tick()
    # Out of range is no wrong password: none is asked.
    assert w.asked == ["Attic"] and sl.wifi_pick is None and not sl.wifi_busy()
    sl.wifi_sel = 1
    sl._wifi_forget()
    assert w.saved == ["Cafe"] and [n[0] for n in sl.wifi_nets] == ["Cafe"] and sl.wifi_sel == 0
    # A heard one forgotten stays listed, unsaved.
    sl._wifi_forget()
    ws.frame(1 / 30)
    assert w.saved == [] and [(r.name, r.saved) for r in wifi_ui.s.nets] == [("Cafe", "")]


class _LateWifi(_SlowWifi):
    """The Guition P4's join through its C6: the verdict reads failed (a
    retry's reason, or JOIN_MS passed) while the kernel's driver retries,
    and the link comes up after."""

    def __init__(self):
        super().__init__()
        self.polls = 10
        self.up = False

    def status(self):
        return (self.up, "Cafe" if self.up else None, "10.0.0.9" if self.up else None)

    def known(self):
        return ["Cafe"]


def test_a_join_that_read_as_failed_returns_to_the_setup_when_its_link_comes(tmp_path):
    """The setup's Wi-Fi step on a saved network: the join reads failed and
    the page asks for the password again, then the station's retry brings
    the link up. The page says connected, the question goes and the setup
    is back, its Next on, as for a join that said so (the Guition P4's
    journey stopped there, the link up, about one full pass in four)."""
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = w = _LateWifi()
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_setup(True)
    sl.open_page("wifi")
    assert sl.showing("setup") and sl.page == "wifi"
    sl.wifi_known = ["Cafe"]
    sl.wifi_sel = 0
    sl._wifi_activate()
    w.verdict = False
    sl._wifi_tick()
    assert sl.wifi_pick == "Cafe" and sl.wifi_late == "Cafe"
    assert sl._wifi_wake is not None
    sl._wifi_tick()
    assert sl.wifi_pick == "Cafe" and sl.page == "wifi"
    w.up = True
    sl._wifi_tick()
    assert sl.wifi_pick is None and sl.wifi_msg == "Connected to Cafe"
    assert sl.wifi_late is None and sl._wifi_wake is None
    sl.draw(0.016)
    assert sl.page == "setup"


def test_a_failed_join_is_watched_only_while_the_page_holds_the_radio(tmp_path):
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = w = _LateWifi()
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl._wifi_connect("Cafe", "wrong", True)
    w.verdict = False
    sl._wifi_tick()
    assert sl.wifi_msg == "That password didn't work." and sl.wifi_late == "Cafe"
    sl.close_page()
    assert sl.wifi_late is None and sl._wifi_wake is None


def test_the_board_transport_polls_the_link_it_dialled(monkeypatch):
    wire_links = _wire_links()
    import moy_ota
    clock = _Clock()
    clock.install(monkeypatch)
    state = {"up": False, "dials": 0}

    class Wifi:
        def status(self):
            return (state["up"], None, None)

    def dial(w):
        state["dials"] += 1
        return None

    net = wire_links.CartNet(Wifi(), dial)
    assert net.ready() is None and state["dials"] == 1
    assert net.ready() is None and state["dials"] == 1
    state["up"] = True
    assert net.ready() is True
    state["up"] = False
    assert net.ready() is None and state["dials"] == 2
    clock.ms = 21300
    assert net.ready() is None              # a P4's slow association through its C6
    clock.ms = moy_ota.DIAL_MS
    assert net.ready() is False
    net.dial()
    assert state["dials"] == 3
    Wifi.link = lambda self: sys.modules["cart_net"].JOINING
    net.dial()
    assert state["dials"] == 3              # the kernel's own dial runs
    Wifi.link = lambda self: 4
    net.dial()
    assert state["dials"] == 4
    assert wire_links.CartNet(None).ready() is False


def _wire_links():
    from runtime import net_binding
    sys.modules["moy_net"] = net_binding
    if str(ROOT / "device") not in sys.path:
        sys.path.insert(0, str(ROOT / "device"))
    import wire_links
    return wire_links


class _BrokenScan(_SlowWifi):
    """A station whose scan raises a long cause, and whose join is refused."""

    CAUSE = "Wifi Internal Error: the radio's firmware did not answer the scan in time"

    def scan_poll(self):
        raise OSError(self.CAUSE)


def test_a_settings_dead_end_keeps_its_cause_whole_and_says_the_retry(tmp_path):
    """docs/os_voice_v1.md §5: what happened, what to do, the cause exact and
    never cut short -- the panel's line wraps instead of truncating."""
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    ws.wifi = w = _BrokenScan()
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    for _ in range(3):
        sl._wifi_tick()
    assert sl.wifi_msg == "Can't scan: " + _BrokenScan.CAUSE
    sl._wifi_connect("Cafe", "", False)
    w.verdict = False
    sl._wifi_tick()
    assert sl.wifi_msg == "Couldn't connect. Pick it to try again."


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_the_saved_networks_outlive_a_read_that_fails(tmp_path):
    """A read that fails (a card's error, no memory for the open), of the
    list and of its backup, is no empty list: a join or a forget meanwhile
    raises instead of saving its one change over every network."""
    from runtime import moy_carts

    carts = _two_saved(tmp_path)
    store = moy_carts.wifi_store_path(carts)
    before = open(store).read()
    kept = [p for p in Path(store).parent.iterdir() if "wifi.json" in p.name]
    for p in kept:
        p.chmod(0)
    try:
        assert moy_carts.load_wifi(carts) == [], "the boot's join goes on without"
        with pytest.raises(OSError):
            moy_carts.remember_wifi("Guest", "guestpw", carts)
        with pytest.raises(OSError):
            moy_carts.forget_wifi("Home", carts)
    finally:
        for p in kept:
            p.chmod(0o600)
    assert open(store).read() == before
    assert len(moy_carts.remember_wifi("Guest", "guestpw", carts)) == 3


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_an_older_backup_answers_for_a_file_that_will_not_read_and_never_replaces_it(tmp_path):
    """The list unreadable once beside an older, good backup: a reader has
    the backup's networks, a writer an error, and the file its own bytes."""
    from runtime import moy_carts, moy_docs, moy_fs

    carts = _two_saved(tmp_path)
    store = Path(moy_carts.wifi_store_path(carts))
    before = store.read_bytes()
    moy_fs._publish_bak(str(store), '{"networks": [{"ssid": "Old", "password": "x"}]}')
    moy_fs._write(str(tmp_path / ".publish"), "")       # no marker names the list
    store.chmod(0)
    try:
        assert [n["ssid"] for n in moy_docs.load_wifi(carts)] == ["Old"]
        with pytest.raises(OSError):
            moy_carts.remember_wifi("Guest", "guestpw", carts)
        with pytest.raises(OSError):
            moy_carts.forget_wifi("Old", carts)
    finally:
        store.chmod(0o600)
    assert store.read_bytes() == before
    assert [n["ssid"] for n in moy_docs.load_wifi(carts)] == ["Work", "Home"]
