"""Two consoles, one game: a Retro core's wasm module (what a match plays,
runtime/shell/app_perms.py's run_tier) shows the same frames from the same
buttons whatever the console's clock (README.md, Two consoles, one game).
Each ROM plays under node (node_host.mjs) as a match's run (two players),
its buttons for both drawn from a seed, at a match's tick, three times: the
cart's clock as the host's, and twice jumping by random amounts from seeds
of their own; each update's shown frame is hashed, and the three lists must
agree, at 60 Hz (a frame a tick) and at 30 (two). Then the wasm module and
this machine's native one each play it with no button held, the native one in
a match (match_check.py): what each tells its console of the emulator's state
(moybyte_match_digest) must be the same, tick by tick.

    python3 experiments/retro_go/lockstep_check.py [ROM...] [--frames N]

With no ROM it plays the homebrew fetch.sh fetched, each with its core.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CORE_OF = {".gb": "gbc", ".gbc": "gbc", ".nes": "nes", ".sms": "sms", ".gg": "sms", ".pce": "pce",
           ".gba": "gba", ".iso": "ps1", ".md": "gen", ".sfc": "snes"}


def told(lines):
    return dict(ln.split()[1:3] for ln in lines if ln.startswith("told "))


def told_by_native(rom, frames):
    """What it told, and the ticks a second of the match it played."""
    out = subprocess.run([sys.executable, os.path.join(HERE, "match_check.py"), rom, "--still",
                          "--frames", str(frames)], capture_output=True, text=True)
    if out.returncode:
        sys.exit("%s: %s" % (rom, (out.stdout + out.stderr)[-800:]))
    lines = [ln for ln in out.stdout.splitlines() if ln.startswith("told ")]
    if len({ln.split()[3] for ln in lines}) != 1:
        sys.exit("%s: a match of one tick rate is needed: %s" % (rom, lines))
    return told(lines), int(lines[0].split()[3])


def frames_of(rom, hz, frames, clock, still=False):
    core = CORE_OF[os.path.splitext(rom)[1].lower()]
    folder = tempfile.mkdtemp(prefix="retro_lockstep_")
    try:
        shutil.copy(rom, os.path.join(folder, "open" + os.path.splitext(rom)[1].lower()))
        cmd = ["node", os.path.join(HERE, "node_host.mjs"),
               os.path.join(HERE, "retro_go.moy", core + ".wasm"), folder, str(frames),
               "--hz", str(hz), "--players", "2", "--digests"] + ([] if still else ["--script", "5"])
        if clock is not None:
            cmd += ["--clock", str(clock)]
        out = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if still and not out.returncode:
        return told(out.stdout.splitlines())
    got = [ln.split()[2] for ln in out.stdout.splitlines() if ln.startswith("frame ")]
    if out.returncode or len(got) != frames:
        sys.exit("%s: %s" % (rom, (out.stdout + out.stderr)[-800:]))
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roms", nargs="*")
    ap.add_argument("--frames", type=int, default=900)
    args = ap.parse_args()
    roms = args.roms or sorted(
        os.path.join(HERE, "roms", f) for f in os.listdir(os.path.join(HERE, "roms"))
        if os.path.splitext(f)[1].lower() in CORE_OF)
    bad = 0
    for rom in roms:
        for hz in (60, 30):
            runs = [frames_of(rom, hz, args.frames, c) for c in (None, 3, 9)]
            same = all(r == runs[0] for r in runs)
            print("%s at %d Hz: %s (%d frames, %d distinct)" % (
                os.path.basename(rom), hz, "same" if same else "DIFFER", len(runs[0]),
                len(set(runs[0]))))
            if not same:
                bad += 1
                first = min(i for i in range(len(runs[0]))
                            if len({r[i] for r in runs}) > 1)
                print("  first differs at update %d" % first)
        native, hz = told_by_native(rom, 600)
        wasm = frames_of(rom, hz, 600, None, still=True)
        both = sorted(set(wasm) & set(native), key=int)
        parted = [t for t in both if wasm[t] != native[t]]
        print("%s: at %d ticks a second wasm and native told %s" % (os.path.basename(rom), hz, (
            "DIFFERENT states at tick %s" % parted[0] if parted else "the same state %d times" % len(both)
            if len(both) > 5 else "NOTHING to compare")))
        bad += bool(parted) or len(both) <= 5
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
