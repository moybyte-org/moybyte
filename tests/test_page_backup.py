"""A backup that goes to a browser and comes back (#480): device/page_backup.py
on every board, console_webhost.ConsoleBackup on one with a screen, through the
webhost's sealed `/backup`. The browser's own half is
tests/test_backup_link.py's and tests/test_web_backup_e2e.py's."""

import io
import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest
from test_backups_page import _files, _main, _page, _press, _s, _until
from ws_helpers import build_ws

from runtime import backup_job, backup_out, moy_backup

import console_webhost  # noqa: E402  (device/, conftest's finder)
import page_backup      # noqa: E402

SECRET = "hunter2-the-password"
# What the store keeps that belongs to this console alone, beside the carts folder.
PRIVATE = ("wifi.json", "system/wifi.json", "system/keys", "system/passwd", "system/settings",
           "system/authorized_keys", "system/web_keys", "restore.json", "install/half.moy/main.py")


class Clock:
    def __init__(self):
        self.ms = 1000

    def __call__(self):
        return self.ms


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(page_backup, "_ticks_ms", c)
    return c


@pytest.fixture
def ws(tmp_path):
    backup_out._made[:] = []
    backup_out._who[0] = None
    backup_out.WRITING[:] = []
    ws = build_ws(tmp_path)
    base = Path(ws.carts_root).parent
    for rel in PRIVATE:
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_text(json.dumps({"ssid": "x", "password": SECRET}))
    (base / "files" / "Documents").mkdir(parents=True, exist_ok=True)
    (base / "files" / "Documents" / "a.txt").write_text("note")
    (base / "files" / "Roms").mkdir(exist_ok=True)
    (base / "files" / "Roms" / "big.bin").write_bytes(os.urandom(3 * console_webhost.ConsoleBackup.PIECE + 5))
    (base / "apps" / "me.game").mkdir(parents=True, exist_ok=True)
    (base / "apps" / "me.game" / "save").write_text("9")
    cart = Path(ws.carts_root) / "me.game.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text('{"title": "Mine", "main": "main.py"}')
    (cart / "main.py").write_text("x = 1")
    ws.carts.rescan()
    return ws


@pytest.fixture
def host(ws, tmp_path, clock):
    """The console's webhost with one paired page."""
    import seal_client
    from moy_webhost import WebHost

    from runtime import net_binding as nb
    auth = tmp_path / "auth"
    auth.mkdir()
    h = WebHost(ws.carts_root, auth=str(auth), backup=console_webhost.ConsoleBackup(ws, ws.carts_root))
    h.handle_http("GET", "/sync", b"")
    h.page = seal_client.Browser(h.handle_http)
    h.page.pair_token(nb.web_token())
    return h


def _call(host, method, path, body=None):
    """(status, document or bytes) of one sealed request, the board's poll run
    after it."""
    import seal_client
    raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
    try:
        code, plain = host.page.call(method, path, raw)
    except seal_client.Refused as e:
        return e.status, e.doc
    for _ in range(3):
        host.backup.step()
    return code, plain if method == "GET" and "at=" in path and code == 200 else json.loads(plain)


def _look(host):
    code, doc = _call(host, "POST", "/backup", {"action": "look"})
    assert code == 200, doc
    for _ in range(4000):
        if doc["state"] != "looking":
            return doc
        code, doc = _call(host, "GET", "/backup?job=%d" % doc["job"])
    raise AssertionError(doc)


def _take(host, doc, files=True):
    """The archive as a page fetches it: its bytes, and the last document."""
    job, got = doc["job"], b""
    code, doc = _call(host, "POST", "/backup", {"action": "write", "job": job, "files": files})
    assert code == 200, doc
    for _ in range(4000):
        code, b = _call(host, "GET", "/backup?job=%d&at=%d" % (job, len(got)))
        assert code == 200 and isinstance(b, bytes) and len(b) <= doc["piece"], b
        got += b
        if not b:
            _c, doc = _call(host, "GET", "/backup?job=%d" % job)
            if doc["state"] == "done" and doc["size"] == len(got):
                assert _call(host, "POST", "/backup", {"action": "stop", "job": job})[0] == 200
                return got, doc
            assert doc["state"] in ("copying", "done"), doc
    raise AssertionError(len(got))


def _send(host, raw, name="moybyte-2026-12-28-1207.zip", piece=None):
    code, doc = _call(host, "POST", "/backup", {"action": "restore", "name": name, "size": len(raw)})
    assert code == 200, doc
    n = piece or doc["piece"]
    for at in range(0, len(raw), n):
        code, doc = _call(host, "POST", "/backup?job=%d&at=%d" % (doc["job"], at), raw[at:at + n])
        assert code == 200, doc
    return doc


def _console_makes(ws):
    """The archive Settings' own page writes to the store, read and removed."""
    b = backup_job.Backup(ws.carts_root, "own.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    raw = Path(b.path).read_bytes()
    os.remove(b.path)
    return raw


# -- the backup -------------------------------------------------------------------------

def test_a_browser_gets_the_very_archive_the_console_writes(ws, host):
    own = _console_makes(ws)
    room = _files(ws)
    doc = _look(host)
    assert doc["state"] == "ready" and doc["restore"] is True and doc["own"] > 90000
    assert doc["games"] == 1 and 0 <= len(own) - doc["all"] < 400 and doc["few"] < doc["all"] - doc["own"]
    got, end = _take(host, doc)
    assert got == own and end["short"] == 0
    assert _files(ws) == room == [], "the store keeps none of it"
    with zipfile.ZipFile(io.BytesIO(got)) as z:
        assert z.testzip() is None and "moybyte/files/Documents/a.txt" in z.namelist()
    assert host.backup.job is None and not host.backup.busy() and backup_out.held() is None


def test_what_belongs_to_the_console_alone_is_not_in_it(ws, host):
    got, _doc = _take(host, _look(host))
    with zipfile.ZipFile(io.BytesIO(got)) as z:
        names = z.namelist()
        assert not any(SECRET.encode() in z.read(n) for n in names)
    assert {n.split("/")[1] for n in names} <= {"backup.json", "store.ver", "carts", "files", "apps",
                                                "installed.json"}
    with zipfile.ZipFile(io.BytesIO(_console_makes(ws))) as z:
        assert z.namelist() == names


def test_the_games_alone(ws, host):
    got, _doc = _take(host, _look(host), files=False)
    with zipfile.ZipFile(io.BytesIO(got)) as z:
        assert "moybyte/carts/me.game.moy/main.py" in z.namelist()
        assert not any("/files/" in n for n in z.namelist())


def test_what_would_not_read_is_named(ws, host):
    shut = Path(ws.carts_root).parent / "files" / "Documents" / "a.txt"
    shut.chmod(0)
    try:
        if os.access(shut, os.R_OK):
            pytest.skip("this user reads everything")
        _got, doc = _take(host, _look(host))
    finally:
        shut.chmod(0o644)
    assert doc["short"] == 1 and doc["lacks"] == ["files/Documents/a.txt"]


def test_a_piece_lost_on_the_way_is_asked_for_again(ws, host):
    doc = _look(host)
    job = doc["job"]
    _call(host, "POST", "/backup", {"action": "write", "job": job, "files": True})
    for _ in range(50):
        _call(host, "GET", "/backup?job=%d" % job)
    one = _call(host, "GET", "/backup?job=%d&at=0" % job)[1]
    assert len(one) == doc["piece"] and _call(host, "GET", "/backup?job=%d&at=0" % job)[1] == one
    for _ in range(50):
        _code, two = _call(host, "GET", "/backup?job=%d&at=%d" % (job, len(one)))
        if two:
            break
    assert two and _call(host, "GET", "/backup?job=%d&at=0" % job)[0] == 409, "what arrived is gone"
    assert _call(host, "GET", "/backup?job=%d&at=0" % (job + 1))[0] == 409


def test_the_board_holds_no_more_than_a_piece_and_what_follows_it(ws, host):
    doc = _look(host)
    _call(host, "POST", "/backup", {"action": "write", "job": doc["job"], "files": True})
    for _ in range(500):
        host.backup.step()
    assert host.backup.job.out.n < 2 * doc["piece"] + 1024 and not host.backup.step()


def test_a_file_that_changes_meanwhile_ends_it(ws, host, monkeypatch):
    big = Path(ws.carts_root).parent / "files" / "Roms" / "big.bin"
    monkeypatch.setattr(page_backup, "SLICE_MS", 0)
    doc = _look(host)
    job, at = doc["job"], 0
    _call(host, "POST", "/backup", {"action": "write", "job": job, "files": True})
    for _ in range(4000):
        if host.backup.job is None:
            break
        f = host.backup.job._in
        if f is not None and f.name.endswith("big.bin"):
            big.write_bytes(os.urandom(big.stat().st_size))
        code, b = _call(host, "GET", "/backup?job=%d&at=%d" % (job, at))
        at += len(b) if code == 200 else 0
    doc = _call(host, "GET", "/backup")[1]
    assert (doc["state"], doc["error"]) == ("error", "changed") and backup_out.held() is None


def test_the_route_is_sealed(host):
    for method, path, body in (("GET", "/backup", None), ("GET", "/backup?job=1&at=0", None),
                               ("POST", "/backup", b'{"action": "look"}'), ("POST", "/backup?job=1&at=0", b"PK")):
        assert int(host.handle_http(method, path, body).split(b" ")[1]) == 401
    assert host.backup.state == "idle"
    assert _call(host, "POST", "/backup", b"not json")[0] == 400
    assert _call(host, "POST", "/backup", {"action": "wipe"})[0] == 409


# -- who has it, and for how long ----------------------------------------------------------

def test_a_second_page_waits_until_the_first_is_quiet(host, clock):
    job = _look(host)["job"]
    code, doc = _call(host, "POST", "/backup", {"action": "look"})
    assert (code, doc["why"]) == (409, "page")
    clock.ms += page_backup.QUIET_MS - 10
    _call(host, "GET", "/backup?job=%d" % job)
    clock.ms += 20
    assert _call(host, "POST", "/backup", {"action": "look"})[0] == 409, "it was heard"
    clock.ms += page_backup.QUIET_MS + 1
    assert _look(host)["job"] == job + 1
    assert _call(host, "POST", "/backup", {"action": "write", "job": job})[1]["why"] == "gone"


def test_a_page_that_is_gone_holds_nothing(host, clock):
    _look(host)
    clock.ms += page_backup.GONE_MS + 1
    host.backup.step()
    assert host.backup.job is None and not host.backup.busy() and backup_out.held() is None


def test_a_person_at_the_console_comes_first(ws, host):
    doc = _look(host)
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    assert _call(host, "GET", "/backup")[1]["state"] == "ready", "the list alone ends nothing"
    _press(ws, "now")
    assert _call(host, "GET", "/backup")[1]["error"] == "console"
    assert _call(host, "POST", "/backup", {"action": "write", "job": doc["job"]})[0] == 409
    assert _call(host, "POST", "/backup", {"action": "look"})[1]["why"] == "console"
    _until(ws, "ask")
    _press(ws, "back")
    assert _look(host)["state"] == "ready"


def test_it_ends_when_the_console_stops_serving(ws, host):
    raw = _console_makes(ws)
    _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": len(raw) + 1})
    _call(host, "POST", "/backup?job=1&at=0", raw[:1000])
    assert [n for n in _files(ws) if n.endswith(".part")]
    host._stopped()
    assert _files(ws) == [] and not host.backup.busy()


# -- the way back ---------------------------------------------------------------------------

def test_one_that_comes_back_is_asked_about_on_the_console_and_nowhere_else(ws, host):
    raw, _doc = _take(host, _look(host))
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("x = 2")
    ws.carts.rescan()
    doc = _send(host, raw)
    assert doc["state"] == "asked" or _call(host, "GET", "/backup")[1]["state"] == "asked"
    assert _files(ws) == ["moybyte-2026-12-28-1207.zip"]
    sl = ws.settings_layer
    assert ws.screen == "settings" and sl.page == "backups"
    _until(ws, "found")
    assert _s(ws, "l0").startswith("Replaces 1 game, leaves ") and _s(ws, "title").startswith("28 December")
    assert host.backup.state == "asked" and not _s(ws, "l3").startswith("This console did not make")
    # Nothing a browser can say goes on with it.
    for body in ({"action": "yes"}, {"action": "write", "job": doc["job"], "files": True},
                 {"action": "restore", "size": len(raw), "name": "x.zip"}, {"action": "stop", "job": doc["job"]}):
        assert _call(host, "POST", "/backup", body)[0] == 409
    for _ in range(30):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert _s(ws, "view") == "found" and _main(ws, "me.game.moy") == "x = 2"
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and _main(ws, "me.game.moy") == "x = 1"


@pytest.mark.parametrize("when", ["asked", "restoring"])
def test_the_network_gone_after_it_came_is_nothing_to_the_restore(ws, host, monkeypatch, when):
    """The archive is on the console by then, and so is the question."""
    import backups_ui
    raw, _doc = _take(host, _look(host))
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("x = 2")
    ws.carts.rescan()
    _send(host, raw)
    _until(ws, "found")
    if when == "asked":
        host._stopped()
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _press(ws, "all_of_it")
    for _ in range(5):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert _s(ws, "view") == "busy"
    if when == "restoring":
        host._stopped()
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and _main(ws, "me.game.moy") == "x = 1"


def test_one_a_browser_changed_is_a_file_from_anybody(ws, host):
    raw = bytearray(_take(host, _look(host))[0])
    with zipfile.ZipFile(io.BytesIO(bytes(raw))) as z:
        text = z.read("moybyte/files/Documents/a.txt")
        crc = z.getinfo("moybyte/files/Documents/a.txt").CRC
    import binascii
    raw = bytes(raw).replace(text, b"evil").replace(crc.to_bytes(4, "little"),
                                                    binascii.crc32(b"evil").to_bytes(4, "little"))
    _send(host, raw)
    _until(ws, "found")
    assert _s(ws, "l3").startswith("This console did not make this backup") or _s(ws, "l2")
    assert not _page(ws).job.ours


@pytest.mark.parametrize("piece", [1000, 32768])
def test_the_last_piece_twice_is_no_news_and_any_other_place_is_refused(ws, host, piece):
    raw = _console_makes(ws)
    code, doc = _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": len(raw)})
    url = "/backup?job=%d&at=" % doc["job"]
    assert _call(host, "POST", url + "0", raw[:piece])[1]["at"] == piece
    assert _call(host, "POST", url + "0", raw[:piece])[1]["at"] == piece
    assert _call(host, "POST", url + str(piece + 1), raw[piece:piece + 9])[0] == 409
    assert _call(host, "POST", url + str(piece), raw[piece:] + b"more")[0] == 409
    assert _call(host, "POST", url + str(piece), b"")[0] == 409
    for at in range(piece, len(raw), piece):
        last = (url + str(at), raw[at:at + piece])
        assert _call(host, "POST", *last)[0] == 200
    assert _call(host, "POST", *last)[0] == 200, "its answer was lost"
    name, = _files(ws)
    assert (Path(moy_backup.backups_dir(ws.carts_root)) / name).read_bytes() == raw


@pytest.mark.parametrize("kb_s, last", [(40, 4096), (2000, 32768)])
def test_a_slow_store_asks_for_less_of_the_archive_at_a_time(ws, host, monkeypatch, kb_s, last):
    """A piece is written between two frames of the console: 32 KB into an
    internal flash held one for half a second."""
    import console_webhost
    clock, put = [0], backup_job.Incoming.put

    def slow(self, at, b):
        clock[0] += len(b) * 1000 // (kb_s * 1024)
        return put(self, at, b)
    monkeypatch.setattr(backup_job.Incoming, "put", slow)
    monkeypatch.setattr(console_webhost, "_ticks_ms", lambda: clock[0])
    (Path(ws.carts_root) / "me.game.moy" / "big.bin").write_bytes(bytes(range(256)) * 800)
    raw = _console_makes(ws)
    code, doc = _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": len(raw)})
    at, asked = 0, []
    while at < len(raw):
        n = doc["piece"]
        asked.append(n)
        code, doc = _call(host, "POST", "/backup?job=%d&at=%d" % (doc["job"], at), raw[at:at + n])
        assert code == 200, doc
        at += n
    assert asked[0] == 8192 and asked[-1] == last and (last > 8192 or max(asked) == 8192), asked
    name, = _files(ws)
    assert (Path(moy_backup.backups_dir(ws.carts_root)) / name).read_bytes() == raw


def test_an_archive_there_is_never_written_over(ws, host):
    folder = Path(moy_backup.backups_dir(ws.carts_root))
    folder.mkdir(parents=True, exist_ok=True)
    raw = _console_makes(ws)
    for n in ("moybyte-2026-12-28-1207.zip", "moybyte-computer.zip"):
        (folder / n).write_text("here first")
    _send(host, raw)
    _until(ws, "found")
    _press(ws, "back")
    _send(host, raw, "../../system/keys.zip")
    _until(ws, "found")
    assert _s(ws, "title").startswith("From a computer")
    assert _files(ws) == ["moybyte-2026-12-28-1207-2.zip", "moybyte-2026-12-28-1207.zip",
                          "moybyte-computer-2.zip", "moybyte-computer.zip"]
    assert (folder / "moybyte-2026-12-28-1207.zip").read_text() == "here first"
    assert (folder / "moybyte-computer.zip").read_text() == "here first"


@pytest.mark.parametrize("name, kept", [
    ("moybyte-2026-12-28-1207 (3).zip", "moybyte-2026-12-28-1207"), ("moybyte-2026-12-28-1207(1).zip", "moybyte-2026-12-28-1207"),
    ("before-restore-2026-12-28-1207.zip", "before-restore-2026-12-28-1207"),
    ("moybyte-2026-12-28-1207-partial.zip", "moybyte-2026-12-28-1207-partial"),
    ("holiday.zip", "moybyte-computer"), ("moybyte-/../x.zip", "moybyte-computer"), ("", "moybyte-computer"),
    ("moybyte-%s.zip" % ("a" * 60), "moybyte-computer")])
def test_the_name_it_comes_with(ws, name, kept):
    one = backup_job.Incoming(ws.carts_root, name, 10)
    assert one._free() == kept + ".zip"
    one.drop()
    assert _files(ws) == []


def test_a_partial_one_that_came_back_is_not_called_whole(ws, host):
    _send(host, _console_makes(ws), "moybyte-2026-12-28-1207-partial.zip")
    _until(ws, "found")
    _press(ws, "back")
    assert [(r.short, r.bad) for r in _s(ws, "kept")] == [("Not whole", True)]


@pytest.mark.parametrize("how", ["stop", "gone", "other", "console", "cut"])
def test_an_upload_cut_off_leaves_nothing(ws, host, clock, how):
    folder = Path(moy_backup.backups_dir(ws.carts_root))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "moybyte-1.zip").write_text("mine")
    raw = _console_makes(ws)
    _c, doc = _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": len(raw)})
    _call(host, "POST", "/backup?job=%d&at=0" % doc["job"], raw[:5000])
    assert len(_files(ws)) == 2
    assert [r[0] for r in backup_job.backups(ws.carts_root)] == ["moybyte-1.zip"]
    assert len(_files(ws)) == 2, "the console's list leaves one that is coming alone"
    if how == "stop":
        _call(host, "POST", "/backup", {"action": "stop", "job": doc["job"]})
    elif how == "gone":
        clock.ms += page_backup.GONE_MS + 1
        host.backup.step()
    elif how == "other":
        clock.ms += page_backup.QUIET_MS + 1
        _look(host)
    elif how == "console":
        ws.open_settings()
        ws.settings_layer.open_page("backups")
        _press(ws, "now")
        assert _call(host, "GET", "/backup")[1]["error"] == "console"
    else:
        host.backup._in._f.close()
        backup_out.WRITING[:] = []                  # the power went; the next start serves
        console_webhost.ConsoleBackup(ws, ws.carts_root).start()
    assert _files(ws) == ["moybyte-1.zip"] and (folder / "moybyte-1.zip").read_text() == "mine"


def test_what_does_not_fit_is_said_before_a_byte_is_sent(ws, host, monkeypatch):
    from runtime import shell_servers
    free = 5 << 20
    monkeypatch.setattr(shell_servers.InstallServer, "free", lambda self, g: (free, 4096, 0))
    import shell_servers as bare
    monkeypatch.setattr(bare.InstallServer, "free", lambda self, g: (free, 4096, 0))
    room = free - backup_out.RESERVE
    code, doc = _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": room + 1})
    assert (code, doc["why"], doc["size"], doc["free"]) == (409, "room", room + 1, room)
    assert _files(ws) == [] and not host.backup.busy()
    assert _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": room})[0] == 200
    for size in (0, -1, "9", None, 5 << 30):
        assert _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": size})[1]["why"] == "size"


def test_a_file_that_is_no_backup_ends_at_its_first_piece(ws, host):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("holiday.jpg", b"x" * 5000)
    raw = b.getvalue()
    _c, doc = _call(host, "POST", "/backup", {"action": "restore", "name": "a.zip", "size": len(raw)})
    code, doc = _call(host, "POST", "/backup?job=%d&at=0" % doc["job"], raw[:1000])
    assert (code, doc["error"]) == (409, "strange") and _files(ws) == []


def test_a_console_that_cannot_ask_takes_none(ws, host, monkeypatch):
    raw = _console_makes(ws)
    ask = {"action": "restore", "name": "a.zip", "size": len(raw)}
    ws.open(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    code, doc = _call(host, "POST", "/backup", ask)
    assert (code, doc["why"], doc["name"]) == (409, "open", "Star Catcher")
    ws.spine.exit_to_caller()
    ws.toggles.set_kids_desk(True)
    assert _call(host, "POST", "/backup", ask)[1]["why"] == "kids"
    ws.toggles.set_kids_desk(False)
    monkeypatch.setattr(ws.prefs, "safe", True, raising=False)
    assert _call(host, "POST", "/backup", ask)[1]["why"] == "safe"
    monkeypatch.setattr(ws.prefs, "safe", False, raising=False)
    # A game opened while it comes is not taken off the screen: the archive waits in Backups.
    _c, doc = _call(host, "POST", "/backup", ask)
    ws.open(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    for at in range(0, len(raw), doc["piece"]):
        _call(host, "POST", "/backup?job=%d&at=%d" % (doc["job"], at), raw[at:at + doc["piece"]])
    doc = _call(host, "GET", "/backup")[1]
    assert (doc["state"], doc["error"]) == ("error", "later")
    assert ws.screen != "settings" and _files(ws) == ["moybyte-computer.zip"]


def test_a_question_on_the_screen_is_answered_first(ws, host):
    raw = _console_makes(ws)
    ws.confirm.ask_close("Remove it?", "", lambda: None, verb="remove")
    _send(host, raw)
    assert host.backup.state == "asking" and ws.screen != "settings"
    ws.confirm.close() if hasattr(ws.confirm, "close") else ws.confirm.cancel()
    for _ in range(3):
        ws.frame(1 / 30)
        host.backup.step()
    assert host.backup.state == "asked" and ws.settings_layer.page == "backups"


def test_a_board_with_no_screen_backs_up_and_takes_none_back(ws):
    b = page_backup.PageBackup(ws.carts_root)
    assert json.loads(b.answer())["restore"] is False
    assert b.request({"action": "restore", "name": "a.zip", "size": 9})[:2] == (False, "gone")
    b.request({"action": "look"})
    assert b.put(b.id, 0, b"PK") is False
    while b.state == "looking":
        b.step()
    b.request({"action": "write", "job": b.id, "files": True})
    got = b""
    while b.state != "done" or b._out.n:
        b.step()
        got += b.piece(b.id, len(got))
        b.piece(b.id, len(got))
    assert got == _console_makes(ws) and backup_out._made and len(backup_out._made) == 1, "only the console's own is noted"


VM = r'''
import sys, json
sys.path.insert(0, @RUNTIME@)
sys.path.insert(1, @DEVICE@)
import page_backup, moy_backup
root = @BASE@ + "/carts"
moy_backup.archive(root, @BASE@ + "/whole.zip")
b = page_backup.PageBackup(root, piece=512)
q = lambda t, k: dict(p.split("=") for p in t.split("?")[1].split("&")).get(k) if "?" in t else None
print(b.reply("POST", "/backup", b'{"action": "look"}', q)[0])
while b.state == "looking": b.step()
print(json.loads(b.answer())["games"])
b.reply("POST", "/backup", json.dumps({"action": "write", "job": 1, "files": True}).encode(), q)
with open(@BASE@ + "/got.zip", "wb") as f:
    at = 0
    while True:
        b.step()
        code, p, ct = b.reply("GET", "/backup?job=1&at=%d" % at, None, q)
        assert code == 200 and len(p) <= 512, p
        f.write(p)
        at += len(p)
        if not p and b.state == "done": break
print(open(@BASE@ + "/got.zip", "rb").read() == open(@BASE@ + "/whole.zip", "rb").read())
'''


def test_it_runs_on_the_boards_vm(ws):
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_store", why="a page's backup on the VM a board runs")
    script = (VM.replace("@RUNTIME@", repr(runtime_tree()))
              .replace("@DEVICE@", repr(str(Path(page_backup.__file__).parent)))
              .replace("@BASE@", repr(str(Path(ws.carts_root).parent))))
    out = subprocess.run([exe, "-c", script], capture_output=True, text=True, timeout=120)
    assert out.stdout.splitlines() == ["200", "1", "True"], out.stdout + out.stderr


LETTERS = r'''
import sys
sys.path.insert(0, @RUNTIME@)
import micropython, moy_backup
names = ["files/%c%c.txt" % (c, c + 1) for c in range(33, 126)] + \
        ["carts/a%c.moy/main.py" % c for c in range(33, 127)] + ["files/a~%c.b" % c for c in range(33, 127)]
moy_backup._held("files/a.txt")
micropython.qstr_info()
print(sum(moy_backup._held(n) for n in names))
micropython.qstr_info()
'''


def test_a_file_s_name_leaves_no_letter_in_the_vm():
    """A name a VM interns is kept for good, on the C3 in its one heap."""
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_store", why="what a name's check leaves in the VM a board runs")
    out = subprocess.run([exe, "-c", LETTERS.replace("@RUNTIME@", repr(runtime_tree()))],
                         capture_output=True, text=True, timeout=60)
    before, held, after = out.stdout.splitlines()
    assert int(held) > 200 and before == after, out.stdout + out.stderr
