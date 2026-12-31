"""tests/pictures.py: two pictures apart are said in a line, at once."""

import time

import pytest

from pictures import apart, said

W, H = 1024, 600


def _two():
    a = bytearray(W * H * 3)
    b = bytearray(a)
    for x, y in ((40, 7), (12, 9), (300, 200)):
        b[(y * W + x) * 3 + 1] = 5
    return bytes(a), bytes(b)


def test_the_count_the_first_place_and_the_box():
    a, b = _two()
    assert apart(a, a, W) == ""
    assert apart(a, b, W) == "3 pixels differ, the first at (40, 7), all in (12, 7, 300, 200)"
    assert apart(a, a[:-3], W) == "1843200 bytes of picture, not 1843197"
    assert apart(b"\0\0\1\1", b"\0\0\1\2", 2, 2) == "1 pixels differ, the first at (1, 0), all in (1, 0, 1, 0)"


@pytest.mark.parametrize("wrap", [lambda v: v, lambda v: (3, v), lambda v: {"dark": [v]}, bytearray, list])
def test_a_plain_assert_of_two_glasses_ends_at_once(wrap, monkeypatch):
    monkeypatch.setenv("CI", "true")            # where pytest writes the whole difference
    a, b = map(wrap, _two())
    t = time.monotonic()
    with pytest.raises(AssertionError) as e:
        assert a == b
    assert time.monotonic() - t < 20
    assert "large buffers: 3 of 1843200 places differ, the first 21625" in str(e.value)
    assert len(str(e.value)) < 2000


def test_small_ones_are_pytest_s_to_say():
    assert said(b"ab", b"ac") is None and said([1, 2], [1, 3]) is None and said("a", 1) is None
