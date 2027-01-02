# Map (grep -n a name to jump there):
#   -- the checks Get Carts shares   fit_why, depends_why, blocker, install_check, manifest_check, origin_of, gated
#   -- the store's trust             revocations, revoked_rows
#   -- the steps it shares           through, removed, landed, land_now: a store op a frame
#   Asked                            a question the terminal asked: the run ends, the line runs again
#   Stopped                          Ctrl-C came
#   Pkg                              the shell's `pkg`: the verbs over one installer
#   Pkg.update                       fetch every source's index into the cache
#   Pkg.install                      depends first, then each cart through cart_index.Install
"""pkg -- the console's packages (docs/os_2026-11/system.md §6): apt-shaped
verbs over the store's one installer, `runtime/carts/cart_index.py`, of which
Get Carts (runtime/apps/getcarts_app.py) is the GUI face and the shell's
`pkg` (runtime/shell/sh_roles.py) the command face. A repository is a URL
serving an index and the carts it lists; `system/sources` names them, one a
line (absent: cart_index.DEFAULT_INDEXES, moybyte-org/carts). A `.moy` is the
package.

  pkg update             fetch every source's index (its signature checked)
                         into the cache, `pkg/` beside the carts folder
  pkg list               every cart the cached indexes list: id, version,
                         where it stands here (installed, update, taken)
  pkg search WORD...     the ones whose id, name, description or tags hold
                         every WORD
  pkg install [-y] ID... each with what it `depends` on first: the checks
                         below, the licence of an external file, the
                         download, and the permission prompt (-y answers
                         yes to both)
  pkg remove ID...       the store's delete: the folder, its record, the
                         files it wrote, its consent; an optional built-in's
                         removal recorded (never a core one's)
  pkg upgrade [-y]       every installed cart the indexes list newer
  pkg sources            the sources, one a line

A verb that reads the indexes fetches a source the cache does not hold yet.

Every verb but `sources` is a generator its caller steps (the shell's door,
runtime/shell/sh_door.py): it yields while it waits on the network, never
waiting in one step -- the link asked for (`ready()`, the transport's
non-blocking poll, never `online()`), an index or a licence fetched whole by
the http worker (`http`: its `get`, runtime/system/dev_http.py) where the
console has one, an install a budget at a time -- and returns the exit code.

The checks every install makes, here and in Get Carts (`blocker`): a store to
keep it in, a runtime this console carries, a compiled module for this chip
(or a main.wasm the interpreter plays), the engine's own fit and THE SHARES'
(docs/os_2026-11/processes.md §6: a cart larger than this board's share of
memory for the running set can never be admitted), room in the store, and
its `depends` (cart_index.needs). At the install prompt (`install_check`), a
permission this console lacks refuses it, and so does a `"type": "command"`
cart whose name -- its id's part after the first dot -- the shell already
answers to or another installed command holds. A version its index revoked
is refused (cart_index.REVOKED).

A Python cart from an index that is not reviewed (cart_index.is_reviewed)
asks with the unreviewed warning (app_perms.UNREVIEWED), and where the
console has a password (`passwd`, the one SSH and a paired browser sign in
with) accepting it takes that password (`gated`): Get Carts asks for it in
the prompt, `pkg install` on the terminal (`-y` never answers it), a Zero's
page posts it with its yes. The acceptance is the consent record's
`unreviewed`, so an update from the same index asks again only when it adds
a permission. Reading an index marks the carts installed from it whose
version it revoked (`revocations`): their launches are refused until an
update or a removal.
"""

import hashlib
import json
import os

import cart_index as _ci
import moy_carts as _store
from moy_store_base import _sibling_path, cart_path as _cart_path, screen_why as _screen_why, \
    needs_text as _needs_text, needs_touch as _needs_touch
import moy_store
import app_keys as _keys
import app_secrets as _secrets
import app_perms as _perms
import code_area as _code
import lua_code as _lua
from player_fit import board_share as _board_share, \
    given_back as _given_back

InstallError = _ci.InstallError
ASKED = object()                # an answer the terminal asks for: the run ends (Asked)


class Asked(Exception):
    """A question the session asked (moy_sh.h's moy_sh_ask): the run ends,
    and the line runs again with its answer."""


# Session -> (its index entry, as text, sha256s and all; its Install, waiting
# at the install prompt; the list its prompt's check filled): the build a
# line's question left checked, which the line's next run takes up in place
# of a second download. It goes when that run finishes it, or when the
# session's question is over (`forget`, the door's `unask`).
_KEPT = {}


def _named(c, show):
    """The name of a question about cart `c`'s entry that shows `show`
    (moy_sh.h's `about`)."""
    return "".join("%02x" % b for b in hashlib.sha256(json.dumps([c, show]).encode()).digest())


def _drop(job):
    """An install that will not land, stopped and its build deleted."""
    job.cancel()
    while job.step(STEP_MS):
        pass


def forget(session):
    """Session `session`'s question is over (moy_sh.h's `unask`): the build
    kept for its line goes."""
    got = _KEPT.pop(session, None)
    if got is not None:
        _drop(got[1])
WRONG_PASSWORD = "That isn't the console's password."
NO_PASSWORD = "This console has a password: install it from Get Carts, which asks for it."
CACHE_DIR = "pkg"
ARCHIVE_RAM_SHARE = 4         # an external archive kept in RAM below this share of the largest block

# The names the C shell answers to before the PATH (native/moy_sh): dash's
# built-ins, the C core's and the role commands'. tests/test_pkg.py holds
# them to the C tables and to sh_roles.
SHELL_NAMES = (
    ".", ":", "[", "alias", "basename", "bg", "break", "cat", "cd", "chdir", "clear", "command",
    "continue", "cp", "cut", "date", "df", "dirname", "dmesg", "du", "echo", "edit", "eval",
    "exec", "exit", "export", "false", "fg", "find", "free", "getopts", "grep", "hash", "head",
    "help", "hostname", "ifconfig", "jobs", "kill", "less", "local", "log", "ls", "md5sum",
    "mkdir", "more", "mv", "neofetch", "nslookup", "ping", "printf", "ps", "pwd", "read",
    "readonly", "reboot", "return", "rm", "rmdir", "set", "sh", "sha256sum", "shift", "sleep",
    "sort", "ssh", "tail", "tee", "test", "top", "touch", "tr", "trap", "true", "type", "umask",
    "unalias", "uname", "uniq", "unset", "uptime", "vi", "view", "vim", "wait", "wc", "xxd",
    # the role commands (runtime/shell/sh_roles.py)
    "at", "ble", "cron", "dev", "http", "lease", "lora", "media", "mic", "midi", "notify",
    "passwd", "perm", "pkg", "python", "service", "settings", "snd", "update", "usb",
    "wifi",
)


size_text = _ci.size_text


# -- the checks Get Carts shares ------------------------------------------------------

_NO_RUN = "This cart doesn't run on this console."


def _too_big(need, have):
    need, have = size_text(need), size_text(have)
    if need == have:
        return "It needs more memory to run than this console can give it."
    return "It needs %s of memory to run. This console can give it %s." % (need, have)


def fit_why(inst, cart, plan):
    """Why this console could never play `cart` as `plan` installs it, or
    None: a compiled cart with neither a module for this chip nor a
    main.wasm, one the engine would have no room to load with nothing else
    running, or one larger than this board's share for the running set.
    What the running set holds counts as free (`given_back`): a cart that
    fits once an app is closed is the Player's notice at launch, not a
    refusal here."""
    if cart["runtime"] != "wasm":
        return None
    if plan["load_bytes"] is None:
        return _NO_RUN
    if not cart.get("memory"):
        return None
    fit = inst.fit("wasm", cart["memory"], plan["load_bytes"], plan["module"] is None)
    if fit is None:
        return None
    need, have = fit
    back = _given_back()
    have = (have[0] + back, have[1] + back)
    if need[0] > have[0] or need[1] > have[1]:
        k = 0 if need[0] > have[0] else 1
        return _too_big(need[k], have[k])
    share = _board_share()
    if share is not None and need[0] > share:
        return _too_big(need[0], share)
    return None


def depends_why(carts, cart, have):
    """Why `cart`'s dependencies stand in its way, or None: one no index
    lists, a cycle, or (for a face that installs one cart at a time) one not
    yet on the console."""
    try:
        chain = _ci.needs(carts, cart, have)
    except _ci.InstallError as exc:
        return exc.text
    if len(chain) > 1:
        return "Get %s first." % chain[0]["name"]
    return None


def cant_run(inst, cart, plan, runs, fit=None):
    """Why index entry `cart` is nothing for this console, `(kind, sentence)`,
    or None where it runs: the one answer Get Carts' cards and pages and every
    install read. The kinds: "newer" (it waits for a newer Moybyte), "touch",
    "screen", "noplay" (no engine for it, or no module for this chip) and
    "too_big" (the memory it loads into). `runs` is whether this console
    carries its runtime; `fit` its `fit_why`. Room to keep it is no such
    reason: that comes and goes (`blocker`)."""
    newer = _ci.newer_why(cart)
    if newer is not None:
        return "newer", newer
    why = _ci.needs_why(cart, inst.touches())
    if why is not None:
        return "touch", _needs_text(cart, 1) if _needs_touch(cart) > 1 else why + "."
    why = _ci.small_why(cart, inst.screen())
    if why is not None:
        return "screen", why + "."
    if not runs:
        return "noplay", _NO_RUN
    if fit:
        return "too_big" if plan["load_bytes"] is not None else "noplay", fit
    return None


def blocker(inst, cart, plan, free, runs, fit=None):
    """Why `cart` cannot be installed here, or None: `cant_run`'s sentence,
    and what stands in the way of a cart that would run."""
    if not inst.writable() or inst.root() is None:
        return "This console has nowhere to keep carts."
    cant = cant_run(inst, cart, plan, runs, fit)
    if cant is not None:
        return cant[1]
    if _ci.is_revoked(cart):
        return _ci.REVOKED
    if free is not None and not plan["over"]:
        return _ci.room_why(_ci.need_bytes(plan, free[1]), free[0])
    return None


def runs_here(inst, cart):
    return _ci.runs_on(cart, inst.runtimes())


def installed_ids(shelf):
    """The ids of the carts on the shelf `shelf` (the scanned carts)."""
    return set(c.get("id") for c in shelf if c.get("id"))


def _command_name(cid):
    i = cid.find(".")
    return cid[i + 1:] if i > 0 else None


def origin_of(entry):
    """Where an install of index entry `entry` comes from, as the install
    prompt reads it (app_perms.prompt's `origin`), or None."""
    if not entry:
        return None
    return {"publisher": _ci.publisher(entry), "reviewed": _ci.is_reviewed(entry),
            "index": entry.get("index") or ""}


def install_check(inst, stage, folder, shelf, entry=None, ahead=False):
    """The install prompt's check for the build at `stage` (cart_index.
    Install's `ask`), `shelf` the scanned carts, `entry` the index entry it
    installs: `(app id, permissions, prompt lines or None, unreviewed)`;
    lines None for a built-in, which only the console's own release index
    installs; `unreviewed` the index url whose unreviewed warning the lines
    carry (or that the record accepted), else None -- what the consent
    record keeps. An InstallError when a permission it requires is one this
    console lacks, or when it is a command whose name is taken. `ahead`:
    `stage` holds the manifest alone (`Install`'s `over`), and the copy it
    replaces answers for the native modules' signature."""
    try:
        man = json.loads(moy_store.read(stage + "/manifest.json"))
    except (OSError, ValueError):
        man = {}
    return manifest_check(inst, man, folder, shelf, entry, None if ahead else stage)


def manifest_check(inst, man, folder, shelf, entry=None, stage=None):
    """`install_check` over the checked build's parsed manifest `man`: what
    a page asks of a console with no screen, whose install is the board's
    and whose manifest the board hands it (web_addon.OfficialCarts). `stage`
    is the build's folder, where the console holds one: its native modules'
    signatures are read there (app_perms.signed_native)."""
    man = man if isinstance(man, dict) else {}
    cart = _perms.manifest_cart(man, folder, inst.root())
    if stage is not None:
        _perms.forget_signed((stage,))      # another install's, the last time
        cart["path"] = stage
    consent = inst.consent()
    _g, _a, refusal = consent.check(cart, install=True)
    if refusal is not None:
        raise _ci.InstallError(_ci.NOT_HERE, refusal)
    small = _screen_why(_perms.vendor(man), inst.screen())
    if small is not None:
        raise _ci.InstallError(small + ".", "%s: %s" % (folder, small))
    if _perms.vendor(man).get("type") == "command":
        name = _command_name(cart["id"])
        why = None
        if name is None:
            why = "a command needs an id with a dot"
        elif name in SHELL_NAMES:
            why = "the shell's own %s" % name
        else:
            for c in shelf:
                if c.get("type") == "command" and c.get("id") != cart["id"] \
                        and _command_name(c.get("id") or "") == name:
                    why = "%s is %s's command" % (name, c["id"])
        if why is not None:
            raise _ci.InstallError("Its command name is taken: " + why,
                                   "%s: %s" % (folder, why))
    aid = _perms.app_id(cart)
    perms = _perms.perms_of(cart, consent.get(aid))
    if _store.removable(folder):
        return aid, perms, None, None   # a built-in asks nothing, as its seed
    origin = origin_of(entry)
    unreviewed = None
    if origin is not None and not origin["reviewed"] and "python" in _perms.tiers_of(cart):
        unreviewed = origin["index"]
    return aid, perms, _perms.prompt(cart, consent.get(aid), origin), unreviewed


def gated(inst, lines):
    """Whether saying yes to install prompt `lines` takes the console's
    password: they carry the unreviewed warning and the console has one
    (the install role's `locked`)."""
    return _perms.warned(lines) and bool(inst.locked())


# -- the steps it shares ------------------------------------------------------------


def through(steps):
    """`yield from` it: the generator `steps` a resume a frame; closed
    partway (Ctrl-C, the app shut), the rest done at once, so a removal or a
    landing is never left half done."""
    done = False
    try:
        while next(steps, _ci._DONE) is not _ci._DONE:
            yield
        done = True
    finally:
        if not done:
            for _ in steps:
                pass


def _console():
    """The console the removal's settings and prefs are in: the one the
    scheduler is attached to (`scheduler.attach`, at the console's first
    frame), or None where no console runs (an install server over a bare
    store, a tool's)."""
    import scheduler
    return scheduler.SCHED.ws


def _forget_prefs(inst, aid):
    """App `aid`'s prefs (the console's apps' prefs, `ws.app_prefs`) gone
    with it: its store emptied and its file deleted, as its written files
    and keys are."""
    import moy_docs
    prefs = getattr(_console(), "app_prefs", None)
    rows = None if prefs is None else prefs.rows(aid, False)
    if rows is not None:
        rows.load("{}")
    inst.op(lambda: moy_docs.clear_prefs(aid, inst.root()))


def _forget_kept(inst, aid):
    """What the console keeps for app `aid` beside its consent: its keys, its
    secrets, the house it paired the console with, and its prefs. Whether all of it went."""
    gone = inst.op(lambda: _keys.forget(inst.root(), aid))
    gone = _secrets.forget(aid) >= 0 and gone
    _forget_prefs(inst, aid)
    return gone


def let_go(inst, folder, ids, gone):
    """A restore is about to put other bytes in place of the cart in `folder`
    (backup_job.Restore): its service is stopped, the consent under each of
    the cart ids `ids` forgotten, and where the bytes are from elsewhere what
    is kept for the apps `gone` with it. OSError where any of it would still
    be there at the next start: the restore then puts nothing in place. None
    while the service still ends, whose `moy_stop` may write prefs, and
    nothing forgotten yet; then whether none of `ids` has a consent, to ask
    just before the bytes change."""
    cart = inst.find(folder)
    if cart is not None and not _stop_service(cart):
        return None
    aids = set(ids) | set(_perms.app_id({"id": i}) for i in ids)
    for _ in inst.consent().forget_steps(*aids):
        pass
    kept = [i for i in gone if not _forget_kept(inst, _perms.app_id({"id": i}))]
    if kept or not _console().prefs.kept():
        raise OSError(5, "the console could not forget what it keeps for " + folder[:-4])
    consent = inst.consent()
    return lambda: not any(consent.get(aid) for aid in aids)


def question_open():
    """A question waits on the screen, or its answer to be run at the frame's
    end: its yes is for what is here now."""
    ws = _console()
    return ws.confirm.open or bool(ws.deferred)


def safe_start():
    return _console().prefs.safe


def prefs_landed(inst, folders):
    """The prefs files a restore put into apps/`folders` read into the
    console's prefs, which would write their own over them."""
    import cart_files
    import moy_docs
    prefs = getattr(_console(), "app_prefs", None)
    if prefs is None or not folders:
        return
    for ns, text in inst.op(lambda: list(moy_docs.load_prefs(inst.root()))):
        if cart_files.key(ns.encode()) in folders:
            try:
                prefs.rows(ns).load_file(text)
            except ValueError as exc:
                print("Moybyte prefs of %s not read: %s" % (ns, exc))


def _forget_folder(cart):
    """What the console keeps of removed app `cart` by its path gone with it,
    for a cart made later has that path: its favorite's star and its play
    record, how the Editor opens it, and its Editor Junior stars, or it would
    open on levels it never beat. An image without Editor Junior (the
    T-Deck's) keeps none of those; a removal with no console, nothing."""
    ws = _console()
    path = cart.get("path")
    if ws is None or not path:
        return
    ws.carts.forget(path)
    editor = ws.built("editor_app")
    if editor is not None:
        editor.forget(path)
    try:
        import junior_hints
    except ImportError:
        return
    junior_hints.forget(ws.system, path)


def forget_service(cart):
    """What the settings keep of removed app `cart`'s own service gone with
    it (native/moy_spine/moy_settings.h, AN APP'S SERVICE)."""
    import scheduler
    ws = _console()
    if ws is not None:
        ws.system.forget_service(scheduler.service_name(cart))


def _stop_service(cart):
    """App `cart`'s own service, where one runs, told to stop (asked: no
    restart follows): left running, a removed app's service would hold its
    device and answer with the keys its removal deletes. Whether it has
    ended: a Lua one's `moy_stop` runs on."""
    import scheduler
    name = scheduler.service_name(cart)
    scheduler.SCHED.forgive(name)       # one that crashed waits to start again
    p = scheduler.SCHED.find(name)
    if p is not None and p.state != scheduler.STOPPING:
        scheduler.SCHED.stop(p.pid)
    return scheduler.SCHED.find(name) is None


SERVICE_END_MS = 3000                   # past the guard of a service's `moy_stop` (MOY_SERVICE_STOP_MS)


def _again_service(cart):
    """`yield from` it: the running service of an app just updated ends and
    starts from what landed, so the version before runs nowhere any longer.
    It polls the services itself, for a caller that steps it with no frame
    between (`land_now`), and gives up on one that does not end."""
    import scheduler
    from ticks import _ticks_diff, _ticks_ms
    name = scheduler.service_name(cart)
    p = scheduler.SCHED.find(name)
    if p is None and name in scheduler.SCHED.pending:
        ws = scheduler.SCHED.ws         # it crashed and waits: what landed may be its cure
        scheduler.SCHED.forgive(name)
        if ws is not None:
            scheduler.start_cart(ws, cart)
        return
    ws = p.ws if p is not None else None        # its row lets go of it as it ends
    if ws is None:
        return
    t = _ticks_ms()
    while not _stop_service(cart):
        if _ticks_diff(_ticks_ms(), t) >= SERVICE_END_MS:
            print("Moybyte pkg: the service of %s did not end, so it was not started again" % cart.get("title"))
            return
        scheduler.SCHED.poll()
        yield
    scheduler.start_cart(ws, cart)


def again(inst, folder):
    """Whether the installed app in `folder` has to be fetched again to be
    signed in (signin.lost). Its saves stay, as at an update."""
    cart = inst.find(folder)
    signin = _perms.signin_of(cart)
    return signin is not None and signin.lost(_perms.app_id(cart))


def removed(inst, *folders):
    """`yield from` it, a step a frame: the cart in each of `folders` taken
    off the shelf with what it wrote (cart_index.remove_steps, a store op a
    step), its own service stopped first, then what the console keeps of it
    (`_forgotten`) and the shelf re-read there; an optional built-in's
    removal recorded first, so the seed never writes it again, and the
    browser console's, so the board never fetches it again
    (moy_seed.note_removed). Get Carts' Remove, `pkg remove` and the shelf's
    Delete all step it for one folder, through `through`; the on-glass
    suites' give-back for several. A page's delete ends in `departed`."""
    carts = []
    for folder in folders:
        cart = inst.find(folder)
        if cart is not None:
            _leaving(cart)
            carts.append(cart)
        if _store.recorded(folder):
            inst.op(lambda: _store.note_removed(inst.root(), folder))
        yield from _ci.stepped(inst.op, _ci.remove_steps(inst.root(), folder, inst.keep()))
    yield from _forgotten(inst, carts)
    for folder in folders:
        yield
        inst.rescan(folder)


def departed(inst, carts):
    """`yield from` it: the end of `removed` for `carts` a page deleted from
    the store itself (CartManager.synced), whose folders the shelf no longer
    has: their services stopped, and what the console and the store still
    keep of them gone. One whose folder holds another app by now leaves that
    one's install record and files."""
    for cart in carts:
        _leaving(cart)
        folder = cart["path"].replace("\\", "/").rsplit("/", 1)[-1]
        if inst.find(folder) is None:
            yield from _ci.stepped(inst.op, _ci.remove_steps(inst.root(), folder, inst.keep(), taken=True))
    yield from _forgotten(inst, carts)


def _leaving(cart):
    """Cart `cart` is about to go, or a page took it: its own service told to
    stop, and its service's settings, its code and what is kept by its path
    forgotten."""
    _stop_service(cart)
    forget_service(cart)
    _code.forget(cart)
    _forget_folder(cart)


def _forgotten(inst, carts):
    """`yield from` it: the consents removed `carts` were installed with
    forgotten in one write of the records (a card rewrites that document
    crash-safe once, not once a cart), then their keys, secrets and prefs
    (`_forget_kept`)."""
    aids = [_perms.app_id(c) for c in carts]
    if aids:
        yield
        yield from inst.consent().forget_steps(*aids)
    for aid in aids:
        yield
        _forget_kept(inst, aid)


def land_now(inst, job, consented):
    """What a face that stops stepping an install calls (Ctrl-C, Get Carts
    closed): a landing begun is finished (`Install.finish`), and so is what
    follows it, `landed`'s consent and re-read, all at once."""
    job.finish()
    if job.path:
        for _ in landed(inst, job.path, consented):
            pass
    else:
        old_off(inst, job)


def old_off(inst, job):
    """Whether `job` ended, or is let go, with the old copy off and no new
    one there (`Install`'s `over`): the shelf is then re-read there."""
    if not job.took or job.path:
        return False
    inst.rescan(job.folder)
    return True


def keep_copy(inst, folder):
    """The cart in `folder`, which a person changed, as a cart of their own
    beside it, so the update may take its place (Get Carts' Keep both, an
    install's `copy`). Raises where no whole copy could be made."""
    import moy_catalogue
    cart, consent = inst.find(folder), inst.consent()
    moy_catalogue.save_wait(cart["h"])      # the Editor's last, still on its way
    made = inst.op(lambda: moy_catalogue.duplicate(cart["h"], inst.root()))
    if consent is not None and not _perms.asks_first(cart, consent.get(_perms.app_id(cart))):
        consent.made(_perms.app_id(made))
    inst.rescan(made["path"])


def landed(inst, path, consented):
    """`yield from` it once an install put its cart at `path`, a step a
    frame: the consent the install prompt was answered with (`(app id,
    permissions)`, or None when it asked nothing) recorded, a built-in's
    removal record dropped (it is the seed's to keep current again) and so is
    the browser console's, then the shelf re-read there, and a compiled
    Python cart's code written into the code area (`code_area.install`): a
    compiled cart's, or a current compiled copy's, which the cart's full
    load finds (the shelf entry carries none), so its first open already
    runs in place; a compiled (wasm) cart's module for this console goes
    there too (`code_area.install_module`), and so does a Lua cart's signed
    chunks (`lua_code.install`). Get Carts and `pkg install` both step it."""
    yield from consent_steps(inst, consented)
    folder = path.rsplit("/", 1)[-1]
    if _store.recorded(folder):
        yield
        inst.op(lambda: _store.unremove(inst.root(), [folder]))
    yield
    inst.rescan(path)
    cart = inst.find(folder)
    if cart is not None:
        yield from _again_service(cart)
    if cart is not None and not _code.wants(cart) and _code.beside(cart):
        yield
        cart = inst.op(lambda p=cart["path"]: _store.load(p))
    if cart is not None and _code.wants(cart):
        yield
        inst.op(lambda: _code.install(cart))
    if cart is not None and cart.get("runtime") == "wasm":
        yield
        inst.op(lambda: _code.install_module(cart))
    if cart is not None and cart.get("path") and _lua.area() is not None:
        yield
        inst.op(lambda: _lua.install(cart["path"]))


def consent_steps(inst, consented):
    """`yield from` it: the install prompt's answer (`(app id,
    permissions, unreviewed)`, install_check's, or None when it asked
    nothing) recorded."""
    if consented is not None:
        yield
        yield from inst.consent().record_steps(
            consented[0], consented[1], consented[2] if len(consented) > 2 else None)


# -- the store's trust ----------------------------------------------------------------


def vouch(stage, entry, files):
    """cart_index.Install's `vouch`: the app at `stage` that may ask to be
    signed in is, from its landing on, what a reviewed index lists (signin.vouch),
    or one nobody checked."""
    try:
        man = json.loads(moy_store.read(stage + "/manifest.json"))
    except (OSError, ValueError):
        return
    cart = _perms.manifest_cart(man, entry["folder"], stage)
    signin = _perms.signin_of(cart)
    if signin is not None and _ci.is_reviewed(entry):
        signin.vouch(_perms.app_id(cart), files)
    elif signin is not None:
        signin.unvouched(_perms.app_id(cart))


def _mark(inst, folder, cid, on):
    cart = inst.find(folder)
    aid = _perms.app_id(cart if cart is not None else {"id": cid})
    if on:                              # it signs in nowhere, whatever its folder says it asks for
        import signin
        for a in (aid, _perms.app_id({"id": cid})):
            signin.unvouched(a, _console())
    return inst.consent().revoke(aid, on)


def revocations(inst, revoked):
    """The carts this store installed from an index just read whose version
    it revoked, marked in their consent records, and those it no longer
    revokes unmarked: `revoked` is cart_index.parse_index's, {index url:
    {id: [version, ...]}}. Only an index read now speaks, and only for the
    carts installed from it. The folders marked revoked."""
    root = inst.root()
    if not revoked or root is None:
        return []
    rec = inst.op(lambda: _ci.load_record(root))
    out = []
    for folder, entry in rec.items():
        gone = revoked.get(entry.get("index"))
        if gone is None:
            continue
        on = entry.get("version") in (gone.get(entry.get("id")) or ())
        _mark(inst, folder, entry.get("id"), on)
        if on:
            out.append(folder)
        elif gone.get(entry.get("id")):
            import signin                   # a version before this one may be the one withdrawn
            try:
                signin.landed(_perms.app_id(inst.find(folder) or {"id": entry.get("id")}), entry.get("files") or {})
            except (ValueError, TypeError, AttributeError) as e:        # a record somebody else wrote: the rest go on
                print("Moybyte pkg: %s's install record can't be read: %r" % (folder, e))
    return out


def revoked_rows(inst, rows):
    """`revocations` from rows a console with no screen listed (Get Carts'
    rows over web_addon.listing, each with the version its store holds,
    `had`): the page's own consent records marked to match."""
    out = []
    for r in rows:
        c, had = r["cart"], r.get("had")
        if had is None:
            continue
        on = _ci.is_revoked(c, had)
        _mark(inst, c["folder"], c["id"], on)
        if on:
            out.append(c["folder"])
    return out


def _official_here(root, ident):
    """The folder of the optional built-in or browser console add-on `ident`
    names (its id or its folder) where the store holds it, or None: a seed
    and an add-on the board installed itself have no install record, and
    `pkg remove` takes them as Get Carts does."""
    folder = ident if ident.endswith(".moy") else ident + ".moy"
    if _store.recorded(folder) and moy_store.exists(_cart_path(root, folder)):
        return folder
    return None


# -- the verbs ------------------------------------------------------------------------

class Stopped(Exception):
    """Ctrl-C on the face the command runs from."""


STAYS = 2                       # an install's code: a copy a person changed stays (cart_index.CHANGED)
STEP_MS = 8                     # an install's work in one step
KEEP_BYTES = 4096               # a cached index's bytes written in one step


class Pkg:
    """The verbs over `inst` (the install role's server, bound, with `carts()`
    the scanned shelf), writing to `out(text)` and `err(line)`. `ask(question,
    about, show)` is a yes or no from the user, the text `show` shown with the
    question and `about` its name (None: nobody to ask, a no), and
    `password(question, about, show)` the line they type, either ASKED where the
    terminal asks it as its prompt (the verb raises Asked, and its line runs
    again with the answer, the build that asked kept for it where `session`
    names the session); `stopped()` is True once Ctrl-C came. The transport is the install role's
    (`inst.net()`: the http worker's where it verifies, cart_index.Worker)."""

    def __init__(self, inst, out, err, ask=None, stopped=None, password=None, session=None):
        self.inst = inst
        self.session = session          # the asking session's (the door's JOB): its build kept (_KEPT)
        self.out = out
        self.err = err
        self.ask = ask
        self.password = password        # (question) -> the line typed, or None
        self.stopped = stopped or (lambda: False)
        self.held = False

    # -- the network ---------------------------------------------------------------

    def _net(self):
        return self.inst.net()

    def _online(self):
        """`yield from` it: the radio held and the link up, asked without
        waiting (the transport's `ready()`; `online()` where it has none)."""
        net = self.inst.net()
        if not self.held:
            if net is None:
                raise _ci.InstallError("This console has no network.")
            self.inst.hold()
            self.held = True
            yield                       # the radio's lease and its dial a frame each
        ready = getattr(net, "ready", None)
        up = ready() if ready is not None else net.online()
        while up is None:
            if self.stopped():
                raise Stopped()
            yield
            up = ready()
        if not up:
            raise _ci.InstallError(_ci.net_text(net, _ci.NO_WIFI))

    def release(self):
        if self.held:
            self.held = False
            self.inst.release()

    def _wait(self, job):
        """`yield from` it: `job` stepped to its end, a step a frame."""
        try:
            while job.step():
                if self.stopped():
                    raise Stopped()
                yield
        except BaseException:
            job.close()
            raise
        return job.data

    # -- the cache --------------------------------------------------------------------

    def _cache_path(self, url):
        key = hashlib.sha256(url.encode()).digest()
        return "%s/%s.json" % (_sibling_path(self.inst.root(), CACHE_DIR),
                               "".join("%02x" % b for b in key[:8]))

    def _cached(self, url):
        path = self._cache_path(url)

        def read():
            if not moy_store.exists(path):
                return None
            with open(path, "rb") as f:
                return f.read()
        return self.inst.op(read)

    def _keep(self, url, data):
        """`yield from` it: `data` cached for `url`, KEEP_BYTES a step (a
        card's write runs near 140 KB/s), beside it until whole, then put
        in its place."""
        path = self._cache_path(url)
        part = path + ".part"
        f = []

        def start():
            moy_store.mkdir(_sibling_path(self.inst.root(), CACHE_DIR))
            f.append(open(part, "wb"))
        self.inst.op(start)
        done = False
        try:
            for at in range(0, len(data), KEEP_BYTES):
                yield
                self.inst.op(lambda: f[0].write(data[at:at + KEEP_BYTES]))
            done = True
        finally:
            def end():
                f[0].close()
                if done:
                    moy_store.replace(part, path)
                else:
                    moy_store.remove(part)
            self.inst.op(end)

    def sources(self):
        return self.inst.op(lambda: _ci.load_indexes(self.inst.root(), self.inst.own()))

    def _fetch(self, url):
        """`yield from` it: `url`'s index, fetched, checked and cached: its
        carts."""
        yield from self._online()
        data = yield from self._wait(_ci.index_fetch(self._net(), url))
        yield
        revoked = {}
        carts = _ci.fitting(_ci.parse_index(data, url, self.inst.own(), revoked))
        yield
        for folder in revocations(self.inst, revoked):
            self.err("%s: its store took it back; it won't run until it is "
                     "removed or updated" % folder)
        yield from self._keep(url, data)
        return carts

    def carts(self, fetch=True):
        """`yield from` it: every cart the sources' indexes list, from the
        cache (a source it does not hold yet fetched when `fetch`)."""
        out = []
        for url in self.sources():
            yield                       # each source's read and its parse a frame apart
            data = self._cached(url)
            yield
            try:
                if data is not None:
                    out.extend(_ci.fitting(_ci.parse_index(data, url, self.inst.own())))
                elif fetch:
                    out.extend((yield from self._fetch(url)))
            except _ci.InstallError as exc:
                self.err("%s: %s" % (url, exc.text))
        return out

    # -- where a cart stands ------------------------------------------------------------

    def _rows(self, carts):
        """[(cart, plan, state)] for `carts` on this console."""
        inst = self.inst
        root = inst.root()
        chip, fmt = inst.chip()
        net = inst.net()
        ranges = bool(getattr(net, "ranges", False))
        parts = _ci.reads_parts(net)
        free = inst.op(inst.free)

        def scan():
            rec = _ci.load_record(root)
            out = []
            for c in carts:
                entry = rec.get(c["folder"])
                p = _ci.plan(c, chip, fmt, ranges, free, entry)
                folder = "%s/%s" % (root, c["folder"])
                present = moy_store.exists(folder)
                man = None
                if present and (entry is None or entry.get("id") != c["id"]
                                or _ci.is_official(c)):
                    try:
                        man = json.loads(moy_store.read(folder + "/manifest.json"))
                    except (OSError, ValueError):
                        man = None
                state = _ci.cart_state(c, p, entry, present, man)
                if state == "update":
                    _ci.make_room(root, c, p, free, entry, parts)
                out.append((c, p, state))
            return out
        return inst.op(scan)

    def _find(self, carts, ident):
        for c in carts:
            if c["id"] == ident or c["folder"] == ident:
                return c
        return None

    # -- the verbs ----------------------------------------------------------------------

    def update(self):
        bad = 0
        for url in self.sources():
            try:
                carts = yield from self._fetch(url)
                self.out("%s: %d carts%s\n" % (url, len(carts),
                                               ", signed" if carts and carts[0]["signed"]
                                               else ""))
            except _ci.InstallError as exc:
                self.err("%s: %s" % (url, exc.text))
                bad += 1
        return 1 if bad else 0

    def list(self, words=()):
        carts = yield from self.carts()
        words = [w.lower() for w in words]
        n = 0
        for c, _p, state in self._rows(carts):
            if words:
                hay = " ".join([c["id"], c["name"], c.get("description") or ""]
                               + list(c.get("tags") or ())).lower()
                if not all(w in hay for w in words):
                    continue
            n += 1
            self.out("%s %d %s %s\n" % (c["id"], c["version"],
                                        "-" if state == "get" else state, c["name"]))
        return 0 if n or not words else 1

    def install(self, idents, yes=False, carts=None):
        if carts is None:
            carts = yield from self.carts()
        have = installed_ids(self.inst.carts())
        todo = []
        for ident in idents:
            c = self._find(carts, ident)
            if c is None:
                self.err("%s: no cart shelf lists it" % ident)
                return 1
            try:
                chain = _ci.needs(carts, c, have)
            except _ci.InstallError as exc:
                self.err("%s: %s" % (ident, exc.text))
                return 1
            for d in chain:
                if d not in todo:
                    todo.append(d)
        yield
        rows = dict((r[0]["id"], r) for r in self._rows(todo))
        yield
        free, stays = self.inst.free(), 0
        for c in todo:
            yield
            _c, p, state = rows[c["id"]]
            if state == "installed" and not (_ci.is_reviewed(c) and again(self.inst, c["folder"])):
                self.out("%s %d is installed\n" % (c["id"], c["version"]))
                continue
            if state == "taken":
                self.err("%s: another cart has its folder %s" % (c["id"], c["folder"]))
                return 1
            why = blocker(self.inst, c, p, free, runs_here(self.inst, c),
                          fit_why(self.inst, c, p))
            if why is not None:
                self.err("%s: %s" % (c["id"], why))
                return 1
            code = yield from self._one(c, p, yes)
            if code == STAYS:
                stays = 1                 # a person's own copy: the others still go on
            elif code:
                return code
            free = self.inst.free()
        return stays

    def _licences(self, c, p, yes):
        """The external files whose licence the user accepted: all of them,
        or None when one was not."""
        accepted = []
        for e in p["external"]:
            ref = e["licence"]
            yield from self._online()
            text = _ci.as_text((yield from self._wait(_ci.licence_fetch(self._net(), c, ref))))
            ok = self._yes("Agree?", c, "%s needs %s, under this licence:\n\n%s\n" % (
                c["name"], e["path"], text.rstrip("\n")), yes)
            if ok is ASKED:
                raise Asked()
            if not ok:
                return None
            accepted.append(e["path"])
        return accepted

    def _one(self, c, p, yes):
        key = json.dumps(c)
        kept = _KEPT.pop(self.session, None) if self.session is not None else None
        if kept is not None and kept[0] != key:
            _drop(kept[1])
            kept = None
        if kept is not None:
            _key, job, consented = kept         # its licences accepted, or it was not begun
        else:
            job, consented = yield from self._start(c, p, yes)
            if job is None:
                return 1
        stepped_through = False
        try:
            while job.step(STEP_MS):
                yield
                if job.asking is not None:
                    self.release()
                    show = "".join(ln + "\n" for ln in job.asking)
                    locked = gated(self.inst, job.asking)
                    why = self._gate(c, show) if locked else None
                    ok = why is None and self._yes("Install?", c, show, yes, locked)
                    if why is ASKED or ok is ASKED:
                        if self.session is not None:
                            _KEPT[self.session] = (key, job, consented)
                            stepped_through = True
                        else:
                            _drop(job)
                        raise Asked()
                    if why is not None:
                        job.cancel()
                        self.err("%s: %s" % (c["id"], why))
                    elif ok:
                        job.agree()
                    else:
                        job.cancel()
                elif self.stopped() and job.cancel():
                    raise Stopped()
            stepped_through = True
        finally:
            if not stepped_through:
                land_now(self.inst, job, consented[0] if consented else None)
            self.release()
        if not job.path:
            off = old_off(self.inst, job)
            self.err("%s: %s" % (c["id"], (job.error + (" " + _ci.OLD_OFF if off else "")) if job.error
                                 else "Not installed. " + (_ci.OLD_OFF if off else "Nothing changed.")))
            return STAYS if job.error == _ci.CHANGED else 1
        yield from through(landed(self.inst, job.path, consented[0] if consented else None))
        self.out("%s %d installed: %s\n" % (c["id"], c["version"], job.report()))
        return 0

    def _start(self, c, p, yes):
        """`yield from` it: cart `c`'s install begun, its licences accepted:
        `(job, consented)`, the list the install prompt's check fills; None
        for the job where a licence was not accepted."""
        accepted = yield from self._licences(c, p, yes)
        if accepted is None:
            self.err("%s: %s" % (c["id"], _ci.NO_LICENCE))
            return None, None
        yield from self._online()
        arc = 0
        for e in p["external"]:
            arc += e["archive"]["size"]
        mem = self.inst.memory()
        keep = "store" if (arc and mem is not None
                           and mem[1] < ARCHIVE_RAM_SHARE * arc) else "ram"
        consented = []

        def ask(stage, ahead=False):
            got = install_check(self.inst, stage, c["folder"], self.inst.carts(), c, ahead)
            consented[:] = [(got[0], got[1], got[3])]
            return got[2]

        job = _ci.Install(c, p, self.inst.net(), self.inst.root(), self.inst.op,
                          accepted, archive=keep, keep=self.inst.keep(), ask=ask, vouch=vouch)
        self.out("Getting %s %d (%s)%s\n" % (c["id"], c["version"], size_text(p["download_bytes"]),
                                              ". " + _ci.OFF_FIRST if p["over"] else ""))
        return job, consented

    def _yes(self, question, c, show, yes, shown=False):
        """Whether the user says yes to `question` about cart `c`, or ASKED.
        `show` is what it is about, shown with it: a run that holds its answer
        shows it no more, so the answer is named for the text (`_named`), and
        what changed meanwhile is shown and asked. `shown`: the password's
        question showed it."""
        if yes or self.ask is None:
            if not shown:
                self.out(show)
            return yes
        return self.ask(question, _named(c, show), "" if shown else show)

    def _gate(self, c, show):
        """None when the prompt `show` of cart `c`, an unreviewed Python one
        (`gated`), may be answered; else why not: the console's password not
        typed right, or nobody here to type it; ASKED where the terminal asks
        for it."""
        if self.password is None:
            self.out(show)
            return NO_PASSWORD
        typed = self.password("The console's password:", "password " + _named(c, show), show)
        if typed is ASKED:
            return ASKED
        return None if typed and self.inst.unlock(typed) else WRONG_PASSWORD

    def remove(self, idents):
        inst = self.inst
        code = 0
        for ident in idents:
            folder = inst.op(lambda: _ci.find_installed(inst.root(), ident)
                             or _official_here(inst.root(), ident))
            if folder is None:
                self.err("%s: %s" % (ident, "a core cart, which a console keeps"
                                     if _store.is_core(ident) else "not installed by pkg"))
                code = 1
                continue
            yield from through(removed(inst, folder))
            self.out("%s removed\n" % ident)
        return code

    def upgrade(self, yes=False):
        carts = yield from self.carts()
        ids = [c["id"] for c, _p, state in self._rows(carts) if state == "update"]
        if not ids:
            self.out("Nothing to upgrade.\n")
            return 0
        return (yield from self.install(ids, yes, carts))
