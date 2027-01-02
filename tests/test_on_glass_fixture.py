"""The shared on-glass fixture, driven with no board on the desk (#206 item 3).

`tests/on_glass.py`'s `session()` is now the ONE place all three hardware
suites decide whether a board is RESET or merely ATTACHED to -- and every one
of those suites is env-gated, so CI never executes a line of it. That is the
shape this repo keeps paying for: a mechanism promoted into one body with
nothing executable guarding it. This is the guard.

The board is a FAKE. `session()` resolves `P4Board` through `p4_autotest` at
call time, so a stand-in can record the call order and the branch is provable
on a host with nothing plugged in. What this cannot prove is that a console
answers on the far side; that is each board's own on-glass suite, and those
stay the gate.
"""

import ast
import json
import os
import re
import subprocess
import sys
import time

import pytest

import glass_over
import on_glass
import push_cart
from on_glass import ROOT

# on_glass puts ROOT/"tools" on sys.path -- that is its job, not this file's.
import p4_autotest

TDECK = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
GUITION = ROOT / "firmware" / "guition_jc3248w535"
P4 = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"


class _FakeBoard:
    """Records the call order `session()` drives a board through.

    Only the surface `session()` touches. `reset()` is the dangerous verb, so
    `reset_is_damage` makes it RAISE rather than record -- see the attach-only
    test for why recording it would not be enough."""

    def __init__(self, port, board_dir=None, attach_only=True,
                 expect_board="tdeck", state_reply="STATE {}",
                 reset_is_damage=False, store=("celeste.moy", "doom.moy"),
                 marked=(), at_rest=None, py=None, consent=None,
                 recorded=(), where=("/sd/moybyte/carts", 1946119, 848138026), kept=None, edited=()):
        self.at_rest = {} if at_rest is None else at_rest
        # the consent records: the store's row, and the console's in RAM
        self.row = {"moybyte.notes": {"perms": ["prefs"], "off": []}} if consent is None \
            else consent
        self.ram = json.loads(json.dumps(self.row))
        self.g = {}
        self.py = {"py ws.frame_state.frames_drawn": "PY 5",
                   "py boot.done": "PY True"} if py is None else py
        self.store = list(store)
        self.marked = set(marked)
        self.kept, self.edited = dict(kept or {}), edited      # {folder: why it stays}, those with a journal
        self.deleted = []
        self.recorded = list(recorded)
        self.where = where                    # push_cart.STORE_ID's answer
        self.port = port
        self.board_dir = board_dir
        self.attach_only = attach_only
        self.expect_board = expect_board
        self.calls = []
        self._state_reply = state_reply
        self._reset_is_damage = reset_is_damage

    def drain(self, secs):
        self.calls.append(("drain", secs))

    def cmd(self, text, **kw):
        self.calls.append(("cmd", text))
        if text in self.py:
            return self.py[text]
        return self._state_reply if text == "state" else "REMOTE"

    def state(self, timeout=8.0, keys=None):
        self.calls.append(("state",))
        return dict(self.at_rest)

    def reset(self):
        if self._reset_is_damage:
            raise AssertionError(
                "session() RESET a board that declares attach_only -- on a "
                "SoC-USB board that strands the handle")
        # The real reset() waits for the boot banner and verifies identity.
        self.calls.append(("reset",))
        self.calls.append(("verify_board",))

    def verify_board(self):
        self.calls.append(("verify_board",))

    def pyexec(self, code, timeout=30.0, strict=False):
        self.calls.append(("pyexec",))
        if code.startswith("_consent_back = "):
            self.g["_consent_back"] = ast.literal_eval(code.split(" = ", 1)[1])
        return True

    def pyval(self, expr, timeout=30.0, strict=False):
        """The store helpers `session()` calls (push_cart.STORE), answered from
        a list of folders: `_folders` lists them with the marked judged free
        to go, `_remove` removes the ones it names that are (any with no
        marks), `_mark` marks one; and push_cart.install's own asks. The
        judge itself is the board's code, run in the tests over `_console`."""
        if on_glass.SCREEN in expr:           # no killed check left the screen turned
            return None
        self.calls.append(("pyval", timeout))
        if "_pc_ran" in expr:                 # push_cart.install's ask and note
            return 1 if "append" in expr else False
        if expr == "__import__('gc').collect() or 1":   # ...and its collect first
            return 1
        if expr == push_cart.CONSENT_UNREAD:
            return 0
        if expr == push_cart.CONSENT_READ:
            text = None if self.row is None else json.dumps(self.row)
            return (text, json.loads(json.dumps(self.ram)),
                    json.loads(json.dumps(self.row or {})))
        if expr.endswith("ws.consent.reload())[1]"):
            self.calls.append(("consent written",))
            self.row = (json.loads(self.g["_consent_back"]) if "set_text" in expr
                        else None)
            self.ram = json.loads(json.dumps(self.row or {}))
            return []
        if "ws.system.get('web')" in expr:   # at_the_start's browser console check
            return False
        if expr == push_cart.STORE_ID:
            return self.where
        if expr == "str(ws.carts_root)":
            return self.where[0]
        if expr.startswith("ws._g['_folders']"):
            return [[f, self.kept.get(f, "" if f in self.marked else None)] for f in sorted(self.store)]
        arg = ast.literal_eval(re.search(r"\]\((.*)\)$", expr).group(1))
        if expr.startswith("ws._g['_remove']"):
            named, marks, _by = arg
            off = [f for f in named if f in self.store and (
                marks is None or (f in self.marked and f not in self.recorded))]
            self.deleted += off
            self.store = [f for f in self.store if f not in off]
            self.marked -= set(off)
            return off, [[f, "its mark names no folder"] for f in named if f in self.store and f not in off]
        if expr.startswith("ws._g['_mark']"):
            path, _mark, said = arg
            assert path.endswith("/" + said["folder"]) and said["by"] == os.environ[push_cart.SUITE]
            self.marked.add(said["folder"])
            return 1
        if expr.startswith("ws._g['_ls']"):
            return ["journal"] if arg.rsplit("/", 1)[-1] in self.edited else ["main.py"]
        raise AssertionError("an expression session() does not send: %r" % expr)

    def close(self):
        self.calls.append(("close",))


def _no_shelf(calls):
    return [c for c in calls if c[0] not in ("pyval", "pyexec")]


def _install(monkeypatch, **kw):
    """Point `session()` at a fake board; returns the list it builds into."""
    made = []

    def factory(port, board_dir=None):
        made.append(_FakeBoard(port, board_dir, **kw))
        return made[-1]

    monkeypatch.setattr(p4_autotest, "P4Board", factory)
    return made


def test_an_attach_only_board_is_probed_in_order_and_never_reset(monkeypatch):
    """The two S3 boards' path, asserted as an ORDER because every step earns
    its place: drain what is mid-flight, ask `state` (is a desktop even
    running?), then verify WHICH board answered -- both S3s share usb id
    303a:1001, so an answer alone proves only that SOME console is listening."""
    made = _install(monkeypatch, attach_only=True)
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        pass
    assert b is made[0]
    assert _no_shelf(b.calls) == [("drain", 0.8), ("cmd", "state"),
                                  ("verify_board",), ("cmd", "py ws.frame_state.frames_drawn"), ("cmd", "py boot.done"), ("state",), ("close",)]
    assert b.board_dir == TDECK, "the suite's own board.toml is what was read"


def test_a_board_that_declares_attach_only_is_never_reset(monkeypatch):
    """THE failure this guard exists for, and the reason the fake FAILS on
    reset instead of recording it.

    `reset()` pulses RTS. On a board whose USB serial is on the SoC that
    re-enumerates the device under the open handle and every read afterwards
    returns nothing, forever -- indistinguishable from a dead board, and it has
    cost this project whole sessions of "the board is silent". The driver
    refuses it too (`P4Board.reset()`, pinned by test_board_toml); this pins
    that `session()` never asks."""
    for board_dir in (TDECK, GUITION):
        assert p4_autotest.declared_serial(board_dir)["attach_only"] is True, (
            "%s stopped declaring attach_only -- this test would be guarding a "
            "board that does not exist" % board_dir.name)
        made = _install(monkeypatch, attach_only=True, reset_is_damage=True)
        with on_glass.session("/dev/ttyACM2", board_dir=board_dir):
            pass
        assert ("reset",) not in made[0].calls


def test_the_reset_capable_board_is_reset_and_never_probed_for_state(monkeypatch):
    """The P4's CH343 is an external USB-UART that survives a chip reset, so
    its suite resets and takes a known-fresh desktop. `reset()` waits for the
    boot banner and verifies identity itself, so a `state` probe here would be
    asking a question already answered -- and would answer it against a board
    that is still booting."""
    assert p4_autotest.declared_serial(P4)["attach_only"] is False
    made = _install(monkeypatch, attach_only=False, expect_board="p4")
    with on_glass.session("/dev/ttyACM3", board_dir=P4) as b:
        b.cmd("diag 1")                     # what the P4 suite does with it
    assert b is made[0]
    assert _no_shelf(b.calls) == [("reset",), ("verify_board",), ("cmd", "py ws.frame_state.frames_drawn"), ("cmd", "py boot.done"), ("state",),
                                  ("cmd", "diag 1"), ("close",)]


def test_a_silent_attach_only_board_raises_and_still_closes(monkeypatch):
    """No `state` reply is the ordinary "the desktop is not running" case and
    has to SAY so, naming the board and the port. It must also not leak the
    handle: a port left open reads as a busy port on the next attempt, which
    is a second, different-looking fault."""
    made = _install(monkeypatch, attach_only=True, expect_board="guition_s3",
                    state_reply=None)
    with pytest.raises(RuntimeError) as exc:
        with on_glass.session("/dev/ttyACM1", board_dir=GUITION):
            raise AssertionError("a silent board yielded a session")
    assert "guition_s3 did not answer `state`" in str(exc.value)
    assert "/dev/ttyACM1" in str(exc.value)
    assert "it does not reset" in str(exc.value)
    assert made[0].calls[-1] == ("close",), "the port leaked on a silent board"


@pytest.mark.parametrize("kw, says", [
    ({"py": {}}, "REMOTE"),
    ({"py": {"py ws.frame_state.frames_drawn": "PY 0", "py boot.done": "PY True"}}, "PY 0"),
    ({"py": {"py ws.frame_state.frames_drawn": "PY 5", "py boot.done": "PY False"}},
     "PY False"),
    ({"at_rest": {"desk": False}}, "not at the desk"),
    ({"at_rest": {"desk": True, "order": ["settings"]}}, "not at the desk"),
])
def test_a_session_starts_only_on_a_live_console_at_its_desk(monkeypatch, kw, says):
    """The `py` probe reaches the live console, whose frames have moved, and
    a windowed board is at its desk with no window open, before any test;
    a board that is not says so and the port is closed."""
    import board as tool
    monkeypatch.setattr(tool, "cmd_desk", lambda b, a: b.calls.append(("desk",)))
    made = _install(monkeypatch, attach_only=False, expect_board="p4", **kw)
    with pytest.raises(AssertionError) as exc:
        with on_glass.session("/dev/ttyACM3", board_dir=P4):
            raise RuntimeError("a session began on a console not at its start")
    assert says in str(exc.value)
    assert made[0].calls.count(("desk",)) == ("at_rest" in kw), "taken to its desk once"
    assert made[0].calls[-1] == ("close",)


def test_a_console_that_starts_in_an_app_is_taken_to_its_desk_and_the_session_begins(monkeypatch):
    """The kitchen's console on 30 December, with a page open at its start."""
    import board as tool
    monkeypatch.setattr(glass_over.RUN, "brought", [])
    monkeypatch.setattr(tool, "cmd_desk", lambda b, a: b.at_rest.update(order=[], stack=["launcher", "desk"]))
    _install(monkeypatch, attach_only=False, expect_board="p4",
             at_rest={"stack": ["launcher", "desk", "desktop"], "desk": True, "order": ["desktop"]})
    with on_glass.session("/dev/ttyACM3", board_dir=P4):
        assert len(glass_over.RUN.brought) == 1 and "desktop" in glass_over.RUN.brought[0]


def test_a_failure_inside_the_suite_still_closes_the_port(monkeypatch):
    """The fixture is module-scoped, so it holds the port for a whole suite. A
    close skipped on the failure path would make the NEXT run fail at the open,
    reporting the wrong thing about a healthy board."""
    made = _install(monkeypatch, attach_only=True)
    with pytest.raises(ValueError):
        with on_glass.session("/dev/ttyACM2", board_dir=TDECK):
            raise ValueError("a test blew up")
    assert made[0].calls[-1] == ("close",)


def test_the_suite_goes_through_the_shared_session():
    """The other half. A guard on `session()` is worth nothing if a suite
    hand-rolls its fixture again -- which is exactly what the per-board
    suites did until #206, each with its own copy of the line state and the
    never-reset rule. The one suite's console board is the conftest's
    session; only the Zeros' checks, which reach a board with no dev channel
    over its REPL, build the driver themselves (test_web.py's Zero)."""
    glass = ROOT / "tests" / "glass"
    assert "on_glass.session(" in (glass / "conftest.py").read_text(encoding="utf-8")
    for f in sorted(glass.rglob("*.py")):
        if f.name == "test_web.py":
            continue
        assert "P4Board(" not in f.read_text(encoding="utf-8"), (
            "%s builds the driver itself again -- the attach/reset decision "
            "has left the one place that is guarded" % f)


def _push(b, *folders):
    """`folders` on the fake's store as a suite's push makes them."""
    b.store += folders
    b.marked |= set(folders)


def test_the_store_is_given_back_with_only_the_pushed_folders_removed(monkeypatch):
    """What a suite pushed goes; every other folder stays, there at the start
    or not, and one that appeared is named."""
    made = _install(monkeypatch, attach_only=True)
    pushed = ["wasm_tampered.moy", "wasm_hello", "custom.moy"] + [
        "local.ring_py%d.moy" % i for i in range(9)]
    with pytest.warns(UserWarning, match=r"so they stay .*\['moymesh.moy'\]"):
        with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
            _push(b, *pushed)
            b.store.append("moymesh.moy")
    assert sorted(b.store) == ["celeste.moy", "doom.moy", "moymesh.moy"]
    assert sorted(b.deleted) == sorted(pushed)
    assert made[0].calls[-1] == ("close",)


def test_a_card_that_missed_the_start_and_came_back_keeps_every_cart(monkeypatch):
    """2026-12-26, a T-Deck: its card missed the start before a session, which
    listed the internal store's carts; the next start had the card's, and the
    session took the fourteen it had not listed for its own, a mesh cart with
    its keys among them. Nothing of the card's goes now, nor does a consent
    record of the one store reach the other."""
    card = ["doom.moy", "local.new_cart.moy", "moybyte.star_catcher.moy", "moymesh.moy"]
    _install(monkeypatch, attach_only=True, store=("moybyte.star_catcher.moy",),
             where=("/moy/carts",))
    with pytest.warns(UserWarning) as said:
        with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
            _push(b, "stuck_lua.moy")
            monkeypatch.setattr(on_glass, "at_the_start", lambda board, window=False: None)
            b.attach_only = False                       # its reset is the fake's own
            b.where = ("/sd/moybyte/carts", 1946119, 848138026)
            b.store, b.marked = list(card), set()
            b.row = b.ram = {"moymesh": {"perms": ["radio"], "off": []}}
            with pytest.raises(AssertionError, match="did the card miss the start"):
                on_glass.reboot(b, TDECK)
    assert b.store == card and b.deleted == []
    assert b.row == b.ram == {"moymesh": {"perms": ["radio"], "off": []}}
    assert ("consent written",) not in b.calls
    assert "ends on another store" in " ".join(str(w.message) for w in said)


def _console(root, monkeypatch, installed=()):
    """push_cart's own board code over the folder `root`, the console's
    removal a plain one: (its functions, the folders it removed)."""
    import shutil
    import types
    from runtime import pkg, shell_servers
    from runtime.carts import cart_index
    gone = []

    def removed(_inst, *folders):
        for f in folders:
            shutil.rmtree(os.path.join(root, f))
            gone.append(f)
        return ()
    monkeypatch.setattr(pkg, "removed", removed)
    monkeypatch.setattr(pkg, "through", lambda steps: steps)
    monkeypatch.setattr(shell_servers, "ShellInstall", lambda ws: None)
    monkeypatch.setattr(cart_index, "load_record", lambda r: dict.fromkeys(installed, {}))
    for name, mod in (("pkg", pkg), ("shell_servers", shell_servers), ("cart_index", cart_index)):
        monkeypatch.setitem(sys.modules, name, mod)
    g = {"ws": types.SimpleNamespace(carts_root=str(root), _g={})}
    exec(push_cart.HELPERS + push_cart.STORE, g)
    return g, gone


def test_the_board_itself_refuses_a_folder_no_push_made(tmp_path, monkeypatch):
    """The judge is the board, as it removes: names from a list taken on one
    store take nothing off another whose folders of those names are the
    owner's, nor a pushed folder a person has installed over since."""
    internal, card = tmp_path / "moy", tmp_path / "sd"
    for d in (internal, card):
        (d / "moybyte.star_catcher.moy").mkdir(parents=True)
    for f in ("doom.moy", "partypack.moy", "moymesh.moy"):
        (card / f).mkdir()
    monkeypatch.setenv(push_cart.SUITE, "this")
    make = lambda g, at, f: g["_make"](str(at / f), push_cart.MARK, push_cart.said(f))  # noqa: E731
    marks = (push_cart.MARK,)
    g, gone = _console(internal, monkeypatch)
    assert make(g, internal, "doom.moy") == 1
    assert make(g, internal, "doom.moy") == 0, "made once"
    assert make(g, internal, "moybyte.star_catcher.moy") == 0
    names = sorted(os.listdir(internal)) + ["partypack.moy", "moymesh.moy"]

    g, gone = _console(card, monkeypatch, installed=("partypack.moy",))
    (card / "partypack.moy" / push_cart.MARK).write_text(json.dumps(push_cart.said("partypack.moy")))
    before = sorted(os.listdir(card))
    off, stay = g["_remove"](names, marks, "this")
    assert off == [] and dict(stay)["partypack.moy"] == "an install"
    assert dict(stay)["moymesh.moy"] == "no push of a tool made it"
    assert (sorted(os.listdir(card)), gone) == (before, [])

    g, gone = _console(internal, monkeypatch)
    assert g["_remove"](names, marks, "this")[0] == ["doom.moy"]
    assert gone == ["doom.moy"] and os.listdir(internal) == ["moybyte.star_catcher.moy"]
    g["_remove"](["moybyte.star_catcher.moy"])
    assert os.listdir(internal) == [], "a person named it"


def test_a_parent_that_cannot_be_listed_makes_and_marks_nothing(tmp_path, monkeypatch):
    g, _gone = _console(tmp_path, monkeypatch)
    with pytest.raises(OSError):
        g["_make"](str(tmp_path / "not_there" / "doom.moy"), push_cart.MARK, push_cart.said("doom.moy"))


def test_every_removal_goes_through_the_one_door():
    """No tool or suite calls the board's `_remove`, or names a folder itself
    (`named=True`), but push_cart, the person's `board.py remove`, the web
    add-on's older copies and the bench's own names."""
    named, raw = {}, []
    for d in ("tools", "tests", "tests/glass"):
        for f in sorted((ROOT / d).glob("*.py")):
            if f.name.startswith("test_") and d == "tests":
                continue
            s = f.read_text(encoding="utf-8")
            if "named=True" in s:
                named[f.name] = s.count("named=True")
            if "_g['_remove']" in s:
                raw.append(f.name)
    assert raw == ["push_cart.py"]
    assert named == {"board.py": 1, "on_glass.py": 1}


def test_a_marked_push_goes_and_one_an_earlier_session_left_goes_first(monkeypatch):
    """A session killed before it closed leaves its pushes marked; the next
    session removes them when it opens, before it records what to keep, and a
    push it marks itself goes when it closes."""
    _install(monkeypatch, attach_only=True,
             store=("celeste.moy", "elf_hello.moy"), marked=("elf_hello.moy",))
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        assert b.store == ["celeste.moy"], "the earlier session's push survived the open"
        b.store.append("stuck_lua.moy")             # made on the console by a check
        on_glass.mark_pushed(b, "/sd/moybyte/carts/stuck_lua.moy")
        assert b.marked == {"stuck_lua.moy"}
    assert b.store == ["celeste.moy"]
    assert b.deleted == ["elf_hello.moy", "stuck_lua.moy"]


def test_the_removal_goes_in_batches_with_a_long_timeout(monkeypatch):
    import push_cart
    _install(monkeypatch, attach_only=True)
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        _push(b, *["x%d.moy" % i for i in range(50)])
    removes = [c for c in b.calls if c[0] == "pyval" and c[1] >= push_cart.REMOVE_S]
    assert len(removes) >= 50 // push_cart.REMOVE_BATCH
    assert b.store == ["celeste.moy", "doom.moy"]


def test_a_failing_suite_still_gives_the_store_back(monkeypatch):
    made = _install(monkeypatch, attach_only=True)
    with pytest.raises(ValueError):
        with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
            _push(b, "stuck_lua.moy")
            raise ValueError("a test blew up")
    assert made[0].store == ["celeste.moy", "doom.moy"]
    assert made[0].calls[-1] == ("close",)


def test_a_board_that_never_listed_its_store_is_left_alone(monkeypatch):
    _install(monkeypatch, attach_only=True)
    monkeypatch.setattr(_FakeBoard, "pyval",
                        lambda self, expr, **kw: self.calls.append(
                            ("pyval", "_remove" in expr)))
    with pytest.warns(UserWarning, match="did not list its store"):
        with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
            pass
    assert ("pyval", True) not in b.calls, "a removal from a store nobody listed"


def test_a_store_that_cannot_be_given_back_warns_and_does_not_raise(monkeypatch):
    _install(monkeypatch, attach_only=True)
    monkeypatch.setattr(_FakeBoard, "pyval", lambda self, expr, **kw: (
        [[f, "" if f in self.marked else None] for f in self.store] if "_folders" in expr else 1))
    with pytest.warns(UserWarning, match="left folders on the store"):
        with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
            _push(b, "stuck.moy")


class _ChunkedSerial:
    """A port that hands the reader one prepared read at a time: each entry of
    `reads` is what one `in_waiting`-sized read returns, so two lines in one
    entry arrive in the same `_pump`."""

    port = "fake"

    def __init__(self, reads):
        self.reads = [r.encode() for r in reads]

    @property
    def in_waiting(self):
        return len(self.reads[0]) if self.reads else 0

    def read(self, n=1):
        return self.reads.pop(0) if self.reads else b""

    def write(self, data):
        return len(data)

    def flush(self):
        pass

    def close(self):
        pass


def test_two_lines_in_one_read_are_both_found_in_order():
    """`KSTOP i/n before` and `after` print a short teardown apart and can
    reach the host in one serial read. `wait_line` reads only what is still
    to come, so the second line of that read is behind it; `_line_since`
    walks the transcript by index and finds both, in order."""
    burst = ("KSTOP 1/2 before psram=5/4\nKSTOP 1/2 after psram=7/5\n",
             "MPY: soft reboot\n",
             "KSTOP 2/2 before psram=5/4\nKSTOP 2/2 after psram=7/5\n")
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=_ChunkedSerial(burst))
    assert b.wait_line("KSTOP ", 0.2).startswith("KSTOP 1/2 before")
    assert b.wait_line("KSTOP 1/2 after", 0.2) is None

    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=_ChunkedSerial(burst))
    seen, at = [], 0
    for _ in range(4):
        line, at = on_glass._line_since(b, at, "KSTOP ", 1.0)
        seen.append(line.split(" psram", 1)[0])
    assert seen == ["KSTOP 1/2 before", "KSTOP 1/2 after",
                    "KSTOP 2/2 before", "KSTOP 2/2 after"]
    assert on_glass._line_since(b, at, "KSTOP ", 0.1) == (None, at)
    assert on_glass._said_since(b, 0, "MPY: soft reboot", 0)


def test_a_wait_the_board_reset_in_says_so(capsys):
    class Board:
        lines = ["Guru Meditation Error: Core  0 panic'ed (Cache error).", "Rebooting...",
                 "KERNEL crash kind=fault game=wasm_hello"]
        drain = staticmethod(lambda s: None)

    assert not on_glass._said_since(Board, 0, "STOP 1/1 ended", 0)
    said = capsys.readouterr().out
    assert "STOP 1/1 ended" in said and "Cache error" in said and "game=wasm_hello" in said
    assert not on_glass._said_since(Board, 3, "STOP 1/1 ended", 0)
    assert capsys.readouterr().out == ""


def test_a_restart_by_the_console_hears_a_start_that_came_in_one_read(monkeypatch):
    """The Waveshare P4 restarts and runs its desk within one read of the
    lines, and the restart's line begins with `KERNEL test`."""
    monkeypatch.setattr(on_glass, "at_the_start", lambda board, window=False: None)
    monkeypatch.setattr(on_glass, "_first_frame", lambda board: None)
    start = "KERNEL test 3 armed, restarting\nKERNEL boot play frames=1\ndesktop running\n"
    by = "__import__('moy_kernel').test('wake')"

    b = p4_autotest.P4Board("fake", board_dir=P4, ser=_ChunkedSerial((start,)))
    b.lines.append("desktop running")                   # an earlier start's
    t0 = time.monotonic()
    on_glass.reboot(b, P4, by)
    assert time.monotonic() - t0 < 5.0

    b = p4_autotest.P4Board("fake", board_dir=P4, ser=_ChunkedSerial(()))
    b.lines.append("desktop running")
    monkeypatch.setattr(on_glass, "_line_since", lambda *a: (None, a[1]))
    with pytest.raises(AssertionError, match="restarted nothing"):
        on_glass.reboot(b, P4, by)


class _LossySerial(_ChunkedSerial):
    """A board whose first answer to `state` never reaches the host, as a
    reply goes missing every so often over the cable (P4Board.cmd)."""

    def __init__(self):
        super().__init__(())
        self.asked = 0

    def write(self, data):
        if data == b"state\n":
            self.asked += 1
            if self.asked > 1:
                self.reads.append(b'STATE {"stack": ["launcher"]}\n')
        return len(data)


def test_a_state_whose_reply_went_missing_is_asked_again():
    """The release pass of 2026-11-27 failed a T-Deck test on one `state`
    with no reply, the board answering the next command at once."""
    ser = _LossySerial()
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=ser)
    assert b.state(timeout=0.2) == {"stack": ["launcher"]}
    assert ser.asked == 2


class _EndpointSerial(_ChunkedSerial):
    """A USB board whose last driver closed in the middle of a reply: the
    packet nobody read comes at the open, then each answer."""

    HELD = 'STATE {"uncap": null, "psave": [false, 300], "costs": {}, "parke'

    def __init__(self, held=HELD):
        super().__init__((held,) if held else ())
        self.told = []

    def write(self, data):
        self.told.append(data)
        self.reads.append({b"state\n": b'STATE {"stack": ["launcher", "desk"]}\n',
                           b"py 1\n": b"PY 1\n"}[data])
        return len(data)


def test_the_rest_of_an_earlier_drivers_reply_is_not_the_first_answers_head():
    """The Guition P4 after each reboot, 2026-12-23: the wait for the desk
    closed the port on a `state` reply, and the next command's stood behind
    its first 64 bytes on one line, which no reader took for an answer."""
    ser = _EndpointSerial()
    assert len(ser.HELD) == 64
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=ser)
    assert b.state(timeout=0.2) == {"stack": ["launcher", "desk"]}
    assert ser.told == [b"state\n"]                 # the first question was answered
    assert b.lines[0] == ser.HELD                   # the transcript keeps it

    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=_EndpointSerial())
    assert b.pyval("1", timeout=0.2) == 1


def test_a_reply_still_on_its_way_is_not_cut_by_the_next_question():
    """Past the port's first question an unended line is a reply arriving: a
    push writes its next line while an answer is half read."""
    ser = _EndpointSerial(held="")
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=ser)
    assert b.pyval("1", timeout=0.2) == 1
    ser.reads.append(b"PY hal")
    b.drain(0.01)
    b._write_line("state")
    ser.reads.insert(0, b"f\n")
    assert b.wait_line("PY ", 0.2, head=True) == "PY half"


def test_leaving_a_front_run_waits_for_the_front_not_the_cart(monkeypatch):
    """A front run's end on the windowed tier brings the desk back with the
    cart still named (its open project): leave_cart is done once the front
    and its panel are gone, and puts no desk back that is there."""
    b = p4_autotest.P4Board(None, ser=_ChunkedSerial([]))
    states = [{"cart": "Hello Wasm", "front": True, "screen": "desktop"},
              {"cart": "Hello Wasm", "front": None, "screen": "desk", "desk": True}]
    said = []
    asked = []
    monkeypatch.setattr(b, "state", lambda timeout=None, keys=None: asked.append(1) or (
        states[0] if len(states) == 2 else states[-1]))
    monkeypatch.setattr(b, "cmd", lambda text, **kw: said.append(text) or states.pop(0))
    monkeypatch.setattr(b, "pyexec", lambda src, **kw: said.append(src))
    monkeypatch.setattr(b, "drain", lambda secs: [])
    clock = iter(range(0, 1000, 1))
    monkeypatch.setattr(p4_autotest.time, "time", lambda: next(clock) * 0.01)
    b.leave_cart()
    assert said == ["end"]
    # the read that saw it done, and the one a beat later that agrees
    assert len(asked) == 3, "it waited out its ceiling: %d states" % len(asked)


def test_a_switch_the_suite_turned_is_given_back_and_fails_the_session(monkeypatch):
    """An App permissions switch is the owner's: one a check turned (a tap
    or a key on Settings' page) is put back as the session closes, in the
    store's row and in the console's records, and the session fails naming
    its app."""
    _install(monkeypatch, attach_only=True)
    with pytest.raises(AssertionError, match="moybyte.notes"):
        with pytest.warns(UserWarning, match="consent records of"):
            with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
                b.ram["moybyte.notes"]["off"] = ["prefs"]   # turned, not yet written
    assert b.row == b.ram == {"moybyte.notes": {"perms": ["prefs"], "off": []}}
    assert b.calls[-1] == ("close",)


def test_a_record_a_push_added_goes_without_failing_the_session(monkeypatch):
    _install(monkeypatch, attach_only=True, consent={})
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        b.row["local.pushed"] = b.ram["local.pushed"] = {"perms": None, "off": []}
    assert b.row == b.ram == {}


def test_records_the_suite_left_alone_are_not_written(monkeypatch):
    _install(monkeypatch, attach_only=True)
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        pass
    assert ("consent written",) not in b.calls


class _AnsweringSerial(_ChunkedSerial):
    """A board that says nothing until it is asked."""

    def __init__(self, reads):
        super().__init__(())
        self.answer = [r.encode() for r in reads]

    def write(self, data):
        self.reads += self.answer
        self.answer = []
        return len(data)


def test_a_reply_is_the_line_its_token_heads_never_one_that_contains_it():
    """`cmd` waits for the line its `wait_for` heads: the VM coming back up
    prints `MPY: soft reboot`, which contains "PY", and a `py` read that took
    it for its reply failed as unparseable. The same line ahead of a real
    reply is passed over, and a substring wait (`wait_line`) still finds it."""
    burst = ("MPY: soft reboot\nPYX 1\nPY 2\n",)
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=_AnsweringSerial(burst))
    assert b.pyval("1+1", timeout=0.3, strict=True) == 2
    b = p4_autotest.P4Board("fake", board_dir=GUITION,
                            ser=_AnsweringSerial(("MPY: soft reboot\nPY ERR no VM: stopped\n",)))
    assert b.pyval("1+1", timeout=0.3) is None
    assert b.last_error == "PY ERR no VM: stopped"
    b = p4_autotest.P4Board("fake", board_dir=GUITION,
                            ser=_AnsweringSerial(("MPY: soft reboot\nSYNCED=True\n",)))
    assert b.cmd("py print('SYNCED=')", wait_for="SYNCED=", timeout=0.3) == "SYNCED=True"
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=_ChunkedSerial(burst))
    assert b.wait_line("PY", 0.3) == "MPY: soft reboot"


@pytest.mark.parametrize("line, token, want", [
    ("PY 2", "PY", True), ("PY ERR x", "PY", True), ("PY", "PY", True),
    ("MPY: soft reboot", "PY", False), ("PYX 1", "PY", False),
    ("REMOTE run star catcher", "REMOTE run", True), ("REMOTE runs", "REMOTE run", False),
    ("SYNCED=True", "SYNCED=", True), ("HEAPCAPS psram=1/2", "HEAPCAPS", True),
    ("draw_HEAPCAPS psram=1/2", "HEAPCAPS", False), ("STATE {}", "STATE ", True),
])
def test_heads(line, token, want):
    assert p4_autotest.heads(line, token) is want


def test_a_check_is_held_to_what_it_added_not_to_where_the_console_rests():
    left = on_glass.left_over
    assert left(["launcher"], ["launcher", "desk"]) == []
    assert left(["launcher", "desk"], ["launcher"]) == []
    assert left(["launcher", "desk", "settings"], ["launcher", "desk"]) == []
    assert left(["launcher", "desk"], ["launcher", "desk", "settings"]) == ["settings"]
    assert left(["launcher", "desk", "settings"],
                ["launcher", "desk", "settings", "projects"]) == ["projects"]
    assert left([], ["web"]) == ["web"]
    assert left(["web"], []) == []
    assert left(["ssh"], ["ssh"]) == []
    assert left(None, None) == []


class _Services:
    """A board that answers Background's read from `rows`, [(pid, app, wants)]."""

    def __init__(self, *rows):
        self.rows = list(rows)

    def pyval(self, _expr, strict=False):
        return list(self.rows)


def test_a_background_apps_crossings_are_told_from_the_runs():
    """A run's SERVICE crossings pass up to as many as the background apps of
    its start wanted the VM since; one more, an app started since or a quiet
    console is the run's or the console's own, and named."""
    board = _Services((3, "moymesh", 8), (4, "clock", 2))
    others = on_glass.Background(board)
    others.made(0, "Star")
    with pytest.raises(AssertionError, match="2 SERVICE crossings.*{}"):
        others.made(2, "Star")
    board.rows = [(3, "moymesh", 10), (4, "clock", 2), (9, "new", 5)]
    others.made(2, "Star")
    with pytest.raises(AssertionError, match="3 SERVICE crossings.*'moymesh': 2"):
        others.made(3, "Star")
    assert on_glass.less_service([1, 0, 0, 2, 0, 5]) == [1, 0, 0, 0, 0, 5]


def test_psram_whole_reads_the_largest_block_to_the_byte():
    """`psram_whole` (test_ordinary_use_leaves_psram_whole's measure): a
    Waveshare P4's PSRAM after eight apps, 184 KB outside its largest block
    where the heap's rounded figure said 443; and with the 1.2 MB layer at
    the top freed on its own, that layer is outside too."""
    class Board:
        def __init__(self, free, gaps):
            self.free, self.gaps, self.lines = free, gaps, ["HEAPWALK gaps gap free 0x0 99999999"]

        def cmd(self, word, wait_for=None, timeout=0):
            assert word == "heapwalk gaps"
            for at, size in self.gaps:
                self.lines += ["HEAPWALK gaps gap used 74 8672644",
                               "HEAPWALK gaps gap by 0x49aa0000 1245184 0x00000000 0x00000000 -",
                               "HEAPWALK gaps gap free 0x%08x %d" % (at, size)]
            self.lines.append(wait_for)

        def pyval(self, expr, strict=False):
            return self.free

    free, largest = on_glass.psram_whole(Board(18793196, [(0x485d0a84, 18609528)]))
    assert free - largest == 183668
    free, largest = on_glass.psram_whole(Board(
        18793196 + 1245184, [(0x485d0a84, 18609528), (0x49d20000, 1245184)]))
    assert free - largest > 1024 * 1024


def test_a_state_line_another_line_joined_still_reads(monkeypatch):
    """A line the kernel prints can land before the snapshot's own newline
    (a Guition S3's boot animation, 2026-12-25): the snapshot still reads,
    and one cut short is still an error."""
    b = p4_autotest.P4Board("fake", board_dir=GUITION, ser=_ChunkedSerial([]))
    snapshot = 'STATE {"wifi_held": [], "stack": ["launcher"]}'
    monkeypatch.setattr(b, "cmd", lambda *a, **k: snapshot + "KERNEL boot play bands skipped=4338")
    assert b.state() == {"wifi_held": [], "stack": ["launcher"]}
    monkeypatch.setattr(b, "cmd", lambda *a, **k: snapshot[:-4])
    with pytest.raises(json.JSONDecodeError):
        b.state()


def test_the_suite_boots_its_board_through_the_one_door():
    """A boot puts off what the session set on the desk (glass.arm: the block
    recorder, a P4's diag, the chaos lever), so a check boots the board with
    `glass.reboot`, which sets it again, and with nothing else."""
    loose = []
    for path in sorted((ROOT / "tests" / "glass").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            name = None
            if isinstance(node, ast.ImportFrom) and node.module == "on_glass":
                name = next((a.name for a in node.names if a.name == "reboot"), None)
            elif isinstance(node, ast.Attribute) and node.attr == "reboot":
                name = getattr(node.value, "id", "?")
                name = None if name == "glass" else name
            if name is not None:
                loose.append("%s:%d" % (path.relative_to(ROOT), node.lineno))
    assert [x.split(":")[0] for x in loose] == ["tests/glass/__init__.py"], loose


@pytest.mark.parametrize("board", ("tdeck", "p4"))
def test_what_the_vm_kept_is_read_before_the_suite_ends_it(board):
    """The memory module's soft resets start the VM anew, and the drift checks
    read that one: what the pages and the apps left on the gc heap is read in
    front of them (test_perf_kept_by_the_vm), after every module that drives
    the console but those that open every page of the Editor (conftest's
    PAGES), which stand between the two."""
    got = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/glass", "--collect-only", "-q",
         "-p", "no:cacheprovider"], cwd=ROOT, capture_output=True, text=True,
        env=dict(os.environ, MOYBYTE_GLASS_BOARD=board))
    ids = [x.split("[")[0] for x in got.stdout.splitlines() if "::" in x]
    at = ids.index("tests/glass/test_perf.py::test_perf_kept_by_the_vm")
    area = [x.split("::")[0].rsplit("/test_", 1)[-1][:-3] for x in ids]
    first = area.index("memory")
    between = area[at + 1:first]
    assert "junior" in between and set(between) <= {"editor", "full_card", "junior"}, between
    after = set(area[first:])
    assert not after & {"editor", "full_card", "junior"}, after
    assert not after & {"carts", "input", "services", "store", "web", "radio", "journey"}, after
    assert ids.index("tests/glass/test_memory.py::test_soft_resets_leave_psram_flat") > at
    assert ids.index("tests/glass/test_perf.py::test_perf_drift_gc_heap") > at


def test_a_crash_the_board_kept_from_before_is_no_checks():
    old = [0x41d299a3, 19, 456643, "Cache error", "moy_audio", "panic", None]
    new = [0x41d299a3, 21, 9000, "Cache error", "moy_audio", "panic", None]
    run = new[:6] + [7]
    left = on_glass.crash_left
    assert left(old, old) is None and left(None, None) is None and left(old, None) is None
    assert left(old, run) is None           # a run's own end, the console up
    assert "Cache error in moy_audio, 9.0 s after boot 21 of build 41d299a3" in left(old, new)
    assert "456.6 s" in left(None, old)     # the suite's start says what it found


class _Browsers:
    """A console's paired browsers over the REPL: `keys` as it lists them
    (None: it has not read its file)."""

    def __init__(self, names):
        """`names`, or None for a keys file that does not read."""
        self.keys = names if names is None else [("%016x" % i, 0, 0, n) for i, n in enumerate(names)]
        self.webhost = self

    def browsers(self):
        return list(self.keys or ())

    def forget(self, kid):
        had = len(self.keys)
        self.keys = [k for k in self.keys if k[0] != kid]
        return had - len(self.keys)

    def web_keys(self):
        return self.keys

    def pyval(self, expr, timeout=0, strict=False):
        return eval(expr, {"ws": self, "__import__": lambda name: self})


def test_a_check_takes_off_the_browsers_it_paired_and_no_other():
    """What a check paired goes before the next pairs and as it ends, by the
    name only our own browsers have: a list that was empty or unread as the
    check began makes nobody else's a check's. A list full of its owner's
    fails the check, and one full with ours makes room."""
    from glass import test_web
    owners = ["Chrome on Linux", "Headless Chromecast", "Safari on iOS"]
    board = _Browsers(owners + ["Headless Chrome on Linux", "zbench"])
    test_web._room_to_pair(board)
    assert [k[3] for k in board.keys] == owners
    board = _Browsers(None)
    assert test_web._unpair(board) == 0
    board = _Browsers(owners * 3 + ["Headless Chrome on Linux"])
    assert test_web._unpair(board) == 1 and [k[3] for k in board.keys] == owners * 3
    test_web._room_to_pair(_Browsers(["Chrome on Linux"] * 15 + ["zbench"]))
    for names in (None, ["Chrome on Linux"] * 16):
        with pytest.raises(pytest.fail.Exception, match="NOT RUN"):
            test_web._room_to_pair(_Browsers(names))


def test_consent_records_a_console_could_not_read_are_never_given_back():
    """Settings unread at the console's start show no records: nothing is
    taken, so the give-back has no "none" to write over the owner's."""
    class Board:
        def pyval(self, expr, timeout=0, strict=False):
            if expr == push_cart.CONSENT_UNREAD:
                return 1
            assert False, "asked further: " + expr
    with pytest.warns(UserWarning):
        assert push_cart.consent_take(Board()) is None
    assert push_cart.consent_give_back(Board(), None) is None


def test_a_suite_leaves_the_folders_somebody_elses_script_pushed(tmp_path, monkeypatch):
    """Two at one board in turn: a suite takes off what a killed suite left
    and nothing a colleague's script pushed for its own next run, which that
    script still takes off by name."""
    monkeypatch.delenv(push_cart.SUITE, raising=False)
    store = tmp_path / "carts"
    store.mkdir()
    g, gone = _console(store, monkeypatch)
    g["_make"](str(store / "trial.moy"), push_cart._own_mark(), push_cart.said("trial.moy"))
    monkeypatch.setenv(push_cart.SUITE, "this")
    g["_make"](str(store / "fixture.moy"), push_cart._own_mark(), push_cart.said("fixture.moy"))
    assert g["_folders"]((push_cart.MARK,), "this") == [["fixture.moy", ""], ["trial.moy", None]]
    g["_remove"](["fixture.moy", "trial.moy"], push_cart._may_take(), "this")
    assert gone == ["fixture.moy"] and os.listdir(store) == ["trial.moy"]
    monkeypatch.delenv(push_cart.SUITE)
    g["_remove"](["trial.moy"], push_cart._may_take(), None)
    assert os.listdir(store) == []
