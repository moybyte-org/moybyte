"""Retro in the hosted console, in real headless Chrome: a ROM dropped on the
page, opened from the library, and played; then the page opened again on the
same storage, and the game played on.

    python3 experiments/retro_go/browser_check.py ROM [--secs 40] [--phone]
        [--press SECOND:KEY ...] [--refused] [--out DIR]

It wants the page (firmware/web_runner/build.sh) and the module (build.py
--chip wasm). What it holds:

  runs        the library opens the ROM's module, and it does not end
  speed       the sound it made over the played seconds is the stream's rate
  sound       neither the console's stream nor the page's own sink ran dry
              once the game had started
  kept        a game that saves has its file in the page's storage, and the
              same one once the page was closed and opened again

and it leaves pictures of the library and the game. `--refused` is for a ROM
the library does not open: the picture shows what it says.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import web_e2e  # noqa: E402
from test_web_wasm_e2e import _site  # noqa: E402

PHONE = {"width": 390, "height": 844, "dpr": 3, "mobile": True}
# Down on the touch pad the console draws under a game on that phone, and its A.
STICK, A = (73, 527), (275, 550)
TOUCHES = {
    "down": [{"touch": "touchStart", "points": [[*STICK, 1]]},
             {"touch": "touchMove", "points": [[STICK[0], STICK[1] + 53, 1]]}, {"wait": 120},
             {"touch": "touchEnd", "points": [[STICK[0], STICK[1] + 53, 1]]}],
    "a": [{"tap": list(A), "hold": 120}]}
KEYS = {"down": [{"key": "ArrowDown"}], "a": [{"key": "z"}]}
STATE = ("__moyState().then(s => JSON.stringify({t: performance.now() / 1000, cart: s.cart,"
         " err: s.cart_error, snd: s.snd, sink: s.sink, glass: s.glass}))")
# Every kept save, by its path in the origin's private files.
SAVES = """(async () => {
  const out = {};
  const walk = async (dir, at) => {
    for await (const [n, h] of dir.entries()) {
      if (h.kind === 'directory') { await walk(h, at + n + '/'); continue; }
      if (!(at + n).includes('.sav')) continue;
      const d = new Uint8Array(await (await h.getFile()).arrayBuffer());
      out[at + n] = [d.length, Array.from(d.slice(0, 8))];
    }
  };
  await walk(await navigator.storage.getDirectory(), '');
  return JSON.stringify(out);
})()"""


def cart(folder):
    """Retro as the page serves it: its wasm modules alone."""
    out = Path(folder) / "retro_go.moy"
    shutil.copytree(HERE / "retro_go.moy", out, ignore=shutil.ignore_patterns("*.elf"))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rom")
    ap.add_argument("--secs", type=int, default=40)
    ap.add_argument("--phone", action="store_true", help="a phone's page, held upright, played by touch")
    ap.add_argument("--press", action="append", default=[], metavar="SECOND:KEY")
    ap.add_argument("--refused", action="store_true")
    ap.add_argument("--out", default=str(HERE / "build" / "browser"))
    args = ap.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="retro_browser_"))
    profile = tmp / "chrome"
    ext = os.path.splitext(args.rom)[1]
    presses = sorted((float(at), key) for at, key in (p.split(":") for p in args.press))
    pad = TOUCHES if args.phone else KEYS
    look = {"device": PHONE} if args.phone else {}
    query = "?dev=1" if args.phone else "?handheld=1&dev=1"
    server, base = web_e2e.serve(_site(tmp, [cart(tmp)]), web_e2e.free_port())
    try:
        _, js = web_e2e.run(tmp, "drop", query, [
            {"file": os.path.abspath(args.rom), "as": "__rom"},
            {"js": "window.__moyImported = null; pzImport(new File([window.__rom], 'game%s')); 1" % ext},
            {"waitFor": "window.__moyImported"},
            {"js": "window.__moyImported"},
            {"wait": 1500},
        ], base, profile, **look)
        print("dropped: %s" % js[-1])
        saves, wrong = [], []
        for turn in ("first", "again"):
            # The library's list opens above its ROMs, then on the ROM last picked.
            steps = [{"waitFor": "__moyState().then(s => s.cart)"}, {"wait": 1500}]
            steps += [*pad["down"], {"wait": 300}] if turn == "first" else []
            steps += [{"shot": turn + "_library"}, *pad["a"], {"wait": 2000 if args.refused else 4000}]
            if args.refused:
                steps += [{"shot": "refused"}, {"js": STATE}]
                _, js = web_e2e.run(tmp, turn, query + "&cart=retro_go.moy", steps, base, profile, **look)
                print("refused: %s" % js[-1])
                return
            steps += [{"js": STATE}]
            at = 0.0
            for when, key in presses:
                steps += [{"wait": int(1000 * (when - at))}, {"key": key}]
                at = when
            steps += [{"wait": int(1000 * (args.secs - at))}, {"js": STATE}, {"shot": turn + "_game"}, {"js": SAVES}]
            _, js = web_e2e.run(tmp, turn, query + "&cart=retro_go.moy", steps, base, profile,
                                env=web_e2e.AUTOPLAY, **look)
            a, b, kept = [json.loads(j) for j in js[-3:]]
            secs = b["t"] - a["t"]
            made = b["snd"][0] - a["snd"][0]
            print("%s: %r error %r; %.1f s, %.0f samples a second; the stream dry %d, the page dry %d (%d times); saves %s"
                  % (turn, b["cart"], b["err"], secs, made / secs, b["snd"][2] - a["snd"][2],
                     b["sink"]["dry"] - a["sink"]["dry"], b["sink"]["under"] - a["sink"]["under"], kept))
            wrong += [turn + ": " + what for what, bad in (
                ("it ended", b["err"] or b["cart"] != "Retro"),
                ("not its speed", abs(made / secs / 22050 - 1) > 0.01),
                ("the sound ran dry", b["snd"][2] > a["snd"][2] or b["sink"]["dry"] > a["sink"]["dry"]),
                ("its save is gone", saves and set(kept) != set(saves[-1]))) if bad]
            saves.append(kept)
        sys.exit("; ".join(wrong) or 0)
    finally:
        server.terminate()
        server.wait(timeout=10)
        for shots in tmp.glob("shots_*"):
            shutil.copytree(shots, out, dirs_exist_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
