"""Make's New picker (`Home.new_cart_and_edit`), chosen as a person does: the
menu it opened, one of its rows pressed, and the deferred make run."""


def new_rows(ws):
    """The open New picker's rows' texts."""
    m = ws.sysmenu
    assert m.open and m.items[0][0] == "header" and m.items[0][4] == "New", (
        "the New picker is not open")
    return [r[4] for r in m.items if r[0] == "item"]


def pick_new(ws, text="Python game"):
    """Press the open New picker's row `text`, and make what it makes."""
    new_rows(ws)
    m = ws.sysmenu
    m.sel = next(i for i, r in enumerate(m.items) if r[0] == "item" and r[4] == text)
    m.activate()
    ws.run_deferred()
