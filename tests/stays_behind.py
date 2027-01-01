"""What a console holds, to compare with what it held before a run
(test_stays_behind.py): no field of anything is named here but in the lists,
so one added tomorrow is compared as today's are.

A `Snapshot` walks the front run's Player, the run, the console and every
module's own tables, and keeps what stands at each path. Three questions are
asked of a run that has ended:

  fields   where the Player and the run differ from a console's that never
           ran one, and where the console differs from before the run
           (`differ`, `state`);
  held     by which path the console still reaches a thing the run made or
           was given (`of_run`, `held`), a drawing memo's included;
  kept     which of the run's things live on where no path of the console's
           leads (`Kept`): in a closure or a table of C.

`LASTS` and `HOLDS` name what is allowed, each row with why it lasts and what
ends it; `WORKSPACE` and `FOUND` what should not stay and does."""

import array
import collections
import ctypes
import functools
import gc
import os
import re
import sys
import types
import weakref

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
OURS = (os.path.join(ROOT, "runtime") + os.sep, os.path.join(ROOT, "device") + os.sep)
LONG = 200
SCALARS = (int, float, complex, bool, type(None))
RUN = ("player", "run")

# What a run may leave: the paths (`*`: anything), why it lasts, what ends it.
# START's are written anew by the next run: every case opens a cart after its
# run and finds it as it runs on a console that has run none but it, those
# rows included.
START = "the next start"
NEXT_DRAW = "its surface's next draw"
LASTS = (
    # -- the Player and its run
    ("player._start_diag player._t_exec player._t_reclaim player.cpu player._run_seq "
     "player.verdict",
     "what the last run cost and where it ran, which the meters read after it",
     "the next run's own"),
    ("player._files._s", "an address of C's", "the Player"),
    ("player._cart_start_ms run.cart_start_ms player._pmem_sync player._tick_dt",
     "its clocks' starts", START),
    ("player.crash_line player.crash_seq player.crash_file",
     "where it stopped, which See why and the Editor show after it", START),
    ("player.granted player.script player._tool player._boundary player._responsive "
     "player._run_handle",
     "the kind of run it was; its grant and its handle are ended", START),
    ("player._app_drawn player._app_since",
     "the crash guard's, read only while a run is armed", "the next arming"),
    ("player._placed run.kept_rect",
     "where its picture stood on the glass", "a run's next frame"),
    ("run.api run.slots run.canvas_tag player.owner player.win_state player.min_held "
     "player.ns['background'](_new_layer)(owner) player_py._CODE_RUNS run.audio.owner",
     "the Run's own: its verbs, pointed away from the ended world, its touches, its names",
     "the Run"),
    ("run.canvas.clears run.canvas._clear* run.canvas.ahead run.canvas._batch_* "
     "run.canvas._pal_state_next run.canvas._owners run.canvas._comp run.canvas._comp_shift "
     "run.canvas._crow run.canvas._ui run.canvas._snap_probed run.canvas._bg_* "
     "run.canvas._fold_bz run.canvas._inks run.canvas.bezel",
     "the game canvas's counts and what the console draws around it, and its buffer, another "
     "Run's after a game ran beside this one",
     "the console"),
    # -- the record of what a person did
    ("ws.ach ws.carts._plays ws.carts._plays_buf ws.prefs open_guard._opened",
     "the badges, the play log, the settings and the last cart's name",
     "nothing: they are the person's"),
    ("ws.last_input_src ws.osk.keys_seen ws.tpad.keys_seen",
     "which keys and pads were used", "the next press"),
    # -- made at the first need and kept, one a console
    ("ws.procs.spare ws.wallpaper._home",
     "the spare Run, empty, and the desk's own canvas", "the next cart beside another"),
    ("player_tree._UI crash_guard._build_crc moycore_glue._SPARE moy_play._CONTACTS "
     "device_canvas._ROOM_PLANS face_ctypes._BOUND ws._history ws._editor_app moy_play._FREE "
     "ws.kept_hosts ws._block_ui ws.built_editor_desk ui_draw._KEYS_HOST",
     "a tool of the console's made at the first run that needs it", "the console"),
    ("moy_mem._LIVE moy_mem._CACHES moy_glass._HELD",
     "the memory ledger's table: covers and kept faces", "the ledger, by its bound"),
    ("moybyte.WAKES",
     "the badge service's wakes and its reader (a run's own, `wakes_of` asks for)",
     "that service"),
    ("scheduler.SCHED.procs",
     "how a service ended, which its menu shows", "its next start"),
    ("moycore_glue.MoycoreRun",
     "two tuples of constants", "the console"),
    ("ws.script_console",
     "a script's text, read after it", "the next script"),
    # -- what a surface drew last
    ("*_ui.s editor_head.s files_app.s text_console.s",
     "what a page last showed", "its next opening"),
    ("bar_engine ws.bar_layer bar_layer ws.layout wm_strip ws.launcher_layer ws.launcher "
     "home_band home_hints ws.screens._order ws.procs._scr ws.procs._screens ws.notices._* "
     "ws.notices.badges ws.tpad._hint_of ws.glass.covered ws.covers._seen ws._rs_cv ws._rs_fn "
     "ui_draw._RING ui_draw._WHOLE uitree._DECLARING ws.app_abi._canvases ws.app_abi._colors "
     "ws.wallpaper._rk ws._tasks_layer ws.script_console._seen",
     "what a surface drew, to draw only what moved", NEXT_DRAW),
    ("ws.wm._cache_* ws.wm._vs_* ws.wm._sig_stable ws.wm._backdrop_valid ws.wm._restored "
     "ws.wm._desk_* ws.wm._chip_* ws.wm._app_wc ws.wm._bands_vp ws.wm._bg_* ws.wm._fb_* "
     "ws.wm.play_intent",
     "the window manager's signatures and memos", NEXT_DRAW),
    ("ws.notice_up ws.notices.notice_rect",
     "a notice up as the run ended", "its time, seconds"),
    ("ws.pause._own ws.pause._more ws.pause._card_tile ws.pause.rows ws.pause.icons",
     "the rows the pause card showed", "its next opening"),
    ("ws.input_policy._bksp_own ws.input_policy._typing_told",
     "the keyboard mode last said", "the next frame's"),
)

# Where the console may still reach a thing of an ended run: no row above
# covers one.
HOLDS = (
    ("ws.procs.spare.player.verdict ws.procs.spare.player._start_diag "
     "ws.procs.spare.player.granted",
     "the spare Run's Player, its last run's costs and kind", "the next cart beside another"),
    ("ws._rs_cv ws.app_abi._canvases",
     "a desk app's canvas, a few hundred bytes, its pixels given back", "the next run's canvas"),
    ("ui_draw._KEYS_HOST home_band._T",
     "the host the keys last went to and the runs' one drawing context",
     "the next page that takes the keys; the console"),
    ("player_tree._UI moycore_glue._SPARE",
     "the toolkit's names, and a Lua run's two arrays, lent again", "the console"),
    ("ws.carts.all ws.procs._scr",
     "the shelf's row of the cart, read again as it opened", "the next rescan"),
    ("ws.wm._vs_key",
     "the view's two numbers in a memo", NEXT_DRAW),
)

# FOUND and not mended (#456): (the paths, what stays and where it is left,
# what would end it). A mend takes its row out. `WORKSPACE` is allowed only
# where the run's workspace stands open: after a run closed on the desk or by
# a handheld's task manager.
WORKSPACE = (
    ("run.project run.fat_cart run.audio audio_session._LIVE ws.input_policy._sound",
     "the closed run's sheet, map, texts and sound session (`console_spine.exit_to_caller`, "
     "`Workstation.tasks_close`)",
     "the part of `go_home` that ends them, one function called there too, but while the Editor has "
     "the project open"),
)
FOUND = (
    ("ws.procs.spare",
     "a game put aside and closed there, its Project and its cart's texts whole in the spare Run "
     "(`Procs._retire`)", "a fresh Project and the cart slim again as it retires"),
    ("ws.pause._of", "the closed pause card's last Player (`PauseMenu._release`)", "None as it closes"),
    ("player.face._owe player.face._kept player.face.change_f",
     "what the app's face owed its last frame (`AppFace.reset`)", "written there, as `_drew` is"),
)


@functools.lru_cache(None)
def _our_file(f):
    return os.path.realpath(f).startswith(OURS)


def _ours(module):
    f = getattr(module, "__file__", None)
    return bool(f) and _our_file(f)


def modules():
    """Every module of the console's loaded, once each, by its bare name,
    `player_py` for the one whose name is the front run's Player's here."""
    out, seen = {}, set()
    for name, m in sorted(sys.modules.items(), key=lambda kv: (kv[0].startswith("runtime."), kv[0])):
        if isinstance(m, types.ModuleType) and _ours(m) and id(m) not in seen:
            seen.add(id(m))
            name = name.split(".")[-1]
            out[name + "_py" if name in RUN else name] = m
    return out


# -- the walk ----------------------------------------------------------------

HANDLE = 4096                   # an int key past this names a block or a generation, never a slot
_PLAIN = SCALARS + (str, bytes, type)
_TUPLES = {}                    # {id: the tuple} of those one walk found to hold plain values alone


def _plain(o):
    if isinstance(o, _PLAIN):
        return True
    if type(o) is tuple:
        if _TUPLES.get(id(o)) is o:
            return True
        if all(_plain(x) for x in o):
            _TUPLES[id(o)] = o
            return True
    return False


def _key(k, i):
    if isinstance(k, int) and not isinstance(k, bool) and k > HANDLE:
        return "#%d" % i
    if isinstance(k, SCALARS + (str, bytes)) or type(k) is tuple and _plain(k):
        return repr(k)
    return "<%s %d>" % (type(k).__name__, i)


def _fn(f):
    code = getattr(f, "__code__", None)
    where = os.path.basename(code.co_filename) if code is not None else getattr(f, "__module__", "")
    return "%s:%s" % (where, getattr(f, "__qualname__", getattr(f, "__name__", "?")))


@functools.lru_cache(None)
def _shape(cls):
    """(the slots, {field: its default}) of a class: the defaults are the
    plain values its classes of ours give a field nobody has set."""
    slots, plain = [], {}
    for c in cls.__mro__:
        own = c.__dict__.get("__slots__", ())
        slots += [n for n in ((own,) if isinstance(own, str) else own) if n not in ("__weakref__", "__dict__")]
        if c is not object and _ours(sys.modules.get(c.__module__)):
            for n, v in c.__dict__.items():
                if not n.startswith("__") and isinstance(v, SCALARS + (str,)):
                    plain.setdefault(n, v)
    return slots, plain


def _fields(o):
    """(name, value) of the attributes `o` holds, asked past any
    `__getattr__` or property of its class; one it has not set stands at its
    class's default."""
    get = object.__getattribute__
    slots, plain = _shape(type(o))
    out = dict(plain)
    try:
        out.update(get(o, "__dict__"))
    except (AttributeError, TypeError):
        pass
    for name in slots:
        try:
            out[name] = get(o, name)
        except AttributeError:
            pass
    return out.items()


class Snapshot:
    """`roots` ([(name, object)]) and all they reach, each object under the
    first path that finds it: `at` {path: what stands there}, `ids` {id:
    path}, `keep` the objects, held so that no id is given to another.
    `stop`: the ids of objects not entered."""

    def __init__(self, roots, stop=()):
        self.at, self.ids, self.keep = {}, {}, []
        self.stop = stop
        self.q = collections.deque(roots)
        while self.q:
            self._look(*self.q.popleft())
        del self.q
        _TUPLES.clear()

    def let_go(self):
        """The objects no longer held: what stood where stays."""
        self.ids, self.keep = {}, []
        return self

    def _look(self, path, o):
        at, t, put = self.at, type(o), self.q.append
        if isinstance(o, SCALARS):
            at[path] = o
        elif isinstance(o, (str, bytes)):
            at[path] = o if len(o) <= LONG else (t.__name__, len(o), hash(o))
        elif isinstance(o, type):
            at[path] = "class " + o.__name__
        elif isinstance(o, types.ModuleType):
            at[path] = "module " + o.__name__.split(".")[-1]
        elif isinstance(o, ctypes.CDLL) or t.__name__ == "_FuncPtr":
            at[path] = "C"
        elif id(o) in self.stop or id(o) in self.ids:
            at[path] = "-> " + t.__name__
        else:
            if o != () or t is not tuple:
                self.ids[id(o)] = path
                self.keep.append(o)
            self._enter(path, o, at, t, put)

    def _enter(self, path, o, at, t, put):
        if t is tuple and _plain(o):
            at[path] = o
        elif isinstance(o, dict):
            if o and all(isinstance(k, int) and not isinstance(k, bool) and k > HANDLE for k in o):
                at[path] = ("handles", len(o))
            else:
                at[path] = "dict"
            if len(o) > 32 and _plain(tuple(o.items())):
                at[path] = ("dict", len(o), hash(tuple(o.items())))
                return
            for i, (k, v) in enumerate(list(o.items())):
                put(("%s[%s]" % (path, _key(k, i)), v))
        elif isinstance(o, (list, tuple, collections.deque)):
            at[path] = (t.__name__, len(o))
            if t is list and len(o) > 32 and _plain(tuple(o)):
                at[path] = ("list", len(o), hash(tuple(o)))
                return
            for i, v in enumerate(o):
                put(("%s[%d]" % (path, i), v))
        elif isinstance(o, (set, frozenset)):
            at[path] = ("set", len(o))
            for i, v in enumerate(sorted(o, key=repr)):
                put(("%s{%d}" % (path, i), v))
        elif isinstance(o, types.MethodType):
            at[path] = "method " + _fn(o.__func__)
            put((path + ".__self__", o.__self__))
        elif isinstance(o, types.FunctionType):
            at[path] = "function " + _fn(o)
            for name, cell in zip(o.__code__.co_freevars, o.__closure__ or ()):
                try:
                    put(("%s(%s)" % (path, name), cell.cell_contents))
                except ValueError:
                    pass
        elif isinstance(o, (bytearray, memoryview, ctypes.Array, array.array)):
            try:
                at[path] = ("buffer", o.nbytes if t is memoryview else len(o))
            except ValueError:
                at[path] = ("buffer", "released")
        else:
            at[path] = t.__name__
            for name, v in _fields(o):
                put(("%s.%s" % (path, name), v))


def kernel():
    """What the kernel's own tables hold for a process, as text."""
    import moy_lease
    import moy_log
    return {"kernel.leases": str(list(moy_lease.leases())), "kernel.current": "pid %d" % moy_log.current()}


def wakes_of(pid):
    """What process `pid` still has that would wake it, as rows."""
    import moy_evq
    from moybyte import WAKES
    out = ["a wake of the run's, %r" % (w,) for w in WAKES.by_id.values() if w[1] == pid]
    if pid in WAKES.readers:
        out.append("the run's reader of events()")
    if moy_evq.has(pid):
        out.append("the kernel's queue of the run")
    return out


def console(ws):
    """The console `ws`: its front run's Player, that run, itself and every
    module's own tables, a class's among them; `mods`, the modules it found."""
    roots = [("player", ws.run.player), ("run", ws.run), ("ws", ws)]
    mods = modules()
    for name, m in mods.items():
        for k, v in list(vars(m).items()):
            if k.startswith("__") or "SIGS" in k or isinstance(v, (types.FunctionType, types.ModuleType)):
                continue
            if not isinstance(v, type):
                roots.append(("%s.%s" % (name, k), v))
            elif v.__module__ == m.__name__:
                for a, x in list(vars(v).items()):
                    if not a.startswith("__") and not callable(x) and not hasattr(x, "__get__"):
                        roots.append(("%s.%s.%s" % (name, k, a), x))
    got = Snapshot(roots)
    got.at.update(kernel())
    got.mods = set(mods)
    return got


# -- the fields ---------------------------------------------------------------

GONE = "(nothing)"


def head(path):
    return re.split(r"[.\[({]", path, maxsplit=1)[0]


def differ(before, after):
    """[(path, was, now)] of every place two Snapshots differ, a place inside
    one that differs already left out, and a module loaded between them."""
    new = after.mods - before.mods
    before, after = before.at, after.at
    out, cut, both = [], set(), []
    for p in before.keys() | after.keys():
        a, b = before.get(p, GONE), after.get(p, GONE)
        if a is b or a in (None, GONE) and b in (None, GONE) or a == b and type(a) is type(b):
            continue
        both.append((p, a, b))
    for p, a, b in sorted(both, key=lambda r: (len(r[0]), r[0])):
        if head(p) in new or "[#" in p or any(p[:i] in cut for i, c in enumerate(p) if c in ".[({"):
            continue
        out.append((p, a, b))
        if not isinstance(a, SCALARS) or not isinstance(b, SCALARS):
            cut.add(p)
    return out


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


_SIZED = (("list",), ("dict",), ("set",), ("deque",), ("handles",))


def _tuple(x):
    return x == "-> tuple" or type(x) is tuple and x[:1] not in _SIZED


def _kind(x):
    return x[0] if type(x) is tuple and x[:1] in _SIZED else x.replace("-> ", "") if isinstance(x, str) else x


def state(row):
    """Whether a difference of the console's own is one a run can leave: a
    thing where none was or the other way round, a yes or no, a text, a list
    or dict longer or shorter, in a field of the console's, of a service of
    its or of a module. A number or a tuple in another's place is a count, a
    time or what a surface last drew, which the next frame works out: what
    of the RUN such a memo holds, `held` finds."""
    path, a, b = row
    at = path.split(".")
    if len(at) > 3 or path.count("[") + path.count("(") > 1 \
            or "[" in "".join(at[1:-1]):
        return False
    if "-> " in "%s %s" % (a, b) and _kind(a) == _kind(b):
        return False                # the same kind of thing, found by another path first
    return not (_number(a) and _number(b) or _tuple(a) and _tuple(b))


# -- the run's things -----------------------------------------------------------

def _of_module(o):
    """A module's own function, made as its module loads, during a run or not."""
    return isinstance(o, types.FunctionType) \
        and vars(sys.modules.get(o.__module__, o)).get(o.__name__) is o


def of_run(ws, before):
    """{id: (its path from the run, the thing)} of what the front run holds
    that `before`, a Snapshot of the console with no run, did not know."""
    stop = {k for k, p in before.ids.items() if head(p) not in RUN}
    s = Snapshot([("player", ws.run.player), ("run", ws.run)], stop)
    return {id(o): (s.ids[id(o)], o) for o in s.keep if id(o) not in before.ids and not _of_module(o)}


def held(mine, now):
    """[(path in the console, what it is of the run)] of the run's things
    `mine` that `now` still finds outside the Player and the run, whose
    fields `differ` compares; one inside another named left out."""
    got = sorted(((now.ids[k], "the run's %s, a %s" % (p, type(o).__name__))
                  for k, (p, o) in mine.items() if k in now.ids and head(now.ids[k]) not in RUN),
                 key=lambda r: (len(r[0]), r))
    out, cut = [], set()
    for r in got:
        if not any(r[0][:i] in cut for i, c in enumerate(r[0]) if c in ".[({"):
            out.append(r)
        cut.add(r[0])
    return out


class Kept:
    """The run's things watched, not held: `rows(now)`, once the test has let
    them go, those that live on where no path of the console's leads."""

    def __init__(self, mine):
        self.refs = []
        for p, o in mine.values():
            try:
                self.refs.append((p, type(o).__name__, weakref.ref(o)))
            except TypeError:
                pass

    def rows(self, ids):
        gc.collect()
        return [("(no path)", "the run's %s, a %s" % (p, n)) for p, n, r in self.refs
                if r() is not None and id(r()) not in ids]


# -- the list ---------------------------------------------------------------------

def _glob(g):
    return re.compile(re.escape(g).replace(r"\*", ".*") + r"(?=$|[.\[({])")


_ROWS = [([_glob(g) for g in globs.split()], until) for globs, _why, until in LASTS]
_WORKSPACE = [_glob(g) for globs, _what, _mend in WORKSPACE for g in globs.split()]
_FOUND = [_glob(g) for globs, _what, _mend in FOUND for g in globs.split()]
_HOLDS = [_glob(g) for globs, _why, _until in HOLDS for g in globs.split()]


def lasts(path, workspace=False, started=False):
    """Whether a difference at `path` is a row's: `workspace`, the run's
    may stand open; `started`, another run has begun since."""
    return any(any(g.match(path) for g in globs) for globs, until in _ROWS
               if not (started and until == START)) \
        or any(g.match(path) for g in _FOUND) or workspace and any(g.match(path) for g in _WORKSPACE)


def may_hold(path, workspace=False):
    """Whether `HOLDS` has a thing of an ended run at `path`."""
    return any(g.match(path) for g in _HOLDS + _FOUND) or workspace and any(g.match(path) for g in _WORKSPACE)
