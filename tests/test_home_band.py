"""The home's band frames (`home_band._band_frame`): a drag, a fling,
a key, repeat or trackball step, a settle draw the band alone, its
arrangement's table of parts (`Launcher.band_pass`, `Carousel.band_pass`)
over the backdrop put back under it -- the plain ground (`bg`), a baked
backdrop (`bd`) or a picture -- and the parts outside the band the
selection changes (the hint strip, the icons' caption band) where the
buffer holds another selection's.

Each case runs a scripted session twice on one, two and three buffers
presented in turn, as a board's framebuffers are: once as it ships, and
once with every band path and the kept faces off (each frame a whole
repaint drawing every card), and holds the first's glass, picture by
picture, to the second's bytes."""

import pytest

from runtime import cover_cache, host_app, launcher_layer, moy_carts, ui_draw
from runtime import home_band, home_grid
from ws_helpers import cover_bytes, no_unlock_banner, quiesce


def _save_meta(path, **meta):
    """Whether the cart's manifest.json was written with `meta`."""
    text = moy_carts.manifest_meta(path, **meta)
    if text is not None:
        moy_carts.write_text({"path": path}, "manifest.json", text)
    return text is not None


@pytest.fixture(autouse=True)
def _keys():
    was = ui_draw.input_kind()
    ui_draw.input_kind("keys")
    yield
    ui_draw.input_kind(was)


class _Key:
    """A frame's keys: `n` stepped `k` times (a press, or a held key's
    repeats and a roll's steps beside it)."""
    last_key = typed = 0

    def __init__(self, n, k=1):
        self.n = n
        self.k = k

    def steps(self, n):
        return self.k if n == self.n else 0

    def pressed(self, n):
        return n == self.n


_TIERS = {
    "handheld": dict(sys_size=(320, 240), font_scale=1),
    "desk": dict(sys_size=(1024, 600), font_scale=1, windowed=True, panel_diagonal_in=7.0),
}


def _picture(ws, w, h):
    blob = moy_carts.encode_image(w, h, bytes((x * 7 + y * 3) % 60
                                              for y in range(h) for x in range(w)))
    moy_carts.save_copy(blob.encode() if isinstance(blob, str) else blob, ws.carts_root)
    assert ws.look.select_wallpaper(ws.look.PICTURE) == 0
    ws.look.tick(0.0)
    ws.look.tick(ws.look.AUTOSAVE_S)


def _home(tmp_path, monkeypatch, tier, arrangement, theme, bufs, ref, n=40, cursor=False,
          tab="mine"):
    L = launcher_layer.LauncherHomeLayer
    if ref:
        monkeypatch.setattr(L, "_try_still_frame", lambda self, cv, dt: False, raising=False)
        monkeypatch.setattr(L, "_try_band_frame", lambda self, cv, dt: False)
        monkeypatch.setattr(L, "_try_stamp_retained", lambda self, cv, dt: False)
        monkeypatch.setattr(home_grid.Launcher, "_faces_for", lambda self, *a: None)
    carts = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts, **_TIERS[tier])
    for i in range(n):
        moy_carts.create("Extra %02d" % i, carts, src="def _draw():\n    cls(1)\n",
                         type="game")
    ws.carts.rescan()
    if theme == "picture":
        w, h = ws.sys_canvas.w, ws.sys_canvas.h
        _picture(ws, w, h)
    else:
        ws.look.set_theme(theme, persist=False)
        ws.look.select_wallpaper(None, persist=False)
    if tier == "desk":
        ws.home.open_library()
    else:
        ws.home.go_home()
    ws.home.set_home_arrangement(arrangement)
    ws.home.set_home_tab(tab)                   # Mine: the made carts, "+ New" first
    ws.launcher.sel = 0
    ws.launcher.scroll = 0
    ws.wallpaper.is_animating = lambda dt: False
    ws.bar_layer.clock_text = lambda: "10:30"
    no_unlock_banner(ws)
    quiesce(ws)
    if cursor:                             # the cursor over the band: the one overdraw
        bx, by, bw, bh = ws.launcher.band_rect()
        ws.pointer.visible = True
        ws.pointer.x, ws.pointer.y = bx + bw // 3, by + bh // 3
    drv = host_app.ConsoleDriver(ws)
    root = ws.wm.root_canvas if tier == "desk" else ws.sys_canvas
    root.RETAINED_FRAMES = bufs
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert ws.wallpaper.restore_key(True)[0] == {"moy": "bg", "blocks": "bd",
                                                  "picture": "pic"}[theme]
    held = [bytes(root._buf)]
    stats = {"frames": 0, "band": 0}

    def frame():
        n0 = ws.frame_state.frames_drawn
        drv.frame(1 / 30)
        if ws.frame_state.frames_drawn == n0:
            return None
        stats["frames"] += 1
        held.append(bytes(root._buf))
        if bufs > 1:
            root._comp.last = held[-1]
            root._buf[:] = held[-bufs] if len(held) > bufs else held[0]
        del held[:-bufs]
        return held[-1]

    for _ in range(40):
        ws.mark_dirty()
        frame()
    if not ref:                            # the faces an idle second draws
        for _ in range(4):
            ws.launcher.mint_faces(10 ** 6)
        # the band's frames, and the desk's still
        for name in ("_try_band_frame", "_try_still_frame"):
            def counted(cv, dt, real=getattr(ws.launcher_layer, name)):
                r = real(cv, dt)
                if r:
                    stats["band"] += 1
                return r
            setattr(ws.launcher_layer, name, counted)
    stats["frames"] = 0
    return ws, drv, frame, stats


def _session(ws, drv, frame):
    """The home's interactions, every presented frame: steps along the
    cells and across them, a held key's presses, the favourite star, a drag
    and a fling, and back."""
    shots = []

    def run(n):
        for _ in range(n):
            s = frame()
            if s is not None:
                shots.append(s)

    home = ws.launcher_layer
    g = ws.launcher
    fwd, back = ("down", "up") if not g.horizontal else ("right", "left")
    for k in range(12):
        drv.press(fwd)
        ws.mark_dirty()
        run(3 if k % 3 == 0 else 1)
    run(12)
    for _ in range(3):                     # a held key: the repeats a frame carries
        drv.press(fwd)
        ws.mark_dirty()
        run(1)
    run(6)
    for k in ("down", "up", "down", "right", "left") if g.horizontal else ("right", "left"):
        drv.press(k)
        ws.mark_dirty()
        run(2)
    home.toggle_favourite()
    ws.mark_dirty()
    run(4)
    home.toggle_favourite()
    ws.mark_dirty()
    run(4)
    bx, by, bw, bh = g.band_rect()
    if g.horizontal:
        x, y, dx, dy = bx + bw - 40, by + bh // 2, -30, 0
    else:
        x, y, dx, dy = bx + bw // 2, by + bh - 20, 0, -24
    drv.touch(x, y)
    run(1)
    for i in range(1, 8):
        drv.touch_drag(x + i * dx, y + i * dy)
        run(1)
    drv.touch_up()
    run(40)
    for _ in range(6):
        drv.press(back)
        ws.mark_dirty()
        run(2)
    run(10)
    return shots


def _edits(ws, drv, frame):
    """What a card is drawn from changing under the band's frames: steps, a cart renamed, a cover landing on a card the band
    shows, the theme changed and back, and the keys going up to the tab
    row and down again (the selected card loses its focus and gets it
    back), with steps between."""
    shots = []

    def run(n):
        for _ in range(n):
            s = frame()
            if s is not None:
                shots.append(s)

    g = ws.launcher
    fwd, back = ("down", "up") if not g.horizontal else ("right", "left")

    def step(k, n=2):
        drv.press(k)
        ws.mark_dirty()
        run(n)

    for _ in range(3):
        step(fwd)
    run(6)
    carts = [it for it in g.items if it.get("path")]
    assert _save_meta(carts[1]["path"], title="Renamed Cart")
    ws.carts.rescan()
    ws.mark_dirty()
    run(6)
    assert any(it.get("title") == "Renamed Cart" for it in ws.launcher.items)
    step(fwd)
    slice_ms = cover_cache._COVER_SLICE_MS
    cover_cache._COVER_SLICE_MS = -1      # a decode's 16 rows a frame: it lands later
    try:
        moy_carts.save_cover(carts[2], cover_bytes(9, stripes=12))
        ws.carts.rescan()
        ws.mark_dirty()
        run(23)
    finally:
        cover_cache._COVER_SLICE_MS = slice_ms
    step(back)
    step(back)
    was = ws.look.theme_name
    ws.look.set_theme("contrast" if was != "contrast" else "moy", persist=False)
    ws.mark_dirty()
    run(6)
    step(fwd)
    ws.look.set_theme(was, persist=False)
    ws.mark_dirty()
    run(6)
    for _ in range(4):
        step("up")
    run(4)
    for _ in range(4):
        step("down")
    run(4)
    step(fwd)
    run(8)
    return shots


def _changes(shots):
    out = []
    for s in shots:
        if not out or out[-1] != s:
            out.append(s)
    return out


def _parity(tmp_path, monkeypatch, tier, arrangement, theme, bufs, cursor=False, tab="mine",
            session=_session):
    with monkeypatch.context() as m:      # (the conftest's patches stay)
        ws, drv, frame, _ = _home(tmp_path / "a", m, tier, arrangement, theme, bufs, True,
                                  cursor=cursor, tab=tab)
        whole = session(ws, drv, frame)
    ws, drv, frame, stats = _home(tmp_path / "b", monkeypatch, tier, arrangement, theme,
                                  bufs, False, cursor=cursor, tab=tab)
    part = session(ws, drv, frame)
    whole, part = _changes(whole), _changes(part)
    assert len(whole) == len(part), (len(whole), len(part))
    for i, (a, b) in enumerate(zip(whole, part)):
        assert a == b, "the glass's picture %d differs from a full repaint's" % i
    return ws, stats


@pytest.mark.parametrize("bufs", [1, 2, 3])
@pytest.mark.parametrize("theme", ["moy", "blocks", "picture"])
@pytest.mark.parametrize("arrangement", ["grid", "icons", "carousel"])
def test_handheld_band_frames_are_whole_repaints(tmp_path, monkeypatch, arrangement, theme,
                                                  bufs):
    _ws, stats = _parity(tmp_path, monkeypatch, "handheld", arrangement, theme, bufs)
    # L8's silent-disable direction: most of the session's frames are band frames
    assert stats["band"] * 2 > stats["frames"], stats


@pytest.mark.parametrize("bufs", [1, 3])
@pytest.mark.parametrize("theme", ["moy", "blocks"])
@pytest.mark.parametrize("arrangement", ["grid", "icons", "carousel"])
def test_desk_band_frames_are_whole_repaints(tmp_path, monkeypatch, arrangement, theme, bufs):
    _ws, stats = _parity(tmp_path, monkeypatch, "desk", arrangement, theme, bufs)
    assert stats["band"] * 2 > stats["frames"], stats


@pytest.mark.parametrize("bufs", [2, 3])
@pytest.mark.parametrize("theme", ["moy", "blocks"])
@pytest.mark.parametrize("arrangement", ["grid", "icons", "carousel"])
def test_band_frames_under_the_cursor_are_whole_repaints(tmp_path, monkeypatch, arrangement,
                                                         theme, bufs):
    """The cursor's stamp, over the band, is repainted where each buffer
    holds it, through steps and drags."""
    _ws, stats = _parity(tmp_path, monkeypatch, "handheld", arrangement, theme, bufs, True)
    assert stats["band"] * 2 > stats["frames"], stats


@pytest.mark.parametrize("theme", ["moy", "blocks", "picture"])
@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_band_frames_over_covers_are_whole_repaints(tmp_path, monkeypatch, arrangement, theme):
    """The seed games' covers: each picture paints its square opaque but for
    its corners' rows, so a band repaint restores the ground around them."""
    _ws, stats = _parity(tmp_path, monkeypatch, "handheld", arrangement, theme, 2, tab="games")
    assert stats["band"] * 2 > stats["frames"], stats


@pytest.mark.parametrize("bufs", [1, 2, 3])
@pytest.mark.parametrize("theme", ["moy", "blocks", "picture"])
@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_band_frames_follow_what_the_cards_show(tmp_path, monkeypatch, arrangement, theme,
                                                bufs):
    """Through a rename, a cover landing, a theme change and the focus
    leaving the cards for the tab row, every picture byte-equal to whole
    repaints that draw every card, the cards out of their kept faces
    (`home_band.slot`)."""
    hits = [0]
    real = home_band.slot

    def slot(name, gen=0, mint=False):
        j = real(name, gen, mint)
        hits[0] += 0 <= j < home_band.SLOT_MINT
        return j
    monkeypatch.setattr(home_band, "slot", slot)
    ws, stats = _parity(tmp_path, monkeypatch, "handheld", arrangement, theme, bufs,
                        session=_edits)
    assert stats["band"] * 4 > stats["frames"], stats      # (a rescan paints whole)
    assert ws.launcher.faces_bytes() > 0 and hits[0] > 100, hits


@pytest.mark.parametrize("theme", ["moy", "blocks", "picture"])
@pytest.mark.parametrize("arrangement", ["grid", "icons", "carousel"])
def test_desk_band_frames_follow_what_the_cards_show(tmp_path, monkeypatch, arrangement, theme):
    ws, _stats = _parity(tmp_path, monkeypatch, "desk", arrangement, theme, 3, session=_edits)
    assert (ws.launcher.faces_bytes() > 0) == (arrangement != "carousel")


def test_kept_faces_are_released(tmp_path, monkeypatch):
    """The faces' layer is a ledger cache of the home's retained frame: a
    drop takes it and the next paint makes it again, and leaving the
    arrangement gives it back."""
    from runtime import moy_mem as mm
    ws, drv, frame, _ = _home(tmp_path, monkeypatch, "handheld", "icons", "blocks", 2, False)
    g = ws.launcher
    lay = g._face_lay
    while lay.live:
        assert mm.drop_next()
    assert len(lay._buf) == 2           # (the released view)
    drv.press("down")
    ws.mark_dirty()
    assert frame() is not None
    assert g.faces_bytes() > 0
    lay = g._face_lay
    ws.home.set_home_arrangement("grid")
    assert g._face_lay is None and len(lay._buf) == 2   # (the released view)


@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_idle_frames_draw_the_next_rows_faces(tmp_path, monkeypatch, arrangement):
    """On frames nothing waits on the faces of the cells past the band's
    edge are drawn, so the step that brings them in copies them."""
    ws, drv, frame, _ = _home(tmp_path, monkeypatch, "handheld", arrangement, "blocks", 2,
                              False)
    g = ws.launcher
    shown = {i for i in range(len(g.items)) if g.tile_rect(i) is not None}
    for _ in range(12):
        drv.frame(1 / 30)
    assert _kept(g) - shown, (sorted(shown), sorted(_kept(g)))


@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_a_round_with_every_face_drawn_ends_the_asking(tmp_path, monkeypatch, arrangement):
    """Once a round of the idle frames' minting finds every face it
    names drawn, the next idle frames ask the engine for none, until the
    band's table is drawn again."""
    ws, drv, frame, _ = _home(tmp_path, monkeypatch, "handheld", arrangement, "blocks", 2,
                              False)
    g = ws.launcher
    for _ in range(60):                    # (the idle frames: the covers land, the faces drawn)
        drv.frame(1 / 30)
    while g.mint_faces(10 ** 6):
        pass
    asked = []
    real = home_band.slot_next
    monkeypatch.setattr(home_band, "slot_next", lambda: asked.append(1) or real())
    assert not g.mint_faces() and not asked
    drv.press("right")
    ws.mark_dirty()
    frame()
    g.mint_faces()
    assert asked


def _kept(g):
    """The cards whose faces the engine holds as they are now."""
    g._host.resume(g._face_geo[0], g.theme)
    out = set()
    for k, it in enumerate(g.items):
        cover = g.cover_ready(it, g._fdiv)
        if cover is not False and g._face_key(k, cover, False) >= 0:
            out.add(k)
    return out


@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_a_paint_draws_no_face(tmp_path, monkeypatch, arrangement):
    """A step that brings in cards no slot holds draws them as they are:
    a paint never draws a face into a slot (which would evict another
    as it goes); the idle frames draw them."""
    ws, drv, frame, _ = _home(tmp_path, monkeypatch, "handheld", arrangement, "blocks", 2,
                              False, n=120)
    g = ws.launcher
    L = home_grid.Launcher
    painting = [0]
    drawn = [0, 0]
    real_pass, real_face = L.band_pass, L._draw_face

    def band_pass(self, *a, **k):
        painting[0] += 1
        try:
            return real_pass(self, *a, **k)
        finally:
            painting[0] -= 1

    def draw_face(self, *a, **k):
        drawn[1 if painting[0] else 0] += 1
        return real_face(self, *a, **k)
    monkeypatch.setattr(L, "band_pass", band_pass)
    monkeypatch.setattr(L, "_draw_face", draw_face)
    for _ in range(30):
        drv.press("down")
        ws.mark_dirty()
        frame()
        for _ in range(3):
            drv.frame(1 / 30)
    assert drawn[1] == 0 and drawn[0] > 0, drawn
    assert g.faces_bytes() > 0


@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_a_cover_landing_keeps_the_frames_damage(tmp_path, monkeypatch, arrangement):
    """A step whose pass a cover landed in (the band noted again under the
    new cover gen) hands what it drew as its damage, and owes the frame
    that brings the other buffer to it: the note says this buffer holds
    the band whole under a key the other's paint is not under."""
    ws, drv, frame, _ = _home(tmp_path, monkeypatch, "handheld", arrangement, "blocks", 2,
                              False)
    L = home_grid.Launcher
    real = L.repaint_band
    land = [False]

    def repaint_band(self, *a, **k):
        end = real(self, *a, **k)
        if land[0]:
            ws.covers.gen += 1             # (a cover decoded while the cards drew)
        return end
    monkeypatch.setattr(L, "repaint_band", repaint_band)
    hits = []
    real_damage = ws.wm.hand_content_damage
    monkeypatch.setattr(ws.wm, "hand_content_damage",
                        lambda cv, *r: (hits.append(r), real_damage(cv, *r)))
    asked = [0]
    real_ask = ws.request_frame
    monkeypatch.setattr(ws, "request_frame", lambda: (asked.__setitem__(0, asked[0] + 1),
                                                       real_ask()))
    land[0] = True
    del hits[:]
    drv.press("down")
    ws.mark_dirty()
    frame()
    assert hits, "the frame's drawn rects were not handed as damage"
    assert asked[0] > 0


# The names the home reads on every frame it paints or moves: its draw, the
# band and still frames and their keys, the hint strip a band frame draws
# beside the band, and the zone's int the bar's strip cache reads.
HOME_FRAME_PATH = ("draw", "_try_band_frame", "_try_still_frame", "_statics_key",
                   "_retained_key", "_note_still", "_outside_key", "_beside",
                   "_draw_home_chrome", "_draw_hints", "_hint_moved", "_strip_page", "_hint_inner",
                   "_hint_lead", "_hint_pad", "_wall_theme", "_search_line",
                   "_search_open", "_quiet", "_still_now", "zone_gen", "grid")


def test_the_home_frame_path_is_found_on_the_class_or_its_first_base():
    """On MicroPython a method the class lacks is looked up through its
    bases in order, a dict miss per base. The home layer's mixins stand in
    front of nothing but each other, so the names its frames read live on
    the class or its first base."""
    for cls in (launcher_layer.LauncherHomeLayer, launcher_layer.HomeWindowLayer):
        home = launcher_layer.LauncherHomeLayer
        first = home.__bases__[0]
        far = [n for n in HOME_FRAME_PATH
               if n not in vars(cls) and n not in vars(home) and n not in vars(first)]
        assert not far, "%s reads these past the first base: %s" % (cls.__name__, far)


@pytest.mark.parametrize("arrangement", ["grid", "icons"])
def test_a_card_s_face_key_is_an_int_and_the_band_holds_no_string_a_card(
        tmp_path, monkeypatch, arrangement):
    """What a card's face is keyed by is its item's own path and one int of
    an array (`_face_key`): the band keeps no string per card for its
    faces."""
    from array import array
    ws, drv, frame, _ = _home(tmp_path, monkeypatch, "handheld", arrangement, "blocks", 2,
                              False)
    g = ws.launcher
    for _ in range(4):
        drv.frame(1 / 30)
    n = len(g.items)
    assert n > 4 and isinstance(g._fkeys, array) and len(g._fkeys) == n
    assert len(set(it.get("path") or it.get("title") for it in g.items)) == n
    for k, v in vars(g).items():
        if isinstance(v, (list, tuple)) and len(v) == n:
            assert not all(isinstance(e, str) for e in v), k
