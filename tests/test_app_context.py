"""`AppContext` -- the narrowed shell interface, and the ratchets that keep it
narrow (ui_refactor_2026-08 Phase 6, docs/app_api_v1.md).

An app used to hold `ws` and reach through it for anything, private members
included. It now holds a context carrying ONLY the roles its `NEEDS` tuple
declares. These tests are the load-bearing half of that: without them `ctx` is
merely an ergonomics object, and Phase 7's `make_system_api` has no interface to
filter.

Five families:

  * DECLARED NEEDS -- exact in both directions. Every role an app's source names
    must be declared (or it is an AttributeError at runtime), and every role it
    declares must be named (an over-declaration is a permission nobody needs,
    and Phase 7 hands those out).
  * the FILTER -- an undeclared role is absent from the object, not merely
    unused.
  * PERF -- zero `property` forwards, and the role hoist actually applied
    (a counter budget with a lower bound first, the test_top_bar.py idiom).
  * the ROLE VERBS THEMSELVES, driven against a real tmp_path store and checked
    on the filesystem (#208 rank 4). Everything above is structural: it pins
    which roles an app holds and says nothing about what a verb DOES, which is
    how a dozen of them reached three boards with only their `def` line ever
    executed.
  * the RATCHET -- no `ws.` left in the migrated modules, and `ctx.shell` (the
    escape hatch) has a pinned, shrink-only consumer list.
"""

import ast
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

from ws_helpers import build_ws as _ws, use_theme
from tools.board_config import runtime_file

from runtime import app_context as _ac
from runtime.layers import AppLayer
from runtime import chrome as _chrome
from runtime import moy_carts as _store
from runtime import system_api as _api
from runtime.app_decls import APPS
from ws_helpers import settle_badges  # noqa: E402


# Every (module, class) on the app side of the seam: the registered apps, from
# the generated declaration -- so a NEW app is covered by these tests the
# moment it is declared, with no list to remember here (Phase 5's point) --
# and Settings, the shell's own app whose context carries its radios and the
# USB drive.
def _app_targets():
    out = [("settings_layer", "SettingsLayer")]
    for d in APPS:
        mod, _, cls = str(d["entry"]).partition(":")
        out.append((mod, cls))
    return out


APP_TARGETS = _app_targets()


def _class_node(mod_name, cls_name):
    tree = ast.parse(runtime_file(mod_name + ".py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            return node
    raise AssertionError("no class %s in runtime/%s.py" % (cls_name, mod_name))


# The modules an app's model classes live in: a class an app builds over its
# own context (Paint's `ArtworkService(ctx)`, `PictureCopies(ctx)`) reaches
# roles on the app's behalf, so its source counts as the app's.
_MODEL_MODULES = ("artwork", "picture_copies")


def _model_node(name):
    for mod in _MODEL_MODULES:
        tree = ast.parse(runtime_file(mod + ".py").read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == name:
                return node
    return None


def _roles_named(cls_node, seen=None):
    """Every AppContext ROLE the class's source reaches, however it is spelled:
    `ctx.files`, `self.ctx.files`, or the hoist `f = ctx.files` -- and the
    roles of every model class it builds over its context (`Model(ctx)`).
    Every form goes through one `<something>.ctx.<role>` or `ctx.<role>`
    attribute node, so one walk catches them all."""
    seen = set() if seen is None else seen
    seen.add(cls_node.name)
    found = set()
    for node in ast.walk(cls_node):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id not in seen
                and any(isinstance(a, ast.Name) and a.id == "ctx" for a in node.args)):
            model = _model_node(node.func.id)
            if model is not None:
                found |= _roles_named(model, seen)
            continue
        if not isinstance(node, ast.Attribute) or node.attr not in _ac.ROLES:
            continue
        base = node.value
        if isinstance(base, ast.Name) and base.id == "ctx":
            found.add(node.attr)
        elif isinstance(base, ast.Attribute) and base.attr == "ctx":
            found.add(node.attr)
    return found


def _used(mod_name, cls_name):
    """The roles the class reaches, with those of `uitree_app.App` for an app
    whose screen is a `uitree` page (the class `app_layer` made, or its
    subclass), and those of the service its declaration builds over its
    context (Paint's `ArtworkService`)."""
    mod = __import__("runtime." + mod_name, None, None, (cls_name,))
    from runtime import uitree_app
    if issubclass(getattr(mod, cls_name), uitree_app.App):
        tree = ast.parse(runtime_file(mod_name + ".py").read_text(encoding="utf-8"))
        own = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name]
        used = _roles_named(own[0]) if own else set()
        used |= _roles_named(_class_node("uitree_app", "App"))
    else:
        used = _roles_named(_class_node(mod_name, cls_name))
    entry = "%s:%s" % (mod_name, cls_name)
    for d in APPS:
        if d["entry"] == entry and d.get("service"):
            used |= _roles_named(_model_node(d["service"].partition(":")[2]))
    return used


def _declared(mod_name, cls_name):
    """A declared app's roles are its declaration's (`needs`, from its
    manifest), the shell's own Settings its class's `NEEDS`."""
    entry = "%s:%s" % (mod_name, cls_name)
    for d in APPS:
        if d["entry"] == entry:
            return tuple(d["needs"])
    mod = __import__("runtime." + mod_name, None, None, (cls_name,))
    return tuple(getattr(getattr(mod, cls_name), "NEEDS", ()))


# -- DECLARED NEEDS, exact in both directions ---------------------------------

@pytest.mark.parametrize("mod,cls", APP_TARGETS)
def test_every_app_declares_its_needs(mod, cls):
    needs = _declared(mod, cls)
    assert needs, cls + " declares no NEEDS -- see runtime/shell/app_context.py"
    assert len(set(needs)) == len(needs), cls + " repeats a NEED"
    for name in needs:
        assert name in _ac.ROLES, cls + " declares unknown role " + name


@pytest.mark.parametrize("mod,cls", APP_TARGETS)
def test_an_app_touches_only_what_it_declares(mod, cls):
    """The forward direction. An undeclared role is an AttributeError the moment
    that line runs -- which may be a code path no test drives -- so this catches
    it statically, on every line of the class."""
    used = _used(mod, cls)
    undeclared = used - set(_declared(mod, cls))
    assert not undeclared, "%s reaches undeclared role(s) %s" % (
        cls, sorted(undeclared))


@pytest.mark.parametrize("mod,cls", APP_TARGETS)
def test_an_app_declares_nothing_it_does_not_use(mod, cls):
    """The reverse direction, and the more valuable half: a NEED nobody uses is
    a capability granted for nothing. Phase 7 keys `make_system_api` on exactly
    these tuples, so a stale entry becomes a real over-privilege."""
    declared = set(_declared(mod, cls))
    unused = declared - _used(mod, cls)
    assert not unused, "%s declares unused role(s) %s" % (cls, sorted(unused))


# -- the context is a FILTER, not a bag ---------------------------------------

def test_the_context_carries_only_the_declared_roles(tmp_path):
    ws = _ws(tmp_path)
    for _mod, cls in APP_TARGETS:
        kind = getattr(__import__("runtime." + _mod, None, None, (cls,)), cls)
        app = next(ws.spine.built(a) for a in list(ws.app_layers) + [ws.settings_layer]
                   if type(ws.spine.built(a)) is kind)
        ctx = app.ctx
        declared = set(_declared(_mod, cls))
        for role in _ac.ROLES:
            if role in declared:
                assert hasattr(ctx, role), cls + " lost declared role " + role
            else:
                assert not hasattr(ctx, role), \
                    "%s can reach undeclared role %s" % (cls, role)


def test_an_app_on_the_verbs_gets_a_host_that_reads_its_pointer(tmp_path):
    """`ctx.ui` reads the held pointer off the app's surface, so an app's
    `handle_pointer` that names no `down` still drags its pages and tables
    (the Music lists once took every drag as a tap)."""
    ws = _ws(tmp_path)
    apps = [ws.spine.built(a) for a in list(ws.app_layers)]
    apps = [a for a in apps if getattr(type(a), "UI", False)]
    assert len(apps) >= 9
    for app in apps:
        host = app.ctx.ui
        assert host.surface is app.ctx.surface, type(app).__name__
        ws.pointer.down = True
        assert host.surface.pointer().down
        ws.pointer.down = False


def test_an_unknown_need_is_refused_at_construction(tmp_path):
    """A typo in a NEEDS tuple must fail loudly at boot, not silently grant
    nothing and AttributeError on some rare code path."""
    ws = _ws(tmp_path)
    with pytest.raises(ValueError):
        ws.app_context("demo", ("surface", "sirface"))


def test_a_context_with_no_needs_has_no_roles(tmp_path):
    ws = _ws(tmp_path)
    ctx = ws.app_context("demo")
    assert ctx.app_id == "demo"
    for role in _ac.ROLES:
        assert not hasattr(ctx, role)


# -- PERF: no property forwards ------------------------------------------------

def test_no_role_uses_a_property_forward():
    """MEASURED, not stylistic (ui_refactor_2026-08 Section 2.4): on this repo's
    unix MicroPython build, scaled by the P4 factor, a plain attribute hop costs
    +0.5us and the same forward written as a `@property` costs +5.1us. Across
    Settings' 137 per-frame accesses that is +69us versus +700us.

    Checked twice over -- the SOURCE (every decorator on every method, so a
    `@property` cannot arrive under an alias or inside a class the loop below
    never reaches) and the built classes' own descriptors."""
    tree = ast.parse(runtime_file("app_context.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            name = getattr(target, "id", None) or getattr(target, "attr", None)
            assert name != "property", \
                "app_context.py: %s is a property forward" % node.name
    for name in dir(_ac):
        obj = getattr(_ac, name)
        if not isinstance(obj, type):
            continue
        for attr, value in vars(obj).items():
            assert not isinstance(value, property), \
                "%s.%s is a property forward" % (name, attr)


# -- PERF: the hoist is applied -------------------------------------------------
#
# The per-frame role budgets, `surface.canvas` at one read per drawn frame
# among them, are `tests/test_roles.py`'s.


def _quiesce_frame(ws):
    """Take everything transient or clock-driven off the frame -- the shell-golden
    recipe (tests/test_app_api.py carries the same list). Without it the toast
    timers, the FPS chip and the OS bar's live clock dirty the shell on their own
    and every redraw-gate assertion reads as a failure of whatever changed last."""
    if ws.pointer is not None:
        ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    ws._egg_until = 0
    ws._confetti_until = 0
    ws.show_achievements = False
    ws.show_fps = False
    ws.perf_hud = False
    ws.perf_capture = False
    ws.sysmenu.open = False
    ws.about = False
    ws.notice_up = None
    ws._notice_until = 0
    ws.bar_layer.clock_text = lambda: "00:00"


def test_the_no_store_sentinel_survives_the_dual_import(tmp_path):
    """`_persist` distinguishes "no storage" from "the write failed" by IDENTITY
    (`err is NO_STORE`), and every module reaches `app_context` through the
    two-namespace ladder this tree writes everywhere (`import app_context`, else
    `from runtime import ...`). If those two paths ever produced two module
    objects, the sentinel would compare unequal and every no-store failure would
    render as Can't save: None instead of Can't save here."""
    from runtime import app_shell
    from runtime import artwork
    from runtime import shell_servers
    assert app_shell.NO_STORE is _ac.NO_STORE
    assert artwork.NO_STORE is _ac.NO_STORE
    assert shell_servers.NO_STORE is _ac.NO_STORE
    ws = _ws(tmp_path)
    ws.carts_store = None
    ws.store.bind()
    _v, err = ws.app_context("demo", ("files",)).files.load("docs", "x")
    assert ws.app("files")._persist((None, err)) is False
    assert ws.app("files").status == "Can't save here"


# -- PERF: the roles are built at BOOT, never per frame ------------------------

# Every role's type (native/moy_app's, Python classes on the host binding).
_ROLE_CLASSES = ("Damage", "Surface", "Theme", "Files", "Carts", "Nav", "Prefs",
                 "Notify", "Wallpaper", "Artwork", "Clipboard", "Install")


def test_role_objects_are_allocated_once_at_boot_and_never_per_frame(tmp_path,
                                                                     monkeypatch):
    """An allocation budget in this repo's idiom (test_top_bar.py): count on the
    construction path only, so the net is free in the healthy case, and put the
    LOWER BOUND FIRST so a deleted counter fails instead of passing.

    What it guards: a context rebuilt per frame -- the obvious way to make
    `ctx` "always fresh" and the one that would put eleven object allocations
    into every frame on a board with ~23KB of internal SRAM free in play."""
    import moy_app
    built = []
    for name in _ROLE_CLASSES:
        cls = getattr(moy_app, name)
        real = cls.__init__

        def counted(self, *a, _r=real, _n=name, **kw):
            built.append(_n)
            return _r(self, *a, **kw)

        monkeypatch.setattr(cls, "__init__", counted)

    ws = _ws(tmp_path)
    boot = len(built)
    # Lower bound first: seven contexts, one per app, each with several roles,
    # are built during boot. A zero here means the counter is not
    # on the construction path any more.
    assert boot >= 7, "no role construction counted at boot (%d)" % boot

    app = ws.app("files")
    assert ws.spine.open_app(app)
    del built[:]
    for _ in range(24):
        ws.mark_dirty()
        ws.frame(1 / 30.0)
    assert built == [], \
        "%d role object(s) allocated in 24 frames: %s" % (len(built),
                                                          sorted(set(built)))


@pytest.mark.parametrize("kind", ("handbook", "files", "storybook"))
def test_an_open_app_still_paints_only_on_damage(tmp_path, kind):
    """The redraw gate, per app. `ctx.damage.all()` replaced ~90 `ws.frame_state.dirty =
    True` assignments, and a role verb called where a bare assignment was not
    would dirty the shell every frame -- invisible except as a flat battery.
    ui_refactor_2026-08 Section 7 names an idle scenario that starts capturing
    frames as its own regression check.

    The app's HANDLERS are driven too, not just `frame()`. That is the whole
    net: `_dirty` is cleared AFTER the draw (console.py's frame tail), so a
    `damage.all()` inside `draw()` is structurally swallowed and only the input
    and pointer paths can dirty a quiet frame -- verified by perturbation, which
    is also how this test was caught being vacuous before the handlers were
    added."""
    ws = _ws(tmp_path)
    app = ws.app(kind)
    assert ws.spine.open_app(app), kind + " has no identity cart"

    def quiet_loop():
        _quiesce_frame(ws)
        app.handle_input(ws.input)        # no key down, no button pressed
        app.handle_pointer(-1, -1, False)  # a sample off the surface, no click
        ws.frame(1 / 30.0)

    for _ in range(3):                    # the entry paint + any settling
        quiet_loop()
    before = ws.frame_state.frames_drawn
    assert before >= 1, "the app never painted -- is frame_state.frames_drawn still wired?"
    for _ in range(12):
        quiet_loop()
    painted = ws.frame_state.frames_drawn - before
    assert painted <= 1, \
        "%s painted %d of 12 quiet frames: something calls damage.all() per frame" \
        % (kind, painted)


# -- storage: (value, err), never a raise --------------------------------------

def test_storage_verbs_report_no_store_instead_of_raising(tmp_path):
    """`ctx.files`/`ctx.carts` return `(value, err)` -- the contract
    `app_shell._persist` hand-rolled in three apps. With no store wired, `err`
    is the NO_STORE singleton, which is what maps to Can't save here rather than
    Can't save: <why>."""
    ws = _ws(tmp_path)
    ctx = ws.app_context("demo", ("files", "carts"))
    ws.carts_store = None
    ws.store.bind()
    assert ctx.files.ready() is False
    for res in (ctx.files.load("docs", "x"),
                ctx.files.save("docs", "x", "y"),
                ctx.files.trash_list(),
                ctx.files.begin(),
                ctx.carts.begin(),
                ctx.carts.images({"path": "/nope"}),
                ctx.carts.save_image({"path": "/nope"}, "x", "y")):
        value, err = res
        assert value is None
        assert err is _ac.NO_STORE


def test_a_failing_store_surfaces_as_err_text_not_an_exception(tmp_path):
    """A medium that refuses the write: the user-files root is a FILE, so the
    kind's folder cannot be made and the publish fails. The failure is the
    pair's text, never NO_STORE and never a raise; a load of nothing there is
    no value and no failure."""
    ws = _ws(tmp_path)
    ctx = ws.app_context("demo", ("files",))
    with open(_store.files_root(ws.carts_root), "w") as f:
        f.write("not a folder")
    value, err = ctx.files.save("docs", "x", "y")
    assert value is None and err and err is not _ac.NO_STORE
    assert "Errno" in str(err)
    assert ctx.files.load("docs", "x") == (None, None)


def test_the_persist_status_contract_still_distinguishes_the_two(tmp_path):
    """`_persist` maps NO_STORE to Can't save here and anything else to
    Can't save: <why>. Those strings are DRAWN, so this pins the seam that used
    to be three hand-rolled try/excepts."""
    ws = _ws(tmp_path)
    app = ws.app("files")
    ws.carts_store = None
    ws.store.bind()
    assert app._persist((None, _ac.NO_STORE)) is False
    assert app.status == "Can't save here"
    assert app._save_failed is True
    assert app._persist((None, "disk on fire")) is False
    assert app.status == "Can't save: disk on fire", "the cause whole"
    assert app._persist((1, None)) is True
    assert app._save_failed is False


def test_the_no_store_sentinel_renders_as_words(tmp_path):
    """`_persist` branches on IDENTITY, so nothing formats this today -- which
    is exactly why it has to stay right. The moment a caller renders the pair
    instead of branching, a kid reads either NO STORAGE or a repr with a memory
    address in it."""
    assert str(_ac.NO_STORE) == "NO STORAGE"
    ws = _ws(tmp_path)
    ws.carts_store = None
    ws.store.bind()
    _v, err = ws.app_context("demo", ("files",)).files.save("docs", "x", "y")
    assert "%s" % (err,) == "NO STORAGE"


# -- prefs are namespaced, and the shipped key did not move -------------------

def test_prefs_namespace_defaults_to_the_app_id(tmp_path):
    ws = _ws(tmp_path)
    ctx = ws.app_context("demo", ("prefs",))
    ctx.prefs.set("scroll", 7)
    assert ws.app_prefs.rows("demo").get("scroll") == 7
    assert ctx.prefs.get("scroll") == 7
    ctx.prefs.clear("scroll")
    assert ws.app_prefs.rows("demo").text("scroll") is None
    assert ctx.prefs.get("scroll", "fallback") == "fallback"


def test_paints_document_pointer_keeps_its_on_disk_key(tmp_path):
    """The namespace is a constructor argument and not a hard-wired app id for
    exactly one reason: Paint's open drawing is row `doc` of the `paint`
    prefs, the row real cards' system/settings kept as `paint_doc` since #108
    became (moy_seed.step_app_prefs). Another name would lose every kid's
    open drawing on the next boot, silently."""
    ws = _ws(tmp_path)
    ws.artwork._set_doc_name("hello")
    assert ws.app_prefs.rows("paint").get("doc") == "hello"
    assert ws.artwork.doc_name() == "hello"


def test_prefs_writes_and_clears_reach_the_apps_own_file(tmp_path):
    """The default `persist=True` path -- the one a real app takes. Both
    halves have to reach the FILE, the app's own (apps/<id>/%prefs): a
    cleared key that only left the store in RAM is back on the next boot.
    system/settings never holds them."""
    ws = _ws(tmp_path)
    prefs = ws.app_context("demo", ("prefs",)).prefs
    settings = _store.system_store_path(ws.carts_root)
    before = os.path.exists(settings) and _system_json(ws)
    prefs.set("doc", "sketch_1")
    prefs.set("more", 1)
    assert _prefs_file(ws, "demo") == {"doc": "sketch_1", "more": 1}
    prefs.clear("doc")
    assert _prefs_file(ws, "demo") == {"more": 1}
    prefs.clear("more")
    assert not os.path.exists(_store.prefs_path("demo", ws.carts_root)), "an empty store keeps no file"
    assert (os.path.exists(settings) and _system_json(ws)) == before


# -- the role verbs, EXECUTED against a real store (#208 rank 4) ---------------
#
# Everything above this line is structural: it pins WHICH roles an app holds.
# A statement-level sweep of the whole suite found TEN verbs on this module
# whose bodies had never executed -- the seven #208 names (`Files.count`,
# `Files.empty_trash`, `Files.decode_text`, `_RawFiles.empty_trash`,
# `Carts.images`, `Theme.set_variant`) plus `Files.history`,
# `_RawFiles.history` and `_NoStore.__str__` -- and two branches nothing
# reached: `Nav.open_app`'s id resolution and `Prefs.clear`'s persist.
#
# So each test below drives the verb and asserts what landed on the FILESYSTEM,
# not what the call returned -- a listing built by the same module that did the
# write agrees with itself whether or not the bytes moved.


def _prefs_file(ws, ns):
    """App `ns`'s prefs file as it is ON DISK."""
    with open(_store.prefs_path(ns, ws.carts_root)) as fh:
        return _store.parse_settings(fh.read())


def _system_json(ws):
    """`system/settings` as it is ON DISK -- `ws.system` is the live dict every
    persist verb also mutates, so reading it back proves nothing about the
    write."""
    with open(_store.system_store_path(ws.carts_root)) as fh:
        return _store.parse_settings(fh.read())


def _trash_dir(ws, kind):
    return "%s/%s/%s" % (_store.files_root(ws.carts_root), _store.TRASH_DIR, kind)


def _kind_ext(kind):
    return _store.FILE_KINDS[kind][0]


def _files(tmp_path):
    ws = _ws(tmp_path)
    return ws, ws.app_context("demo", ("files",)).files


def _new_cart(carts, title):
    """A cart of this test's own making. Borrowing `ws.carts.all[0]` makes an
    assertion about a cart's FOLDER hostage to whichever seed sorts first --
    one with an images/ dir would read as a role verb that
    wrote when it should not have."""
    cart, err = carts.create(title, None, "story")
    assert err is None, err
    return cart


# -- ctx.files -----------------------------------------------------------------

def test_files_count_is_the_kinds_item_count_not_its_listing(tmp_path):
    """`count_files` exists so the Files kinds screen never pays `list_files`'
    per-item stat+sort just for a badge. The role verb therefore has to return
    the NUMBER, and it has to track the same directory the listing walks -- a
    badge that disagrees with the screen behind it is the whole failure mode."""
    ws, files = _files(tmp_path)
    assert files.count("docs") == (0, None)
    for name in ("one", "two", "three"):
        assert files.save("docs", name, _store.encode_text(name))[1] is None
    n, err = files.count("docs")
    assert err is None
    assert n == 3
    assert n == len(files.list("docs")[0])
    assert n == len([f for f in os.listdir(_store.file_kind_dir("docs", ws.carts_root))
                     if not f.endswith(".moybak")])   # moy_fs's crash backups, #154
    assert files.delete("docs", "two")[1] is None
    assert files.count("docs") == (2, None)
    assert files.count("drawings") == (0, None)     # a kind nobody has written
    assert files.count("nope")[0] is None           # and a kind that is not one


def test_empty_trash_destroys_every_trashed_item_on_disk(tmp_path):
    """The trash is the kid's recovery bin and EMPTY is the one verb that
    really destroys, so it must clear every KIND rather than the first one it
    finds -- and the files have to be gone from the filesystem, not merely
    absent from a listing the same module builds."""
    ws, files = _files(tmp_path)
    assert files.save("docs", "note", _store.encode_text("hi"))[1] is None
    assert files.save("music", "tune", "{}")[1] is None
    assert files.delete("docs", "note")[1] is None
    assert files.delete("music", "tune")[1] is None
    listed, err = files.trash_list()
    assert err is None and sorted(listed) == [("docs", "note"), ("music", "tune")]
    dirs = [_trash_dir(ws, k) for k in ("docs", "music")]
    assert [os.listdir(d) for d in dirs] == [["note" + _kind_ext("docs")],
                                             ["tune" + _kind_ext("music")]]
    assert files.empty_trash() == (None, None)
    assert files.trash_list() == ([], None)
    assert not [d for d in dirs if os.path.exists(d)]     # its folders go with it


def test_empty_trash_is_a_WRITE_and_a_read_only_store_keeps_the_trash(tmp_path):
    """`can_manage` is False wherever the carts are baked into the image.
    Routing a destroying verb through `_read` would let such a build wipe a bin
    it has no business touching, and the `(None, NO_STORE)` pair is what tells
    the app to say Can't save here instead of reporting an empty trash."""
    ws, files = _files(tmp_path)
    files.save("docs", "note", _store.encode_text("hi"))
    files.delete("docs", "note")
    ws.can_manage = False
    ws.store.bind()
    assert files.readable() is True and files.ready() is False
    assert files.empty_trash() == (None, _ac.NO_STORE)
    assert os.listdir(_trash_dir(ws, "docs")) == ["note" + _kind_ext("docs")]
    assert files.trash_list()[0] == [("docs", "note")]     # reads still work


def test_stamp_passes_the_blob_through_when_there_is_no_store(tmp_path):
    """The codec verbs promise not to raise, and `stamp` was the one without a
    store guard -- on a build with no store it raised AttributeError from inside
    Paint's copy-on-use path, where every neighbouring call degrades quietly.

    It passes the blob THROUGH rather than returning None, matching what
    `stamp_provenance` already does with a blob it cannot parse: None here would
    be handed to the save that follows (artwork.py:1134), losing the drawing."""
    ws, files = _files(tmp_path)
    blob = _store.encode_moyimg(1, 1, bytearray([0]))
    ws.carts_store = None
    ws.store.bind()
    assert files.sig(blob) is None                  # the siblings' degradation
    assert files.stamp(blob, "drawings", "kite", 7) == blob
    ws.carts_store = _store
    ws.store.bind()
    stamped = files.stamp(blob, "drawings", "kite", files.sig(blob))
    assert stamped != blob and "drawings/kite" in stamped


def test_a_session_is_bookkeeping_and_the_verbs_answer_the_same_in_it(tmp_path):
    """`begin`/`end` bracket a session, and inside one a verb answers exactly
    as it does outside one: there is no raw view, so no verb has two return
    shapes. A session left open ends at the next frame, and at a run's end."""
    ws, files = _files(tmp_path)
    files.save("docs", "note", _store.encode_text("hi"))
    outside = (files.count("docs"), files.list("docs"), files.count("nope"))
    assert files.begin() == (True, None)
    inside = (files.count("docs"), files.list("docs"), files.count("nope"))
    files.end()
    assert ws.app_abi.files_end_all() == 0, "end closed the session"
    assert inside == outside
    assert inside[2][0] is None and inside[2][1]
    files.begin()
    files.begin()
    ws.mark_dirty()
    ws.frame(1 / 30.0)
    assert ws.app_abi.files_end_all() == 0, "a frame left the sessions open"
    files.begin()
    ws.run.player._end_grant()
    assert ws.app_abi.files_end_all() == 0, "a run's end left a session open"


def test_a_leaked_session_leaves_the_panel_flushing(tmp_path):
    """The bus rule (native/moy_app/README.md): on the
    T-Deck the card shares the panel's SPI host, and the gate that drains the
    flush is held only around one store op. This is the host's model of it: a
    gate held while `with_sd` runs a cart-store op (the files rows take the
    kernel's gate, moy_vol_gate_enter, which the T-Deck's suite holds them to
    and the host has none of), and a present that cannot flush while it is
    held. A session of either role leaked across frames must present every
    frame and never be held at a present."""
    ws, files = _files(tmp_path)
    carts = ws.app_context("demo2", ("carts",)).carts
    gate = [0]
    held_at_present = []

    def with_sd(fn):
        gate[0] += 1
        try:
            return fn()
        finally:
            gate[0] -= 1

    ws.with_sd = with_sd
    real_flush = ws.comp.flush

    def flush(*a, **kw):
        held_at_present.append(gate[0])
        return real_flush(*a, **kw)

    ws.comp.flush = flush
    files.begin()                                  # never ended
    carts.begin()                                  # never ended
    files.save("docs", "leak", _store.encode_text("x"))
    assert carts.images({"path": str(tmp_path / "nope.moy")}) == ({}, None)
    before = ws.frame_state.frames_drawn
    for _ in range(4):
        ws.mark_dirty()
        ws.frame(1 / 30.0)
    assert ws.frame_state.frames_drawn - before == 4, "the panel stopped presenting"
    assert held_at_present and set(held_at_present) == {0}, held_at_present
    assert ws.app_abi.files_end_all() == 0 and ws.store.open == 0


def test_decode_text_reads_a_stored_document_and_a_bare_string_is_one(tmp_path):
    """A document is plain Markdown, so the bare string IS the document. The
    codec stays on the role because that is where a USER APP reaches it, and it
    is a SPLIT and nothing else -- a note that happens to be JSON is that text,
    not a wrapper to unpack."""
    ws, files = _files(tmp_path)
    blob = files.encode_text("HELLO\nWORLD")
    assert files.save("docs", "greeting", blob)[1] is None
    stored, err = files.load("docs", "greeting")
    assert err is None and stored == "HELLO\nWORLD"
    assert files.decode_text(stored) == ["HELLO", "WORLD"]
    assert files.decode_text("HELLO\nWORLD") == ["HELLO", "WORLD"]
    wrapped = '{"format": "moytext-v1", "body": "hi"}'
    assert files.decode_text(wrapped) == [wrapped]
    assert files.decode_text(files.encode_text("")) == []
    assert files.decode_text("") == [] and files.decode_text(None) == []
    ws.carts_store = None
    ws.store.bind()
    assert files.decode_text(blob) == []                 # no store, no codec


def test_the_history_role_reads_back_what_history_commit_wrote(tmp_path):
    """#111's op-history sidecar, through the role. `history()` is the raw
    records; `history_ops()` is the window AFTER the last keyframe, which is
    the seed an `op_history.History` takes -- a reader that confuses the two
    re-seeds ops the keyframe already accounts for."""
    ws, files = _files(tmp_path)
    files.save("docs", "note", _store.encode_text("hi"))
    assert files.history("docs", "note") == ([], None)    # no sidecar yet
    assert files.history_commit("docs", "note", [["ins", 1]],
                                keyframe={"lines": ["hi"]}) == (None, None)
    assert files.history_commit("docs", "note", [["ins", 2]]) == (None, None)
    sidecar = "%s/%s/docs/note%s" % (_store.files_root(ws.carts_root),
                                     _store.HISTORY_DIR, _store.HISTORY_EXT)
    assert os.path.exists(sidecar)
    recs, err = files.history("docs", "note")
    assert err is None
    assert [r["t"] for r in recs] == ["kf", "seg", "seg"]
    assert recs[0]["doc"] == {"lines": ["hi"]}
    assert files.history_ops("docs", "note") == ([["ins", 1], ["ins", 2]], None)
    files.history_commit("docs", "note", [["ins", 3]], keyframe={"lines": ["ho"]})
    assert files.history("docs", "note")[0][-3:][0]["t"] == "kf"
    assert files.history_ops("docs", "note") == ([["ins", 3]], None)


# -- ctx.carts -----------------------------------------------------------------

def test_carts_images_reads_the_assets_by_name_from_a_cart_or_a_path(tmp_path):
    """`moy_carts.load_images` takes the cart's PATH, so the raw verb accepts a
    path string as well as a cart dict. Both spellings are live -- and the
    dict branch is the one that would silently return `{}` for every cart if
    the unwrap were dropped, because a dict is not a path and a missing
    `images/` dir is not an error."""
    ws = _ws(tmp_path)
    carts = ws.app_context("demo", ("carts",)).carts
    cart = _new_cart(carts, "Art Test")
    assert carts.images(cart) == ({}, None)               # no images/ dir yet
    blob = carts.encode_image(1, 1, [0])
    assert carts.save_image(cart, "star", blob)[1] is None
    assert carts.save_image(cart, "moon", blob)[1] is None
    by_cart, err = carts.images(cart)
    assert err is None
    assert sorted(by_cart) == ["moon", "star"] and by_cart["star"] == blob
    assert carts.images(cart["path"]) == (by_cart, None)
    assert sorted(f for f in os.listdir(cart["path"] + "/" + _store.IMAGES_DIR)
                  if not f.endswith(".moybak")) == \
        ["moon" + _store.IMAGE_EXT, "star" + _store.IMAGE_EXT]


# -- ctx.theme -----------------------------------------------------------------

def test_set_variant_flips_the_live_tokens_and_persists_them(tmp_path):
    """The DARK/LIGHT half of the theme (docs/history/visual_identity_v1.md §4.3). Three things
    have to happen together: `light()` -- the gate every surface's light branch
    reads -- follows; the app's colour dict is a new one, rebuilt at the
    table's new generation; and the choice reaches system/settings or it is gone
    at the next boot."""
    ws = _ws(tmp_path)
    theme = ws.app_context("demo", ("theme",)).theme
    assert theme.variant() == "light" and theme.light() is True    # Moy's Day
    before = theme.colors()
    family = theme.name()
    theme.set_variant("dark")
    assert theme.variant() == "dark" and theme.light() is False
    assert theme.name() == family                    # the FAMILY does not move
    assert theme.colors() is not before
    assert ws.system.get("theme_variant") == "dark"
    assert _system_json(ws)["theme_variant"] == "dark"


def test_the_shells_unpersisted_variant_leaves_the_stored_choice_alone(tmp_path):
    """`persist` is not in the app ABI: an app's set_variant always persists,
    and only the shell's own calls (boot restore, cycling) take the look's
    `persist=False` path."""
    ws = _ws(tmp_path)
    theme = ws.app_context("demo", ("theme",)).theme
    theme.set_variant("light")
    ws.look.set_theme_variant("dark", persist=False)
    assert theme.variant() == "dark" and theme.light() is False
    assert _system_json(ws)["theme_variant"] == "light"


def test_an_unknown_variant_falls_back_instead_of_sticking(tmp_path):
    """It must land on the DEFAULT, not keep the current one: the tokens are
    looked up by this string on every theme swap, and an unknown value stored
    in system/settings would be re-applied at every boot."""
    ws = _ws(tmp_path)
    theme = ws.app_context("demo", ("theme",)).theme
    theme.set_variant("light")
    theme.set_variant("purple")
    assert theme.variant() == _chrome.DEFAULT_VARIANT
    assert _system_json(ws)["theme_variant"] == _chrome.DEFAULT_VARIANT


# -- ctx.nav -------------------------------------------------------------------

def test_notify_reads_the_badges_live_across_a_store_load(tmp_path):
    """The badge rows answer the achievements process as it is NOW: a store
    load restarts it, and a role that had captured the old one would list
    badges nobody can see."""
    ws = _ws(tmp_path)
    notify = ws.app_context("probe_badges", ("notify",)).notify
    assert notify.groups() is ws.ach.groups()
    assert notify.award("konami") is True
    settle_badges(ws)                                  # the achievements process takes it
    assert notify.award("konami") is False             # a repeat is no find
    shell = {b[0]: b for b in notify.groups()[0][2]}
    assert shell["konami"][6] == ws.notices.today_ymd() and shell["decorator"][6] is None
    assert notify.today() == ws.notices.today_ymd()
    ws.notices.load_achievements()
    assert notify.groups() is ws.ach.groups()


def test_nav_opens_a_registered_app_by_id_and_refuses_an_unknown_one(tmp_path):
    """`open_app` resolves by REGISTERED id so an app never holds a reference
    to another app's class. That branch is also what `system_api` publishes to
    a `"launch"`-granted cart, whose argument is a string out of a manifest
    nobody validated -- so the miss has to be False, not a traceback."""
    ws = _ws(tmp_path)
    nav = ws.app_context("demo", ("nav",)).nav
    assert ws.screen == "launcher"
    assert nav.open_app("no_such_app") is False
    assert ws.screen == "launcher"
    assert nav.open_app("handbook") is True
    ws.input.begin_frame()
    ws.frame(1 / 30)                  # the open runs at the frame's start
    assert ws.screen == "handbook"


# -- the CART-facing narrowing of ctx.files (system_api.ScopedFiles) -----------
#
# tests/test_user_apps.py pins the manifest -> grant FILTER (an ungranted name
# is absent, a scoped grant cannot name another kind). What no test executed is
# the granted verbs themselves: `ready`/`load`/`save`/`delete`/`rename`/
# `duplicate`/`load_text` had never run.

def test_the_scoped_handle_acts_on_its_granted_kind_only(tmp_path):
    """The kind is bound at construction and is never an argument, so every
    published verb spells ONE kind -- the granted one. Driven here against a
    real store so the claim is about where bytes landed."""
    ws, files = _files(tmp_path)
    scoped = _api.ScopedFiles(files, "docs")
    assert scoped.ready() is True
    assert scoped.save_text("note", "HELLO\nWORLD") == ("note", None)
    assert scoped.load_text("note") == ("HELLO\nWORLD", None)
    assert scoped.load("note") == (_store.encode_text("HELLO\nWORLD"), None)
    assert scoped.save("plain", "{}") == ("plain", None)
    assert scoped.duplicate("note") == ("note_2", None)
    assert scoped.rename("note_2", "copy") == ("copy", None)
    assert sorted(scoped.list()[0]) == ["copy", "note", "plain"]
    assert scoped.delete("copy") == ("copy", None)
    assert sorted(scoped.list()[0]) == ["note", "plain"]
    ext = _kind_ext("docs")
    assert sorted(f for f in os.listdir(_store.file_kind_dir("docs", ws.carts_root))
                  if not f.endswith(".moybak")) == \
        ["note" + ext, "plain" + ext]
    for kind in ("drawings", "sprites", "music"):
        assert files.count(kind) == (0, None), kind


def test_the_scoped_handle_degrades_to_NO_STORE_rather_than_raising(tmp_path):
    """A cart written by a kid must not be able to crash on a missing card, and
    a try/except around every save is not a thing to teach.

    `save_text`'s own `blob is None -> NO_STORE` guard is an EQUIVALENT MUTANT
    under this (deleting it still yields `(None, NO_STORE)`): `encode_text`
    returns None only when there is no store, and `save` is gated on the same
    readiness, so the guard short-circuits a path that already answers the same
    way. It is kept as a short-circuit, not as behaviour, and no test can tell
    the difference."""
    ws, files = _files(tmp_path)
    scoped = _api.ScopedFiles(files, "docs")
    ws.carts_store = None
    ws.store.bind()
    assert scoped.ready() is False
    assert scoped.save_text("note", "hi") == (None, _ac.NO_STORE)
    assert scoped.load_text("note") == ("", _ac.NO_STORE)
    for res in (scoped.list(), scoped.load("note"), scoped.save("note", "x"),
                scoped.delete("note"), scoped.rename("note", "x"),
                scoped.duplicate("note"), scoped.new_name()):
        assert res == (None, _ac.NO_STORE)


# -- the cart globals `make_system_api` publishes ------------------------------
#
# The same sweep found every one of these closures with a `def` line and no
# body: the ungated `theme()`/`screen()`/`bar_h()`, and the `"appearance"` and
# `"launch"` grants. test_user_apps.py pins which NAMES appear for which
# manifest; nothing called them.

def test_the_ungated_verbs_answer_for_every_app_cart(tmp_path):
    """`theme()`/`screen()`/`content_rect()`/`bar_h()` are published with
    no permission at all, because they are not capabilities -- they are how an
    app draws. `content_rect` and `bar_h` exist so a cart stops hardcoding 18
    (a documented defect in several seed carts), so they have to answer where
    the host passes no strip rather than raise."""
    ws = _ws(tmp_path)
    canvas = ws.sys_canvas
    keep = ws.run.player._keep_grant            # the run places itself in its grant's row
    ns = _api.make_system_api(ws.app_context, {"title": "Plain"}, canvas=canvas, keep=keep)
    assert "ui" not in ns              # a tree cart's ui is its Player's (player_tree)
    assert ns["screen"]() is canvas
    # The run's own surface row: the host strip's rows, what the shell draws.
    assert ns["bar_h"]() == ws.app_bar_h() > 0
    assert ns["content_rect"]() == ws.app_content_rect()
    assert ns["content_rect"]()[1] == ns["bar_h"]()
    # On a palette theme the app's tokens are the shell's; an RGB theme's
    # are their nearest MOY64 inside the cart boundary
    use_theme(ws, "night", "dark")
    first = ns["theme"]()
    assert first == ws.theme_colors
    ws.look.set_theme("blocks")
    assert ns["theme"]() != first                # live tokens, never a snapshot
    assert ns["theme"]() is ns["theme"]()        # one dict per generation
    bare = _api.make_system_api(ws.app_context, {"title": "Plain"}, keep=keep)
    assert bare["screen"]() is None and bare["bar_h"]() == ws.app_bar_h()


def test_the_appearance_grant_publishes_a_working_theme_picker(tmp_path):
    """READING the theme is ungated; CHANGING it is the `"appearance"` grant.
    The two published functions are bound verbs and not the role, so a granted
    cart can restyle the console and reach nothing else through them."""
    ws = _ws(tmp_path)
    ns = _api.make_system_api(ws.app_context,
                              {"title": "Skinner", "permissions": ["appearance"]})
    assert sorted(ns) == ["bar_h", "content_rect", "screen", "set_theme", "theme",
                          "themes"]
    # NAMES, one per installed theme -- the round trip the docstring promises,
    # since `set_theme` takes a name and falls back to DEFAULT_THEME silently on
    # anything else. Feeding the picker's own output back is the case that used
    # to always land on "night".
    assert ns["themes"]() == [n for n in _chrome.THEME_NAMES]
    for name in ns["themes"]():
        ns["set_theme"](name)
        assert ws.look.theme_name == name
    ns["set_theme"]("blocks")
    assert ws.look.theme_name == "blocks"
    assert ns["theme"]() is ns["theme"]()
    assert _system_json(ws)["theme"] == "blocks"


def test_the_launch_grant_opens_apps_by_id_and_nothing_else(tmp_path):
    ws = _ws(tmp_path)
    ns = _api.make_system_api(ws.app_context,
                              {"title": "Jumper", "permissions": ["launch"]})
    assert "open_app" in ns
    assert "set_theme" not in ns and "files" not in ns and "prefs" not in ns
    assert ns["open_app"]("no_such_app") is False
    assert ws.screen == "launcher"
    # A grant no run holds is no app on screen: the front's gate
    # (runtime/system/front.py) asks by a notification, whose act opens it.
    from runtime.notifications import NOTES
    assert ns["open_app"]("handbook") is True
    assert ws.screen == "launcher"
    assert NOTES.act(NOTES.list[0].id)
    assert ws.screen == "handbook"


def test_an_untitled_cart_still_gets_a_stable_prefs_namespace():
    """`moy_app.id_for` keys an app's grant, prefs namespace and crash-guard
    strikes. An empty id would put a bare `_scroll` into the shell's own
    settings dict, beside `theme` and `font_scale`."""
    import moy_app
    assert moy_app.id_for(None, None) == "app"
    assert moy_app.id_for("", "") == "app"
    assert moy_app.id_for(None, "My Notes!") == "my_notes"


# -- the LEAVING hook is a host guarantee -------------------------------------

def test_the_host_calls_close_on_every_registered_app(tmp_path):
    """`go_home()` used to name four apps and four different persist verbs. An
    app that persists on an idle debounce and was not on that list lost the
    kid's work, silently -- the bar-contract bug class one level down. So this
    is BEHAVIOURAL, over a stub app the shell has never heard of."""
    ws = _ws(tmp_path)

    class Demo(AppLayer):
        id = "leaver"
        domain = "system"
        TITLE = "LEAVER"
        closed = 0

        def is_app(self, cart):
            return False

        def open(self):
            pass

        def relayout(self, w, h, fs):
            pass

        def draw(self, dt):
            pass

        def handle_input(self, i):
            return True

        def handle_pointer(self, px, py, click):
            return True

        def close(self):
            Demo.closed += 1

    demo = Demo(ws)
    ws.spine.register_app(demo)
    ws.spine.open_app(demo, cart=ws.carts.all[0])
    assert ws.screen == "leaver"
    ws.home.go_home()
    assert ws.screen == "launcher"
    assert Demo.closed == 1, "the host did not call close() on the way home"


@pytest.mark.parametrize("kind", ("storybook", "artwork"))
def test_every_persisting_app_implements_the_leaving_hook(kind, tmp_path):
    ws = _ws(tmp_path)
    app = ws.app(kind)
    assert callable(getattr(app, "close", None)), \
        kind + " persists on a debounce but has no close() -- see go_home()"


# -- the RATCHET ---------------------------------------------------------------

# Scoped deliberately. The source plan's stop-condition grep was
# `runtime/*_app.py runtime/apps/artwork.py`, whose glob also catches editor_app.py
# and host_app.py -- neither is a system app and neither is in Phase 6's scope,
# so that condition is unsatisfiable as written.
MIGRATED = ("appearance_app", "storybook_app", "files_app",
            "artwork", "picture_copies", "app_shell", "getcarts_app",
            "file_widgets", "web_console_ui", "achievements_ui", "about_ui",
            "handbook_app")

# Kernel chrome: screens the console draws as itself, never apps, so they keep
# the console and get no AppContext. The update screen drives the updater, and
# firmware update is not a role at all (docs/app_api_v1.md); the About card
# lives in shell_cards beside the system menu that owns it.
KERNEL_CHROME = ("update_ui", "console_notices", "shell_cards")


@pytest.mark.parametrize("mod", MIGRATED)
def test_no_migrated_module_reaches_the_workstation(mod):
    """The old road is closed: an app talks to the shell through its context.

    Both spellings are checked. `ws.<name>` is the obvious one; `self.ws` is the
    one that matters, because `getattr(self.ws, "clipboard", None)` is invisible
    to a `ws.` grep -- which is how the source plan concluded the clipboard had
    zero consumers while five shipped."""
    import io
    import tokenize
    src = runtime_file(mod + ".py").read_text(encoding="utf-8")
    # Read as tokens, not text: "shows." in a docstring is no reach, and a
    # name `ws` is one wherever a dot stands beside it, `ws.x` or `self.ws`.
    toks = [t for t in tokenize.generate_tokens(io.StringIO(src).readline)
            if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT)]
    for i, t in enumerate(toks):
        if t.type != tokenize.NAME or t.string != "ws":
            continue
        after = toks[i + 1].string if i + 1 < len(toks) else ""
        before = toks[i - 1].string if i else ""
        assert before != "." and after != ".", \
            "%s:%d still reaches through ws" % (mod, t.start[0])


def test_kernel_chrome_is_not_an_app():
    """The update screen and the About card are the console's chrome: no role
    hands out the updater, so neither can move onto an AppContext, and neither
    is held to the ratchet above."""
    assert not set(KERNEL_CHROME) & set(MIGRATED)
    for mod in KERNEL_CHROME:
        assert runtime_file(mod + ".py").is_file(), mod
    for role in ("update", "firmware", "updater", "reboot"):
        assert role not in _ac.ROLES, role


def test_no_role_hands_out_the_console():
    """The roles are the whole line between an app and the console: none of
    them is the Workstation (the escape hatch `ctx.shell` was, until the file
    grid took the files role), so an app reaches the shell only through a
    role. The modules' own reach is the test above's."""
    assert "shell" not in _ac.ROLES
    for mod, cls in APP_TARGETS:
        assert "shell" not in _declared(mod, cls), cls
        src = runtime_file(mod + ".py").read_text(encoding="utf-8")
        assert "ctx.shell" not in src, mod
