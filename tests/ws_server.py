"""A WebSocket server for tests (RFC 6455), over raw sockets so a test can also
break the rules. `WsServer(talk)` runs `talk(conn)` on a thread for each
connection it has upgraded; `url` is its ws:// address.

    def talk(c):
        c.text('{"type": "auth_required"}')
        kind, said = c.recv()           # (TEXT, bytes); None once it is closed
        c.close(1000)

What a test may look at: `heads`, each request's head lines; `errors`, what a
client did that no client may (an unmasked frame, ...). What it may set:
`answer`, the bytes sent in place of the upgrade; `edit(head)`, the upgrade's
own head changed."""

import base64
import hashlib
import socket
import struct
import threading

TEXT, BINARY, CLOSE, PING, PONG = 1, 2, 8, 9, 10
GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def frame(op, data=b"", fin=True, mask=None, rsv=0, size=None):
    """One frame's bytes; `size` says another length than the payload has."""
    n = len(data) if size is None else size
    head = bytes([(0x80 if fin else 0) | rsv << 4 | op])
    m = 0x80 if mask is not None else 0
    if n < 126:
        head += bytes([m | n])
    elif n < 65536:
        head += bytes([m | 126]) + struct.pack(">H", n)
    else:
        head += bytes([m | 127]) + struct.pack(">Q", n)
    if mask is not None:
        head += mask
        data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
    return head + data


class Conn:
    def __init__(self, server, s, more):
        self.server, self.s, self._buf, self.closed = server, s, more, None

    def raw(self, data):
        self.s.sendall(data)

    def frame(self, op, data=b"", **kw):
        self.raw(frame(op, data, **kw))

    def text(self, t):
        self.frame(TEXT, t.encode() if isinstance(t, str) else t)

    def pieces(self, t, size, op=TEXT):
        """One message in frames of `size` bytes."""
        t = t.encode() if isinstance(t, str) else t
        parts = [t[i:i + size] for i in range(0, len(t), size)] or [b""]
        for i, p in enumerate(parts):
            self.frame(0 if i else op, p, fin=i == len(parts) - 1)

    def _take(self, n):
        while len(self._buf) < n:
            more = self.s.recv(65536)
            if not more:
                return None
            self._buf += more
        got, self._buf = self._buf[:n], self._buf[n:]
        return got

    def one(self):
        """The client's next frame, (opcode, payload), or None at the end."""
        try:
            h = self._take(2)
            if h is None:
                return None
            n = h[1] & 0x7F
            if n > 125:
                n = int.from_bytes(self._take(2 if n == 126 else 8), "big")
            if not h[1] & 0x80:
                self.server.errors.append("an unmasked frame")
            if not h[0] & 0x80 or h[0] & 0x70:
                self.server.errors.append("a frame begun with 0x%02x" % h[0])
            mask = self._take(4) if h[1] & 0x80 else b"\0\0\0\0"
            data = self._take(n)
            return None if data is None else (h[0] & 15, bytes(b ^ mask[i & 3] for i, b in enumerate(data)))
        except OSError:
            return None

    def recv(self):
        """The next message, pings answered and a close noted in `closed`."""
        while True:
            got = self.one()
            if got is None:
                return None
            if got[0] == PING:
                self.frame(PONG, got[1])
            elif got[0] == CLOSE:
                self.closed = int.from_bytes(got[1][:2], "big") if got[1] else 1005
                return None
            elif got[0] != PONG:
                return got

    def close(self, code=1000, why=""):
        self.frame(CLOSE, struct.pack(">H", code) + why.encode())
        while self.one() is not None:
            pass

    def drop(self):
        """The connection gone with no goodbye."""
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.s.close()


class WsServer:
    def __init__(self, talk, port=0, host="127.0.0.1"):
        self.talk, self.heads, self.errors = talk, [], []
        self.answer, self.edit = None, None
        self.s = socket.create_server((host, port))
        self.port = self.s.getsockname()[1]
        self.url = "ws://%s:%d" % (host, self.port)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(c,), daemon=True).start()

    def _talk(self, s):
        try:
            with s:
                got = b""
                while b"\r\n\r\n" not in got:
                    more = s.recv(4096)
                    if not more:
                        return
                    got += more
                head, _, rest = got.partition(b"\r\n\r\n")
                lines = head.decode().split("\r\n")
                self.heads.append(lines)
                if self.answer is not None:
                    s.sendall(self.answer)
                    return
                key = next(ln for ln in lines if ln.lower().startswith("sec-websocket-key:")).split(":", 1)[1].strip()
                accept = base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode()
                say = ("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       "Sec-WebSocket-Accept: %s\r\n\r\n" % accept)
                s.sendall((self.edit(say) if self.edit else say).encode())
                self.talk(Conn(self, s, rest))
        except OSError:
            pass                        # the client went first

    def stop(self):
        self.s.close()
