"""A wrap= row in a titled card in a `ui.scroll`: the card's title over it,
its plate under every line the row wraps to, what follows under the card."""
import uitree as ui

s = ui.state(log="")


def press(arg):
    s.log = arg


ui.action("press", "Press", press, takes="arg")

WORDS = ("Colours", "Keys and buttons", "Screen and tiles", "Blocks map", "Verbs")


def page():
    with ui.page(""):
        with ui.scroll("sc"):
            ui.button("press", arg="top", label="Top")
            with ui.group("See also", look="card"):
                with ui.row("chips", wrap=True, gap=6):
                    for k, word in enumerate(WORDS):
                        ui.button("press", arg=str(k), label=word)
            ui.button("press", arg="after", label="After")
