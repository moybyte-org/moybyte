"""sys.exit() in a Python cart ends that cart: with nothing to say as `quit()`
does, with words or a code as its own error. The VM's own reset is a
SystemExit too (native/moy_kernel/moy_loop.h, MOY_LOOP_EXIT), so one a cart
raised restarted the whole console."""

import pytest

from runtime import moy_carts
from test_procs import _app_proc, _night, _two  # noqa: F401 -- the desk's clock
from ws_helpers import build_ws

DT = 1 / 30

WHERE = {
    "body": "import sys\nsys.exit(%s)\n",
    "_init": "import sys\ndef _init():\n    sys.exit(%s)\ndef _update(dt):\n    pmem(0, 9)\n",
    "_update": "import sys\ndef _update(dt):\n    sys.exit(%s)\ndef _draw():\n    pmem(0, 9)\n",
    "_draw": "import sys\ndef _draw():\n    sys.exit(%s)\n",
    "raised": "def _update(dt):\n    raise SystemExit(%s)\n",
}


def _opened(ws, title, src, **man):
    cart = moy_carts.create(title, ws.carts_root, src=src)
    cart.update(man)
    ws.launcher.items.append(cart)
    ws.launcher.sel = ws.launcher.items.index(cart)
    ws.open()
    return cart


@pytest.mark.parametrize("code", ["", "0", "None"])
@pytest.mark.parametrize("where", sorted(WHERE))
def test_an_exit_with_nothing_to_say_leaves_the_cart(tmp_path, where, code):
    ws = build_ws(tmp_path)
    _opened(ws, "Leaves", WHERE[where] % code)
    for _ in range(3):
        ws.frame(DT)
    assert ws.screen == "launcher"
    assert ws.run.player.cart_error is None, ws.run.player.cart_error


@pytest.mark.parametrize("code, says", [('"no map here"', "no map here"), ("3", "exit 3")])
@pytest.mark.parametrize("where", sorted(WHERE))
def test_an_exit_with_words_or_a_code_is_the_carts_error(tmp_path, where, code, says):
    ws = build_ws(tmp_path)
    _opened(ws, "Says", WHERE[where] % code)
    for _ in range(3):
        ws.frame(DT)
    p = ws.run.player
    assert p.cart_error == says and p.crash_line in (2, 3), (p.cart_error, p.crash_line)


def test_nothing_else_a_cart_raises_leaves_the_cart(tmp_path):
    ws = build_ws(tmp_path)
    _opened(ws, "Odd", "class Odd(BaseException):\n    pass\ndef _update(dt):\n    raise Odd('x')\n")
    ws.frame(DT)
    assert ws.run.player.cart_error == "Odd: x"


@pytest.mark.parametrize("code, noticed", [((), False), (("no map here",), True)])
@pytest.mark.parametrize("how", ["shown", "minimised", "a handler"])
def test_a_background_apps_exit_closes_it_alone(tmp_path, how, code, noticed):
    from runtime import moy_log, moybyte, scheduler
    ws, drv, wa, _wb = _two(tmp_path)
    p = ws.procs.list[0]
    _app_proc(ws, drv, p)

    def leave(*_a):
        raise SystemExit(*code)
    if how == "a handler":
        scheduler.attach(ws)
        moy_log.current(p.player.pid)
        try:
            moybyte.after(0, leave)
        finally:
            moy_log.current(moy_log.SHELL)
    else:
        if how == "minimised":
            ws.wm.minimize(wa, True)
        p.player.update = leave
    for _ in range(4):
        scheduler.SCHED.tick()
        drv.frame(DT)
    assert ws.procs.list == [] and ws.cart["title"] == "Brick Siege"
    assert ws.cart_error is None and "desktop" in ws.wm.windows
    assert bool(ws.notices.notice_active()) is noticed


@pytest.mark.parametrize("body, ends", [
    ("import sys\nprint('hello')\nsys.exit()\n", None),
    ("import sys\nprint('hello')\ndef _update(dt):\n    sys.exit()\n", None),
    ("import sys\nprint('hello')\nsys.exit('no map here')\n", "no map here"),
    ("import sys\nprint('hello')\ndef _update(dt):\n    sys.exit('no map here')\n", "no map here"),
])
def test_a_scripts_exit_leaves_its_console_readable(tmp_path, body, ends):
    ws = build_ws(tmp_path)
    moy_carts.save_file("docs", "bye.py", body, ws.carts_root)
    assert ws.run_script("docs", "bye.py") == (True, "")
    for _ in range(3):
        ws.frame(DT)
    said = ws.script_console.text()
    assert ws.run.player.script and ws.script_console.ended
    assert "hello" in said and ("no map here" in said) is (ends is not None), said
    assert "SystemExit" not in said
