"""A board belongs to one session: a second is refused, naming the first,
and what the first starts is inside it (tools/board_session.py)."""

import os
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import board_session as bs                                       # noqa: E402


@pytest.fixture(autouse=True)
def lock_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(bs.DIR_ENV, str(tmp_path))
    monkeypatch.delenv(bs.ENV, raising=False)
    return tmp_path


def _other(code, env=None):
    """Run `code` in a fresh process that imports board_session."""
    src = "import sys; sys.path.insert(0, %r)\nimport board_session as bs\n%s" % (
        os.path.join(ROOT, "tools"), textwrap.dedent(code))
    return subprocess.run([sys.executable, "-c", src], capture_output=True,
                          text=True, env=env or dict(os.environ), timeout=30)


def test_a_second_session_is_refused_and_told_who_holds_the_board():
    with bs.take("tdeck", "tools/board.py pass tdeck"):
        os.environ.pop(bs.ENV)          # as a process outside the session
        got = _other("""
            try:
                with bs.take("tdeck", "a suite"):
                    print("TOOK")
            except bs.BoardSessionHeld as exc:
                print("HELD", exc)
        """)
    assert "TOOK" not in got.stdout, got.stdout + got.stderr
    assert "HELD" in got.stdout
    assert "pid %d" % os.getpid() in got.stdout
    assert "tools/board.py pass tdeck" in got.stdout


def test_what_a_session_starts_is_inside_it():
    with bs.take("tdeck", "the pass"):
        got = _other("""
            bs.refuse_if_other("tdeck")
            with bs.take("tdeck"):
                print("INSIDE")
        """)
        assert "INSIDE" in got.stdout, got.stderr


def test_one_process_takes_its_own_board_again_and_another_board_freely():
    with bs.take("tdeck"):
        with bs.take("tdeck"):
            assert bs.holder("tdeck") is None
        with bs.take("p4"):
            assert set(bs._ours()) == {"tdeck", "p4"}
        assert set(bs._ours()) == {"tdeck"}
    assert bs.ENV not in os.environ


def test_the_board_is_free_when_the_session_ends_or_its_process_dies():
    with bs.take("tdeck"):
        pass
    assert bs.holder("tdeck") is None
    got = _other("""
        import os
        cm = bs.take("tdeck"); cm.__enter__()
        os._exit(0)
    """)
    assert got.returncode == 0, got.stderr
    assert bs.holder("tdeck") is None
    with bs.take("tdeck"):
        pass


def test_a_check_takes_nothing():
    bs.refuse_if_other("tdeck")
    got = _other("""
        with bs.take("tdeck"):
            print("TOOK")
    """)
    assert "TOOK" in got.stdout, got.stderr


def test_a_board_py_verb_is_refused_while_another_session_holds_the_board(capsys):
    import board
    with bs.take("tdeck", "tools/board.py pass tdeck"):
        os.environ.pop(bs.ENV)
        assert board.main(["tdeck", "state"]) == 2
    err = capsys.readouterr().err
    assert "tdeck belongs to another session: pid %d" % os.getpid() in err


def test_a_session_marks_its_checkout_as_used(tmp_path, monkeypatch):
    """What `tools/worktree.py prune` reads."""
    monkeypatch.setattr(bs, "USED", str(tmp_path / "b" / "board_used"))
    with bs.take("tdeck"):
        assert os.path.exists(bs.USED)
