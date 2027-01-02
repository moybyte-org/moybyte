# Firefly Meadow. Change a number, or change the drawing in the Art tab
# (sprites 0 to 2 and the two rows under them), and look at the desk.
HOW_MANY = 240          # fireflies; by day, dandelion seeds
HOW_FAST = 6            # 1 is slow, 20 is wild
WANDER_SECONDS = 8      # they fly about, then they gather
HOLD_SECONDS = 8        # they hold your drawing, then they let go

# The one rule: every firefly has a place it wants to be, and each picture it
# flies a little way there.


def _draw():
    spr(image("still"), 0, 0)       # Play in the Editor: a still of it
