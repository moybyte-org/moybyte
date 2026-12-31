# Map (grep -n a name to jump there):
#   chunks                      a service's scripts in load order, as moycore.svc_start takes them
#   need                        the bytes a manifest's service needs (THE NEED); stamp, what a recorded need holds for
#   Service                     one app's service on this board
#   Services                    the services this board runs, made at the host's start
#   -- the carts                the installed apps whose manifests name a service
#   -- on and off               the page's switches (service_run): Services.boot, Services.keys_changed
#   -- a service's life         Services.room (THE BUDGET, THE FLOOR) and Services.start
#   -- the need                 a start that ended for memory recorded; Services.retry, Services.report
#   -- restarts                 the restart policies and their backoff
#   -- the loop                 Services.turn, the store host's turn; Services.call, a console call answered
#   make                        the board's services, or None where its image runs none
"""The Zero's on-board services (#256): an installed app's service runs on
this board while the app's window runs in the browser the board serves.

Moy Mesh is the case it is built for: its service holds the board's LoRa
radio and keeps listening with no browser open (a base station), and a page
that opens Moy Mesh talks to it over the live socket's apps' channel 'm'
(native/moy_net/moy_live_svc.c), whose page half (moy_svc_web.c) keeps the
page from starting a service of its own (runtime/system/scheduler.py's
`on_board`).

WHAT RUNS. A Lua app's own service (`"moybyte": {"entries": {"service":
"<file>.lua"}}`), as the console runs one (runtime/system/scheduler.py's
`as_service`, `wants_autostart`): its shared scripts (its `sources` before
its main) and then its entry, each a chunk, on moycore's service tier
(native/moycore/moycore_svc.h), on a task of its own; no cart runs here. A
service runs under the grant its manifest's
permissions make (native/moy_app: `prefs`, the device handles its `lora`
reaches). The consent records its page answers are kept in this board's
settings (runtime/carts/moy_sync.py's key_class, `headless`): a service starts
by itself only where one holds a yes to its app (`asked`), and runs under its
manifest as written.

ON AND OFF. The console's rule (runtime/system/scheduler.py's ON AND OFF):
the settings' `service_run` {service name: on}, keyed by the app's cart id
(scheduler.service_name), outranks the manifest: on, the service starts at
boot whatever its manifest asks; off, it does not; with no choice kept it
starts where its app asks for `autostart` and its person said yes to it, at
its install or its first run on the page, or by the switch. This board has no screen, so the
switches are the Services page of the page it serves (owner, 2026-12-04):
they cross to this store and back (runtime/carts/moy_sync.py's
HEADLESS_KEYS), and a switch the page moves starts or stops the service at
once, as a console's Services page does (`keys_changed`). A start by hand
(the shell's `service start`) is a person's and is not refused.

THE BUDGET. The board gives its services the RAM board.toml's [services]
names (moycore.svc_budget(): every service's state summed, the allocator's
cap, moycore_svc.h's THE BUDGET). A start is admitted only where what is
left holds what the service needs (its manifest's `service_kib`, else
LUA_SVC_NEED, the console's figure for a start, else more where a start
of it ended for memory: THE NEED), and, on a board with THE FLOOR
(moycore.svc_room(), the C3), where the internal heap keeps the floor free
once the start's COST (and the first start's FIRST) and the budget's whole
room are taken from it (`room`). Else it is refused, "not enough memory"
(NO_MEMORY, the reason in the log), the refusal kept (`refused`) and told
to the page (THE REPORT), whose Settings, Running in the background, is where its person
chooses what to turn off; the app's service runs in the page while a page
has it open, as it does on a board that runs none. A refused service that
wants to run is started again when something gives memory back (`retry`:
the SSH server switched off, another service's end). A service that ends
(an error, the budget reached) is no longer served, and the page runs it
there from its next open.

THE REPORT. What the page's Settings, Running in the background, shows of the board's RAM
(`report`): the internal heap's free KiB, each running service's (its
state now, its COST), the SSH server's (device/zero_shell.py's `ram`), and
the services and the server refused for memory, as JSON the store host
hands the live socket (moy_net.live_report), which says it to the page in
'H' when it changes.

THE NEED. A service whose state ended for memory ("not enough memory": its
state asked for more than its cap or the budget left, moycore_svc_info's
`need`) cost the board its whole budget on the way, and on the C3 a dent in
the one internal heap that SSH and an import share, beside whatever started
with it. So the bytes it asked for are kept in the settings (NEED_KEY, a
BOARD key: {app id: [bytes, stamp]}) and every later start of it is refused
by THE BUDGET's rule before it allocates anything. The record holds while
its stamp does (`stamp`: the app's version, its scripts' signed chunks and
this image's build), so an update of either is tried again; a start by hand
or the Services switch turned on is a person's, which forgets it. Nothing
of a refused start is made: the app ABI's state (moy_app.kernel, in the
C3's one internal heap for good) waits for the first start that runs.

THE ROWS. The app's prefs are the kernel's apps' prefs (moy_app.kernel,
native/moy_spine/moy_settings.h's THE APPS' PREFS), each app's read from its
own folder's prefs file (moy_docs.PREFS_NAME) at the start and written back
as a service changes them (`turn`). A served app's rows cross to the page's
store over the live socket and back (native/moy_net/moy_svc_prefs.c), so its
window reads what its service wrote. The settings rows (the kernel's too)
are the board's own: its switches and records, which the webhost's system
root reads and writes (device/moy_webhost.py's StoreSystem).

RESTARTS. The console's rule (runtime/system/scheduler.py's RESTART
POLICIES): a service's policy, the settings' `service_restart` {app id:
never | on-crash | always} (the board's shell `service policy` sets one),
else its manifest's `restart`, else `never`, says what follows an end nobody
asked for; the restart waits RESTART_WAITS_MS by the ends in a row, the last
for every later one, and a run of RESTART_HEAL_MS before its end, or a start
by hand, starts the row afresh. Every start, end and restart is a line of the
OS log.

THE CALLS. What a service asks the console (moycore_svc.h, CONSOLE CALLS)
waits on the VM's queue, which `turn` serves on the store host's loop: the
console's name, its clock, the app's own keys (runtime/system/app_keys.py);
any other call is refused.
"""

import json
import os
import time

import moy_evq as _E
from moy_store_base import cart_path as _cart_path
import lua_code as _lua

try:
    import moy_log as _L
except ImportError:  # pragma: no cover - every image with services has it
    _L = None

ENTRY = "service"
LUA_SVC_NEED = 40 << 10         # runtime/system/sched_lua.py's: a service at its start
SVC_EXITED = 4                  # moycore_svc.h's MOYCORE_SVC_EXITED
INFO, ERR = 6, 3
CALLS_MAX = 16                  # console calls answered a turn
# The console's restart rule (runtime/system/scheduler.py: MOY_RESTART_*,
# RESTART_KEY, POLICIES), which tests/test_zero_svc.py holds these to.
RESTART_WAITS_MS = (1000, 60000, 300000, 1800000)
RESTART_HEAL_MS = 3600000
RESTART_KEY = "service_restart"
NEVER, ON_CRASH, ALWAYS = "never", "on-crash", "always"
POLICIES = (NEVER, ON_CRASH, ALWAYS)
RUN_KEY = "service_run"         # the console's ON AND OFF switches
CONSENT_KEY = "consent"         # the page's answers (app_perms.KEY)
UNASKED = "nobody said yes to its service yet: turn it on in Settings, Running in the background"
NEED_KEY = "service_need"       # THE NEED: {app id: [bytes, stamp]}
WARNING = 4
NO_MEMORY = "not enough memory"   # a start THE BUDGET or THE FLOOR refused


def runtime():
    """moycore's services where this image runs them, else None."""
    try:
        import moycore
    except ImportError:
        return None
    return moycore if hasattr(moycore, "svc_start") else None


def _ticks():
    return time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.time() * 1000)


def unix_now(t=time):
    """`moybyte.clock()`: Unix seconds, as runtime/system/wallclock.py's
    `now` answers on a console, where a board's `time.time()` counts from
    2000."""
    return int(t.time()) + (946684800 if t.gmtime(0)[0] == 2000 else 0)


def _ticks_diff(a, b):
    return time.ticks_diff(a, b) if hasattr(time, "ticks_diff") else a - b


def _ticks_add(a, ms):
    return time.ticks_add(a, ms) if hasattr(time, "ticks_add") else a + ms


def _log(level, pid, text):
    print("ZERO svc:", text)
    if _L is not None:
        _L.write(level, pid, text)


def _read(path):
    with open(path) as f:
        return f.read()


def _shaped(m):
    """Whether `m` is a manifest: an object, "moybyte" one too. Fields of
    another kind than theirs go, as the shelf reads none (moy_cat.c, vkind)."""
    if not isinstance(m, dict) or not isinstance(m.get("moybyte"), dict):
        return False
    for at, k, kind in ((m["moybyte"], "permissions", list), (m, "sources", list), (m, "main", str),
                        (m, "id", str), (m, "title", str)):
        if k in at and not isinstance(at[k], kind):
            del at[k]
    return True


def entry_of(m):
    """The Lua service entry manifest `m`'s `moybyte` names, or None
    (scheduler.entry_of's rule, Lua alone)."""
    got = (m.get("moybyte") or {}).get("entries")
    f = got.get(ENTRY) if isinstance(got, dict) else None
    if not isinstance(f, str) or not f.endswith(".lua") or f[0] == "/" or ".." in f.split("/"):
        return None
    return f


def chunks(folder, m, entry):
    """The service's scripts in load order, as moycore.svc_start takes them:
    the shared ones (its `sources` before its main, the entry not among
    them), then the entry, named after the service (scheduler.as_service).
    A script with its signed chunk beside it is that chunk's offset in the
    code area (`installed_chunk`), else its text."""
    out = []
    main = m.get("main")
    key = service_name(m)
    names = []
    for n in m.get("sources") or ():
        if n == main:
            break
        if isinstance(n, str) and n != entry and n.endswith(".lua"):
            names.append(n)
    after = []
    for n in names + [entry]:
        src = _script(folder, key, n, after)
        if isinstance(src, int) and len(after) < MAX_AFTER:
            after.append(src)
        out.append((src, None if n == entry else "@" + n))
    return out


# THE CODE AREA (native/moy_store/code_area.md section 5, #320). A script
# `x.lua` whose app carries `x.luac` beside it, the release's signed chunk of
# it, runs from the store's code area with its code in place, through
# runtime/carts/lua_code.py (the consoles' body too): neither copy passes
# through this heap, which on the C3 cannot hold Moy Mesh's scripts as text.
# A service's scripts' images share their strings: each is built after the
# images of the scripts before it, in the order the service loads them. Where
# any step fails (no area, no key, no room) the script is read as its text.
CHUNK = _lua.CHUNK
MAX_AFTER = 3                   # images one is built after (moy_code.h's MOY_CODE_AFTER)
installed_chunk = _lua.installed_chunk
_tag = _lua.tag


def _script(folder, key, name, after=()):
    at = installed_chunk(key + "/" + name, folder + "/" + name + CHUNK, after)
    return at if at is not None else _read(folder + "/" + name)


def service_name(m):
    """The name manifest `m`'s service is switched under: its cart's id
    (scheduler.service_name)."""
    return m.get("id") or m.get("title") or "service"


def need(m, budget=None):
    """The bytes manifest `m`'s service needs to run: its `service_kib`
    (docs/app_api_v1.md section 7), else a service's start (LUA_SVC_NEED),
    which a board whose whole `budget` is less holds to that budget (the C3:
    THE FLOOR charges a start the budget's whole room)."""
    kib = (m.get("moybyte") or {}).get("service_kib")
    if isinstance(kib, int) and not isinstance(kib, bool) and kib > 0:
        return kib << 10
    return min(LUA_SVC_NEED, budget) if budget else LUA_SVC_NEED


def stamp(folder, m):
    """What a recorded need of manifest `m`'s service holds for (THE NEED):
    its app's version, the tag of each of its scripts' signed chunks in
    `folder` (0 for a script with none) and this image's build."""
    try:
        import moy_kernel
        build = moy_kernel.build()
    except (ImportError, AttributeError):
        build = 0
    entry = entry_of(m)
    names = [n for n in (m.get("sources") or ()) if isinstance(n, str) and n.endswith(".lua")]
    tags = [_tag(folder + "/" + n + CHUNK) or 0 for n in names + [entry]]
    return "%s/%s/%d" % (m.get("version"), ".".join("%d" % t for t in tags), build)


class Service:
    """One app's service on this board."""

    def __init__(self, app_id, folder, perms):
        self.app_id = app_id
        self.folder = folder
        self.perms = perms
        self.pid = 0
        self.h = 0              # its moycore handle while it lives
        self.grant = None
        self.why = ""           # why it ended or was refused
        self.started = 0        # time.ticks_ms() at its start
        self.asked = False      # its end was asked for (`stop`)


class Services:
    """The services this board runs, over the kernel's settings rows, apps'
    prefs and app ABI state, made at the host's start."""

    def __init__(self, carts_root):
        import moy_app
        import moy_docs
        import moy_spine
        self.root = carts_root
        self.svc = runtime()
        self.names = {}         # cart folder -> the ids its service's settings go by
        self.rows = moy_spine.kernel_settings(self._save, True)
        self.rows.adopt(moy_docs.load_system(carts_root))
        self.prefs = moy_spine.kernel_prefs(self._save_prefs, True)
        for ns, text in moy_docs.load_prefs(carts_root):
            try:
                self.prefs.rows(ns).load_file(text)
            except ValueError as e:
                print("ZERO svc: the prefs of %s were not read: %s" % (ns, e))
        self._app = None
        self.running = {}       # app id -> Service
        self.down = {}          # app id -> its ends in a row (RESTARTS)
        self.pending = {}       # app id -> (ticks_ms due, folder, manifest)
        self.refused = {}       # app id -> why, refused for memory (THE BUDGET)
        self.on_freed = None    # called when a service's end gave memory back
        self.seen = self._switches()    # the switches last acted on (ON AND OFF)

    @property
    def app(self):
        """The app ABI's state: the kernel's on a board, its prefs the
        kernel's apps' prefs; a host's own over the same prefs
        (runtime/shell/console.py's _app_abi). Made at the first start (THE
        NEED: a board whose every service is refused never makes it), and
        kept: the kernel's lives for good."""
        if self._app is None:
            import moy_app
            kernel = getattr(moy_app, "kernel", None)
            self._app = kernel(True) if kernel is not None else moy_app.App(self.prefs)
        return self._app

    def _save_prefs(self, ns):
        import moy_docs
        try:
            moy_docs.save_prefs_rows(ns, self.prefs.rows(ns), self.root)
        except OSError as e:
            print("ZERO svc: the prefs of %s were not written:" % ns, e)
            return False
        return True

    def _save(self):
        import moy_docs
        try:
            moy_docs.save_system_rows(self.rows, self.root)
        except OSError as e:
            print("ZERO svc: the settings were not written:", e)
            return False
        return True

    # -- the carts --------------------------------------------------------------

    def installed(self):
        """(app id, folder, manifest) of each installed app declaring a Lua
        service."""
        import moy_app
        out = []
        try:
            names = os.listdir(self.root)
        except OSError:
            return out
        for name in names:
            folder = _cart_path(self.root, name)
            try:
                m = json.loads(_read(folder + "/manifest.json"))
            except (OSError, ValueError, MemoryError):
                continue
            if _shaped(m) and m.get("runtime") == "lua" and entry_of(m):
                app_id = moy_app.id_for(m.get("id"), m.get("title"))
                self.names[name] = (service_name(m), app_id)
                out.append((app_id, folder, m))
        return out

    def boot(self):
        """The services switched on, and those with no choice kept whose
        app asks for `autostart` with its person's yes, started (the console's
        rule, scheduler.wants_autostart); one with no yes says so in the log.
        Answers the app ids started."""
        out = []
        self.seen = self._switches()
        for app_id, folder, m in self.installed():
            if self.wants(m, app_id) and self.start(app_id, folder, m) is not None:
                out.append(app_id)
        return out

    def asked(self, app_id):
        """Whether app `app_id`'s person said yes to it and to its start by
        itself: a consent record that is not revoked, `autostart` not turned
        off in it (app_perms.Consent)."""
        rows = self.rows.get(CONSENT_KEY, None)
        rec = rows.get(app_id) if isinstance(rows, dict) else None
        return isinstance(rec, dict) and not rec.get("revoked") \
            and "autostart" not in (rec.get("off") or ())

    # -- on and off (ON AND OFF) ---------------------------------------------------

    def _switches(self):
        rows = self.rows.get(RUN_KEY, None)
        return dict(rows) if isinstance(rows, dict) else {}

    def choice(self, m):
        """Whether manifest `m`'s service was switched on (True) or off
        (False); None where nobody chose."""
        got = self._switches().get(service_name(m))
        return got if got is True or got is False else None

    def wants(self, m, app_id):
        """Whether app `app_id`'s service (manifest `m`) starts at boot: its
        switch, else its app's `autostart` and its person's yes."""
        chose = self.choice(m)
        if chose is not None:
            return chose
        if "autostart" not in ((m.get("moybyte") or {}).get("permissions") or ()):
            return False
        if self.asked(app_id):
            return True
        _log(ERR, None, "%s: %s" % (app_id, UNASKED))
        return False

    def keys_changed(self, keys):
        """The settings keys a page's batch changed (moy_webhost.StoreSystem's
        `on_keys`): the services whose switch moved started or stopped."""
        if RUN_KEY in keys:
            self.switched()

    def switched(self):
        """Each service whose switch moved since the last look, as a
        console's Services page turns one (console_services.turn): its ends
        in a row and pending restart forgotten, then on, started; off,
        stopped. Answers [(app id, on)] of the ones moved."""
        now = self._switches()
        out = []
        for app_id, folder, m in self.installed():
            name = service_name(m)
            on = now.get(name)
            if on is self.seen.get(name) or (on is not True and on is not False):
                continue
            out.append((app_id, on))
            self.down.pop(app_id, None)
            self.pending.pop(app_id, None)
            if on:
                self.forget_need(app_id)
                self.start(app_id, folder, m)
            else:
                self.stop(app_id)
        self.seen = now
        return out

    # -- a service's life ----------------------------------------------------------

    def room(self, need, asked=0):
        """Why a service needing `need` bytes does not fit the board, or
        None: THE BUDGET's room, then THE FLOOR where the board keeps one;
        `asked`, what its last start asked for when it ended for memory (THE
        NEED), which a board with no budget refuses outright: its cap
        refused it."""
        budget, held = self.svc.svc_budget()
        need = max(need, asked)
        if budget is not None and budget - held < need:
            return ("%s: it needs %d KB and this board gives its services %d KB, %d KB of it free"
                    % (NO_MEMORY, (need + 1023) >> 10, budget >> 10, (budget - held) >> 10))
        if budget is None and asked:
            return "%s: it ran out at its last start, asking for %d KB" % (NO_MEMORY, (asked + 1023) >> 10)
        got = self.svc.svc_room() if hasattr(self.svc, "svc_room") else None
        if got is not None:
            free, floor, cost, first = got
            charge = cost + (first if self._app is None else 0) + (
                budget - held if budget is not None else need)
            if free - charge < floor:
                return ("%s: it would take %d KB of the %d KB free, and a page needs %d KB"
                        % (NO_MEMORY, (charge + 1023) >> 10, free >> 10, floor >> 10))
        return None

    def start(self, app_id, folder, m):
        """App `app_id`'s service started from `folder` (manifest `m`) and
        served to the page's windows: its pid, or None with the reason
        logged, the app then running its service in the page."""
        import moy_app
        if app_id in self.running:
            return self.running[app_id].pid
        perms = tuple((m.get("moybyte") or {}).get("permissions") or ())
        s = Service(app_id, folder, perms)
        pid = _L.spawn(app_id) if _L is not None else 1
        s.pid = pid
        why = (self.room(need(m, self.svc.svc_budget()[0]), self.needs(app_id, folder, m))
               if self.svc is not None else "this image runs no Lua services")
        if why is None:
            try:
                src = chunks(folder, m, entry_of(m))
            except OSError as e:
                why = "its scripts do not read: %s" % e
            except MemoryError:
                # The C3's Python heap is one block of 64 KB that never
                # grows (zero_host.py): scripts longer than its free room
                # leave the service to the page, never the boot.
                why = "its scripts do not fit this board's memory"
        if why is not None:
            s.why = why
            if why.startswith(NO_MEMORY):
                self.refused[app_id] = why
            _log(ERR, pid, "%s: %s" % (app_id, why))
            return None
        self.refused.pop(app_id, None)
        roles, kind = moy_app.policy(perms)
        self._prefs_table()
        try:
            s.grant = self.app.grant(app_id, roles, kind=kind, ns=app_id, run=True,
                                     owner=pid)
            self.app.grant_devs(s.grant, perms, folder)
            recv = (m.get("moybyte") or {}).get("receives")
            recv = "\n".join(r for r in recv if isinstance(r, str)) if isinstance(recv, list) else ""
            _E.open(pid, app_id, recv, False, "alarms" in perms, "notifications" in perms)
            s.h = self.svc.svc_start(pid, app_id, src, None, self.app.run(s.grant, roles))
        except (OSError, ValueError) as e:
            s.why = "its start: %s" % e
            _log(ERR, pid, "%s: %s" % (app_id, s.why))
            self._end(s)
            return None
        s.started = _ticks()
        self.running[app_id] = s
        self._serve(app_id, True)
        _log(INFO, pid, "%s: started on this board" % app_id)
        return pid

    # -- the need (THE NEED) ----------------------------------------------------------

    def _needs(self):
        rows = self.rows.get(NEED_KEY, None)
        return dict(rows) if isinstance(rows, dict) else {}

    def needs(self, app_id, folder, m):
        """The bytes a start of app `app_id`'s service (from `folder`,
        manifest `m`) asked for when it last ended for memory, 0 where none
        is kept or the record's stamp is not this one's."""
        got = self._needs().get(app_id)
        if (isinstance(got, list) and len(got) == 2 and isinstance(got[0], int)
                and got[1] == stamp(folder, m)):
            return got[0]
        return 0

    def forget_need(self, app_id):
        rows = self._needs()
        if rows.pop(app_id, None) is not None:
            self.rows.set(NEED_KEY, rows)

    def _record_need(self, s, asked):
        for got, folder, m in self.installed():
            if got == s.app_id:
                rows = self._needs()
                rows[s.app_id] = [asked, stamp(folder, m)]
                self.rows.set(NEED_KEY, rows)
                _log(ERR, s.pid, "%s: it asked for %d KB: not started on this board again "
                     "until it or this image changes" % (s.app_id, (asked + 1023) >> 10))
                return

    def retry(self):
        """Each service refused for memory that still wants to run started
        again (something gave memory back): the app ids started."""
        out = []
        for app_id, folder, m in self.installed():
            if app_id in self.refused and app_id not in self.running:
                if not self.wants(m, app_id):
                    self.refused.pop(app_id, None)
                elif self.start(app_id, folder, m) is not None:
                    out.append(app_id)
        return out

    def report(self, ssh=None):
        """THE REPORT: the board's RAM as the page's Settings shows it, a
        JSON text. `ssh`: the SSH server's (bytes, refused) where the image
        carries one (device/zero_shell.py's `ram`)."""
        got = self.svc.svc_room() if hasattr(self.svc, "svc_room") else None
        cost = got[2] if got is not None else 0
        ram = {}
        for app_id, s in self.running.items():
            info = self.svc.svc_info(s.h) if s.h else None
            if info is not None and info[0] != SVC_EXITED:
                ram[app_id] = (info[2] + cost + 1023) >> 10
        no = sorted(self.refused)
        if ssh is not None:
            ram["ssh"] = (ssh[0] + 1023) >> 10
            if ssh[1]:
                no.append("ssh")
        out = {"ram": ram, "no": no}
        if got is not None:
            out["free"] = got[0] >> 10
        return json.dumps(out)

    def stop(self, app_id):
        """App `app_id`'s service told to stop (its `moy_stop`); its end is
        the next turns', and asked for: no restart follows."""
        self.pending.pop(app_id, None)
        self.refused.pop(app_id, None)
        s = self.running.get(app_id)
        if s is not None and s.h:
            s.asked = True
            self.svc.svc_stop(s.h)

    def start_by_hand(self, app_id):
        """App `app_id`'s service started by hand (the shell's `service
        start`): its ends in a row forgotten (RESTARTS). Its pid, or None
        with the reason logged."""
        self.down.pop(app_id, None)
        self.pending.pop(app_id, None)
        self.forget_need(app_id)
        for got, folder, m in self.installed():
            if got == app_id:
                return self.start(app_id, folder, m)
        return None

    def restart_by_hand(self, app_id):
        """App `app_id`'s service started again by hand once its asked end
        is reaped (`turn`)."""
        self.down.pop(app_id, None)
        for got, folder, m in self.installed():
            if got == app_id:
                self.pending[app_id] = (_ticks(), folder, m)

    # -- restarts --------------------------------------------------------------

    def policy(self, app_id, m=None):
        """App `app_id`'s service's restart policy: the person's, else the one
        its manifest `m` asks for, else NEVER."""
        rows = self.rows.get(RESTART_KEY, None)
        got = rows.get(app_id) if isinstance(rows, dict) else None
        if got in POLICIES:
            return got
        got = m["moybyte"].get("restart") if m else None
        return got if got in POLICIES else NEVER

    def set_policy(self, app_id, policy):
        """App `app_id`'s service's restart policy set in the settings."""
        if policy not in POLICIES:
            raise ValueError("no restart policy %r" % (policy,))
        rows = self.rows.get(RESTART_KEY, None)
        rows = dict(rows) if isinstance(rows, dict) else {}
        rows[app_id] = policy           # NEVER too: it stands before the manifest's
        self.rows.set(RESTART_KEY, rows)
        if policy == NEVER:
            self.pending.pop(app_id, None)      # one that waits stays down

    def _unasked(self, s, code):
        """What follows service `s`'s end nobody asked for: True where a
        restart waits its back-off."""
        for got, folder, m in self.installed():
            if got == s.app_id:
                break
        else:
            return False
        pol = self.policy(s.app_id, m)
        if pol == NEVER or (pol == ON_CRASH and code == 0):
            return False
        n = self.down.get(s.app_id, 0)
        if _ticks_diff(_ticks(), s.started) >= RESTART_HEAL_MS:
            n = 0
        self.down[s.app_id] = n + 1
        ms = RESTART_WAITS_MS[min(n, len(RESTART_WAITS_MS) - 1)]
        _log(WARNING if code else INFO, s.pid,
             "%s: %s: restart in %d s (end %d in a row)" % (s.app_id, pol, ms // 1000, n + 1))
        self.pending[s.app_id] = (_ticks_add(_ticks(), ms), folder, m)
        return True

    def _restarts(self):
        due = [i for i in self.pending if i not in self.running
               and _ticks_diff(_ticks(), self.pending[i][0]) >= 0]
        if not due:
            return
        for app_id in due:
            del self.pending[app_id]
        for app_id, folder, m in self.installed():      # as it is now: updated meanwhile, or gone
            if app_id in due:
                self.start(app_id, folder, m)

    def _prefs_table(self):
        # What the first start makes for good (the served apps' prefs
        # table, the app ABI's state, its grant table) is made before the
        # service's state, so it lies below what the stop gives back and
        # the C3's free heap stays one run (THE HEAP'S SHAPE in zero_host).
        import moy_net
        fn = getattr(moy_net, "live_prefs", None)
        if fn is not None:
            fn()

    def _serve(self, app_id, on):
        import moy_net
        fn = getattr(moy_net, "live_serve", None)
        if fn is not None:
            fn(app_id, on)

    def _end(self, s):
        if s.grant is not None:
            self.app.end(s.grant)
            s.grant = None
        try:
            _E.close(s.pid)
        except OSError:
            pass

    def info(self):
        """[(app id, pid, state, heap, why)] of the services, for `mem`."""
        out = []
        for app_id, s in self.running.items():
            got = self.svc.svc_info(s.h) if s.h else None
            out.append((app_id, s.pid, got[0] if got else SVC_EXITED, got[2] if got else 0,
                        got[5] if got else s.why))
        return out

    # -- the loop ----------------------------------------------------------------------

    def turn(self):
        """The store host's turn: the VM's queue served (the hops the
        services' rows ask for, their console calls answered), a prefs
        write a service made saved, and an ended service reaped, its app no
        longer served."""
        if not self.svc.svc_tasks():
            self.svc.svc_step()             # a host's: no task of their own
        self._answer()
        if self.rows.dirty():
            self.rows.flush()
        self.prefs.flush()
        ended = False
        for app_id in list(self.running):
            s = self.running[app_id]
            got = self.svc.svc_info(s.h)
            if got is not None and got[0] != SVC_EXITED:
                continue
            code = got[1] if got is not None else 0
            asked = got[8] if got is not None and len(got) > 8 else 0
            if got is not None:
                s.why = got[5] or "exited %d" % code
                self.svc.svc_reap(s.h)
            s.h = 0
            ended = True
            del self.running[app_id]
            self._serve(app_id, False)
            self._end(s)
            _log(INFO if not code else ERR, s.pid,
                 "%s: ended on this board: %s" % (app_id, s.why))
            if asked:
                self._record_need(s, asked)
            elif not s.asked:
                self._unasked(s, code)
        if ended:
            self.retry()
            if self.on_freed is not None:
                self.on_freed()
        if self.pending:
            self._restarts()

    def _answer(self):
        for _ in range(CALLS_MAX):
            if not _E.serve():
                return
            req = _E.next_call()
            if req is None:
                return
            ticket, pid, name, args = req
            ans = None
            try:
                ans = json.dumps(self.call(pid, name, json.loads(args)))
            except Exception as exc:  # noqa: BLE001 -- refused, the service told
                _log(ERR, pid, "%s: %s: %s" % (name, type(exc).__name__, exc))
            _E.answer(ticket, ans)

    def _app_of(self, pid):
        for app_id, s in self.running.items():
            if s.pid == pid:
                return app_id
        return None

    def call(self, pid, name, args):
        """Console call `name` of process `pid` with `args`, answered as the
        console answers it (runtime/system/moybyte.py); ValueError for one
        this board does not serve."""
        if name == "moybyte.clock":
            return unix_now() if not (args and args[0]) else None
        if name == "moybyte.sun":
            return None                 # no zone
        if name in ("moybyte.lit", "moybyte.front"):
            return False                # no screen
        if name in ("moybyte.idle", "moybyte.sign_in", "moybyte.secret_ask", "moybyte.signed_in", "moybyte.house.pair", "moybyte.screen_light"):
            return None
        if name == "moybyte.name":
            from zero_host import board_name
            return board_name()
        if name in ("moybyte.installed", "moybyte.cover"):
            return None                 # no shelf: nothing here is opened by a finger
        if name in ("moybyte.secret_set", "moybyte.secret_has"):
            return None                 # no window asks its person for one (moy_vault.h, WHERE)
        app = self._app_of(pid)
        if app is not None and name in ("moybyte.key_make", "moybyte.key_public",
                                        "moybyte.key_shared"):
            import app_keys
            if name == "moybyte.key_make":
                return app_keys.make(self.root, app, args[0])
            if name == "moybyte.key_public":
                return app_keys.public(self.root, app, args[0])
            return app_keys.shared(self.root, app, args[0], args[1])
        raise ValueError("not served on this board")


def make(carts_root):
    """The board's services, or None where this image runs none."""
    if runtime() is None:
        return None
    try:
        return Services(carts_root)
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO svc: unavailable:", exc)
        return None
