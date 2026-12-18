"""`device_canvas._room` pads a canvas's attribute map past four-fifths
full, and it reads the map once: on a board `obj.__dict__` is a copy of
the instance's map, and every layer a canvas makes (`new_layer`) pads its
map through it.
"""

from device import device_canvas as dc


class _Plain:
    pass


_REAL = _Plain.__dict__["__dict__"]


class _Counted(_Plain):
    """An object that counts its `__dict__` reads and answers each with a
    copy, as a board's instance does."""

    reads = 0

    @property
    def __dict__(self):
        _Counted.reads += 1
        return dict(_REAL.__get__(self))


def test_a_padded_map_is_read_once():
    o = _Counted()
    for i in range(102):
        setattr(o, "a%d" % i, i)
    _Counted.reads = 0
    dc._room(o)
    got = _REAL.__get__(o)
    assert len(got) == 128, len(got)            # 127's map, full: it grows to 167's
    assert sum(1 for k in got if k.startswith("_room")) == 26
    assert _Counted.reads == 1, _Counted.reads


def test_a_spare_an_earlier_call_left_counts():
    o = _Counted()
    for i in range(102):
        setattr(o, "a%d" % i, i)
    dc._room(o)
    for i in range(3):
        setattr(o, "b%d" % i, i)
    dc._room(o)                                 # 131 of 167: room enough
    assert len(_REAL.__get__(o)) == 131


def test_a_second_object_built_the_same_way_takes_the_first_s_spares_unread(monkeypatch):
    """A layer is built at every new_layer with the attributes of the one
    before it: the spares the first of its key took are the next one's, set
    without reading its map."""
    monkeypatch.setattr(dc, "_ROOM_PLANS", {})
    first, second = _Counted(), _Counted()
    for o in (first, second):
        for i in range(102):
            setattr(o, "a%d" % i, i)
    dc._room(first, ("layer", 1))
    _Counted.reads = 0
    dc._room(second, ("layer", 1))
    assert _Counted.reads == 0
    assert _REAL.__get__(second) == _REAL.__get__(first)
    dc._room(second, ("layer", 2))              # another key reads its own
    assert _Counted.reads == 1


def test_a_layer_s_map_is_padded_as_the_first_layer_s(tmp_path):
    """The canvas's own layers: two of one canvas hold the same attributes."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    a = ws.sys_canvas.new_layer(64, 16)
    b = ws.sys_canvas.new_layer(32, 8)
    assert sorted(a.__dict__) == sorted(b.__dict__)
