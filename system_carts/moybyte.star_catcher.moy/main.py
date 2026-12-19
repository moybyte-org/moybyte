# STAR CATCHER
# Catch the falling stars before they
# hit the floor! Move with LEFT and RIGHT
# (or B and A). Stars caught in a row make
# a COMBO that scores extra. Miss one and
# you lose a heart; lose all 3 and the
# game starts over.

STAR = 2        # tiles on the sprite sheet
BASKET = 3
HEART = 6
HEART_EMPTY = 7
LIVES = 3
FLOOR = H - 24
BASKET_W = 44
BASKET_Y = FLOOR - 14
best = 0        # kept from game to game

class Star:
    def __init__(self):
        self.restart()

    def restart(self):
        # somewhere above the screen
        self.x = rnd(W - 8)
        self.y = -8 - rnd(H / 2)
        # some stars fall faster than others,
        # and all get faster as you score
        speed = cfg("fall_speed", 70)
        speed *= 0.7 + rnd(0.6)
        self.speed = speed * (1 + score * 0.02)

class Spark:
    def __init__(self):
        self.life = 0

    def fly(self, x, y):
        self.x = x
        self.y = y
        self.vx = rnd(160) - 80
        self.vy = -20 - rnd(90)
        self.life = 0.5   # seconds

    def move(self, dt):
        if self.life > 0:
            self.life -= dt
            self.x += self.vx * dt
            self.y += self.vy * dt
            self.vy += 240 * dt   # gravity

def _init():
    global score, combo, lives, basket_x
    global catcher, stars, sparks
    global flash, shake, game_over
    background(col("black"))
    score = 0
    combo = 0
    lives = LIVES
    basket_x = W / 2 - BASKET_W / 2
    # 0 is the frog, 1 the robot (older
    # settings say "robot" in words)
    robot = cfg("basket", 0) in (1, "robot")
    catcher = 1 if robot else 0
    stars = []
    for i in range(cfg("star_count", 5)):
        stars.append(Star())
    sparks = []
    for i in range(6):
        sparks.append(Spark())
    flash = 0       # seconds of white flash
    shake = 0       # pixels of screen shake
    game_over = 0   # seconds of GAME OVER

def _update(dt):
    global flash, shake, game_over
    if game_over > 0:
        game_over -= dt
        if game_over <= 0:
            _init()
        return
    move_basket(dt)
    for star in stars:
        star.y += star.speed * dt
        if in_basket(star):
            catch(star)
        elif star.y > H:
            miss(star)
    for spark in sparks:
        spark.move(dt)
    flash = max(0, flash - dt)
    shake = max(0, shake - 12 * dt)

def _draw():
    if flash > 0:
        cls(col("white"))
    # shake the world a little sideways
    camera(rnd(2 * shake) - shake, 0)
    for star in stars:
        spr(STAR, star.x - 4, star.y - 4, 0)
    for spark in sparks:
        if spark.life > 0:
            pix(spark.x, spark.y, col("yellow"))
    # wider than the screen for the shake
    rect(-8, FLOOR, W + 16, 24, col("dark_blue"))
    spr(BASKET, basket_x, BASKET_Y, 0, scale=2, w=3)
    spr(catcher, basket_x + 6, BASKET_Y - 32, 0, scale=4)
    camera()
    draw_info()

def move_basket(dt):
    global basket_x
    step = 200 * dt     # 200 pixels a second
    if btn("left") or btn("b"):
        basket_x -= step
    elif btn("right") or btn("a"):
        basket_x += step
    elif cfg("autoplay", 0):
        # chase the star that lands first
        star = min(stars, key=land_time)
        goal = star.x - BASKET_W / 2
        basket_x += max(-step, min(step, goal - basket_x))
    basket_x = max(0, min(W - BASKET_W, basket_x))

def land_time(star):
    return (BASKET_Y - star.y) / star.speed

def in_basket(star):
    over = basket_x <= star.x <= basket_x + BASKET_W
    # -6: the star's tip reaches the rim first
    down = BASKET_Y - 6 <= star.y <= FLOOR
    return over and down

def catch(star):
    global score, combo, best, flash, shake
    # 1 point, and 1 more for every 5 in a row
    score += 1 + combo // 5
    combo += 1
    best = max(best, score)
    flash = 0.18
    shake = 3
    for spark in sparks:
        spark.fly(star.x, BASKET_Y)
    star.restart()

def miss(star):
    global lives, combo, shake, game_over
    lives -= 1
    combo = 0
    shake = 5
    if lives == 0:
        game_over = 1.2
    star.restart()

def draw_info():
    print("SCORE " + str(score), 8, 8, col("white"))
    if combo >= 2:
        print("X" + str(combo), 8, 26, col("yellow"))
    for i in range(LIVES):
        heart = HEART if i < lives else HEART_EMPTY
        spr(heart, W - 14 - i * 12, 9, 0)
    if game_over > 0:
        print("GAME OVER", 124, 112, col("red"))
        print("BEST " + str(best), 136, 130, col("yellow"))
