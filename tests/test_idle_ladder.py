"""The idle ladder's console half (runtime/shell/idle_ladder.py): the Settings rows
over the kernel's ladder, and the saver its SAVER rung shows. The ladder's
own decisions are tests/test_moy_loop.py's."""

from runtime import idle_ladder
from runtime import moy_loop as L
from ws_helpers import build_desktop_ws, build_ws, open_cart


def _ladder(ws, can_dim=False, blank=300):
    L.trace_init(30, can_dim, 1000)
    lad = idle_ladder.IdleLadder(ws, L, blank)
    ws.idle_ladder = lad
    return lad


def test_the_rows_are_the_rungs_the_light_can_show(tmp_path):
    ws = build_ws(tmp_path)
    assert [r[0] for r in _ladder(ws, can_dim=False).rows()] == ["idle_saver", "idle_blank"]
    assert [r[0] for r in _ladder(ws, can_dim=True).rows()] == [
        "idle_dim", "idle_saver", "idle_blank"]


def test_a_rung_steps_through_its_values_and_off_is_one(tmp_path):
    ws = build_ws(tmp_path)
    lad = _ladder(ws)
    assert lad.label("idle_saver") == "OFF" and lad.label("idle_blank") == "5M"
    assert lad.step("idle_saver", 1) == 30
    assert L.idle()[2] == 30 and ws.system.get("idle_saver") == 30
    assert lad.step("idle_saver", 1) == 60 and lad.label("idle_saver") == "1M"
    lad.step("idle_saver", -1)
    lad.step("idle_saver", -1)
    assert lad.label("idle_saver") == "OFF" and L.idle()[2] == 0
    assert lad.step("idle_saver", -1) == 0              # OFF is the floor


def test_the_store_wins_over_the_boards_default(tmp_path):
    ws = build_ws(tmp_path)
    ws.system.set("idle_blank", 600)
    ws.system.set("idle_saver", 120)
    _ladder(ws, blank=300)
    assert L.idle()[2:] == (120, 600)


def test_brightness_is_the_lights_top_at_boot_and_on_a_change(tmp_path):
    ws = build_ws(tmp_path)
    _ladder(ws, can_dim=True)
    assert L.light_top() == 159                                # none stored: the default
    ws.system.set("brightness", 1)
    _ladder(ws, can_dim=True)
    assert L.light_top() == 63                                 # the stored level, at boot
    ws.settings_layer.set_level("brightness", 7)
    assert L.light_top() == 255 and ws.system.get("brightness") == 7
    ws.settings_layer.set_level("brightness", -3)
    assert L.light_top() == 31 and ws.system.get("brightness") == 0   # the lowest still lit


def test_a_light_that_cannot_dim_reports_no_brightness(tmp_path):
    ws = build_ws(tmp_path)
    lad = _ladder(ws, can_dim=False)
    assert lad.brightness() is None
    ws.settings_layer.set_level("brightness", 2)
    assert ws.system.get("brightness") == 2 and lad.brightness() is None


def test_settings_shows_the_rows_only_where_the_kernel_drives_frames(tmp_path):
    ws = build_ws(tmp_path)
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "idle_blank" not in keys                       # a host console: frozen rows
    _ladder(ws)
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "idle_saver" in keys and "idle_blank" in keys
    ws.open_settings()
    ws.frame(1 / 30)                                      # the rows draw


def test_the_saver_cycles_covers_on_a_fullscreen_console(tmp_path):
    ws = build_ws(tmp_path)
    ws.frame(1 / 30)
    n = ws.frame_state.frames_drawn
    ws.saver_state(True)
    assert ws.saver is not None and not ws.saver.wallpaper
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 1                      # the first card drew
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 1                      # held until its period ends
    ws.saver_state(False)
    assert ws.saver is None and ws.frame_state.dirty
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 2                      # the console repaints


def test_the_saver_is_the_wallpaper_on_a_desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.saver_state(True)
    assert ws.saver is not None and ws.saver.wallpaper
    n = ws.frame_state.frames_drawn
    ws.frame(1 / 30)
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 2


def test_the_saver_never_covers_a_running_cart(tmp_path):
    ws = build_ws(tmp_path)
    open_cart(ws, "Star Catcher")
    ws.saver_state(True)
    assert ws.saver is None


def test_an_app_asks_whether_the_light_is_full(monkeypatch):
    """`moybyte.lit()`: a picture that moves by itself moves while it is 1, and not on a rung of
    the ladder (dimmed, the saver, off)."""
    from runtime import moybyte
    for state in (0, 1, 2, 3):
        monkeypatch.setattr(L, "idle_state", lambda: state)
        assert moybyte.lit() == (state == 0)


def test_a_page_that_waits_for_its_person_keeps_the_glass_lit(tmp_path):
    """The sign-in's (runtime/system/signin.py): its beat counts as a touch,
    and a screen the person put out stays out."""
    from runtime import signin
    ws = build_ws(tmp_path)
    lad = _ladder(ws, blank=30)
    L.idle(L.BLANK, 30)
    L.register(lambda: None, lambda *a: None, lambda dt: 0)
    now = [1000]

    def pass_(s, waits):
        now[0] += s * 1000
        L.trace_clock(now[0])
        if waits:
            lad.stay()
        L.step()
        return L.idle_state()

    assert [pass_(20, True) for _ in range(6)] == [0] * 6
    assert pass_(20, False) == 0 and pass_(20, False) == L.BLANK
    lad.wake()
    assert pass_(1, True) == 0
    L.power(False)
    assert pass_(1, False) == L.BLANK and pass_(1, True) == L.BLANK
    page = ws.signin
    asked = []
    ws.idle_ladder.stay = lambda: asked.append(page.step)
    page.poll = lambda: False
    ws.wm.goto("signin")
    for page.step in ("look", "phone", "asking", "yes", "over"):
        page._on_beat()
    assert asked == ["look", "phone", "asking", "yes"]
