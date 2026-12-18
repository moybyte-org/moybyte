"""`make_system_api` -- the globals a USER APP cart gets, keyed on the
permissions its manifest declares (#181, ui_refactor_2026-08 Phase 7).

## What this is, and what it deliberately is NOT

A SHIPPED system app (Calc, Files, Paint ...) is shell code: a Layer class in
`runtime/` that declares a `NEEDS` tuple and is handed an `AppContext`
(`runtime/shell/app_context.py`) carrying exactly those roles. A USER APP is a
`.moy` CART -- editable on the home's Make tab like any other cart, written by
whoever owns the console -- that asks for shell capabilities in its
`manifest.json`, in its `"moybyte"` object (Moybyte's own fields):

    "moybyte": {"type": "app",
                "permissions": ["graphics", "input", "files:documents", "prefs"]}

`make_system_api` is the FILTER between the two. It is not a second interface:
it maps each declared permission to a role on the SAME `AppContext`, builds one
context with only those roles, and returns the cart globals they publish. The
Player merges that dict into the cart namespace, so a capability the cart did
not declare has **no name at all** -- exactly how `wifi` has been gated on the
`"network"` permission since #38, and `net` on `"multiplayer"` since #65.

That "no name" property is the model, and it is worth being explicit about what
it is and is not. An ungranted verb is a `NameError` inside the cart, not a stub
that quietly returns None and not an object that raises a nicer message -- so
there is nothing to check and nothing to forget to check, and a cart that never
mentions a capability provably cannot use it.

## This is NOT a sandbox, and saying so is not a caveat -- it is the design

A cart runs `exec` in a plain namespace with the real builtins: it can
`import`, walk `gc.get_objects()`, or reach an attribute on anything it was
handed. The role objects are native/moy_app's, which hold a grant and the
console's app ABI state, and a grant made for a shared folder reaches the
kinds in it alone: the C answers any other DENIED, so `files._files.save("drawings", ...)`
from an app granted `files:documents` is refused wherever the role object is
reached from. That is the files role, not containment: a cart that goes
looking through `gc` or its imports will find the console's own objects.

What the permission filter actually buys, then, is not confinement but
LEGIBILITY: a manifest states what an app is for, the shell hands it exactly
that, and an app that quietly wanted more has to say so in a file the owner can
read. The threat model that goes with it is the household one -- a kid's cart,
a cart a friend sent, a cart off a card -- not hostile code auditing itself for
escapes. A cart you would not run is a cart you should not install; nothing
here changes that, and no amount of wrapper would.

## The map

The policy is C's (native/moy_app, `moy_app.policy`): the permission each
role is granted by, the files folders, the manifest refusal
(`moy_app.manifest_error`) and the key a cart's grant is made under
(`moy_app.id_for`: the cart's `id`, #162, else its title's slug).

    permission        cart globals                    AppContext role
    ---------------   -----------------------------   ---------------
    "files"           files.*  + open_editor()        ctx.files
    "files:<folder>"  the same, that folder only      ctx.files
    "clipboard"       clipboard.*                     ctx.clipboard
    "prefs"           prefs.get / prefs.set           ctx.prefs (namespaced)
    "appearance"      set_theme() / themes()          ctx.theme
    "launch"          open_app(id)                    ctx.nav

`open_editor` rides the `files` grant because a text editor IS a document
handle: it opens `(kind, name)` through the same role `files.*` narrows, and
the cart can never NAME a kind -- it gets the one it was granted, or the one
the console was already asked to open (the Files router's door). The engine
behind it stays in the shell; `runtime/editors/editor_handle.py` is the whole of it.

Every `type: "app"` cart also gets `theme()`, `screen()`,
`content_rect()` and `bar_h()` -- see UNGATED below -- and one declaring the
extension `moybyte.uitree` the UI tree API as `ui` (runtime/run/player_tree.py). Everything else a
manifest lists (`"graphics"`, `"input"`, `"audio"`, an app's own marker
permission like `"calc"`) is not a grant here and is silently ignored, which
is correct: the kid API is already the ungated floor.

## What is NEVER grantable, and why the list is a positive one

The policy's permission table (`moy_app.perms()`) is an ALLOWLIST, so a role
absent from it is ungrantable by construction and a new role added to the role
table is ungrantable until someone deliberately maps a permission onto it;
`tests/test_user_apps.py` names the roles it leaves out. (An allowlist is the direction that fails safe. The
same choice went the other way for moycore's verb table, for the opposite
reason: there, what is enumerable is what libmoy OWNS, and a missed name is a
lost feature rather than a granted capability.)

  * `carts` -- the CART store. A cart that can author carts can write
    executable content, i.e. escalate itself; this is the single most important
    entry in the list and it is why `ctx.files` and `ctx.carts` were split into
    two roles in the first place.
  * `install` -- carts from the internet, written into the store. It is
    `carts`' reason twice over: executable content, and somebody else's.
  * `wallpaper` / `artwork` -- the desktop backdrop and Paint's open picture,
    held by the shipped apps that choose or copy into them. Paint's own model
    stays IDENTITY-gated in the Player (Paint's own cart, by
    title+permission+slug), which a renamed copy cannot inherit.
  * `damage` / `surface` -- the shell's invalidation epoch and its live canvas
    plumbing. A cart repaints because the Player ticked it; a cart that could
    dirty the shell every frame would defeat the redraw gate on every tier.
    A cart's context holds `surface` for the ungated `content_rect()` and
    `bar_h()` alone, and no other surface verb has a name in its namespace.
  * `notify` -- not refused on principle, just not mapped yet. A grant with no
    consumer is a capability granted for nothing.
  * Firmware update and reboot are not roles at all -- they live on
    `ws.updater` / `machine`, and no role hands out the console.

## UNGATED: `theme()`, `screen()`, `content_rect()`, `bar_h()`

These four are published to every `type: "app"` cart with no permission,
because they are not capabilities -- they are how an app draws.

  * `screen()` returns the canvas the cart is drawing on. It is the SAME
    surface the kid API's `rect`/`print` already write to, so it grants no
    new reach; it just names the object.
  * `theme()` returns the live panel-theme token dict, so an app looks like the
    rest of the console and follows a theme change without knowing one
    happened. READING the theme is not a privilege; CHANGING it is
    (`"appearance"`).
  * `content_rect()` is `(x, y, w, h)`, the part of the app's surface the
    HOST neither paints its exitable strip over nor swallows taps in
    (`docs/app_api_v1.md` "the bar contract"): the grant's surface row's
    content rect. An app lays out inside it, wherever the strip is.
  * `bar_h()` is `content_rect()[1]`, the rows above the content: what an app
    that only knows a top strip draws below. Under a strip at the bottom it is
    0 and the strip covers the app's last rows, so new apps read
    `content_rect()`. Both are published because the alternative is what the
    seed carts actually did: hardcode 18 and get it wrong at font scale 2,
    which is a documented defect in several of them.

## Storage returns `(value, err)` and never raises

Inherited unchanged from `AppContext` (see its module docstring): `err` is
`None`, the `NO_STORE` singleton, or the failure's text. A cart written by a kid
must not be able to crash on a missing SD card, and a `try/except` around every
save is not a thing to teach.
"""

from app_context import NO_STORE
from moy_store_base import builtin_name as _builtin_name


import moy_app as _moy_app


# The marker permission the console's TEXT APP claims its cart with -- the
# `.md`/`.json`/`.txt` door the Files router opens (docs/theme_and_shell_2026-11.md §10).
# Not a permission the grant policy maps, so it grants nothing; it only says
# which built-in this is, the way a shipped app claims its cart by title +
# `APP_PERM`, and counts only on a built-in (`_builtin_name`).
TEXT_APP_PERM = "editor"


def is_text_app(cart):
    """True when `cart` is the console's text app: a built-in (or an
    embedded one, with no path) that claims the marker."""
    perms = (cart.get("permissions") or ()) if cart else ()
    if TEXT_APP_PERM not in perms:
        return False
    path = cart.get("path")
    return not path or _builtin_name(path) is not None


def draws_in_look(cart):
    """True for a built-in app cart (system_carts/, its folder `moybyte.*`):
    its code runs outside the app-cart boundary (docs/theme_and_shell_2026-11.md
    §3.7), so its UI tree page and its editor handle draw in the theme's
    colours and faces as the shell's own apps do. A copy is a kid's cart,
    inside the boundary like any other."""
    if not cart or cart.get("type") != "app":
        return False
    return _builtin_name(cart.get("path") or "") is not None


def look_app(cart):
    """The name a built-in app cart's buttons take the theme's
    `app_buttons[name]` by, its folder's (`calc` for `moybyte.calc.moy`),
    as a shipped app's take its id's; None for any other cart, whose
    buttons are the look's plain ones."""
    if not draws_in_look(cart):
        return None
    name = _builtin_name(cart.get("path") or "")
    return name[name.find(".") + 1:name.rfind(".moy")]


# -- the kind-scoped user-files handle ---------------------------------------

class ScopedFiles:
    """`ctx.files` narrowed to ONE user-files kind (#108): the granted
    folder's own (`files:pictures` is drawings).

    The role itself takes `(kind, name)` on every verb, which would let an app
    granted `"files:documents"` read the kid's drawings by passing another kind.
    This binds the kind at construction and never takes it as an argument, so
    every published verb spells one kind, the granted one; the grant itself
    reaches no kind outside its folder (native/moy_app checks the kind on
    every row), so the role it holds refuses one however it is reached.

    Same `(value, err)` contract as the role -- nothing here raises."""

    def __init__(self, files, kind):
        self.__files = files
        self.kind = kind

    def ready(self):
        """True when a writable store is present -- what an app checks before
        offering a SAVE."""
        return self.__files.ready()

    def list(self):
        return self.__files.list(self.kind)

    def load(self, name):
        return self.__files.load(self.kind, name)

    def save(self, name, blob):
        return self.__files.save(self.kind, name, blob)

    def delete(self, name):
        return self.__files.delete(self.kind, name)

    def restore(self, name):
        """The item `delete` put in the Trash as `name` (what it answered),
        back: `(name, err)`, the name it came back as."""
        return self.__files.restore(self.kind, name)

    def rename(self, name, new):
        return self.__files.rename(self.kind, name, new)

    def duplicate(self, name):
        return self.__files.duplicate(self.kind, name)

    def new_name(self, title=None):
        """A free name for a NEW item. With no `title` the kind auto-names, so
        making a thing is never gated on naming it; with one it is that title,
        slugged and unique-ified by the STORE -- which is also what keeps an
        extension a person typed (`todo.txt`, `hi.py`) and so picks the mode
        the editor opens it in."""
        return self.__files.new_name(self.kind, title)

    def badge(self, name):
        """The short label a LISTING puts beside `name` -- MD / TXT / JSON /
        PY / LUA. The console-wide mode table's answer (`text_modes`), not a
        second reading of the extension: the vault holds notes, plain text,
        data and scripts side by side, and the skin that lists them may not
        have its own opinion about which is which.

        Imported at the CALL, like `_themes` below and for the same reason:
        this module is a leaf on the Player's start path for every cart, and
        the mode table reaches the store behind it."""
        import text_modes
        return text_modes.badge_for_kind(self.kind, name)

    # -- text documents ------------------------------------------------------
    #
    # A document on disk is plain Markdown (`files/Documents/<name>.md`), so these
    # two are thin -- but they stay the verbs a cart calls, because they are
    # what says a document is TEXT and not a blob. `save`/`load` above stay raw
    # for the kinds that are not text.

    def save_text(self, name, text):
        """Write `text` as a document. `(name, err)` -- the name it was
        actually saved under, which is the STORE's answer and not the one that
        was passed: a title is slugged on the way in, so a caller that typed
        one has to be told what it became."""
        blob = self.__files.encode_text(text)
        if blob is None:
            return (None, NO_STORE)
        return self.__files.save(self.kind, name, blob)

    def load_text(self, name):
        """Read a document back as ONE string (lines joined by newlines).
        `("", err)` on failure -- never a raise, never None."""
        blob, err = self.__files.load(self.kind, name)
        if err is not None:
            return ("", err)
        return ("\n".join(self.__files.decode_text(blob)), None)


# -- the factory -------------------------------------------------------------

# The id of the grant a run reaches the document the console was asked to
# open through, when that document is not of the run's own kind.
_DOC_GRANT = "moybyte.document"


_ALWAYS = ("surface", "theme")


def make_run_grant(ctx_factory, cart, keep=None, perms=None, owner=0):
    """A run's grant (native/moy_app), keyed by the cart's id and made from
    its permissions by the C policy: `perms`, the run's granted ones, else
    the manifest's; `keep` is handed the context, which the run ends with
    it; `owner` is the run's pid. `(ctx, roles, kind)`. A user app's
    namespace is built over it (`make_system_api`); a compiled game that
    declares the app extension holds it alone, for its imports."""
    if perms is None:
        perms = cart.get("permissions") if cart else None
    roles, kind = _moy_app.policy(perms)
    # `theme` and `surface` are always held: `theme()`, `content_rect()` and
    # `bar_h()` are ungated reads of their rows. Requesting one twice is
    # harmless (AppContext just attaches the role), but keep the tuple clean so
    # a test can read the grant back off it.
    needs = roles
    if "surface" not in roles or "theme" not in roles:
        needs = roles + tuple(r for r in _ALWAYS if r not in roles)
    app_id = _moy_app.id_for(cart.get("id") if cart else None,
                             cart.get("title") if cart else None)
    ctx = ctx_factory(app_id, needs, app_id, run=True, kind=kind, owner=owner or 0)
    grant_devices(ctx, perms, cart)
    if keep is not None:
        keep(ctx)
    return ctx, roles, kind


def make_system_api(ctx_factory, cart, canvas=None,
                    editor=None, request=None, keep=None, perms=None, owner=0):
    """The extra globals `cart` (a `type: "app"` cart) gets, or `{}`.

    `ctx_factory(app_id, needs, prefs_ns)` is `Workstation.app_context` -- the
    SAME constructor the shipped apps go through, which is the point: a user
    app and a system app are handed the same roles built by the same code, and
    the only difference is where the `needs` tuple came from (a manifest here, a
    class constant there). Nothing in this module holds a `Workstation`.

    `canvas` is the surface the cart draws on -- the fixed game canvas by
    default, the system canvas for a responsive app (see `Player.start`). It is
    passed rather than read off `ctx.surface`, because `ctx.surface.canvas()` is
    always the SYSTEM canvas and a fixed app draws on the game one.

    `editor` is the shell's editor-handle factory (`Player._open_cart_editor`)
    and `request` is the `(kind, name, mode)` the console was asked to open --
    both passed the same way and for the same reason: they are the running
    shell, not a role. Without them `open_editor` simply has no name.

    The context is a RUN grant (native/moy_app), keyed by the cart's id and
    made from its permissions by the C policy (`moy_app.policy`): `perms`,
    the run's granted ones (`app_perms.check`), else the manifest's; `keep`
    is handed the context so the run can end its grant when it ends;
    `owner` is the run's pid, whose timers a compiled app's are (native/
    moy_app/moy_app.c, timer_row)."""
    ctx, roles, kind = make_run_grant(ctx_factory, cart, keep, perms, owner)
    app_id = _moy_app.id_for(cart.get("id") if cart else None,
                             cart.get("title") if cart else None)

    ns = {}

    # -- UNGATED: how an app draws -------------------------------------------
    theme = ctx.theme

    def _theme():
        """The live panel-theme tokens. HOIST IT once per
        frame like every shipped app does, never per widget."""
        return theme.colors()

    ns["theme"] = _theme

    def _screen():
        """The canvas this app draws on."""
        return canvas

    ns["screen"] = _screen

    ns["content_rect"] = ctx.surface.content_rect   # lay out inside it
    ns["bar_h"] = ctx.surface.bar_h     # content_rect()[1]

    # -- GATED ----------------------------------------------------------------
    ns.update(granted_names(ctx, roles, kind))
    _editor_name(ns, ctx_factory, ctx, roles, kind, app_id, canvas, editor, request)
    return ns


def make_lua_system_api(ctx_factory, cart, canvas=None,
                        editor=None, request=None, keep=None, perms=None, owner=0):
    """What a Lua app's namespace holds of `make_system_api`'s, over the same
    grant: only what Lua does not hold in C. The role names a Lua run's state
    opens over its grant (native/moy_app/moy_app_lua.h, lua_ext.ROLE_NAMES)
    and `screen()`, an object no Lua value holds, are not built; what stays
    is `content_rect()` and `bar_h()` (the ungated riders, answered from the
    grant's surface) and what the run's handles read (lua_ext.install_handles:
    `themes`, `files`' badge, `open_editor`), each where `make_system_api`
    gives it."""
    ctx, roles, kind = make_run_grant(ctx_factory, cart, keep, perms, owner)
    ns = {"content_rect": ctx.surface.content_rect, "bar_h": ctx.surface.bar_h}
    if "files" in roles:
        ns["files"] = ScopedFiles(ctx.files, kind)
    if "theme" in roles:
        ns["themes"] = _themes
    app_id = _moy_app.id_for(cart.get("id") if cart else None,
                             cart.get("title") if cart else None)
    _editor_name(ns, ctx_factory, ctx, roles, kind, app_id, canvas, editor, request)
    return ns


def _editor_name(ns, ctx_factory, ctx, roles, kind, app_id, canvas, editor, request):
    """`open_editor` into `ns` where the grant holds files and the shell gave
    its editor-handle factory (docs/history/text_editing_2026-09.md step 3).
    The cart passes a NAME and never a kind: with one it edits an item of the
    kind it was granted; with none it picks up whatever document the console
    was already asked to open, which may be another kind because a PERSON
    chose that file in Files. The grant reaches its own kind alone
    (native/moy_app checks it on every row), so the document a person chose
    elsewhere is reached through a grant of its own, made for that one
    request and ended with the run's."""
    if "files" not in roles or editor is None:
        return
    files = ctx.files
    doc_files = files
    if request and request[0] != kind:
        doc = ctx_factory(_DOC_GRANT, ("files",), app_id, run=True)
        ctx.adopt(doc)
        doc_files = doc.files
    clip = getattr(ctx, "clipboard", None)

    def _open_editor(name=None, mode=None):
        """An editor over one document, or None when there is none."""
        if name is None:
            if not request:
                return None
            r_kind, r_name, r_mode = request
            return editor(doc_files, r_kind, r_name, mode or r_mode,
                          canvas, clip)
        return editor(files, kind, str(name), mode, canvas, clip)

    ns["open_editor"] = _open_editor


def _themes():
    """The installed panel-theme names, so a picker has valid choices.
    `chrome` is imported here and not at module scope: this module is
    reached from the Player's hot start path on every cart, and only an
    appearance-granted app ever needs the table."""
    import chrome
    # NAMES: `set_theme` beside this takes a name and falls back to
    # DEFAULT_THEME on anything else.
    return list(chrome.theme_names())


def granted_names(ctx, roles, kind):
    """The names `roles` (the grant's, `moy_app.policy`'s) publish over
    context `ctx`: `files` (its one `kind`), `prefs`, `clipboard`,
    `set_theme` and `themes`, `open_app`. A user app's namespace holds them beside its
    drawing riders (`make_system_api`), a service's alone (`service_api`)."""
    ns = {}
    if "files" in roles:
        ns["files"] = ScopedFiles(ctx.files, kind)
    if "prefs" in roles:
        ns["prefs"] = ctx.prefs
    if "clipboard" in roles:
        ns["clipboard"] = ctx.clipboard
    if "theme" in roles:
        # The theme ROLE also carries read verbs, but only the write half is a
        # privilege -- reading is already ungated above. So publish two bound
        # functions, not the role: an app with "appearance" can restyle the
        # console, and cannot reach anything else through the same object.
        ns["set_theme"] = ctx.theme.set
        ns["themes"] = _themes
    if "nav" in roles:
        nav = ctx.nav

        def _open_app(app_id):
            """Open another app by its REGISTERED id (`ctx.nav.open_app`).
            False when this build does not carry it -- resolution is by id, so
            a cart never holds a reference to an app."""
            return nav.open_app(app_id)

        ns["open_app"] = _open_app
    return ns


def service_api(ctx_factory, cart, perms, owner, rows=False):
    """`(ctx, roles, names)` for service `cart` started as process `owner`
    under its granted permissions `perms`: its app's roles, as a foreground
    run of the same app is handed them (the same policy, the same app id,
    files kind and prefs namespace), on a run grant of its own whose owner
    is its pid; the names its Python namespace holds (`granted_names`).
    `(None, (), {})` where the permissions grant no role and no device (a
    device handle's row answers under the grant's, `grant_devices`), unless
    the service calls the table's rows itself (`rows`: a Lua service, whose
    floor rows, the status items, answer as the grant's process). A
    service has no canvas, so it holds no drawing rider and no
    `open_editor`."""
    roles, kind = _moy_app.policy(perms)
    if not rows and not roles and not any(
            str(p).split(":")[0] in DEVICE_PERMS for p in perms or ()):
        return None, (), {}
    app_id = _moy_app.id_for(cart.get("id") if cart else None,
                             cart.get("title") if cart else None)
    ctx = ctx_factory(app_id, roles, app_id, run=True, kind=kind, owner=owner)
    grant_devices(ctx, perms, cart)
    return ctx, roles, granted_names(ctx, roles, kind)


# The permissions a device handle answers under (native/os_calls.json's
# moybyte.dev_* rows' perm, `lease` and `media` also as lease:<row> and
# media:url).
DEVICE_PERMS = ("lease", "http", "lora", "mic", "ble", "usb", "midi", "camera", "media",
                "pins", "multiplayer", "leds")


def grant_devices(ctx, perms, cart=None):
    """The device permissions among `perms` held on run grant `ctx`'s
    (moy_app_grant_devs): what the kernel's device handles of its compiled
    process answer under (native/moy_kernel/moy_dev.h), with `cart`'s folder,
    where they reach its own files (moy_app_grant_folder)."""
    fn = getattr(getattr(ctx, "_app", None), "grant_devs", None)
    if fn is not None and perms:
        import devices
        fn(ctx.grant, tuple(perms), devices.folder(cart))


# -- the responsive opt-in ---------------------------------------------------

def wants_layout(src):
    """True when `src` defines a top-level `_layout` -- a Python cart's
    RESPONSIVE opt-in (every other tier's runtime answers its own
    `wants_layout(cart)`: Player._wants_layout).

    A source probe and not a manifest field, deliberately. The canvas a cart
    draws on has to be chosen BEFORE `make_api` closes over it, which is before
    the cart body has ever run, so `ns.get("_layout")` cannot answer in time.
    The alternatives were worse: a new manifest key would have to be threaded
    through load/save/duplicate/seed and kept in step with a `def` the author
    can delete, and `"canvas": "responsive"` would put a non-size into
    SPEC.md 3.1's closed size set.

    Anchored at column 0 so a `_layout` mentioned in a comment, a docstring or
    a nested function cannot arm it -- and it is the same shape `_nativize`
    already uses to find the top-level defs it decorates."""
    if not src:
        return False
    return src.startswith("def _layout(") or ("\ndef _layout(" in src)
