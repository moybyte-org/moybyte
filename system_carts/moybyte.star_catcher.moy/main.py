# STAR CATCHER
# Catch the falling stars before they hit the floor! Move
# with LEFT and RIGHT (or B and A). Stars caught in a row
# make a COMBO that scores extra. Miss one and you lose a
# heart; lose all 3 and the game starts over.
# The console's world moves everything. The game says what
# there is, how fast it falls, and what happens when a star
# touches the basket or leaves the screen.

STAR = 2        # tiles on the sprite sheet
BASKET = 3
HEART = 6
HEART_EMPTY = 7
LIVES = 3
FLOOR = H - 24
BASKET_W = 44
BASKET_Y = FLOOR - 14

# A star counts as its middle, and its picture goes around
# it. It touches the basket 6 pixels above the rim, where
# its tip is.
world.kind("star", tile=STAR, ox=-4, oy=-4, w=1, h=1,
           body="area", leave="event")
world.kind("basket", w=BASKET_W, h=20, body="area")
world.kind("spark", w=1, h=1, body="area",
           gravity=240, life=0.5)   # seconds

stage.best = 0  # kept from game to game

def _init():
    background(col("black"))
    stage.score = 0
    stage.combo = 0
    stage.lives = LIVES
    stage.shake = 0     # pixels of screen shake
    stage.over = 0      # seconds of GAME OVER
    # 0 is the frog, 1 the robot (older
    # settings say "robot" in words)
    robot = cfg("basket", 0) in (1, "robot")
    stage.catcher = 1 if robot else 0
    x = W / 2 - BASKET_W / 2
    stage.basket = spawn("basket", x, BASKET_Y - 6)
    for i in range(cfg("star_count", 5)):
        drop(spawn("star", 0, 0))

def drop(star):
    # somewhere above the screen
    star.x = rnd(W - 8)
    star.y = -8 - rnd(H / 2)
    # some stars fall faster than others,
    # and all get faster as you score
    speed = cfg("fall_speed", 70)
    speed *= 0.7 + rnd(0.6)
    star.vy = speed * (1 + stage.score * 0.02)

def _update(dt):
    if stage.over > 0:
        stage.over -= dt
        if stage.over <= 0:
            world.pause(False)
            world.reset()   # everything goes
            _init()
        return
    move_basket(stage.basket, dt)
    stage.shake = max(0, stage.shake - 12 * dt)

def move_basket(basket, dt):
    x = basket.x
    step = 200 * dt     # 200 pixels a second
    if btn("left") or btn("b"):
        x -= step
    elif btn("right") or btn("a"):
        x += step
    basket.x = max(0, min(W - BASKET_W, x))

@on("star", "touch", "basket")
def catch(star, basket):
    # 1 point, and 1 more for every 5 in a row
    stage.score += 1 + stage.combo // 5
    stage.combo += 1
    stage.best = max(stage.best, stage.score)
    stage.shake = 3
    for spark in world.each("spark"):
        remove_actor(spark)
    for i in range(6):
        spark = spawn("spark", star.x, BASKET_Y)
        spark.vx = rnd(160) - 80
        spark.vy = -20 - rnd(90)
    drop(star)

@on("star", "leave")
def miss(star):
    stage.lives -= 1
    stage.combo = 0
    stage.shake = 5
    if stage.lives == 0:
        stage.over = 1.2
        world.pause()       # everything stands still
    drop(star)

def _draw():
    # shake the world a little sideways
    shake = stage.shake
    camera(rnd(2 * shake) - shake, 0)
    palt(0, True)       # black is see-through
    draw_scene()        # the stars
    palt()
    for spark in world.each("spark"):
        pix(spark.x, spark.y, col("yellow"))
    # wider than the screen for the shake
    rect(-8, FLOOR, W + 16, 24, col("dark_blue"))
    x = stage.basket.x
    spr(BASKET, x, BASKET_Y, 0, scale=2, w=3)
    spr(stage.catcher, x + 6, BASKET_Y - 32, 0, scale=4)
    camera()
    draw_info()

def draw_info():
    print("SCORE " + str(stage.score), 8, 8, col("white"))
    if stage.combo >= 2:
        print("X" + str(stage.combo), 8, 26, col("yellow"))
    for i in range(LIVES):
        heart = HEART if i < stage.lives else HEART_EMPTY
        spr(heart, W - 14 - i * 12, 9, 0)
    if stage.over > 0:
        print("GAME OVER", 124, 112, col("red"))
        print("BEST " + str(stage.best), 136, 130, col("yellow"))
