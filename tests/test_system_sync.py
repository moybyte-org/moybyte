"""The console's own documents between a board and the page it serves.

A board-served page reads the board's portable Settings and badges through
GET /console.json and sends its changes back as system batches; the board's C
parks them for the VM (native/moy_net/moy_webhost.c), which merges them key by
key (runtime/carts/moy_sync.py's SYSTEM_KEYS, merge_system, SystemReceiver). The
board is of record, so most of what is pinned here is what a page can NOT do:
change a key the board keeps for itself, turn on unsigned code, read or write
anything without a paired session, or take a badge away. The real-browser round trip is
tests/test_web_board_system_e2e.py.
"""

import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from net_ports import free_port

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "device"))

import moy_webhost as wh                                       # noqa: E402
import console_webhost as cw                                   # noqa: E402
from runtime import moy_sync, net_binding as nb               # noqa: E402
from runtime.moy_spine import Settings                        # noqa: E402
from runtime.moy_carts import parse_settings as _doc, settings_text as _text  # noqa: E402

SETTINGS = moy_sync.SYSTEM_SETTINGS

PORTABLE, LOCAL, BOARD = moy_sync.PORTABLE, moy_sync.LOCAL, moy_sync.BOARD


@pytest.fixture(autouse=True)
def _kernel_host():
    nb._bake({})
    yield
    nb.web_stop()
    nb.web_events()
    nb._bake({})


class _Rows(Settings):
    """Settings whose save hook counts the writes."""

    def __init__(self, doc=None):
        self.saves = []
        super().__init__(lambda text: self.saves.append(text) or True)
        if doc:
            self.adopt(doc)


BOARD_DOC = {
    "theme": "dusk", "theme_variant": "dark", "name": "Mia", "author": "mia",
    "show_fps": True, "volume": 2, "font_scale": 2,
    "ota_channel": "stable", "consent": {"a.b": {"perms": [], "off": []}},
    "app_guard": {"local.calc": [3, 0]},
    "favorites": ["/sd/moybyte/carts/moybyte.star_catcher.moy"],
    "paint_doc": "sunset.moyimg", "retired_thing": 7,
}


# -- the table ----------------------------------------------------------------


@pytest.mark.parametrize("key,cls", [
    ("theme", PORTABLE), ("theme_variant", PORTABLE),
    ("layout_theme", PORTABLE), ("home_style", PORTABLE), ("name", PORTABLE),
    ("author", PORTABLE),
    ("steady", PORTABLE), ("show_fps", PORTABLE), ("favorites", PORTABLE),
    ("plays", PORTABLE), ("desk_mru", PORTABLE),
    ("paint_doc", PORTABLE), ("paint_doc_kind", PORTABLE),
    ("local.notes_draft", PORTABLE), ("moybyte.calc_mem", PORTABLE),
    ("volume", LOCAL), ("brightness", LOCAL), ("idle_dim", LOCAL),
    ("idle_saver", LOCAL), ("idle_blank", LOCAL), ("font_scale", LOCAL),
    ("chrome_scale", LOCAL), ("crisp_pixels", LOCAL), ("two_player", LOCAL),
    ("diag_live", LOCAL), ("diag_sd", LOCAL), ("app_guard", LOCAL),
    ("wallpaper_guard", LOCAL),
    ("ota_channel", BOARD), ("ntp_server", BOARD), ("setup", BOARD), ("consent", LOCAL),
    ("ssh", BOARD), ("service_run", BOARD),
    ("frameskip", LOCAL), ("never_heard_of_it", LOCAL), ("paint_", LOCAL),
])
def test_every_key_has_its_class_and_an_unknown_one_is_local(key, cls):
    assert moy_sync.key_class(key) == cls


def test_a_board_with_no_screen_takes_its_services_switches_from_its_page():
    """A Zero's page is its only screen (owner, 2026-12-04): which of its
    services run, and whether SSH serves, cross as PORTABLE keys there, and
    nowhere else."""
    assert moy_sync.HEADLESS_KEYS == {"service_run": dict, "ssh": bool}
    for key in moy_sync.HEADLESS_KEYS:
        assert moy_sync.key_class(key) == BOARD
        assert moy_sync.key_class(key, headless=True) == PORTABLE
    for key in ("ota_channel", "ntp_server", "setup"):
        assert moy_sync.key_class(key, headless=True) == BOARD
    for key in ("consent", "volume", "never_heard_of_it"):
        assert moy_sync.key_class(key, headless=True) == PORTABLE, "a Zero keeps the rest"
    run = {"moymesh": False}
    rows = _Rows({"theme": "dusk", "service_run": run})
    assert _doc(moy_sync.system_pull(rows)[SETTINGS]) == {"theme": "dusk"}
    assert _doc(moy_sync.system_pull(rows, True)[SETTINGS])["service_run"] == run
    page = {"theme": "dusk", "service_run": {"moymesh": True}}
    assert moy_sync.merge_system(rows, _text(page), "/c") == []
    assert rows.get("service_run") == run, "a console keeps its own"
    assert moy_sync.merge_system(rows, _text(page), "/c", True) == ["service_run"]
    assert rows.get("service_run") == {"moymesh": True}
    bad = {"theme": "dusk", "service_run": ["moymesh"]}
    assert moy_sync.merge_system(rows, _text(bad), "/c", True) == []
    assert rows.get("service_run") == {"moymesh": True}, "a list is the wrong shape"


def test_the_author_key_is_the_stores_own():
    from runtime.moy_store_base import USER_NS_KEY
    assert moy_sync.SYSTEM_KEYS[USER_NS_KEY][0] == PORTABLE


def test_every_settings_toggle_is_classified():
    """A toggle added to SETTINGS_TOGGLES without a SYSTEM_KEYS entry would be
    LOCAL by default -- safe, but a decision nobody made."""
    from runtime.settings_layer import SETTINGS_TOGGLES
    for key, *_ in SETTINGS_TOGGLES:
        assert key in moy_sync.SYSTEM_KEYS, key


def test_every_system_app_that_keeps_prefs_has_its_namespace_listed():
    """A system app's prefs rows are `<ns>_<key>`, its ns its declaration's
    prefs_ns or its id: one that takes the prefs role must be named in
    SYSTEM_PREFS_NS, or its rows stay on each console without anybody having
    decided so."""
    from runtime.app_decls import APPS
    n = 0
    for app in APPS:
        if "prefs" in app["needs"]:
            n += 1
            ns = app.get("prefs_ns") or app["id"]
            assert ns in moy_sync.SYSTEM_PREFS_NS, (app["id"], ns)
    assert n


# -- the pull ------------------------------------------------------------------

BADGES_KEY = "moybyte.achievements_badges"     # the achievements process's prefs row


def test_the_pull_carries_the_portable_rows_and_never_the_boards_own():
    rows = _Rows(dict(BOARD_DOC, milestones={"played": ["a"]}))
    pull = moy_sync.system_pull(rows)
    assert set(pull) == {SETTINGS}
    sent = _doc(pull[SETTINGS])
    assert sent == {
        "theme": "dusk", "theme_variant": "dark", "name": "Mia",
        "author": "mia", "show_fps": True, "paint_doc": "sunset.moyimg",
        "favorites": ["moybyte.star_catcher.moy"]}
    for key in ("ota_channel", "consent", "volume",
                "app_guard", "retired_thing"):
        assert key not in sent
    assert "milestones" not in sent           # the shell's own count stays each console's


def test_the_badges_cross_as_the_achievements_processs_prefs_row():
    """The badges are a row of the settings file (an app's prefs, its
    namespace a cart id), so they cross with the portable rows: the board's
    in its pull, the page's in its batch."""
    row = {"system": {"name": "Moybyte", "found": {"first_open": [20261012, "First Steps",
                                                                  "app", "Open a cart"]}}}
    assert moy_sync.key_class(BADGES_KEY) == moy_sync.PORTABLE
    pull = moy_sync.system_pull(_Rows(dict(BOARD_DOC, **{BADGES_KEY: row})))
    assert _doc(pull[SETTINGS])[BADGES_KEY] == row
    rows = _Rows(BOARD_DOC)
    page = dict(_doc(moy_sync.system_pull(rows)[SETTINGS]), **{BADGES_KEY: row})
    assert BADGES_KEY in moy_sync.merge_system(rows, _text(page), "/c")
    assert rows.get(BADGES_KEY) == row


def test_a_pulled_document_lands_under_the_pages_carts_root():
    text = _text({"favorites": ["a.moy", "/x/carts/b.moy", "", ".."],
                       "plays": {"a.moy": [3, 20261020]},
                       "desk_mru": ["b.moy"], "theme": "dusk"})
    doc = _doc(moy_sync.rebase_system(text, "/moy/carts"))
    assert doc == {"favorites": ["/moy/carts/a.moy", "/moy/carts/b.moy"],
                   "plays": {"/moy/carts/a.moy": [3, 20261020]},
                   "desk_mru": ["/moy/carts/b.moy"], "theme": "dusk"}
    assert moy_sync.rebase_system("not a row\n", "/moy/carts") == ""


# -- the merge -------------------------------------------------------------------


def _merge(doc, board=None, root="/sd/moybyte/carts"):
    rows = _Rows(BOARD_DOC if board is None else board)
    changed = moy_sync.merge_system(rows, _text(doc), root)
    return rows, changed


def test_a_portable_change_lands_and_reports_its_key():
    page = _doc(moy_sync.system_pull(_Rows(BOARD_DOC))[SETTINGS])
    page["theme"] = "night"
    rows, changed = _merge(page)
    assert changed == ["theme"]
    assert rows.get("theme") == "night"
    assert len(rows.saves) == 1, "one write for the batch"


def test_an_unchanged_document_changes_nothing_and_writes_nothing():
    page = _doc(moy_sync.system_pull(_Rows(BOARD_DOC))[SETTINGS])
    rows, changed = _merge(page)
    assert changed == [] and rows.saves == []
    assert json.loads(rows.dump()) == BOARD_DOC


def test_a_page_cannot_change_a_key_the_board_keeps():
    page = dict(BOARD_DOC, volume=7, font_scale=1, idle_blank=0,
                app_guard={}, two_player=True, never_heard_of_it=1)
    rows, changed = _merge(page)
    assert changed == []
    for key in ("volume", "font_scale", "app_guard"):
        assert rows.get(key) == BOARD_DOC[key]
    for key in ("idle_blank", "two_player", "never_heard_of_it"):
        assert rows.get(key) is None


NATIVE = {"a.b": {"perms": ["full_access"], "off": []}}


def test_a_consoles_page_can_never_consent_to_unsigned_code_or_move_the_channel():
    """A console's page that sends a consent record granting "full_access" (what admits
    unsigned code) and the unstable channel changes neither."""
    page = dict(BOARD_DOC, consent=NATIVE, ota_channel="unstable")
    rows, changed = _merge(page)
    assert rows.get("consent") == BOARD_DOC["consent"]
    assert rows.get("ota_channel") == "stable"
    assert "consent" not in changed
    # ...and a board that never had the row does not gain it either.
    rows, _ = _merge({"consent": NATIVE, "theme": "dusk"}, board={"theme": "dusk"})
    assert rows.get("consent") is None


def test_a_zero_keeps_everything_its_page_sets_but_its_board_keys():
    """A Zero's page is its only screen (owner, 2026-12-07: "we keep
    everything on the board"): its consent records, a cart's prefs and its
    LOCAL settings land; its update channel does not."""
    page = dict(BOARD_DOC, consent=NATIVE, ota_channel="unstable", font_scale=3,
                moymesh_key="k1")
    rows = _Rows(BOARD_DOC)
    changed = moy_sync.merge_system(rows, _text(page), "/carts", headless=True)
    assert rows.get("consent") == NATIVE and rows.get("font_scale") == 3
    assert rows.get("moymesh_key") == "k1"
    assert rows.get("ota_channel") == "stable" and "ota_channel" not in changed
    pulled = _doc(moy_sync.system_pull(rows, headless=True)[SETTINGS])
    assert pulled["consent"] == NATIVE and pulled["moymesh_key"] == "k1"
    assert "ota_channel" not in pulled


def test_an_installed_carts_prefs_cross_whatever_its_id():
    """A shelf's ids carry no dot ("moymesh"): an installed cart's prefs
    cross by its id, and an unknown namespace's stay LOCAL."""
    page = dict(BOARD_DOC, moymesh_key="k1", gone_key="x")
    rows = _Rows(BOARD_DOC)
    changed = moy_sync.merge_system(rows, _text(page), "/carts", carts={"moymesh"})
    assert "moymesh_key" in changed and rows.get("moymesh_key") == "k1"
    assert rows.get("gone_key") is None
    rows, _ = _merge(page)
    assert rows.get("moymesh_key") is None, "not installed: LOCAL"


def test_a_value_of_the_wrong_shape_is_passed_over():
    rows, changed = _merge(dict(BOARD_DOC, show_fps="yes", theme=3,
                                favorites="all"))
    assert changed == []
    assert rows.get("show_fps") is True and rows.get("theme") == "dusk"


def test_a_portable_key_the_page_dropped_is_dropped_here():
    page = _doc(moy_sync.system_pull(_Rows(BOARD_DOC))[SETTINGS])
    del page["paint_doc"]
    rows, changed = _merge(page)
    assert changed == ["paint_doc"] and rows.get("paint_doc") is None
    assert rows.get("volume") == 2, "a key the page never had stays"


def test_an_empty_document_says_nothing():
    rows, changed = _merge({})
    assert changed == [] and json.loads(rows.dump()) == BOARD_DOC


def test_cart_paths_land_under_the_boards_own_root():
    rows, changed = _merge(dict(
        BOARD_DOC, favorites=["/moy/carts/moybyte.star_catcher.moy",
                              "/moy/carts/local.hop.moy"],
        plays={"/moy/carts/local.hop.moy": [2, 20261020]}))
    assert sorted(changed) == ["favorites", "plays"]
    assert rows.get("favorites") == [
        "/sd/moybyte/carts/moybyte.star_catcher.moy",
        "/sd/moybyte/carts/local.hop.moy"]
    assert rows.get("plays") == {"/sd/moybyte/carts/local.hop.moy": [2, 20261020]}


def test_a_document_that_is_not_text_is_refused_and_its_bad_lines_say_nothing():
    rows = _Rows(BOARD_DOC)
    for doc in (None, 3, ["x"]):
        with pytest.raises(TypeError):
            moy_sync.merge_system(rows, doc, "/c")
    assert moy_sync.merge_system(rows, "[]\n{\ntheme dusk\n", "/c") == []
    assert json.loads(rows.dump()) == BOARD_DOC


# -- the receiver -------------------------------------------------------------------


def _rx_apply(ops, rows=None, rx=None):
    rows = rows if rows is not None else _Rows(BOARD_DOC)
    rx = rx or moy_sync.SystemReceiver()
    return rx.apply(ops, rows, "/sd/moybyte/carts"), rows, None


def test_the_receiver_takes_the_settings_and_refuses_the_rest():
    (applied, errors, changed), rows, _ = _rx_apply([
        {"p": SETTINGS, "t": _text({"theme": "night"})},
        {"p": SETTINGS, "d": 1},
        {"p": "shared.moygfx", "b": "AAAA"},
        {"p": "wifi.json", "t": "[]"},
        {"p": "achievements.json", "t": "{}"},
        {"p": SETTINGS, "t": 3},
        "junk"], rows=_Rows({"theme": "dusk", "volume": 3}))
    assert applied == 1 and changed == ["theme"]
    assert errors == [(1, "kept on the console"), (2, "stays on the console"),
                      (3, "stays on the console"), (4, "stays on the console"),
                      (5, "not a document"), (6, "bad op")]
    assert rows.get("theme") == "night"


def test_a_document_in_parts_lands_at_its_publish_across_batches():
    text = _text(dict(BOARD_DOC, name="Leo"))
    rx = moy_sync.SystemReceiver()
    rows = _Rows(BOARD_DOC)
    (a1, e1, c1), _, _ = _rx_apply([{"p": SETTINGS, "t": text[:20],
                                     "part": 0}], rows=rows, rx=rx)
    assert (a1, e1, c1) == (1, [], []) and rows.get("name") == "Mia"
    (a2, e2, c2), _, _ = _rx_apply([{"p": SETTINGS, "t": text[20:],
                                     "part": 1},
                                    {"p": SETTINGS, "pub": 1}],
                                   rows=rows, rx=rx)
    assert (a2, e2, c2) == (2, [], ["name"]) and rows.get("name") == "Leo"
    (_a, e3, _c), _, _ = _rx_apply([{"p": SETTINGS, "pub": 1}], rx=rx)
    assert e3 == [(0, "nothing to publish")]
    (_a, e4, _c), _, _ = _rx_apply([{"p": SETTINGS, "t": "x",
                                     "part": 1}], rx=moy_sync.SystemReceiver())
    assert e4 == [(0, "part out of order")]


def test_parts_the_next_batch_does_not_go_on_with_are_dropped():
    """A page that left mid-document leaves nothing held on the board."""
    rx = moy_sync.SystemReceiver()
    _rx_apply([{"p": SETTINGS, "t": "x" * 4000, "part": 0}], rx=rx)
    assert rx._parts
    _rx_apply([], rx=rx)
    assert rx._parts == {}
    (_a, errors, _c), _, _ = _rx_apply([{"p": SETTINGS, "t": "y", "part": 1}], rx=rx)
    assert errors == [(0, "part out of order")]


# -- the webhost ----------------------------------------------------------------------


class _Ws:
    """What ConsoleSystem reads of a console: its rows, its carts root and
    the re-apply verb."""

    def __init__(self, doc=None):
        self.system = _Rows(BOARD_DOC if doc is None else doc)
        self.carts_root = "/sd/moybyte/carts"
        self.carts = type("Carts", (), {"all": []})()
        self.applied = []
        self.spine = self            # the console's spine, answered here

    def apply_system_keys(self, keys):
        self.applied.append(list(keys))


def _store(tmp_path):
    root = tmp_path / "carts"
    (root / "hop.moy").mkdir(parents=True)
    (root / "hop.moy" / "main.py").write_text("x = 1\n")
    return root


def _host(tmp_path, ws=None, **kw):
    """A host with its sign-in on over `tmp_path`/system, and a page paired
    with it (`.page`, tests/seal_client.py)."""
    kw.setdefault("port", 0)
    system = None if ws is False else cw.ConsoleSystem(ws or _Ws())
    folder = tmp_path / "system"
    folder.mkdir(exist_ok=True)
    h = wh.WebHost(str(_store(tmp_path)), auth=str(folder), system=system, **kw)
    h.handle_http("GET", "/sync", b"")
    return h


def _paired(h, send=None):
    import seal_client
    page = seal_client.Browser(send or h.handle_http)
    page.pair_token(nb.web_token())
    return page


def _batch(ops, v=2, root="system"):
    return json.dumps({"v": v, "root": root, "ops": ops}).encode()


def _status(resp):
    return int(resp.split(b" ", 2)[1])


def _json(resp):
    return json.loads(resp.split(b"\r\n\r\n", 1)[1])


def test_the_pull_and_a_system_batch_need_a_paired_page(tmp_path):
    ws = _Ws()
    h = _host(tmp_path, ws)
    assert _status(h.handle_http("GET", "/console.json", b"")) == 401
    assert _status(h.handle_http("GET", "/console.json?pin=4821", b"")) == 401
    ops = [{"p": SETTINGS, "t": _text({"theme": "night"})}]
    assert _status(h.handle_http("POST", "/sync", _batch(ops))) == 401
    assert ws.system.get("theme") == "dusk" and ws.applied == []
    st, doc = _paired(h).json("GET", "/console.json")
    assert st == 200 and _doc(doc[SETTINGS])["theme"] == "dusk"


def test_a_system_batch_is_merged_and_its_keys_re_applied(tmp_path):
    ws = _Ws()
    h = _host(tmp_path, ws)
    page = _doc(moy_sync.system_pull(ws.system)[SETTINGS])
    page.update(theme="night", show_fps=False, consent=NATIVE)
    st, doc = _paired(h).json("POST", "/sync", json.loads(_batch([
        {"p": SETTINGS, "t": _text(page)}])))
    assert st == 200 and doc == {"ok": 1, "err": []}
    assert ws.system.get("theme") == "night"
    assert ws.system.get("show_fps") is False
    assert ws.system.get("consent") == BOARD_DOC["consent"]
    assert ws.system.get("favorites") == BOARD_DOC["favorites"]
    assert [sorted(k) for k in ws.applied] == [["show_fps", "theme"]]


def test_a_host_without_the_system_root_refuses_its_batch(tmp_path):
    """A host built with no system root refuses the batch, never misfiles
    it; firmware from before the root refuses it too, as a batch it cannot
    parse."""
    h = _host(tmp_path, ws=False)
    page = _paired(h)
    ops = [{"p": SETTINGS, "t": ""}]
    assert page.json("POST", "/sync", json.loads(_batch(ops))) == (
        400, {"error": "no such store"})
    target, _b, _seq = page.seal("GET", "/console.json")
    assert _status(h.handle_http("GET", target, b"")) == 404
    assert not (tmp_path / "carts" / SETTINGS).exists()
    assert not (tmp_path / SETTINGS).exists()


def test_a_zero_keeps_the_pages_settings_in_its_store(tmp_path, monkeypatch):
    """The Zero has no console to apply them to, and still keeps them
    (`StoreSystem`, issue 269): a theme a page picks and its badges land in
    the store's system/settings, and the next page -- a fresh browser, as
    board mode keeps nothing in the tab -- pulls them back. Without it a
    reload came back on the default theme with the custom one on the shelf."""
    import zero_host
    carts = _store(tmp_path)
    (tmp_path / "system").mkdir()
    monkeypatch.setattr(zero_host, "CARTS_DIR", str(carts))
    system = zero_host.make_system()
    assert isinstance(system, wh.StoreSystem)
    h = wh.WebHost(str(carts), auth=str(tmp_path / "system"), system=system, port=0)
    h.handle_http("GET", "/sync", b"")
    page = _paired(h)
    st, doc = page.json("GET", "/console.json")
    assert st == 200 and _doc(doc[SETTINGS]) == {}
    sent = {"theme": "custom", "theme_variant": "dark", "show_fps": True,
            "volume": 7, "consent": NATIVE}
    st, doc = page.json("POST", "/sync", json.loads(_batch([
        {"p": SETTINGS, "t": _text(sent)}])))
    assert st == 200 and doc == {"ok": 1, "err": []}
    kept = _doc((tmp_path / SETTINGS).read_text())
    assert kept == sent, "a Zero keeps everything its page sets (owner, 2026-12-07)"
    # A reset: the next host reads the store, and a new page pulls them.
    h2 = wh.WebHost(str(carts), auth=str(tmp_path / "system"),
                    system=wh.StoreSystem(str(carts)), port=0)
    h2.handle_http("GET", "/sync", b"")
    st, doc = _paired(h2).json("GET", "/console.json")
    assert _doc(doc[SETTINGS]) == kept


def test_a_zeros_page_sets_its_services_switches_and_a_consoles_does_not(tmp_path):
    """`service_run` crosses from a Zero's page to its store and back, and
    its host hears the change (`on_keys`, the services' host); a console
    (`ConsoleSystem`) and a console's twin keep theirs."""
    carts = _store(tmp_path)
    heard = []
    system = wh.StoreSystem(str(carts), on_keys=heard.append)
    sent = {"theme": "dusk", "service_run": {"moymesh": False}}
    assert system.apply([{"p": SETTINGS, "t": _text(sent)}]) == (1, [])
    assert [sorted(k) for k in heard] == [["service_run", "theme"]]
    assert _doc((tmp_path / SETTINGS).read_text()) == sent
    assert _doc(system.pull()[SETTINGS]) == sent
    assert system.apply([{"p": SETTINGS, "t": _text(sent)}]) == (1, [])
    assert len(heard) == 1, "an unchanged document is no change"
    twin = wh.StoreSystem(str(carts), headless=False)
    assert "service_run" not in _doc(twin.pull()[SETTINGS])
    ws = _Ws({"service_run": {"moymesh": True}})
    console = cw.ConsoleSystem(ws)
    assert "service_run" not in _doc(console.pull()[SETTINGS])
    console.apply([{"p": SETTINGS, "t": _text({"service_run": {"moymesh": False}})}])
    assert ws.system.get("service_run") == {"moymesh": True}


def test_a_carts_batch_still_applies_in_c_beside_the_system_root(tmp_path):
    h = _host(tmp_path)
    st, doc = _paired(h).json("POST", "/sync", {"v": 1, "ops": [
        {"p": "hop.moy/main.py", "t": "x = 2\n"}]})
    assert doc["ok"] == 1
    assert (tmp_path / "carts" / "hop.moy" / "main.py").read_text() == "x = 2\n"


def _exchange(host, raw, polls=400):
    out = {}

    def client():
        c = socket.create_connection(("127.0.0.1", host.port), timeout=5)
        c.sendall(raw)
        got = b""
        while True:
            k = c.recv(65536)
            if not k:
                break
            got += k
        c.close()
        out["r"] = got

    t = threading.Thread(target=client)
    t.start()
    for _ in range(polls):
        host.poll()
        if not t.is_alive():
            break
        time.sleep(0.005)
    t.join(5)
    assert not t.is_alive(), "the exchange never finished"
    return out["r"]


def test_over_a_socket_the_c_parks_the_batch_for_the_vm(tmp_path):
    """The board's own path: the kernel's poll opens the sealed system batch
    and parks it, the VM's poll takes it, merges it and answers, and the C
    seals that answer on the same connection."""
    ws = _Ws()
    h = _host(tmp_path, ws, port=free_port())
    h.start(ip="127.0.0.1")
    try:
        def send(method, target, body):
            return _exchange(h, ("%s %s HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n"
                                 % (method, target, len(body))).encode() + body)
        page = _paired(h, send)
        st, doc = page.json("POST", "/sync", json.loads(_batch([{"p": SETTINGS, "t": _text(
            dict(_doc(moy_sync.system_pull(ws.system)[SETTINGS]),
                 theme="night"))}])))
        assert st == 200 and doc == {"ok": 1, "err": []}
        assert ws.system.get("theme") == "night"
        assert ws.applied == [["theme"]]
        st, doc = page.json("GET", "/console.json")
        assert _doc(doc[SETTINGS])["theme"] == "night"
    finally:
        h.stop()


# -- the console's re-apply ----------------------------------------------------------


def test_a_theme_merged_from_the_page_is_the_consoles_at_once(tmp_path):
    """(a) the live re-apply: a theme the page picked shows on the console
    through the verb boot uses, with the row it came from unwritten again."""
    sys.path.insert(0, str(ROOT / "tests"))
    from ws_helpers import build_ws
    from runtime.chrome import THEME_NAMES
    ws = build_ws(tmp_path)
    other = next(n for n in THEME_NAMES if n != ws.look.theme_name)
    host = cw.ConsoleSystem(ws)
    page = _doc(host.pull()[SETTINGS])
    page["theme"] = other
    page["theme_variant"] = "dark"
    applied, errors = host.apply([{"p": SETTINGS, "t": _text(page)}])
    assert (applied, errors) == (1, [])
    assert ws.look.theme_name == other and ws.look.theme_variant == "dark"
    assert ws.system.get("theme") == other


def test_a_theme_no_console_has_re_applies_as_boot_reads_it(tmp_path):
    """A stored name no theme has reads as absent at boot: the default, in its
    own mode. The live re-apply lands on the same look, so a board's glass
    after a page's change is the one its next boot shows (on a Guition S3,
    2026-10-20, a row naming a retired `night` re-applied in `dark` where boot
    showed `light`)."""
    sys.path.insert(0, str(ROOT / "tests"))
    from ws_helpers import build_ws
    from runtime.chrome import DEFAULT_THEME, DEFAULT_VARIANT
    ws = build_ws(tmp_path)
    ws.system.set("theme", "no_such_theme", persist=False)
    ws.system.set("theme_variant", "dark")
    ws.spine.apply_system_keys(["theme", "theme_variant"])
    live = (ws.look.theme_name, ws.look.theme_variant)
    assert live == (DEFAULT_THEME, DEFAULT_VARIANT)
    assert live == (lambda w: (w.look.theme_name, w.look.theme_variant))(
        build_ws(tmp_path))
