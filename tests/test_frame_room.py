"""A frame the Python heap could not hold (`device/desktop_spine.console_frame`).

On the S3 boards the Python heap grows into PSRAM only while the C side keeps
its reserve (native/moy_kernel/moy_mem.h, THE HEAP), and the WM's caches -- the home's
retained frame, a dialog's held page -- are glass buffers in that same PSRAM.
On the Guition S3 they held enough of it that opening the Editor's Blocks
page ran the heap short on every frame and the page never drew. The frame
that raises MemoryError gives back one cache (the fit check's release) and
the next frame draws; with nothing left to give back the error stays the
frame's.
"""

import pytest

from runtime import host_canvas
from ws_helpers import build_ws

DT = 1 / 30


def _console(tmp_path):
    host_canvas.install()
    import desktop_spine
    ws = build_ws(tmp_path, font_scale=1, sys_size=(480, 320), panel_diagonal_in=3.5)
    for _ in range(4):
        ws.mark_dirty()
        ws.frame(DT)
    return ws, desktop_spine


def test_a_frame_the_heap_cannot_hold_gives_back_a_cache(tmp_path, monkeypatch):
    ws, spine = _console(tmp_path)
    lw = ws.launcher_layer
    assert lw._lib_cache is not None, "the home kept no retained frame to give back"
    real = ws.frame
    short = [True]

    def frame(dt):
        if short[0]:
            short[0] = False
            raise MemoryError("memory allocation failed")
        real(dt)

    monkeypatch.setattr(ws, "frame", frame)
    spine.console_frame(ws, DT)
    assert lw._lib_cache is None, "the retained frame was not given back"
    spine.console_frame(ws, DT)             # the next frame draws


def test_with_nothing_to_give_back_the_error_is_the_frame_s(tmp_path, monkeypatch):
    ws, spine = _console(tmp_path)

    def frame(dt):
        raise MemoryError("memory allocation failed")

    monkeypatch.setattr(ws, "frame", frame)
    monkeypatch.setattr(ws.wm, "release_cache", lambda: False)
    with pytest.raises(MemoryError):
        spine.console_frame(ws, DT)
