# Map (grep -n a name to jump there):
#   ThemeServer      theme.set*, the verbs that change the look
#   _Store           the (value, err) storage wrappers the storage servers share
#   _Session         the readiness pair and the session of the cart store
#   CartsServer      the cart store: projects, not documents
#   NavServer        where the console goes next
#   WallpaperServer  the desktop backdrop
#   InstallServer    carts from outside: the radio lease, the store, the engine
#   ShellInstall     that server as the shell drives it: pkg, the home's Delete
#   WifiServer       the Wi-Fi station and the radio lease (Settings' panel)
#   BtServer         the Bluetooth keyboard service (Settings' picker)
#   UsbServer        the USB drive that lends the card to a computer
#   ConsoleCalls     the moybyte role: console calls run as the calling process
#   RoleDoor         the ROLE upcall's Python half: a compiled app's call
#   serve_all        register every server on the console's app ABI
"""The console's servers for the app ABI's rows it serves (native/moy_app/
native/os_calls.json's "shell" rows, native/moy_app/README.md): the
verbs whose state is the Python console's -- the look, the live cart list, the
wallpaper cart, the routes, Get Carts' transport. The notify role's rows are
the achievements process's (`"proc:achievements"`), served through its link
(runtime/system/achievements.py's `NotifyRole`). The files
role and the wallpaper's copy are C over the user-files layer
(native/moy_store/moy_ufiles.h) the console binds (`StoreHandle.bind`), and
none of theirs is here.

The Workstation builds one of each and registers it per role
(`app.serve(role, server)`, `serve_all`); an app's role object (native/
moy_app's `Carts`, `Nav`, ...) checks the grant, counts the call and calls
`server.<verb>(grant, *args)`. So every verb here takes the calling grant
first, and the few that need the caller read it from the grant
(`nav.play` returns to the grant's app). A compiled app reaches the same
servers through the ROLE upcall.

Storage verbs answer `(value, err)` and never raise: `err` is None, the
`NO_STORE` singleton, or the failure's text. Each verb is ONE store op, taking
the bus gate around itself (`StoreHandle.call`; on the T-Deck the card shares
the panel's SPI host); a session (`begin`/`end`) is readiness and nothing else
-- it holds no gate, so one left open cannot stop the panel flushing, and the
console ends any left open at the frame's end and at a run's end
(`StoreHandle.end_all`).

A cart crosses the Python binding as the shell's cart dict (the live list's own
entry, which carries its store handle as "h"); the ROLE door names it by its
folder.

A compiled app's call of one of these rows arrives through the kernel's ROLE
upcall (native/moy_kernel/moy_loop.h's moy_loop_role, counted ROLE) as the
table row and its packed arguments (native/moy_app/moy_app.h's field
encoding); `RoleDoor` decodes them, calls the same server and answers what the
door copies back.
"""

import struct

from app_context import NO_STORE
import cart_uses as _uses
from achievements import NotifyRole
from front import FRONT as _FRONT
from front import SHELL as _SHELL
import face_errors
import moybyte as _moybyte

try:
    import moy_log as _L
except ImportError:  # pragma: no cover - an image without the kernel
    _L = None

_SHELL = 1

_COVER_HALF = 2       # cover_cache.HALF: a cover's 64x64 decode


# -- theme ---------------------------------------------------------------------

class ThemeServer:
    """`theme.set` and `set_variant`: the look coordinates its caches, the
    shape and the wallpaper, so the verbs that change it are the
    look's (docs/history/visual_identity_v1.md Section 4.3). The reads are the C token
    table the look writes at every switch (`Appearance.publish`).

    A theme PICKER wants the OTHER themes' tokens too. That is not a role:
    `chrome.theme_names()` (the seeds and the store's packages, which the
    look adopts at every store change) / `THEME_VARIANTS` / `theme_colors()`
    are a pure leaf module an app imports directly, exactly as `ui` is
    imported directly."""

    def __init__(self, ws):
        self.__ws = ws

    def set(self, g, name, variant=None):
        self.__ws.look.set_theme(name, variant=variant)

    def set_variant(self, g, variant):
        self.__ws.look.set_theme_variant(variant)

    def change(self, g, kind, value=None):
        """A change to the theme (`Appearance.change`), landing in `custom`:
        `accent` an accent's A, `tint` a tint's name, `wallpaper` an id,
        `frame` a WINDOW STYLE preset, `font` a FONT preset and `code_font`
        a CODE FONT preset by name (`Appearance.FRAMES`, `FONTS`,
        `CODE_FONTS`); None the source's own. 0, else the refusal."""
        look = self.__ws.look
        return look.change(kind, look.preset(kind, value))

    def choices(self, g):
        """What the Appearance rows show (`Appearance.choices`)."""
        return self.__ws.look.choices()

    def names(self, g, cap=None):
        """The installed themes' names (`themes()`): a list, or for the door,
        which names its room, each NUL-ended."""
        import chrome
        if cap is None:
            return list(chrome.theme_names())
        d = "".join(n + "\0" for n in chrome.theme_names()).encode("utf-8")
        return _DOOR_FULL if len(d) > cap else d

    def set_chrome_scale(self, g, scale):
        """CHROME SIZE: live and persisted; not a change to the theme."""
        self.__ws.look.set_chrome_scale(scale)

    def set_pointer(self, g, family, large):
        """POINTER and its size: a family ("" the theme's own) and Large,
        live and persisted; not a change to the theme."""
        self.__ws.look.set_pointer(family)
        self.__ws.look.set_pointer_size(large)

    def edit_file(self, g):
        """Edit theme…: the active theme in the Editor's theme mode
        (`Appearance.edit_file`). True when it opened."""
        return self.__ws.look.edit_file()

    def name_custom(self, g, name, replace=False):
        """NAME…: `custom` renamed to `name`, a theme of its own
        (`Appearance.name_custom`). None, else why not."""
        return self.__ws.look.name_custom(name, bool(replace))

    def name_check(self, g, name):
        """Why `name` cannot be custom's name, else None
        (`Appearance.name_check`)."""
        return self.__ws.look.name_check(name)



# -- the storage servers' shared machinery --------------------------------------

class _Store:
    """The readiness pair, the session and the `(value, err)` wrappers the
    storage servers share: ONE store op per verb inside the one try/except, so
    nothing here raises. The shell's `StoreHandle` (runtime/shell/system_store.py)
    is the guard, read per call."""

    def __init__(self, ws):
        self._ws = ws
        self._h = ws.store

    def _op(self, fn):
        try:
            return (self._h.call(fn), None)
        except Exception as exc:  # noqa: BLE001 -- surface, never crash the shell
            return (None, str(exc))

    def _read(self, fn):
        if not self._h.ready():
            return (None, NO_STORE)
        return self._op(fn)

    def _write(self, fn):
        if not self._h.writable():
            return (None, NO_STORE)
        return self._op(fn)

    def _codec(self):
        """The cart-store module (`moy_carts`), whose codecs are pure
        functions, or None where no store is wired."""
        return self._ws.carts_store


class _Session(_Store):
    """The readiness pair and the session of the role an app walks the cart
    store with (`carts`; the files role's are C, the same rules)."""

    def readable(self, g):
        """A store exists to READ from."""
        return self._h.ready()

    def ready(self, g):
        """A store exists AND writes are enabled."""
        return self._h.writable()

    def begin(self, g):
        """Open a session: `(True, None)`, or `(None, NO_STORE)` with no
        writable store. It holds no gate; `end` closes it, and the console ends
        any left open at the frame's end and at a run's end."""
        if not self._h.writable():
            return (None, NO_STORE)
        self._h.begin()
        return (True, None)

    def end(self, g):
        self._h.end()


# -- the cart store ------------------------------------------------------------

def _app_perms():
    """The permission table's module (`app_perms`), imported at the call."""
    import app_perms
    return app_perms


def _catalogue():
    """The store's cart interface (`moy_catalogue`), imported at the call."""
    import moy_catalogue
    return moy_catalogue


class CartsServer(_Session):
    """The CART store -- projects, not documents: a cart is executable
    content, so authoring one is a role of its own. Storybook is the one
    shipped author; Paint and Files copy pictures into a project's images."""

    def all(self, g):
        """Every scanned cart (the FULL list, not the launcher run-grid)."""
        return self._ws.carts.all

    def can_journal(self, g):
        """True when there is a store to journal into (#111)."""
        return self._codec() is not None

    def slug(self, g, text):
        store = self._codec()
        return store.slug(text) if store is not None else text

    def create(self, g, title, src=None, type=None):
        """A new cart in the store: `(cart, err)`. The live list is not
        changed until `rescan`."""
        root = self._ws.carts_root
        got = self._write(lambda: _catalogue().create(title, root, src=src,
                                                      type=type))
        _app_perms().made_here(self._ws, got[0])
        return got

    def journal(self, g, cart, main, src, grad=0):
        """Append `src` to `cart`'s undo journal for its file `main` (#111),
        flipping its manifest's graduation to `grad`."""
        h = cart.get("h") if cart else None
        if not h:
            return (None, "NO CART")
        store = _catalogue()

        def write():
            store.journal_base(h, (main,))
            return store.journal_append(h, main, src, grad=grad)
        return self._write(write)

    def rescan(self, g):
        """Re-read the store and adopt it as the live cart list."""
        self._ws.carts.rescan()

    def hydrate(self, g, cart):
        """Load a slimmed cart's full payloads back IN PLACE (#66)."""
        return self._ws.carts.rehydrate(cart)

    def images(self, g, cart):
        """The cart's image assets by name."""
        ws = self._ws
        path = cart.get("path") if isinstance(cart, dict) else cart
        return self._read(lambda: ws.carts_store.load_images(path))

    def save_image(self, g, cart, name, blob):
        ws = self._ws
        return self._write(lambda: ws.carts_store.save_image(cart, name, blob))

    def encode_image(self, g, w, h, indices):
        """The .moyimg encoder, mirrored from `files`: Storybook puts a
        painting on a page without the user-files store."""
        store = self._codec()
        return store.encode_moyimg(w, h, indices) if store is not None else None


# -- navigation ------------------------------------------------------------------

class NavServer:
    """Where the console goes next. `open_app` is the app-to-app seam,
    resolved by registered id, so an app never holds another app's class.

    Every verb that changes what is on screen passes the front's gate
    (runtime/system/front.py) for its caller, the run whose grant `g` is
    (`Procs.pid_of`; a shell app's grant is the shell's): a run in the
    background without `front` gets a notification that goes there when
    the user opens it, and the verb answers False."""

    def __init__(self, ws):
        self.__ws = ws

    def _go(self, g, what, then):
        return _FRONT.take(self.__ws.procs.pid_of(g), what, then)

    def _beside(self, g, c):
        """Cart `c` opened beside the run that asked, to which it ends."""
        ws = self.__ws
        by = ws.procs.who(ws.procs.pid_of(g))[1]
        ws.notices.open_beside(c)
        if ws.procs.handheld() and by and by.get("type") == "app" and by.get("path") != c.get("path"):
            ws.procs.back = by if (ws.cart or {}).get("path") == c.get("path") else None
        return True

    def open_app(self, g, app_id, cart=None):
        """Spawn the registered app `app_id`, or run the installed app or
        game whose folder it names (`Home.installed`), the run that asked put
        aside as any other is; "console" is Settings, over the run, which
        goes on where it was when Settings is left. False when this build does
        not carry it or no cart carries its identity."""
        ws = self.__ws
        if app_id == "console":
            return self._go(g, "Wants to open Settings", lambda: ws.open_settings() or True)
        if app_id == "appearance":
            return self._go(g, "Wants to open Theme and wallpaper", lambda: ws.open_appearance() or True)
        app = ws.app(app_id)
        if app is None:
            c = ws.home.installed_cart(app_id)
            if c is None:
                return False
            return self._go(g, "Wants to open " + str(c.get("title") or app_id),
                            lambda: self._beside(g, c))
        title = ws.spine.app_title(app.id) or app.id

        def then():
            if ws.procs.pid_of(g) == _SHELL:
                return bool(ws.spine.open_app(app, cart))
            by = ws.procs.who(ws.procs.pid_of(g))[1]
            ws.notices.put_aside()              # a cart's own run waits, as under a game
            if not ws.spine.open_app(app, cart):
                return False
            if ws.procs.handheld() and by and by.get("type") == "app":
                ws.procs.back = by
            return True
        return self._go(g, "Wants to open " + str(title), then)

    def is_system_app(self, g, cart):
        """True when a registered app's identity claims `cart` -- what keeps
        app carts out of project lists."""
        return self.__ws.spine.is_system_app(cart)

    def projects(self, g):
        """The editable PROJECTS: every scanned cart a system app does not
        claim, the home's Make roster, but a theme package (the Appearance
        app's, never the Editor's). Navigation and not `carts`:
        a list of places to GO is not permission to author one."""
        ws = self.__ws
        return [c for c in ws.carts.all
                if c.get("type") != "theme" and not ws.spine.is_system_app(c)]

    def edit(self, g, cart, tab=None):
        """Open `cart` in the project EDITOR, optionally on one tab. False when
        there is nothing to edit. Leaving the Editor comes back to the app
        that opened it (`Spine._go_home_or_back`)."""
        ws = self.__ws
        if cart is None:
            return False

        def then():
            ws.spine.note_app_caller()
            ws.open_in_editor(cart)
            if ws.run.project is None or ws.run.project.cart is not ws.carts.one(cart):
                return False
            if tab:
                ws.text.set_menu_view(tab)
            return True
        return self._go(g, "Wants to edit " + str(cart.get("title") or "a cart"), then)

    def open_image(self, g, name, kind=None, cart=None):
        """Open a PICTURE in Paint: a gallery drawing, or a cart's OWN image
        (`cart` given). False when the build carries no Paint."""
        ws = self.__ws
        return self._go(g, "Wants to open " + str(name) + " in Paint",
                        lambda: ws.open_image(name, kind, cart))

    def open_text(self, g, name, kind=None, mode=None):
        """Open a user-files TEXT document in the console's text app, in
        `mode`. False when the build carries no text app."""
        ws = self.__ws
        return self._go(g, "Wants to open " + str(name),
                        lambda: ws.open_text_cart(name, kind, mode))

    def edit_file(self, g, cart, name, mode=None):
        """Open one of `cart`'s OWN files in the editor, through that
        project's Editor, so the return re-reads the folder."""
        ws = self.__ws
        if cart is None:
            return False

        def then():
            ws.spine.note_app_caller()
            return bool(ws.open_project_file(cart, name, mode))
        return self._go(g, "Wants to edit " + str(name), then)

    def play(self, g, cart):
        """Open `cart` as a workspace and RUN it, returning to the calling
        grant's app on exit (home when the grant is no registered app). A
        cart a registered app claims opens that app, as the launcher's tap
        does (`Workstation.open`): its folder's main.py is the stub an older
        console runs. A cart that is used and not run (runtime/shell/cart_uses.py)
        is put in use, the calling app staying in front."""
        ws = self.__ws
        app = ws.spine.app_of(cart)
        if app is not None:
            return self._go(g, "Wants to open " + str(cart.get("title")),
                            lambda: bool(ws.spine.open_app(app, cart)))
        if _uses.used(cart):
            return self._go(g, "Wants to use " + str(cart.get("title") or "a cart"),
                            lambda: _uses.use(ws, cart))
        caller = ws.app(ws.app_abi.grant_id(g))
        if caller is None:
            caller = ws.launcher_layer

        def go():
            ws.open_workspace(cart)
            ws.spine.play(caller)

        def then():
            if not ws.notices.ask_first(cart, go):
                go()
        self._go(g, "Wants to play " + str((cart or {}).get("title") or "a cart"), then)

    def run_script(self, g, kind, name):
        """RUN a vault SCRIPT (a bare `.py`/`.lua` file): `(ok, why)`."""
        ws = self.__ws
        got = self._go(g, "Wants to run " + str(name), lambda: ws.run_script(kind, name))
        return got if isinstance(got, tuple) else (got, None)

    def cover(self, g, cart):
        """`cart`'s cover decoded at its half (64x64), what a list row draws
        scaled to its picture (Files' projects): None for a cart with no
        cover, False while its decode is in flight (the shell's cover cache,
        runtime/shell/cover_cache.py, lands it over frames: ask again)."""
        covers = getattr(self.__ws, "covers", None)
        if covers is None:
            return None
        img = covers.cover_for(cart, _COVER_HALF)
        if img is None and not covers.none_for(cart):
            return False
        return img

    def cover_gen(self, g):
        """A number that moves whenever what `cover` answers may have: a
        cover landed, or the cache let one go."""
        covers = getattr(self.__ws, "covers", None)
        return 0 if covers is None else covers.gen

    def in_use(self, g, cart):
        """What `play` does with `cart`: None, it is run; False, it is put in
        use; True, it is in use now."""
        return _uses.in_use(self.__ws, cart)


# -- the desktop backdrop ----------------------------------------------------------

class WallpaperServer(_Store):
    """The desktop backdrop (#28): the theme's wallpaper (D6) and the
    wallpaper carts. Its copy (`artwork.moyimg`, which Paint's and Files'
    WALL write, and which a My Art pick copies into the theme) is the role's
    C rows; the thumbnail is Paint's decode of it (`wallpaper.thumbnail`),
    keyed on the copy's generation (`app.copy_gen`)."""

    def current(self, g):
        """The wallpaper in force: a cart's id, My Art's for the theme's
        picture, or None for the theme's `desktop` fill."""
        return self._ws.look.wallpaper_id

    def carts(self, g):
        """The wallpaper-type carts available as backdrops."""
        return self._ws.look.wallpaper_carts()

    def id_for(self, g, cart):
        return self._ws.look.wp_id_for(cart)

    def title(self, g, wp_id):
        """The title of wallpaper `wp_id`'s cart, or None (NONE, or no cart)."""
        cart = self._ws.look.wp_cart_by_id(wp_id)
        return cart.get("title") if cart else None

    def select(self, g, wp_id=None):
        """Pick wallpaper `wp_id` (None: NONE): a change to the theme, landing
        in `custom` (`Appearance.change`)."""
        self._ws.look.select_wallpaper(wp_id)

    def preview(self, g, cv, rect, dt):
        """Composite the live backdrop into `rect` (the Appearance preview)."""
        self._ws.wallpaper.draw_preview(cv, rect, dt)

    def backdrop(self, g, cv, w, h):
        """The theme's backdrop over `cv`, a card's layer of w x h, whatever
        wallpaper lies on the desk."""
        self._ws.wallpaper.backdrop_still(cv, w, h)

    def thumbnail(self, g, w, h):
        """My Art's copy as a `w` x `h` bitmap, or None: the backdrop's
        decode, scaled once per size."""
        art = getattr(self._ws, "artwork", None)
        return art.thumbnail(w, h) if art is not None else None


# -- the cart installer --------------------------------------------------------------

class _AsShell:
    """The http device API's requests made as the shell (pid 1, never
    gated): the installer is the system's, whichever app drives it, and
    closes what it opens itself."""

    def __init__(self, face, log):
        self._face = face
        self._log = log
        self.CAP_MAX = face.CAP_MAX

    def _as_shell(self, fn, *a):
        L = self._log
        if L is None:
            return fn(*a)
        was = L.current()
        L.current(1)
        try:
            return fn(*a)
        finally:
            L.current(was)

    def get(self, url, cap):
        return self._as_shell(self._face.get, url, cap)

    def stream(self, url, window, start=0):
        return self._as_shell(self._face.stream, url, window, start)


def _http_worker():
    """The http device API where its https verifies (the boards), else None
    (the host's transport fetches over plain TCP)."""
    import devices
    try:
        f = devices.api("http")
        return _AsShell(f, devices._L) if f is not None and f.tls() else None
    except Exception:  # noqa: BLE001 -- a console that cannot say has none
        return None


class InstallServer:
    """Carts from outside (#124): the network a store fetches with, the radio
    lease it fetches under, the store it installs into and the engine's
    sizing. `runtime/carts/cart_index.py` does the installing; Get Carts and the
    shell's `pkg` (runtime/shell/pkg.py) drive it.
    Its verbs raise: the installer turns every failure into a screen of its
    own. Never a cart's (no permission maps to it)."""

    def __init__(self, ws):
        self.__ws = ws
        self.__store = ws.store
        self.__net = self.__wrapped = None

    def net(self, g):
        """The transport (`online()`, `open(url)`), or None: where the http
        device API verifies https (the boards), its documents and downloads
        up to the worker's cap are the worker's, off the VM's thread
        (cart_index.Worker), for Get Carts and `pkg` alike."""
        net = self.__ws.cart_net
        if net is not self.__net:
            self.__net = net
            http = _http_worker() if net is not None else None
            if http is None:
                self.__wrapped = net
            else:
                from cart_index import Worker
                self.__wrapped = Worker(net, http)
        return self.__wrapped

    def home(self, g):
        """Where this console's carts are got instead, when not here: "board"
        on a page a console serves, "headless" on one a console with no screen
        serves, else None."""
        return self.__ws.cart_home

    def board(self, g):
        """The console that serves this page, where it answers /official:
        asked to install and remove carts in its own store (`BoardCarts`),
        or None."""
        return self.__ws.cart_board

    def keep(self, g):
        """The store of record's keeper where the files an install writes are
        not it (the browser's OPFS), else None."""
        return self.__ws.cart_keep

    def own(self, g):
        """The index this console's own release publishes beside its
        firmware (the browser console add-on's), or None."""
        return self.__ws.cart_own

    def locked(self, g):
        """Whether the console has a password (`passwd`), which accepting an
        unreviewed Python cart's warning takes (runtime/shell/pkg.py's
        `gated`); on a page a console with no screen serves, whether that
        console has one (it checks the password itself)."""
        board = self.__ws.cart_board
        if board is not None:
            return bool(getattr(board, "locked", False))
        import ssh_service
        return ssh_service.is_set(self.__ws)

    def unlock(self, g, password):
        """Whether `password` is the console's (`locked`'s)."""
        import ssh_service
        return ssh_service.is_password(self.__ws, password)

    def can_pick(self, g):
        """True where the player can hand this console a file of their own."""
        return self.__ws.cart_pick is not None

    def pick(self, g, name, size, host):
        """Ask the player for their own copy of `name`: a handle whose
        `poll()` is None until they answer, then ("file", path) or ("cancel",);
        `close()` takes the question away. None where nothing can ask."""
        ask = self.__ws.cart_pick
        return None if ask is None else ask(name, size, host)

    def hold(self, g):
        """Take the radio under the "carts" lease. True when it came up."""
        return self.__ws.spine.wifi_hold("carts")

    def release(self, g):
        self.__ws.spine.wifi_release("carts")

    def root(self, g):
        return self.__ws.carts_root

    def writable(self, g):
        return self.__store.writable()

    def op(self, g, fn):
        """`fn()` as ONE store op, inside the bus gate (on the T-Deck the card
        shares the panel's SPI host): the installer's unit of work -- a buffer
        written, a file ended, the staging swapped -- never a whole install."""
        return self.__store.call(fn)

    def rescan(self, g, folder=None):
        """Re-read the cart folder `folder` (its name, or its path), so the
        shelf shows what came or went there -- one entry's read, never a scan
        of the store; with no folder, the whole store."""
        ws = self.__ws
        if folder is None:
            ws.carts.rescan()
        else:
            name = folder.replace("\\", "/").rsplit("/", 1)[-1]
            ws.carts.rescan([_catalogue().cart_path(ws.carts_root, name)])

    def wifi(self, g):
        """Open the Wi-Fi page: Settings' WIFI panel, on the desk its popover
        (`Workstation.open_wifi_panel`); leaving the panel comes back to the
        app on top, out of Settings."""
        ws = self.__ws
        top = ws.wm.top_kind()
        ws.open_wifi_panel()
        if not ws.wm.desk_open():
            ws.settings_layer.back_to = top

    def wifi_open(self, g):
        """True while that page is open: Settings' WIFI panel on screen, or
        the desk's Wi-Fi popover."""
        ws = self.__ws
        m = getattr(ws, "sysmenu", None)
        if m is not None and m.open and m.widget == "wifi":
            return True
        return bool(ws.wm.top_is(ws.SETTINGS) and ws.settings_layer.showing("wifi"))

    def consent(self, g):
        """The console's consent records (`app_perms.Consent`): what the
        install prompt asked and the user allowed, per app id."""
        return self.__ws.consent

    def free(self, g):
        """`(free bytes, block size, the bytes a restart adds, the store's
        whole size)` of the store the carts live on (code_area.restart_gives),
        or None; the keeper's answer, the first two, where there is one."""
        keep = self.__ws.cart_keep
        if keep is not None:
            return keep.free()
        try:
            import os
            st = self.__store.call(lambda: os.statvfs(self.__ws.carts_root))
        except (ImportError, OSError, AttributeError, TypeError):
            return None
        from code_area import restart_gives
        return st[0] * st[4], st[0], restart_gives(st[2], st[0]), st[0] * st[2]

    def find(self, g, folder):
        """The scanned cart whose `.moy` folder is `folder`, or None."""
        tail = "/" + folder
        for c in self.__ws.carts.all:
            if str(c.get("path") or "").replace("\\", "/").endswith(tail):
                return c
        return None

    def runtimes(self, g):
        """The cart runtimes this build carries ("lua", "wasm")."""
        return tuple(self.__ws.runtimes)

    def touches(self, g):
        """How many touches at once this console reads, None with no
        pointer (player_fit.touches): what a cart's `needs` is held to."""
        from player_fit import touches
        return touches(self.__ws)

    def screen(self, g):
        """This console's screen, (w, h) in pixels as it stands: what the
        least screen a cart is for (`moybyte.min_screen`) is held to. The
        glass's, whichever window asks: a windowed app's canvas is its own.
        On a page a console with a screen serves, that console's: it is where
        the carts go."""
        board = self.__ws.cart_board
        return getattr(board, "glass", None) or self.__ws.panel_wh

    def fit(self, g, runtime, pages, module_len, interp):
        """`(need, have)` for a cart of `runtime` declaring `pages` of memory
        whose module is `module_len` bytes, by the engine's own sizing and
        its own answer to what that load can count on, or None when the
        runtime cannot say. A module is sized in the shape an install gives
        it (`install_shape`: in place from the code area on a console that
        runs modules from it), not as a copy in PSRAM."""
        rt = self.__ws.runtimes.get(runtime)
        of = getattr(rt, "footprint_of", None)
        mem = getattr(rt, "memory_of", None)
        if of is None or mem is None or not pages:
            return None
        shape = getattr(rt, "install_shape", None)
        if not interp and shape is not None:
            interp = shape()
        try:
            need = of(pages, module_len, interp)
            return None if need is None else (need, mem(pages, module_len, interp))
        except Exception:  # noqa: BLE001 -- a report is advisory
            return None

    def memory(self, g):
        """`(free, largest block)` of the memory a compiled cart loads into,
        or None where no engine says."""
        mem = getattr(self.__ws.runtimes.get("wasm"), "memory", None)
        if mem is None:
            return None
        try:
            return mem()
        except Exception:  # noqa: BLE001
            return None

    def chip(self, g):
        """`(chip, compiled-code format)` of this console's compiled tier, or
        `(None, None)` where there is none (the host)."""
        try:
            import moy_wasm
            return moy_wasm.CHIP, moy_wasm.FORMAT
        except (ImportError, AttributeError):
            return None, None


class ShellInstall:
    """The install role's server as the shell drives it, its grant argument
    bound: the object Get Carts holds as `ctx.install`, and `carts()`, the
    shelf, which Get Carts reads through its carts role. The shell's `pkg`
    and the home's Delete (`CartManager.delete`) step `pkg.removed` over
    one."""

    def __init__(self, ws):
        self._s = InstallServer(ws)
        self._ws = ws

    def carts(self):
        return self._ws.carts.all

    def removed(self, folder):
        """The browser console's Get Carts' Remove (web_addon.OfficialCarts):
        the shell's own removal, as `pkg remove` steps it."""
        import pkg
        return pkg.removed(self, folder)

    def __getattr__(self, name):
        fn = getattr(self._s, name)
        return lambda *a: fn(None, *a)


# -- Settings' radios and the card lent over USB ---------------------------------

class WifiServer:
    """The Wi-Fi station and the radio lease: Settings' Wi-Fi panel scans,
    joins and forgets through the station (`ws.wifi`, the service each head
    injects, or None), and holds the radio while it shows, under the grant's
    app id (`ConsoleSpine.wifi_hold`)."""

    def __init__(self, ws):
        self.__ws = ws

    def hold(self, g):
        ws = self.__ws
        return ws.spine.wifi_hold(ws.app_abi.grant_id(g))

    def release(self, g):
        ws = self.__ws
        ws.spine.wifi_release(ws.app_abi.grant_id(g))

    def station(self, g):
        return self.__ws.wifi


class BtServer:
    """The Bluetooth keyboard service a picker drives, or None. Two shapes,
    because the boards differ: on the touch-only boards (P4, Guition) a paired
    keyboard is the only one, so it is `ws.keyboard` and the capability rides
    the keyboard itself; the T-Deck has its own keyboard over I2C and the
    Bluetooth one hangs off `ws.ble_keyboard`, both writing into the same
    InputState. `settings_capable` is what picks."""

    def __init__(self, ws):
        self.__ws = ws

    def keyboard(self, g):
        ws = self.__ws
        for svc in (getattr(ws, "ble_keyboard", None), getattr(ws, "keyboard", None)):
            if getattr(svc, "settings_capable", False):
                return svc
        return None


class UsbServer:
    """The USB drive (runtime/system/usb_drive.py), or None on a board with
    none: the card lent to a computer, the store closed while it is. Each
    verb answers None on a console with no drive."""

    def __init__(self, ws):
        self.__ws = ws

    def drive(self, g):
        return self.__ws.usb_drive

    def turn_on(self, g):
        ws = self.__ws
        d = ws.usb_drive
        return None if d is None else d.turn_on(ws)

    def turn_off(self, g):
        ws = self.__ws
        d = ws.usb_drive
        return None if d is None else d.turn_off(ws)

    def poll(self, g):
        """The drive's state, a computer's take or release of the card
        applied (`UsbDrive.poll`)."""
        ws = self.__ws
        d = ws.usb_drive
        return None if d is None else d.poll(ws)


# -- the console calls --------------------------------------------------------

class ConsoleCalls:
    """The `moybyte` role's rows (native/os_calls.json's "call" server, and
    the kernel's and Python's rows a compiled app imports): the console
    calls a program makes on any tier, each the `moybyte` module's function
    run as the process whose grant `g` is (`Procs.pid_of`), so the
    permission each names (the front's gate) is that process's. Every grant holds the role; a grant no process claims
    is answered STALE.

    A compiled app's messages are its process's own event queue
    (native/moy_kernel/moy_evq.h), opened for it at its launch
    (moybyte._compiled_events) as a native service's is (no Python wake
    serves it). Its `send`, `recv`, `on`, `log`, timers, alarms,
    notifications and badges are no console call: native/moy_app's C rows
    serve them on the caller's own task (moy_app.c, send_row, at_row,
    note_row)."""

    def __init__(self, ws):
        self.__ws = ws

    def _as(self, g, fn, *args):
        pid = self.__ws.procs.pid_of(g)
        was = _L.current() if _L is not None else None
        if _L is not None:
            _L.current(pid if pid is not None else 0)
        try:
            return fn(*args)
        finally:
            if _L is not None:
                _L.current(was)

    def open_with(self, g, item, choose):
        return self._as(g, _moybyte.open_with, item, bool(choose))

    def share(self, g, data, mime):
        return self._as(g, _moybyte.share, bytes(data), mime)

    def pick(self, g, mime, mode=None):
        return self._as(g, _moybyte.pick, mime, mode or "r")

    def service_start(self, g):
        return self._service(g, _moybyte.service_start)

    def service_stop(self, g):
        return self._service(g, _moybyte.service_stop)

    def service_running(self, g):
        return self._service(g, _moybyte.service_running)

    def _service(self, g, fn):
        if self.__ws.procs.pid_of(g) is None:
            return _DOOR_STALE
        return self._as(g, fn)

    def name(self, g, cap):
        d = str(self._as(g, _moybyte.name) or "").encode("utf-8")
        return _DOOR_FULL if len(d) > cap else d

    def clock(self, g, local):
        t = _moybyte.clock(bool(local))
        return _DOOR_ABSENT if t is None else t

    def idle(self, g):
        n = _moybyte.idle()
        return _DOOR_ABSENT if n is None else n

    def front(self, g):
        if self.__ws.procs.pid_of(g) is None:
            return _DOOR_STALE
        return int(bool(self._as(g, _moybyte.front)))

    def installed(self, g, cap):
        def lines():                    # a compiled program's: a line each, tabs between
            rows = _moybyte.installed()
            return rows and "\n".join(["\t".join((r["id"], r["kind"], r["name"])) for r in rows])
        return self._shelf(g, cap, lines)

    def cover(self, g, name, cap):
        return self._shelf(g, cap, _moybyte.cover, name)

    def _shelf(self, g, cap, fn, *args):
        try:
            got = self._as(g, fn, *args)
        except OSError:                 # without the permission
            return -face_errors.DENIED
        if got is None:
            return _DOOR_ABSENT
        d = got.encode("utf-8") if isinstance(got, str) else got
        return _DOOR_FULL if len(d) > cap else d

    def sun(self, g, cap):
        day = _moybyte.sun()
        if day is None:
            return _DOOR_ABSENT
        return _DOOR_FULL if cap < 8 else struct.pack("<ii", *day)

    def lit(self, g):
        return int(_moybyte.lit())

    def key_make(self, g, name, cap):
        return self._key(g, cap, _moybyte.key_make, name)

    def key_public(self, g, name, cap):
        return self._key(g, cap, _moybyte.key_public, name)

    def key_shared(self, g, name, peer, cap):
        return self._key(g, cap, _moybyte.key_shared, name, peer)

    def secret_set(self, g, name, address, header):
        return self._secret(g, _moybyte.secret_set, name, address, header)

    def secret_has(self, g, name):
        return self._secret(g, _moybyte.secret_has, name)

    def _secret(self, g, fn, *args):
        try:
            got = self._as(g, fn, *args)
        except ValueError:
            return _DOOR_BAD
        except OSError as e:
            return _DOOR_FULL if e.args[0] == 28 else -face_errors.IO
        return _DOOR_ABSENT if got is None else int(got)

    def _key(self, g, cap, fn, *args):
        try:
            hexes = self._as(g, fn, *args)
        except ValueError:
            return _DOOR_BAD
        if hexes is None:
            return _DOOR_ABSENT
        return _DOOR_FULL if len(hexes) > cap else hexes

    def lobby(self, g):
        return int(bool(self._as(g, _moybyte.lobby)))

    def menuitem(self, g, index, label=None):
        return int(bool(self._as(g, _moybyte._menuitem, index, label)))

    def match_digest(self, g, ticks, digest):
        return int(bool(self._as(g, _moybyte.match_digest, ticks, digest)))

    def item_read(self, g, h, cap):
        it = _moybyte._ITEMS.get(self.__ws.procs.pid_of(g), {}).get(h)
        if it is None:
            return _DOOR_ABSENT
        d = it.read()
        if d is None:
            return _DOOR_ABSENT
        d = d.encode("utf-8") if isinstance(d, str) else bytes(d)
        return _DOOR_FULL if len(d) > cap else d

    def item_write(self, g, h, data):
        it = _moybyte._ITEMS.get(self.__ws.procs.pid_of(g), {}).get(h)
        if it is None:
            return _DOOR_ABSENT
        return bool(it.write(bytes(data)))

    # The device handles (runtime/system/dev_handles.py): each run as the
    # process, whose permissions the lease or the device checks.
    def _dev(self, g, fn, *args):
        pid = self.__ws.procs.pid_of(g)
        if pid is None or pid <= _SHELL:
            return _DOOR_STALE
        return self._as(g, getattr(_dev_handles(), fn), pid, *args)

    def dev_open(self, g, name, cfg=None):
        return self._dev(g, "open", name, cfg or "")

    def dev_close(self, g, h):
        return self._dev(g, "close", h)

    def dev_read(self, g, h, cap):
        return self._dev(g, "read", h, cap)

    def dev_write(self, g, h, data):
        return self._dev(g, "write", h, data)

    def dev_xfer(self, g, h, data, cap):
        return self._dev(g, "xfer", h, data, cap)

    def dev_set(self, g, h, cfg):
        return self._dev(g, "set", h, cfg)

    def dev_get(self, g, h, what, cap):
        n = self._dev(g, "number", h, what)
        return n if isinstance(n, int) or len(n) <= cap else _DOOR_FULL

    # The status items (runtime/system/status_items.py): a compiled
    # program's item is an icon in a state, a slot of the kernel's table its
    # C rows write on its own task (native/moy_app/moy_app.c, status_row),
    # and the panel it describes here, which the shell draws; a press reaches
    # it as the system's message STATUS, one name of the MOY_EVQ_LISTEN it
    # listens on, taken at its first panel.
    def status_panel(self, g, h, rows=None):
        pid = self.__ws.procs.pid_of(g)
        if pid is None or pid <= _SHELL:
            return _DOOR_STALE
        return _moybyte.panel_of(pid, h, rows)


def _dev_handles():
    import dev_handles
    return dev_handles


# -- the ROLE door ----------------------------------------------------------------

# moy_app.h's codes the door answers with, negated.
_DOOR_STALE, _DOOR_FULL, _DOOR_BAD, _DOOR_ABSENT = (
    -face_errors.STALE, -face_errors.FULL, -face_errors.BAD, -face_errors.ABSENT)
# The row the C shell's crossings take (native/moy_sh/moy_sh_board.h's
# MOY_SH_DOOR, runtime/shell/sh_door.py).
SH_DOOR = 0x7368

# The shell rows whose arguments and answers are numbers and text, by the
# arguments each takes in the door's fields: `s` text, `o` text where empty is
# None, `i` a number, `c` a cart named by its folder, `b` bytes. A shell row
# not here (an object, a callable, the cart store's and the installer's)
# answers BAD.
# GENERATED by tools/gen_os_table.py from native/os_calls.json. Do not edit.
DOOR_ARGS = {
    "theme.set": "so",
    "theme.set_variant": "s",
    "theme.names": "i",
    "theme.edit_file": "",
    "nav.open_app": "s",
    "nav.is_system_app": "c",
    "nav.projects": "",
    "nav.edit": "co",
    "nav.open_image": "so",
    "nav.open_text": "soo",
    "nav.edit_file": "cso",
    "nav.play": "c",
    "nav.run_script": "ss",
    "wallpaper.current": "",
    "wallpaper.carts": "",
    "wallpaper.id_for": "c",
    "wallpaper.title": "s",
    "wallpaper.select": "o",
    "moybyte.open_with": "si",
    "moybyte.share": "bs",
    "moybyte.pick": "so",
    "moybyte.item_read": "ii",
    "moybyte.item_write": "ib",
    "moybyte.service_start": "",
    "moybyte.service_stop": "",
    "moybyte.service_running": "",
    "moybyte.dev_open": "so",
    "moybyte.dev_close": "i",
    "moybyte.dev_read": "ii",
    "moybyte.dev_write": "ib",
    "moybyte.dev_xfer": "ibi",
    "moybyte.dev_set": "is",
    "moybyte.dev_get": "isi",
    "moybyte.status_panel": "io",
    "moybyte.name": "i",
    "moybyte.key_make": "si",
    "moybyte.key_public": "si",
    "moybyte.key_shared": "ssi",
    "moybyte.secret_set": "ssb",
    "moybyte.secret_has": "s",
    "moybyte.lit": "",
    "moybyte.installed": "i",
    "moybyte.cover": "si",
    "moybyte.idle": "",
    "moybyte.front": "",
    "moybyte.sun": "i",
    "moybyte.clock": "i",
    "moybyte.lobby": "",
    "moybyte.menuitem": "io",
    "moybyte.match_digest": "ii",
}
# END GENERATED


def _fields(b):
    """The packed fields: each a little-endian uint32 length and its bytes."""
    out, at = [], 0
    while at < len(b):
        if len(b) - at < 4:
            raise ValueError("a torn field")
        n = b[at] | b[at + 1] << 8 | b[at + 2] << 16 | b[at + 3] << 24
        at += 4
        if n > len(b) - at:
            raise ValueError("a torn field")
        out.append(bytes(b[at:at + n]))
        at += n
    return out


def _folder(cart):
    """A cart as the door names it: its folder, or a built-in's title."""
    path = cart.get("path")
    if not path:
        return cart.get("title") or ""
    path = path.rstrip("/")
    return path[path.rfind("/") + 1:]


def _answer(v):
    """A server's answer as the door hands it back: a number as it is, text
    and bytes as they are, a cart as its folder, a list as its items each
    NUL-terminated."""
    if v is None or isinstance(v, (bool, int, str, bytes)):
        return v
    if isinstance(v, dict):
        return _folder(v)
    out = []
    for x in v:
        out.append((_folder(x) if isinstance(x, dict) else str(x)) + "\0")
    return "".join(out)


class RoleDoor:
    """The ROLE upcall's Python half: `door(grant, row, args)` for table row
    `row` (the role table's index, native/os_calls.json), registered with the kernel's
    loop (`moy_loop.role`). C has checked the grant holds the row's role."""

    def __init__(self, ws, servers, table):
        self._ws = ws
        self._servers = servers
        self._table = table
        self._sh = None

    def _cart(self, folder):
        for c in self._ws.carts.all:
            if _folder(c) == folder:
                return c
        return None

    def __call__(self, g, row, args):
        if row == SH_DOOR:
            if self._sh is None:
                from sh_door import ShellDoor
                self._sh = ShellDoor(self._ws)
            return self._sh(args)
        name = self._table[row] if 0 <= row < len(self._table) else None
        kinds = DOOR_ARGS.get(name)
        if kinds is None:
            return _DOOR_BAD
        try:
            fields = _fields(args)
        except ValueError:
            return _DOOR_BAD
        if len(fields) != len(kinds):
            return _DOOR_BAD
        call = []
        for k, f in zip(kinds, fields):
            if k == "i":
                if len(f) != 4:
                    return _DOOR_BAD
                v = f[0] | f[1] << 8 | f[2] << 16 | f[3] << 24
                call.append(v - (1 << 32) if v & 0x80000000 else v)
                continue
            if k == "b":
                call.append(f)
                continue
            text = f.decode("utf-8")
            if k == "c":
                cart = self._cart(text)
                if cart is None:
                    return _DOOR_ABSENT
                call.append(cart)
            else:
                call.append(None if k == "o" and not text else text)
        role, verb = name.split(".")
        return _answer(getattr(self._servers[role], verb)(g, *call))


def _door_open(ws, servers):
    """Register the door: the loop's dispatcher, and the shell rows' door
    in moy_app (where this tier carries both)."""
    try:
        import moy_app
        import moy_loop
        moy_loop.role(RoleDoor(ws, servers, moy_app.table()))
    except ImportError:  # a host with no C compiler: no loop, no door
        return
    moy_app.door_bind(True)


def serve_all(ws):
    """Register every server on the console's app ABI (`ws.app_abi`), and
    the ROLE door a compiled app reaches them through."""
    app = ws.app_abi
    servers = {
        "theme": ThemeServer(ws),
        "carts": CartsServer(ws), "nav": NavServer(ws),
        "notify": NotifyRole(ws), "wallpaper": WallpaperServer(ws),
        "install": InstallServer(ws),
        "wifi": WifiServer(ws), "bt": BtServer(ws), "usb": UsbServer(ws),
    }
    for role, server in servers.items():
        app.serve(role, server)
    servers["moybyte"] = ConsoleCalls(ws)
    _door_open(ws, servers)
