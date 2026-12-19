"""A frame records every stop its views show, up to MOY_UI_API_STOPS, while a
context's own bytes hold MOY_UI_API_OWN of them (native/moy_ui/moy_ui_api.h):
every app host keeps its context in the Python heap, so a frame that records
more takes one of its instance's spills, outside it, and gives it back once
its frames fit again. A spill given to another context takes the stops the
first recorded last with it, and that context's next frame says so in
`api_lost`, the count the UI checks fail a frame on."""

from array import array

from runtime import ui_draw
from runtime.host_canvas import make_system_canvas

CV = make_system_canvas(320, 4000)
MANY = 70                               # past MOY_UI_API_OWN, within MOY_UI_API_STOPS
SPILLS = 4                              # MOY_UI_API_SPILLS


def _frame(ctx, n):
    inp = array("i", [0] * ui_draw.UI_IN_LEN)
    ui_draw.ui_frame(ctx, CV, None, None, inp)
    look = ui_draw.UI_TARGET[2]
    for i in range(n):
        ui_draw._C.api_button(ctx, CV, look, "b%d" % i, 0, None)
    return ui_draw._C.api_lost(ctx) & 0xFFFF


def _stops(ctx):
    n = 0
    while ui_draw._C.api_stop_box(ctx, n) is not None:
        n += 1
    return n


def _fresh(k):
    out = []
    for _ in range(k):
        ctx = ui_draw.ui_context()
        _frame(ctx, 1)                  # its first frame: no spill of its own yet
        out.append(ctx)
    return out


def test_a_context_holds_its_own_tables_not_a_frames_whole_room():
    # 8872 bytes on a 64-bit host; the room's two tables of 128 inline made it 15880,
    # 7040 more in every app host's context on a board
    assert ui_draw.UI_SIZE < 10 * 1024, ui_draw.UI_SIZE


def test_a_frame_past_its_own_tables_records_every_stop():
    ctx, = _fresh(1)
    for _ in range(3):
        assert _frame(ctx, MANY) == 0
        assert _stops(ctx) == MANY
        assert ui_draw._C.api_hit_box(ctx, "b%d" % (MANY - 1)) is not None


def test_contexts_spill_at_once_up_to_the_spills_and_give_them_back():
    ctxs = _fresh(SPILLS)
    for _ in range(2):
        for ctx in ctxs:
            assert _frame(ctx, MANY) == 0
            assert _stops(ctx) == MANY
    for ctx in ctxs:                    # each fits its own tables again: its spill goes back
        assert _frame(ctx, 5) == 0
        assert _frame(ctx, 5) == 0
    for ctx in _fresh(SPILLS):          # ...which the next ones take, none given up
        assert _frame(ctx, MANY) == 0
        assert _frame(ctx, MANY) == 0
        _frame(ctx, 1)
        _frame(ctx, 1)


def test_a_spill_given_up_counts_its_stops_lost():
    ctxs = _fresh(SPILLS + 1)
    for ctx in ctxs[:SPILLS]:
        assert _frame(ctx, MANY) == 0
    assert _frame(ctxs[SPILLS], MANY) == 0     # takes the spill of the one begun least recently
    assert _stops(ctxs[0]) == 0                 # whose stops went with it
    assert _frame(ctxs[0], MANY) != 0           # ...said at its next frame
    assert _stops(ctxs[0]) == MANY
    for ctx in ctxs:
        _frame(ctx, 1)
        _frame(ctx, 1)
