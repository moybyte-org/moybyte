"""The one suite's session: the board it runs on, what that board's set
admits, the order the modules take the board in (tests/glass/__init__.py).

The modules share one board in ORDER: the boot's own lines first, while the
desk is as it booted, the compiled tier before anything brings a radio up
(its guards need an internal heap the radios have not spent), the radios,
the starts under a grown Lua heap (test_sram.py), the OTA checks and the
first-run journey (test_journey.py) after,
the VM's stops and resets late, and the perf module last. Inside a module,
file order. Four checks stand outside the order: the boot animation first,
the figures of the boot the pass gave the board (a resettable board's is
the session's reset, an attach-only one's the pass's reboot before its
suite); the perf start probe next, on the desk as it booted (its internal
SRAM is the idle desk's, every part of the image held to the board's
history, the compiled engine's included); what the VM kept, before the memory
module's soft resets start it anew (BEFORE_RESETS), and behind it the modules
that open every page of the Editor (PAGES); and the drift checks after
everything, holding the end to it (tests/glass/perf.py).
"""

import contextlib
import time
import warnings

import pytest

import board_session   # tools/, on the path on_glass puts it on
import glass
import glass_over
import on_glass
from glass import perf
from glass_secrets import pytest_runtest_makereport   # noqa: F401 -- no report holds a password

ORDER = ("boot", "compiled", "carts", "conformance", "panel", "input",
         "services", "store", "web", "radio", "sram", "ota", "journey", "boards", "switching", "memory",
         "soak", "perf", "pair")
# After the start probe, a board's own check that boots it: a boot late in the
# session would hide what the drift checks measure.
FIRST = ("test_perf_boot_animation", "test_perf_start_probe", "test_a_boot_resets_the_ft6336u")
LAST = "test_perf_drift_"
# In front of the memory module, whose soft resets start the VM anew.
BEFORE_RESETS = "test_perf_kept_by_the_vm"
# Between the two: these open every page of the Editor, and a page opened keeps
# the heap it took till the VM starts anew. The drift checks hold the end of the
# session to its start, so the resets come after the pages; and what the VM kept
# is read before them, for its history is of sessions that opened few.
PAGES = ("editor", "full_card", "junior")
# Past the drift checks: the one that reads the session's own boot, then boots
# again, the one that fills the memory, and the one that boots the screen turned.
AFTER = ("split", "full", "turned")


def _area(item):
    path = item.path
    if path.parent.name == "boards":
        return "boards"
    return path.stem[len("test_"):]


def pytest_configure(config):
    config.pluginmanager.register(glass_over)
    for line in ("needs(*names): the capabilities the check needs (tools/board_caps.py)",
                 "peer_needs(*names): what a pair check needs of the peer board",
                 "crashes_the_console: the check crashes its console on purpose",
                 "check(name): the generic check a [[hardware.resource]] row names",
                 "xfail_on(*boards, reason): a strict xfail on boards new to the check"):
        config.addinivalue_line("markers", line)


def pytest_ignore_collect(collection_path, config):
    """A board's own module only for that board; the pair module only in the
    pair stage (a peer named); the soak only where its rounds are named."""
    p = collection_path
    if p.suffix != ".py" or not p.name.startswith("test_"):
        return None
    if p.parent.name == "boards" and p.parent.parent.name == "glass":
        return p.stem != "test_" + str(glass.BOARD)
    if p.name == "test_pair.py" and p.parent.name == "glass":
        return not glass.PEER
    if p.name == "test_soak.py" and p.parent.name == "glass":
        return not glass.SOAK
    return None


def pytest_sessionstart(session):
    """The suite holds its board, and its peer, for the whole run
    (tools/board_session.py): another session's command between two of
    its checks would meet a store and an image this one did not leave."""
    if not glass.BOARD_DIR or session.config.option.collectonly:
        return
    held = contextlib.ExitStack()
    try:
        for name in filter(None, (glass.BOARD, glass.PEER)):
            held.enter_context(board_session.take(
                name, "pytest tests/glass on %s" % glass.BOARD))
    except board_session.BoardSessionHeld as exc:
        held.close()
        pytest.exit(str(exc), returncode=3)
    session.config._glass_sessions = held


def pytest_runtest_logstart(nodeid):
    perf.RUN.tests.append((time.time(), nodeid.rsplit("::", 1)[-1]))


def pytest_sessionfinish(session):
    if not glass_over.RUN.why:          # half a run's figures are no record
        perf.write()
    held = getattr(session.config, "_glass_sessions", None)
    if held is not None:
        held.close()


def _unmet(item, marker, caps):
    out = []
    for m in item.iter_markers(marker):
        out += [n for n in m.args if n not in caps]
    return out


def pytest_collection_modifyitems(config, items):
    if not glass.BOARD_DIR:
        skip = pytest.mark.skip(
            reason="MOYBYTE_GLASS_BOARD names no board (%r): the [board] ota id "
                   "of the board this suite runs on" % glass.BOARD)
        for item in items:
            item.add_marker(skip)
        return
    if glass.CHAOS:
        out = [it for it in items if not list(it.iter_markers("chaos"))]
        if out:
            config.hook.pytest_deselected(items=out)
            items[:] = [it for it in items if it not in out]
    for item in items:
        unmet = _unmet(item, "needs", glass.CAPS)
        unmet += ["check:" + m.args[0] for m in item.iter_markers("check")
                  if "check:" + m.args[0] not in glass.CAPS]
        if unmet:
            item.add_marker(pytest.mark.skip(
                reason="%s's board.toml declares no %s"
                       % (glass.BOARD, ", ".join("`%s`" % n for n in unmet))))
            continue
        if list(item.iter_markers("peer_needs")):
            if not glass.PEER_DIR:
                item.add_marker(pytest.mark.skip(reason="no peer board (MOYBYTE_GLASS_PEER)"))
                continue
            unmet = _unmet(item, "peer_needs", glass.PEER_CAPS)
            if unmet:
                item.add_marker(pytest.mark.skip(
                    reason="the peer %s's board.toml declares no %s"
                           % (glass.PEER, ", ".join("`%s`" % n for n in unmet))))
                continue
        for m in item.iter_markers("xfail_on"):
            if glass.BOARD in m.args:
                item.add_marker(pytest.mark.xfail(strict=True, reason=m.kwargs["reason"]))
    rank = {a: i for i, a in enumerate(ORDER)}

    def key(it):
        if it.name in FIRST:
            return FIRST.index(it.name) - len(FIRST)
        if it.name.startswith(LAST):
            return len(ORDER) + 1
        if it.name == BEFORE_RESETS:
            return ORDER.index("memory") - 0.5
        if _area(it) in PAGES:
            return ORDER.index("memory") - 0.25
        if _area(it) in AFTER:
            return len(ORDER) + 2 + AFTER.index(_area(it))
        return rank.get(_area(it), len(ORDER))
    items.sort(key=key)


# -- the console board ----------------------------------------------------------


@pytest.fixture(scope="session")
def caps():
    return glass.CAPS


@pytest.fixture(scope="session")
def board():
    """The console board, held open for the suite (`on_glass.session`). A
    P4 runs it under PERF DIAG; a resettable one is left freshly booted on
    its desk, an attach-only one with the diag off."""
    p4 = glass.has("esp32p4")
    with on_glass.session(glass.PORT, board_dir=glass.BOARD_DIR) as b:
        old = on_glass.crash_left(None, b.pyval(on_glass.CRASH, timeout=20))
        if old:
            warnings.warn("before this suite %s" % old)
        glass.arm(b)
        yield b
        if b.lost:
            return
        if glass.CHAOS:
            b.cmd("chaos off", wait_for="CHAOS ")
        if p4 and glass.has("resettable"):
            b.ser.write(b"\r\x03")
            b.drain(0.5)
            b.ser.write(b"\x04")
            b.drain(1.0)
        elif p4:
            b.cmd("diag 0")


FOUND = ("wifi_held", "stack")


def _found(st):
    return {k: st.get(k) for k in FOUND}


# What a check can leave that the next one meets and no state line says: the
# names held down, whether sound still goes out, two settings every check shares.
NOTED = ("keys held", "sound on", "volume", "brightness")
_NOTED = ("(sorted(ws.input.held_names()), bool(__import__('moy_audio').out()[0]), "
          "ws.system.get('volume'), ws.system.get('brightness'))")


def _noted(b, name):
    """A warning that names what this check left of NOTED, by what the one
    before it did; a sound may end for half a second."""
    was, now = getattr(b, "noted", None), b.pyval(_NOTED, timeout=10)
    if now and now[1] and was and not was[1]:
        b.drain(0.5)
        now = b.pyval(_NOTED, timeout=10)
    if was and now and now != was:
        left = ["%s %r (found %r)" % (k, n, w) for k, n, w in zip(NOTED, now, was)
                if n != w and (n or k not in NOTED[:2])]
        if left:
            warnings.warn("%s left behind: %s" % (name, "; ".join(left)))
    b.noted = now


@pytest.fixture(autouse=True)
def left_as_found(request):
    """A check on the console leaves no holder of the radio and no window or
    run that it did not find (`on_glass.left_over`): the suite shares one
    board, and a check that left the browser console holding the radio
    failed every later check that read it. A request's radio that only rests
    (`on_glass.radio_rest_end`) is let go here. The check that leaked fails at
    its teardown, naming what it left; the next check finds the console at its
    desk (`on_glass.ready`) and is held to the radio it finds. A console that
    crashed under a check fails that check, whatever it asserted: the board
    starts again and answers the next one. The start probe
    goes without: a state read leaves garbage its heap line would count."""
    if ("board" not in request.fixturenames
            or request.node.name == "test_perf_start_probe"):
        yield
        return
    b = request.getfixturevalue("board")
    before = _found(on_glass.ready(b, lambda: glass.reboot(b), ("wifi_held",) + on_glass.AT_DESK))
    if glass.has("console") and getattr(b, "noted", None) is None:
        b.noted = b.pyval(_NOTED, timeout=10)
    crash = (b.pyval("(%s, %s)" % (on_glass.CRASH, glass.vm_since(request.node.name)),
                     timeout=20) or (None,))[0]
    yield
    if glass_over.RUN.why:
        return
    perf.refused_by_design(b)
    perf.covers_back(b)
    if glass.has("console"):
        _noted(b, request.node.name)
    after = _found(b.state(keys=FOUND, timeout=20))
    if glass.has("radio_rests") and on_glass.left_over(before["wifi_held"], after["wifi_held"]):
        on_glass.radio_rest_end(b)
        after = _found(b.state(keys=FOUND, timeout=20))
    crashed = on_glass.crash_left(crash, b.pyval(on_glass.CRASH, timeout=20))
    if crashed and not list(request.node.iter_markers("crashes_the_console")):
        pytest.fail("%s: %s" % (request.node.name, crashed), pytrace=False)
    left = ["%s %r (found %r)" % (k, more, before[k]) for k, more in
            ((k, on_glass.left_over(before[k], after[k])) for k in FOUND) if more]
    if left:
        pytest.fail("%s left on the console: %s"
                    % (request.node.name, "; ".join(left)), pytrace=False)


@pytest.fixture(autouse=True)
def spent(request):
    """Each check's own cost to the ledger, and the timers it leaves, by its name
    in the record (`perf.spent_by`)."""
    yield
    if "board" in request.fixturenames:
        perf.spent_by(request.getfixturevalue("board"), request.node.name)


CARD_OFF = "the card is turned off in Settings"
# Use SD card as the board keeps it (moy_kernel.card): read once a session,
# where a check that needs the card first asks.
CARD_KEPT = ("getattr(__import__('moy_kernel'), 'card', lambda: True)()")


@pytest.fixture(autouse=True)
def card_turned_on(request):
    """A check that needs `sd` skips where the board's Settings turned the
    card off: that start never brought it up."""
    if not any("sd" in m.args for m in request.node.iter_markers("needs")):
        return
    b = request.getfixturevalue("board")
    on = getattr(b, "card_kept", None)
    if on is None:
        on = b.card_kept = b.pyval(CARD_KEPT, timeout=10, strict=True) is not False
    if not on:
        pytest.skip(CARD_OFF)


STORE_ROOM = glass.floor("STORE_ROOM_BLOCKS")


def _push_scope(fixture_name, config):
    """A board whose store is small gives it back between checks
    (`store_room`), so what a check pushes is pushed again by the next one
    that reads it: those fixtures are the test's there, the session's
    elsewhere."""
    return "function" if STORE_ROOM else "session"


@pytest.fixture(autouse=True)
def store_room(request):
    if STORE_ROOM and "board" in request.fixturenames:
        on_glass.store_room(request.getfixturevalue("board"), STORE_ROOM)


@pytest.fixture
def doom(board):
    """The published Doom on the store for the check, and taken off after
    (`on_glass.published`): no check depends on a store that holds it."""
    with on_glass.published(board, glass.BOARD_DIR, "doom") as titles:
        yield titles[0]


@pytest.fixture(scope=_push_scope)
def cart_errors(board):
    on_glass.cart_errors_push(board, glass.BOARD_DIR)


@pytest.fixture(scope=_push_scope)
def wasm(board):
    return on_glass.wasm_push(board, glass.BOARD_DIR)


@pytest.fixture(scope=_push_scope)
def wasm_carts(board):
    return on_glass.wasm_carts_push(board, glass.BOARD_DIR)


@pytest.fixture(scope=_push_scope)
def stuck_carts(board):
    on_glass.stuck_carts_push(board, glass.BOARD_DIR)


@pytest.fixture(scope=_push_scope)
def tree_form(board):
    on_glass.tree_form_push(board, glass.BOARD_DIR)


@pytest.fixture(scope=_push_scope)
def lanes_carts(board):
    on_glass.lanes_carts_push(board, glass.BOARD_DIR)


@pytest.fixture(scope=_push_scope)
def sram_grow(board):
    on_glass.sram_grow_push(board, glass.BOARD_DIR)
