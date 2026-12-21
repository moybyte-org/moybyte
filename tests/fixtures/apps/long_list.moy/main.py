# A thousand rows in one list, which the perf pass scrolls (tools/perf_pass.py,
# `tree_pages`): its frames are the engine's alone, so a scroll runs no handler.
# tools/long_rows.py grows it to thousands while it scrolls.
s = ui.state(items=ui.model(key="k", k="", name="", size=""), cur=ui.row_of("items"))
ui.app("Long List", icon="list")

ROWS = 1000


def opened():
    s.items = [{"k": "r%d" % i, "name": "Row %d" % i, "size": "%d KB" % (i * 7 % 97)} for i in range(ROWS)]


ui.hook("opened", opened)


def build():
    with ui.page("Long List"):
        with ui.rows("items", cur="cur"):
            ui.info("{.name}", "{.size}")
