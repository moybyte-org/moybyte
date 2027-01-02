"""The update screen under a finger (runtime/system/update_ui.py): what a phase
offers is a button that says so, and a tap beside it does nothing. Every size
a console comes in, every phase."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ui_checks                                                   # noqa: E402
from runtime.toolkit import layout_base as _layout_base             # noqa: E402
import test_settings_layer_pixels as shots                         # noqa: E402
from update_screen import button, draw, press, tap                 # noqa: E402

SIZES = ["tdeck_320x240_fs1_dark", "guition_tapfloor_dark", "guition_320x480_tapfloor_dark",
         "p4_1024x600_cs2_fs1_windowed", "guition_p4_1280x800_windowed", "guition_p4_800x1280_upright"]
# phase -> what its buttons say: what it offers, the way out
SAYS = {"checking": ("", "Back"), "nopublish": ("", "Back"), "uptodate": ("", "Back"),
        "confirm_online": ("Download", "Not now"), "downloading": ("", "Cancel"),
        "confirm": ("Install", "Not now"), "install": ("", ""), "done": ("", ""),
        "updated": ("", "Back"), "rolledback": ("Try again", "Back"),
        "waits": ("Restart", "Back"), "error": ("Try again", "Back"), "cable": ("", "Back")}


@pytest.fixture(params=SIZES)
def uu(request, tmp_path):
    ws = shots._build(shots.CONFIGS[request.param], tmp_path / "carts")
    u = ws.update_ui
    u.open_update_online()
    u.did = []
    for name in ("_exit_update", "_start_download", "_confirm_update"):
        setattr(u, name, lambda name=name: u.did.append(name))
    u._again = lambda: u.did.append("again")
    u._upd_bin = ("/sd/update/moybyte.bin", 3145728)
    u._online_manifest = {"version": 9, "size": 3145728, "channel": "unstable", "label": "beta 20260819"}
    u._upd_msg = "sha256 mismatch on chunk 42"
    return u


def _at(uu, phase):
    uu._upd_phase = phase
    draw(uu, 3)
    del uu.did[:]


def _inside(box, x, y, room=0):
    return (box is not None and box[0] - room <= x < box[0] + box[2] + room
            and box[1] - room <= y < box[1] + box[3] + room)


def test_every_phase_says_what_it_offers_on_a_button(uu):
    lay = uu.ws.layout
    for phase, words in SAYS.items():
        _at(uu, phase)
        assert uu._screen()[2:] == words, phase
        for key, word in zip(("go", "leave"), words):
            box = button(uu, key)
            assert (box is not None) == bool(word), (phase, key)
            if box is not None:
                assert box[0] >= 0 and box[0] + box[2] <= lay.w and box[1] + box[3] <= lay.h, (phase, box)


def test_a_tap_beside_the_buttons_does_nothing(uu):
    lay = uu.ws.layout
    for phase in SAYS:
        _at(uu, phase)
        boxes = [button(uu, "go"), button(uu, "leave"), lay.set_back]
        room = 12 * max(1, lay.fs)              # a finger's floor around a small button
        for x in range(4, lay.w, max(24, lay.w // 12)):
            for y in range(4, lay.h, max(24, lay.h // 10)):
                if not any(_inside(b, x, y, room) for b in boxes):
                    tap(uu, x, y)
                    assert uu.did == [] and uu._upd_phase == phase, (phase, x, y)


def test_each_button_does_what_it_says(uu):
    for phase, does in (("confirm_online", "_start_download"), ("confirm", "_confirm_update"),
                        ("error", "again"), ("rolledback", "again")):
        _at(uu, phase)
        press(uu, "go")
        assert uu.did == [does], phase
    for phase, (_go, leave) in SAYS.items():
        if leave:
            _at(uu, phase)
            press(uu, "leave")
            assert uu.did == ["_exit_update"], phase
    _at(uu, "confirm_online")
    x, y, w, h = uu.ws.layout.set_back
    tap(uu, x + w // 2, y + h // 2)         # a desk's window has its own X, and the page none
    assert uu.did == ([] if _layout_base.metric_class() == _layout_base.DESK else ["_exit_update"])


def test_a_second_tap_is_not_the_next_buttons(uu, monkeypatch):
    """Cancel stands where Download stood and Install where Cancel did: a tap
    or A right after the change was meant for the button before."""
    import update_ui
    now = [1000]
    monkeypatch.setattr(update_ui, "_ticks_ms", lambda: now[0])
    for was, phase in (("confirm_online", "downloading"), ("downloading", "confirm")):
        _at(uu, was)
        uu._upd_phase = phase
        uu._draw_update(1 / 30)
        x, y, w, h = {sid: b for sid, _k, b, _w in ui_checks.stop_boxes(uu._page())}[
            "leave" if phase == "downloading" else "go"]
        spot = x + w // 2, y + h // 2
        for after, does in ((update_ui.SETTLE_MS - 1, 0), (1, 1)):
            now[0] += after
            uu._update_pointer(*spot, True)
            uu._draw_update(1 / 30)
            uu._update_pointer(*spot, False)
            uu._draw_update(1 / 30)
            assert len(uu.did) == does, (phase, after)


class _Keys:
    typed = last_key = 0

    def __init__(self, *down):
        self.down = down

    def pressed(self, k):
        return k in self.down


def test_the_key_presses_what_is_marked(uu):
    """What the phase offers is marked first, so A takes it; the arrows reach
    the way out, which B takes from anywhere."""
    def key(k):
        uu._update_input(_Keys(k))
        draw(uu)
    _at(uu, "confirm_online")
    key("a")
    assert uu.did == ["_start_download"]
    _at(uu, "checking")
    _at(uu, "confirm_online")
    key("left")
    key("a")
    assert uu.did == ["_exit_update"]
    _at(uu, "confirm_online")
    key("b")
    assert uu.did == ["_exit_update"]


def test_the_hints_name_what_the_keys_do(tmp_path):
    """The frame the console rests on after a phase moved, not only the one
    that shows it first."""
    ws = shots._build(shots.CONFIGS["tdeck_320x240_fs1_dark"], tmp_path / "carts")
    u = ws.update_ui
    u.open_update_online()
    u._pump = lambda dt: None
    u._online_manifest = {"version": 9, "size": 3145728, "channel": "unstable", "label": "beta 20260819"}
    ws.frame(1 / 30)
    u._upd_phase = "confirm_online"
    ws.mark_dirty()
    for _ in range(4):
        ws.frame(1 / 30)
    assert u._page().hints() == ("confirm", "Download", "back", "Not now")


def test_a_failure_can_be_tried_again(tmp_path):
    """The real way round: Try again checks once more, from the same screen."""
    ws = shots._build(shots.CONFIGS["tdeck_320x240_fs1_dark"], tmp_path / "carts")
    u = ws.update_ui
    ws.updater.boot_verdict = ("rolled_back", "put 0.8 back")
    u.open_update_online()
    assert u._upd_phase == "rolledback"
    press(u, "go")
    assert u._upd_phase == "checking" and ws.screen == "update" and u._live
