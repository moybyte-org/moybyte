#!/usr/bin/env python3
"""A bench match between two consoles, and what it measured: the ticks a
second, the stalls, each way's delivery of input packets and the radio
service's lanes (docs/netplay_v1.md §3's net= and lock=, #350).

    tools/match_bench.py cores3 p4                         # Brick Siege, 60 s
    tools/match_bench.py cores3 p4 --cart "Harpoon Pop" --seconds 120

The first board hosts the cart's lobby with the world check armed (`link
check on`, `link host`), the second joins it (`link look`, `link join`), the
host starts it (`link start`), and after --settle seconds the two sessions
are read --seconds apart. A row a console: ticks/s, its stalled ticks as a
share of its ticks, its stall ms a second (lock='s stall), its late ms a
second, the input delay it ended at, the input packets it took and sent a
second (a reply or resend the peer took counts in its `in`), the world
check's first disagreement, and the lanes' counts over the window where its
image has them.
Both are given back at their launcher with the link stopped and its lease
let go (`link off`)."""

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import board  # noqa: E402
import board_session  # noqa: E402

# The kernel's match (ws.link's Match), whichever tier plays the cart: a Lua
# run's lockstep is the kernel Player's and leaves ws.netplay unset.
SAMPLE = ("(lambda m, r: None if m is None or not m.live else (m.frame, m.stall_ticks, "
          "m.stall_ms, m.late_ms, m.packets_in, m.packets_out, m.delay, m.checks, "
          "(m.desync, m.desync_kind) if m.desync >= 0 else None, "
          "r.lanes() if hasattr(r, 'lanes') else None))"
          "(getattr(ws.link, '_m', None), getattr(ws.link, 'radio', None))")
LANES = ("rt_puts", "rt_sent", "rt_replaced", "rt_replies", "rt_resent", "rt_failed",
         "rel_sent", "rel_full", "rel_failed")


def _link(b, line, timeout=30.0):
    out = b.cmd("link " + line, wait_for="LINK ", timeout=timeout)
    if not out or "LINK " not in out:
        return None
    return json.loads(out.split("LINK ", 1)[1])


def _sample(b):
    return b.pyval(SAMPLE, timeout=20.0)


def main(argv=None):
    ids = sorted(board.boards())
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host", choices=ids)
    ap.add_argument("guest", choices=ids)
    ap.add_argument("--cart", default="Brick Siege")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--settle", type=float, default=8.0)
    ap.add_argument("--realtime", choices=("on", "off"), default="on",
                    help="the radio service's real-time lane on both (off: the A/B's other side)")
    ap.add_argument("--check", choices=("on", "off"), default="on",
                    help="the desync check's world digest every checkpoint (a console's "
                         "own play runs without it)")
    a = ap.parse_args(argv)
    dirs = board.boards()
    with board_session.take(a.host), board_session.take(a.guest):
        h, g = (board.attach(n, dirs) for n in (a.host, a.guest))
        try:
            rt = a.realtime == "on"
            for b in (h, g):
                _link(b, "check " + a.check)
                b.pyval("__import__('moy_net').Link().config(realtime=%r) or 1" % rt,
                        timeout=10.0)
            _link(h, "host " + a.cart)
            _link(g, "look " + a.cart)
            end = time.time() + 60
            while time.time() < end:
                st = _link(g, "join " + a.cart)
                lob = (st or {}).get("lobby") or {}
                if lob.get("joined"):
                    break
                time.sleep(1.0)
            else:
                print("the guest never joined the host's lobby", file=sys.stderr)
                return 1
            end = time.time() + 30
            while time.time() < end:
                lob = (_link(h, "") or {}).get("lobby") or {}
                if lob.get("has_guest") and lob.get("guest_ready"):
                    break
                time.sleep(0.5)
            _link(h, "start")
            end = time.time() + 60
            while time.time() < end and (_sample(h) is None or _sample(g) is None):
                time.sleep(1.0)
            time.sleep(a.settle)
            t0, s0 = time.time(), {n: _sample(b) for n, b in ((a.host, h), (a.guest, g))}
            time.sleep(a.seconds)
            t1, s1 = time.time(), {n: _sample(b) for n, b in ((a.host, h), (a.guest, g))}
            if None in s0.values() or None in s1.values():
                print("a match ended inside the window: %s %s" % (s0, s1), file=sys.stderr)
                return 1
            dt = t1 - t0
            print("%s %s, %.0f s:" % (a.cart, "%s hosts %s" % (a.host, a.guest), dt))
            print("%-8s %7s %7s %9s %8s %5s %9s %6s  lanes" % (
                "console", "ticks/s", "stall%", "stall ms/s", "late ms/s", "delay", "in/out/s",
                "desync"))
            for n in (a.host, a.guest):
                x0, x1 = s0[n], s1[n]
                frames = x1[0] - x0[0]
                lanes = None
                if x0[9] is not None and x1[9] is not None:
                    lanes = {k: v1 - v0 for k, v0, v1 in zip(LANES, x0[9], x1[9])}
                print("%-8s %7.1f %6.1f%% %10.1f %9.1f %5d %9s %6s  %s" % (
                    n, frames / dt, 100.0 * (x1[1] - x0[1]) / max(1, frames),
                    (x1[2] - x0[2]) / dt, (x1[3] - x0[3]) / dt, x1[6],
                    "%d/%d" % ((x1[4] - x0[4]) / dt, (x1[5] - x0[5]) / dt),
                    "-" if x1[8] is None else "%d:%s" % (x1[8][0], ("inputs", "worlds")[
                        x1[8][1] - 1]), lanes), flush=True)
        finally:
            for b in (h, g):
                try:
                    b.pyval("__import__('moy_net').Link().config(realtime=True) or 1",
                            timeout=10.0)
                    _link(b, "leave")
                    _link(b, "check off")
                    b.leave_cart()
                    _link(b, "off")
                finally:
                    b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
