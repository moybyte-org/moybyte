"""A finger on the update screen: its buttons, as its last frame placed them."""

import ui_checks


def draw(uu, n=2):
    """`n` frames, and the moment a changed button takes to answer gone by."""
    for _ in range(n):
        uu._draw_update(1.0 / 30)
    uu._words_at = None


def tap(uu, x, y):
    uu._update_pointer(x, y, True)
    draw(uu)


def button(uu, key):
    """The box of the button `key` ("go", "leave"), or None where none shows."""
    draw(uu)
    if not (uu._screen()[2 if key == "go" else 3]):
        return None
    for sid, _kind, box, _whole in ui_checks.stop_boxes(uu._page()):
        if sid == key:
            return box
    return None


def press(uu, key):
    x, y, w, h = button(uu, key)
    tap(uu, x + w // 2, y + h // 2)
