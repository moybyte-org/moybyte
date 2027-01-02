# Map (grep -n a name to jump there):
#   Everyone                 who the console is for, and all that changes with it (`ws.who`)
#   Kids                     ...a kids desk's
#   Home                     the home's verbs: launch, the desk, Projects, the tabs, search
#   Home.launch_named        run a cart by name and answer its title
#   Home.go_home             land on this mode's root
#   Home.launcher_items      the home's tab over the roster
#   Home._home_grid          the card model for an arrangement
#   Home.cannot_play         why this console cannot play a cart, the words its card says
#   -- the resume record          where a reboot puts the home back
#   -- the desk                   desktop mode's root, and PLAY into console mode
#   -- the home in a window       the desk's PROJECTS
#   -- the home's cards           the tabs, the search, the arrangement
"""The Workstation's HOME verbs: launching from a card (`launch_selected`,
`launch_named`), the resume record a reboot lands on, the desk and the home
in a window (`open_desk`/`open_library`/`open_projects`, `new_cart_and_edit`),
the HOME key and the landing on this mode's root (`home_key`/`go_home`), and
the home's cards -- each tab's items over the roster, the arrangement's card
model, the tab and search state and the title the bar shows. The console's
`ws.home`; the home's instance (`ws.launcher`) and its layers are built in
console.py.
"""

from home_icons import IconHome, KidsHome
from home_carousel import Carousel
from home_grid import (Launcher, new_tile, NEW_TILE_TYPE, PSEUDO_TILE_TYPES,
                       HOME_TABS, tab_count_title, PROJECTS_BUTTON_SETS)
from project import Project
from chrome import NAMES
import scheduler as _scheduler
import cron as _cron
import cart_listing as _cl
import moy_carts as _moy_carts
from cart_manager import STARTER
from moy_store_base import needs_why as _needs_why, screen_why as _screen_why
from player_fit import touches as _touches
import layout_base as _lb

# Make's New picker (`Home.new_cart_and_edit`): (kind, the chrome's label,
# icon, the look's text), each kind `moy_catalogue.new`'s.
NEW_ROWS = (("junior", "JUNIOR GAME", "blocks", "Junior game"),
            ("python", "PYTHON GAME", "code", "Python game"),
            ("lua", "LUA GAME", "code", "Lua game"))


RESUME_MAX = 512        # the kernel's resume record's bytes (MOY_KERNEL_RESUME_MAX)


def _folder(cart):
    """`cart`'s folder name in the store ("" for a card with no path)."""
    return str((cart or {}).get("path") or "").rstrip("/").rsplit("/", 1)[-1]


def place_of(items, path, other=-1, cart=None):
    """The place in `items` of the cart at `path` (or of `cart` itself, a card
    with none), else `other`."""
    for i in range(len(items)):
        if (path and items[i].get("path") == path) or items[i] is cart:
            return i
    return other


def _with_cron(rec, json):
    """Record `rec`'s text with what cron carries through the stop
    (cron.held), as many at jobs as fit RESUME_MAX, soonest first; one
    that does not fit is logged and left behind."""
    held = _cron.CRON.held()
    jobs = held["at"]
    if held["due"] is None and not jobs:
        return json.dumps(rec)
    rec["cron"] = c = {"due": held["due"], "at": []}
    text = json.dumps(rec)
    for i, job in enumerate(jobs):
        c["at"].append(job)
        more = json.dumps(rec)
        if len(more.encode()) > RESUME_MAX:
            c["at"].pop()
            print("Moybyte resume: %d at jobs do not fit the record" % (len(jobs) - i))
            break
        text = more
    return text


class Everyone:
    """Who the console is for (`ws.who`), and all that changes with it: a
    place that differs reads its value here, and none asks whose console it
    is (tests/test_home_one_place.py)."""
    kids = False                # the row's value, as Settings and the setup show it
    arrangement = None          # the home's own arrangement; None: the layout's
    apps = None                 # the registered apps shown, in this order; None: all
    loose_apps = True           # ...and the app carts none of them claims (else Mine has the user's)
    make_apart = ()             # the types Make lists only where the user made them
    new_kind = None             # what the "+ New" card makes (`NEW_ROWS`' kinds); None: it asks
    lesson = None               # the app that opens on Start here
    deletes_built_ins = True    # an optional one, which Get Carts brings back
    front_page = True           # a start can open an app (`Settings, Start in`)
    restores = True             # it asks about a backup to take back, and says one stopped midway


class Kids(Everyone):
    """The kids desk (#354, owner 2026-11-30; `SettingsToggles.set_kids_desk`).
    Its apps are Paint, Music, My Art, the console's pictures (the spec's
    "Photos"), and the Handbook (owner, 2026-12-12)."""
    kids = True
    arrangement = "kids"
    apps = ("artwork", "jukebox", "myart", "handbook")
    loose_apps = False
    make_apart = ("app", "tool", "wallpaper")
    new_kind = "junior"
    lesson = "handbook"
    deletes_built_ins = False
    front_page = False
    restores = False


# The shipped apps (their folders) Apps offers Look inside on, as it offers
# Change on the user's own: Calc, the pilot of shipped apps a user makes
# their own (#452).
INSIDE_APPS = ("moybyte.calc.moy",)
HOME_TAB_IDS = tuple(t for t, _l in HOME_TABS)


# The home's arrangements by the layout's `home` value
# (docs/theme_and_shell_2026-11.md §8.10); an unknown one is the carousel.
_HOME_CLASSES = {"carousel": Carousel, "grid": Launcher, "icons": IconHome, "kids": KidsHome}


def _is_app(cart):
    """Whether `cart` is an app to a person: an app or a tool, and no game
    typed as an app (`cart_listing.is_game`)."""
    return cart.get("type") in ("app", "tool") and not _cl.is_game(cart["type"], cart.get("genre"))


class Home:

    def __init__(self, ws):
        self.ws = ws

    def launch_selected(self, grid=None):
        """The home's tap on `grid`'s selected card (the home's, ws.launcher,
        by default), by tab (docs/theme_and_shell_2026-11.md §8.10): Games and
        Mine RUN it, Apps opens the app (`open` dispatches an app's cart to
        it), Make opens it in the Editor (`open_in_editor`: a window of its
        own on a board with a desk, from console mode too). The "+ New"
        card -- Make's first, an empty Mine's only -- makes a game and opens
        it in the Editor."""
        ws = self.ws
        grid = grid or ws.launcher
        sel = grid.selected()
        if sel is not None and sel.get("type") == NEW_TILE_TYPE:
            self.new_cart_and_edit(grid)
            return
        if grid.tab == "make":
            if sel is not None:
                self.edit(sel)
            return
        ws.open(sel)

    def installed(self):
        """`(id, kind, cart)` of what a person can open here, as the home
        shows it: Apps, then the games and Mine, those a finger plays first.
        The id is a registered app's, else the cart's folder; the kind "app"
        or "game". Not a cart that will not parse."""
        ws = self.ws
        apps, games = [], []
        for tab in ("apps", "games", "mine"):
            for c in self.launcher_items(ws.carts.all, tab):
                path = c.get("path")
                if not path or c.get("broken"):
                    continue
                app = ws.spine.app_of(c)
                if app is not None:
                    apps.append((app.id, "app", c))
                elif tab == "apps" or _is_app(c):
                    apps.append((path.rsplit("/", 1)[-1], "app", c))
                else:
                    games.append((path.rsplit("/", 1)[-1], "game", c))
        for first in (True, False):
            for g in games:
                if ("touch" in (g[2].get("input") or ())) == first:
                    apps.append(g)
        return apps

    def installed_cart(self, name):
        """The installed cart of id `name` (`installed`), or None."""
        for i, _kind, c in self.installed():
            if i == name:
                return c
        return None

    def shelf(self, pid, verb, name=None):
        """`moybyte.installed()` ("list": process `pid`'s own cart left out)
        and `moybyte.cover(id)` ("cover")."""
        if verb == "list":
            mine = (self.ws.procs.who(pid)[1] or {}).get("path")
            return [{"id": i, "kind": kind, "name": " ".join(str(c.get("title") or i).split())}
                    for i, kind, c in self.installed() if c["path"] != mine]
        c = self.installed_cart(name)
        return None if c is None else _moy_carts.load_cover(c["path"])

    def launch_named(self, name):
        """Run the cart `name` names, and return its TITLE (None if none match).

        The ONE lookup behind every remote launch: the serial dev channel's
        `run`, and the browser's PLAY ON DEVICE (moy_webhost's POST /run). Both
        arrive with a string somebody else chose, and the two obvious strings
        disagree -- the browser knows the cart by its TITLE (that is what rides
        every frame payload) and a human at a serial prompt types part of a
        folder name (`star_catcher` for `moybyte.star_catcher.moy`). So both
        are accepted, exact before partial:

            exact title -> exact folder (with or without .moy) -> title or
            folder substring, in shelf order

        An empty `name` runs the first real cart, which is the dev channel's
        established `run` with no argument. The "+ New" card (it carries no
        store path) is never a candidate."""
        # str(): `name` comes off a JSON body a browser wrote, so it is only a
        # string by convention -- a number there must miss, not raise inside the
        # frame loop's tail.
        ws = self.ws
        want = str(name or "").strip().lower()
        items = self.runnable_items()
        exact_title = None
        exact_folder = None
        partial = None
        for i in range(len(items)):
            it = items[i]
            path = it.get("path")
            if not path:
                continue                       # a pseudo tile is not a cart
            if not want:
                partial = i
                break
            title = str(it.get("title") or "").lower()
            folder = path.rsplit("/", 1)[-1].lower()
            if title == want and exact_title is None:
                exact_title = i
            elif (folder == want or folder == want + ".moy") \
                    and exact_folder is None:
                exact_folder = i
            elif (want in title or want in folder) and partial is None:
                partial = i
        pick = exact_title
        if pick is None:
            pick = exact_folder
        if pick is None:
            pick = partial
        if pick is None:
            return None
        self.select_cart(items[pick])
        ws.open(plan="solo")
        # Return something TRUTHY whenever a launch actually happened, so a
        # caller (moy_webhost's /run) can tell "nothing matched" (None, above)
        # from "launched a cart whose title is empty" -- a titleless cart used to
        # report as a no-match AFTER it had already started on the glass.
        it = items[pick]
        return it.get("title") or it.get("path", "").rsplit("/", 1)[-1] or "cart"

    # -- the resume record (docs/history/kernel_cartpath_2026-10.md 5.4) --------------

    def resume_record(self, run=None, main=False, back=None):
        """The launcher's place as the resume record's text: the selection,
        the shelf's scroll, the search and the selected cart's folder (the
        selection is found by it again, in case the shelf moved), the folder
        of the cart `run` the VM stops for (Pace.reopen_failed), with `main`
        that its run is a module's that ends at the cart's own main
        (Pace.reopen_main) or `back`, the app whose file it opens and that
        app's place (Pace.reopen_caller), the paths
        of the Python services running, which the console after the stop
        starts again (scheduler.pause), and the services on tasks of their
        own, which run on through it and that console takes back
        (`kept_rows`, scheduler.take_back)."""
        ws = self.ws
        import json
        lw = ws.launcher
        sel = lw.selected() or {}
        rec = {"tab": lw.tab, "sel": int(lw.sel),
               "search": ws.search_query, "path": sel.get("path"), "run": run,
               "svc": _scheduler.SCHED.running_paths(),
               "keep": _scheduler.SCHED.kept_rows()}
        if main:
            rec["main"] = 1
        elif back:
            rec["back"] = back
        return _with_cron(rec, json)

    def resume_launcher(self, text):
        """Land the launcher where the resume record left it, and open the
        cart the VM was stopped for on its panel when its run failed
        (Pace.reopen_failed), its own main where the run was a module's
        that ends there (Pace.reopen_main), or the app whose file the run
        opened (Pace.reopen_caller). A record that will not read changes
        nothing."""
        ws = self.ws
        import json
        try:
            rec = json.loads(text)
            tab = rec.get("tab")
            if tab in HOME_TAB_IDS:
                self.set_home_tab(tab)
            q = rec.get("search") or ""
            if q:
                self.set_search_query(q)
            items = ws.launcher.items or []
            sel = place_of(items, rec.get("path"), int(rec.get("sel", 0)))
            ws.launcher.sel = max(0, min(sel, len(items) - 1))
            ws.frame_state.dirty = True
            svc = rec.get("svc")
            if isinstance(svc, list):
                _scheduler.SCHED.resumed = tuple(p for p in svc if isinstance(p, str))
            _scheduler.SCHED.kept = _scheduler.kept_of(rec)
            _cron.CRON.carry(rec.get("cron"))
        except (ValueError, TypeError, AttributeError) as exc:
            print("Moybyte resume: %s" % exc)
            return
        pace = ws.run.player.pace
        if pace.reopen_failed(rec.get("run")):
            return
        if rec.get("main"):
            pace.reopen_main(rec.get("run"))
        elif rec.get("back"):
            pace.reopen_caller(rec.get("back"))

    # -- the desk (the windowed tier's DESKTOP mode, and the way to console) --

    def open_desk(self):
        """Show the DESK -- desktop mode's root: wallpaper + system icons +
        taskbar, every app a window, and no X (nothing is beneath it). From
        console mode it is the home's X (`wm.leave_console`), which brings the
        parked windows back; on the desk it closes every window. The boot's
        landing on the windowed tier; fullscreen tiers never call this."""
        ws = self.ws
        ws.frame_state.dirty = True
        ws.search_typing = False     # leaving the home ends any query typing
        # Re-derive the shelf under the desk-tier filter (system apps are
        # desk icons here): the first call runs before the WM swap finished
        # populating anything, so the boot-time entry settles the filter.
        ws.launcher.set_items(self.launcher_view_items())
        if ws.wm.mode == "console":
            ws.wm.leave_console()
        else:
            ws.wm.goto("desk")

    def open_library(self):
        """The desk's PLAY icon: console mode over the home
        (docs/theme_and_shell_2026-11.md §8.1). The WM ends a running playtest
        and parks the desk's windows, and go_home lands on the home without
        touching them. On a console-only WM it is go_home."""
        ws = self.ws
        ws._editor_from = None
        ws.wm.enter_console()
        self.go_home()

    def change_selected(self, grid=None):
        """CHANGE, and a flagged cart's LOOK INSIDE (visual identity v1
        Sections 1.2-1.3): open `grid`'s (the home's by default) selected
        cartridge in the Editor (`edit`), landing on Config (or the gentlest
        editable tab when the cart has no edit schema -- editor_app.open
        decides, deterministically per project). The user's own opens IN
        PLACE: same Project, same persistence path, never a surprise
        duplicate (COPY stays an explicit verb); so does every shipped cart
        but two kinds: Moy's Jump, which opens as the user's own copy
        (`edit`, docs/junior_learning_2026-12.md §3.12), and one its
        manifest flags `read_only` (the shell's apps), which opens
        read-only, its Make my own the one way to change it (owner,
        2026-12-20, #452). No-op for the "+ New" card (one verb: its tap)."""
        ws = self.ws
        sel = (grid or ws.launcher).selected()
        if sel is None or sel.get("type") in PSEUDO_TILE_TYPES:
            return
        self.edit(sel)

    def edit(self, cart):
        """Open `cart` in the Editor: to change in place, Moy's Jump
        (`STARTER`) as the user's own copy of it (`own_copy`, made once and
        remembered), and a shipped cart its manifest flags (the shell's
        apps) read-only (`Workstation.looks_inside`): an edit there is taken
        back and offers Make my own (`make_own`), so a look leaves no copy
        behind and the shipped app stays as it shipped, its updates still
        its own."""
        if self.copies_own(cart):
            cart = self.own_copy(cart)
            if cart is None:
                return
        self.ws.open_in_editor(cart)

    def copies_own(self, cart):
        """Whether `cart` is Moy's Jump, whose Change opens the user's own
        copy (`STARTER`, docs/junior_learning_2026-12.md §3.12)."""
        return _folder(cart) == STARTER

    def in_junior(self, cart):
        """Whether `cart` opens in Editor Junior (its manifest's `editor`,
        its blocks still blocks), as it runs: one read of its manifest a
        call where it has blocks, none else."""
        return (cart is not None and bool(cart.get("blocks")) and not cart.get("graduated")
                and self.ws.with_sd(lambda: _moy_carts.editor_of(cart["path"])) == "junior")

    def fix_in_junior(self):
        """The pause card's Fix in Junior: the run ends and its game opens in
        Junior on the level it was at -- back to the Junior that ran it, else
        as Change opens it (`edit`: Moy's Jump as the user's own copy)."""
        ws = self.ws
        ed = ws.built("editor_app")
        cart, n = ws.run.project.cart, (ws.run.player.ns or {}).get("level")
        if ed is not None and ed.junior_full_back():
            ed.junior_host().junior_view().stuck(n)
            return
        ws.reset_canvas_state()
        ws.spine.exit_to_caller()
        self.edit(cart)
        ed = ws.built("editor_app")
        if ed is not None and ed.junior:
            ed.junior_host().junior_view().stuck(n)

    def make_own(self, cart):
        """Make my own: the user's own copy of the shipped `cart`
        (`own_copy`), opened in the Editor to change; nothing where none
        could be made."""
        own = self.own_copy(cart)
        if own is not None:
            self.ws.open_in_editor(own)

    def inside_app(self, cart):
        """Whether `cart` is a shipped app Apps offers Look inside on
        (`INSIDE_APPS`)."""
        return _folder(cart) in INSIDE_APPS

    # -- the home in a window (the desk's PROJECTS) --------------------------

    def open_projects(self):
        """The desk's PROJECTS (docs/theme_and_shell_2026-11.md §8.10): the home in a
        window on its Make tab, the console home's design (a `Carousel`: the
        hero, its details, the shelf) whatever the fullscreen home's
        arrangement. Its card model is minted on the first open; a later
        open brings the window back to Make on the card that tab last had.
        Where no desk is open (console mode, a console-only board) it is the
        home's own Make tab."""
        ws = self.ws
        if not ws.wm.desk_open():
            self.go_home()
            self.set_home_tab("make")
            return
        ws.frame_state.dirty = True             # screen change repaints (#44)
        ws.search_typing = False     # the query is the fullscreen home's
        g = ws.projects_grid
        if g is None:
            g = ws.projects_grid = self._home_grid(
                "carousel", self.launcher_items(ws.carts.all, "make"), search=False)
            g.tab = "make"
            g.button_sets = PROJECTS_BUTTON_SETS   # Make's Play, its pane's rows
        else:
            self.set_home_tab("make", g)
        ws.wm.activate("projects")

    def new_cart_and_edit(self, grid=None):
        """The "+ New" card: what to make, as one picker hung from the card
        (`NEW_ROWS`: a Junior game, a Python game, a Lua game; owner,
        2026-11-30), each row `new_kind`. The kids desk asks nothing: its
        new game is a Junior one (owner, 2026-12-04)."""
        ws = self.ws
        grid = grid or ws.launcher
        if ws.who.new_kind:
            self.new_kind(ws.who.new_kind, grid)
            return
        rows = [("header", "NEW", None, "", "New")]
        for kind, label, icon, text in NEW_ROWS:
            rows.append(("item", label, self._new_kind_act(kind, grid), icon, text))
        layer = ws.projects_layer if grid is ws.projects_grid else ws.launcher_layer
        ws.menu_ui.open_for(layer, rows, layer.card_point())

    def _new_kind_act(self, kind, grid):
        """A New picker row's action: `new_kind`, behind the menu's close."""
        ws = self.ws
        return lambda: ws.defer(lambda: self.new_kind(kind, grid))

    def new_kind(self, kind, grid=None):
        """Make a game of `kind` (`moy_catalogue.NEW_KINDS`: `carts.new()`
        does the create, the re-scan and the grids) and open it in the
        Editor, selected on the home that made it so backing out lands on
        it. A no-op on a read-only store (a device without SD writes) or a
        failed write -- `carts.new()` returns None and the home stays up."""
        ws = self.ws
        new = ws.carts.new(kind)
        if new is None:
            return
        grid = grid or ws.launcher
        grid.sel = place_of(grid.items, new.get("path"), grid.sel)
        ws.open_in_editor(new)

    def new_card(self):
        """The "+ New" card (`new_tile`): it names a game where it makes one
        without asking."""
        return new_tile("New game" if self.ws.who.new_kind else "New")

    def starter(self):
        """Moy's Jump on the shelf (`STARTER`), or None."""
        for cart in self.ws.carts.all:
            if _folder(cart) == STARTER:
                return cart
        return None

    def own_starter(self):
        """The kid's own copy of Moy's Jump, the first make (`own_copy`)."""
        starter = self.starter()
        return None if starter is None else self.own_copy(starter)

    def own_copy(self, cart):
        """The user's own copy of the shipped `cart`: the copy made last (its
        folder kept in a row, `_kept_copy`) while it is on the shelf, else one
        made before the row was kept (`_made_copy`), else a new copy; the one
        returned is remembered. None where none could be made (a read-only
        store)."""
        ws = self.ws
        folder = _folder(cart)
        kept = self._kept_copy(folder)
        if kept:
            for c in ws.carts.all:
                if _folder(c) == kept:
                    return c
        own = self._made_copy(cart) or ws.carts.dup(cart)
        if own is not None:
            self._keep_copy(folder, _folder(own))
        return own

    def _kept_copy(self, folder):
        """The folder of the user's own copy of the shipped `folder`, as its
        row keeps it: Moy's Jump's in `starter_copy`, every other's in
        `own_copies` (shipped folder -> copy folder). None where none is kept."""
        rows = self.ws.system
        if folder == STARTER:
            return rows.get("starter_copy")
        kept = rows.get("own_copies")
        return kept.get(folder) if isinstance(kept, dict) else None

    def _keep_copy(self, folder, own):
        """Keep `own` as the user's copy of the shipped `folder`
        (`_kept_copy`'s rows)."""
        rows = self.ws.system
        if folder == STARTER:
            rows.set("starter_copy", own)
            return
        kept = rows.get("own_copies")
        kept = dict(kept) if isinstance(kept, dict) else {}
        kept[folder] = own
        rows.set("own_copies", kept)

    def original_id(self, cart):
        """The id of the shipped cart `cart` is the user's own copy of, as
        `own_copy`'s rows keep it, else `cart`'s own: the id whose last part
        names the icon its desk tile wears and the size its window opens at
        (a copy of Calc wears Calc's)."""
        folder = _folder(cart)
        rows = self.ws.system
        shipped = STARTER if folder and rows.get("starter_copy") == folder else None
        kept = rows.get("own_copies")
        if folder and shipped is None and isinstance(kept, dict):
            for k, v in kept.items():
                if v == folder:
                    shipped = k
                    break
        if shipped:
            return shipped[:-len(_moy_carts.CART_EXT)]
        return str((cart or {}).get("id") or "")

    def _made_copy(self, shipped):
        """A copy of `shipped` the user already owns, made before its row
        was kept: the first own cart that carries the shipped cart's Editor
        Junior field (a copy keeps it, `moy_carts.duplicate`, and nothing
        rewrites it), else the first own cart titled as a copy names it
        ("Moy's Jump copy"). None where there is none."""
        ws = self.ws
        own = [c for c in ws.carts.all if ws.carts.is_own(c)]
        field = _moy_carts.junior_of(shipped["path"])
        if field:
            for c in own:
                if _moy_carts.junior_of(c["path"]) == field:
                    return c
        title = str(shipped.get("title") or "") + " copy"
        for c in own:
            if c.get("title") == title:
                return c
        return None

    def junior_beside(self):
        """Whether Editor Junior shows the game beside its pages here: on the
        desk's metrics. A handheld's has a page or the game."""
        return _lb.metric_class() == _lb.DESK

    def shown_apps(self, carts):
        """[(app, cart)]: the registered apps the home's Apps tab and the
        desk's column show, each with the cart of `carts` it rides on (an
        app no cart carries is none: open_app could not open it): `ws.who`'s,
        else every app but the WM's HIDDEN_APPS."""
        ws = self.ws
        apps = getattr(ws, "app_layers", ())
        if ws.who.apps:
            by = dict((a.id, a) for a in apps)
            apps = [by[k] for k in ws.who.apps if k in by]
        else:
            hidden = getattr(ws.wm, "HIDDEN_APPS", ())
            apps = [a for a in apps if a.id not in hidden]
        rides = {}
        for c in carts:
            app = ws.spine.app_of(c)
            if app is not None and app.id not in rides:
                rides[app.id] = c
        return [(app, rides[app.id]) for app in apps if app.id in rides]

    def home_key(self):
        """The HOME key (owner, 2026-10-13: back out one level, everywhere).
        In desktop mode it shows the desktop -- every window minimised to its
        chip, kept, and HOME again brings them back (`wm.show_desk`); it never
        closes a window. In console mode it goes home, and from the home on a
        board whose desk waits beneath it, to the desktop. On a console with a
        front page it leads to that first, and does this there
        (`FrontPage.home`)."""
        ws = self.ws
        wm = ws.wm
        if ws.front_page.home():
            return
        if wm.mode == "desktop":
            wm.show_desk()
            ws.frame_state.dirty = True
        elif not self.shown():
            self.go_home()
        elif ws.bar_layer.show_x("home"):
            self.open_desk()

    def shown(self):
        """Whether the home is what shows: console mode's root, with nothing
        opened over it. Never the desk, nor its Projects window."""
        return self.ws.wm.top_is("launcher")

    def bare(self):
        """Whether nothing is opened over this mode's root: the home's in
        console mode, the desk's in desktop mode (`wm.root_kind`)."""
        return self.ws.wm.top_is(self.ws.wm.root_kind())

    def land(self):
        """The route at this mode's root, everything above it gone: the home
        in console mode, the desk in desktop mode (`wm.root_kind`)."""
        self.ws.wm.goto(self.ws.wm.root_kind())

    def go_home(self):
        """Land on this mode's root (`land`). Every leaving
        surface is persisted first. In console mode a parked Editor that still
        holds the workspace is not torn down -- go_home touches no parked
        window (docs/theme_and_shell_2026-11.md §8.1)."""
        ws = self.ws
        ws.frame_state.dirty = True             # screen change repaints (#44)
        ws.close_popover()
        if ws.play_sheet.open:
            ws.play_sheet.cancel()
        # The launcher root ends every return path: an app-to-app return that
        # outlived its journey here would drag an unrelated later exit into
        # Files. `_go_home_or_back` pops the slot BEFORE calling this.
        ws.returns.take_back()
        ws._script_return = None
        ws._project_return = None    # the project-file edit it guarded is over too
        ws.procs.back = None         # nor does a later game end to the app this one was opened from
        # (#111) autosave-only: going home is an exit path for every persistent
        # system app + the Editor, so each is persisted BEFORE the state below is
        # torn down (self.editor/self.run.project etc.) -- a HOME-key tap reaches
        # here directly, bypassing any per-app CLOSE affordance, and must never
        # drop an edit still sitting in its idle-debounce window.
        ws.leave_every_surface()
        ws.carts.flush_recent()      # the launches' recent rows (CartManager.note_recent)
        _editor_app = ws.built("editor_app")
        # The parked Editor's workspace (console mode): its window comes back
        # to it, so neither it nor the run state it holds is torn down.
        keep = ws.wm.is_parked("menu") and (
            ws.text.editing_theme or (_editor_app is not None
                                    and _editor_app.project is ws.run.project))
        if not keep:
            ws.editor = None
            ws.paint = None
            if _editor_app is not None:
                _editor_app._drop_theme()  # never carry the theme mode home
            ws.release_editor()
        self.land()
        if not keep:
            if _editor_app is None or ws.run.project not in _editor_app.waiting:
                ws.run.project.cart = None
            # #66 fragmentation fix: ns = None alone kept the world alive through
            # player.update's closure; release clears the dict in place, and the
            # collect waits for the home to stand still.
            ws.run.player.release_world(later=True)
            ws.run.close_audio()    # the next run's start opens its own
            # #66 pin-field fix (the repeat-run CLIFF's other half): going HOME drops
            # the whole workspace. The fat cart re-slims NOW (not at the next open --
            # reopening the SAME cart otherwise stays fat forever, and its rehydrated
            # src/sprites strings are mid-heap pins that fragment every later run's
            # churn arena; reopen costs one SD read) and a FRESH empty Project
            # replaces the old one's sheet/tilemap/images/pmem (ws.run.project is
            # never-None by design, so surfaces keep their invariant). The EDITOR
            # return path (\exit_to_caller -> menu) keeps both -- that's live
            # editing state, not a corpse.
            _fat = ws.run.fat_cart
            if _fat is not None:
                ws.carts.reslim(_fat)
                ws.run.fat_cart = None
            ws.run.project = Project(ws)
        ws.run.player.cart_error = None
        ws.pause.dismiss()                 # ...and the card of a run kept (`keep`)
        ws.ach_ui._konami_pos = 0          # fresh Konami run on the home desktop (#21)
        ws.ach_ui._clock_taps = 0

    # -- the home's cards: the tabs, the search, the arrangement --------------

    def launcher_items(self, carts, tab=None):
        """The home's `tab` (the active one by default) over `carts`
        (docs/theme_and_shell_2026-11.md §8.10), the four without overlap. An
        app that names a genre is a game in all of them (`_is_app`):

          games  the installed carts that play -- the seeds and the store's --
                 that are not the kid's own (`CartManager.is_own`), not a
                 registered app's and no app;
          mine   the kid's own carts (made, or taken to make their own) but
                 the apps, which Apps lists;
          apps   the registered apps' carts (`shown_apps`), then, but on the
                 kids desk, the installed apps no registered app
                 claims, the user's own among them (`unclaimed_apps`);
          make   "+ New" first, then every editable cart (`_make_items`).

        The first three hold only what runs here (`runs_here`): a cart
        requiring a device this console lacks is no run tile.

        WALLPAPERS play in none of the first three: they are a backdrop chosen
        in Settings (Make lists them). THEMES are in none of the four: a theme
        is data Settings picks (docs/history/theming_2026-09.md §9 phase 6
        step 2). An empty Mine holds
        one "+ New" card. No "+ New" on a read-only store (#151: the web
        runner's can_manage=False, where project management is out of scope)."""
        ws = self.ws
        if tab is None:
            tab = getattr(getattr(ws, "launcher", None), "tab", "games")
        manage = getattr(ws, "can_manage", True)
        if tab == "make":
            items = self._make_items(carts)
            return items if manage else items[1:]
        carts = self.runs_here(carts)
        own = ws.carts.is_own
        if tab == "apps":
            return [c for _app, c in self.shown_apps(carts)] + self.unclaimed_apps(carts)
        out = []
        for c in carts:
            if c.get("type") in ("wallpaper", "theme", "service") or ws.spine.is_system_app(c):
                continue
            if tab == "mine":
                if own(c) and (not _is_app(c) or not ws.who.loose_apps):
                    out.append(c)
            elif not own(c) and not _is_app(c):
                out.append(c)
        if tab == "mine" and not out and manage:
            out.append(self.new_card())
        return out

    def runs_here(self, carts):
        """`carts` less those whose manifest requires a device this console
        lacks, the launch's refusal (`app_perms.lacking`): the run tiles
        (Games, Mine, Apps, the desk column) leave them out, and Files and
        Make still list them."""
        ws = self.ws
        consent = getattr(ws, "consent", None)
        return consent.runnable(carts) if consent is not None else list(carts)

    def unclaimed_apps(self, carts):
        """The installed apps among `carts` (`_is_app`) that no
        registered app claims, the user's own (a copy of Calc, `own_copy`)
        among them: the Apps tab's tail and the desk column's (`wm_desk`).
        None where `ws.who` shows none."""
        ws = self.ws
        return [c for c in carts if ws.who.loose_apps and _is_app(c)
                and not ws.spine.is_system_app(c)]

    def runnable_items(self):
        """Every cart a tap on the home RUNS or opens -- Games, Mine and Apps,
        in that order: what a remote run (`launch_named`) chooses from."""
        ws = self.ws
        carts = ws.carts.all
        out = []
        for tab in ("games", "mine", "apps"):
            for c in self.launcher_items(carts, tab):
                if c.get("path"):
                    out.append(c)
        return out

    def launcher_view_items(self, grid=None):
        """`grid`'s (the home's by default) current contents: its active tab,
        the home's narrowed by the search query (#105), if any -- a plain
        case-insensitive substring match on the title; a "+ New" card survives
        it. The single place a rescan (carts.apply), a query edit
        (set_search_query) and a tab switch all call, so they can never desync
        on which list is "current"."""
        ws = self.ws
        if grid is not None and grid is not ws.launcher:
            return self.launcher_items(ws.carts.all, grid.tab)
        base = self.launcher_items(ws.carts.all)
        q = ws.search_query.strip().lower()
        if not q:
            return base
        return [it for it in base
                if it.get("type") in PSEUDO_TILE_TYPES
                or q in it.get("title", "").lower()]

    def _home_grid(self, arrangement, items, search=True):
        """The home's card model for `arrangement` (docs/theme_and_shell_2026-11.md
        §8.10): the Carousel (the home window's, always), the shelf grid or
        the icon grid; `search`, the fullscreen home's, whose search lays
        it out above its line."""
        ws = self.ws
        cls = _HOME_CLASSES.get(arrangement, Carousel)
        g = cls(items, ws.layout, NAMES)
        if search:
            g.searching = self.search_open
            g.query_for = self.search_text
        # The "+ New" card draws the live icon set's plus (iconsets.plus).
        g.icon_spec = ws.icon_spec
        g.cover_for = ws.covers.cover_for
        g.covers = ws.covers
        g.cover_ready = ws.covers.ready_for
        g.tinted_for = ws.covers.tinted
        # The favorite-star badge on the selected card (#105).
        g.favorite_for = ws.carts.is_favorite
        # The crash guard's mark on a Make card it turned off (#160).
        g.broken_for = ws.spine.cart_broken
        g.broken_ids = ws.spine.broken_cart_ids
        g.own_for = ws.carts.is_own
        # Why this console cannot play a card's cart, its words' last.
        g.needs_for = self.cannot_play
        g.plays_for = ws.carts.plays
        g.today_for = ws.notices.today_ymd
        g.theme = getattr(ws, "theme_colors", None)
        return g

    def cannot_play(self, cart):
        """Why this console cannot play `cart`: a `needs` its touches cannot
        meet or a screen smaller than the least it is for, in the words Get Carts lists it with and the refusal's title
        (moy_store_base.needs_why); None when it can. A tap still opens it,
        onto that refusal (`Player.start`)."""
        return _needs_why(cart, _touches(self.ws)) or _screen_why(cart, self.ws.panel_wh)

    def set_home_arrangement(self, arrangement):
        """Show the home as `arrangement` -- "carousel", "grid" or "icons",
        the layout's `home` key (look.apply_layout) -- on the same tab and
        card; as `ws.who`'s own where it has one, whatever the layout says."""
        ws = self.ws
        arrangement = ws.who.arrangement or arrangement
        old = ws.launcher
        if type(old) is _HOME_CLASSES.get(arrangement, Carousel):
            return
        g = self._home_grid(arrangement, old.items)
        g.tab = old.tab
        g.tab_sel = old.tab_sel
        g.sel = old.sel
        g._scroll_to_sel()
        old.release_faces()
        ws.launcher = g
        ws.frame_state.dirty = True

    def set_home_tab(self, tab, grid=None):
        """Switch the home (`grid`, ws.launcher by default) to `tab`, back on
        the card it last had."""
        ws = self.ws
        lw = grid or ws.launcher
        if tab not in HOME_TAB_IDS:
            tab = HOME_TAB_IDS[0]
        if tab == lw.tab:
            return
        sel = lw.selected()
        lw.tab_sel[lw.tab] = sel.get("path") if sel else None
        lw.tab = tab
        lw.set_items(self.launcher_view_items(lw))
        lw.sel = place_of(lw.items, lw.tab_sel.get(tab), 0)
        lw._scroll_to_sel()
        ws.frame_state.dirty = True

    def preset_moved(self):
        """The kids desk turned on or off (or found on at boot): the home in
        its arrangement (`set_home_arrangement`), and every card list read
        again (the Apps tab's apps, Make's)."""
        ws = self.ws
        self.set_home_arrangement(ws.look.home)
        lw = ws.launcher
        lw.set_items(self.launcher_view_items())
        if ws.projects_grid is not None:
            ws.projects_grid.set_items(self.launcher_view_items(ws.projects_grid))
        ws.mark_dirty()

    def step_home_tab(self, d, grid=None):
        """The tab `d` steps from the active one, clamped (the keys' tab row)."""
        ws = self.ws
        grid = grid or ws.launcher
        ids = HOME_TAB_IDS
        i = ids.index(grid.tab) + d if grid.tab in ids else 0
        self.set_home_tab(ids[max(0, min(len(ids) - 1, i))], grid)

    def select_cart(self, cart):
        """Bring `cart` up on the home: the tab whose list holds it, then its
        card. False when no tab holds it."""
        ws = self.ws
        path = cart.get("path") if cart else None
        tabs = [ws.launcher.tab] + [t for t, _l in HOME_TABS
                                      if t != ws.launcher.tab and t != "make"]
        for tab in tabs:
            if place_of(self.launcher_items(ws.carts.all, tab), path, cart=cart) < 0:
                continue
            if tab != ws.launcher.tab or ws.search_query:
                ws.search_query = ""
                self.set_home_tab(tab)
                ws.launcher.set_items(self.launcher_view_items())
            at = place_of(ws.launcher.items, path, cart=cart)
            if at >= 0:
                ws.launcher.sel = at
                return True
        return False

    def home_title(self, grid=None):
        """The bar's title on the home (`grid`, ws.launcher by default): the
        active tab's count."""
        ws = self.ws
        grid = grid or ws.launcher
        n = 0
        for it in grid.items:
            if it.get("path"):
                n += 1
        return tab_count_title(grid.tab, n)

    def search_open(self):
        """Whether the fullscreen home's search is open: a query held or
        being typed."""
        ws = self.ws
        return bool(ws.search_query or ws.search_typing)

    def search_text(self):
        """The home's search query, "" none."""
        return self.ws.search_query

    def open_search(self):
        """Enter the launcher search box (≡ -> SEARCH, #105): capture ASCII
        keystrokes into search_query, filtering the run-grid live. The keyboard
        is in clean ASCII while a query is typed (the home's `typing`) -- plain
        printable range only, so it works on the T-Deck's keyboard with no
        `=[]{}<>%` keys."""
        ws = self.ws
        ws.search_typing = True
        ws.frame_state.dirty = True

    def close_search(self, clear=True):
        """Leave the search box (ENTER/ESC while typing, or the sysmenu CLEAR
        SEARCH toggle). `clear=True` also drops the query and restores the full
        grid; `clear=False` (ENTER) just stops capturing keystrokes, leaving the
        filtered results up for d-pad/trackball browsing."""
        ws = self.ws
        ws.search_typing = False
        if clear:
            ws.search_query = ""
            ws.launcher.set_items(self.launcher_view_items())
        ws.frame_state.dirty = True

    def toggle_search(self):
        """The sysmenu SEARCH row's action: open the box if idle, else close (and
        clear) it -- one control both opens and dismisses search."""
        ws = self.ws
        if ws.search_typing or ws.search_query:
            self.close_search(clear=True)
        else:
            self.open_search()

    def set_search_query(self, q):
        """Replace the search query and re-filter the launcher grid (#105). The
        idle-frame perf floor stays intact: this only runs on a keystroke, never
        per-frame, and an unchanged (empty) query is the byte-identical original
        grid."""
        ws = self.ws
        ws.search_query = q
        ws.launcher.set_items(self.launcher_view_items())
        ws.frame_state.dirty = True

    def _make_items(self, carts):
        """The Make tab's entries: the "+ New" card first (create a game + open
        it), Moy's Jump, the first make (`STARTER`), next to it, then every
        editable cart (wallpapers + built-ins included). The kids desk's
        lists games, and of the rest what the kid made.

        SYSTEM-APP carts are the one exclusion, and it is TEMPORARY (owner call
        2026-07-31). Files/Paint/Calc are not really
        carts: the app is a shell MODULE (runtime/apps/*_app.py, frozen on device),
        and the `.moy` only carries identity, icon art and a few-line fallback
        body for an older shell. Listing them offered a project whose "code" was
        that stub -- editing it changes nothing the kid can see. Hiding them is
        a placeholder for the real fix: #181, "privileged system carts"
        (runtime/shell/system_api.py), where each app becomes a genuine cart running
        under make_system_api and this filter comes back out.

        Deliberately narrow: only carts an app CLAIMS as its identity are hidden
        (the same check the desk icons and launcher dispatch use), so a
        kid-made cart of type "app" -- which no shell app claims -- still shows.
        Note this departs from shell_ux_v1's "everything is editable"; the spec
        line is right again once #181 lands. The achievements process's cart
        is the console's own as well (docs/os_2026-11/processes.md §8)."""
        ws = self.ws
        carts = [c for c in carts if c.get("type") != "theme" and not ws.spine.is_system_app(c)
                 and (c.get("type") not in ws.who.make_apart or ws.carts.is_own(c)
                      or _cl.is_game(c.get("type"), c.get("genre")))]
        first = [c for c in carts if _folder(c) == STARTER]
        return [self.new_card()] + first + [c for c in carts if c not in first]

    def leave_or_home(self, leave):
        """The B-leaves-the-sub-view / HOME-backs-out (`home_key`) shape shared by
        several menu_view input branches (theme/map/music/the default card editor)
        and the block-editor outline: B calls the view's own `leave` callback (it
        differs per view), HOME always goes
        to the HOME key's verb (`home_key`). Verified identical at every call site
        before extracting."""
        ws = self.ws
        i = ws.input
        if i.pressed("b"):
            leave()
        elif i.pressed("home"):
            self.home_key()
