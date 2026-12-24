# Coin Quest as a world cart: the blocks' game, its coins heard by an event.
world.kind("player", tile=1)
world.kind("coin", tile=2, body="area")

def _init():
    load_scene("main")
    stage.score = 0

def _update(dt):
    for player in world.each("player"):
        if btn("left"):
            move_actor(player, -2, 0)
        if btn("right"):
            move_actor(player, 2, 0)
        if btn("up"):
            move_actor(player, 0, -2)
        if btn("down"):
            move_actor(player, 0, 2)

@on("coin", "touch", "player")
def taken(self, player):
    remove_actor(self)
    stage.score += 1
    sfx(0)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    print("SCORE", 4, 4, col("white"))
    print(stage.score, 44, 4, col("yellow"))
