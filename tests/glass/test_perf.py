"""The PERF line every board emits, in its one format, with the columns
the board's capabilities fill."""

import glass
from glass import needs
from on_glass import perf_diag


def perf_line_is_the_one_format(board):
    """The PERF line, on real glass, in the one shape every board emits
    (#206 item 2).

    It had three shapes under one name, and the T-Deck's went through the diag
    ring -- whose `Moybyte <uptime> ` stamp made both readers filter it out, so
    the board whose fps most needed measuring was invisible to the tool that
    measures it. Hence: parse with the module that WRITES the line, assert every
    declared field arrived, and assert absence is spelled `-`.

    An idle desk paints nothing, so fps= reads 0/<loop rate>. That is the
    idle-paints-zero invariant, and this line is its witness."""
    from runtime.perf_line import FIELDS, parse_perf
    with perf_diag(board):
        n0 = len(board.lines)
        board.drain(5.0)
        lines = board.perf_lines(n0)
    assert lines, "no PERF lines in 5s under PERF DIAG"
    got = parse_perf(lines[-1])
    missing = [n for n, _s, _u in FIELDS if n not in got]
    assert not missing, "%s: fields missing from %r" % (missing, lines[-1])
    fps = got["fps"]
    # Drawn frames cannot exceed looped ones -- the pair is the whole point of
    # `fps=<drawn>/<looped>`, and an idle desk sits at 0 drawn.
    assert isinstance(fps, tuple) and fps[1] > 0, lines[-1]
    assert 0 <= fps[0] <= fps[1], lines[-1]
    for name, _spec, _unit in FIELDS:
        v = got[name]
        assert v is None or isinstance(v, (float, tuple, str)), (name, v)
    # WHICH columns are `-` is the board's own capability claim, so the suites
    # assert that themselves -- this body is shared by a board that fills them.
    return got


@needs("console")
def test_perf_line_is_the_one_format(board):
    """Which columns are `-` is the board's own capability claim: the window
    meters are the windowed tier's, the PPA's a board with one (its timeouts
    stay 0), the fences a P4's."""
    got = perf_line_is_the_one_format(board)
    if glass.has("ppa"):
        assert isinstance(got["ppa"], tuple) and len(got["ppa"]) == 5, got
        assert got["ppa"][4] == 0, "PPA timeouts must stay 0: %r" % (got["ppa"],)
    else:
        assert got["ppa"] is None, got["ppa"]
    if not glass.has("windowed"):
        for name in ("wmr", "wmw", "wms"):
            assert got[name] is None, (name, got[name])
    if not glass.has("esp32p4"):
        for name in ("fence_ms", "gfence_ms"):
            assert got[name] is None, (name, got[name])
