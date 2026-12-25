"""The crash record names the run that started or ticked last (moy_play.h, THE
CRASH RECORD): a Python run by its process's name, so a hang or a fault in one
is not the console's own to count toward the recovery screen, and nothing once
it ended."""

from runtime import host_app, moy_play

DT = 1 / 30


def _console(tmp_path):
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    host_app.moy_carts.create("Hang", carts, type="game", src="def _draw():\n    cls(1)\n")
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), font_scale=1,
                                    windowed=True, panel_diagonal_in=7.0)
    return ws, next(c for c in ws.carts.all if c["title"] == "Hang")


def test_a_python_run_is_named_from_its_start_to_its_end(tmp_path):
    ws, cart = _console(tmp_path)
    assert moy_play.named() == ("", 0)
    ws.open(cart)
    p = ws.run.player
    want = ((cart.get("id") or cart["title"])[:23], p.pid)
    assert moy_play.named() == want
    ws.spine.exit_to_caller()
    assert moy_play.named() == ("", 0)


def test_the_run_that_ticks_takes_the_name():
    a = moy_play.begin("local.a")
    b = moy_play.begin("local.b")
    try:
        assert moy_play.named() == ("local.b", b)
        moy_play.guest(a, 0, lambda: None)
        assert moy_play.named() == ("local.a", a)
        moy_play.close(b)
        assert moy_play.named() == ("local.a", a), "another's end leaves it"
    finally:
        moy_play.close(a)
    assert moy_play.named() == ("", 0)
    moy_play.guest(1, 0, int)                 # the shell is never named
    assert moy_play.named() == ("", 0)
