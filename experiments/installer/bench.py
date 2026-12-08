#!/usr/bin/env python3
"""Drive the installer spike's PSRAM retention bench (build.sh BOARD bench).

    bench.py BOARD --kinds sw,panic,iwdt,mwdt,rwdt_sys,rwdt_rtc,cable --rounds 20
    bench.py BOARD --kinds busy_mwdt,busy_rwdt_sys,busy_rwdt_rtc --rounds 10

Each round fills every physical byte of PSRAM with a fresh seed's pattern,
resets the board by one kind, and checks every byte in the app that boots.
`cable` is the host's reset through the USB-Serial/JTAG as a cable flash
does it (esptool into the ROM loader, then its hard reset); `nowb:KIND` fills without writing the data cache back first.
Run it inside the board's session (tools/board_session.py) with the bench
image flashed; prints one line a round and a table at the end.
"""
import argparse
import collections
import os
import re
import subprocess
import sys
import time

import serial

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tools"))


def port_of(board):
    return subprocess.check_output([sys.executable, os.path.join(REPO, "tools/board.py"), board, "port"],
                                   text=True).strip()


class Link:
    def __init__(self, port, log):
        self.port, self.log, self.ser = port, log, None

    def open(self, wait=20):
        end = time.time() + wait
        while True:
            try:
                s = serial.Serial()
                s.port, s.baudrate, s.timeout = self.port, 115200, 0.2
                s.dtr, s.rts = True, True        # board.toml [serial]: no reset on open
                s.open()
                self.ser = s
                return
            except (serial.SerialException, OSError):
                if time.time() > end:
                    raise
                time.sleep(0.3)

    def close(self):
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None

    def send(self, line):
        self.ser.write((line + "\n").encode())
        self.ser.flush()

    def expect(self, pattern, timeout=30):
        rx = re.compile(pattern)
        end, buf, seen = time.time() + timeout, b"", []
        while time.time() < end:
            try:
                chunk = self.ser.read(4096)
            except (serial.SerialException, OSError):
                self.close()            # the port went with a system reset: back when it is
                self.open()
                continue
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").strip()
                self.log.write(line + "\n")
                seen.append(line)
                m = rx.search(line)
                if m:
                    return m, seen
        raise TimeoutError("no %r in %ds; last: %s" % (pattern, timeout, seen[-5:]))


def ping(link):
    link.send("ping")
    link.expect(r"PSK done ping", 5)


def back(link, wait=40):
    """The board back after a reset: its reset reason and its boot line."""
    time.sleep(1.5)
    end, boot = time.time() + wait, []
    while True:
        try:
            link.close()            # a handle held across a reset can hear nothing more
            link.open()
            link.send("why")
            m, _ = link.expect(r"PSK ready reason=(\d+) raw=(\d+)", 2)
            return m, boot
        except (TimeoutError, serial.SerialException, OSError) as e:
            if time.time() > end:
                raise
            time.sleep(0.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board")
    ap.add_argument("--kinds", default="sw")
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--log", default="bench.log")
    a = ap.parse_args()
    port = port_of(a.board)
    log = open(a.log, "a")
    link = Link(port, log)
    link.open()
    ping(link)
    seed = int(time.time()) & 0xFFFFFF
    tally = collections.defaultdict(lambda: [0, 0])
    for r in range(a.rounds):
        for kind in a.kinds.split(","):
            seed += 1
            wb = not kind.startswith("nowb:")
            how = kind.split(":", 1)[-1]
            link.send("fill %d%s" % (seed, "" if wb else " nowb"))
            link.expect(r"PSK filled", 30)
            if how == "cable":
                link.close()
                chip = {"guition_s3": "esp32s3", "guition_p4": "esp32p4"}[a.board]
                subprocess.check_call([sys.executable, "-m", "esptool", "--chip", chip, "--port", port,
                                       "--before", "default_reset", "--after", "hard_reset", "chip_id"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                link.send("reset %s" % how)
            m, boot = back(link)
            link.send("check %d" % seed)
            c, _ = link.expect(r"PSK check seed=\d+ bad_words=(\d+) runs=(\d+).*", 60)
            bad = int(c.group(1))
            tally[kind][0] += 1
            tally[kind][1] += bad != 0
            print("round %d %-10s reason=%s raw=%s -> bad_words=%d%s" % (
                r, kind, m.group(1), m.group(2), bad,
                "" if bad == 0 else "  " + c.group(0)[c.group(0).find("ms") + 2:].strip()[:200]),
                flush=True)
    print("\nkind        rounds  rounds with any byte lost")
    for kind, (n, lost) in tally.items():
        print("%-10s  %6d  %d" % (kind, n, lost))


if __name__ == "__main__":
    main()
