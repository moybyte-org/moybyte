# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

score = 0

# The kinds of thing it has
world.kind("player")
world.kind("coin")

def _init():
    global score
    load_scene()
    score = 0

def _update(dt):
    for player in world.each("player"):
        update_player(player)
    for coin in world.each("coin"):
        update_coin(coin)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    print("SCORE", 4, 4, col("white"))
    print(score, 44, 4, col("yellow"))

# Each player's scripts
def update_player(player):
    if btn("left"):
        player.x -= 2
    if btn("right"):
        player.x += 2
    if btn("up"):
        player.y -= 2
    if btn("down"):
        player.y += 2

# Each coin's scripts
def update_coin(coin):
    global score
    if touching(coin, "player"):
        remove_actor(coin)
        score += 1
        sfx(0)
