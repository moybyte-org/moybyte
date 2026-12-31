"""`tools/board.py BOARD --net update status|try|keep|back`: a new OS image on a
console nobody stands at, tried before it is kept.

    tools/board.py guition_p4 --net update status
    tools/board.py guition_p4 --net update try IMAGE MANIFEST [--was IMAGE MANIFEST]
    tools/board.py guition_p4 --net update keep [--skip CHECK]
    tools/board.py guition_p4 --net update back [--was IMAGE MANIFEST]

`try` sends a signed image and its signed manifest to the card and has the
console install it on trial (device/moy_ota_trial.py). The new version runs for
ten minutes and then goes back to the old one by itself, unless this PC says
`keep`. `--was` is the signed pair of the version that runs now, for a card
that has no copy of it: `status` says whether it has, before anything there is
turned off for the trial.

`keep` runs every check of CHECKS itself, prints each, and says `keep` to the
console only when all passed. A check is left out only by its name,
`--skip NAME`, and is printed as skipped.

`back` ends a trial now: the old version is put back. Where the card there lost
its copy (`status` says so, and the new version then runs on, unconfirmed),
`--was` sends it again.

Nothing here signs or reads a key: both files of a pair come signed."""

import hashlib
import json
import os
import re
import tempfile
import time

import board_net

ELF = slice(176, 208)           # device/moy_ota_trial.py's ELF_AT: the app description's hash
SPARE = 2 << 20                 # free on the card beside what is sent
QUIET_S = 180                   # the quiet check's length ...
QUIET_STEP_S = 20               # ... and its looks
TRIALS = "trials.json"          # what this PC sent to which console
LOST_MAX = 8                    # connections a file may lose on its way
BACK_S = 300                    # install and boot, at most
BAD = re.compile(r"^\S+ (?:emerg|alert|crit|err) |Traceback|panic")     # a line of the shell's `log`


class UpdateError(RuntimeError):
    """Said as it is, exit 2."""


def ask(board, line):
    """One shell line there: (its exit status, what it printed)."""
    with tempfile.TemporaryFile() as f:
        rc = board_net.shell(board, line, stdout=f)
        f.seek(0)
        return rc, f.read().decode("utf-8", "replace")


def parse(text):
    m = re.search(r"^UPDATE (.*)$", text, re.M)
    if m is None:
        raise UpdateError("the console's version knows no trial: this one goes on by cable")
    got = dict(kv.split("=", 1) for kv in m.group(1).split())
    got["said"] = text[:m.start()].strip()
    for k in ("why", "starts", "held", "old", "free"):
        got[k] = int(got[k])
    got["spent"], got["budget"] = map(int, got["spent"].split("/"))
    got["s"], got["limit"] = map(int, got["s"].split("/"))
    return got


def status(board):
    rc, text = ask(board, "update")
    if rc != 0:
        raise UpdateError("the console has no trial for updates (`update` ended with %d)" % rc)
    return parse(text)


def way_back(st):
    """Whether a version tried there now could go back, said before anything on the console is
    changed for it."""
    if st["trial"] == "on":
        return ""
    if st["copy"] == "none":
        return ("A try has NO way back there yet: its card has no copy of the version that runs "
                "(%s, ELF %s), so `try` needs that one's signed pair, --was IMAGE MANIFEST."
                % (st["label"], st["elf"]))
    return "A try can go back: its card has a copy of the version that runs."


def pair(board, image, manifest):
    """(the image's bytes, its manifest's), checked to be one signed pair."""
    with open(image, "rb") as f:
        raw = f.read()
    with open(manifest, "rb") as f:
        text = f.read()
    m = json.loads(text)
    if m.get("board") != board:
        raise UpdateError("%s is for %s, not %s" % (manifest, m.get("board"), board))
    if not m.get("sig"):
        raise UpdateError("%s is not signed" % manifest)
    if m.get("size") != len(raw) or m.get("sha256") != hashlib.sha256(raw).hexdigest():
        raise UpdateError("%s is not the image %s names" % (image, manifest))
    if len(raw) < ELF.stop or raw[32:36] != b"\x32\x54\xcd\xab":
        raise UpdateError("%s is no image of an OS" % image)
    return raw, text


def _trials():
    try:
        with open(board_net.path(TRIALS)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _sent(board, raw, text):
    got = _trials()
    got[board] = {"elf": raw[ELF].hex()[:16], "label": json.loads(text).get("label") or ""}
    board_net._write(TRIALS, json.dumps(got, indent=1, sort_keys=True) + "\n")


def send(open_board, files, say, sleep=time.sleep):
    """`files` ((name, bytes) ...) into the card's update folder, in order. A
    connection that ends on the way is opened again and the file goes on from
    where it was: megabytes over Wi-Fi to a board that writes them to its card
    meanwhile meet one that stalls."""
    import push_cart as pc
    b = None
    try:
        for name, raw in files:
            dst = "/sd/update/" + name
            want = hashlib.sha256(raw).hexdigest()[:12]
            say("sending %s, %d KB" % (name, len(raw) // 1024))
            sent, lost = [0], 0
            while True:
                try:
                    if b is None:
                        b = open_board()
                        if not pc.install(b, pc.HELPERS + pc.NET_HELPERS):
                            raise UpdateError("the console did not take the copy's helpers: %s" % b.last_error)
                        b.pyexec("import os\ntry:\n    _gated(lambda: os.mkdir('/sd/update'))\n"
                                 "except OSError:\n    pass")
                    if b.pyval("ws._g['_sha'](%r, %d)" % (dst, len(raw)), timeout=90) == want:
                        break               # there already, from an earlier try or connection
                    if pc._upload_net(b, raw, dst, pc.NetLink(), name, False, sent) != want:
                        raise UpdateError("%s did not arrive whole" % name)
                    if not b.pyexec("import os\ndef _go():\n    try:\n        os.remove(%r)\n    except OSError:\n"
                                    "        pass\n    os.rename(%r, %r)\n_gated(_go)" % (dst, dst + ".new", dst)):
                        raise UpdateError("%s did not take its name on the card: %s" % (name, b.last_error))
                    break
                except board_net.NetRefused as exc:
                    lost += 1
                    if lost > LOST_MAX:
                        raise
                    say("%s, at %d of %d KB: once more" % (exc, sent[0] // 1024, len(raw) // 1024))
                    if b is not None:
                        b.close()
                        b = None
                    sleep(10)
    finally:
        if b is not None:
            b.close()


def try_(board, image, manifest, was, open_board, say=print):
    raw, text = pair(board, image, manifest)
    files = [("try.bin", raw), ("try.json", text)]
    st = status(board)
    if st["trial"] == "on":
        raise UpdateError(st["said"])
    if was:
        old, old_text = pair(board, *was)
        if old[ELF].hex()[:16] != st["elf"]:
            raise UpdateError("--was is not the version that runs there")
        files = [("was.bin", old), ("was.json", old_text)] + files
    elif st["copy"] == "none":
        raise UpdateError("the card there has no copy of the version that runs, so nothing could be "
                          "put back: give its signed pair, --was IMAGE MANIFEST")
    need = sum(len(f[1]) for f in files) + SPARE
    if 0 <= st["free"] < need:
        raise UpdateError("the card there has %d MB free and three images need %d MB more" % (
            st["free"] >> 20, need >> 20))
    send(open_board, files, say)
    rc, said = ask(board, "update try")
    if rc != 0:
        raise UpdateError("the console refused it, and nothing changed there")
    _sent(board, raw, text)
    say(said.strip())
    try:
        rc = board_net.shell(board, "reboot")
        raise UpdateError("the console did not restart (%d); the version is installed at its next one" % rc)
    except board_net.NetRefused as exc:
        if "closed the connection" not in str(exc):
            raise
    say("restarting; the install takes a minute or two")
    st = back(board)
    say(st["said"])
    if st["trial"] != "on":
        return 1
    say("`tools/board.py %s --net update keep` checks it and keeps it" % board)
    return 0


def send_back(board, was, open_board, say=print):
    st = status(board)
    if st["trial"] != "on":
        raise UpdateError(st["said"])
    if was:
        old, text = pair(board, *was)
        send(open_board, [("was.bin", old), ("was.json", text)], say)
    elif not st["old"]:
        raise UpdateError("the card there lost the old version: give its signed pair, --was IMAGE MANIFEST")
    try:
        ask(board, "update back")
        raise UpdateError("the console did not go back, and runs on as it was")
    except board_net.NetRefused as exc:
        if "closed the connection" not in str(exc):
            raise
    say("restarting; the old version is put back in a minute or two")
    st = back(board)
    say(st["said"])
    return 0 if st["trial"] == "back" else 1


def back(board, sleep=time.sleep, clock=time.monotonic):
    end = clock() + BACK_S
    while True:
        sleep(5)
        try:
            return status(board)
        except board_net.NetRefused:
            if clock() > end:
                raise UpdateError("the console has not answered for %d minutes. If the new version runs "
                                  "and has no network, the old one is back ten minutes after its start: "
                                  "ask `update status` then" % (BACK_S // 60)) from None


# -- the checks -------------------------------------------------------------------------


class Look:
    """What the checks share: the console's status at the start, its session."""

    def __init__(self, board, open_board, sleep=time.sleep):
        self.board, self.open, self.sleep = board, open_board, sleep
        self.st = status(board)


def c_version(k):
    want = _trials().get(k.board) or {}
    if not want:
        return False, "this PC sent nothing there"
    return want["elf"] == k.st["elf"], "%s runs, %s was sent" % (k.st["label"], want["label"] or "?")


def c_starts(k):
    ok = k.st["starts"] == 1 and k.st["spent"] == 0
    return ok, "one start" if ok else "it started %d times: `log` may say why" % k.st["starts"]


def _with(k, fn):
    b = k.open()
    try:
        return fn(b)
    finally:
        b.close()


def c_desk(k):
    st = _with(k, lambda b: b.state()) or {}
    bad = st.get("cart_error") or st.get("notice")
    if not st.get("stack"):
        return False, "`state` has no answer"
    return not bad, str(bad) if bad else "on %s" % st["stack"][-1]


def c_shelf(k):
    n = _with(k, lambda b: b.pyval("len(ws.carts.all)", timeout=20))
    return bool(n), "%s apps and games on the shelf" % n


def _errors(k):
    rc, text = ask(k.board, "log")
    if rc != 0:
        return None
    return [ln for ln in text.splitlines() if BAD.search(ln)]


def c_log(k):
    bad = _errors(k)
    if bad is None:
        return False, "the log does not read"
    return not bad, bad[-1].strip()[:140] if bad else "no error in it"


def c_picture(k):
    import board
    px, w, h = _with(k, lambda b: board.grab(b, "screen"))
    out = os.path.join(tempfile.gettempdir(), "%s_trial.png" % k.board)
    with open(out, "wb") as f:
        f.write(board.png_of(px, w, h))
    n = len(set(px))
    return n > 4, "%s, %dx%d, %d colours" % (out, w, h, n)


def c_quiet(k):
    left = k.st["limit"] - status(k.board)["s"]
    if left < QUIET_S + 60 and k.st["old"] and not k.st["held"]:
        return False, "%d s of the trial are left, and it takes %d" % (max(left, 0), QUIET_S)
    was = k.st
    for _ in range(QUIET_S // QUIET_STEP_S):
        k.sleep(QUIET_STEP_S)
        try:
            st = status(k.board)
        except board_net.NetRefused as exc:
            return False, "it stopped answering: %s" % exc
        if st["starts"] != was["starts"] or st["s"] < was["s"] or st["trial"] != "on":
            return False, "it restarted"
        was = st
    bad = _errors(k)
    return bad == [], "%d minutes, always there" % (QUIET_S // 60) if bad == [] else \
        "an error came meanwhile" if bad else "the log does not read"


CHECKS = (("version", c_version), ("starts", c_starts), ("desk", c_desk), ("shelf", c_shelf),
          ("log", c_log), ("picture", c_picture), ("quiet", c_quiet))


def keep(board, skip, open_board, say=print, sleep=time.sleep):
    names = [n for n, _ in CHECKS]
    for n in skip:
        if n not in names:
            raise UpdateError("no check is called %s: %s are" % (n, ", ".join(names)))
    k = Look(board, open_board, sleep)
    if k.st["trial"] != "on":
        raise UpdateError(k.st["said"])
    failed = []
    for name, fn in CHECKS:
        if name in skip:
            say("skipped  %-8s by --skip" % name)
            continue
        ok, detail = fn(k)
        say("%-8s %-8s %s" % ("ok" if ok else "NOT OK", name, detail))
        if not ok:
            failed.append(name)
    if failed:
        st = status(board)
        say("not kept: %s. %s" % (", ".join(failed), st["said"]))
        return 1
    rc, _text = ask(board, "update keep")
    st = status(board)
    say(st["said"])
    return 0 if rc == 0 and st["trial"] == "kept" else 1


def main(a, open_board):
    if a.what == "status":
        st = status(a.board)
        print("\n".join(filter(None, (st["said"], way_back(st)))))
        return 0
    if a.what == "keep":
        if a.files:
            raise UpdateError("`update keep` takes no file")
        return keep(a.board, a.skip, open_board)
    if a.what == "back":
        if a.files:
            raise UpdateError("`update back` takes the old version's pair as --was IMAGE MANIFEST")
        return send_back(a.board, a.was, open_board)
    if len(a.files) != 2:
        raise UpdateError("`update try IMAGE MANIFEST`: the image and its signed manifest")
    return try_(a.board, a.files[0], a.files[1], a.was, open_board)
