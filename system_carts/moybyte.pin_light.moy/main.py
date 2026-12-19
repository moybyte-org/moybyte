# PIN LIGHT
# Tap the big button (or press A) to
# switch a light on and off. On a board
# with pins it lights the board's own
# LED. On a console with an LED bar, the
# bar lights too, and B changes its
# colour.

# A console with no pins has no word
# pin_write at all. Ask if it exists,
# then say so instead of crashing.
try:
    pin_write
    HAS_PINS = True
except NameError:
    HAS_PINS = False

# The LED bar, where the console has one
try:
    import moybyte
    BAR = moybyte.leds  # None: no bar
except ImportError:     # no console OS
    BAR = None

# a name for the screen, and 0xRRGGBB
# for the bar
COLOURS = (
    ("green", 0x00FF00),
    ("red", 0xFF0000),
    ("blue", 0x0000FF),
    ("white", 0xFFFFFF),
)

# the button
BX, BY = 80, 96
BW, BH = 160, 64

def _init():
    global pin, on, flash, colour
    global waiting, lit, dark
    # The XIAO's own LED is pin 21; the
    # PIN card picks another board's.
    pin = int(cfg("pin", 21))
    on = False     # is the light on?
    flash = 0.0    # seconds of white
    colour = 0     # which of COLOURS
    # what the pin can answer, made once
    says = "pin " + str(pin) + " reads "
    waiting = says + "..."
    lit = says + "LOW (lit)"
    dark = says + "HIGH (dark)"
    # a light left on by the last run
    # goes off with the OFF we draw
    show_light()

def _update(dt):
    global on, flash, colour
    flash = max(0.0, flash - dt)
    if btnp("b") and BAR is not None:
        colour += 1
        if colour == len(COLOURS):
            colour = 0
        show_light()
    if btnp("a") or tapped_button():
        on = not on
        flash = 0.12
        show_light()

def _draw():
    cls(col("dark_blue"))
    white = col("white")
    print("PIN LIGHT", 116, 24, white)
    if not HAS_PINS and BAR is None:
        print("this console has no pins",
              60, 104, col("orange"))
        print("open it from a board"
              " that does", 36, 120,
              col("light_grey"))
        return
    draw_button()
    grey = col("light_grey")
    if HAS_PINS:
        print(pin_says(), 64, 184, grey)
    if BAR is not None:
        y = 194 if HAS_PINS else 184
        print("B: the bar's colour",
              88, y, grey)
    print("tap it, or press A",
          96, 210, col("dark_grey"))

def show_light():
    if HAS_PINS:
        # this LED is ACTIVE-LOW: 0
        # lights it (seen on a board)
        pin_write(pin, 0 if on else 1)
    if BAR is not None:
        if on:
            BAR.fill(COLOURS[colour][1])
        else:
            BAR.close()  # goes dark

def tapped_button():
    tp = touch()  # x, y, tapped, held
    if tp is None or not tp[2]:
        return False
    x, y = tp[0], tp[1]
    return (BX <= x < BX + BW
            and BY <= y < BY + BH)

def draw_button():
    if flash > 0:
        face = "white"
    elif not on:
        face = "dark_grey"
    elif BAR is not None:
        face = COLOURS[colour][0]
    else:
        face = "green"
    rect(BX, BY, BW, BH, col(face))
    rectb(BX, BY, BW, BH, col("white"))
    if on:
        print("ON", BX + 66, BY + 28,
              col("black"))
    else:
        print("OFF", BX + 62, BY + 28,
              col("white"))

def pin_says():
    # what the board reads back from the
    # pin, not what we asked: None until
    # its first answer
    level = pin_read(pin)
    if level is None:
        return waiting
    if level == 0:
        return lit
    return dark
