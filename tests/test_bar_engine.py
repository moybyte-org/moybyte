"""The shell's bar laid out by the engine (runtime/shell/bar_engine.py over the page bar_ui.py): for
the themes' bar, on every glass a desk runs and with any count of the apps'
status items, the cells `bar_engine.pack` places on the C engine are
`shell_layout.pack`'s, but for the tray's icons, each its ink wide with the
tray's gap between inks (and the fills beside them, which take what the tray
leaves): what the reference engine recorded (tests/uitree_reference/)."""

import pytest

import layout_base as LB
import shell_layout as SL
import uitree_reference as R

THEMES = (("top", LB.BAR_ROWS, ("menu", "chips", "zone"), (), ("wifi", "battery", "clock"), ()),)
GLASS = ((1024, 600, 40, 2, 1), (1024, 600, 40, 2, 2), (1280, 800, 40, 2, 1), (800, 480, 40, 2, 3),
         (1366, 768, 40, 3, 2), (1024, 600, 36, 2, 1))
WITHOUT = ((), ("wifi",), ("wifi", "battery"), ("chips",), ("wifi", "battery", "clock"), ("menu",))


_INKED = ("wifi", "battery", "status", "chips", "zone")


@pytest.fixture(autouse=True, scope="module")
def _console(tmp_path_factory):
    """A console built first: the theme and icon set its pages measure by
    are a booted console's, whatever ran before in this process."""
    from runtime import host_app
    host_app.build_workstation(str(tmp_path_factory.mktemp("console")), sys_size=(320, 240), font_scale=1)


def _packs():
    import bar_engine
    bar_engine._PAGE[0] = None
    out = []
    try:
        assert type(bar_engine._page()).__name__ == "CEditorPage"
        for w, h, rows, cs, fs in GLASS:
            for items in (0, 1, 3):
                for gone in WITHOUT:
                    of = SL.without(THEMES, gone)
                    for sys_len in (0, 44):
                        a = (w, h, rows, cs, fs, 5 * 8 * fs)
                        want = SL.pack(*a, of=of, sys_len=sys_len, cluster=False, items=items)
                        got = bar_engine.pack(*a, of=of, sys_len=sys_len, cluster=False, items=items)
                        out.append(got)
                        why = (w, h, cs, fs, items, gone, sys_len)
                        assert [b[:3] for b in got] == [b[:3] for b in want], why
                        for gb, wb in zip(got, want):
                            assert [c[0] for c in gb[3]] == [c[0] for c in wb[3]], why
                            for gc, wc in zip(gb[3], wb[3]):
                                if gc[0] not in _INKED:
                                    assert gc == wc, why
                                else:
                                    assert gc[1][1] == wc[1][1] and gc[1][3] == wc[1][3], why
        return out
    finally:
        bar_engine._PAGE[0] = None


def test_the_engine_places_the_themes_bar_where_pack_does():
    R.held(__file__, "packs", _packs())


def test_a_layout_the_page_does_not_hold_is_its_shaped_page_s():
    """A bar the themes' page does not place keeps `shell_layout.pack`'s
    widgets, slots and order, each where its shaped page puts it: in order
    along the bar and inside it."""
    import bar_engine
    a = (1024, 600, 40, 2, 1, 40)
    (edge, rect, _dy, got), = bar_engine.pack(*a, of=LB.DEFAULT_BARS, cluster=False, items=0)
    (_e, want_rect, _d, want), = SL.pack(*a, of=LB.DEFAULT_BARS, cluster=False, items=0)
    assert (edge, rect) == ("top", want_rect)
    assert [(c[0], c[3]) for c in got] == [(c[0], c[3]) for c in want]
    xs = [c[1][0] for c in got if c[1][2]]
    assert xs == sorted(xs) and all(0 <= c[1][0] and c[1][0] + c[1][2] <= rect[2] for c in got)
    assert not bar_engine.placed(LB.DEFAULT_BARS[0]) and bar_engine.placed(THEMES[0])


def test_the_windows_names_have_the_room_nothing_is_lent():
    import bar_engine
    (_e, rect, _dy, got), = bar_engine.pack(1024, 600, 40, 1, 1, 40, of=THEMES[:1], cluster=False, items=0)
    w = {c[0]: c[1][2] for c in got}
    assert w["zone"] <= 40 and w["chips"] > rect[2] * 2 // 3
