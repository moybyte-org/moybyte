"""The kernel spine's interface, pinned once for every binding: the C spine
(native/moy_spine, docs/history/kernel_spine_2026-10.md) and its Python oracle
(tests/spine_twin.py), each test unchanged.

`BINDINGS` names each implementation by its module: the Python oracle, and the
C spine over the host's C ABI through ctypes (runtime/host/moy_spine_binding.py).
tests/test_moy_spine_twins.py runs this same file on the boards' VM over the
native module. The semantic trace in tests/test_semantic_traces.py replays one
session of this interface on every VM and pins the handle VALUES; this file
pins the rules:

  * a handle is gen << GEN_SHIFT | kind << KIND_SHIFT | slot: never 0, below
    2**30, the first row slot 0 at generation 1;
  * a handle another table made, a released one and a forged one raise
    StaleHandle (a ValueError) and valid() says False; a non-int raises
    TypeError; a freed slot is reused lowest-first under the next generation,
    which wraps from GEN_MAX to 1; a full table is OSError(ENOSPC);
  * an app id or a back-stack kind is a str of 1..ID_MAX bytes;
  * the back-stack's root is the launcher, goto answers STAYED / PUSHED /
    RETURNED, a kind is on it at most once;
  * a run's exit route follows its caller's kind; the app-return only sets;
  * settings rows hold JSON text and `set` is the one way in: it marks the
    store dirty and persists it through the save hook, a failed write leaves it
    dirty for the next, `get` decodes a row afresh, a load that is refused
    changes nothing, and the file is the bytes json.dumps writes.
"""

import json

import pytest

try:
    from runtime import moy_spine_binding
except ImportError:         # the VM's run of this file has no tools/
    moy_spine_binding = None
if moy_spine_binding is None:
    # On a VM `runtime.moy_spine` is the one under test, native or the oracle
    # (tests/vm_suite.py puts it there).
    from runtime import moy_spine
    BINDINGS = {"vm": moy_spine}
else:
    import spine_twin
    BINDINGS = {"python": spine_twin}
    BINDINGS.update(moy_spine_binding.host_bindings())


@pytest.fixture(params=sorted(BINDINGS))
def sp(request):
    return BINDINGS[request.param]


def _into(texts, make):
    """The rows `make(save)` gives, `save` keeping each text it writes."""
    rows = make(lambda: texts.append(rows.dump()))
    return rows


# -- handle tables ----------------------------------------------------------

def _h(sp, kind, slot, gen):
    return (gen << sp.GEN_SHIFT) | (kind << sp.KIND_SHIFT) | slot


def test_a_handle_is_kind_slot_and_generation(sp):
    t = sp.Table(3, "thing")
    a, b = t.new("a"), t.new("b")
    assert (a, b) == (_h(sp, 3, 0, 1), _h(sp, 3, 1, 1))
    assert t.get(a) == "a" and t.get(b) == "b" and t.count() == 2
    # the generation sits where the store index's does
    from runtime import moy_index
    assert sp.GEN_SHIFT == moy_index.SLOT_BITS and sp.GEN_MAX == moy_index.GEN_MAX


# The kinds of moy_htab.h, one per client table: sprint 3's carve added all
# but APP (native/moy_glass/moy_buf.h), and its audio pass
# CLIP, the sample voice's clips.
KINDS = {"GRANT": 12, "APP": 1, "BUF": 2, "CANVAS": 3, "SURF": 4, "OWNER": 5, "SRC": 6,
         "PEER": 7, "AUDIO": 8, "CLIP": 9}


def test_the_kinds_are_the_headers(sp):
    for name, kind in KINDS.items():
        assert getattr(sp, "KIND_" + name) == kind, name
    try:
        src = open(__file__.rsplit("/", 2)[0]
                   + "/native/moy_spine/moy_htab.h").read()
    except (NameError, OSError):     # a VM run: no __file__, no tree beside it
        return
    for name, kind in KINDS.items():
        assert "MOY_KIND_%s = %d," % (name, kind) in src, name


def test_a_released_or_foreign_handle_is_refused_loudly(sp):
    t, u = sp.Table(1, "app"), sp.Table(2, "buf")
    h = t.new("x")
    assert not u.valid(h)
    with pytest.raises(sp.StaleHandle, match="stale buf handle"):
        u.get(h)                         # same slot and generation, other table
    assert t.release(h) == "x"
    for fn in (t.get, t.release, lambda x: t.put(x, 1)):
        with pytest.raises(sp.StaleHandle):
            fn(h)
    assert not t.valid(h)
    for forged in (0, -1, _h(sp, 1, 9, 1), _h(sp, 1, 0, sp.GEN_MAX + 1)):
        assert not t.valid(forged)
        with pytest.raises(ValueError):
            t.get(forged)
    for junk in (None, "1", 1.0):
        assert not t.valid(junk)
        with pytest.raises(TypeError):
            t.get(junk)


def test_a_freed_slot_is_reused_lowest_first_under_its_next_generation(sp):
    t = sp.Table(1, "app", 4)
    hs = [t.new(i) for i in range(4)]
    with pytest.raises(OSError) as e:
        t.new(9)
    assert e.value.args[0] == 28
    t.release(hs[2])
    t.release(hs[1])
    assert t.new("again") == _h(sp, 1, 1, 2)
    assert t.handles() == [hs[0], _h(sp, 1, 1, 2), hs[3]]


def test_the_generation_wraps_to_one(sp):
    t = sp.Table(1, "app", 1)
    for _ in range(sp.GEN_MAX - 1):
        t.release(t.new(0))
    h = t.new(0)
    assert h >> sp.GEN_SHIFT == sp.GEN_MAX and h < (1 << 30)
    t.release(h)
    assert t.new(0) >> sp.GEN_SHIFT == 1


def test_a_table_takes_a_kind_and_a_size_it_can_name(sp):
    for kind, slots in ((0, 4), (16, 4), (1, 0), (1, sp.SLOTS + 1)):
        with pytest.raises(ValueError):
            sp.Table(kind, "x", slots)
    with pytest.raises(TypeError):
        sp.Table(1, 5)


def test_a_table_holds_any_object_and_gives_it_back(sp):
    t = sp.Table(2, "buf")
    rows = ["s", 3, None, (1, 2), [4], {"k": 5}]
    hs = [t.new(r) for r in rows]
    assert [t.get(h) for h in hs] == rows and t.count() == len(rows)
    t.put(hs[0], "t")
    assert t.release(hs[0]) == "t" and t.release(hs[2]) is None
    assert t.handles() == [hs[1], hs[3], hs[4], hs[5]]


# -- the app registry -------------------------------------------------------

def test_the_registry_keeps_ids_and_metadata_not_objects(sp):
    reg = sp.AppRegistry()
    h = reg.register("files", "Files", [310, 230])
    assert reg.find("files") == h and reg.find("paint") == 0
    assert (reg.app_id(h), reg.title(h), reg.min_size(h)) == ("files", "Files", (310, 230))
    g = reg.register("calc", "CALC")
    assert reg.min_size(g) is None
    assert reg.handles() == [h, g] and reg.count() == 2
    with pytest.raises(ValueError, match="duplicate app id: files"):
        reg.register("files", "again")
    with pytest.raises(TypeError):
        reg.register(None, "x")
    with pytest.raises(TypeError):
        reg.find(7)
    for bad in ("", "x" * (sp.ID_MAX + 1)):
        with pytest.raises(ValueError):
            reg.register(bad, "x")
    with pytest.raises(sp.StaleHandle, match="stale app handle"):
        reg.title(h + (1 << sp.GEN_SHIFT))


def test_a_min_size_is_two_ints_that_fit_32_bits(sp):
    reg = sp.AppRegistry()
    h = reg.register("a", "A", (-5, (1 << 31) - 1))
    assert reg.min_size(h) == (-5, (1 << 31) - 1)
    for bad in ((1 << 31, 1), (1, -(1 << 31) - 1), (1 << 40, 1)):
        with pytest.raises(ValueError):
            reg.register("b", "B", bad)
    assert reg.find("b") == 0 and reg.count() == 1
    assert reg.title(reg.register("c", 42)) == "42"     # a title is str()'d
    assert reg.title(reg.register("d", "\u00e9t\u00e9")) == "\u00e9t\u00e9"


# -- the back-stack ---------------------------------------------------------

def test_goto_pushes_returns_and_stays(sp):
    st = sp.BackStack()
    assert st.kinds() == ["launcher"] and st.top() == "launcher"
    assert st.goto("launcher") == sp.STAYED
    assert st.goto("menu") == sp.PUSHED
    assert st.goto("desktop") == sp.PUSHED
    assert st.goto("settings") == sp.PUSHED
    assert st.goto("menu") == sp.RETURNED
    assert st.kinds() == ["launcher", "menu"] and st.depth() == 2
    assert st.has("menu") and not st.has("desktop")
    assert st.index("menu") == 1 and st.index("desk") == -1
    assert st.goto("launcher") == sp.RETURNED and st.kinds() == ["launcher"]


def test_top_follows_every_change(sp):
    """top() is asked after every op, the way the frame loop asks it: the
    native binding keeps the last top's interned name, and a new top of the
    same length ("menu" after "desk") must still read as itself."""
    st = sp.BackStack()
    seen = [st.top()]
    for op, arg in (("goto", "desk"), ("goto", "menu"), ("goto", "desk"),
                    ("goto", "file"), ("remove", "file"), ("restore", ["menu"]),
                    ("restore", ["desk", "menu", "file"]), ("goto", "launcher")):
        getattr(st, op)(arg)
        seen.append(st.top())
        assert st.top() == st.kinds()[-1]
    assert seen == ["launcher", "desk", "menu", "desk", "file", "desk", "menu",
                    "file", "launcher"]


def test_remove_takes_one_kind_and_never_the_root(sp):
    st = sp.BackStack()
    for k in ("desk", "menu", "desktop", "settings"):
        st.goto(k)
    assert st.remove("desktop") is True
    assert st.kinds() == ["launcher", "desk", "menu", "settings"]
    assert st.remove("desktop") is False
    assert st.remove("launcher") is False and st.top() == "settings"


def test_restore_puts_parked_kinds_back_above_the_root(sp):
    """The route's restore op (docs/theme_and_shell_2026-11.md §8.1): the stack
    becomes the root and the kinds given, whatever stood above the root
    before, and a refused list changes nothing."""
    st = sp.BackStack()
    for k in ("settings", "desktop"):
        st.goto(k)
    assert st.restore(["desk", "picker", "menu"]) is None
    assert st.kinds() == ["launcher", "desk", "picker", "menu"]
    assert st.top() == "menu" and st.index("picker") == 2
    st.restore([])
    assert st.kinds() == ["launcher"]
    st.restore(("desk", "files"))
    for bad, exc in ((["desk", "desk"], ValueError),
                     (["launcher"], ValueError),
                     (["desk", ""], ValueError),
                     (["desk", None], TypeError),
                     (["k%d" % i for i in range(st.DEPTH)], OSError)):
        with pytest.raises(exc):
            st.restore(bad)
        assert st.kinds() == ["launcher", "desk", "files"]
    st.restore(["k%d" % i for i in range(st.DEPTH - 1)])
    assert st.depth() == st.DEPTH


def test_the_back_stack_refuses_what_it_cannot_hold(sp):
    st = sp.BackStack()
    for bad, exc in ((None, TypeError), ("", ValueError),
                     ("x" * (sp.ID_MAX + 1), ValueError)):
        with pytest.raises(exc):
            st.goto(bad)
    for i in range(st.DEPTH - 1):
        st.goto("k%d" % i)
    with pytest.raises(OSError) as e:
        st.goto("one-more")
    assert e.value.args[0] == 28 and st.depth() == st.DEPTH


# -- the return records -----------------------------------------------------

def test_an_exit_routes_by_its_callers_kind(sp):
    reg = sp.AppRegistry()
    reg.register("files", "Files")
    rt = sp.Returns(reg)
    for caller, route in ((sp.EDITOR, sp.ROUTE_EDITOR), ("files", sp.ROUTE_APP),
                          ("launcher", sp.ROUTE_HOME), (None, sp.ROUTE_HOME)):
        rt.run(caller)
        assert rt.route(False) == route
        assert rt.route(True) == sp.ROUTE_WINDOW
        assert rt.caller() == caller            # route spends nothing
        assert rt.spend() == caller and rt.caller() is None
    with pytest.raises(TypeError):
        rt.run(object())


def test_the_app_return_only_sets_and_only_for_an_app(sp):
    reg = sp.AppRegistry()
    reg.register("files", "Files")
    rt = sp.Returns(reg)
    assert rt.note("menu") is False and rt.back() is None
    assert rt.note("files") is True and rt.back() == "files"
    assert rt.note("settings") is False and rt.back() == "files"
    rt.run("menu")
    rt.spend()
    assert rt.back() == "files"                 # it survives a nested run
    assert rt.take_back() == "files" and rt.back() is None


def test_the_kernels_tables_outlive_their_views(sp):
    """kernel(fresh): the console's tables as the kernel's own
    (docs/history/kernel_cartpath_2026-10.md section 5.4) -- one set, made once, which
    a view dropping (a VM stop's sweep) does not free. A return start
    (fresh False) reads the route the stopped VM left; every start clears the
    registry, and any other start puts the rest back."""
    apps, back, returns = sp.kernel(True)
    apps.register("files", "Files")
    back.goto("desktop")
    returns.run("menu")
    del apps, back, returns
    import gc
    gc.collect()
    apps, back, returns = sp.kernel(False)
    assert back.kinds() == ["launcher", "desktop"]
    assert returns.caller() == "menu"
    assert apps.count() == 0 and apps.find("files") == 0
    assert apps.register("files", "Files") != 0
    apps, back, returns = sp.kernel(True)
    assert back.kinds() == ["launcher"] and returns.caller() is None
    assert apps.count() == 0


def test_the_kernels_settings_rows_outlive_their_views(sp):
    """kernel_settings(save, fresh): system.json's rows as the kernel's own,
    which a dropped view (a VM stop's sweep) leaves; a return start reads
    them, any other start empties them, and each view writes through its own
    hook."""
    files = []
    rows = _into(files, lambda save: sp.kernel_settings(save, True))
    rows.set("theme", "forest")
    assert files == ['{"theme": "forest"}']
    del rows
    import gc
    gc.collect()
    later = []
    rows = _into(later, lambda save: sp.kernel_settings(save, False))
    assert rows.get("theme") == "forest" and not rows.dirty()
    rows.set("font", 2)
    assert later == ['{"theme": "forest", "font": 2}'] and len(files) == 1
    rows = _into(later, lambda save: sp.kernel_settings(save, True))
    assert rows.keys() == [] and rows.dump() == "{}"


# -- the settings store -----------------------------------------------------

def test_an_apps_service_goes_from_every_row_in_one_write(sp):
    """moy_settings.h, AN APP'S SERVICE: its own members alone, an emptied row
    whole, and rows of another shape left as they are."""
    wrote = []
    s = sp.Settings(lambda: wrote.append(1) or True)
    name, other = "kenny.a_long_name_for_a_jet", "k\u00e9n.b"
    guard = "service:" + name[:23]
    rows = {"theme": "dusk", "service_run": {name: False, other: True},
            "service_restart": {name: "always"},
            "autorun_guard": {guard: 1, "front:" + name[:23]: 1},
            "autorun_off": ["service:" + other, guard, 7, "front:" + name[:23], guard]}
    for key in rows:
        s.set(key, rows[key], False)
    s.set("service_need", 5, False)
    assert s.forget_service("nobody.here") is False and not wrote
    assert s.forget_service(name) is True and len(wrote) == 1
    assert json.loads(s.dump()) == {
        "theme": "dusk", "service_run": {other: True}, "service_need": 5,
        "autorun_guard": {"front:" + name[:23]: 1},
        "autorun_off": ["service:" + other, 7, "front:" + name[:23]]}
    assert s.forget_service(name) is False and len(wrote) == 1
    assert s.forget_service(other) is True
    assert sorted(s.keys()) == ["autorun_guard", "autorun_off", "service_need", "theme"]


def test_settings_rows_hold_json_text_and_dump_the_file(sp):
    s = sp.Settings()
    assert s.load('{"theme": "outline", "favorites": ["/a.moy"], "fs": 2}') == 3
    assert sorted(s.keys()) == ["favorites", "fs", "theme"]
    assert s.text("theme") == '"outline"' and s.text("nope") is None
    assert s.get("theme") == "outline" and s.get("favorites") == ["/a.moy"]
    assert s.get("fs") == 2 and s.get("nope") is None and s.get("nope", 7) == 7
    s.set("fs", 3)
    s.set_text("guard", '{"open": null}')
    assert s.delete("theme") is True and s.delete("theme") is False
    assert json.loads(s.dump()) == {"favorites": ["/a.moy"], "fs": 3,
                                    "guard": {"open": None}}
    with pytest.raises(ValueError):
        s.set_text("fs", "not json")
    with pytest.raises(TypeError):
        s.set_text("fs", 3)
    with pytest.raises(ValueError):
        s.load("[1, 2]")
    with pytest.raises(ValueError):
        s.get("")
    with pytest.raises(ValueError):
        s.set("", 1)
    with pytest.raises(TypeError):
        s.set(None, 1)
    with pytest.raises(TypeError):
        s.text(3)


def test_a_value_decodes_to_what_json_loads_makes_of_it(sp):
    s = sp.Settings()
    values = [None, True, False, 0, -7, 123456789, 2 ** 40, 1.5, "", "plain",
              "q\"uote\n", "caf\u00e9", [], {}, [1, [2, {"a": None}]],
              {"k": [True, "x"], "n": {"m": -1}}]
    for i, v in enumerate(values):
        s.set("k%d" % i, v, False)
    for i, v in enumerate(values):
        got = s.get("k%d" % i)
        assert got == v and type(got) is type(v), (i, v, got)
    s.set_text("padded", " 7 ", False)
    s.set_text("neg", "-0", False)
    assert s.get("padded") == 7 and s.get("neg") == 0 and s.text("padded") == " 7 "


def test_a_row_is_decoded_afresh_so_a_caller_cannot_change_it(sp):
    s = sp.Settings()
    s.set("l", [1, [2], {"a": 3}])
    got = s.get("l")
    got.append(9)
    got[1].append(8)
    got[2]["b"] = 7
    assert s.get("l") == [1, [2], {"a": 3}] and s.text("l") == '[1, [2], {"a": 3}]'


def test_a_write_marks_the_store_dirty_and_persists_it(sp):
    wrote = []
    s = _into(wrote, sp.Settings)
    assert not s.dirty() and s.flush() is True and wrote == []
    s.set("fs", 3)
    assert wrote == ['{"fs": 3}'] and not s.dirty()
    s.set("theme", "outline")
    s.set("fs", 2)
    assert wrote[1:] == ['{"fs": 3, "theme": "outline"}',
                         '{"fs": 2, "theme": "outline"}']
    assert s.delete("theme") is True
    assert wrote[-1] == '{"fs": 2}' and len(wrote) == 4
    assert s.delete("theme") is False and len(wrote) == 4      # nothing to write
    s.set_text("raw", " [1] ")
    assert wrote[-1] == '{"fs": 2, "raw":  [1] }'
    assert not s.dirty() and s.flush() is True and len(wrote) == 5


def test_a_write_that_did_not_land_leaves_the_store_dirty(sp):
    """`unlanded`: the next write carries the rows, whose gen is as it was.
    It is for a write that failed, most likely with the memory full: on the VM
    it runs with the heap locked."""
    wrote = []
    s = _into(wrote, sp.Settings)
    s.set("fs", 3)
    g = s.gen()
    try:
        from micropython import heap_lock, heap_unlock
    except ImportError:
        heap_lock = heap_unlock = lambda: None
    heap_lock()
    s.unlanded()
    heap_unlock()
    assert s.dirty() and s.gen() == g and len(wrote) == 1
    assert s.flush() is True and wrote[1:] == ['{"fs": 3}'] and not s.dirty()


def test_the_generation_counts_every_change_clean_or_not(sp):
    """`gen` moves on each set, delete and load and on nothing else, a write
    landing or not: a reader keyed on the rows compares it, not their text."""
    s = sp.Settings(lambda: None)
    g0 = s.gen()
    s.get("a")
    s.text("a")
    s.flush()
    assert s.gen() == g0
    s.set("a", 1)
    assert s.gen() == g0 + 1 and not s.dirty()
    s.set("a", 1, persist=False)
    assert s.gen() == g0 + 2
    assert s.delete("b") is False and s.gen() == g0 + 2
    assert s.delete("a") is True and s.gen() == g0 + 3
    s.load('{"x": 2}')
    assert s.gen() == g0 + 4 and s.get("x") == 2


def test_a_failed_write_leaves_the_store_dirty_until_one_lands(sp):
    landed = [False]
    wrote = []

    def save():
        wrote.append(s.dump())
        return landed[0]

    s = sp.Settings(save)
    s.set("a", 1)
    assert s.dirty() and wrote == ['{"a": 1}']
    s.set("b", 2)                       # the next write carries the first
    assert s.dirty() and wrote[-1] == '{"a": 1, "b": 2}'
    assert s.flush() is False and len(wrote) == 3
    landed[0] = True
    assert s.flush() is True and not s.dirty() and len(wrote) == 4
    assert s.flush() is True and len(wrote) == 4
    none = sp.Settings()                # no hook: nowhere to write, still dirty
    none.set("a", 1)
    assert none.dirty() and none.flush() is False and none.get("a") == 1


def test_persist_false_defers_the_write_to_the_next_one(sp):
    wrote = []
    s = _into(wrote, sp.Settings)
    s.set("a", 1, persist=False)
    s.set_text("b", "2", False)
    assert wrote == [] and s.dirty()
    s.set("c", 3)
    assert wrote == ['{"a": 1, "b": 2, "c": 3}'] and not s.dirty()
    assert s.delete("a", persist=False) is True
    assert s.dirty() and len(wrote) == 1
    assert s.flush() is True and wrote[-1] == '{"b": 2, "c": 3}'


def test_a_load_or_an_adopt_is_the_file_so_the_store_is_clean(sp):
    s = sp.Settings(lambda: True)
    s.set("a", 1, False)
    assert s.dirty()
    s.load('{"b": 2}')
    assert not s.dirty() and s.keys() == ["b"]
    s.set("c", 3, False)
    s.adopt({"d": 4})
    assert not s.dirty() and s.keys() == ["d"]
    s.set("e", 5, False)
    with pytest.raises(ValueError):
        s.load("[1]")
    assert s.dirty() and s.keys() == ["d", "e"]       # a refused load changes nothing


# What `json.dumps` writes for these rows, spelled out: the format of system.json
# is these bytes, in every binding, on every VM.
GOLDEN = ('{"theme": "outline", "theme_variant": "dark", "font_scale": 2, '
          '"favorites": ["/carts/a.moy", "/carts/b.moy"], "desk_mru": [], '
          '"crisp_pixels": true, "ota_channel": "stable", '
          '"app_guard": {"strikes": {"files": 1}, "open": "files"}, '
          '"name": "Moy", "volume": 3, "skin": null, "ratio": 0.5}')


def test_the_file_is_the_bytes_json_dumps_writes(sp):
    wrote = []
    s = _into(wrote, sp.Settings)
    s.load(GOLDEN)
    assert s.dump() == GOLDEN                       # read and written back unchanged
    s.set("theme", "outline")                       # the same value: the same file
    assert wrote[-1] == GOLDEN
    s.set("font_scale", 3)                          # in place, in its position
    s.set("brand_new", {"a": [1, None]})            # a new key goes last
    s.delete("desk_mru")
    s.set("favorites", ["/carts/b.moy"])
    assert wrote[-1] == (
        '{"theme": "outline", "theme_variant": "dark", "font_scale": 3, '
        '"favorites": ["/carts/b.moy"], '
        '"crisp_pixels": true, "ota_channel": "stable", '
        '"app_guard": {"strikes": {"files": 1}, "open": "files"}, '
        '"name": "Moy", "volume": 3, "skin": null, "ratio": 0.5, '
        '"brand_new": {"a": [1, null]}}')
    t = sp.Settings()                               # and it reads back as written
    assert t.load(wrote[-1]) == 12 and t.dump() == wrote[-1]


def test_a_refused_load_changes_nothing(sp):
    s = sp.Settings()
    assert s.load('{"a": 1, "b": [2, 3]}') == 2
    for bad in ("", "nope", "[1, 2]", "3", '{"a": 1', '{"": 1}', "{'a': 1}",
                '{"a": 1} x'):
        with pytest.raises(ValueError):
            s.load(bad)
        assert s.dump() == '{"a": 1, "b": [2, 3]}'
    assert s.load("{}") == 0 and s.keys() == [] and s.dump() == "{}"


def test_settings_keys_hold_escapes_and_unicode(sp):
    s = sp.Settings()
    assert s.load('{"caf\\u00e9": 1, "a\\"b": 2, "n\\nl": 3, "\u00fc": 4}') == 4
    assert sorted(s.keys()) == sorted(["caf\u00e9", 'a"b', "n\nl", "\u00fc"])
    assert s.text("caf\u00e9") == "1" and s.get('a"b') == 2
    assert json.loads(s.dump()) == {"caf\u00e9": 1, 'a"b': 2, "n\nl": 3,
                                    "\u00fc": 4}
    s.set("tab\there", [])
    assert json.loads(s.dump())["tab\there"] == []


def test_a_value_nests_at_most_31_containers(sp):
    s = sp.Settings()
    s.set_text("k", "[" * 31 + "]" * 31)
    with pytest.raises(ValueError):
        s.set_text("k2", "[" * 32 + "]" * 32)
    with pytest.raises(ValueError):
        s.set("k3", json.loads("[" * 32 + "]" * 32))
    assert s.keys() == ["k"]
    assert s.load('{"a": ' + "[" * 31 + "]" * 31 + "}") == 1
    with pytest.raises(ValueError):
        s.load('{"a": ' + "[" * 32 + "]" * 32 + "}")
    assert s.keys() == ["a"]


def test_adopt_encodes_a_dict_into_rows(sp):
    s = sp.Settings()
    s.set("old", 1)
    d = {"b": [1, {"x": None}], "a": "caf\u00e9", "n": 2, "f": True}
    s.adopt(d)
    assert sorted(s.keys()) == ["a", "b", "f", "n"]   # a dict has no order on the VM
    assert s.text("b") == '[1, {"x": null}]' and s.get("n") == 2
    assert json.loads(s.dump()) == d
    with pytest.raises(ValueError):
        s.adopt({"ok": 1, "": 2})
    with pytest.raises(TypeError):
        s.adopt({1: 2})
    assert json.loads(s.dump()) == d                  # a refused adopt changes nothing


def test_the_settings_file_on_the_card_is_byte_identical(tmp_path):
    """The format's pin through the shell's store: system/settings, one
    `key = <JSON>` a line sorted by key, reads and writes back as the same
    bytes, and every change through the one setter leaves the file
    settings_text of the same dict would."""
    from ws_helpers import build_ws
    from runtime import moy_carts

    ws = build_ws(tmp_path)
    path = moy_carts.system_store_path(ws.carts_root)
    assert path.endswith("/system/settings")
    old = json.loads(GOLDEN)
    moy_carts.save_system(old, ws.carts_root)
    want = moy_carts.settings_text(old)
    with open(path) as f:
        assert f.read() == want
    assert want.startswith("app_guard = {") and "\ntheme = \"outline\"\n" in want
    ws.prefs.load()
    ws.system.set("theme", "outline")               # a write that changes nothing
    with open(path) as f:
        assert f.read() == want
    for key, value in (("font_scale", 3), ("brand_new", {"a": [1, None]}),
                       ("favorites", ["/carts/b.moy"]), ("theme_variant", "light")):
        ws.system.set(key, value)
        old[key] = value
        with open(path) as f:
            assert f.read() == moy_carts.settings_text(old), key
    ws.system.delete("desk_mru")
    del old["desk_mru"]
    with open(path) as f:
        assert f.read() == moy_carts.settings_text(old)
    assert moy_carts.load_system(ws.carts_root) == old


def test_a_legacy_system_json_reads_as_absent(tmp_path):
    """No store migrations (CLAUDE.md): a console with only the old
    system.json starts on the defaults and writes system/settings beside it,
    leaving the old file as it was."""
    from ws_helpers import build_ws
    from runtime import moy_carts

    ws = build_ws(tmp_path)
    legacy = tmp_path / "system.json"
    legacy.write_text(json.dumps({"theme": "dusk", "font_scale": 3}))
    assert moy_carts.load_system(ws.carts_root) == {}
    ws.prefs.load()
    assert ws.system.get("theme") is None and ws.system.get("font_scale") is None
    ws.system.set("name", "Zed")
    assert moy_carts.load_system(ws.carts_root) == {"name": "Zed"}
    assert json.loads(legacy.read_text()) == {"theme": "dusk", "font_scale": 3}


def _file_rows(sp):
    if not hasattr(sp.Settings, "load_file"):
        pytest.skip("the settings file is C's alone: the oracle has no reader of it")
    return sp.Settings()


SETTINGS_FILE = ('app_guard = {"strikes": {"files": 1}, "open": "files"}\n'
                 'crisp_pixels = true\ndesk_mru = []\n'
                 'favorites = ["/carts/a.moy", "/carts/b.moy"]\nfont_scale = 2\n'
                 'name = "Moy"\nota_channel = "stable"\nratio = 0.5\nskin = null\n'
                 'theme = "outline"\ntheme_variant = "dark"\nvolume = 3\n')


def test_the_settings_file_is_its_rows_sorted_one_a_line(sp):
    """system/settings' bytes, pinned: the file's one writer is the C rows'."""
    s = _file_rows(sp)
    s.load(GOLDEN)
    assert s.file() == SETTINGS_FILE
    t = _file_rows(sp)
    assert t.load_file(SETTINGS_FILE) == 0
    assert t.file() == SETTINGS_FILE and json.loads(t.dump()) == json.loads(GOLDEN)


def test_a_file_view_is_the_file_in_the_c_sides_memory(sp):
    """file_view(): file()'s text as a read-only memoryview, which a save hook
    writes so the file never takes a run of its length from the Python heap;
    the next file_view() of the rows reads the text again."""
    s = _file_rows(sp)
    s.load(GOLDEN)
    v = s.file_view()
    assert isinstance(v, memoryview) and str(v, "utf-8") == SETTINGS_FILE
    s.set("volume", 4, False)
    w = s.file_view()
    assert str(w, "utf-8") == SETTINGS_FILE.replace("volume = 3", "volume = 4")


def test_a_write_takes_no_run_of_the_files_length_from_the_python_heap(sp):
    """A write makes no copy of the file in the Python heap or beside it: the
    hook is handed nothing and writes file_view(), a view over the C side's
    memory. On a board a write is the whole file, and a heap that cannot grow
    (a run holding PSRAM at the split reserve) may hold no free run that long.
    The rows' view is one object, which each file_view() points at the text
    again and the hook's end empties, its text let go: a save late in a boot
    makes no block that lasts. Measured on the
    VM, the one with a heap to count; a host has no gc.mem_alloc."""
    import gc
    if not hasattr(gc, "mem_alloc"):
        return
    seen, long = [], []

    def save():
        seen.append(rows.file_view())
        long.append(len(seen[0]))
    rows = sp.Settings(save)
    for i in range(40):
        rows.set_text("k%02d" % i, '"' + "x" * 1000 + '"', False)
    gc.collect()
    before = gc.mem_alloc()
    assert rows.flush() is True
    grew = gc.mem_alloc() - before
    view = seen[0]
    n = long[0]
    assert len(view) == 0 and n > 40000 and grew < 2000, (n, grew)
    rows.set_text("k00", '"y"', False)
    assert rows.file_view() is view and 0 < len(view) < n   # the one view, read again
    rows.file_end()
    assert len(view) == 0


def test_the_settings_files_reader_passes_over_what_it_cannot_read(sp):
    s = _file_rows(sp)
    text = ('# a comment\n\n  theme = "dusk"  \r\nvolume=3\nnot a row\nname = Zed\n'
            'bad key = 1\n = 2\n#x = 1\nfavorites = ["/a.moy"]\nvolume = 4\n'
            'deep = [1,\n2]\nlast = "no newline"')
    assert s.load_file(text) == 6
    assert s.keys() == ["theme", "volume", "favorites", "last"]
    assert (s.get("theme"), s.get("volume"), s.get("last")) == ("dusk", 4, "no newline")
    assert not s.dirty()
    assert s.file() == ('favorites = ["/a.moy"]\nlast = "no newline"\n'
                        'theme = "dusk"\nvolume = 4\n')


def test_the_settings_file_keeps_only_keys_and_lines_it_can_read_back(sp):
    s = _file_rows(sp)
    s.set("b", [1, 2], False)
    s.set("a.b", 1, False)
    s.set("a", "x", False)
    s.set("has space", 1, False)
    s.set("#hash", 1, False)
    s.set_text("pretty", '[1,\n 2]', False)
    assert s.file() == 'a = "x"\na.b = 1\nb = [1, 2]\npretty = [1,  2]\n'
    t = _file_rows(sp)
    t.load_file(s.file())
    assert t.get("pretty") == [1, 2] and len(t.keys()) == 4


def test_the_settings_file_functions_are_the_c_rows(monkeypatch):
    """moy_carts' parse_settings and settings_text hold no parser of their
    own: with the C reader and writer taken away, neither works."""
    from runtime import moy_carts, moy_spine
    assert moy_carts.parse_settings(SETTINGS_FILE) == json.loads(GOLDEN)
    assert moy_carts.settings_text(json.loads(GOLDEN)) == SETTINGS_FILE
    assert moy_carts.settings_text(GOLDEN) == SETTINGS_FILE

    def gone(*_a):
        raise RuntimeError("the C settings file")
    monkeypatch.setattr(moy_spine.Settings, "load_file", gone)
    monkeypatch.setattr(moy_spine.Settings, "file", gone)
    for call in (lambda: moy_carts.parse_settings(SETTINGS_FILE),
                 lambda: moy_carts.settings_text({"a": 1})):
        with pytest.raises(RuntimeError):
            call()


def test_a_line_the_settings_reader_cannot_read_is_passed_over(tmp_path):
    from runtime import moy_carts
    rows = moy_carts.parse_settings(
        '# a comment\n\ntheme = "dusk"\nvolume=3\nnot a row\nname = Zed\n'
        'bad key = 1\n = 2\nfavorites = ["/a.moy"]\n')
    assert rows == {"theme": "dusk", "volume": 3, "favorites": ["/a.moy"]}
    assert moy_carts.parse_settings(moy_carts.settings_text(rows)) == rows


def test_a_write_through_the_setter_reaches_the_card_with_no_persist_call(tmp_path):
    from ws_helpers import build_ws
    from runtime import moy_carts

    ws = build_ws(tmp_path)
    ws.system.set("crisp_pixels", True)
    assert moy_carts.load_system(ws.carts_root)["crisp_pixels"] is True
    ws.system.set("steady", False, persist=False)
    assert "steady" not in moy_carts.load_system(ws.carts_root)     # deferred...
    ws.system.set("name", "Zed")
    assert moy_carts.load_system(ws.carts_root)["steady"] is False   # ...not lost

