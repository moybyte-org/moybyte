"""The console's services as Settings' Services page lists them, each
with a switch that is kept across a reboot.

- SSH (`ssh_service`), where the image carries the server: on, it serves
  while a console password is set; its switch is the settings row
  `ssh_service.SWITCH`. With no password it serves nothing, and its row
  says what turning it on needs.
- The browser console (`web_console`), where the console serves one: on,
  its page is served in the background; its switch is the settings row
  `web_console.SWITCH`, the same as Settings' Browser console row.
- An app's service (a service cart, or an app declaring its own: the
  scheduler's `entry_of`), where the console has every device its manifest
  requires (`app_perms.lacking`) and the app is not the shell's own: its
  switch is the scheduler's choice (`scheduler.py`, ON AND OFF). With no
  choice kept, the row reads on while the service runs or its manifest
  starts it at boot.
- On a page a Zero serves, that Zero's apps' services too, whatever this
  page has of their devices (`scheduler.board_takes`, or one the Zero
  refused for memory), and the Zero's SSH server where its report names
  one: the page is the Zero's only screen, so the choice crosses to the
  Zero (runtime/carts/moy_sync.py's HEADLESS_KEYS), which starts or stops
  the service or the server itself (device/zero_svc.py, zero_shell.py);
  this page starts none the Zero runs. Each row says the RAM it holds on
  the Zero and the page says what is free, as the Zero's report said
  (scheduler.BOARD_RAM, device/zero_svc.py's THE REPORT), and one the Zero
  refused for memory says so (scheduler.NO_MEMORY): its person chooses
  here what to turn off (owner, 2026-12-09).

- On a page a console with a screen serves, an app's service running on
  that console is listed with no switch: the console's own Settings has it.

Each row on whose service runs now says so, with the memory it holds where
that is counted (a Lua service's heap and stack, a compiled one's mappings,
what a Python one's start took: `sched_proc.Proc`).

  listed(ws)          the rows: id, group, title, line, need, ram, on, fixed
  live(ws)            which services run now, cheap: the page reads its rows
                      again when it changes
  free_line()         what the Zero says is free, "" where nothing says
  turn(ws, sid, on)   one switched, kept, and started or stopped now
  count_on(ws)        how many rows read on (Settings' row)
"""

import ssh_service as _ssh
import scheduler as _sched

SSH = "ssh"
WEB = "web"
APP = "app:"                    # an app service's row id: APP + its service name
CONSOLE, APPS = "Console", "Apps"
SSH_LINE = "The console's shell from a computer on your network: ssh %s.local"
SSH_NEEDS = "It needs the console password: turning it on asks for one."
WEB_LINE = "The console's carts in a browser on your network."
APP_LINE = "Keeps %s working with its window closed."
BOARD_LINE = "Runs on the board, keeping %s working with no page open."
BOARD_UNASKED = "Nobody has said yes to it yet. Turn it on to let it run."
APP_OPEN = "Turned off, and running while %s is open."
APP_FAILED = "It is off: it failed twice at the start."
APP_PAUSED = "Paused: it was too slow. The console tries it again by itself."
APP_DOWN = "It stopped by itself. The console tries it again."
APP_UNASKED = "Open it once first: it asks for its permissions then."
BOARD_SSH_LINE = "The board's shell from a computer on your network."
CONSOLE_LINE = "Runs on the console, whose Settings turn it on and off."
RUNNING = "Running"
RAM_LINE = "Running, with %d KB of memory"
FREE_LINE = "The board has %d KB of memory free."


def _app_carts(ws):
    """The shelf's carts with a service this console can run, by name."""
    import app_perms
    carts = getattr(ws, "carts", None)
    spine = getattr(ws, "spine", None)
    have = None
    out = []
    for cart in (carts.all if carts is not None else ()):
        if cart.get("type") != _sched.SERVICE and _sched.entry_of(cart) is None:
            continue
        if spine is not None and spine.is_system_app(cart):
            continue
        if have is None:
            have = app_perms.services(ws)
        if (app_perms.lacking(cart, have) is not None and not _sched.board_takes(cart)
                and not _sched.board_refused(app_perms.app_id(cart))):
            continue
        out.append((_sched.service_name(cart), cart))
    return out


def _running(name, cart):
    p = _sched.SCHED.find(name)
    return (p is not None and p.state != _sched.STOPPING) or _sched.on_board_now(cart)


def _unasked(ws, cart):
    import app_perms
    consent = getattr(ws, "consent", None)
    if consent is None:
        return False
    carts = ws.carts
    full = carts.rehydrate(cart)            # the shelf holds it slim: its manifest whole, as a start reads it
    carts.reslim(cart)
    return app_perms.asks_first(full, consent.get(app_perms.app_id(full)))


def _ram(name):
    kib = _sched.board_ram(name)
    return RAM_LINE % kib if kib else ""


def _paused(name):
    p = _sched.SCHED.find(name)
    return p is not None and p.state == _sched.SUSPENDED


def _state(name):
    """Service `name`'s word here: whether it runs, and what it holds."""
    p = _sched.SCHED.find(name)
    if p is None or p.state == _sched.STOPPING or p.state == _sched.SUSPENDED:
        return ""
    kib = (max(p.mem or 0, p.held or 0) + 1023) >> 10
    return RAM_LINE % kib if kib else RUNNING


def live(ws):
    web = ws.web if getattr(ws, "webhost", None) is not None else None
    n = paused = 0
    for p in _sched.SCHED.procs.values():
        if p.kind == _sched.SERVICE and p.state not in (_sched.EXITED, _sched.STOPPING):
            n += 1
            paused += p.state == _sched.SUSPENDED
    paused += len(_sched.SCHED.pending)
    return 1024 * paused + 4 * n + 2 * bool(_ssh.available() and _ssh.serving()) \
        + bool(web is not None and web.serving())


def _board_ssh():
    """Whether the page's rows have the Zero's SSH server: this page has
    none of its own and the Zero's report names one."""
    return not _ssh.available() and _sched.board_ram(SSH) is not None


def listed(ws):
    rows = []
    if _ssh.available():
        pw = _ssh.is_set(ws)
        rows.append({"id": SSH, "group": CONSOLE, "title": "SSH",
                     "line": SSH_LINE % _ssh.hostname(ws), "need": "" if pw else SSH_NEEDS,
                     "ram": RUNNING if _ssh.serving() else "", "fixed": False,
                     "on": pw and _ssh.switched_on(ws)})
    elif _board_ssh():
        no = _sched.board_refused(SSH)
        rows.append({"id": SSH, "group": CONSOLE, "title": "SSH", "line": BOARD_SSH_LINE,
                     "need": _sched.NO_MEMORY % "SSH" + "." if no else "",
                     "ram": "" if no else _ram(SSH), "fixed": False,
                     "on": _ssh.switched_on(ws, True)})
    if getattr(ws, "webhost", None) is not None:
        web = ws.web
        rows.append({"id": WEB, "group": CONSOLE, "title": "Browser console",
                     "line": WEB_LINE, "need": web.why(), "fixed": False,
                     "ram": RUNNING if web.serving() else "",
                     "on": web.serving() or web.joining() or web.switched_on()})
    _sched.attach(ws)
    _sched.SCHED.figures()
    import app_perms
    for name, cart in _app_carts(ws):
        on = _sched.SCHED.choice(name)
        if on is None:
            on = _running(name, cart) or name in _sched.SCHED.pending or _sched.wants_autostart(ws, cart)
        title = cart.get("title") or name
        app = app_perms.app_id(cart)
        no = _sched.board_refused(app)
        board = no or _sched.board_takes(cart)
        unasked = _unasked(ws, cart)
        if unasked and _sched.SCHED.choice(name) is None and not _running(name, cart):
            on = False                      # it waits for a yes (a Zero: zero_svc.asked)
        # a console's (it names no budget): its own switch, not this page's
        fixed = _sched.on_board_now(cart) and _sched.BOARD_BUDGET is None
        rows.append({"id": APP + name, "group": APPS, "title": title,
                     "line": CONSOLE_LINE if fixed else (BOARD_LINE if board else APP_LINE) % title,
                     "need": (_sched.NO_MEMORY % title + "." if no
                              else "" if not unasked else APP_UNASKED if not board
                              else BOARD_UNASKED if not on else "")
                     or (APP_PAUSED if _paused(name) else APP_OPEN % title if name in _sched.SCHED.lent
                         else APP_DOWN if _sched.SCHED.crashed(name) else APP_FAILED
                         if not on and ws.autorun.failed(_sched.SERVICE, name) else ""),
                     "ram": "" if no else _ram(app) if board else _state(name),
                     "fixed": fixed, "on": bool(on) or fixed})
    return rows


def free_line():
    free = _sched.BOARD_RAM.get("free") if _sched.BOARD_RAM is not None else None
    return FREE_LINE % free if isinstance(free, int) else ""


def count_on(ws):
    return sum(1 for r in listed(ws) if r["on"])


def turn(ws, sid, on):
    """Service `sid` switched on or off: kept, then started or stopped now
    (a Zero's, by that Zero once the choice reaches it)."""
    if sid == SSH:
        _ssh.switch(ws, on)         # the Zero's: its switch crosses to it
        return
    if sid == WEB:
        ws.web.turn(on, show=False)
        return
    name = sid[len(APP):]
    for n, cart in _app_carts(ws):
        if n == name:
            break
    else:
        return
    _sched.attach(ws)
    S = _sched.SCHED
    S.set_choice(name, on)
    ws.autorun.turned(_sched.SERVICE, name)
    S.forgive(name)
    p = S.find(name)
    if on:
        if p is None and not _sched.board_takes(cart):
            _sched.start_cart(ws, cart)
        S.lent.discard(name)
    elif S.windows(name):
        S.lent.add(name)                    # its app is open: it ends with that
    elif p is not None:
        ws.procs.stop_service(p.pid)
