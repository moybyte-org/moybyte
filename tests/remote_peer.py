"""`ssh` for tests/test_remote_access.py: tools/board_net.py runs it in
ssh's place, and what answers is the console's own `dev`
(runtime/shell/remote_dev.py) over the real DevChannel and a fake
workstation, stepped as the shell's door steps it, its stdin read without
waiting as the board's face hands it over.

  PEER_QUIET   seconds since a person used the console (-1: never)
  PEER_CLOCK   its clock, HH:MM, `-` for not set
  PEER_DOING   what goes on there with no hand on it, `-` for nothing
  PEER_ROOT    its carts folder
  PEER_LOG     a file each command it was given goes to, a line each
  PEER_TRIAL   a JSON file: the trial `update` answers from and `keep` ends
  PEER_WHY     why its `dev` is refused, once this PC is in
  PEER_FAIL    what ssh says instead of connecting (exit 255)
"""

import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools"),
                os.path.join(ROOT, "device")]


class Io:
    def __init__(self):
        os.set_blocking(0, False)
        self.eof = False

    def read(self, _fd, n):
        try:
            got = os.read(0, n)
        except BlockingIOError:
            return b""
        self.eof = self.eof or not got
        return got

    def write(self, fd, b):
        os.set_blocking(fd, True)
        while b:
            b = b[os.write(fd, b):]

    def interrupted(self):
        return self.eof


class Door:
    def __init__(self, ws):
        self.ws, self.io = ws, Io()

    def out(self, text):
        self.io.write(1, text.encode())

    def err(self, name, text):          # a console's session has the one stream
        self.io.write(1, ("%s: %s\n" % (name, text)).encode())


def dev():
    from runtime import remote_dev, ssh_computers, ssh_service
    from runtime.dev_channel import DevChannel
    from test_board_cli import WS
    ws = WS(windowed=True)
    ws.carts_root = os.environ.get("PEER_ROOT", "")
    ws.carts.synced = lambda names=None: list(ws.carts.all)
    ws.system = {ssh_computers.DEV: True}
    ssh_computers.dev_refusal = lambda _ws: os.environ.get("PEER_WHY")
    quiet, clock = os.environ["PEER_QUIET"], os.environ["PEER_CLOCK"]
    left = [0]

    def swipe(*_a):
        left[0] = 3

    def gesturing():
        left[0] = max(0, left[0] - 1)
        return left[0] > 0
    remote_dev._loop = types.SimpleNamespace(gesturing=gesturing, power=lambda on: None,
                                             idle_state=lambda: 0)
    from runtime import devch_input
    devch_input._loop = types.SimpleNamespace(tap=lambda x, y: None, swipe=swipe)
    remote_dev.greeting = lambda _ws: remote_dev.GREETING % (int(quiet), clock,
                                                            os.environ.get("PEER_DOING", "-"))
    DevChannel(ws, types.SimpleNamespace(down=False), env={"comp": None})
    d = Door(ws)
    gen = remote_dev.dev(d, [])
    try:
        while True:
            next(gen)
            time.sleep(0.001)
    except StopIteration as e:
        return e.value


def update(word):
    import json
    path = os.environ["PEER_TRIAL"]
    with open(path) as f:
        t = json.load(f)
    if word == "log":
        print(t["log"])
        return 0
    if word == "reboot":
        t["trial"] = t["after"]
        sys.stderr.write("Connection to 192.168.7.9 closed by remote host.\n")
    elif word == "update keep":
        t["trial"] = "kept"
    elif word == "update back":
        if not t.get("refuses"):
            t["trial"] = "back"
            sys.stderr.write("Timeout, server 192.168.7.9 not responding.\n")
    elif word == "update try":
        t["elf"] = t["new"]
        print("ready")
    else:
        t["s"] += t.get("pace", 0)
        t["starts"] += t.get("falls", 0)
        print("It is %(trial)s.\nUPDATE trial=%(trial)s why=0 starts=%(starts)d spent=0/9 s=%(s)d/600 "
              "held=%(held)d old=%(old)d elf=%(elf)s copy=%(copy)s free=%(free)d label=v9" % t)
    with open(path, "w") as f:
        json.dump(t, f)
    if word == "update back" and t.get("refuses"):
        return 1
    return 255 if word in ("reboot", "update back") else 0


def main():
    word = sys.argv[-1]
    if os.environ.get("PEER_LOG"):
        with open(os.environ["PEER_LOG"], "a") as f:
            f.write(word + "\n")
    if os.environ.get("PEER_FAIL"):
        sys.stderr.write(os.environ["PEER_FAIL"] + "\n")
        return 255
    if word == "dev":
        return dev()
    if word.split()[0] in ("update", "reboot", "log") and os.environ.get("PEER_TRIAL"):
        return update(word)
    print("ran", word)
    return 3 if word == "false" else 0


if __name__ == "__main__":
    sys.exit(main())
