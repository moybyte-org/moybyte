"""Each app's own secrets: moybyte's `secret_set` and `secret_has`, served as
the calling process's app (`Scheduler.secret`, the Zeros' `zero_svc`), over
the console's vault (native/moy_net/moy_vault.h, which says where a secret
lives and what reads it). Nothing here answers a secret's text; a cart's
removal (pkg.removed) forgets its app's."""

try:
    import moy_http as _N
except ImportError:  # the browser's VM: its page keeps no secret
    _N = None


def call(app, verb, *args):
    """`secret_<verb>(*args)` for app id `app`: 1 for a secret kept or
    forgotten, True or False for whether there is one, None where this console has
    no vault. ValueError for a name, an address or a header it refuses,
    OSError(28) with no room."""
    if _N is None:
        return None
    args = [str(a, "utf-8") if isinstance(a, (bytes, bytearray, memoryview)) else a for a in args]
    if not all(isinstance(a, str) and "\0" not in a for a in args):
        raise ValueError("a secret's name, address and header are texts")
    if verb == "has":
        return bool(_N.vault_has(app, args[0]))
    rc = _N.vault_set(app, *args)
    if rc == -22:
        raise ValueError("a name of a-z, 0-9, '_' and '-', an address such as "
                         "http://192.168.1.5:8123, and one header, `Name: value`")
    if rc == -12:
        raise MemoryError()
    if rc < 0:
        raise OSError(-rc, "errno %d" % -rc)
    return 1


def forget(app):
    """Every secret of `app` forgotten, what a sign-in gave it too: how many,
    or the vault's -errno."""
    rc = _N.vault_forget(app) if _N is not None else 0
    if rc < 0:
        print("Moybyte secrets not all forgotten:", app, "errno", -rc)
    return rc
