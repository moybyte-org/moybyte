"""An HTTP server that stops in the middle of an answer, for a board's own
lwIP and TLS. `CutServer(host, tls)` answers `/<says>/<ends>`: `says` what its
head promises for the 6000 bytes that come, `ends` how the connection goes."""

import socket
import ssl
import struct
import subprocess
import threading
import time

SENT = 6000
SAYS = {"whole": "Content-Length: 6000\r\n", "short": "Content-Length: 9000\r\n", "nothing": "",
        "chunks": "Transfer-Encoding: chunked\r\n"}     # one of 5994 bytes, and no last one
ENDS = ("close", "goodbye", "reset")                    # a FIN; TLS's close_notify first; a RST


def certificate(folder):
    """A self-signed certificate and its key, for a client that checks none."""
    key, crt = folder / "key.pem", folder / "crt.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                    "-nodes", "-days", "2", "-subj", "/CN=cut", "-keyout", str(key), "-out", str(crt)],
                   check=True, capture_output=True)
    return str(crt), str(key)


class CutServer:
    def __init__(self, host, tls=None):
        self.asked = 0
        self._tls = None
        if tls:
            self._tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self._tls.load_cert_chain(*tls)
        self._s = socket.create_server((host, 0))
        self.url = "%s://%s:%d" % ("https" if tls else "http", host, self._s.getsockname()[1])
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self._s.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(c,), daemon=True).start()

    def _talk(self, c):
        try:
            c.settimeout(20)
            if self._tls:
                c = self._tls.wrap_socket(c, server_side=True)
            head = b""
            while b"\r\n\r\n" not in head:
                more = c.recv(4096)
                if not more:
                    return
                head += more
            self.asked += 1
            says, ends = head.split()[1].decode().strip("/").split("/")
            body = b"176a\r\n" + b"x" * (SENT - 6) if says == "chunks" else b"x" * SENT
            c.sendall(("HTTP/1.1 200 OK\r\n%s\r\n" % SAYS[says]).encode() + body)
            time.sleep(0.5)                             # what came is read first
            if ends == "goodbye" and self._tls:
                c = c.unwrap()
            elif ends == "reset":
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        except OSError:
            pass
        finally:
            c.close()

    def stop(self):
        self._s.close()
