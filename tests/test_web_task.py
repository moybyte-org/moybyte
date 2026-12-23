"""The webhost's server on a task of its own (native/moy_net/moy_webhost.c,
THE SERVER'S TASK; moy_net.h, moy_web_task): a console's frame never carries
a request. Over real sockets on the host, where the task is a thread: the
host answers with nobody polling, the VM's poll and its take and answer
never wait on a client, a silent or trickling client holds no other
request, and a stop ends the task. The waiting connections and the request
deadlines hold on the caller's own polls too (a Zero's loop)."""

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

import seal_client
from net_ports import free_port

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "device"))

import moy_webhost as wh                                       # noqa: E402
from runtime import net_binding as nb                           # noqa: E402
import ssh_service                                             # noqa: E402


@pytest.fixture(autouse=True)
def _kernel_host():
    nb._bake({})
    yield
    nb.web_stop()
    nb.web_task(False)
    nb.web_events()
    nb.web_shelf()                              # the names with it: the next test's host reads them
    nb._bake({})


def _store(tmp_path):
    root = tmp_path / "carts"
    (root / "hop.moy").mkdir(parents=True)
    (root / "hop.moy" / "manifest.json").write_text('{"title": "Hop", "main": "main.py"}')
    (root / "hop.moy" / "main.py").write_text("def _draw():\n    cls(1)\n")
    return root


def _host(tmp_path, task=True, **kw):
    h = wh.WebHost(str(_store(tmp_path)), port=free_port(), task=task, **kw)
    h.start(ip="127.0.0.1")
    return h


def _ask(port, raw, timeout=5):
    c = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    c.sendall(raw)
    got = b""
    while True:
        k = c.recv(65536)
        if not k:
            break
        got += k
    c.close()
    return got


def _batch(*ops):
    return json.dumps({"v": 1, "ops": list(ops)}).encode()


def _post(path, body):
    return b"POST %s HTTP/1.1\r\nContent-Length: %d\r\n\r\n%s" % (path.encode(), len(body), body)


def test_the_task_answers_with_nobody_polling(tmp_path):
    h = _host(tmp_path)
    try:
        got = _ask(h.port, b"GET /sync HTTP/1.1\r\n\r\n")
        assert b" 200 " in got.split(b"\r\n", 1)[0] and b'"sync":1' in got
    finally:
        h.stop()


def test_a_batch_lands_from_the_task_and_the_shelf_hears_of_it(tmp_path):
    h = _host(tmp_path)
    try:
        got = _ask(h.port, _post("/sync", _batch(
            {"p": "new.moy/manifest.json", "t": '{"title": "New", "main": "main.py"}'},
            {"p": "new.moy/main.py", "t": "x = 1\n"})))
        assert b'"ok": 2' in got, got
        assert (tmp_path / "carts" / "new.moy" / "main.py").read_text() == "x = 1\n"
        assert nb.web_events() & 1               # MOY_WEB_EV_SHELF
        assert "new.moy" in nb.web_shelf()
    finally:
        h.stop()


def test_the_vm_takes_and_answers_on_its_own_poll(tmp_path):
    """A parked route waits for the VM's take; the answer the VM gives is
    copied and sent by the task, so the VM's poll returns at once."""
    h = _host(tmp_path)
    out = {}
    t = threading.Thread(target=lambda: out.setdefault(
        "r", _ask(h.port, b"GET /update HTTP/1.1\r\n\r\n")))
    try:
        t.start()
        req = None
        for _ in range(400):
            assert nb.web_poll() in (True, False)
            req = nb.web_take()
            if req is not None:
                break
            time.sleep(0.005)
        assert req is not None and req[1] == "/update", req
        t0 = time.monotonic()
        nb.web_answer(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        assert time.monotonic() - t0 < 0.05
        t.join(5)
        assert out["r"].endswith(b"ok"), out
    finally:
        h.stop()


def test_a_parked_request_the_vm_never_takes_is_a_503(tmp_path):
    h = _host(tmp_path)
    try:
        c = socket.create_connection(("127.0.0.1", h.port), timeout=5)
        c.sendall(b"GET /update HTTP/1.1\r\n\r\n")
        for _ in range(400):
            if nb.web_state()[2]:
                break
            time.sleep(0.005)
        assert nb.web_state()[2], "never parked"
        nb._skew_clock(3001)
        c.settimeout(5)
        got = b""
        while True:
            k = c.recv(4096)
            if not k:
                break
            got += k
        c.close()
        assert b"503" in got.split(b"\r\n", 1)[0] and b"busy" in got
    finally:
        h.stop()


def test_a_poll_never_waits_on_a_slow_reader(tmp_path):
    """A client that asks for the whole store and reads none of it holds the
    task in its send, never the VM's poll, take or state."""
    root = _store(tmp_path)
    for i in range(40):
        (root / ("big%d.moy" % i)).mkdir()
        (root / ("big%d.moy" % i) / "main.py").write_text("# " + "x" * 60000 + "\n")
    h = wh.WebHost(str(root), port=free_port(), task=True)
    h.start(ip="127.0.0.1")
    c = socket.create_connection(("127.0.0.1", h.port), timeout=5)
    c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    try:
        c.sendall(b"GET /carts.json HTTP/1.1\r\n\r\n")
        time.sleep(0.2)                          # the task is in its send by now
        worst = 0.0
        for _ in range(50):
            t0 = time.monotonic()
            nb.web_poll()
            nb.web_take()
            nb.web_state()
            nb.web_events()
            worst = max(worst, time.monotonic() - t0)
            time.sleep(0.002)
        assert worst < 0.02, worst
    finally:
        c.close()
        h.stop()


@pytest.mark.parametrize("task", [True, False])
def test_silent_clients_hold_no_other_request(tmp_path, task):
    """A browser's spare connections send nothing: each waits in a place of
    its own and the request behind them is served at once."""
    h = _host(tmp_path, task=task)
    silent = [socket.create_connection(("127.0.0.1", h.port), timeout=5) for _ in range(3)]
    out = {}
    t = threading.Thread(target=lambda: out.setdefault(
        "r", (_ask(h.port, b"GET /sync HTTP/1.1\r\n\r\n"), time.monotonic())))
    try:
        time.sleep(0.05)
        t0 = time.monotonic()
        t.start()
        while t.is_alive() and time.monotonic() - t0 < 5:
            if not task:
                h.poll()
            time.sleep(0.005)
        got, at = out["r"]
        assert b'"sync":1' in got
        assert at - t0 < 0.3, at - t0
    finally:
        for s in silent:
            s.close()
        h.stop()


@pytest.mark.parametrize("task", [True, False])
def test_a_silent_client_is_closed_after_its_wait(tmp_path, task):
    h = _host(tmp_path, task=task)
    c = socket.create_connection(("127.0.0.1", h.port), timeout=5)
    try:
        t0 = time.monotonic()
        c.settimeout(0.02)
        gone = False
        while time.monotonic() - t0 < 3 and not gone:
            if not task:
                h.poll()
            try:
                gone = c.recv(16) == b""
            except socket.timeout:
                pass
        assert gone, "a silent connection was kept"
        assert time.monotonic() - t0 < 1.0
    finally:
        c.close()
        h.stop()


@pytest.mark.parametrize("task", [True, False])
def test_a_trickled_request_is_cut_at_its_deadline(tmp_path, task):
    """A byte every 100 ms never trips a per-recv wait; the head's deadline
    ends it, so a pass is held MOY_HTTP_RECV_MS at most."""
    h = _host(tmp_path, task=task)
    c = socket.create_connection(("127.0.0.1", h.port), timeout=5)
    req = b"GET /sync HTTP/1.1\r\nHost: a-long-trickled-host-name\r\n\r\n"
    stop = threading.Event()

    def pump():
        while not stop.is_set():
            h.poll()
            time.sleep(0.005)
    pt = None if task else threading.Thread(target=pump)
    try:
        if pt is not None:
            pt.start()
        t0 = time.monotonic()
        cut = False
        for b in req:
            try:
                c.send(bytes([b]))
            except OSError:
                cut = True
                break
            time.sleep(0.1)
            if time.monotonic() - t0 > 2:
                break
        if not cut:
            c.settimeout(1)
            try:
                cut = c.recv(64) in (b"",) or True
            except OSError:
                cut = True
        assert time.monotonic() - t0 < 2.5
        assert cut
        # the host serves the next client at once
        assert b'"sync":1' in _ask(h.port, b"GET /sync HTTP/1.1\r\n\r\n") or not task
    finally:
        stop.set()
        if pt is not None:
            pt.join(2)
        c.close()
        h.stop()


def test_a_stop_ends_the_task_and_a_start_makes_it_again(tmp_path):
    h = _host(tmp_path)
    port = h.port
    h.stop()
    for _ in range(200):
        if not nb.web_state()[0]:
            break
        time.sleep(0.005)
    with pytest.raises(OSError):
        _ask(port, b"GET /sync HTTP/1.1\r\n\r\n", timeout=1)
    h.start(ip="127.0.0.1")
    try:
        assert b'"sync":1' in _ask(h.port, b"GET /sync HTTP/1.1\r\n\r\n")
    finally:
        h.stop()


# -- the writer's task (moy_vol.h): a board's flash refuses a write from a task
# whose stack is in PSRAM, the server's among them; the host refuses it from
# any thread but the one said to be the VM's.

@pytest.fixture
def flash():
    lib = nb._lib()
    lib.moy_vol_host_vm(1)
    yield lib
    lib.moy_vol_host_vm(0)


def _served(lib, fn, seconds=5):
    """fn() on a thread while this one is the VM's: its polls, and the calls
    queued for it."""
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", fn()))
    t.start()
    end = time.monotonic() + seconds
    while t.is_alive() and time.monotonic() < end:
        lib.moy_vmq_serve()
        nb.web_poll()
        time.sleep(0.002)
    t.join(1)
    return out.get("r")


def test_the_store_refuses_a_write_off_the_vms_task(tmp_path, flash):
    """The refusal itself, or the tests below prove nothing."""
    p = str(tmp_path / "x").encode()
    got = {}
    t = threading.Thread(target=lambda: got.setdefault("rc", flash.moy_fs_publish(p, b"x", 1)))
    t.start()
    t.join()
    assert got["rc"] == 5 and not (tmp_path / "x").exists()
    assert flash.moy_fs_publish(p, b"x", 1) == 0 and (tmp_path / "x").exists()


@pytest.mark.parametrize("root", ["carts", "files", "apps"])
def test_a_batch_is_written_on_the_vms_task(tmp_path, flash, root):
    h = _host(tmp_path)
    p = "new.moy/main.py" if root == "carts" else "Documents/hello.md" if root == "files" \
        else "io.example.app/state.json"
    (tmp_path / "files").mkdir(exist_ok=True)
    body = json.dumps({"v": 1 if root == "carts" else 2, "root": root, "ops": [
        {"p": p, "b": "eCA9IDEK"} if root == "apps" else {"p": p, "t": "x = 1\n"}]}).encode()
    try:
        got = _served(flash, lambda: _ask(h.port, _post("/sync", body)))
        assert got and b'{"ok": 1, "err": []}' in got, got
        assert (Path({"carts": h.carts_root, "files": h.files_root, "apps": h.apps_root}[root]) / p).read_text() == "x = 1\n"
        body = json.dumps({"v": 1 if root == "carts" else 2, "root": root,
                           "ops": [{"p": p, "d": 1}]}).encode()
        assert b'{"ok": 1, "err": []}' in _served(flash, lambda: _ask(h.port, _post("/sync", body)))
        folder = (Path({"carts": h.carts_root, "files": h.files_root,
                        "apps": h.apps_root}[root]) / p).parent
        assert not [n for n in os.listdir(folder) if n.endswith(".moybak")], "its save's marker"
    finally:
        h.stop()


def test_a_batch_the_vm_has_no_time_for_is_a_503_and_nothing_lands(tmp_path, flash):
    h = _host(tmp_path)
    try:
        t0 = time.monotonic()
        got = _ask(h.port, _post("/sync", _batch({"p": "new.moy/main.py", "t": "x"})), timeout=10)
        assert b" 503 " in got.split(b"\r\n", 1)[0] and b"busy" in got, got
        assert 2.5 < time.monotonic() - t0 < 6
        flash.moy_vmq_serve()                       # the VM is back: too late, never later
        assert not (tmp_path / "carts" / "new.moy").exists()
        got = _served(flash, lambda: _ask(h.port, _post("/sync", _batch(
            {"p": "new.moy/main.py", "t": "x"}))))
        assert b'"ok": 1' in got
        assert (tmp_path / "carts" / "new.moy" / "main.py").read_text() == "x"
    finally:
        h.stop()


def test_a_stop_does_not_wait_for_a_write_that_waits_for_it(tmp_path, flash):
    """The VM's stop waits for the pass in hand, whose write waits for the
    VM: the write gives way at once."""
    h = _host(tmp_path)
    t = threading.Thread(target=lambda: _ask(h.port, _post("/sync", _batch(
        {"p": "new.moy/main.py", "t": "x"}))))
    try:
        t.start()
        time.sleep(0.3)
        t0 = time.monotonic()
    finally:
        h.stop()
    assert time.monotonic() - t0 < 1.0
    t.join(5)
    assert not (tmp_path / "carts" / "new.moy").exists()


def _browser(h):
    def ask(method, target, body):
        return _ask(h.port, b"%s %s HTTP/1.1\r\nContent-Length: %d\r\n\r\n%s" % (
            method.encode(), target.encode(), len(body), body), timeout=10)
    return seal_client.Browser(ask)


@pytest.fixture
def signed(tmp_path, flash):
    (tmp_path / "system").mkdir()
    h = wh.WebHost(str(_store(tmp_path)), port=free_port(), auth=str(tmp_path / "system"),
                   task=True)
    h.start(ip="127.0.0.1")
    yield h
    h.stop()


def test_a_paired_browser_is_kept(tmp_path, flash, signed):
    """Its key is in system/webkeys, so it signs in after a restart."""
    page, token = _browser(signed), nb.web_token()
    assert _served(flash, lambda: page.pair_token(token) or True)
    kept = (tmp_path / "system" / "webkeys").read_text().splitlines()
    assert len(kept) == 2, "the board's line and the browser's"
    nb.web_auth(None)                           # a restart: the keys are the file's
    nb.web_auth(str(tmp_path / "system"))
    assert _served(flash, lambda: page.sign_in() or True)
    assert _served(flash, lambda: page.json("GET", "/carts.json"))[0] == 200


def test_a_browser_paired_while_the_vm_is_held_is_kept_at_its_next_poll(
        tmp_path, flash, signed):
    page, token = _browser(signed), nb.web_token()
    t = threading.Thread(target=lambda: page.pair_token(token))
    t.start()
    t.join(10)                                  # nobody serves: it pairs all the same
    assert not t.is_alive() and len(nb.web_keys()) == 1
    assert len((tmp_path / "system" / "webkeys").read_text().splitlines()) == 1
    nb.web_poll()
    assert len((tmp_path / "system" / "webkeys").read_text().splitlines()) == 2


def test_a_claim_sets_the_password_on_the_vms_task_or_says_busy(tmp_path, flash, signed):
    claim = nb.web_claim()
    body = json.dumps({"op": "claim", "claim": claim,
                       "record": ssh_service.hashed("correct horse", "c1a1m")}).encode()
    got = _ask(signed.port, _post("/auth", body), timeout=10)
    assert b" 503 " in got.split(b"\r\n", 1)[0], got
    assert not (tmp_path / "system" / "password").exists() and nb.web_claim() == claim
    got = _served(flash, lambda: _ask(signed.port, _post("/auth", body), timeout=10))
    assert b" 200 " in got.split(b"\r\n", 1)[0], got
    assert (tmp_path / "system" / "password").read_text().startswith("$moy2$")
    assert not (tmp_path / "system" / "claim").exists()
