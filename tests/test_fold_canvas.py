"""DeviceCanvas's fold branch, EXECUTED on the host.

Every S3 composites a cart's small canvas through the game fold (moy_fold.h):
`blit_game` snapshots the game rect into a scratch and arms the fold, and the
flush synthesizes the bands from the snapshot instead of the root. The host's
compositor has no fold, so `blit_game`'s first branch ran on the boards alone.
Here it runs over `fold_host.FoldCompositor` -- the host compositor with an S3
panel's fold verbs over the real moy_fold.c -- and the glass the bands make is
held to the composite the other tiers draw: the fold is a data path, never a
picture of its own.

The bezel is the colour the WM names (`wm.bezel`, the theme's desktop),
under the fold as on every other tier: the canvas tells the fold when it
moves (`bezel_wire`, moy_fold_bezel).
"""

import pytest

from runtime import host_canvas

host_canvas.install()
import device_canvas as dc                                  # noqa: E402

fold_host = pytest.importorskip("fold_host")

W, H = 320, 240


def _game(w, h, owner=None, seed=0):
    """A run's canvas with a picture no two rows share. With an `owner` it is
    a glass row on loan, as a board makes one: 64-byte aligned, so the
    snapshot rides the modelled DMA engine; without, a plain buffer, which
    the fold memcpys unless it happens to be aligned."""
    gc = host_canvas.make_canvas(w, h, owner=owner)
    for i in range(0, w, 7):
        gc.rect(i, (i * 3 + seed) % h, 5, 9, 1 + (i // 7 + seed) % 15)
    gc.rect(0, 0, w, 1, 7)
    gc.rect(0, h - 1, w, 1, 8)
    return gc


def _plain(gc, ox, oy, scale, src=None, bezel=0):
    """The composite every other tier draws: the same canvas class, no fold."""
    cv = dc.DeviceCanvas(host_canvas.HostCompositor(W, H))
    cv.bezel = bezel
    cv.blit_game(gc, ox, oy, scale, src=src)
    return bytes(cv._buf)


def _folding():
    comp = fold_host.FoldCompositor(W, H)
    return comp, dc.DeviceCanvas(comp)


CASES = [
    ((128, 128), 40, 10, 1, None),
    ((128, 128), 32, 0, 1, (8, 4, 100, 110)),     # a cart's view: sx, sy, stride
    ((160, 120), 0, 0, 2, None),
    ((128, 120), 32, 0, 2, (0, 0, 128, 120)),
    ((96, 64), 16, 24, 3, (4, 2, 88, 60)),
]


@pytest.mark.parametrize("owner", [None, "fold_run"])
@pytest.mark.parametrize("size,ox,oy,scale,src", CASES)
def test_the_folded_glass_is_the_composite_the_other_tiers_draw(
        owner, size, ox, oy, scale, src):
    comp, cv = _folding()
    gc = _game(*size, owner=owner)
    root = bytes(cv._buf)
    cv.blit_game(gc, ox, oy, scale, src=src)
    assert bytes(cv._buf) == root, "a folded frame leaves the root alone"
    if owner is not None:
        assert cv._snap_live, "an aligned snapshot is a copy in flight"
    cv.sync_back()
    assert not cv._snap_live
    comp.flush()
    assert comp.folded == 1
    assert bytes(comp.glass) == _plain(gc, ox, oy, scale, src)
    if owner is not None:
        dc._owner_done(owner)


def test_the_cart_writes_its_canvas_only_after_the_snapshot_landed():
    """The snapshot is a DMA that lands at its completion; sync_back (every
    Player tick's re-point) is the fence before the cart's next write."""
    comp, cv = _folding()
    gc = _game(128, 128, owner="fold_fence")
    want = _plain(gc, 40, 10, 1)
    cv.blit_game(gc, 40, 10, 1)
    assert comp.fold.h_dma_submits() == 1
    cv.sync_back()
    gc.rect(0, 0, 128, 128, 9)              # the cart's next frame
    comp.flush()
    assert bytes(comp.glass) == want
    dc._owner_done("fold_fence")


def test_geometry_the_fold_refuses_is_composited_into_the_root():
    """A rect off the panel's edge is refused with nothing latched, and the
    composite below the fold's branch draws it, clipped, as on every tier."""
    comp, cv = _folding()
    gc = _game(128, 128)
    cv.blit_game(gc, 250, 10, 1)
    comp.flush()
    assert comp.folded == 0
    assert bytes(comp.glass) == bytes(cv._buf) == _plain(gc, 250, 10, 1)


def test_an_overlay_disarms_and_paints_over_the_composite():
    """console.py disarms before a banner paints the root over the game: the
    composite the fold skipped lands in the root first."""
    comp, cv = _folding()
    gc = _game(128, 128)
    cv.blit_game(gc, 40, 10, 1)
    comp.disarm_scale_fold()
    cv.rect(0, 200, W, 20, 12)
    comp.flush()
    assert comp.folded == 0
    plain = dc.DeviceCanvas(host_canvas.HostCompositor(W, H))
    plain.blit_game(gc, 40, 10, 1)
    plain.rect(0, 200, W, 20, 12)
    assert bytes(comp.glass) == bytes(plain._buf)


def test_a_view_snapshots_into_the_runs_scratch_and_a_runs_end_gives_it_back():
    comp, cv = _folding()
    gc = _game(128, 128, owner="fold_view")
    cv.take_fold(128, 128)                   # the run's start
    first = cv._snap_scratch
    assert (first._w, first._h) == (128, 128)
    cv.blit_game(gc, 40, 10, 1)
    assert cv._snap_scratch is first, "the first frame takes the start's"
    cv.sync_back()
    comp.flush()
    cv.blit_game(gc, 40, 10, 1, src=(8, 4, 100, 110))
    scr = cv._snap_scratch
    assert scr is first, "a view's fewer rows snapshot into the same scratch"
    cv.sync_back()
    comp.flush()
    assert comp.folded == 2 and comp.fold.h_dma_installed()
    assert bytes(comp.glass) == _plain(gc, 40, 10, 1, src=(8, 4, 100, 110))
    wide = _game(160, 120, owner="fold_wide")
    cv.blit_game(wide, 0, 0, 2)
    assert cv._snap_scratch is not first and first._buf is None, \
        "another stride's shape: the old one went back"
    assert (cv._snap_scratch._w, cv._snap_scratch._h) == (160, 120)
    cv.sync_back()
    comp.flush()
    dc._owner_done("fold_wide")
    scr = cv._snap_scratch
    cv.release_fold()
    assert cv._snap_scratch is None and scr._buf is None
    assert not comp.fold.h_dma_installed(), "the engine goes with the run"
    cv.blit_game(gc, 40, 10, 1)              # the next run makes them again
    cv.sync_back()
    comp.flush()
    assert comp.folded == 4
    assert bytes(comp.glass) == _plain(gc, 40, 10, 1)
    dc._owner_done("fold_view")


def test_a_canvas_without_the_fold_takes_no_snapshot():
    cv = dc.DeviceCanvas(host_canvas.HostCompositor(W, H))
    cv.take_fold(128, 128)
    assert cv._snap_scratch is None


def test_the_fronts_scratch_is_blit_games_own():
    """The kernel's front snapshots into the scratch blit_game would: the
    whole game canvas, and sync_back fences the front's last copy."""
    comp, cv = _folding()
    fb = cv.front_scratch(128, 128)
    assert len(fb) == 2 * 128 * 128 and cv._snap_live
    assert cv.front_scratch(128, 128) is not None
    assert (cv._snap_scratch._w, cv._snap_scratch._h) == (128, 128)
    cv.sync_back()
    assert not cv._snap_live


def _px(buf, x, y):
    return buf[2 * (y * W + x)] | buf[2 * (y * W + x) + 1] << 8


def test_the_folds_bezel_is_the_colour_the_wm_names():
    """The glass around a folded game is the theme's desktop the WM names,
    as the composite every other tier draws: the canvas tells the fold the
    colour when it moves (a look change), and a frame where it did not move
    tells it nothing."""
    comp, cv = _folding()
    told = []
    fold_bezel = comp.fold_bezel
    comp.fold_bezel = lambda c: (told.append(c), fold_bezel(c))
    gc = _game(128, 128)
    for bezel in (5, 5, 9):
        cv.bezel = bezel
        cv.blit_game(gc, 40, 10, 1)
        cv.sync_back()
        comp.flush()
        want = cv._col(bezel)
        assert want != 0
        assert _px(comp.glass, 0, 0) == want, "the glass corner is the bezel"
        assert _px(comp.glass, W - 1, H - 1) == want
        assert _px(comp.glass, 39, 10) == want, "beside the game"
        assert bytes(comp.glass) == _plain(gc, 40, 10, 1, bezel=bezel)
    assert comp.folded == 3
    assert told == [cv._col(5), cv._col(9)], "told when it moved, and only then"
    # An overlay's disarm composites the skipped frame in the same colour.
    cv.blit_game(gc, 40, 10, 2)
    comp.disarm_scale_fold()
    comp.flush()
    assert comp.folded == 3
    assert _px(comp.glass, 0, 0) == cv._col(9)
    assert bytes(comp.glass) == _plain(gc, 40, 10, 2, bezel=9)


def test_the_fronts_bezel_is_the_one_the_console_paints():
    """The kernel's front is handed the letterbox as the glass holds it
    (desktop_spine's binder, `bezel_wire`), and the fold the front arms
    paints it: the bands of the front's arm, over the scratch the binder
    hands it, are the composite the console draws in that colour."""
    comp, cv = _folding()
    gc = _game(128, 96, owner="fold_front")
    cv.bezel = 12
    bz = cv.bezel_wire()
    assert bz == cv._col(12) != 0
    scr = cv.front_scratch(gc.w, gc.h)
    # moy_glass.front's banded fold present: the bezel set at the bind, the
    # game canvas snapshotted into the scratch, the bands from it
    comp.fold_bezel(bz)
    comp.snap_scale_fold(gc._buf, 0, scr, gc.w, gc.h, 0, gc.w, 32, 24, 2)
    comp.snap_fence()
    comp.flush()
    assert comp.folded == 1
    assert _px(comp.glass, 0, H - 1) == bz, "the glass corner is the bezel"
    assert bytes(comp.glass) == _plain(gc, 32, 24, 2, bezel=12)
    cv.sync_back()
    dc._owner_done("fold_front")


def test_a_lent_canvas_shows_every_frame_whole():
    """A run whose next frame starts with a clear in a declared colour lends
    its canvas to the fold: no copy, the frame drawn in the other buffer. The
    panel may read the last picture as late as the next frame is drawn, and
    it is that picture; a frame that does not clear goes on in it."""
    comp, cv = _folding()
    gc, twin = _game(128, 128, owner="fold_lent"), _game(128, 128)
    cv.take_fold(128, 128)
    seen = set()
    #        the clear, what the run declares for the next frame, an overlay
    plan = [(None, 3, False), (3, 3, False), (3, 3, True), (3, 5, False), (5, 6, False),
            (9, 6, False),          # another colour than the one it was lent for
            (None, 6, False),       # no clear: the picture under it stays
            (None, -1, False), (None, -1, False), (4, 4, False), (4, 4, False)]
    want = None
    for n, (clear, ahead, over) in enumerate(plan):
        gc.sync_back()
        cv.sync_back()
        if clear is None and want is not None:
            comp.flush()                    # the feed the frame waits for
            assert bytes(comp.glass) == want, n
        if gc.lent is not None:
            cv.turn(gc, clear is not None)
        if clear is not None:
            gc.cls(clear, True)
            gc.cls_land()
            twin.cls(clear)
        for c in (gc, twin):
            c.rect(n * 9, n * 5, 20, 12, 1 + n)
        if clear is not None and want is not None:
            comp.flush()                    # as late as it can be
            assert bytes(comp.glass) == want, n
        assert bytes(gc._buf) == bytes(twin._buf), n
        gc.ahead = ahead
        cv.blit_game(gc, 32, 0, 1)
        cv.blit_game(gc, 32, 0, 1)          # a repaint with no new frame
        assert (gc.lent is not None) is (ahead >= 0), n
        want = _plain(gc, 32, 0, 1)
        if over:
            comp.disarm_scale_fold()
            assert bytes(cv._buf) == want, n
        seen.add(id(gc._buf))
    assert len(seen) == 2 and comp.folded >= len(plan) - 2
    assert gc.ahead == 4 and gc.lent is not None
    cv.release_fold()                       # the run ends with its canvas lent
    assert gc.lent is None
    gc.cls(4, True)                         # and the next one clears it itself
    gc.cls_land()
    twin.cls(4)
    assert bytes(gc._buf) == bytes(twin._buf)
    dc._owner_done("fold_lent")
