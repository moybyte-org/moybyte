"""The boot and OTA chain under the image's key: the verifier's speed, the
updater on this board, the rollback confirm and the pending marker."""

import glass
from glass import needs
from on_glass import ROOT


# -- shared bodies of the windowed desk's tour and the OTA checks ------------
# Hoisted from the Waveshare P4's suite (2026-11-22) so the second board of
# its tier makes them too; `board_id` is the board's `[board] ota`.

SIGNED_MANIFEST = {
    "channel": "unstable", "version": 1785665581, "size": 4292512,
    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "url": "https://example/app.bin", "label": "beta",
}


def ota_verification_is_fast_enough(board):
    """It runs once per update check, behind a screen already waiting on the
    network; the bound catches an order-of-magnitude regression only."""
    import json as _json
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "tests"))
    from test_ota_signing import TEST_KEYS, sign_with_test_key

    manifest = dict(SIGNED_MANIFEST)
    manifest["sig"] = sign_with_test_key(manifest)
    assert board.pyexec(
        "import time\n"
        "KEYS = %r\n"
        "M = %r\n"
        "t0 = time.ticks_us()\n"
        "for _ in range(5):\n"
        "    __import__('moy_net').ota_judge(M, None, True, KEYS)\n"
        "VERIFY_US = time.ticks_diff(time.ticks_us(), t0) // 5\n"
        % (TEST_KEYS, _json.dumps(manifest)),
        timeout=60), board.last_error
    us = board.pyval("ws._g['VERIFY_US']", strict=True)
    print("\nota_judge: %dus (%.1fms)" % (us, us / 1000.0))
    assert 0 < us < 500_000, "verify took %dus -- something got much slower" % us


def ota_updater_is_live(board, board_id, saw_boot=True, update_dir="/moy/update"):
    """#53 on a P4 board. The partition table has been OTA-shaped since bring-up and
    update_ui frozen in all along; what was missing was moy_ota itself, the
    staging directory (this board has no SD), the identity stamp and the
    mark_valid call. Verified on glass 2026-08-02 by installing the board's OWN
    running image into the inactive slot: 3,085,216 bytes in 11 steps, reboot
    came up on ota_1 and marked itself valid there.

    Asserted here rather than re-run: a full install is ~90s and leaves the
    board on the other slot, which every test after this one would inherit."""
    assert board.pyval("ws.updater is not None") is True
    assert board.pyval("ws.updater.available()") is True, "not an OTA build"
    assert board.pyval("__import__('moy_ota').BOARD") == board_id
    assert board.pyval("ws.updater.update_dir") == update_dir
    assert board.pyval("ws.updater.slot()") in ("ota_0", "ota_1")
    # The manifest it would fetch is this board's, not another's -- an OTA
    # payload is an app-partition image, so the wrong one cannot boot.
    url = board.pyval("ws.updater.manifest_url('unstable')")
    assert url.endswith("/latest-%s.json" % board_id), url
    # mark_valid ran; without it the bootloader reverts every OTA. A board the
    # suite attaches to (`saw_boot=False`) printed it before the session
    # opened: rollback_confirm_comes_from_the_frame_loop pins the confirm there.
    if saw_boot:
        assert any("marked app valid" in ln for ln in board.lines), \
            "no mark_valid at boot -- rollback would undo every update"


def rollback_confirm_comes_from_the_frame_loop(board):
    """The confirm has to be worth something, and where it is made decides that.

    Made on the boot path it certifies an image that has never drawn a pixel --
    a board that boots to a black screen (this project shipped one, #56) would
    confirm itself and lose the safety net. So it waits for a painted frame AND
    for the loop to keep running afterwards, and this asserts the loop is what
    actually got there on a live board.

    The full pass -- install, reboot into the new slot, and a reset inside the
    confirm window to force the bootloader to revert -- was run on glass
    2026-08-02: 15/15, both directions, banner and verdict correct each time.
    Not re-run here because one install is ~2min and leaves the board on the
    other slot, which every later test would inherit."""
    # The kernel's loop makes it (native/moy_kernel/moy_loop.c, its two
    # thresholds pinned in tests/test_moy_loop.py) and its service upcall
    # tells the updater; the loop has run at least that many frames since.
    assert board.pyval("ws.updater.confirmed") is True
    frames = board.pyval("__import__('moy_loop').frames()")
    assert frames >= 120, "confirmed after %s loop frames" % frames
    assert board.pyval("ws.frame_state.frames_drawn") >= 1


def pending_marker_becomes_a_verdict(board):
    """The marker round trip against the real filesystem, without a 3MB install.

    What is device-specific here is exactly what a host test cannot reach: the
    marker lands in the updater's `update_dir` -- the card's /sd/update where
    the store is a card mounted per session, the internal volume's /moy/update
    otherwise -- the same path that has to hold a rollback's evidence across a
    reboot, written through the updater's `with_sd` (the card shares the
    panel's bus on the S3 handhelds; a plain call-through elsewhere).

    The mkdirs are not scaffolding, they are the firmware's own step:
    `update_dir` does NOT exist on a store that has never taken an OTA (a card
    the console formatted, an internal volume a cable flash formatted, with no
    /moy yet when the store is the card), and `finish()` creates every level
    before its first write. This test writes the marker directly, so it has to
    do the same -- without it the test passes only on a board that happens to
    have the directories already.

    AND IT HAS TO BE ITS OWN SHORT COMMAND, not a line of the snippet below.
    `pyexec` uploads a multi-line snippet in chunks; `cmd` sends one line. A
    real `os.mkdir` is a flash erase+write that stalls the frame loop for long
    enough that, with PERF diag streaming (the module fixture sends `diag 1`),
    a diag line interleaves into the chunk exchange and the reader parses the
    fragment as a serial COMMAND instead of Python -- surfacing as the baffling
    `PY ERR SyntaxError: invalid syntax for integer with base 10`. It reproduces
    only when the mkdir actually creates something: with the directory already
    present mkdir raises EEXIST immediately, never stalls, and the upload is
    clean. Any device call that blocks on flash belongs outside a chunked
    upload for the same reason."""
    update_dir = board.pyval("ws.updater.update_dir", strict=True)
    path = ""
    for part in update_dir.strip("/").split("/"):
        path += "/" + part
        board.cmd("py (lambda: (ws.updater._with_sd(lambda: __import__('os').mkdir(%r)), "
                  "1)[1])()" % path, wait_for="PY", timeout=20)   # EEXIST if it is there
    assert board.pyexec(
        "import json\n"
        "def _w():\n"
        "    f = open(ws.updater._pending_path(), 'w')\n"
        "    f.write(json.dumps({'slot': 'nowhere', 'label': 'v99'}))\n"
        "    f.close()\n"
        "ws.updater._with_sd(_w)\n"
        "V = ws.updater.boot_check()\n"), \
        "the device raised while writing the pending marker"
    verdict = board.pyval("eval('V', ws._g)")
    assert verdict[0] == "rolled_back", verdict
    # Reading it must NOT consume it: an image that reports and then dies has to
    # still have its marker on the boot after the rollback.
    listing = board.pyval("__import__('os').listdir(ws.updater.update_dir)")
    assert "pending.json" in listing, listing
    board.pyexec("import os\n"
                 "os.remove(ws.updater._pending_path())\n"
                 "ws.updater.boot_verdict = None\n"
                 "ws.notice_up = None\n")
    assert "pending.json" not in board.pyval(
        "__import__('os').listdir(ws.updater.update_dir)")


@needs("console")
def test_ota_verification_is_fast_enough(board):
    ota_verification_is_fast_enough(board)


@needs("console")
def test_the_ota_updater_is_live_on_this_board(board):
    """The updater's staging directory is the card's where the store is a
    card mounted per session (bus_store: the T-Deck's, sharing the panel's
    bus), the internal volume's otherwise, a mounted card's store included
    (card_store: the OTA directory belongs to the device); a board the
    session attaches to printed its mark_valid before the session opened."""
    per_session = board.pyval("getattr(__import__('sys').modules.get('card_store'), "
                              "'STATUS', None)", strict=True) is None
    on_card = board.pyval("ws.carts_root", strict=True).startswith("/sd/")
    ota_updater_is_live(board, glass.BOARD, saw_boot=glass.has("resettable"),
                        update_dir="/sd/update" if on_card and per_session
                        else "/moy/update")


@needs("console")
def test_rollback_confirm_comes_from_the_frame_loop(board):
    rollback_confirm_comes_from_the_frame_loop(board)


@needs("console")
def test_a_pending_marker_becomes_a_verdict_on_this_board(board):
    pending_marker_becomes_a_verdict(board)
