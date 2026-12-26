"""A page with a seg of look="pictures" over three values: each value's
word an own picture (`own:face:K`) the app draws on a clear ground
(`ui.pictures.put(..., clear=True)`), a square of one colour in the middle
of its tile."""
import uitree as ui

s = ui.state(face=ui.enum("x", "y", "z", init="x"), log="", on=False, tiles=ui.model("id", id="", word="", pic=ui.IMAGE),
             tab=ui.row_of("tiles"))
ui.labels("FACES", {"x": "own:face:x", "y": "own:face:y", "z": "own:face:z"})

CANVAS = [None]         # the canvas the pictures' layers are made on (the test's glass)
INK = 8                 # the squares' colour (MOY64's red)


def _render(w, h):
    lay = CANVAS[0].new_layer(w, h)
    lay.fill565(0, 0, w, h, 0xF81F)
    lay.rect(w // 4, h // 4, w // 2, h // 2, INK)
    return lay


def opened():
    for k in ("x", "y", "z"):
        ui.pictures.put("face:" + k, render=_render, clear=True)


    for i in range(10):
        s.tiles.put({"id": str(i), "word": "", "pic": ui.image.own("face:" + "xyz"[i % 3])})


def took():
    s.log += s.face


ui.hook("opened", opened)
ui.hook("took", took)
ui.action("alone", "Alone", lambda: None)
ui.action("tile", "Tile", lambda row: None, takes="row")
ui.action("word", "Go", lambda: None)


def build():
    with ui.page("Pictures"):
        ui.seg("Face", "face", labels="FACES", look="pictures", on="took")


def controls():
    """Own pictures as the icons of a toggle and of two buttons, one a picture alone."""
    with ui.page("Pictures"):
        with ui.split("row", sizes=(40, 100, "1*"), gap=4):
            ui.button("alone", icon="own:face:x", alone=True)
            ui.button("word", icon="own:face:y")
            ui.toggle("Sound", "on", icon="own:face:z")


def four():
    """Ten cards of a picture alone, four to a row over the page's width."""
    with ui.page("Pictures"):
        with ui.cards("tiles", cols=4, h=40, pad=6):
            ui.card("tile", label="{.word}", image=".pic")


def tabs():
    """Tabs of a picture alone."""
    with ui.page("Pictures"):
        ui.tabs("tab", text="", icons="{.pic}")


def layer(engine, page=None):
    import uitree_app
    return uitree_app.app_layer("pictures_fx", "Pictures fixture", page or build, engine=engine)
