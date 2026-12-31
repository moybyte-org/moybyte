"""The computers a console lets in over SSH by their key (docs/os_2026-11/system.md
§3), over the server ssh_service.py keeps. A console's alone: a headless board
has no screen to let one in at, and carries none of it.

A key in `authorized_keys` signs in with no password, as on any sshd.
`authorized_keys.new` holds those that wait: whoever puts a line there
(`tools/board.py BOARD pair`, by the cable) asks, and a person at the console
lets it in on Settings' Computers page, which also shows and removes them.
`authorized_keys.used` keeps the day of each one's last sign-in. DEVELOPER
ACCESS (the settings row DEV) lets such a computer, and no password's session,
run `dev`: the cable's dev channel over the network. The switch is the
console's, off until a person turns it on there.

  host_key(ws)             the console's host key as a known_hosts line's end, or None
  keys(ws)                 the computers let in: (fingerprint, name) of each key in
                           `authorized_keys`
  waiting(ws)              those that asked: the same of `authorized_keys.new`
  ask(ws, line)            an authorized_keys line put with those that wait: "in" where
                           its key is let in already, "waiting", None for no key
  admit(ws, fp), refuse(ws, fp), forget(ws, fp)
                           a waiting key let in, or dropped; one let in removed,
                           its session ended
  used(ws)                 {fingerprint: the last day it signed in}
  note_use(ws)             the key of the session served kept in that, once a day
  password_in(ws)          whether the Console password signs in over SSH too
  set_password_in(ws, on)  that, kept in the server's own file (`ssh`); off ends
                           a password's session. `tools/board.py BOARD pair`
                           turns it off
  dev_on(ws)               Settings' "Developer access": off until turned on
  set_dev(ws, on)          the switch kept
  dev_refusal(ws)          why the session served may not run `dev`
                           (runtime/shell/remote_dev.py), or None where it may
"""

import ssh_service as _ssh

DEV = "ssh_dev"                 # system/settings: Settings' Developer access
KEYS, NEW_KEYS, USED = "authorized_keys", "authorized_keys.new", "authorized_keys.used"
CONF, PASSWORDS = "ssh", "password_auth"        # the server's file and its line (moy_ssh.h)
KEYS_MAX = 16                   # the most of a file's keys that are read


def host_key(ws):
    blob = _ssh._host_blob(ws)
    if blob is None:
        return None
    import binascii
    return "%s %s" % (_ssh._ED25519.decode(), binascii.b2a_base64(blob).strip().decode())


def _lines(ws, name):
    try:
        with open(_ssh._path(ws, name)) as f:
            return f.read().split("\n")
    except (OSError, ValueError):
        return []


def _key(line):
    """An authorized_keys line's key: (fingerprint, name), or None for a line
    with none. The type and the key stand together, after the options where
    there are any; what follows is the name its computer gave it."""
    words = line.split()
    if not words or words[0].startswith("#"):
        return None
    import binascii
    for i in range(len(words) - 1):
        kind = words[i]
        if not (kind.startswith("ssh-") or kind.startswith("ecdsa-") or kind.startswith("sk-")):
            continue
        try:
            blob = binascii.a2b_base64(words[i + 1])
        except ValueError:
            return None
        k = kind.encode()
        if blob[:4 + len(k)] != len(k).to_bytes(4, "big") + k:
            return None
        return _ssh._digest(blob), " ".join(words[i + 2:]) or "A computer"
    return None


def _keys(ws, name):
    out = []
    for line in _lines(ws, name):
        k = _key(line)
        if k is not None and not any(k[0] == o[0] for o in out) and len(out) < KEYS_MAX:
            out.append(k)
    return out


def keys(ws):
    return _keys(ws, KEYS)


def waiting(ws):
    let_in = [k[0] for k in keys(ws)]
    return [k for k in _keys(ws, NEW_KEYS) if k[0] not in let_in]


def _without(ws, name, fp):
    """File `name` written without key `fp`: its line, or None where it has none."""
    lines = _lines(ws, name)
    gone = None
    kept = []
    for line in lines:
        k = _key(line)
        if k is not None and k[0] == fp:
            gone = line.strip()
        elif line.strip():
            kept.append(line)
    if gone is not None:
        _ssh._write(ws, name, "".join([line + "\n" for line in kept]))
    return gone


def ask(ws, line):
    k = _key(line)
    if k is None or "\n" in line:
        return None
    if any(k[0] == o[0] for o in keys(ws)):
        return "in"
    had = [x for x in _lines(ws, NEW_KEYS) if x.strip() and (_key(x) or k)[0] != k[0]]
    _ssh._write(ws, NEW_KEYS, "".join([x + "\n" for x in had + [line]]))
    return "waiting"


def admit(ws, fp):
    line = _without(ws, NEW_KEYS, fp)
    if line is None:
        return False
    had = [x for x in _lines(ws, KEYS) if x.strip()]
    _ssh._write(ws, KEYS, "".join([x + "\n" for x in had + [line]]))
    return True


def refuse(ws, fp):
    return _without(ws, NEW_KEYS, fp) is not None


def forget(ws, fp):
    """The key out, and its session with it: the server reads its keys at a
    connection's start, so one already served goes on until it is ended."""
    out = _without(ws, KEYS, fp) is not None
    if out and _ssh.signed_in() and _ssh._N.who() == fp:
        _ssh.stop(ws)
        _ssh.start(ws)
    return out


def used(ws):
    out = {}
    for line in _lines(ws, USED):
        words = line.split()
        if len(words) == 2:
            out[words[0]] = words[1]
    return out


def note_use(ws):
    fp = _ssh._N.who()
    if not fp:
        return
    try:
        import wallclock as _wc
        if not _wc.synced():
            return
        day = _ssh._day(_wc.now())
        had = used(ws)
        if had.get(fp) == day:
            return
        had[fp] = day
        known = [k[0] for k in keys(ws)]
        _ssh._write(ws, USED, "".join(["%s %s\n" % (k, d) for k, d in had.items() if k in known]))
    except Exception as exc:  # noqa: BLE001 -- a day is not worth a crash
        print("Moybyte ssh: last use:", exc)


def _says_password(line):
    return line.replace("=", " ").split()[:1] == [PASSWORDS]


def password_in(ws):
    for line in _lines(ws, CONF):
        if _says_password(line):
            return line.replace("=", " ").split()[1:2] == ["yes"]
    return True


def set_password_in(ws, on):
    kept = [x for x in _lines(ws, CONF) if x.strip() and not _says_password(x)]
    kept.append("%s = %s" % (PASSWORDS, "yes" if on else "no"))
    _ssh._write(ws, CONF, "".join([x + "\n" for x in kept]))
    if not on and _ssh.signed_in() and not _ssh._N.who():
        _ssh.stop(ws)
        _ssh.start(ws)


def dev_on(ws):
    return ws.system.get(DEV, False) is True


def set_dev(ws, on):
    ws.system.set(DEV, bool(on))
    import signin
    signin.dev(on)


def dev_refusal(ws):
    if not dev_on(ws):
        return "Developer access is off: Settings, Computers with SSH access turns it on, at the console"
    if not _ssh.signed_in():
        return "this command is for a computer signed in over SSH"
    fp = _ssh._N.who()
    if not fp:
        return "signed in with the password: add this computer's key in Settings, Computers with SSH access"
    if not any(k[0] == fp for k in keys(ws)):
        return "this computer was removed in Settings, Computers with SSH access"
    return None
