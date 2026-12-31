# Map (grep -n a name to jump there):
#   P4SystemCanvas                   the P4 system canvas: PPA fill, scale and present
#   P4SystemCanvas.enable_ppa        probe and register the PPA
#   P4SystemCanvas.set_crisp_scale   Game picture, Sharp
#   P4SystemCanvas.present_frame     a compiled cart's frame on the PPA
#   P4SystemCanvas.blit_strip_async  the drag stamp-defer hook
#   run_ppa_smoke                    A/B the PPA against the CPU blit
"""The ESP32-P4 SYSTEM canvas (the P4 silicon tier's Python half): the shared
system-surface contract over the DSI framebuffer, plus the hardware PPA
composite hooks the shared WM probes for.

Born inside the Waveshare 7B's `moy_runtime.py` (#58/#73) and promoted here
on 2026-09-06, the day the Guition JC8012P4A1C became its second consumer
(Phase C, docs/board_ports_2026-08.md). Nothing in it is a board's: the PPA is
the P4's, `moy_ppa` is the silicon tier's (native/p4), and the composite
arithmetic reads the canvas sizes it is handed. What IS a board's -- the
compositor's backlight, the touch driver, the canvas sizes -- stays in each
board's `moy_runtime.py`, which constructs this class.

The two-domain seam (#39) as it runs on both P4 boards:

  * `P4SystemCanvas` -- the SYSTEM canvas: a DeviceCanvas (RGB565 + native
    moy_gfx) drawing DIRECTLY into the DSI scan-out framebuffer, plus what a
    system surface must add over a game canvas: a settings-chosen font_scale
    (native text kernel's scale arg), font-scale-carrying layers (window
    buffers, the bar cache), and the two native composite hooks the shared
    presentation code probes for -- blit_game (the windowed WM's game->window
    viewport, wm_paint._blit_game) and blit_cover (the wallpaper's
    cover-crop desktop backdrop, wallpaper._backdrop_blit) -- each ONE
    moy_gfx.blit565_scale call over the game canvas's RGB565 buffer, or the
    PPA's DMA where it wins (upscale composites only; the README of either
    board carries the measurements).
  * the GAME canvas stays a plain 320x240 DeviceCanvas over an off-screen
    buffer; carts + make_api are byte-identical to the T-Deck's.
"""

try:
    from device_canvas import (DeviceCanvas, SystemCanvas, _LayerComp, _IN_PLACE,
                               _ST_N_FILL, _ST_N_TEXT, _room, _glass_mod)
    from device_util import _ticks_ms, _ticks_diff
except ImportError:  # pragma: no cover - host package lane
    from device.device_canvas import (DeviceCanvas, SystemCanvas, _LayerComp, _IN_PLACE,
                                      _ST_N_FILL, _ST_N_TEXT, _room, _glass_mod)
    from device.device_util import _ticks_ms, _ticks_diff


class P4SystemCanvas(SystemCanvas):
    """The P4 SYSTEM canvas: the shared system-surface contract (#39/#73 --
    font_scale text, font-scale layers, blit_cover: ONE body in device_canvas'
    SystemCanvas) over the DSI framebuffer, plus what only this board has:
    the PPA hardware-composite hooks the shared WM probes for."""

    # Hardware PPA (pixel accelerator) module, set by enable_ppa() once at boot;
    # a class attribute so the one system canvas AND its layers share it, and a
    # PPA error demotes to the CPU kernel globally. None = CPU-only (blit565).
    _ppa = None

    # The PSRAM (L2) cache line every snapshot span is aligned to: the start's
    # (moy_l2.h's MOY_L2_LINE), which enable_ppa reads from
    # moy_ppa.CACHE_LINE; tests/test_p4_display.py pins the two equal.
    CACHE_LINE = 64
    HOME_FRAME_STAYS = True     # under an app (LauncherHomeLayer.left): PSRAM holds both

    @classmethod
    def enable_ppa(cls):
        """Probe + register the P4 PPA once (run_desktop calls this after the
        panel is up). Returns True if hardware compositing is live."""
        try:
            import moy_ppa
            cls.CACHE_LINE = moy_ppa.CACHE_LINE
            if moy_ppa.init():
                cls._ppa = moy_ppa
                _IN_PLACE[0] = getattr(moy_ppa, "shift_in", None)
                return True
        except Exception as exc:  # noqa: BLE001 -- any failure -> CPU kernel
            print("Moybyte P4 PPA unavailable:", exc)
        cls._ppa = None
        _IN_PLACE[0] = None
        return False

    def __init__(self, comp, font_scale=1):
        self._later = [None] * 9        # strokes_later's
        SystemCanvas.__init__(self, comp, font_scale=font_scale)
        # The games' canvases', which the spine makes with it: a background
        # layer comes by the GDMA while the update runs (moy_ppa_k_layer).
        self.layer_copy_async = True
        # The root's staleness horizon = the panel's ACTUAL buffer rotation
        # (3 with the #58 render-overlap triple buffer, 2 on an older moy_dsi
        # build, 1 in the single-buffer degrade). Every partial-paint streak
        # (_retained_n in wm_windowed/launcher_layer) reads this.
        # A compositor whose paint target PERSISTS (the rotated one: the
        # console paints one landscape buffer and the scan buffers are its
        # rotated copies) says so; otherwise the horizon is the ping-pong.
        n = getattr(comp, "retained_frames", None)
        if n is None:
            n = len(getattr(comp, "_fbs", ()) or ())
        if n:
            self.RETAINED_FRAMES = n
        # A compositor that presents DESCRIBED frames (the rotated one) takes
        # the WM's damage rects straight; the root's coordinates are the paint
        # buffer's. Absent otherwise, so the WM's probe finds nothing to feed.
        nd = getattr(comp, "note_damage", None)
        if nd is not None:
            self.note_damage = nd
        # ...and the bar strips it presents as rects of their own: set on
        # relayout, each rotated when the shell says its pixels moved.
        ss = getattr(comp, "set_strips", None)
        if ss is not None:
            self.set_strips = ss
            self.strip_moved = comp.strip_moved
        # A compositor that queues a frame's show behind its stamp shows the
        # landed ones when asked mid-draw: the WM asks before a drag's
        # restore and once it has run, so the refresh that takes a stamped
        # frame on glass comes before the next frame claims the buffer it
        # leaves.
        sl = getattr(comp, "show_landed", None)
        if sl is not None:
            self.show_landed = sl
        # The quiet-frame snapshot (sync_back / _gates_unchanged): the two
        # native gate counters and this surface's clears, as three ints so a
        # play frame builds no tuple. -1 = no frame yet, never "unchanged".
        self._clears = 0
        # The cart-view crop scratch, pooled across frames. Its OWN name: the
        # base class's `_view_scratch` on the same object is a _LayerComp
        # (`._w`/`.framebuffer()`), this one a DeviceCanvas (`.w`/`._buf`), and
        # one name for two shapes is a crash waiting for the day blit_game
        # stops being fully overridden here.
        self._view_crop = None
        self._q_fill = -1
        self._q_text = -1
        self._q_clears = -1
        # A compiled cart's frame (present_frame): the scratch's patch
        # picture, viewed once per scratch rather than sliced every frame, the
        # frame's patches, and its composite for the rotated compositor's
        # paint route, bound once.
        self._pic = None
        self._pic_for = None
        self._fr = None
        self._fr_patches = [0] * 24       # six numbers a patch, four at most
        self._paint_frame_fn = self._paint_frame
        _room(self)                       # device_canvas._MAP_SIZES says why

    def cls(self, c=0, ahead=False):
        # Counted, because a clear is the one whole-surface write the native
        # gates cannot see: on the PPA it is moy_ppa.fill, on the CPU a direct
        # moy_gfx.fill -- neither is a gated verb. The PLAY world's letterbox
        # is a cls (composite_game, twice per game open), and with it
        # invisible the frame read as quiet, so only the game rect reached the
        # scan buffers and the two of them kept different Library pixels in
        # the bezel: the flicker behind a fullscreen game (owner, Guition P4,
        # 2026-09-09).
        self._clears += 1
        return SystemCanvas.cls(self, c, ahead)

    def set_crisp_scale(self, on):
        """Settings -> Game picture, Sharp (probed by the console's crisp-pixels
        setter): the game composite (moy_glass.game_composite, one C body for
        this canvas, the rotated compositor's paint route and the kernel's
        front) goes nearest-neighbour instead of the PPA's fixed bilinear
        scaler, whose smear pixel art shows -- the palette-based frames.
        A compiled cart's direct-colour frame (present_frame) keeps the
        bilinear scale either way. Turning crisp OFF returns the crisp
        path's SRAM bounce bands to the internal heap -- that pool is the
        Lua allocator's first choice, so a mode nobody has on must not tax
        it."""
        on = bool(on)
        _glass_mod.game_crisp(on)
        ppa = self._ppa
        if not on and ppa is not None:
            rel = getattr(ppa, "crisp_release", None)
            if rel is not None:
                try:
                    rel()
                except Exception:  # noqa: BLE001 -- freeing is best-effort
                    pass

    # Below this many pixels a CPU fill wins outright: the rect is cache-resident
    # and the PPA's ~60us submit cost dominates. Measured on glass 2026-07-26 --
    # 128x64 CPU 0.07ms vs PPA 0.15ms; 200x100 CPU 0.72ms vs PPA 0.19ms.
    PPA_FILL_MIN_PX = 16384

    def ppa_fill(self, x, y, w, h, col):
        """Clear a block on the PPA DMA engine. True if it took it (#155).

        Worth having even though a 1:1 PPA COPY measured a wash against the CPU:
        a copy moves the same bytes either way, but a CPU fill pays an extra
        cache-line READ per line (write-allocate on PSRAM) that the DMA does not.
        So a fill is the one op where DMA does strictly LESS memory traffic --
        measured 18.0ms -> 3.6ms for the full screen."""
        return self._fill_on(self, x, y, w, h, col)

    def lend_fill(self, cv):
        """A game's clear is its frame's largest write, and by the CPU it also
        puts the picture in the cache in place of what the rest of the frame
        reads."""
        on = self._fill_on
        cv.fill_by(lambda x, y, w, h, col: on(cv, x, y, w, h, col))

    def _fill_on(self, cv, x, y, w, h, col):
        ppa = self._ppa
        if ppa is None or w <= 0 or h <= 0 or w * h < self.PPA_FILL_MIN_PX:
            return False
        fill = getattr(ppa, "fill", None)
        if fill is None:
            return False              # older firmware: CPU path
        try:
            return bool(fill(cv._buf, cv._stride, cv._bh,
                             x, y, w, h, col))
        except Exception as exc:  # noqa: BLE001 -- a real error demotes for good
            print("Moybyte P4 PPA fill failed -> CPU:", exc)
            P4SystemCanvas._ppa = None
            return False

    # The least copy the AXI GDMA takes in blit_strip: below it the engine's
    # install round trip is a large share of the copy.
    GDMA_COPY_MIN = 65536

    def blit_strip(self, layer, dst_x=0, dst_y=0):
        """SystemCanvas.blit_strip, with a picture as wide as this surface at
        its left edge, moved by the AXI GDMA (`moy_ppa.copy`): the rows they
        share are one contiguous span in both buffers -- a full-screen
        window's stamp, and a band of the glass taken into a layer as wide
        (a scrim's snapshot, `dst_y` negative). On the Waveshare's 1024x600
        glass a whole screen is ~12 ms against the CPU's ~26 (the copy_last
        measurements, docs/surface_model_v1.md §14.5). Any other placement,
        an engine-less build or a span the engine refuses is the CPU's copy."""
        ppa = self._ppa
        w = self.w
        if (ppa is not None and dst_x == 0 and layer.w == w and self._ox == 0
                and self._oy == 0 and self._stride == w
                and getattr(layer, "_stride", w) == w
                and getattr(layer, "_ox", 0) == 0 and getattr(layer, "_oy", 0) == 0):
            r0 = -dst_y if dst_y < 0 else 0     # the picture's first row shown
            d0 = dst_y if dst_y > 0 else 0
            rows = min(layer.h - r0, self.h - d0)
            n = 2 * w * rows
            cp = getattr(ppa, "copy", None)
            if cp is not None and n >= self.GDMA_COPY_MIN:
                self.flush_batch()
                if hasattr(layer, "flush_batch"):
                    layer.flush_batch()
                try:
                    if cp(self._buf, layer._buf, 2 * w * d0, n, 2 * w * r0):
                        return
                except Exception:  # noqa: BLE001 -- a short buffer: the CPU's copy
                    pass
        SystemCanvas.blit_strip(self, layer, dst_x, dst_y)

    # The least block blit_strip_rect hands the 2D-DMA (`moy_ppa.fbcpy`):
    # below it the cache work on the destination's whole rows and the submit
    # cost more than the CPU's copy. None: every block is the CPU's.
    FBCPY_MIN_PX = 65536

    def blit_strip_rect(self, layer, dst_x, dst_y, rx, ry, rw, rh):
        """SystemCanvas.blit_strip_rect, a block of FBCPY_MIN_PX or more moved
        by the 2D-DMA (`moy_ppa.fbcpy`, blocking): a backdrop's band put back
        under the home's cards. Any other block, an engine-less build or a
        block the engine refuses is the CPU's copy."""
        ppa = self._ppa
        mn = self.FBCPY_MIN_PX
        if (ppa is not None and mn is not None and rw * rh >= mn and self._ox == 0
                and self._oy == 0 and getattr(layer, "_stride", layer.w) == layer.w):
            x0 = rx if rx > dst_x else dst_x
            y0 = ry if ry > dst_y else dst_y
            x1 = min(rx + rw, dst_x + layer.w, self.w)
            y1 = min(ry + rh, dst_y + layer.h, self.h)
            if x0 < 0:
                x0 = 0
            if y0 < 0:
                y0 = 0
            fb = getattr(ppa, "fbcpy", None)
            if fb is not None and x1 > x0 and y1 > y0 and (x1 - x0) * (y1 - y0) >= mn:
                self.flush_batch()
                ba = getattr(layer, "_batch_arr", None)
                if ba is not None and ba[0] > 4:
                    layer.flush_batch()
                try:
                    if fb(self._buf, self._stride, self._bh, x0, y0, layer._buf, layer.w,
                          layer.h, x0 - dst_x, y0 - dst_y, x1 - x0, y1 - y0):
                        return
                except Exception:  # noqa: BLE001 -- a short buffer: the CPU's copy
                    pass
        SystemCanvas.blit_strip_rect(self, layer, dst_x, dst_y, rx, ry, rw, rh)

    # new_layer is DeviceCanvas.new_layer's one body (the SystemCanvas
    # _make_layer hook constructs this class); its COMPACT-FIRST pre-collect
    # matters MORE here -- a collect on the P4 desk is ~55ms and the bar's
    # 1024x18 strip cache builds layers twice per gesture -- and the copy this
    # class used to carry had lost the cart-palette rider AND (2026-07-25, on
    # glass) once the RETAINED_FRAMES = 1 pin: a picker drag shifted by ~twice
    # the real delta and ghosted every card. That is why there is no copy.

    # -- the native composite hooks (probed via getattr by the shared code) ----

    def _land_marked(self):
        """A game this frame marked already (another window's) lands before
        the next one's frame takes the scratch it is painted from."""
        if getattr(self._comp, "rotated", False):
            self._comp.disarm_scale_fold()

    # `blit_game` takes a scale that is no whole number, of whole sixteenths
    # (the PPA's step): `FullscreenStackWM.viewport` asks.
    SCALE_16THS = True

    def blit_game(self, gc, ox, oy, scale, defer=None, src=None):
        # A cart-declared VIEW (`view(w, h)`, e.g. celeste's 128x128 p8 screen):
        # crop the source rect into a scratch layer via one dest-clipped blit565
        # with a NEGATIVE dest offset (no crop kernel needed), then scale the
        # scratch through the normal path below -- the PPA's scaled-fit check
        # passes and the composite reads a SMALLER source than the full canvas.
        if src is not None and self._gfx is not None:
            self._land_marked()
            fb0 = getattr(gc, "flush_batch", None)
            if fb0 is not None:
                fb0()
            sx, sy, vw, vh = src
            scr = self._view_crop
            if scr is None or scr.w != vw or scr.h != vh:
                if scr is not None:
                    # Off-heap, no collector: give it back once no PPA op of
                    # the last frame still reads it.
                    if self._ppa is not None:
                        self._ppa.sync()
                    scr.release()
                scr = self._view_crop = self.new_layer(vw, vh)
            self._gfx.blit565(scr._buf, vw, vh, -sx, -sy,
                              gc._buf, gc.w, gc.h, -1)
            gc = scr
        return self._blit_game_full(gc, ox, oy, scale, defer)

    def release_fold(self):
        """A run's end (SystemCanvas.release_fold), and this canvas's own
        buffers sized to the game: the cart view's crop and the rotated
        compositor's copy of the game (`drop_scratch`), each waited out
        first and made again by the next game frame that needs it. The PPA's
        copy engine goes with them (`moy_ppa.copy_release`), but on the
        rotated compositor, whose desk frames copy with it too."""
        SystemCanvas.release_fold(self)
        scr = self._view_crop
        if scr is not None:
            self._view_crop = None
            if self._ppa is not None:
                self._ppa.sync()
            scr.release()
        drop = getattr(self._comp, "drop_scratch", None)
        if drop is not None:
            drop()
        free = getattr(self._ppa, "copy_release", None)
        if free is not None and not getattr(self._comp, "rotated", False):
            free()

    def _blit_game_full(self, gc, ox, oy, scale, defer=None):
        """wm_paint._blit_game's device path (#58/#73): scale the
        game canvas into this surface at (ox, oy) through the game composite
        (moy_glass.game_composite, native/moy_glass/moy_present_game.c): the
        PPA's banded nearest under Sharp, else its bilinear scale (DMA,
        ~2.6x faster than the CPU blit -- measured), the CPU kernel's nearest
        where the PPA does not take it. The two scales do NOT write the same
        bytes, which is the trade Sharp makes; the crisp path and the
        CPU kernel do. A PPA error demotes the composite to the CPU kernel,
        and this canvas's other PPA hooks with it.

        defer=True (a QUIET game frame, where this is the frame's LAST
        framebuffer write) leaves the PPA's op in flight and hands the show
        to P4Compositor.flush -> present_pending, so the DMA overlaps the next
        frame's input poll (#58 composite-overlap budget lever). Full-paint
        frames pass defer=False so the following chrome never races the DMA.
        defer=None is the console's full-screen composite (`composite_game`),
        synchronous here, whose overlays tell the compositor when they paint
        over it (`disarm_scale_fold`).
        NOTE the DOUBLE GAME CANVAS (copy-on-swap so the pending composite
        could go fence-free) was built and REVERTED 2026-07-28: windowed
        Brick Siege 56 -> 41fps; #58 has the numbers."""
        fb = getattr(gc, "flush_batch", None)
        if fb is not None:
            fb()
        self.flush_batch()
        ox = int(ox)
        oy = int(oy)
        comp = self._comp
        # A ROTATED compositor (a landscape desk on portrait glass) presents by
        # rotating the paint buffer, so the composite lands in the paint buffer
        # synchronously -- there is no scan-out switch to defer -- and a quiet
        # frame (nothing else drew: the gates below) instead scales the game
        # straight to the scan buffer where the bilinear scale takes it. The
        # compositor composites into the paint buffer itself (no callable),
        # at its flush -- or now, where chrome follows (defer=False: a window
        # or the pause card over the game window), so it lands under it.
        if getattr(comp, "rotated", False):
            comp.mark_game(gc._buf, gc.w, gc.h, ox, oy, scale, None,
                           self._gates_unchanged, None)
            if defer is False:
                comp.disarm_scale_fold()
            return
        r = _glass_mod.game_composite(self._buf, self.w, self.h, ox, oy,
                                      gc._buf, gc.w, gc.h, scale, defer)
        if r > 0:
            comp._composite_pending = True         # flush() will defer
        elif r < 0:
            P4SystemCanvas._ppa = None

    def sync_back(self):
        SystemCanvas.sync_back(self)
        # The frame's gate snapshot, which the rotated compositor's quiet
        # frame reads (_gates_unchanged): rect/rectb/print/pix are the native
        # gates; a play frame that draws nothing but the game and the
        # (ungated) bar strip leaves them untouched -- measured on the
        # Guition P4, 34 frames, not one count moved. Taken on every P4, so
        # the one body runs wherever a P4 canvas does.
        st = self._gate_state
        if st is not None:
            self._q_fill = st[_ST_N_FILL]
            self._q_text = st[_ST_N_TEXT]
        self._q_clears = self._clears

    def _gates_unchanged(self):
        st = self._gate_state
        if st is None:
            return False              # no gates installed: never claim quiet
        return (st[_ST_N_FILL] == self._q_fill
                and st[_ST_N_TEXT] == self._q_text
                and self._clears == self._q_clears)

    # -- a compiled cart's frame, from its own memory -------------------------
    #
    # A compiled cart's blit565 frame is little-endian RGB565, this panel's
    # own order, so the PPA scales it to the glass from where the cart made
    # it, in its linear memory, and nothing writes it into the game canvas.
    # Beside the scale the GDMA copies it into the run's scratch
    # (moy_ppa.snap): the copy shown again when the cart does not replace the
    # frame, and written into the canvas (CartFrame.settle) when something
    # needs it there, by which time the cart's next hook may have changed its
    # memory. sync_back fences that copy before the hook (`_snap_live`, as on
    # the S3 boards), and the next frame's copy first waits out every PPA op
    # still reading the last one. A palette frame stays the blit's: ESP-IDF
    # disables the PPA's palette mode.
    #
    # The opaque rects the console paints over a frame on the game canvas --
    # the FPS chip, the perf HUD line, declared by their painter (`cf.rects`)
    # -- are scaled over the frame by ops of their own: from the game canvas
    # itself where the frame's ops are fenced before the cart's next hook (the
    # Waveshare), and where they may outlive it (the rotated compositor) from
    # a PATCH PICTURE at the scratch's tail, the canvas's width and
    # PATCH_ROWS tall, the rects copied in packed down it. Each patch is six
    # numbers in `_fr_patches`: its source block and where its scaled image
    # lands.

    PATCH_ROWS = 32

    @property
    def presents_frames(self):
        return getattr(self._ppa, "snap", None) is not None

    presents_palette_frames = False

    def frame_scratch(self, cf, gw, gh, n=0):
        """The scratch `cf`'s frames are snapshotted into, sized as
        present_frame takes it, for a run the kernel's front shows from the
        cart's memory (moy_glass.front): the same buffer either way, so
        neither path frees the other's; at least `n` bytes. None when there is
        none to be had."""
        return cf.scratch(max(n, self._snap_room(2 * gw * gh)
                              + 2 * gw * self.PATCH_ROWS))

    def _snap_room(self, n):
        """The scratch bytes moy_ppa.snap may write for an `n`-byte frame:
        the line-aligned span around it, which starts up to a line before the
        frame and ends up to a line past it."""
        line = self.CACHE_LINE
        return (n + 3 * line - 1) & -line

    def present_frame(self, cf, view, gc, ox, oy, scale, src=None,
                      defer=None):
        """Show a compiled cart's blit565 frame where blit_game would have
        composited the game canvas: `view` is the frame the CartFrame `cf`
        owes or keeps (the game canvas `gc`'s size), `src` the cart's view
        rect, `defer` blit_game's: True, the composite may be the frame's last
        write; False, the console paints over it, so it lands now; None,
        whoever paints over it says so (`disarm_scale_fold`). The Waveshare
        scales `view` itself: its deferred composite is a "game" show, fenced
        before the cart's next hook as the canvas's is. The rotated
        compositor's quiet-frame op outlives that fence, so it scales the
        snapshot. Sharp does not apply: the bilinear scale is the
        frame's either way. False when it cannot take the frame -- a palette
        frame, a geometry the PPA cannot place, more patch rows than the
        picture holds, no scratch: the caller settles it into the canvas and
        composites as ever."""
        ppa = self._ppa
        gw = gc.w
        gh = gc.h
        n = 2 * gw * gh
        if ppa is None or len(view) != n:
            return False
        if src is not None:
            sx, sy, vw, vh = src
        else:
            sx = 0
            sy = 0
            vw = gw
            vh = gh
        ox = int(ox)
        oy = int(oy)
        if (ox < 0 or oy < 0 or ox + vw * scale > self.w
                or oy + vh * scale > self.h):
            return False
        self._land_marked()
        base = self._snap_room(n)
        pic_n = 2 * gw * self.PATCH_ROWS
        scr = cf.scratch(base + pic_n)
        if scr is None:
            return False
        if scr is not self._pic_for:
            self._pic_for = scr
            self._pic = memoryview(scr)[base:base + pic_n]
        comp = self._comp
        rotated = getattr(comp, "rotated", False)
        ppa.wait(0)                       # nothing reads the last copy now
        npatch = self._patch(cf, gc, sx, sy, vw, vh, ox, oy, scale, rotated)
        if npatch < 0 or (rotated and scale != int(scale)
                          and (npatch or vw != gw or vh != gh)):
            return False                  # turned, a fraction scales the whole picture alone
        try:
            if not rotated:
                # The scale is kicked before the snapshot: the engine's
                # time is what the next frame's fence waits out.
                blit = ppa.blit_async if defer else ppa.blit_scale
                blit(self._buf, self.w, self.h, ox, oy, view, gw, gh, scale,
                     sx, sy, vw, vh)
                self._blit_patches(blit, gc._buf, gw, gh, scale, npatch)
                if defer:
                    comp._composite_pending = True
            off = ppa.snap(scr, view)
            self._snap_live = True
            if rotated:
                self._fr = (cf.kept_view(scr, off, n), gw, gh, sx, sy, vw, vh,
                            ox, oy, scale, npatch)
                comp.mark_game(self._fr[0], gw, gh, ox, oy, scale,
                               self._paint_frame_fn, self._gates_unchanged,
                               True, frame=(sx, sy, vw, vh, self._pic,
                                            self.PATCH_ROWS,
                                            self._fr_patches, npatch))
                if defer is False:
                    comp.disarm_scale_fold()
        except (OSError, ValueError) as exc:
            print("Moybyte P4 frame composite refused -> canvas:", exc)
            ppa.sync()
            return False
        cf.presented(scr, off)
        return True

    def _patch(self, cf, gc, sx, sy, vw, vh, ox, oy, scale, copy):
        """Record each rect the console painted over the frame, clipped to
        the cart's view: its block and where its scaled image lands. With
        `copy` the rects are copied out of the game canvas into the patch
        picture first and the blocks are the picture's; without, they are
        the canvas's own. Returns how many, or -1 when they need more rows
        than the picture has."""
        n = cf.nrects
        if not n:
            return 0
        r = cf.rects
        pr = self._fr_patches
        vx1 = sx + vw
        vy1 = sy + vh
        rows = self.PATCH_ROWS
        row = 0
        k = 0
        for i in range(n):
            j = 4 * i
            x0 = r[j]
            y0 = r[j + 1]
            x1 = x0 + r[j + 2]
            y1 = y0 + r[j + 3]
            if x0 < sx:
                x0 = sx
            if y0 < sy:
                y0 = sy
            if x1 > vx1:
                x1 = vx1
            if y1 > vy1:
                y1 = vy1
            if x1 <= x0 or y1 <= y0:
                continue
            h = y1 - y0
            by = y0
            if copy:
                if row + h > rows or self._gfx is None:
                    return -1
                self._gfx.blit565(self._pic, gc.w, rows, 0, row - y0, gc._buf,
                                  gc.w, gc.h, -1, x0, row, x1, row + h)
                by = row
                row += h
            j = 6 * k
            pr[j] = x0
            pr[j + 1] = by
            pr[j + 2] = x1 - x0
            pr[j + 3] = h
            pr[j + 4] = ox + int((x0 - sx) * scale)
            pr[j + 5] = oy + int((y0 - sy) * scale)
            k += 1
        return k

    def _blit_patches(self, blit, src, sw, sh, scale, npatch):
        pr = self._fr_patches
        for k in range(npatch):
            j = 6 * k
            blit(self._buf, self.w, self.h, pr[j + 4], pr[j + 5], src, sw, sh,
                 scale, pr[j], pr[j + 1], pr[j + 2], pr[j + 3])

    def _paint_frame(self):
        """The rotated compositor's paint route for a frame present_frame
        registered: its view and patches scaled into the paint buffer from
        the snapshot, blocking."""
        kept, gw, gh, sx, sy, vw, vh, ox, oy, scale, npatch = self._fr
        ppa = self._ppa
        ppa.snap_wait()
        ppa.blit_scale(self._buf, self.w, self.h, ox, oy, kept, gw, gh, scale,
                       sx, sy, vw, vh)
        self._blit_patches(ppa.blit_scale, self._pic, gw, self.PATCH_ROWS,
                           scale, npatch)

    # NOTE: no PPA path for the full-screen backdrop restore -- a 1:1 copy is
    # PSRAM-bandwidth-bound (measured ~26ms both ways: the DSI scan-out shares
    # the bus), so the accelerator only wins on UPSCALE composites (small source
    # read) -- exactly blit_game above / blit_cover below.

    def blit_strip_async(self, layer, x, y, rx=None, ry=0, rw=0, rh=0):
        """The #58 stamp-defer hook (probed by the windowed WM: a dragged
        window's content, a run's page that moved): kick `layer`'s 1:1 stamp at
        (x, y), or its part in the glass's rect rx, ry, rw, rh, NON-BLOCKING on
        the 2D-DMA (the PPA where that refuses it) and defer the
        scan-out switch (the same composite-pending/present_pending machinery as
        the quiet-game-frame composite): the copy runs while the loop does its
        input and logic. The layer keeps its pixels until the copy has landed
        (`stamp_fence`). Returns False (no
        PPA / nothing on the glass / hardware refusal / on the rotated
        compositor, a stamp past its `full_px`) so the caller falls back to
        the sync CPU stamp. MUST be the frame's LAST framebuffer write (the caller draws
        the chrome FIRST; regions are disjoint, and the PPA driver's dest cache
        writeback at submit covers the shared edge cache lines)."""
        ppa = self._ppa
        x = int(x)
        y = int(y)
        comp = self._comp
        rotated = getattr(comp, "rotated", False)
        if ppa is None or (rotated and (rx is not None or not getattr(comp, "_async", False))):
            return False              # no queue to ride: the sync CPU stamp
        # A window hanging off the glass stamps the block of it that is on
        # it (the Waveshare's kick takes a source block; the rotated engine
        # stamps whole layers, so there it stays on the CPU).
        x0 = x if x > 0 else 0
        y0 = y if y > 0 else 0
        x1 = min(x + layer.w, self.w)
        y1 = min(y + layer.h, self.h)
        if rx is not None:
            x0 = max(x0, rx)
            y0 = max(y0, ry)
            x1 = min(x1, rx + rw)
            y1 = min(y1, ry + rh)
            if (x1 - x0) * (y1 - y0) < (self.FBCPY_MIN_PX or 0):
                return False          # the CPU's copy is done sooner than a kick
        if x0 >= x1 or y0 >= y1:
            return False
        whole = (x0 == x and y0 == y
                 and x1 == x + layer.w and y1 == y + layer.h)
        if not whole and rotated:
            return False
        if rotated and layer.w * layer.h > comp.full_px:
            # A frame that writes this much is rotated whole, and that rotate
            # reads the stamp: on the engine the two run one after the other,
            # while the CPU's copy runs beside the rotate of the frame before.
            return False
        fb = getattr(layer, "flush_batch", None)
        if fb is not None:
            fb()
        self.flush_batch()
        # DON'T kick the DMA here: the bar / chips / cursor layers still CPU-draw
        # AFTER the window stack, and any of their writes near the in-flight DMA
        # region get clobbered by stale cache-line evictions (glass-confirmed
        # 2026-07-10: persistent desktop droppings during drags, cleaned by the
        # release repaint). REGISTER the stamp instead; P4Compositor.flush()
        # kicks it after the WHOLE frame has drawn -- the true last write.
        st = (self._buf, self.w, self.h, x, y, layer._buf, layer.w, layer.h)
        if not whole:
            st += (x0 - x, y0 - y, x1 - x0, y1 - y0)
        self._comp._stamp_pending = st
        return True

    def drop_frame(self):
        """The frame drawn is not flushed: nor is what it left to its flush,
        which would lie over the next one's."""
        self._comp._stamp_pending = None
        if hasattr(self._comp, "_strokes_pending"):
            self._comp._strokes_pending = None

    @property
    def PICTURES_MOVE(self):
        """2, on the blend engine, where the compositor kicks strokes behind
        its frame; a turned glass's lays none yet, and its picture stands."""
        return 2 if (hasattr(self._ppa, "strokes")
                     and hasattr(self._comp, "_strokes_pending")) else 0

    def strokes(self, pix, words, rows, n, over, edge):
        """`SystemCanvas.strokes` on the blend engine (moy_ppa.strokes),
        landed when it returns."""
        ppa = self._ppa
        if self._batch_arr[0] > 4:
            self.flush_batch()
        if hasattr(ppa, "strokes") and ppa.table(words):
            went = ppa.strokes(self._buf, self.w, self.h, pix, words, rows, n, over, edge)
            if ppa.table_sync() and went:
                return True
        return SystemCanvas.strokes(self, pix, words, rows, n, over, edge)

    def strokes_later(self, pix, words, rows, n, over, edge, fresh):
        """...and on their way with the frame: the compositor kicks them at
        its flush, behind the frame's own copies, and the frame shows once
        they have landed. Nothing may draw where they go after this.
        `fresh`: the colours moved since the last."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        if fresh and not self._ppa.table(words):
            return False
        st = self._later            # (the same list each frame: nothing is allocated)
        st[0], st[1], st[2], st[3], st[4] = self._buf, self.w, self.h, pix, words
        st[5], st[6], st[7], st[8] = rows, n, over, edge
        self._comp._strokes_pending = st
        return True

    def strokes_into(self, i, pix, words, rows, n, over, edge, fresh):
        """...and into the glass's buffer `i`, which no frame draws in now:
        on their way when it returns True. `strokes_fence` before one does."""
        if fresh and not self._ppa.table(words):
            return False
        return self._ppa.strokes(self._comp._fbs[i], self.w, self.h, pix, words, rows, n, over,
                                 edge)

    def strokes_source(self, buf):
        """`buf`, a picture's or a plane's pixels, was written: strokes read
        the memory, not the CPU's cache."""
        if hasattr(self._ppa, "table_source"):
            self._ppa.table_source(buf)

    def strokes_fence(self):
        """No stroke reads a picture or a plane any more."""
        if hasattr(self._ppa, "table_sync"):
            self._ppa.table_sync()

    def strokes_idle(self):
        """Whether the last strokes have landed: the colours can move and
        nobody waits."""
        return self._ppa.table_done()

    def stamp_fence(self):
        """The stamps kicked have landed, and their frames are shown: the
        layers they were read from are their owners' to draw on."""
        self._comp.sync()

    # blit_cover is SystemCanvas's shared body -- CPU kernel by design: the
    # cover-crop overflows the picture, which the PPA can't do (no clip), and
    # it's a launcher-only backdrop, not a per-frame hot path.


_room(P4SystemCanvas)


def run_ppa_smoke(comp, set_backlight, scale=2, iters=60, game_w=320, game_h=240):
    """A/B the P4 hardware PPA vs the CPU moy_gfx blit for the game->window
    composite (#58 perf). Ctrl-C the desktop to the REPL first, then each
    board's `moy_runtime.run_ppa_smoke()` (which hands in its compositor and
    backlight -- the only two things the smoke does not own).

    Draws a game-sized test pattern (colored quadrants + label), then times
    `iters` integer-upscale composites into the DSI framebuffer TWO ways --
    moy_gfx.blit565_scale (CPU) and moy_ppa.blit_scale (PPA DMA) -- showing each
    result so correctness (colors/scale/position) is eyeballable over serial +
    glass, and printing per-blit timings + the speedup. The composite is the
    exact op wm_paint._blit_game runs every game frame, so the speedup here is
    the headline lever for both game play and window drags.

    moy_dsi.init() is idempotent, so a fresh compositor reuses the live panel
    the interrupted desktop left up (no re-init, no reflash)."""
    gfx = comp.gfx()
    W, H = comp.size()
    sw, sh = game_w, game_h
    game = DeviceCanvas(_LayerComp(sw, sh, gfx))
    # A pattern whose colors + orientation make a wrong byte-order / mirror
    # instantly obvious: red TL, green TR, blue BL, yellow BR, white label.
    game.cls(0)
    game.rect(0, 0, sw // 2, sh // 2, 8)            # red
    game.rect(sw // 2, 0, sw // 2, sh // 2, 11)     # green
    game.rect(0, sh // 2, sw // 2, sh // 2, 12)     # blue
    game.rect(sw // 2, sh // 2, sw // 2, sh // 2, 10)  # yellow
    game.rectb(0, 0, sw, sh, 7)
    game.print("PPA", sw // 2 - 12, sh // 2 - 4, 7)
    game.flush_batch()

    ox = (W - sw * scale) // 2
    oy = (H - sh * scale) // 2
    set_backlight(True)

    # Clear BOTH ping-pong buffers to a dark bg so the letterbox is clean.
    for _ in range(2):
        gfx.fill(comp.framebuffer(), W * H, 1)
        comp.flush()

    def _time(label, blit):
        fb = comp.framebuffer()      # write the SAME back buffer each iter (no
        gfx.fill(fb, W * H, 1)       # flush inside the loop) to isolate the blit
        try:
            import gc
            gc.collect()
        except Exception:  # noqa: BLE001
            pass
        t0 = _ticks_ms()
        for _ in range(iters):
            blit(fb)
        ms = _ticks_diff(_ticks_ms(), t0)
        comp.flush()                 # show the composited result for eyeballing
        per = ms / (iters or 1)
        print("PPA SMOKE %s: %.2f ms/blit (%d iters, %d ms total)"
              % (label, per, iters, ms))
        return per

    cpu = _time("CPU  blit565_scale",
                lambda fb: gfx.blit565_scale(fb, W, H, ox, oy,
                                             game._buf, sw, sh, scale))
    import time
    time.sleep(2)                    # a beat to see the CPU frame on glass

    ppa_per = None
    try:
        import moy_ppa
        ok = moy_ppa.init()
        print("PPA SMOKE moy_ppa.init() ->", ok)
        if ok:
            ppa_per = _time("PPA  blit_scale",
                            lambda fb: moy_ppa.blit_scale(fb, W, H, ox, oy,
                                                          game._buf, sw, sh, scale))
    except Exception as exc:  # noqa: BLE001
        print("PPA SMOKE moy_ppa unavailable:", exc)

    if ppa_per is not None and ppa_per > 0:
        print("PPA SMOKE RESULT scale=%d: cpu=%.2fms ppa=%.2fms speedup=%.1fx"
              % (scale, cpu, ppa_per, cpu / ppa_per))
    print("PPA SMOKE done -> REPL")
