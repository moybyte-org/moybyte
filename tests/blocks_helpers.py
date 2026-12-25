"""Shared blocks-test kit (2026-08-18).

Four block suites (test_blocks / test_blocks_v48 / test_blocks_custom /
test_block_editor) each hand-copied this recording cart namespace and the
headless run loop -- and one copy's `btn()`/`btnp()` had drifted to constant
False where the others were settable. The settable superset behaves
identically until a test sets `_btn`, so it is the one body now.
"""


class _FakeAPI(dict):
    """A cart namespace: the injected v0.4 API verbs as recording stubs, so a
    compiled cart can exec + run _init/_update/_draw headlessly with no
    display. Every draw/input/sound verb the catalog can emit is present;
    input is settable per test via `_btn`/`_btnp`/`_touch`."""

    def __init__(self):
        super().__init__()
        self.calls = []
        # screen dims (carts read W/H like the real namespace)
        self["W"] = 320
        self["H"] = 240
        for name in ("cls", "pix", "line", "rect", "rectb", "circ", "circb",
                     "spr", "print", "sfx", "beep", "music"):
            self[name] = self._rec(name)
        from runtime import chrome
        self["col"] = chrome.color        # faithful name/index -> 0-63 resolution
        self["btn"] = lambda d=None: self._btn.get(d, False)
        self["btnp"] = lambda d=None: self._btnp.get(d, False)
        self["touch"] = lambda: self._touch
        self["rnd"] = lambda n=1.0: 0.0       # deterministic for tests
        self["flr"] = lambda x: int(x // 1)
        self["time"] = lambda: self._now     # milliseconds, which run_cart moves a frame at a time
        self._now = 0.0
        self._btn = {}
        self._btnp = {}
        self._touch = None

    def _rec(self, name):
        def fn(*a, **k):
            self.calls.append((name, a, k))
        return fn


def run_cart(src, frames=1, fake=None):
    """Compile-check, exec the cart source, run _init once and _update/_draw
    for `frames`. Returns the namespace (which IS the fake API). Raises on any
    error (the test asserts it runs clean)."""
    code = compile(src, "<cart>", "exec")     # (a) it parses
    fake = fake or _FakeAPI()
    exec(code, fake)                          # module-level defs + var inits
    if fake.get("_init"):
        fake["_init"]()
    for _ in range(frames):
        fake._now += 1000 / 30
        if fake.get("_update"):
            fake["_update"](1 / 30)
        if fake.get("_draw"):
            fake["_draw"]()
    return fake


def go_to_insert(be, depth=1, which=-1):
    """Aim the cursor where an add lands at a place at `depth` (the last one
    by default): before a block of a body or at its end (`insert_points`)."""
    found = [p for p in be.insert_points() if p[2] == depth]
    assert found, "no place to add at depth %d" % depth
    parent, index, _ = found[which]
    assert be.aim(parent, index), "no row reaches %r" % ((depth, which),)


def pal_items(ui, cat):
    """The palette's items (block ids and make-one rows) for category `cat`,
    which it shows from here on."""
    assert ui.blk_pal is not None, "the palette is not open"
    ui.pal("cat", cat)
    return [it[0] for it in ui.blk_pal["items"]]


def pal_add(ui, cat, item):
    """`item` of the palette's category `cat` added at the cursor's place."""
    ui.pal("add", pal_items(ui, cat).index(item))


def pal_row_at(ui, pane, i):
    """(x, y) inside row `i` of the palette's `pane` ("cats" or "items"), as
    its split lays them out: the head's height, then the rail 84 units wide
    beside the list."""
    lay = ui.block_layout
    pu = ui._page_unit()
    head = int(ui.s.pal_sizes.split()[0]) * pu
    rh = ui.row_h()
    x = lay.cx + (20 * lay.fs if pane == "cats" else 84 * pu + 40 * lay.fs)
    return x, lay.cy + head + i * rh + rh // 2


def slot_spans(ui, b, tx):
    """Each of block `b`'s stops' pill (`BlockEditorUI._stops`) as its row
    draws it with its label at x `tx`: [x0, x1) in pixels."""
    from runtime import ui_font
    was = ui_font.print_face("ui")
    segs = ui._seg_layout(b)[0]
    ui_font.print_font(was)
    out = [None] * len(ui._stops(b))
    for sg in segs:
        if sg[2]:
            out[sg[1]] = (tx + sg[3], tx + sg[3] + sg[4])
    return out


def blocks_run(tmp_path, prog, rows=(), title="Made", scenes=None, flags=None, **kw):
    """Block program `prog` saved as a cart's (blocks.json, the main.py made of
    it, its manifest) whose scene `main` holds `rows`, and opened on a real
    console with `_init` run: (ws, frame), `frame(n, held=(), tap=None)` its
    next frames with those buttons held and that place touched."""
    import json
    import os
    from runtime import host_app
    from ws_helpers import open_cart
    store = host_app.moy_carts
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    scenes = scenes or {"main": list(rows)}
    kw = dict({"fps": 30, "format": "moy-1", "type": "game"}, **kw)
    cart = store.create(title, carts, src="", scenes={k: json.dumps(v) for k, v in scenes.items()},
                        scene_order=list(scenes), **kw)
    if flags is not None:
        with open(os.path.join(cart["path"], "flags.moyflags"), "w") as f:
            f.write("".join("%02x" % flags.get(t, 0) for t in range(512)))
    assert store.save_blocks(cart, prog) == (store.SAVE_OK, "")
    ws = host_app.build_workstation(carts)
    open_cart(ws, title)
    assert ws.cart_error is None, ws.cart_error
    return ws, stepper(ws, kw["fps"])


def stepper(ws, fps=30):
    clock = [0.0]
    if "time" in ws.ns:                 # the frames' own milliseconds, not the wall's
        ws.ns["time"] = lambda: clock[0]

    def frame(n=1, held=(), tap=None):
        for _ in range(n):
            clock[0] += 1000 / fps
            for k in ("left", "right", "up", "down", "a", "b"):
                ws.input.set_held(k, k in held)
            ws.input.begin_frame()
            if tap is not None:
                ws.input.pointer.place(*tap)
            ws.input.game_pointer = None if tap is None else (tap[0], tap[1], True)
            ws.frame(1 / fps)
            assert ws.cart_error is None, ws.cart_error
    return frame
