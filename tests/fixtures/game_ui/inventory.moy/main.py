# TINY BAG: walk about with the d-pad; A opens your bag. The
# bag and the chest are item grids on a page that pauses the
# game (the 2D world design's spike S2,
# #461): the d-pad walks the cells,
# A lifts an item and A again drops it, B puts it back, and a
# finger drags one. B closes the bag.

s = ui.state(
    bag=ui.model(key="id", id="", tile=0, count=0),
    chest=ui.model(key="id", id="", tile=0, count=0),
)
ui.skin(panel=32, focus=35, item=38, button=41, ink=7, dim=6,
        focus_ink=10, key=14)

BAG = ((1, 1), (2, 3), (-1, 0), (5, 2),
       (-1, 0), (3, 1), (-1, 0), (-1, 0))
CHEST = ((4, 1), (-1, 0), (-1, 0), (2, 1))


def fill(name, items):
    rows = []
    for i in range(len(items)):
        tile, count = items[i]
        rows.append({"id": name + str(i), "tile": tile, "count": count})
    return rows


def move(a, b):
    # the two cells trade what they hold: (grid, index) each
    (ga, ia), (gb, ib) = a, b
    ma = getattr(s, ga)
    mb = getattr(s, gb)
    ra = ma[ia]
    rb = mb[ib]
    ta, ca = ra.tile, ra.count
    ma.update(ra.id, tile=rb.tile, count=rb.count)
    mb.update(rb.id, tile=ta, count=ca)


ui.action("move", "Move", move, takes="cells")


def bag():
    with ui.page(""):
        with ui.popover("bag", w=120):
            ui.label("BAG", align="center")
            ui.items("bag", "bag", cols=4, rows=2, move="move")
            ui.label("CHEST", align="center")
            ui.items("chest", "chest", cols=4, rows=1, move="move")


def _init():
    global x, y
    x, y = 152, 112
    s.bag = fill("b", BAG)
    s.chest = fill("c", CHEST)


def _update(dt):
    global x, y
    if btnp("a"):
        ui.push(bag)
        return
    if btn("left"):
        x -= 2
    if btn("right"):
        x += 2
    if btn("up"):
        y -= 2
    if btn("down"):
        y += 2
    x = max(0, min(x, 312))
    y = max(0, min(y, 232))


def _draw():
    cls(col("dark_green"))
    for i in range(0, 320, 32):
        rect(i, 0, 1, 240, col("green"))
    for j in range(0, 240, 32):
        rect(0, j, 320, 1, col("green"))
    spr(0, x, y, 14)
    print("A: BAG", 4, 228, col("white"))
