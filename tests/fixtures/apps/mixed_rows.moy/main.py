# One long page of a settings page's rows, which the perf pass scrolls
# (tools/perf_pass.py, `tree_pages`). It stands still: its numbers are only
# comparable while the page is the same, so a new page is a new cart and a new
# metric beside this one. It uses names from API level 25 and below.
WAYS = ("one", "two", "three")
TOGGLES = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet")
FACTS = (("Version", "1.2.3"), ("Built", "26 December"), ("Board", "A board with a long name"),
         ("Storage", "12.4 MB free"), ("Memory", "20 MB free"), ("Address", "192.168.1.20"))

s = ui.state(word="Living room", place="Belgrade", way=ui.enum(*WAYS, init="one"),
             rest=ui.enum(*WAYS, init="two"), dim=ui.enum(*WAYS, init="three"), loud=3, light=5, name="Moy",
             facts=ui.model(key="label", label="", value=""), **dict((t, i % 2 == 0) for i, t in enumerate(TOGGLES)))
ui.app("Mixed Rows", icon="list")
ui.labels("ways", {"one": "Carousel", "two": "Grid", "three": "Icons"})


def opened():
    s.facts = [{"label": a, "value": b} for a, b in FACTS]


def nothing():
    pass


ui.hook("opened", opened)
for i in range(16):
    ui.action("go%d" % i, "Page number %d" % (i + 1), nothing)


def flips(names):
    for t in names:
        ui.toggle("Setting " + t, t)


def build():
    with ui.page("Mixed Rows"):
        with ui.group("General"):
            ui.link("go0", "{word}")
            ui.link("go1", "Off")
            ui.link("go2", "{word}")
            ui.seg("Home style", "way", labels="ways", look="cycle")
            ui.slider("Volume", "loud", 0, 7, look="steps", icon="{loud?volume:mute}")
            ui.slider("Brightness", "light", 0, 7, look="steps")
            ui.link("go3", "{place}")
            ui.info("Name", "{name}")
            flips(TOGGLES[:2])
        with ui.group("Play"):
            flips(TOGGLES[2:5])
        with ui.group("Power"):
            ui.seg("Dim after", "dim", labels="ways", look="cycle")
            ui.seg("Rest after", "rest", labels="ways", look="cycle")
        with ui.group("Updates"):
            ui.link("go4")
            ui.link("go5")
        with ui.group("Access"):
            ui.link("go6", "On")
            ui.link("go7", "3 running")
        with ui.group("Developer"):
            flips(TOGGLES[5:])
        with ui.group("About"):
            with ui.rows("facts"):
                ui.info("{.label}", "{.value}")
            ui.link("go8")
            ui.link("go9", "4 of 12")
            for i in range(10, 16):
                ui.link("go%d" % i)
