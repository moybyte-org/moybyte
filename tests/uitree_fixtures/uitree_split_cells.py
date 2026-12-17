"""A split row of three equal cells with a gap between them, flowing in a
`ui.scroll` and placed as a page's only node: every cell as wide as the
others, the last ending at the split's edge."""
import uitree as ui

s = ui.state(log="")


def press(arg):
    s.log = arg


ui.action("press", "Press", press, takes="arg")


def flowing():
    with ui.page(""):
        with ui.scroll("sc"):
            ui.button("press", arg="top", label="Top")
            with ui.split("row", sizes="1* 1* 1*", gap=6, pad=6):
                for k in range(3):
                    ui.button("press", arg=str(k), label="Cell %d" % k)


def placed():
    with ui.page(""):
        with ui.split("row", sizes="1* 1* 1*", gap=6, pad=6):
            for k in range(3):
                ui.button("press", arg=str(k), label="Cell %d" % k)
