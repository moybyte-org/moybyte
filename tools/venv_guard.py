"""A release tool runs under its tree's `.venv` python, or not at all.

`tools/release.py` and `tools/deploy_dev.py` hand work to other tools
(`tools/release_publish.py`, `tools/web_pack.py`, `tools/store_image.py`)
that import what only `make setup`'s venv carries: littlefs for the install
image, cryptography for the signatures. Under another python those die
half way, after a tag or an upload that cannot be taken back. So each tool
calls `ensure()` first: no venv in the tree is refused with what to do, a
tool started under another python runs itself again under the venv's, and
a venv without the modules is refused before anything is touched.
"""

import importlib.util
import os
import sys

# What the publish imports from the venv (the `dev` extra, `make setup`).
MODULES = ("littlefs", "cryptography")
REEXEC = "MOYBYTE_VENV_REEXEC"


class NoVenv(Exception):
    pass


def python(root):
    return os.path.join(root, ".venv", "bin", "python")


def running_under(root, prefix=None):
    """Whether this process's python is `root`'s venv (a worktree's `.venv`
    is a link to the main checkout's, so both sides are resolved)."""
    here = os.path.realpath(prefix if prefix is not None else sys.prefix)
    return here == os.path.realpath(os.path.join(root, ".venv"))


def missing_modules(modules=None):
    """The `modules` (MODULES) this python cannot import."""
    return [name for name in (modules or MODULES)
            if importlib.util.find_spec(name) is None]


def ensure(root, script, argv, environ=None, execv=os.execve):
    """Return when this process runs under `root`'s venv with the publish's
    modules; re-exec `script argv` under it when it runs under another
    python; NoVenv when the tree has no venv or the venv lacks them."""
    environ = os.environ if environ is None else environ
    py = python(root)
    if not os.path.exists(py):
        raise NoVenv("%s has no .venv: this tool builds and publishes with "
                     "`make setup`'s python. Run it from a `tools/worktree.py "
                     "new NAME` worktree (it links the main checkout's .venv), "
                     "or `make setup` in %s first" % (root, root))
    if not running_under(root):
        if environ.get(REEXEC):
            raise NoVenv("re-running under %s did not take (sys.prefix is %s)"
                         % (py, sys.prefix))
        print("== running again under %s (was %s)" % (py, sys.executable), flush=True)
        execv(py, [py, script] + list(argv), dict(environ, **{REEXEC: "1"}))
        return
    missing = missing_modules()
    if missing:
        raise NoVenv("%s cannot import %s: run `make setup` in %s"
                     % (py, ", ".join(missing), root))
