"""A WebSocket held open on the board's own task (native/moy_net/moy_sock.h),
against a server on this computer (tests/ws_server.py): what the host's pass,
which has no task and no radio, cannot show."""

import json
import time

import pytest

import glass
import on_glass
import push_cart
from glass import needs
from push_cart_wifi import _lan_ip
from ws_server import WsServer

TITLE, FOLDER, APP = "Socket Glass", "socketglass.moy", "t.socketglass"
MAIN = """
function _init()
  moybyte.secret_set("ha", "%(http)s", "Authorization: Bearer glass token")
  S, WHY = moybyte.socket.open("%(url)s/api/websocket", "", 70000, "ha", "home-assistant")
  S:on(function()
    local m = S:read()
    while m do
      if m == "forget" then moybyte.secret_set("ha", "", "") end
      if m == "crash" then error("on purpose") end
      S:send(#m .. m:sub(1, 6))
      m = S:read()
    end
  end)
end
function _update() end
function _draw() cls(1) end
"""
HELD = ("(__import__('moy_http').sock_count(0), "
        "[h for h in __import__('moy_lease').Wifi().holders() if h.startswith('socket')])")
SRAM = "(__import__('gc').collect(), __import__('dev_channel').sram_here()['free'])[1]"
SIGN_IN = '{"type":"auth","access_token":"glass token"}'
# the kernel's small-block pool (native/moy_kernel/moy_kernel.h): (its most
# bytes in use, blocks it had no room for), zeros on a board that keeps none
POOL = "(__import__('moy_kernel').kpool() or (0, 0))[:2]"
POOL_KEEPS = 24 * 1024  # the app's own lasting blocks, less than the 64 KB of messages that wait
OPEN_SRAM = 4096        # a socket's task's control block, its connection and its wake


@needs("console", "http")
def test_a_lua_app_holds_a_socket_open_and_leaves_nothing(board, tmp_path):
    """The console signs in, 200 messages come back in order, the server hears
    1000 when the app is left and when it stops on an error, the internal
    memory is what it was, and the messages that waited for the app took
    nothing of the pool the console's lasting blocks live in."""
    heard = []

    def talk(c):
        conns.append(c)
        while True:
            m = c.recv()
            heard.append(c.closed if m is None else m[1].decode())
            if heard[-1] == SIGN_IN:
                c.text('{"type":"auth_ok"}')
            if m is None:
                return
    conns, srv = [], WsServer(talk, host=_lan_ip())

    def upto(n, s=20):
        end = time.time() + s
        while len(heard) < n and time.time() < end:
            board.drain(0.1)
        return heard[:n]

    def run():
        heard.clear()
        board.cmd("run %s" % TITLE, wait_for="REMOTE run", timeout=25)
        if not upto(1, 60):
            why = board.pyval("ws.run.player.cart_error")
            assert not why, why
            pytest.skip("no network: nothing reached this computer")
        assert heard == [SIGN_IN], heard

    d = tmp_path / FOLDER
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "title": TITLE, "id": APP, "runtime": "lua", "main": "main.lua",
        "moybyte": {"type": "app", "api": 29, "permissions": ["http"]}}))
    (d / "main.lua").write_text(MAIN % {"url": srv.url, "http": srv.url.replace("ws:", "http:")})
    push_cart.push_folder(board, str(glass.BOARD_DIR), str(d), FOLDER)
    try:
        board.pyexec("ws.carts.rescan()\nws.consent.made(%r)" % APP, strict=True)
        run()
        pool = board.pyval(POOL, strict=True)
        for i in range(200):
            conns[-1].text("%05d;" % i + "x" * 994)
        assert upto(201)[1:] == ["1000%05d;" % i for i in range(200)]
        conns[-1].text("y" * 66000)
        assert upto(202)[-1] == "66000yyyyyy"
        high, misses = board.pyval(POOL, strict=True)
        print("\nSOCKET pool: high water %d -> %d" % (pool[0], high))
        assert misses == pool[1] and high - pool[0] < POOL_KEEPS, (pool, high, misses)
        board.leave_cart()
        assert upto(203)[-1] == 1000, "the server was not told"
        run()
        conns[-1].text("crash")
        end = time.time() + 10
        while not board.pyval("ws.run.player.cart_error") and time.time() < end:
            board.drain(0.2)
        board.leave_cart()
        assert upto(2) == [SIGN_IN, 1000]
        run()
        conns[-1].text("forget")
        upto(2)
        board.leave_cart()
        assert upto(3)[-1] == 1000
        board.drain(1.0)
        assert tuple(board.pyval(HELD, strict=True)) == (0, [])
        assert board.pyval("__import__('moy_http').vault_has(%r, 'ha')" % APP) == 0
        assert srv.errors == []
        board.pyexec("ws.spine.wifi_hold('sh')", strict=True)     # a hold that dials
        on_glass.station_joined(board)      # the network the app's socket joined, kept
        board.drain(6.0)
        was = board.pyval(SRAM, strict=True)
        board.pyexec("import moybyte\nws._sock = moybyte.socket.open(%r, 'hi')" % srv.url, strict=True)
        assert upto(4)[3:] == ["hi"], "the socket did not reach this computer: %r" % heard
        held = was - board.pyval(SRAM, strict=True)
        board.pyexec("ws._sock.close()\nws._sock = None", strict=True)
        board.drain(2.0)
        left = was - board.pyval(SRAM, strict=True)
        print("\nSOCKET internal memory: %d while one is open, %d after" % (held, left))
        assert held <= OPEN_SRAM and left <= 512, (held, left)
    finally:
        board.pyexec("s = getattr(ws, '_sock', None)\nif s: s.close()\nws._sock = None")
        board.pyexec("ws.spine.wifi_release('sh')")
        board.leave_cart()
        push_cart.drop_folders(board, [FOLDER])
        board.pyexec("ws.consent.forget(%r)\nws.carts.rescan()" % APP)
        srv.stop()


@needs("console", "http")
def test_a_goodbye_keeps_the_radio_until_the_server_answers(board):
    """The network held by the socket alone: its close returns at once, and
    the connection stands until the server's answer 400 ms later, or 2.5 s
    where none comes (moy_sock.c's BYE_WAIT_MS: a goodbye the air lost goes
    again after 1.5 s); then the radio's hold is let go."""
    heard, ends = [], []

    def late(c):
        c.recv()
        heard.append(1)
        c.recv()
        t = time.monotonic()
        time.sleep(0.4)
        c.s.settimeout(0.01)
        try:
            gone = c.s.recv(1) == b""       # its end, before our answer
        except TimeoutError:
            gone = False
        c.s.settimeout(5)
        c.close(c.closed)
        ends.append((c.closed, gone, time.monotonic() - t))

    def silent(c):
        c.recv()
        heard.append(1)
        c.recv()
        t = time.monotonic()
        c.s.settimeout(5)
        ends.append((c.closed, c.s.recv(1) != b"", time.monotonic() - t))

    # A goodbye the air loses twice (two consoles playing beside it) is not
    # heard: one of three is, and the radio is let go after each.
    for talk, least, most in ((late, 0.4, 0.9), (silent, 0.9, 3.1)):
        for tries in range(1, 4):
            heard.clear(), ends.clear()
            srv = WsServer(talk, host=_lan_ip())
            board.pyexec("import moybyte\nws._sock = moybyte.socket.open(%r, 'hi')" % srv.url, strict=True)
            end = time.time() + 40
            while not heard and time.time() < end:
                board.drain(0.2)
            if not heard:
                board.pyexec("ws._sock.close()\nws._sock = None")
                pytest.skip("no network: nothing reached this computer")
            board.pyexec("import time\nws._t = time.ticks_ms()\nws._sock.close()\n"
                         "ws._t = time.ticks_diff(time.ticks_ms(), ws._t)\nws._sock = None", strict=True)
            took = board.pyval("ws._t", strict=True)
            board.drain(4.5)
            print("\nSOCKET goodbye: %s ms for the close, %r%s"
                  % (took, ends, "" if ends else " (not heard, try %d of 3)" % tries))
            assert took < 100, took
            assert tuple(board.pyval(HELD, strict=True)) == (0, [])
            srv.stop()
            if ends:
                break
        assert ends, "the server never heard the goodbye"
        assert ends[0][:2] == (1000, False) and least <= ends[0][2] < most, ends
