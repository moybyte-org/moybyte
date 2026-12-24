# Star Catcher as a world cart: its rules, its picture and its numbers, the
# stars and sparks moved by the world and their ends heard as events.
STAR = 2        # tiles on the sprite sheet
BASKET = 3
HEART = 6
HEART_EMPTY = 7
LIVES = 3
FLOOR = H - 24
BASKET_W = 44
BASKET_Y = FLOOR - 14

# The boxes meet where a star's middle is over the basket, 6 pixels early.
world.kind("star", tile=STAR, body="area", leave="event")
world.kind("basket", body="area", w=BASKET_W - 8, h=12)
world.kind("spark", body="area", w=1, h=1, gravity=240, life=0.5)

def restart(star):
    star.x = rnd(W - 8) - 4
    star.y = -12 - rnd(H / 2)
    speed = cfg("fall_speed", 70) * (0.7 + rnd(0.6))
    star.vy = speed * (1 + stage.score * 0.02)

def new_game():
    stage.score = 0
    stage.combo = 0
    stage.lives = LIVES
    stage.over = False
    stage.shake = 0
    stage.basket.x = W / 2 - BASKET_W / 2 + 4
    for star in world.each("star"):
        restart(star)

def _init():
    background(col("black"))
    stage.best = 0
    stage.catcher = 1 if cfg("basket", 0) in (1, "robot") else 0
    stage.basket = spawn("basket", 0, BASKET_Y - 2)
    for i in range(cfg("star_count", 5)):
        spawn("star", 0, -20)
    new_game()

def _update(dt):
    if stage.over:
        return
    basket = stage.basket
    if btn("left") or btn("b"):
        basket.x = max(4, basket.x - 200 * dt)
    elif btn("right") or btn("a"):
        basket.x = min(W - BASKET_W + 4, basket.x + 200 * dt)
    stage.shake = max(0, stage.shake - 12 * dt)

@on("star", "touch", "basket")
def caught(self, basket):
    stage.score += 1 + stage.combo // 5
    stage.combo += 1
    stage.best = max(stage.best, stage.score)
    stage.shake = 3
    for spark in world.each("spark"):
        remove_actor(spark)
    for i in range(6):
        spark = spawn("spark", self.x + 4, BASKET_Y)
        spark.vx = rnd(160) - 80
        spark.vy = -20 - rnd(90)
    restart(self)

@on("star", "leave")
def missed(self):
    if stage.over:
        return
    stage.lives -= 1
    stage.combo = 0
    stage.shake = 5
    restart(self)
    if stage.lives == 0:
        stage.over = True
        for star in world.each("star"):
            star.vy = 0
        world.later(stage, 1.2, "again")

@on(stage, "timer", "again")
def again(self):
    new_game()

def _draw():
    # shake the world a little sideways
    camera(rnd(2 * stage.shake) - stage.shake, 0)
    draw_scene()
    yellow = col("yellow")
    for spark in world.each("spark"):
        pix(spark.x, spark.y, yellow)
    # wider than the screen for the shake
    rect(-8, FLOOR, W + 16, 24, col("dark_blue"))
    x = stage.basket.x - 4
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
    if stage.over:
        print("GAME OVER", 124, 112, col("red"))
        print("BEST " + str(stage.best), 136, 130, col("yellow"))
