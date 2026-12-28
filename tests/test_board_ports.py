"""The host half of the on-glass harness (tools/p4_autotest): which board is on
which port, and what its answers mean.

Port resolution exists because of 2026-08-24: the ttyACM numbers shuffled
between sessions and a measurement run drove the T-Deck believing it was the
P4 -- caught only by the boot log growing an SD card and a trackball. The
mitigation is two layers of DATA (the [serial] usb id narrows, the board's own
`_ota_build.BOARD` settles), and these tests pin the resolution logic and the
declarations.

Reply reading exists because of 2026-08-27: a device exception, a lost reply
and an unparseable value all came back from `pyval` as the same None, so a
board saying `NameError` in plain words once per command was read for a
fortnight as a flaky serial upload. These run the reader against a fake board
-- including one that interleaves the unsolicited output a real one prints --
with no hardware on the desk.
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import p4_autotest  # noqa: E402

P4 = os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b")
TDECK = os.path.join(ROOT, "firmware", "lilygo_t_deck_plus_mainline")
GUITION = os.path.join(ROOT, "firmware", "guition_jc3248w535")
GUITION_P4 = os.path.join(ROOT, "firmware", "guition_jc8012p4a1c")


# -- the declarations are data, and their SHAPE is part of the contract ------


def test_every_flashable_board_declares_a_usb_id():
    import re
    for d in (P4, TDECK, GUITION, GUITION_P4):
        usb = p4_autotest.declared_serial(d)["usb"]
        assert usb and re.match(r"^[0-9a-f]{4}:[0-9a-f]{4}$", usb), (d, usb)


def test_the_s3_twins_share_an_id_and_the_p4_does_not():
    """The AMBIGUITY IS A FACT, not a bug: both S3s enumerate as the SoC's own
    USB-Serial/JTAG, so usb id alone cannot split them -- which is exactly why
    find_port probes identities there and why verify_board() exists at all."""
    p4 = p4_autotest.declared_serial(P4)["usb"]
    td = p4_autotest.declared_serial(TDECK)["usb"]
    gu = p4_autotest.declared_serial(GUITION)["usb"]
    assert td == gu
    assert p4 != td
    # The Guition P4 is the P4 that DOES share it: its USB-C goes straight to
    # the SoC's USB-Serial/JTAG, no CH343 -- so it joins the S3 twins'
    # ambiguity, and its board.toml declares attach_only for the same reason.
    gp4 = p4_autotest.declared_serial(GUITION_P4)
    assert gp4["usb"] == td
    assert gp4["attach_only"] is True


def test_declared_board_ids_are_the_ota_names():
    assert p4_autotest.declared_board_id(P4) == "p4"
    assert p4_autotest.declared_board_id(TDECK) == "tdeck"
    assert p4_autotest.declared_board_id(GUITION) == "guition_s3"
    assert p4_autotest.declared_board_id(GUITION_P4) == "guition_p4"


# -- usb_id_of walks sysfs ---------------------------------------------------


def test_usb_id_of_reads_a_fake_sysfs_tree(tmp_path):
    dev = tmp_path / "usbdev"
    dev.mkdir()
    (dev / "idVendor").write_text("1A86\n")     # case + newline are real-world
    (dev / "idProduct").write_text("55d3\n")
    iface = dev / "1-2:1.0"
    iface.mkdir()
    tty = tmp_path / "class_tty" / "ttyACM7"
    tty.mkdir(parents=True)
    (tty / "device").symlink_to(iface)
    got = p4_autotest.usb_id_of("/dev/ttyACM7", sys_tty=str(tmp_path / "class_tty"))
    assert got == "1a86:55d3"


def test_usb_id_of_answers_none_off_linux_or_for_non_usb(tmp_path):
    assert p4_autotest.usb_id_of("/dev/ttyACM9",
                                 sys_tty=str(tmp_path / "nope")) is None


# -- find_port resolution ----------------------------------------------------


def _usb_map(m):
    return lambda p: m.get(p)


# No port's serial number is known: these tests are about the usb id and the
# probe, and must not read this machine's real ports or its learned map.
NO_SERIALS = dict(serial_of=lambda p: None, owners={})


def test_a_unique_usb_match_resolves_without_probing():
    got = p4_autotest.find_port(
        P4, **NO_SERIALS,
        ports=["/dev/ttyACM0", "/dev/ttyACM3"],
        usb_of=_usb_map({"/dev/ttyACM0": "303a:1001",
                         "/dev/ttyACM3": "1a86:55d3"}),
        prober=lambda p: pytest.fail("must not probe a unique match"))
    assert got == "/dev/ttyACM3"


def test_no_match_names_every_port_it_saw():
    with pytest.raises(RuntimeError) as e:
        p4_autotest.find_port(
            P4, **NO_SERIALS,
            ports=["/dev/ttyACM0"],
            usb_of=_usb_map({"/dev/ttyACM0": "303a:1001"}))
    assert "1a86:55d3" in str(e.value) and "/dev/ttyACM0" in str(e.value)


def test_twins_are_split_by_asking_each_board():
    answers = {"/dev/ttyACM1": "guition_s3", "/dev/ttyACM2": "tdeck"}
    got = p4_autotest.find_port(
        TDECK, **NO_SERIALS,
        ports=["/dev/ttyACM1", "/dev/ttyACM2"],
        usb_of=_usb_map({"/dev/ttyACM1": "303a:1001",
                         "/dev/ttyACM2": "303a:1001"}),
        prober=lambda p: answers[p])
    assert got == "/dev/ttyACM2"


def test_twins_with_no_matching_answer_refuse_with_the_picture():
    with pytest.raises(RuntimeError) as e:
        p4_autotest.find_port(
            TDECK, **NO_SERIALS,
            ports=["/dev/ttyACM1", "/dev/ttyACM2"],
            usb_of=_usb_map({"/dev/ttyACM1": "303a:1001",
                             "/dev/ttyACM2": "303a:1001"}),
            prober=lambda p: None)
    assert "tdeck" in str(e.value)


def test_a_non_attach_board_never_probes_bystanders():
    """Probing means OPENING, and opening a CH343 reboots its board -- a
    resolver must not reboot boards it is merely ruling out. Two CH343s is
    therefore a refusal, not a probe."""
    with pytest.raises(RuntimeError) as e:
        p4_autotest.find_port(
            P4, **NO_SERIALS,
            ports=["/dev/ttyACM3", "/dev/ttyACM5"],
            usb_of=_usb_map({"/dev/ttyACM3": "1a86:55d3",
                             "/dev/ttyACM5": "1a86:55d3"}),
            prober=lambda p: pytest.fail("probed a non-attach board"))
    assert "--port" in str(e.value)


def test_a_lone_twin_is_still_interrogated():
    """One 303a:1001 on the bus does NOT mean it is the board asked for --
    with the other S3 unplugged, the survivor 'uniquely' matches both names.
    Observed live 2026-08-24: the Guition resolved to the T-Deck's port."""
    with pytest.raises(RuntimeError) as e:
        p4_autotest.find_port(
            GUITION, **NO_SERIALS,
            ports=["/dev/ttyACM1"],
            usb_of=_usb_map({"/dev/ttyACM1": "303a:1001"}),
            prober=lambda p: "tdeck")
    assert "tdeck" in str(e.value) and "guition_s3" in str(e.value)


def test_a_lone_silent_twin_is_accepted_for_downstream_verify():
    """A board that does not answer might be wedged or mid-boot; find_port
    hands it over and P4Board.verify_board() is the second gate."""
    got = p4_autotest.find_port(
        GUITION, **NO_SERIALS,
        ports=["/dev/ttyACM1"],
        usb_of=_usb_map({"/dev/ttyACM1": "303a:1001"}),
        prober=lambda p: None)
    assert got == "/dev/ttyACM1"


def test_a_port_another_board_owns_is_never_probed():
    """The Zero shares 303a:1001 and has no dev channel: a probe is a stray
    line on its bare REPL. Its serial number is in its board.toml, so a twin
    search rules it out without opening it."""
    answers = {"/dev/ttyACM2": "tdeck"}
    got = p4_autotest.find_port(
        TDECK, ports=["/dev/ttyACM0", "/dev/ttyACM2"],
        usb_of=_usb_map({"/dev/ttyACM0": "303a:1001",
                         "/dev/ttyACM2": "303a:1001"}),
        serial_of={"/dev/ttyACM0": "ZERO-SN", "/dev/ttyACM2": None}.get,
        owners={"ZERO-SN": "xiao_zero"},
        prober=lambda p: answers[p])
    assert got == "/dev/ttyACM2"


def test_a_port_whose_serial_names_this_board_needs_no_probe():
    got = p4_autotest.find_port(
        TDECK, ports=["/dev/ttyACM1", "/dev/ttyACM2"],
        usb_of=_usb_map({"/dev/ttyACM1": "303a:1001",
                         "/dev/ttyACM2": "303a:1001"}),
        serial_of={"/dev/ttyACM1": "S3-SN", "/dev/ttyACM2": "TD-SN"}.get,
        owners={"S3-SN": "guition_s3", "TD-SN": "tdeck"},
        prober=lambda p: pytest.fail("probed a port its serial settles"))
    assert got == "/dev/ttyACM2"


def test_the_owners_are_this_machines_learned_map(tmp_path, monkeypatch):
    """No board file names a unit: which serial is which board is read from
    the learned map alone."""
    path = tmp_path / "boards.json"
    path.write_text('{"02:00:00:00:00:0A": "xiao_zero"}')
    monkeypatch.setenv("MOYBYTE_BOARDS_FILE", str(path))
    zero = p4_autotest.board_dirs()["xiao_zero"]
    got = p4_autotest.find_port(
        zero, ports=["/dev/ttyACM0", "/dev/ttyACM1"],
        usb_of=_usb_map({"/dev/ttyACM0": "303a:1001", "/dev/ttyACM1": "303a:1001"}),
        serial_of={"/dev/ttyACM0": "02:00:00:00:00:0B",
                   "/dev/ttyACM1": "02:00:00:00:00:0A"}.get,
        prober=lambda p: pytest.fail("probed a port its serial settles"))
    assert got == "/dev/ttyACM1"


# -- reading replies off a noisy wire ----------------------------------------


class _FakeBoard:
    """A board that answers one line per command it receives -- and prints the
    unsolicited lines a real one does while it does (PERF at every diag tick,
    the BLE keyboard's background scan retry). Implements the four members the
    driver touches: read/write/flush/close."""

    def __init__(self, answers, noise=()):
        self.port = "/dev/fake"
        self._answers = list(answers)
        self._noise = list(noise)
        self._out = b""
        self._partial = b""
        self.sent = []

    def write(self, data):
        self._partial += data          # the writer PACES, so a line arrives in
        while b"\n" in self._partial:  # slices; only a newline is a command
            cmd, self._partial = self._partial.split(b"\n", 1)
            self.sent.append(cmd.decode())
            for line in self._noise:
                self._out += line.encode() + b"\r\n"
            if self._answers:
                self._out += self._answers.pop(0).encode() + b"\r\n"
        return len(data)

    def flush(self):
        pass

    def read(self, n):
        out, self._out = self._out[:n], self._out[n:]
        return out

    def close(self):
        pass


class _RunningBoard(_FakeBoard):
    """A board that runs each `py` line on a console `ws`, as the device does."""

    def __init__(self, ws):
        super().__init__(())
        self.ws = ws

    def write(self, data):
        n = len(self.sent)
        super().write(data)
        for cmd in self.sent[n:]:
            code = cmd.partition("py ")[2]
            env = {"ws": self.ws}
            try:
                try:
                    said = "PY %r" % (eval(code, env),)
                except SyntaxError:
                    exec(code, env)
                    said = "PY ok"
            except Exception as exc:                 # noqa: BLE001 -- the board's own answer
                said = "PY ERR %s: %s" % (type(exc).__name__, exc)
            self._out += said.encode() + b"\r\n"
        return len(data)


@pytest.mark.parametrize("left", [None, {}, {"kept": 7}, {"ws": "another", "kept": 7}])
def test_an_upload_has_ws_and_wm_whoever_made_its_namespace(left):
    """A script that left `ws._g` without `ws` in it cost a pass 25 checks."""
    class Console:
        wm = "the wm"
    ws = Console()
    if left is not None:
        ws._g = left
    board = p4_autotest.P4Board(None, ser=_RunningBoard(ws))
    assert board.pyexec("a = ws\nb = wm\n", strict=True) is True
    assert ws._g["a"] is ws and ws._g["b"] == "the wm"
    assert left is None or not left or ws._g is left and left["kept"] == 7
    assert board.pyexec("c = a\n" + "d = b\n", strict=True) is True      # one namespace


def _driver(answers, noise=()):
    fake = _FakeBoard(answers, noise)
    return p4_autotest.P4Board(None, ser=fake), fake


NOISE = ("Moybyte BLE keyboard: scanning",
         "PERF cart=- fps=0/62 net=- busy=3ms draw=33 flush=1 logic=0 "
         "render=0 chrome=33 wmr=28 wmw=1 wms=0 ppa=0/0/0/0/0 fence_ms=0.0 "
         "gfence_ms=0.0 home=-")


def test_perf_lines_sees_a_sample_that_came_through_the_diag_ring():
    """#206 item 2. This filter was `startswith("PERF ")`, and the T-Deck rings
    every sample -- so that board's stamped lines were dropped by the harness
    AND by tools/p4_perf.py, which is why the board whose fps most needed
    measuring was invisible to the tool that measures it. Everything else the
    ring prints must still be noise."""
    board, _ = _driver([])
    ringed = "Moybyte 2698583 " + NOISE[1]          # how the T-Deck says it
    board.lines.extend([NOISE[0], NOISE[1], ringed,
                        "Moybyte 123 LOOP skip=0 n=188 frame=3.5"])
    assert board.perf_lines() == [NOISE[1], ringed]


def test_unsolicited_lines_do_not_swallow_a_reply():
    """Both of these really do land mid-exchange on a diag-enabled board (wire
    capture, 2026-08-27). A reply is found by what it SAYS, not by arriving
    alone."""
    board, _ = _driver(["PY 256"], noise=NOISE)
    assert board.pyval("len(x)") == 256
    assert board.last_error is None


@pytest.mark.parametrize("said, value", [
    ("(1, -2.5, None, True, 'a')", (1, -2.5, None, True, "a")), ("{'a': [b'\\x00']}", {"a": [b"\0"]}),
    ("bytearray(b'\\x01\\x02')", bytearray(b"\1\2"))])
def test_a_reply_is_read_as_a_value(said, value):
    board, _ = _driver(["PY " + said])
    assert board.pyval("x", strict=True) == value


def test_a_reply_never_runs_on_this_pc(tmp_path):
    """A console over the network answers too, and one somebody else took
    over must not reach the PC that asks it."""
    hit = tmp_path / "hit"
    for said in ("__import__('os').mkdir(%r)", "bytearray(__import__('os').mkdir(%r))"):
        board, _ = _driver(["PY " + said % str(hit)])
        assert board.pyval("ws.frames") is None
        assert "unparseable" in board.last_error
    assert not hit.exists()


def test_a_device_exception_arrives_in_the_devices_own_words():
    """The wire carried `NameError: name 'verify_sig' isn't defined` once per
    command for a fortnight and the harness threw the text away, so every
    assertion downstream read `assert None is False` and named nothing."""
    board, _ = _driver(["PY ERR NameError: name 'verify_sig' isn't defined"])
    assert board.pyval("_verify_manifest(M, K)") is None
    assert "verify_sig" in board.last_error

    board, _ = _driver(["PY ERR NameError: name 'verify_sig' isn't defined"])
    with pytest.raises(p4_autotest.DeviceError) as e:
        board.pyval("_verify_manifest(M, K)", strict=True)
    assert "verify_sig" in str(e.value)


def test_a_silent_board_is_not_the_same_answer_as_a_raising_one():
    """Three outcomes, three messages: the point of the error channel is that
    'the board raised' and 'the board said nothing' stop being one None."""
    board, _ = _driver([], noise=NOISE)          # answers nothing at all
    assert board.pyval("ws.frames", timeout=0.05) is None
    assert "no reply" in board.last_error
    with pytest.raises(p4_autotest.DeviceError):
        board.pyval("ws.frames", timeout=0.05, strict=True)


def test_a_chunked_upload_survives_the_same_noise():
    """The multi-line path is the one the OTA-verifier test drives, and the one
    that was blamed. Four round trips: the two setup lines, one chunk, the
    exec."""
    board, fake = _driver(["PY 1", "PY ok", "PY 1", "PY None"], noise=NOISE)
    assert board.pyexec("a = 1\nb = a + 1\n") is True
    assert board.last_error is None
    assert sum(1 for s in fake.sent if "ws._up.__setitem__" in s) == 1


def test_a_rejected_chunk_names_the_chunk():
    """A corrupted upload IS the failure this was misdiagnosed as, so when it
    does happen it has to say which chunk and what the board said. The chunk
    is stored once more first, and the board refuses that too."""
    board, _ = _driver(["PY 1", "PY ok", "PY ERR SyntaxError: invalid syntax",
                        "PY ERR SyntaxError: invalid syntax"])
    assert board.pyexec("a = 1\nb = a + 1\n") is False
    assert "chunk 0" in board.last_error and "SyntaxError" in board.last_error


def test_a_rejected_upload_setup_is_sent_again():
    """A dropped byte turns `setattr(ws, '_up', {})` into a line the board
    rejects; uploading on would fail every chunk store with `no attribute
    '_up'`, the false failure two Waveshare P4 passes showed on 2026-10-26."""
    board, fake = _driver(["PY ERR SyntaxError: invalid syntax", "PY 1", "PY ok",
                           "PY 1", "PY None"])
    assert board.pyexec("a = 1\nb = a + 1\n") is True
    assert sum(1 for s in fake.sent if "setattr(ws, '_up'" in s) == 2


def test_a_setup_the_board_never_takes_fails_and_says_so():
    board, _ = _driver(["PY ERR SyntaxError: invalid syntax"] * 3)
    assert board.pyexec("a = 1\nb = a + 1\n") is False
    assert "upload setup failed" in board.last_error


def test_a_corrupted_chunk_is_stored_again():
    board, fake = _driver(["PY 1", "PY ok", "PY ERR SyntaxError: invalid syntax",
                           "PY 1", "PY None"])
    assert board.pyexec("a = 1\nb = a + 1\n") is True
    assert sum(1 for s in fake.sent if "ws._up.__setitem__" in s) == 2


def test_an_exec_the_board_resets_under_is_not_resent():
    """A snippet that trips the task watchdog resets the board; resent, the
    exec reached the fresh console, which has no `_up`, and the suite read
    "no attribute '_up'" (the quiet-collect test's fill, 2026-10-27)."""
    crash = ("E (486556) task_wdt: Task watchdog got triggered.\n"
             "Rebooting...\nESP-ROM:esp32p4-eco2-20240710\nMoybyte P4 boot")
    board, fake = _driver(["PY 1", "PY ok", "PY 1", crash, "PY ERR AttributeError"])
    assert board.pyexec("a = 1\nb = a + 1\n", timeout=0.3) is False
    assert sum(1 for s in fake.sent if s.startswith("py exec(")) == 1
    assert board.last_error.startswith("the board reset: E (486556) task_wdt")


# -- every tool that drives a board asks WHICH board ---------------------------
#
# Ten of them defaulted --port to /dev/ttyACM0 and built the driver with no
# board_dir, i.e. on the Waveshare P4's both-lines-low discipline. The other
# four boards share usb id 303a:1001 and the ttyACM numbers shuffle across
# replugs, so that default eventually points at one of them -- where the same
# open is a CHIP RESET and the board then answers nothing under the handle,
# forever. `add_board_args` /
# `board_from_args` (tools/p4_autotest.py) are the one shape; this is the guard
# that keeps the next tool from growing its own.

def _board_driving_tools():
    import glob
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "tools", "*.py"))):
        src = open(path, encoding="utf-8").read()
        if "P4Board(" in src or "board_from_args(" in src:
            out.append((os.path.basename(path), src))
    assert len(out) >= 10, "the sweep found almost nothing -- it stopped working"
    return out


def test_no_tool_hardcodes_a_serial_port_default():
    bad = [name for name, src in _board_driving_tools()
           if 'default="/dev/ttyACM' in src or "default='/dev/ttyACM" in src]
    assert not bad, ("these default --port to one ttyACM node: %s -- the "
                     "numbers shuffle, and the wrong board's open resets it"
                     % ", ".join(bad))


def test_every_board_driving_tool_takes_a_board():
    # p4_autotest's own standalone tour is the P4's, and board_flash names its
    # board positionally (it takes a board DIRECTORY, not an ota id).
    exempt = {"p4_autotest.py", "board_flash.py"}
    bad = []
    for name, src in _board_driving_tools():
        if name in exempt or "argparse" not in src:
            continue
        if "add_board_args(" not in src and '"--board"' not in src:
            bad.append(name)
    assert not bad, ("these drive a board without asking which: %s -- use "
                     "p4_autotest.add_board_args/board_from_args"
                     % ", ".join(bad))
