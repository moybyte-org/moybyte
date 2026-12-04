"""DeviceCanvas's fold branch, EXECUTED on the host.

Every S3 composites a cart's small canvas through the game fold (moy_fold.h):
`blit_game` snapshots the game rect into a scratch and arms the fold, and the
flush synthesizes the bands from the snapshot instead of the root. The host's
compositor has no fold, so `blit_game`'s first branch ran on the boards alone.
Here it runs over `fold_host.FoldCompositor` -- the host compositor with an S3
panel's fold verbs over the real moy_fold.c -- and the glass the bands make is
held to the composite the other tiers draw: the fold is a data path, never a
picture of its own.

The bezel is index 0 throughout: the fold's bands outside the game are black
(moy_fold_composite), whatever colour the WM names.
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


def _plain(gc, ox, oy, scale, src=None):
    """The composite every other tier draws: the same canvas class, no fold."""
    cv = dc.DeviceCanvas(host_canvas.HostCompositor(W, H))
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


def test_a_new_view_reshapes_the_snapshot_and_a_runs_end_gives_it_back():
    comp, cv = _folding()
    gc = _game(128, 128, owner="fold_view")
    cv.blit_game(gc, 40, 10, 1)
    first = cv._snap_scratch
    assert (first._w, first._h) == (128, 128)
    cv.sync_back()
    comp.flush()
    cv.blit_game(gc, 40, 10, 1, src=(8, 4, 100, 110))
    scr = cv._snap_scratch
    assert scr is not first and first._buf is None, "the old shape went back"
    assert (scr._w, scr._h) == (128, 110), "the canvas's stride, the view's rows"
    cv.sync_back()
    comp.flush()
    assert comp.folded == 2 and comp.fold.h_dma_installed()
    cv.release_fold()
    assert cv._snap_scratch is None and scr._buf is None
    assert not comp.fold.h_dma_installed(), "the engine goes with the run"
    cv.blit_game(gc, 40, 10, 1)              # the next run makes them again
    cv.sync_back()
    comp.flush()
    assert comp.folded == 3
    assert bytes(comp.glass) == _plain(gc, 40, 10, 1)
    dc._owner_done("fold_view")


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
