# Map (grep -n a name to jump there):
#   Engine                what every engine shares: state, a handler's run, the page's open and close, roles
#   Engine.run            a handler run, counted (G12)
#   Engine.open           the page built at open, its hook fired
#   Engine.point          a pointer routed through the tree
#   Engine.back           back: the closer's action, else a shown dialog's or popover's
#   App                   a registered app whose screen is a build
#   env                   what the host handed the engine running this handler
#   app_layer             the class a manifest names, made from a build
#   Page                  a build a console surface hosts in its own frame
#   hosted_page           a hosted page on the C engine
"""The UI tree engine's Python half and the app protocol over it: `Engine`
is what the C engine (`uitree_c.CEngine`) runs in Python -- the state, a
handler's run and commit, the page's open and close, the roles and the
edges. `App` is a registered app whose screen is a build (`app_layer` makes
the class a manifest names); `Page` is a build a console surface hosts in
its own frame. Both are made on the C engine."""

import moy_ui as _C
import ui_draw as _ui_draw
import ui_font as _ui_font
from layers import AppLayer
from layout_base import bar_rows, content_of, ground_round, metric_class, DESK
from ticks import _ticks_diff, _ticks_ms, whole_ms

import uitree as S
from uitree import _NOW

EDGE_UP, EDGE_DOWN, EDGE_LEFT, EDGE_RIGHT = 1, 2, 4, 8   # moy_ui_api.h's MOY_UI_EDGE_*

_IN_REP = 10                    # the frame input's repeat word, a byte a direction (ui_draw._IN_REP)
ID_MAX = 31            # bytes of a node id the host engine keeps (seen: a longer focus id comes back cut)

SHOW_MS = 500           # the page's pictures arriving are painted this far apart (Engine.idle_step)


class Engine(S.Builder):
    """One app's built tree inside a frame its host has begun
    (`host.begin`), and the commits of its handlers: what both engines
    share; each draws the tree its own way."""

    band = True         # False: the host draws the page's keys (a handheld popover's strip), the page none
    bare = False        # True: the host painted the page's ground (a popover's card), the page paints none
    bar = False         # True: the page is a bar, every icon alone in it at one size (the zone's)

    _unshown = False        # a picture landed that no paint was asked for yet (idle_step)
    _shown_at = None        # when one was last asked for

    close_root = None       # what ui.pop() on the first page does: a hosted page's host closes it

    def query(self, name, *a):
        """What a handler or a canvas's draw asks: a text's size in the font
        a canvas's print draws in now (`ui_font.print_size`); the rest the
        Builder's."""
        if name == "text_size":
            return _ui_font.print_size(*a)
        if name == "text_room":
            return _ui_draw.text_room(a[0], a[1], a[2], a[3], 1 if self.desk else self.fs)
        return S.Builder.query(self, name, *a)

    def __init__(self, decl, build, host, surface, damage, files=None, gen=False, env=None):
        self.decl = decl
        self.env = env                  # what the host hands its handlers (`env()`)
        self._gen_on = gen              # the page's gen: off where a golden pins today's draw counts
        self._ui, self._surf, self._damage = host, surface, damage
        self.init_builder(decl.state, build)
        self.q = []
        self.ids = {}                   # a stop's id -> its (node, row), kept across frames
        self._seen = {}                 # a stop's id -> the replay pass that last drew it
        self._pass = 0                  # the replay passes so far
        self._n_ids = 0                 # the ids this pass drew
        self._list_at = {}              # a cards list's key -> [the pass that last drew it, the one before]
        self._all_names = None          # every state name, and whether one is a document (no versions)
        self._hint = None               # the band's hints, and what they were made at (_hints)
        self.dups = set()
        self._sync = {}
        self._orders = {}               # a list's key -> the order of its rows (_after_removal)
        self._pid = (None, 0, "")       # (build, level, the id _page_id made for them)
        self.fresh = False
        self.focused = None
        self.drawn = {}
        self.actions = decl.actions
        self._roles = None              # role -> its action, made again when an action is declared
        self._roles_n = -1
        self.files = files
        self.covers = getattr(env, "covers", None)   # image.cart's pictures (cover_cache.CoverPictures)
        self.pics = None                # the picture engine, made at the first picture a frame draws
        self.calls = 0                  # handler runs since the last paint counted them: actions, hooks, timers,
        self.look = None                # the theme it was last drawn in
        self.frame_calls = []           # posts, work steps, a host's feed before the frame; each paint's count (host)
        self.run_count = 0              # every handler run counted since the page was made (tools/perf_pass.py)
        self.work_run = {}              # work name -> [first frame, frames, steps, ms, over, wrote]
        self.frame_no = 0
        self.drafts = {}                # a commit field's key -> its text until it is written
        self._page_o = {"gen": 0}       # the page's gen: moves when what its rows show may have
        self._page_names = ()           # the states the page's gen counts: all but its cells' own
        self._cells = {}                # a split's region (its group) -> [its override block, the states it reads]
        self._edits = 0                 # a commit field's draft edits, which move the gen too
        self._buttons = 0               # the frame's buttons, as keys() handed them to the host
        # this engine's own values: two consoles in one process each hold theirs,
        # put by (`_bind`) only when another engine takes the module's state
        self._own = [None, None]
        self._offer_rows = {}           # a model's rows as `offer` last wrote them
        self._offer_held = {}           # a model's rows, their fields and keys as `offer` compared them (`S._offered`)

    def _bind(self):
        """The module's state holds this engine's values: at every way in (a
        frame, a handler, input, an opening, a way out) an engine that is not
        the last one in puts the other's values by and takes its own. The
        first engine in takes the module's as they are. The dicts stay the
        objects templates and derives read. The state names its holder by
        the engine's [values, versions] pair, never the engine: a module
        outlives its consoles."""
        st = self.s
        was, own = st._owner, self._own
        if was is own:
            return
        if was is not None:
            if was[0] is None:
                was[0], was[1] = dict(st._v), dict(st._ver)
            else:                       # every one names the same states: written where it lies
                was[0].update(st._v)
                was[1].update(st._ver)
            if own[0] is None:          # never put by: the declaration's first values
                for k in st._t:
                    st._v[k] = st._init.get(k)
                    st._ver[k] = 0
            else:
                st._v.update(own[0])
                st._ver.update(own[1])
        object.__setattr__(st, "_owner", own)

    # -- the engine's counted runs (G12) ------------------------------------

    def run(self, fn, *args, action=None):
        self._bind()
        if action != "setup":
            self.calls += 1
            self.run_count += 1
        return S.Builder.run(self, fn, *args, action=action)

    def offer(self, got):
        """A host's values for its page's state, written outside a handler: no
        handler runs and none is counted (`calls`). `got` maps a state's name
        to its value, a model's to its rows (compared when they are another
        list than the last offered, and only the rows it adds at its end, or
        the one row it changes, checked); a host keeps one `got` a page, its
        names only joining. A value equal to the one held moves
        nothing. Answers how many values moved; the page's commit follows
        when any did."""
        self._bind()
        st, done, n = self.s, self._offer_rows, 0
        for k in got:
            v, t = got[k], st._t[k]
            if isinstance(t, S.Model):
                if done.get(k) is v:
                    continue
                done[k] = v
                new, self._offer_held[k] = S._offered(t, v, st._v[k], self._offer_held.get(k), "s." + k)
                if new is st._v[k]:
                    continue
            elif type(v) is type(st._v[k]) and v == st._v[k]:
                continue
            else:
                new = S._check(t, v, "s." + k)
            st._v[k] = new
            st._ver[k] += 1
            n += 1
        if n:
            S.commit(self)
        return n

    def args_for(self, act, row=None, arg=None):
        """An action's arguments; a row= action's current row read as this
        app's state, wherever it is asked (a key between frames)."""
        if act.row is None or row is not None:
            return S.Builder.args_for(self, act, row, arg)
        was, _NOW.app = _NOW.app, self
        try:
            return S.Builder.args_for(self, act, row, arg)
        finally:
            _NOW.app = was

    @property
    def idle_owed(self):
        return self.pics is not None and self.pics.idle_owed

    @property
    def view_owed(self):
        """A picture a card in view waits for: one decoded a frame before
        the frame paints (the console's), so the page is not quiet until it
        shows every picture it holds."""
        return self.pics is not None and self.pics.idle_owed

    def idle_step(self):
        """A frame with nothing to paint: one owed picture decoded, or a
        slice of one. What landed is shown at once where nothing more is
        owed or the last was shown SHOW_MS ago, else with those that land
        until then: a paint of the page costs more than a picture. Answers
        whether the next frame shows one."""
        pics = self.pics
        if pics is None:
            return False
        if pics.idle_step():
            self._unshown = True
        if not self._unshown:
            return False
        now = _ticks_ms()
        if pics.idle_owed and self._shown_at is not None and _ticks_diff(now, self._shown_at) < SHOW_MS:
            return False
        self._unshown, self._shown_at = False, now
        self._damage.all()
        return True

    def themed(self):
        """The app draws in another theme from this frame on: its `themed` hook."""
        hook = self.actions.get("themed")
        if hook is not None and hook.hook:
            self.run_action(hook, (), "the theme")

    def _posts(self):
        if not self.decl.posts:
            return
        q, self.decl.posts[:] = list(self.decl.posts), []
        tk = self.s._tickets
        for act, arg, ticket in q:
            if ticket is not None and tk.get(ticket.load) != ticket.n:
                was, S._NOW.app = S._NOW.app, self
                S._trace("post", act.name, "dropped: %r is stale (%s is at #%d)" % (
                    ticket, ticket.load, tk.get(ticket.load, 0)))
                S._NOW.app = was
                continue
            self.run_action(act, (arg,) if act.takes == "arg" else (), "post")

    def _works(self):
        """Each work whose due= holds: one step a frame, after the frame's
        input and paint; a step past its budget is counted. One trace line
        per run of frames, not per step."""
        works = self.decl.works
        if not works:
            return                      # a view of an empty dict is still made on a board
        import time
        for name in works:
            w = works[name]
            if w.unit is not None and S.LIVE is not None and w.unit not in S.LIVE:
                continue
            due = self.due(w)
            run = self.work_run.get(w.name)
            if not due:
                if run is not None:
                    was, S._NOW.app = S._NOW.app, self
                    S._trace("work", w.name, "ended: %d steps over %d frames, %.1f ms, %d over budget; "
                             "wrote %s" % (run[2], run[1], run[3], run[4], ", ".join(sorted(run[5])) or "nothing"))
                    S._NOW.app = was
                    del self.work_run[w.name]
                continue
            if run is None:
                run = self.work_run[w.name] = [self.frame_no, 0, 0, 0.0, 0, set()]
                was, S._NOW.app = S._NOW.app, self
                S._trace("work", w.name, "due (%s), budget %d ms a frame" % (w.due_src, w.budget))
                S._NOW.app = was
            run[1] += 1
            t0 = time.perf_counter()
            vers = dict(self.s._ver)
            S._TRACE_OFF[0] = True          # a step's writes are counted in its run's line
            try:
                self.run(w.fn, action="work " + w.name)
                S.commit(self)
            finally:
                S._TRACE_OFF[0] = False
            run[2] += 1
            ms = (time.perf_counter() - t0) * 1000
            if ms > w.budget:
                run[4] += 1
            run[3] += ms
            self._wrote(run[5], vers)

    def _wrote(self, names, vers):
        """Add to `names` the states whose versions moved past `vers`."""
        for k, v in self.s._ver.items():
            if vers.get(k) != v:
                names.add(k)

    def open(self, arg=None, hook="opened"):
        """The app opens: its first page, and its `opened` hook (or the hook
        a hosted page names) run once, handed the launch argument when it
        takes=\"arg\"."""
        self._bind()
        self.pages = self.pages[:1]
        self.away = False
        self.openers = []
        self.shown_due = False
        self.arg_due, self.page_rows = None, {}
        self._ui.reset()
        self.root = None
        self.want_focus = None          # a fresh visit: no focus, cur or row order carried over
        self._sync, self.ids, self.focused, self.drawn = {}, {}, None, {}
        self._seen = {}
        self.drafts = {}
        self._orders = {}
        self._list_at = {}
        hook = self.actions.get(hook)
        if hook is not None and hook.hook:
            self.run(hook.fn, *((arg,) if hook.takes == "arg" else ()), action="opened")
        S.commit(self)

    def close(self):
        """The visit is over (its host left the page): the built tree is let
        go, built again at the next frame; the next open resets the rest."""
        self.root = None

    def forget(self):
        """Everything the page holds let go: its built tree, its decoded
        pictures (the picture engine is made again at the next picture a
        frame draws), and the C engine's store too."""
        self.close()
        pics, self.pics = self.pics, None
        if pics is not None:
            pics.release()

    _started = False        # the frame's start ran in its hosted phase

    # -- the frame --------------------------------------------------------

    def _start(self, dt):
        """The frame's start: its posts and the timers due, before anything
        is placed."""
        self.frame_no += 1
        self._posts()
        self.clock += whole_ms(dt, self.clock_us)
        if self.timers:
            self._timers_due()

    def _timers_due(self):
        for t in [t for t in self.timers if t[0] <= self.clock]:
            self.timers.remove(t)
            self.run_action(t[1], (), "timer")

    def hosted(self, dt, cv, th, content, desk):
        """The frame's first phase, which a host runs BEFORE it begins the
        frame (`host.begin`): a page on the Editor's kinds starts its frame
        there (`uitree_c.CEditorEngine.hosted`)."""

    GEN_UNSAFE = ("canvas", "picture", "cards", "text_editor")

    @staticmethod
    def _images(n):
        """Whether `n` (cards or a picture) draws an image, decoded late."""
        return "image" in n.p or any("image" in k.p for k in n.kids)

    def _page_id(self):
        """The toolkit's id of the page on top: its build's name and its
        level in the stack, so a title that moves keeps the page's focus and
        scroll, and two levels sharing a title keep their own."""
        b, n = self.pages[-1], len(self.pages)
        m = self._pid
        if m[0] is not b or m[1] != n:
            m = self._pid = (b, n, ("%d %s" % (n, getattr(b, "__name__", "page")))[:ID_MAX])
        return m[2]

    STOPS = ("link", "button", "toggle", "slider", "field", "seg", "item", "card", "tabs")

    def role_action(self, role):
        """The declared action answering `role:ROLE` (one per key, K02).
        Asked every frame for the arrows: a lookup, no string made."""
        roles = self._roles
        if roles is None or self._roles_n != len(self.actions):
            roles = {}
            for a in self.actions.values():
                for k in a.keys:
                    if k.startswith("role:") and k[5:] not in roles:
                        roles[k[5:]] = a
            self._roles, self._roles_n = roles, len(self.actions)
        return roles.get(role)

    def role(self, role):
        """A host that routes its own keys (kernel chrome) presses ROLE: the
        action answering it runs now, as one commit, when it is on offer.
        True when one ran."""
        a = self.role_action(role)
        if a is None:
            return False
        self._bind()
        was, _NOW.app = _NOW.app, self      # its `when` reads the app's state
        try:
            if not self.can_act(a):
                return False
        finally:
            _NOW.app = was
        self.run_action(a, self.args_for(a), "role %s" % role)
        self._damage.all()
        return True

    def _id(self, nid, pair):
        """Register this frame's stop `nid` (its (node, row) `pair`): the ids
        dict is kept across frames, each id stamped with the pass it was
        drawn in; two nodes under one id in one pass is a fragment used twice."""
        ids, seen, p = self.ids, self._seen, self._pass
        got = ids.get(nid)
        if seen.get(nid) == p:
            if got is not None and got[0] is not pair[0]:
                self.dups.add(nid)
        else:
            seen[nid] = p
            self._n_ids += 1
        if got is not pair:
            ids[nid] = pair

    # -- input --------------------------------------------------------------

    def _arrow_roles(self, i):
        """An arrow whose role an action answers (docs/app_api_v1.md §4: left, right, up,
        down) fires that action on its press and on each repeat while the
        action is on, and the toolkit never sees it: the app owns the
        arrow, focus stays. While the action is off the arrow moves focus;
        in a field's edit it moves the caret."""
        inp, fired = self._ui.inp, False
        if self._x is not None and self._x.editing():
            return False
        for bit in range(4):
            role = S.ARROWS[bit]
            a = self.role_action(role)
            if a is None:
                continue
            down = inp[0] & (1 << bit)
            reps = (inp[_IN_REP] >> (8 * bit)) & 0xFF
            if (down or reps) and self.can_act(a):
                self.q.append((a, self.args_for(a), "role %s" % role))
                fired = True
                inp[0] &= ~(1 << bit)
                inp[1] &= ~(1 << bit)
                u = inp[_IN_REP] & 0xFFFFFFFF & ~(0xFF << (8 * bit))
                inp[_IN_REP] = u - 0x100000000 if u >> 31 else u     # the word is signed: no bigint
        return fired

    def pointer_down(self):
        """Whether the pointer is held: the surface's; the console's on a
        hosted page."""
        p = self._surf.pointer() if self._surf is not None else _ui_draw.POINTER[0]
        return bool(p is not None and p.down)

    def point(self, px, py, click):
        self._bind()
        if self._ui.point(px, py, click):
            self._damage.all()
        return True

    def context(self, px, py):
        """A secondary press at (px, py) on a canvas that takes the pointer:
        its "menu" event (`uitree_c.CEngine.context`). True where it took it."""
        return False

    def has_page(self):
        was, _NOW.app = _NOW.app, self      # a size class (@desk) reads the app's
        try:
            return self._has_page()
        finally:
            _NOW.app = was

    # -- the keys between surfaces: one engine's page hands them to another's

    def edge(self):
        """Which way the last frame's step found no stop past the focused
        one, outside a dialog (EDGE_* bits, 0 none): the keys went past this
        page's side and its focus stayed. Whoever holds the keys above the
        pages hands them on that way (`enter`)."""
        return _C.api_edge(self._ui.ctx)

    def enter(self, way):
        """The keys come into this page travelling `way` (EDGE_*): its next
        frame drawn with them lands focus on its stop nearest the side they
        come in by (its first going down, its last going up, its rightmost
        going left, its leftmost going right)."""
        _C.api_enter(self._ui.ctx, way)
        if self._damage is not None:
            self._damage.all()

    def back(self):
        was, _NOW.app = _NOW.app, self      # a size class (@desk) reads the app's
        try:
            return self._back()
        finally:
            _NOW.app = was

    def trace_text(self):
        return S.dotted("\n".join(self.trace), lead=True)


class App(AppLayer):
    """A registered app whose screen is a `uitree` build: the app protocol
    (docs/app_api_v1.md) over an `Engine`. `app_layer` makes the class the
    app's manifest entry names."""

    NEEDS = ("surface", "theme", "damage")
    UI = True
    domain = "system"
    BUILD = None            # (build,): the app module's root page
    ENGINE = None           # (Engine subclass,): uitree_editor.Engine for the Editor's kinds
    MIN = None              # (w, h): ui.app's min=, the window's least size in desk units
    LENDS_BAR = False       # its pages lend the shell's bar a row (`ui.tools(KEY, lend="bar")`)...
    bar_title = None        # ...after this title (None: the page's)
    zone_gen = 0            # moves where what that row reads moved
    WAY = None              # its page's empty canvas the window manager puts the way back in...
    lent = False            # ...while another app lent it the glass (hidden_bar.py)

    def __init__(self, ctx, names=None):
        self._surf, self._theme, self._damage = ctx.surface, ctx.theme, ctx.damage
        self.ctx = ctx
        build = self.BUILD[0]
        eng = self.ENGINE[0] if self.ENGINE else _engine_class(False)
        if eng.__module__.rpartition(".")[2] == "uitree_editor":     # the Editor's kinds (runtime.uitree_editor on the host)
            eng = _engine_class(False, True)
        # a flowing page's scrolls take shift frames; a placed one's band loses its key caps under a gen
        self.engine = eng(S.decl_of(S.module_of(build)), build, ctx.ui, ctx.surface, ctx.damage,
                          getattr(ctx, "files", None), gen=not eng.PLACED, env=ctx)
        self.landed = 0         # the pictures that landed (a window behind draws again at a new one)
        self._drawn_in = None      # the colours last drawn in: a dict made anew with each look

    @property
    def desk(self):
        """Whether the desk's metric class is in force, read as it stands: a
        text size moves it under a built app (`Workstation.place_tier`)."""
        return metric_class() == DESK

    def is_app(self, cart):
        """No cart: a shipped app claims what its declaration claims
        (`app_slot.AppSlot.is_app`)."""
        return False

    def open(self):
        self.engine.open()
        self._damage.all()

    def relayout(self, w, h, fs, cs=None):
        self.engine.root = None

    def close(self):
        self.engine.close()

    def content(self, cv, win=None):
        """The rect of canvas `cv` the page draws in: under the bar, where
        the app has the whole screen; `win` the surface's `windowed()` where
        the caller read it already (the frame reads each row once)."""
        fs = max(1, getattr(cv, "font_scale", 1))
        if win is None:
            win = self._surf.windowed()
        cs = max(fs, self._surf.chrome_scale() or fs)
        return content_of(cv.w, cv.h, 0 if win else bar_rows(cs))

    def look_moved(self):
        """Another theme or wallpaper than the last frame's, before the page's pass."""

    def draw(self, dt):
        cv = self._surf.canvas()
        th = self._theme.colors()
        desk = metric_class() == DESK
        win = self._surf.windowed()
        content = self.content(cv, win)
        ground_round(cv, content, th["panel"])
        self.engine.hosted(dt, cv, th, content, desk)
        if th is not self._drawn_in:
            was, self._drawn_in = self._drawn_in, th
            if was is not None:
                self.look_moved()
        self.engine._ui.begin(cv, th, content, desk, win)
        self.engine.paint(dt, cv, th, content, desk)

    def way_shown(self):
        """Whether the page it is on has the `WAY` canvas when it is lent the glass."""
        return self.WAY is not None

    def way_rect(self):
        """Where that canvas lies, None where the page has none now."""
        return self.engine.rect_of(self.WAY) if self.lent and self.way_shown() else None

    def handle_input(self, i):
        return self.engine.keys(i)

    def handle_pointer(self, px, py, click):
        return self.engine.point(px, py, click)

    def page_host(self):
        return self.engine._ui

    def takes_char(self, ch):
        return self.engine.takes_char(ch)

    _on_canvas = False          # the last secondary press was a canvas's "menu" event

    def context(self, x, y):
        """A secondary press: a canvas's under it, handed its "menu" event,
        else the page's stop there (`Layer.context`)."""
        self._on_canvas = self.engine.context(x, y)
        return self._on_canvas or AppLayer.context(self, x, y)

    def context_menu(self):
        """The menu of what has focus: the action answering `role:menu`
        (the canvas's own where the press was a canvas's), a press held on
        it ending untapped where one opened (a long press's)."""
        if self._on_canvas:
            return True
        if not self.engine.role("menu"):
            return False
        self.engine._ui.press_end()
        return True

    def pad_roles(self):
        return self.engine.pad_roles()

    def moved(self):
        """The page owes a frame (its band drawn before its focus landed, or
        an action run after its frame drew): a window behind draws it again
        too."""
        return self.engine.owes

    def has_page(self):
        return bool(self.engine.has_page())

    def back(self):
        return self.engine.back()

    @property
    def idle_owed(self):
        return self.engine.idle_owed

    @property
    def view_owed(self):
        return self.engine.view_owed

    def idle_step(self):
        if self.engine.idle_step():
            self.landed += 1


def way_room(cv, x, y, w, h):
    """The draw of an app's `WAY` canvas: nothing, the window manager's button stands there."""


def env():
    """What the host handed the engine running this handler: an app's
    AppContext, a bridged page's console or surface. A module's handlers
    reach the console's services through it, so two consoles in one process
    each reach their own."""
    a = _NOW.app
    if not isinstance(a, Engine) or _NOW.building:
        raise S.UIError("A10", "uitree_app.env() outside a handler",
                        fix="ask it in a handler or a hook; a build names state, it reads no service")
    return a.env


def app_layer(id, title, build, engine=None):
    """The AppLayer class of an app whose screen is `build` (the module's
    root page): what its manifest's `entry` names. Its title is the
    module's `ui.app(...)` declaration's, else `title`. `engine=` is
    the replay when the build uses the Editor's kinds
    (`uitree_editor.Engine`)."""
    if not callable(build):
        raise S.UIError("N01", "app_layer(%r): build is not a function" % id,
                        fix="pass the module's page function itself: app_layer(%r, %r, build)" % (id, title))
    if engine is not None and not (isinstance(engine, type) and issubclass(engine, Engine)):
        raise S.UIError("N01", "app_layer(%r): engine=%r is not an Engine subclass" % (id, engine),
                        fix="engine=uitree_editor.Engine, or leave it out")
    ad = S.decl_of(S.module_of(build)).app
    if ad is None and title is None:
        raise S.UIError("D04", "app %r has no ui.app declaration" % id, where=(S.module_of(build), 0),
                        fix='ui.app("Title", icon="...") at the top of %s' % S.module_of(build))
    if ad is not None:
        if ad.back != "pages" and ad.back not in S.decl_of(S.module_of(build)).actions:
            raise S.UIError("A01", "ui.app back=%r names no action" % ad.back, where=ad.where,
                            fix='declare ui.action(%r, ...), or back="pages"' % ad.back)
        title = ad.title()
        if title is None:
            import uitree_c
            title = uitree_c.text_now(S.decl_of(S.module_of(build)), ad.title_src)
    return type(title.replace(" ", "") + "App", (App,), {
        "id": id, "TITLE": title, "BUILD": (build,),
        "ENGINE": (engine,) if engine is not None else None,
        "MIN": tuple(ad.min) if ad is not None and ad.min is not None else None})


class Page(Engine):
    """A `uitree` page a console surface hosts in its own frame
    (the bridge): the surface begins the frame on its own host and routes
    the keys to it; `paint` draws the page into its content rect."""

    def __init__(self, build, host, damage, files=None, close=None, gen=False, env=None):
        Engine.__init__(self, S.decl_of(S.module_of(build)), build, host, None, damage, files, gen, env)
        self.close_root = close


# -- the engine class ------------------------------------------------------------

def _engine_class(page, editor=False):
    """The C engine's class for a page (or an app's engine); `editor` for
    the Editor's kinds."""
    import uitree_c
    if editor:
        return uitree_c.CEditorPage if page else uitree_c.CEditorEngine
    return uitree_c.CPage if page else uitree_c.CEngine


def hosted_page(build, host, damage, files=None, close=None, gen=False, env=None):
    """A `uitree` page a console surface hosts in its own frame
    (`Page`), on the C engine."""
    return _engine_class(True)(build, host, damage, files=files, close=close, gen=gen, env=env)

