"""The Guition P4's own hardware: the GSL3680, its firmware RAM-loaded by the
kernel's driver, and the rotated compositor's quiet frame, sideways on its
portrait glass (firmware/guition_jc8012p4a1c/README.md)."""

import ast

import pytest

import glass
from glass.test_services import a_service_that_faults_the_board_is_turned_off


def test_the_pointer_is_the_gsl3680(board):
    """The touch driver came up: firmware uploaded and running (the chip's
    0xB0 signature -- `available`), the poll answering with no finger on the
    glass, at this start's size and way up, with the calibrated mapping (three
    corner holds, 2026-09-06)."""
    line = board.cmd("py (touch.available, touch.fingers, touch.w, touch.h, "
                     "touch.swap_xy, touch.flip_x, touch.flip_y)",
                     wait_for="PY ")
    # What the bring-up saw, named in the failure: the signature 0xB0 gave
    # (None: no answer), the bring-ups it took, the failed writes, its time.
    diag = board.cmd("py (touch.gsl_sig, touch.gsl_tries, touch.gsl_werr, touch.gsl_ms)",
                     wait_for="PY ")
    # Sideways as mounted: no swap, no flips. Upright: a quarter turn of it.
    way = ("1280, 800, False, False, False" if glass.rotated(board)
           else "800, 1280, True, True, False")
    assert line == "PY (True, 0, %s)" % way, (line, diag)
    # It signed, its writes all landed, and in at most the two bring-ups
    # moy_gsl_init allows (MOY_GSL_TRIES).
    sig, tries, werr, _ms = ast.literal_eval(diag[3:])
    assert sig == 0x5A5A5A5A and werr == 0 and 1 <= tries <= 2, diag
    # The mapping is the board's FITTED knobs (board.toml [profile.touch]'s
    # raw_* and its edges' bands over the sensor's 1664x896), and the kernel's
    # driver must carry exactly them -- a re-fit changes the profile, not this.
    from test_touch_mapping import knobs
    k = knobs("guition_p4")
    line = board.cmd("py (touch.raw_x0, touch.raw_y0, touch.raw_w, touch.raw_h, "
                     "touch.edge_w, touch.edge_h, touch.edges)", wait_for="PY ")
    # Upright the driver reads each axis off the other (moy_touch_map_turn);
    # the edges stay the controller's.
    raw = (k["RAW_X0"], k["RAW_Y0"], k["RAW_W"], k["RAW_H"])
    if not glass.rotated(board):
        raw = (raw[1], raw[0], raw[3], raw[2])
    assert line == "PY %r" % (raw + (k["EDGE_W"], k["EDGE_H"], k["EDGES"]),), line


def test_a_quiet_game_frame_rotates_one_rect(board):
    """The whole point of the rotated compositor: a running game pays ONE
    scale+rotate of the game canvas per frame, not a whole-frame rotate. Run
    a cart (fullscreen: the ws.spine.exit() calls first close the tour's windows),
    let it tick, and read the meters -- rect frames must have grown far more
    than full frames. Runs after the window tests on purpose: its exits leave
    the desk, which open_desk() at the end restores."""
    if not glass.rotated(board):
        pytest.skip("upright, the picture is the panel's own way up: no rotate")
    for _ in range(3):
        board.cmd("py ws.spine.exit()", wait_for="PY")
        board.drain(0.5)
    line = board.cmd("run Star Catcher", wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    board.drain(2.5)
    st = board.state()
    assert st.get("cart"), "the cart never started: %r" % st
    before = board.pyval("comp.rotate_stats()", strict=True)
    strips0 = board.pyval("comp.strip_stats()", strict=True)
    board.drain(2.0)
    after = board.pyval("comp.rotate_stats()", strict=True)
    strips1 = board.pyval("comp.strip_stats()", strict=True)
    # rotate_stats: (full frames, full_us, rect frames, rect_us, copies).
    full = after[0] - before[0]
    rect = after[2] - before[2]
    assert rect >= 20, (before, after)
    assert full <= 3, (before, after)
    # The bar strips are a rect list published at boot; a still bar rides no
    # play frame (a clock minute may land in the window: one).
    w, h = board.pyval("comp.size()", strict=True)
    strips = board.pyval("comp.strips()", strict=True)
    assert len(strips) == 1 and tuple(strips[0][:3]) == (0, 0, w), strips
    assert strips1[0] - strips0[0] <= 1, (strips0, strips1)
    board.cmd("py ws.spine.exit()", wait_for="PY")
    board.drain(1.5)
    assert not board.state().get("cart")
    board.cmd("py ws.home.open_desk()", wait_for="PY")     # leave the desk for the next test
    board.drain(0.5)


@pytest.mark.crashes_the_console
def test_a_service_that_faults_the_board_is_turned_off(board, tmp_path):
    a_service_that_faults_the_board_is_turned_off(board, tmp_path)
