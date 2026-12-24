# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

score = 0

def _init():
    global score
    score = 0

def _update(dt):
    for player in actors("player"):
        update_player(player)
    for coin in actors("coin"):
        update_coin(coin)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    print("SCORE", 4, 4, col("white"))
    print(score, 44, 4, col("yellow"))

# Each player's scripts
def update_player(player):
    if btn("left"):
        move_actor(player, -2, 0)
    if btn("right"):
        move_actor(player, 2, 0)
    if btn("up"):
        move_actor(player, 0, -2)
    if btn("down"):
        move_actor(player, 0, 2)

# Each coin's scripts
def update_coin(coin):
    global score
    if touching(coin, "player"):
        remove_actor(coin)
        score += 1
        sfx(0)
