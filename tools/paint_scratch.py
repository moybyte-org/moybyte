"""Paint on a drawing of a run's own, on a board, gone again afterwards: what a
board's tests and benches draw never joins the drawings its card holds, and the
drawing somebody had open is the open one again.

    paint_scratch.begin(board)      # Paint stands open: a blank page of its own
    ...strokes, saves...
    paint_scratch.end(board)        # Paint left: the page's files removed

`board` is a serial board's link (`pyexec`, `drain`). A run that opens Paint and
draws nothing needs neither: a page nobody marked is never written.
"""

BEGIN = """
a = ws.app('artwork')
if getattr(ws, '_ps_was', None) is None:
    ws._ps_was = (a._art.doc_name(), a._art._prefs.get('doc_kind'))
a._fresh_doc(a.doc.W, a.doc.H)
ws._ps_doc = a._art.doc_name()
ws.mark_dirty()
"""

END = """
import os as _os
_was, _doc = getattr(ws, '_ps_was', None), getattr(ws, '_ps_doc', None)
if _was is not None:
    _art = ws.app('artwork')._art
    if _doc:
        for _f in (ws.carts_store.file_path, ws.carts_store.history_path):
            _p = _f('drawings', _doc, ws.carts_root)
            try:
                _os.remove(_p)
            except OSError:
                pass
            __import__('moy_store').forget_bak(_p)
    _art._set_doc_name(_was[0], _was[1])
    if _was[0] is None:         # no drawing to go back to: a new page nobody marked
        ws.app('artwork')._first_save = True
    ws._ps_was = ws._ps_doc = None
"""


def begin(board):
    """Paint, open, on a blank page: the drawing that was open keeps its file."""
    assert board.pyexec(BEGIN), "Paint took no page of the run's own"
    board.drain(1.0)


def end(board):
    """The page's drawing, its backup and its sidecar removed, and Paint's
    open drawing the one from before. Nothing where no `begin` came."""
    board.pyexec(END)
