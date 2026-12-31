"""tools/board_update.py, a new OS image on a console over the network: what is
sent, in which order, and that nothing is kept that a check did not pass. The
console is tests/remote_peer.py; what it does with an image is
tests/test_ota_trial.py's."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import board                                                # noqa: E402
import board_net                                            # noqa: E402
import board_update as U                                    # noqa: E402
from test_ota_trial import ALONE, GOOD, OLD                 # noqa: E402
from test_remote_access import pc, run                      # noqa: E402,F401


def hexof(image):
    return image.elf.hex()[:16]


@pytest.fixture
def far(pc, monkeypatch):                                   # noqa: F811
    """`pc`, its console with a trial of its own."""
    path = pc.dir / "trial.json"

    def set_(**kw):
        t = {"trial": "none", "after": "on", "starts": 1, "s": 100, "elf": hexof(OLD), "copy": "cur",
             "held": 0, "old": 1, "free": 64 << 20, "log": "1.000 info shell/1 hello", "new": hexof(GOOD)}
        t.update(kw)
        path.write_text(json.dumps(t))
    set_()
    pc.set, pc.trial = set_, lambda: json.loads(path.read_text())
    pc.env("PEER_TRIAL", str(path))
    monkeypatch.setattr(U.time, "sleep", lambda s: None)
    monkeypatch.setattr(U.back, "__defaults__", (lambda s: None, U.time.monotonic))
    monkeypatch.setattr(U.keep, "__defaults__", (print, lambda s: None))
    for im in (GOOD, OLD, ALONE):
        (pc.dir / (im.name + ".bin")).write_bytes(im.data)
        (pc.dir / (im.name + ".json")).write_bytes(im.text)
    pc.pair = lambda im: (str(pc.dir / (im.name + ".bin")), str(pc.dir / (im.name + ".json")))
    sent = []
    monkeypatch.setattr(U, "send", lambda b, files, say: sent.extend(files))
    pc.sent = sent
    monkeypatch.setattr(board, "grab", lambda b, source: (list(range(9)), 3, 3))
    monkeypatch.setattr(board, "png_of", lambda *a: b"png")
    return pc


def test_a_signed_pair_goes_there_its_manifest_last(far, capsys):
    assert run("update", "try", *far.pair(GOOD)) == 0
    assert [n for n, _ in far.sent] == ["try.bin", "try.json"]
    assert far.sent[0][1] == GOOD.data and far.sent[1][1] == GOOD.text
    assert [w for w in far.log() if w != "dev"] == ["update", "update try", "reboot", "update"]
    assert "--net update keep` checks it" in capsys.readouterr().out


def test_a_card_without_the_running_version_needs_it_sent(far, capsys):
    far.set(copy="none")
    assert run("update", "try", *far.pair(GOOD)) == 2
    assert "--was IMAGE MANIFEST" in capsys.readouterr().err
    assert run("update", "try", *far.pair(GOOD), "--was", *far.pair(ALONE)) == 2
    assert "not the version that runs" in capsys.readouterr().err and not far.sent
    assert run("update", "try", *far.pair(GOOD), "--was", *far.pair(OLD)) == 0
    assert [n for n, _ in far.sent] == ["was.bin", "was.json", "try.bin", "try.json"]


def test_a_status_says_whether_a_try_could_go_back(far, capsys):
    for kw, says in ((dict(copy="cur"), "can go back"), (dict(copy="none"), "NO way back"),
                     (dict(copy="none", trial="on"), "")):
        far.set(**dict(dict(trial="kept"), **kw))
        assert run("update", "status") == 0
        out = capsys.readouterr().out
        assert says in out and ("way back" in out or "go back" in out) is bool(says), out
        assert ("--was" in out and hexof(OLD) in out) is ("NO" in says)
    assert not far.sent


@pytest.mark.parametrize("change,why", [
    (dict(board="tdeck"), "is for tdeck"), (dict(sig=""), "not signed"), (dict(size=3), "is not the image")])
def test_a_pair_that_is_not_one_never_leaves_this_pc(far, capsys, change, why):
    image, manifest = far.pair(GOOD)
    with open(manifest, "w") as f:
        json.dump(dict(json.loads(GOOD.text), **change), f)
    assert run("update", "try", image, manifest) == 2
    assert why in capsys.readouterr().err
    assert not (far.dir / "log").exists()


def test_no_room_for_three_images_and_a_running_trial_are_refused(far, capsys):
    far.set(free=100)
    assert run("update", "try", *far.pair(GOOD)) == 2
    assert "three images need" in capsys.readouterr().err
    far.set(trial="on")
    assert run("update", "try", *far.pair(GOOD)) == 2
    assert not far.sent


def test_an_update_follows_the_hours_and_a_status_does_not(far, capsys):
    far.env("PEER_CLOCK", "12:00")
    assert run("update", "status") == 0
    for argv in (("try", *far.pair(GOOD)), ("keep",)):
        assert run("update", *argv) == 2
        assert "--asked" in capsys.readouterr().err
    assert board.main(["guition_p4", "update", "status"]) == 2      # the cable has `flash`


def tried(far, **kw):
    assert run("update", "try", *far.pair(GOOD)) == 0
    far.set(trial="on", elf=hexof(GOOD), **kw)


def test_keep_runs_every_check_and_prints_each(far, capsys):
    tried(far)
    capsys.readouterr()
    assert run("update", "keep") == 0, capsys.readouterr().out
    out = capsys.readouterr().out.splitlines()
    assert [ln.split()[:2] for ln in out[:-1]] == [["ok", n] for n, _ in U.CHECKS]
    assert far.trial()["trial"] == "kept"


@pytest.mark.parametrize("state,name", [
    (dict(elf=hexof(OLD)), "version"), (dict(starts=2), "starts"), (dict(falls=1), "quiet"),
    (dict(s=500), "quiet"), (dict(log="3.0 err shell/1 no"), "log"),
    (dict(log="3.0 info shell/1 Traceback (most recent call last):"), "log")])
def test_a_check_that_fails_keeps_nothing(far, capsys, state, name):
    tried(far)
    far.set(**dict(dict(trial="on", elf=hexof(GOOD)), **state))
    capsys.readouterr()
    assert run("update", "keep") == 1
    out = capsys.readouterr().out
    assert "NOT OK   %s" % name in out and "not kept: " in out
    assert far.trial()["trial"] == "on"
    assert "update keep" not in far.log()


def test_a_check_is_left_out_by_its_name_alone_and_says_so(far, capsys):
    tried(far, log="3.0 err shell/1 no")
    assert run("update", "keep", "--skip", "logs") == 2
    assert "no check is called logs" in capsys.readouterr().err
    assert run("update", "keep", "--skip", "quiet") == 1        # the log's still counts
    capsys.readouterr()
    assert run("update", "keep", "--skip", "quiet", "--skip", "log") == 0
    out = capsys.readouterr().out
    assert "skipped  log" in out and "skipped  quiet" in out


def test_nothing_is_kept_where_no_trial_runs(far, capsys):
    assert run("update", "keep") == 2
    assert "It is none." in capsys.readouterr().err


def test_a_console_that_went_back_is_said(far, capsys):
    far.set(after="back")
    assert run("update", "try", *far.pair(GOOD)) == 1
    assert "It is back." in capsys.readouterr().out


def test_a_trial_is_sent_back_now(far, capsys):
    assert run("update", "back") == 2                           # none runs
    tried(far)
    assert run("update", "back") == 0
    assert "It is back." in capsys.readouterr().out
    far.set(trial="on", refuses=1)
    assert run("update", "back") == 2
    assert "did not go back" in capsys.readouterr().err


def test_a_lost_old_version_is_said_and_sent_again(far, capsys):
    """Two power cuts can cost the console its old version: the new one is
    kept all the same, or the old one goes there once more."""
    tried(far, old=0, s=590)
    far.sent.clear()
    assert run("update", "back") == 2
    assert "--was IMAGE MANIFEST" in capsys.readouterr().err
    assert run("update", "back", "--was", *far.pair(OLD)) == 0
    assert [n for n, _ in far.sent] == ["was.bin", "was.json"]
    far.set(trial="on", elf=hexof(GOOD), old=0, held=1, s=9000)
    assert run("update", "keep") == 0, capsys.readouterr().out


def test_the_copy_lands_under_its_name(pc, monkeypatch):    # noqa: F811
    """`send` itself, over the peer: whole, and renamed once whole, though
    its connection ends twice on the way."""
    raw = os.urandom(50000)
    board_net.permit("guition_p4", "update try")
    folder = str(pc.dir / "carts")
    ends = [3, 9]                       # the pieces after which one ends
    opened, pieces, said = [], [], []

    def there():
        b = board.attach("guition_p4", board.boards(), "net:guition_p4", True)
        opened.append(b)
        real = b.pyexec, b.pyval

        def val(code, *a, **kw):
            if "_add" in code:
                pieces.append(code[:60])
                if len(pieces) in ends:
                    raise board_net.NetRefused("guition_p4 closed the connection")
            return real[1](code.replace("/sd/update", folder), *a, **kw)
        b.pyexec = lambda code, *a, **kw: real[0](code.replace("/sd/update", folder), *a, **kw)
        b.pyval = val
        return b
    U.send(there, [("try.bin", raw), ("try.json", b"{}")], said.append, sleep=lambda s: None)
    assert len(opened) == 2 and any("once more" in line for line in said), said
    assert sorted(os.listdir(folder)) == ["try.bin", "try.json"]
    assert (pc.dir / "carts" / "try.bin").read_bytes() == raw
    assert len(pieces) == 7             # five pieces and one again, and the manifest
    U.send(there, [("try.bin", raw[:9000])], lambda s: None)
    assert (pc.dir / "carts" / "try.bin").read_bytes() == raw[:9000]
