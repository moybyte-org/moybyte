"""The console's services as Settings' Services page lists them, each
with a switch that is kept across a reboot.

- SSH (`ssh_service`), where the image carries the server: on, it serves
  while a console password is set; its switch is the settings row
  `ssh_service.SWITCH`. With no password it serves nothing, and its row
  says what turning it on needs.
- An app's service (a service cart, or an app declaring its own: the
  scheduler's `entry_of`), where the console has every device its manifest
  requires (`app_perms.lacking`) and the app is not the shell's own: its
  switch is the scheduler's choice (`scheduler.py`, ON AND OFF). With no
  choice kept, the row reads on while the service runs or its manifest
  starts it at boot.
- On a page a Zero serves, that Zero's apps' services too, whatever this
  page has of their devices (`scheduler.board_takes`): the page is the
  Zero's only screen, so the choice crosses to the Zero
  (runtime/carts/moy_sync.py's HEADLESS_KEYS), which starts or stops the
  service itself (device/zero_svc.py); this page starts none the Zero runs.

  listed(ws)          the rows: id, group, title, line, need, on
  turn(ws, sid, on)   one switched, kept, and started or stopped now
  count_on(ws)        how many rows read on (Settings' row)
"""

import ssh_service as _ssh
import scheduler as _sched

SSH = "ssh"
APP = "app:"                    # an app service's row id: APP + its service name
CONSOLE, APPS = "Console", "Apps"
SSH_LINE = "The console's shell from a computer on your network: ssh %s.local"
SSH_NEEDS = "It needs the console password: turning it on asks for one."
APP_LINE = "Keeps %s working with its window closed."
BOARD_LINE = "Runs on the board, keeping %s working with no page open."
APP_UNASKED = "Open it once first: it asks for its permissions then."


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
        if app_perms.lacking(cart, have) is not None and not _sched.board_takes(cart):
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


def listed(ws):
    rows = []
    if _ssh.available():
        pw = _ssh.is_set(ws)
        rows.append({"id": SSH, "group": CONSOLE, "title": "SSH",
                     "line": SSH_LINE % _ssh.hostname(ws), "need": "" if pw else SSH_NEEDS,
                     "on": pw and _ssh.switched_on(ws)})
    _sched.attach(ws)
    for name, cart in _app_carts(ws):
        on = _sched.SCHED.choice(name)
        if on is None:
            on = _running(name, cart) or _sched.wants_autostart(ws, cart)
        title = cart.get("title") or name
        board = _sched.board_takes(cart)
        rows.append({"id": APP + name, "group": APPS, "title": title,
                     "line": (BOARD_LINE if board else APP_LINE) % title,
                     "need": APP_UNASKED if not board and _unasked(ws, cart) else "",
                     "on": bool(on)})
    return rows


def count_on(ws):
    return sum(1 for r in listed(ws) if r["on"])


def turn(ws, sid, on):
    """Service `sid` switched on or off: kept, then started or stopped now
    (a Zero's, by that Zero once the choice reaches it)."""
    if sid == SSH:
        _ssh.switch(ws, on)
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
    S.forgive(name)
    p = S.find(name)
    if on:
        if p is None and not _sched.board_takes(cart):
            _sched.start_cart(ws, cart)
    elif p is not None:
        ws.procs.stop_service(p.pid)
