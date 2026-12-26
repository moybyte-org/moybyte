"""The website's board flasher (site/build.py + site/flash.js).

The page writes firmware to a real board, so the interesting failures are not
"the HTML looks wrong" -- they are an image published at the wrong offset, or
against the wrong chip, or silently stale. Three things are pinned here:

  * the assembly: what lands under _site/, and that the manifest the browser
    reads describes the bytes that were actually copied (size + sha256);
  * the gap: no CI image is an ORDINARY state (the firmware workflow is manual
    and artifacts expire), so the page must still build and say so;
  * the parity: site/build.py's BOARDS table is the browser's copy of the
    cable flash's `write_flash` arguments, and the two drifting apart is exactly
    the bug that ends with a board that will not boot. The reset pair is the
    half that cannot be seen by looking at a board afterwards, so it is DERIVED
    from each board.toml here and cross-checked below against a translation
    written out a second time.
"""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_build():
    # NOT a plain `import site.build`: `site` is a stdlib module, and the
    # directory is not a package. Load it by path under a private name.
    path = os.path.join(ROOT, "site", "build.py")
    spec = importlib.util.spec_from_file_location("_moy_site_build", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


build = _load_build()


def _fake_firmware(root, boards=None, stamp=True):
    """A stand-in for tools/fetch_ci_firmware.py's output tree. Fakes every
    board in the table by default, so board N+1 joins these checks by existing."""
    if boards is None:
        boards = tuple(b["id"] for b in build.BOARDS)
    src = os.path.join(root, "ci-firmware")
    for board in build.BOARDS:
        if board["id"] not in boards:
            continue
        folder = os.path.join(src, board["id"])
        os.makedirs(folder)
        # Its downloads, plus a decoy the picker must not choose.
        for _kind, name in build.downloads(board):
            with open(os.path.join(folder, name), "wb") as f:
                f.write(bytes(range(256)) * 8 + (board["id"] + name).encode())
        with open(os.path.join(folder, "not-the-flashable-one.bin"), "wb") as f:
            f.write(b"\xff" * 64)
        if stamp:
            with open(os.path.join(folder, "source.json"), "w") as f:
                json.dump({"commit": "0" * 40, "run_number": 7, "built":
                           "2026-07-29T19:39:21Z", "run_url": "https://x/run"}, f)
    return src


@pytest.fixture
def site(tmp_path):
    """Build the site into tmp with fake CI firmware; return (out, html)."""
    src = _fake_firmware(str(tmp_path))
    out = str(tmp_path / "_site")
    sys.argv = ["build.py", "--out", out, "--no-player", "--firmware", src]
    build.main()
    return out, open(os.path.join(out, "index.html"), encoding="utf-8").read()


def test_publishes_one_image_per_board(site):
    out, _ = site
    manifest = json.load(open(os.path.join(out, "firmware", "manifest.json")))
    assert [b["id"] for b in manifest["boards"]] == [b["id"] for b in build.BOARDS]
    for entry in manifest["boards"]:
        blob = open(os.path.join(out, entry["url"]), "rb").read()
        # The browser refuses to flash an image that misses either of these, so
        # a manifest that disagrees with the file is a broken page, not a nit.
        assert entry["size"] == len(blob)
        assert entry["sha256"] == hashlib.sha256(blob).hexdigest()
        assert entry["file"] not in ("not-the-flashable-one.bin",)
        # The page fetches the gzip and inflates it: the same bytes.
        import gzip
        assert gzip.open(os.path.join(out, entry["gz"])).read() == blob


def test_the_page_offers_the_install_and_on_the_c3_its_update(site):
    """Every card's first build is the install (tools/store_image.py's
    name), which says it starts the board fresh; only the C3, with no OTA,
    adds its app image as an update that keeps its carts."""
    out, html = site
    manifest = json.load(open(os.path.join(out, "firmware", "manifest.json")))
    for entry in manifest["boards"]:
        kinds = [b["kind"] for b in entry["builds"]]
        assert entry["kind"] == "install" and entry["file"].endswith("_install.bin")
        assert "Installs Moybyte fresh" in entry["note"]
        assert "internal storage" in entry["note"]
        assert kinds == (["install", "update"] if entry["id"] == "c3_zero" else ["install"])
    c3 = next(e for e in manifest["boards"] if e["id"] == "c3_zero")["builds"][1]
    assert c3["file"] == "moybyte_c3_zero.bin" and "keeps" in c3["note"]
    assert 'class="erase"><input' not in html, "an install erases by itself"


def test_manifest_carries_what_the_flasher_needs(site):
    _, html = site
    blob = re.search(r'<script type="application/json" id="fw-manifest">(.*?)</script>',
                     html, re.S)
    assert blob, "the page must embed the manifest it flashes from"
    boards = json.loads(blob.group(1))["boards"]
    for entry, table in zip(boards, build.BOARDS):
        assert entry["offset"] == table["offset"]
        assert entry["chip"] == table["chip"]        # the wrong-board guard
        assert entry["reset"] == table["reset"]
        assert entry["baud"] == table["baud"]
        assert entry["after"] == table["after"]
        assert entry["after_lines"] == table["after_lines"]
        assert entry["rest"] == table["rest"]
        assert entry["done"] == table["done"]
    assert '<script type="module" src="flash.js"></script>' in html


def test_the_page_resets_with_the_boards_lines_not_esptool_js():
    """esptool-js 0.6.0's `after("hard_reset")` prints "Hard resetting via RTS
    pin..." and only ever RELEASES RTS: it pulsed nothing, and a Waveshare P4
    flashed from the page sat in the flasher stub with a dark screen
    (2026-11-11). The page plays the board's own exit and leaves the lines at
    the board's resting state before it closes the port."""
    js = open(os.path.join(ROOT, "site", "flash.js"), encoding="utf-8").read()
    assert "loader.after(" not in js
    assert "playLines(port, b.after_lines)" in js
    assert "b.after_lines && !manual" in js           # only where it exists
    assert "restLines(port, b.rest)" in js
    # ...and the rest comes before the close, in the one exit every path takes.
    tail = js[js.index("} finally {"):]
    assert tail.index("restLines(") < tail.index("transport.disconnect()")
    assert "b.done" in js
    assert "board is running this build" not in js


def test_the_tdeck_is_reset_in_by_its_usb_reset_and_out_by_hand():
    """The T-Deck declares `before = usb_reset`, which esptool-js 0.6.0 runs
    (its USB-Serial/JTAG sequence). A write's trailing reset does not start
    the app on this board (its README), so the finish line names RST."""
    tdeck = {b["id"]: b for b in build.BOARDS}["tdeck"]
    assert tdeck["reset"] == "usb_reset"
    assert tdeck["after_lines"] == build.HARD_RESET_LINES[True]
    assert tdeck["rest"] == {"dtr": True, "rts": True}
    assert "RST" in tdeck["done"] and "RST" in tdeck["prep"]
    assert "trackball" in tdeck["manual"]


# Plays every board's exit and rest from the BUILT manifest through the
# shipped flash_reset.js against a fake Web Serial port, and prints what the
# port was told: one setSignals() argument or {"wait": ms} per entry.
_PLAY_JS = r"""
import { readFileSync } from "node:fs";
const [, , mod, manifest] = process.argv;
const { playLines, restLines, parseLines } = await import(mod);
const boards = JSON.parse(readFileSync(manifest, "utf8")).boards;
const out = {};
for (const b of boards) {
  const calls = [];
  const port = { setSignals: async (s) => { calls.push({ ...s }); } };
  const wait = async (ms) => { calls.push({ wait: ms }); };
  if (b.after_lines) await playLines(port, b.after_lines, wait);
  const exit = calls.length;
  await restLines(port, b.rest);
  out[b.id] = { exit: calls.slice(0, exit), rest: calls.slice(exit) };
}
let bad = "accepted";
try { parseLines("D0|X1"); } catch (e) { bad = "refused"; }
console.log(JSON.stringify({ boards: out, bad }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_reset_lines_reach_the_port_as_the_board_declares(site, tmp_path):
    out, _ = site
    script = tmp_path / "play.mjs"
    script.write_text(_PLAY_JS)
    mod = "file://" + os.path.join(out, "flash_reset.js")
    p = subprocess.run(["node", str(script), mod,
                        os.path.join(out, "firmware", "manifest.json")],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    got = json.loads(p.stdout)
    assert got["bad"] == "refused"
    table = {b["id"]: b for b in build.BOARDS}
    for bid, seen in got["boards"].items():
        board = table[bid]
        if board["after_lines"]:
            # The reset itself: RTS asserted while DTR is released, held, then
            # RTS released -- one setSignals() per step, in the declared order.
            dtr = rts = None
            pulsed = False
            for call in seen["exit"]:
                dtr = call.get("dataTerminalReady", dtr)
                rts = call.get("requestToSend", rts)
                pulsed = pulsed or (rts is True and dtr is False)
            assert pulsed and rts is False and dtr is False, (bid, seen)
            assert any("wait" in c and c["wait"] >= 100 for c in seen["exit"]), bid
        else:
            assert seen["exit"] == [], bid
        # The rest: both lines in ONE call, at the board's [serial] state.
        assert seen["rest"] == [{"dataTerminalReady": board["rest"]["dtr"],
                                 "requestToSend": board["rest"]["rts"]}], bid
    assert got["boards"]["p4"]["exit"] == [
        {"dataTerminalReady": False}, {"requestToSend": True}, {"wait": 100},
        {"requestToSend": False}]
    assert got["boards"]["p4"]["rest"] == [
        {"dataTerminalReady": False, "requestToSend": False}]


def test_an_image_for_the_other_kind_of_p4_is_refused_before_a_byte(site, tmp_path):
    """An ESP32-P4 before v3 and one from v3 share no image, and the wrong
    one's bootloader cannot say so: the page reads the range in the image's
    own header against the chip it is connected to (native/p4/v3.md)."""
    out, _ = site
    script = tmp_path / "rev.mjs"
    script.write_text("""
const { wrongRevision } = await import(process.argv[2]);
const image = (chip, min, max) => {
  const b = new Uint8Array(24);
  b[0] = 0xe9; b[12] = chip;
  b[15] = min & 255; b[16] = min >> 8; b[17] = max & 255; b[18] = max >> 8;
  return b;
};
const v1 = image(18, 100, 199), v3 = image(18, 301, 399), s3 = image(9, 0, 99);
console.log(JSON.stringify([
  wrongRevision(v1, 103), wrongRevision(v3, 301), wrongRevision(v3, 302), wrongRevision(s3, 301),
  wrongRevision(v1, 301), wrongRevision(v3, 103), wrongRevision(v1, undefined)]));
""")
    p = subprocess.run(["node", str(script), "file://" + os.path.join(out, "flash_image.js")],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    got = json.loads(p.stdout)
    assert got[:4] == ["", "", "", ""] and got[6] == ""
    assert "revision v3.1" in got[4] and "v1.0 to v1.99" in got[4] and "Nothing was written" in got[4]
    assert "revision v1.3" in got[5] and "v3.1 to v3.99" in got[5]
    js = open(os.path.join(out, "flash.js")).read()
    assert js.index("wrongRevision(data") < js.index("loader.writeFlash(")


def test_a_reset_that_will_not_take_has_a_way_out():
    """Auto-reset is the part most likely to fail on someone else's machine, so
    every board that attempts one must offer to skip it."""
    for board in build.BOARDS:
        if board["reset"] == "no_reset":
            assert board["manual"] is None, "nothing to skip on %s" % board["id"]
        else:
            assert board["manual"], "%s can strand a user" % board["id"]
            # ...naming the control that does it by hand (BOOT, the T-Deck's
            # trackball, the CoreS3's held reset button), in bold.
            assert re.search(r"<b>[^<]+</b>", board["manual"]), board["id"]
    js = open(os.path.join(ROOT, "site", "flash.js"), encoding="utf-8").read()
    assert '.manual input' in js                   # the card's checkbox
    assert 'manual ? "no_reset" : b.reset' in js
    # Failures must say what to do next, not just what went wrong.
    assert "/connect/i.test(msg)" in js


def test_the_lost_device_trap_is_explained():
    """Confirmed on a P4: a pyserial tool leaves VMIN=0 on the tty, that
    outlives it, and Chrome then calls the still-enumerated port disconnected.
    Nobody guesses that from "The device has been lost", so the page says it."""
    js = open(os.path.join(ROOT, "site", "flash.js"), encoding="utf-8").read()
    assert "/device has been lost/i.test(msg)" in js
    assert "unplug" in js
    readme = open(os.path.join(
        ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b", "README.md"),
        encoding="utf-8").read()
    assert "The device has been lost" in readme and "min 1" in readme


def test_ships_the_flasher_itself(site):
    out, _ = site
    # Vendored, never a CDN: the page must be able to flash offline, and what
    # writes to hardware is a pinned file in the repo (THIRD_PARTY.md 2.4).
    assert os.path.exists(os.path.join(out, "vendor", "esptool-js", "bundle.js"))
    assert os.path.exists(os.path.join(out, "vendor", "esptool-js", "LICENSE"))
    assert os.path.exists(os.path.join(out, "flash.js"))
    js = open(os.path.join(out, "flash.js"), encoding="utf-8").read()
    assert "./vendor/esptool-js/bundle.js" in js
    assert './flash_reset.js"' in js
    assert os.path.exists(os.path.join(out, "flash_reset.js"))
    assert "http://" not in js and "https://" not in js


def test_a_board_with_no_ci_build_is_not_an_error(tmp_path):
    """Artifacts expire and the build is manual: the page says so and stands."""
    src = _fake_firmware(str(tmp_path), boards=("p4",))
    out = str(tmp_path / "_site")
    sys.argv = ["build.py", "--out", out, "--no-player", "--firmware", src]
    build.main()
    html = open(os.path.join(out, "index.html"), encoding="utf-8").read()
    manifest = json.load(open(os.path.join(out, "firmware", "manifest.json")))
    assert [b["id"] for b in manifest["boards"]] == ["p4"]
    assert "no published build" in html
    # ... and offers the way to make one, rather than a dead card.
    assert "make firmware-flash-tdeck-mainline" in html
    assert not os.path.isdir(os.path.join(out, "firmware", "tdeck"))


def test_no_firmware_at_all_still_builds_a_page(tmp_path):
    out = str(tmp_path / "_site")
    sys.argv = ["build.py", "--out", out, "--no-player",
                "--firmware", str(tmp_path / "nothing-here")]
    build.main()
    html = open(os.path.join(out, "index.html"), encoding="utf-8").read()
    assert html.count("no published build") == len(build.BOARDS)
    # Nothing to flash -> none of the flasher's weight is shipped.
    assert "flash.js" not in html
    assert not os.path.exists(os.path.join(out, "flash.js"))
    assert not os.path.isdir(os.path.join(out, "vendor"))


def _declared_flash(section="flash"):
    """{`[board] ota` id: (its dir, its [`section`] block)} for every board that
    declares a cable flash. DERIVED from the tree rather than listed, so board
    N+1 joins the checks below by existing -- the hand-written map this replaced
    named two of the four boards, and the two it left out were never compared
    against their own declaration at all."""
    from tools import board_config
    import glob
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "firmware", "*", "board.toml"))):
        d = os.path.dirname(path)
        cfg = board_config.load(d)
        ota = (cfg.get("board") or {}).get("ota")
        if ota and "flash" in cfg:
            out[ota] = (d, cfg.get(section) or {})
    return out


def test_the_page_writes_what_the_cable_flash_writes():
    """The Makefile writes these images over a cable; the site writes the same
    ones over USB from a browser. If the two disagree on the offset, one of them
    bricks a boot; if they disagree on the FILE, the page hands a board an image
    built for something else. So read each board's own declaration and compare.

    This also closes the id loop: the site's board id has to BE the board.toml
    `[board] ota` id, which is the same string as the CI matrix row (below), the
    OTA_IMAGES key and the `latest-<board>.json` a device asks for. Four places,
    one string, and a mismatch is silent everywhere."""
    # The cable flash reads its facts from each board.toml [flash] section
    # (#202 Phase A) -- so compare the site's table against the DECLARATION,
    # which is stronger than the old Makefile regex ever was.
    declared = _declared_flash()
    assert len(declared) >= 4, "board discovery found %d" % len(declared)
    for board in build.BOARDS:
        bid = board["id"]
        assert bid in declared, (
            "the site offers %s, which no firmware/*/board.toml declares as its "
            "`[board] ota` id" % bid)
        _, fl = declared[bid]
        assert int(str(fl["offset"]), 16) == board["offset"], bid
        assert int(fl["baud"]) == board["baud"], bid
        # ...and the image the site publishes is the one the cable flash writes.
        assert str(fl["image"]).split("/")[-1] == board["images"][0], bid


def test_the_reset_is_the_boards_own_declaration():
    """`reset`, `after`, `after_lines` and `rest` are not written in the site
    table: they are read from each board's `[flash]` and `[serial]` blocks, the
    same ones the cable flash and the on-glass driver obey.

    The translation is the only thing this file is allowed to know -- what a
    browser can perform -- and it is written out a second time here so the table
    and the check are two statements rather than one. The failure this closes is
    a premise copied into the page and left behind by the board: the Zero's card
    asserted a TinyUSB CDC id, and drew `no_reset` from it, for a fortnight
    after that board moved to USB-Serial/JTAG."""
    declared = _declared_flash()
    serials = _declared_flash("serial")
    for board in build.BOARDS:
        _, fl = declared[board["id"]]
        _, ser = serials[board["id"]]
        before = str(fl.get("before", "default_reset"))   # esptool's own defaults
        after = str(fl.get("after", "hard_reset"))
        # esptool-js runs three entry modes; a board whose entry it cannot
        # perform is not reset on the way out either.
        reachable = before in ("default_reset", "usb_reset", "no_reset")
        assert board["reset"] == (before if reachable else "no_reset"), board["id"]
        out = reachable and before != "no_reset" and after == "hard_reset"
        assert board["after"] == (after if out else None), board["id"]
        jtag = ser.get("usb") == "303a:1001"
        # esptool's HardReset: RTS asserted with DTR released, 0.1 s through a
        # bridge's EN circuit, 0.2 s either side on USB-Serial/JTAG.
        lines = ("D0|R1|W200|R0|W200" if jtag else "D0|R1|W100|R0") if out else None
        assert board["after_lines"] == lines, board["id"]
        assert board["rest"] == {"dtr": ser["dtr"], "rts": ser["rts"]}, board["id"]
    # The board the 2026-11-11 report was about: its CH343 rests both lines low.
    p4 = {b["id"]: b for b in build.BOARDS}["p4"]
    assert p4["after_lines"] == "D0|R1|W100|R0"
    assert p4["rest"] == {"dtr": False, "rts": False}


def test_the_zero_is_reset_into_the_loader_and_out_of_it():
    """The Zero (#41) shares the Guition's chip and its USB peripheral:
    USB-Serial/JTAG at 303a:1001, which is the PID esptool-js takes its JTAG
    reset path off -- so the page drives this board into the loader and back
    out the same way, and nobody replugs it."""
    zero = {b["id"]: b for b in build.BOARDS}["xiao_zero"]
    assert zero["chip"] == "ESP32-S3"
    assert zero["reset"] == "default_reset"
    assert zero["after"] == "hard_reset"
    assert zero["after_lines"] == build.HARD_RESET_LINES[True]
    assert "plug it back" not in zero["done"] + zero["prep"]
    assert zero["manual"] and "BOOT" in zero["manual"]
    # It IS the cart store -- no card slot -- so its install note cannot
    # borrow a console's "an SD card is not touched", and it updates from its
    # page in a browser.
    note = zero["install"].lower()
    assert "internal storage" in note and "sd card" not in note
    assert "its page in a browser" in zero["self_update"]
    assert "sd card" not in build.KINDS["install"][1].lower()


def test_the_site_offers_every_board_and_only_the_boards():
    """The fetcher, the site's cards and the tree's boards name the same set."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        import fetch_ci_firmware as fetch
        import p4_autotest
    finally:
        sys.path.pop(0)
    assert set(fetch.BOARDS) == {b["id"] for b in build.BOARDS}
    rows = set(p4_autotest.board_dirs())
    # A CARD ON THE SITE IS NOT AUTOMATIC, and a gap is named rather than
    # tolerated. The two directions are not symmetrical: a site card with no
    # board is a page offering an image nothing builds, which is always a
    # bug; a board with no card is one the website cannot flash, which is a
    # missing feature. This set is the second kind, and it is compared
    # EXACTLY -- so an entry has to be deleted the day its card lands (this
    # test says so), and a board that silently loses its card is caught.
    no_site_card = {}
    assert set(fetch.BOARDS) - rows == set(), (
        "the site offers a board the tree does not have: %s"
        % sorted(set(fetch.BOARDS) - rows))
    assert rows - set(fetch.BOARDS) == set(no_site_card), (
        "boards with no site card must be named above, with why -- "
        "unexplained: %s" % sorted((rows - set(fetch.BOARDS)) - set(no_site_card)))


def test_a_beta_board_says_so_and_why(site):
    """A board that is not ready yet carries a `beta` reason: the card shows a
    badge and the reason with its issue linked, and the dropdown marks it. A
    ready board carries no key at all, and shows neither."""
    _, html = site
    betas = [b for b in build.BOARDS if "beta" in b]
    assert betas, "no board is beta any more -- this check has stopped biting"
    for board in build.BOARDS:
        card = re.search(r'<li class="board[^"]*" data-board="%s">(.*?)</li>' % board["id"],
                         html, re.S).group(1)
        option = re.search(r'<option value="%s">(.*?)</option>' % board["id"],
                           html).group(1)
        if "beta" in board:
            assert board["beta"].strip()
            assert '<span class="beta">beta</span>' in card
            assert 'class="betanote"' in card
            for issue in re.findall(r"#(\d+)", board["beta"]):
                assert "/issues/%s" % issue in card
            assert option.endswith("(beta)")
        else:
            assert 'class="beta"' not in card and "betanote" not in card
            assert "(beta)" not in option


def test_the_heros_play_mark_styles_leave_the_flash_button_alone():
    """The hero's play mark and every board's Flash button share the class
    `go`. A bare `.go` rule placed the Flash button absolutely, off its card,
    with no pointer events, so it could be neither seen nor pressed."""
    import re
    src = open(os.path.join(ROOT, "site", "build.py")).read()
    bare = re.findall(r"(?m)^\.go\b[^{]*\{", src)
    assert not bare, bare


@pytest.mark.skipif(not os.environ.get("MOYBYTE_WEB_E2E"),
                    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")
def test_an_address_naming_a_board_and_a_build_picks_them(site):
    """A board with one app slot sends its owner here from its update
    screen (runtime/system/update_ui.py's install_page): the page opens on
    that board's card with that build's kind and channel picked, its lines
    and its download shown."""
    import functools
    import http.server
    import threading
    from playwright.sync_api import sync_playwright
    out, _ = site
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=out)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % httpd.server_address[1]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page()
            page.goto(base + "?board=c3_zero&build=stable_update#flash")
            page.wait_for_function("document.querySelector('.board[data-board=c3_zero] "
                                   ".kinds input:checked')")
            got = page.evaluate("""() => {
              const card = document.querySelector('.board[data-board=c3_zero]');
              const picked = (sel) => (card.querySelector(sel + ' input:checked') || {}).value;
              const shown = [...card.querySelectorAll('.btn.dl[data-kind]')]
                .filter((e) => getComputedStyle(e).display !== 'none')
                .map((e) => e.dataset.kind + '/' + e.dataset.chan);
              return {device: document.getElementById('device').value, hidden: card.hidden,
                      kind: picked('.kinds'), chan: picked('.chan'),
                      others: [...document.querySelectorAll('.boards .board')]
                        .filter((c) => !c.hidden).length, shown: shown};
            }""")
            page.goto(base + "?board=nope&build=x#flash")
            none = page.evaluate("document.getElementById('device').value")
            browser.close()
    finally:
        httpd.shutdown()
    assert got["device"] == "c3_zero" and not got["hidden"] and got["others"] == 1, got
    assert got["kind"] == "update" and got["chan"] in ("stable", None), got
    assert set(got["shown"]) == {"update/stable"}, got
    assert none == "", none


def test_the_first_choice_is_update_or_fresh_install(site):
    """Every card asks first whether to update or to start fresh, as two
    radio cards with neither picked (a page cannot tell what a board runs
    before it connects), each saying what it keeps or erases; the channel is
    a switch under them. Each build's lines are tagged with its kind and
    channel, which the page's CSS shows for the pick with no script, and a
    board with no cable update says it updates itself."""
    out, html = site
    manifest = json.load(open(os.path.join(out, "firmware", "manifest.json")))
    for entry in manifest["boards"]:
        card = html[html.index('data-board="%s"' % entry["id"]):]
        card = card[:card.index("</li>")]
        assert card.index('value="update"') < card.index('value="install"') < card.index('class="btn pri go"')
        assert "checked" not in card[:card.index("</fieldset>")], "a kind is picked for the visitor"
        assert "Keeps its carts, saves, Wi-Fi and password." in card
        assert "Erases everything on it" in card
        kinds = set(b["kind"] for b in entry["builds"])
        assert ('class="fwnote selfup" data-kind="update"' in card) == ("update" not in kinds), entry["id"]
        for b in entry["builds"]:
            assert 'class="btn dl" data-kind="%s" data-chan="%s"' % (b["kind"], b["variant"]) in card
    assert ".board:not(:has(.kinds input:checked)) [data-kind]{display:none}" in html


def test_a_board_that_updates_itself_shows_only_the_note_on_update(site):
    """On a board with no cable update image, Update is the board's own over
    Wi-Fi: picked, the card is the choice and that note, and everything only a
    cable flash uses (the channel, the button and its lines, a different
    version, the reset checkbox, the progress) is `flashonly`, which the CSS
    hides then, with no script. The C3, whose Update is a cable flash, keeps
    them."""
    _, html = site
    rule = ".board.selfup:has(.kinds input[value=update]:checked) .flashonly{display:none}"
    assert rule in html
    for board in build.BOARDS:
        import re
        m = re.search(r'<li class="(board[^"]*)" data-board="%s">(.*?)</li>' % board["id"], html, re.S)
        selfup, card = m.group(1) == "board selfup", m.group(2)
        assert selfup == (not board.get("update")), board["id"]
        for part in ('class="act flashonly"', 'class="older flashonly"',
                     'class="confirm flashonly"', '<div class="flashonly"><p class="state">'):
            assert part in card, (board["id"], part)
        if board["manual"]:
            assert 'class="erase manual flashonly"' in card, board["id"]
        # What stays is the choice and, on Update, the board's own way.
        assert "flashonly" not in card[:card.index('class="kinds"') + 400].split("</fieldset>")[0]
        assert ('class="fwnote selfup" data-kind="update"' in card) == selfup


def test_the_channel_is_a_switch_under_the_choice(tmp_path):
    """With both channels published, a card's channel is a small radio
    switch under the kind cards, its first build's channel picked."""
    src = os.path.join(str(tmp_path), "fw")
    for variant in ("stable", "beta"):
        for board in build.BOARDS:
            folder = os.path.join(src, variant, board["id"])
            os.makedirs(folder)
            for _kind, name in build.downloads(board):
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(bytes(range(256)) * 8 + name.encode())
    out = str(tmp_path / "_site")
    sys.argv = ["build.py", "--out", out, "--no-player", "--firmware", src]
    build.main()
    html = open(os.path.join(out, "index.html"), encoding="utf-8").read()
    card = html[html.index('data-board="c3_zero"'):]
    card = card[:card.index("</li>")]
    assert card.index('class="kinds"') < card.index('class="chan flashonly"')
    assert 'name="chan-c3_zero" value="stable" checked> Latest' in card
    assert 'name="chan-c3_zero" value="beta"> Dev' in card


def test_the_flash_hint_is_two_lines(site):
    _, html = site
    assert '<div class="hint lines">' in html
