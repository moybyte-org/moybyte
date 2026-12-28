"""An S3 panel's game fold on the host: `FoldCompositor` is the host
compositor (`runtime/host/host_canvas.py`) with the fold verbs a banded
board's compositor carries (modmoy_glass_banded.c forwards them to moy_lcd /
moy_axs), each over the REAL native/moy_flush/moy_fold.c. DeviceCanvas probes
for those verbs, so over this compositor `blit_game`, `front_scratch`,
`release_fold` and `sync_back`'s snapshot fence take the branches every S3
takes, and the picture the glass shows is the fold's own bands.

The C is the flush harness's build (tests/test_moy_flush_c.py, `build(shared=
True)`): moy_fold.c compiled unmodified against the stub ESP-IDF, its snapshot
DMA a modelled engine on a virtual clock. The fold's state is file scope, one
per board, so each compositor loads a copy of the library of its own: a test
never inherits another's arm, snapshot engine or semaphores.
"""

import ctypes
import os
import shutil
import tempfile

import test_moy_flush_c
from runtime import host_canvas

_LIB_PATH = None
_V = ctypes.c_void_p
_SZ = ctypes.c_size_t
_I = ctypes.c_int
_B = ctypes.c_bool

_SIGS = {
    "moy_fold_arm_snap": ([_V, _SZ, _SZ, _V, _SZ, _I, _I, _I, _I, _I, _I, _I,
                           _I, _I, ctypes.POINTER(_B)], _B),
    "moy_fold_fence": ([], None),
    "moy_fold_snap_fence": ([], None),
    "moy_fold_snap_release": ([], None),
    "moy_fold_disarm": ([], _B),
    "moy_fold_consume": ([], _B),
    "moy_fold_end": ([], None),
    "moy_fold_composite": ([_V, _I, _I], None),
    "moy_fold_band": ([_V, _I, _I, _I], None),
    "moy_fold_bezel": ([ctypes.c_uint16], None),
    "moy_fold_keep": ([_V, _I, _B], _B),
    "moy_fold_last_into": ([_V, _I, _V, _I, ctypes.POINTER(_I), _B], None),
    "h_harness_init": ([ctypes.c_char_p], None),
    "h_set_watchdog": ([ctypes.c_int64], None),
    "h_dma_installs": ([], _I),
    "h_dma_installed": ([], _B),
    "h_dma_submits": ([], _I),
}


def _lib():
    """A fresh copy of the harness library: its own fold, engine and clock."""
    global _LIB_PATH
    if _LIB_PATH is None:
        path, why = test_moy_flush_c.build(shared=True)
        if path is None:
            test_moy_flush_c.require_harness()      # skips or fails, loudly
            raise RuntimeError(why)
        _LIB_PATH = path
    fd, copy = tempfile.mkstemp(suffix=".so", prefix="moy_fold_")
    os.close(fd)
    shutil.copyfile(_LIB_PATH, copy)
    lib = ctypes.CDLL(copy)
    os.unlink(copy)                      # mapped: the name is not needed
    for name, (args, res) in _SIGS.items():
        fn = getattr(lib, name)
        fn.argtypes = args
        fn.restype = res
    lib.h_harness_init(b"host")
    lib.h_set_watchdog(10 ** 15)         # a host run is not a bounded scenario
    return lib


def _addr(buf):
    """The address of a writable buffer's first byte, holding no export: the
    glass releases a row's view at its end, which an export would refuse."""
    return ctypes.addressof((ctypes.c_char * len(buf)).from_buffer(buf))


class FoldCompositor(host_canvas.HostCompositor):
    """The host compositor with an S3 panel's fold (moy_fold.h). `flush` is
    the panel's frame: a folded one is synthesized band by band from the
    snapshot (`moy_fold_band`, the T-Deck's straight-through form) into
    `glass`, any other copies the buffer there. The buffer itself is the
    root, as on a board: a folded frame leaves it as it was."""

    BAND_ROWS = 20                       # a bounce slot's rows

    def __init__(self, w, h):
        super().__init__(w, h)
        self.fold = _lib()
        self.glass = bytearray(len(self._buf))
        self.folded = 0                  # frames the bands made

    def fold_fence(self):
        self.fold.moy_fold_fence()

    def snap_scale_fold(self, live, live_off, scratch, vw, vh, sx, sstride,
                        ox, oy, scale):
        """modmoy_lcd.c's arm_fold_snap: True when the snapshot is a copy in
        flight, ValueError for geometry the fold refuses."""
        async_copy = _B(False)
        if live_off < 0 or not self.fold.moy_fold_arm_snap(
                _addr(live), len(live), live_off, _addr(scratch), len(scratch),
                vw, vh, sx, sstride, ox, oy, scale, self._w, self._h,
                ctypes.byref(async_copy)):
            raise ValueError("fold geometry")
        return async_copy.value

    def snap_fence(self):
        self.fold.moy_fold_snap_fence()

    def fold_bezel(self, wire):
        """modmoy_glass_banded.c's fold_bezel: the colour outside the game."""
        self.fold.moy_fold_bezel(wire)

    def disarm_scale_fold(self):
        """modmoy_lcd.c's disarm_fold: an overlay is about to paint the root,
        so the skipped composite lands in it first."""
        if self.fold.moy_fold_disarm():
            self.fold.moy_fold_composite(_addr(self._buf), self._w, self._h)

    def fold_release(self):
        self.fold.moy_fold_snap_release()

    def flush(self):
        w, h = self._w, self._h
        if not self.fold.moy_fold_consume():
            self.glass[:] = self._buf
            return
        slot = bytearray(2 * w * self.BAND_ROWS)
        for y in range(0, h, self.BAND_ROWS):
            rows = min(self.BAND_ROWS, h - y)
            self.fold.moy_fold_band(_addr(slot), w, y, rows)
            self.glass[2 * w * y:2 * w * (y + rows)] = slot[:2 * w * rows]
        self.fold.moy_fold_end()
        self.folded += 1


class KeptFoldCompositor(FoldCompositor):
    """...with the root's two buffers in turn and the KEPT GLASS
    (moy_fold_keep): a frame that keeps the glass around the game ships the
    game's rect alone unless its caller said it changed, as moy_fold_window
    decides, so what only one buffer holds, or nobody told, shows."""

    def __init__(self, w, h):
        FoldCompositor.__init__(self, w, h)
        self.fbs = [self._buf, bytearray(len(self._buf))]
        self.disarms = 0
        self.rect = self.kept = None     # the arm's game rect; what keep_fold said
        self.windows = 0                 # frames that shipped the game alone

    def snap_scale_fold(self, live, live_off, scratch, vw, vh, sx, sstride,
                        ox, oy, scale):
        self.kept = None
        self.rect = (ox, oy, vw * scale, vh * scale)
        return FoldCompositor.snap_scale_fold(self, live, live_off, scratch, vw, vh, sx,
                                              sstride, ox, oy, scale)

    def keep_fold(self, changed):
        """modmoy_glass_banded.c's keep_fold."""
        if not self.fold.moy_fold_keep(_addr(self._buf), self._w, changed):
            return -1
        self.kept = changed
        return self.disarms

    def disarm_scale_fold(self):
        if self.fold.moy_fold_disarm():
            self.disarms += 1
            self.fold.moy_fold_composite(_addr(self._buf), self._w, self._h)

    def copy_last_into(self, buf, stride, x, y, w, h, lx=0, ly=0, marks=False):
        """modmoy_glass_banded.c's, over the buffer the last frame drew into."""
        last = self.fbs[1]
        for r in range(h):
            a, b = 2 * ((y + r) * self._w + x), 2 * ((ly + r) * stride + lx)
            buf[b:b + 2 * w] = last[a:a + 2 * w]
        self.fold.moy_fold_last_into(_addr(buf), stride, _addr(last), self._w,
                                     (_I * 6)(lx, ly, x, y, w, h), marks)
        return True

    def flush(self):
        was, n = bytes(self.glass), self.folded
        FoldCompositor.flush(self)
        if self.folded > n and self.kept is False:
            x, y, w, h = self.rect
            now, self.glass[:] = bytes(self.glass), was
            for r in range(y, y + h):
                a = 2 * (r * self._w + x)
                self.glass[a:a + 2 * w] = now[a:a + 2 * w]
            self.windows += 1
        self.kept = None
        self.fbs.reverse()
        self._buf = self.fbs[0]
