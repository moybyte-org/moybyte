# A global assigned in a function that does not declare it: the function's
# own local, read before it is bound (tests/glass/test_carts.py).
ballx = 0


def step():
    ballx += 1


def _update(dt):
    step()


def _draw():
    cls(1)
