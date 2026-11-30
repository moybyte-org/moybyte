# An _update that takes no dt: the console calls _update(dt)
# (tests/glass/test_carts.py).
x = 0


def _update():
    pass


def _draw():
    cls(1)
