"""Two host consoles play one ROM in a match through Retro, as two boards do:
the host opens it, hosts a lobby for it, the guest (which lacks it) is asked
and beamed it, the host starts, and both play the module over a fake air,
each kid on its own buttons, each frame of the wall clock a frame of play.
Each update's emulator state (a build.py --state module's pmem cells,
moy_rg_state.c) must agree between the two, update by update (README.md,
Two consoles, one game), and what each module told its console of it
(moybyte_match_digest) must be there at every checkpoint and agree, in a build
with --state or none; every frame each console's game presents is hashed
too, and where those part while the states agree, a present was torn. The
match must leave both consoles' written files as it found them: it keeps no
save.

    python3 experiments/retro_go/match_check.py ROM [--frames N] [--hz 30]

It plays the native module: a compiled run's match reads the kernel's one
match (native/moy_play/moy_play.c), which two consoles in one process do not
have, so the wasm module's is lockstep_check.py's.
"""

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "runtime")]

NAMES = ("left", "right", "up", "down", "a", "b")
SYSTEM = {".gb": "gb", ".gbc": "gbc", ".nes": "nes", ".sms": "sms", ".gg": "gg", ".pce": "pce",
          ".gba": "gba", ".iso": "ps1", ".md": "gen", ".sfc": "snes"}


def console(tmp, i, air, clock, rom):
    from runtime import host_app, players
    from tests.test_espnow_link import _FakeRadio, _FakeWlan
    from ws_helpers import no_unlock_banner, quiesce
    import app_perms
    root = os.path.join(tmp, "c%d" % i, "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = os.path.join(root, "retro_go.moy")
    shutil.copytree(os.path.join(HERE, "retro_go.moy"), dst)
    with open(os.path.join(dst, "manifest.json")) as f:
        man = json.load(f)
    path = None
    if rom is not None:
        from moy_store_base import files_root
        sysdir = os.path.join(files_root(root), "Roms", SYSTEM[os.path.splitext(rom)[1].lower()])
        os.makedirs(sysdir, exist_ok=True)
        path = shutil.copy(rom, sysdir)
    ws = no_unlock_banner(host_app.build_workstation(root))
    for perm in ["full_access"] + man["moybyte"]["permissions"]:
        ws.consent.opt(app_perms.app_id(man), perm, True)    # the person's yes at first run
    quiesce(ws)
    mac = bytes([i + 1]) * 6
    radio = _FakeRadio(air, mac)
    radio.wlan = _FakeWlan(mac)
    ws.link = players.EspNowLink(board="b%d" % i, name="console%d" % i, ticks_ms=clock,
                                 radio=radio, wlan=radio.wlan, launch=players.launch_cart)
    ws.spine.wifi_hold("link")
    return ws, path


def written(tmp):
    """Every file the two consoles' carts have written, {path: bytes}."""
    out = {}
    for d, _dirs, files in os.walk(tmp):
        if os.sep + "apps" + os.sep in d + os.sep:
            for f in files:
                with open(os.path.join(d, f), "rb") as h:
                    out[os.path.relpath(os.path.join(d, f), tmp)] = h.read()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom")
    ap.add_argument("--frames", type=int, default=600)
    ap.add_argument("--still", action="store_true",
                    help="press nothing, and print what each checkpoint compared")
    ap.add_argument("--hz", type=int, default=60, help="the loop's frame rate")
    args = ap.parse_args()

    import runtime.player as player_mod
    from runtime import players
    from tests.test_espnow_link import _Air, _Clock
    from ws_helpers import own_calls

    air, clock = _Air(), _Clock()
    player_mod._ticks_ms = clock
    tmp = tempfile.mkdtemp(prefix="retro_match_")
    try:
        (a, rom), (b, _) = own_calls(lambda: (console(tmp, 0, air, clock, args.rom),
                                              console(tmp, 1, air, clock, None)))
        assert players.launch_cart(a, "Retro", rom), "the host's Retro did not open the ROM"
        a.link.lobby_host(a, "Retro", cart=a.cart)
        b.link.looking("Retro")
        step = 1000 // args.hz
        joined = started = False
        for _ in range(4000):
            clock.advance(step)
            for ws in (a, b):
                ws.input.begin_frame()
                ws.link.poll(ws)
                ws.frame(step / 1000)
            if not joined:
                found = b.link.sessions_for("", "Retro")
                if found:
                    p = found[0]
                    b.link.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
                    joined = True
            if b.confirm.open:
                print("guest asked:", b.confirm.title)
                b.confirm.answer()
            elif not started:
                lob = a.link.lobby_info()
                if lob is not None and lob.guest_ready:
                    assert a.link.lobby_start(a)
                    a.reset_canvas_state()
                    a.start(plan="nearby")
                    started = True
            elif b.run.player.netplay is not None and a.run.player.netplay is not None:
                break
        assert started and b.run.player.netplay is not None, \
            "the match did not form: %r %r %s" % (vars(a.link.lobby_info()), vars(b.link.lobby_info()),
                                                 (joined, started, a.run.player.cart_error, b.run.player.cart_error))
        print("match formed; host plays %s, guest %s" % (
            a.cart.get("opened"), b.cart.get("opened")))
        saves = written(tmp)            # the host's run alone, before the match, may have made one
        kids = random.Random(7)
        held = [set(), set()]
        from array import array
        shown = ([], [])
        seen = [0, 0]
        states = ({}, {})
        match = [None, None]            # a --state module's word: it took the run for a match's
        told_at = set()
        cells = array("i", bytes(4 * 256))
        t0 = time.monotonic()
        for n in range(args.frames):
            clock.advance(step)
            for i, ws in enumerate((a, b)):
                if not args.still and kids.random() < 0.05:
                    held[i] = set(kids.sample(NAMES, kids.randint(0, 2)))
                ws.input.begin_frame()
                for name in NAMES:
                    ws.input.set_held(name, name in held[i])
                ws.link._m.poll(clock())
                ws.frame(step / 1000)
                pl = ws.run.player
                if args.still and i == 0 and pl.netplay is not None:
                    s = pl.netplay._m._m.s
                    if s.told_f > 0 and s.told_f not in told_at:
                        told_at.add(s.told_f)
                        print("told %d %08x %d" % (s.told_f, s.told_d, s.tick_hz))
                if pl.cart_error is not None:
                    sys.exit("console %d: %s" % (i, pl.cart_error))
                lua = pl.lua
                k = getattr(lua, "presented", None)
                if k is not None and k != seen[i]:
                    seen[i] = k
                    shown[i].append(hashlib.sha256(bytes(lua._px)).hexdigest()[:12])
                if lua is not None and lua._e.game_pmem(lua.pid, cells) >= 0 and cells[254]:
                    states[i].setdefault(cells[254], cells[255])
                    match[i] = cells[253]
            wait = t0 + (n + 1) * step / 1000 - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        both = sorted(set(states[0]) & set(states[1]))
        parted = [t for t in both if states[0][t] != states[1][t]]
        print("state: %d updates compared, %s" % (
            len(both), "parted at update %d (%d of them)" % (parted[0], len(parted))
            if parted else "the same" if both else "none: not a --state build"))
        nps = [ws.run.player.netplay for ws in (a, b)]
        told = [list(np._m._m.s.ck_w) for np in nps]
        said = all(all(w) for w in told) and all(np.checks > 0 and np.desync < 0 for np in nps)
        print("told: %s" % ("%s checkpoints compared, the same" % [np.checks for np in nps] if said else
                            "NOT WELL: %s, parted at %s" % (told, [np.desync for np in nps])))
        k = min(len(shown[0]), len(shown[1]))
        first = next((j for j in range(k) if shown[0][j] != shown[1][j]), None)
        bad = sum(1 for j in range(k) if shown[0][j] != shown[1][j])
        print("%s: frames %s, presented %d/%d, %d distinct, stalls %s, Player %s" % (
            "DIFFER at %d (%d of %d, the last %s)" % (
                first, bad, k, "differs" if shown[0][k - 1] != shown[1][k - 1] else "agrees")
            if first is not None else "same",
            [np.frame if np is not None else None for np in nps], len(shown[0]), len(shown[1]),
            len(set(shown[0][:k])), [np.stall_ticks if np is not None else None for np in nps],
            type(a.run.player.lua).__name__))
        if both and match != [1, 1]:
            print("NOT A MATCH to the module: host %r, guest %r" % tuple(match))
        for ws in (a, b):
            ws.spine.exit()
        # A match reads no save and writes none (README.md, Saves).
        wrote = written(tmp) != saves
        print("saves: %s" % ("THE MATCH WROTE ONE: %s, before it %s" % (
            sorted(written(tmp)), sorted(saves)) if wrote
            else "%d from before the match, as they were" % len(saves)))
        sys.exit(0 if said and not parted and (not both or match == [1, 1]) and not wrote else 1)
    finally:
        import moy_log
        for e in moy_log.read(0, 64):
            print("log:", e)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
