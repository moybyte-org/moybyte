"""`moy_wasm` on CPython: the compiled cart's engine as the boards' glue
reads it (device/moycore_glue.py over native/moy_wasm/modmoy_wasm.c), by
ctypes over the host's wasm binding (runtime/host/wasm_binding.py) -- libmoy's
wasm import table over WAMR built for Linux at the boards' pin. The host runs
a compiled cart through the glue's `WasmRun` and `WasmRuntime`, on moycore's
console (runtime/host/moycore.py's compiled half), as a board does: one
engine, one import table, every tier (native/moy_wasm/README.md).

The host has no compiled-module tier: `CHIP` and `FORMAT` are None, as the
browser's engine's are (native/moy_wasm_web), so every cart plays its own
main.wasm on WAMR's interpreter -- "How a host EXECUTES a module is host
policy" -- at the host's full speed, with no notice, and is sized by the
INTERPRETED rule (`footprint` is `interp_footprint`).

What the host gives a compiled cart is `MEMORY_LIMIT`, the most any console
board has, so a cart the host refuses is one no board could run, by the
boards' own footprint arithmetic and their own answer to what a load can
count on (`usable`, with the page window `PAGES_FROM` and `PAGES_ROOM`, none
here; set, the host sizes and fits a cart as that board does).

A WASI command and a WASI service (native/moy_wasm/moy_wasi.h) run as a
board's do, in the shape of its module's verbs; the host interprets the
module the glue's `_launch` chooses, which with no chip is main.wasm.

No compiler, no WAMR, no wasm carts on the host: `available()` is False,
moycore's `WASM` answers 0, and the Player's runtime-missing panel says so
exactly as a device build without the module does.
"""

# What the host gives a compiled cart: the most any console board has, the
# P4's 32 MB of PSRAM.
MEMORY_LIMIT = 32 * 1024 * 1024
# The host's page window (native/moy_pages): none, so every block is one
# piece of MEMORY_LIMIT. A board's are its moy_pages_from() and the whole
# pages its heap's pieces hold (moy_pages_room).
PAGES_FROM = 0
PAGES_ROOM = 0

CHIP = None
FORMAT = None
RUNNING = -100                           # moy_wasi.h's MOY_WASI_RUNNING


def _wb():
    import wasm_binding
    return wasm_binding


def available():
    """True when the host wasm binding builds and loads."""
    try:
        return _wb().HostWasmRun.available()
    except ImportError:                              # pragma: no cover
        return False


def footprint(memory, module_len, shape=None):
    """(total, block) a load of a `module_len`-byte module declaring
    `memory` bytes takes: the interpreted rule, the host's only shape."""
    del shape
    return interp_footprint(memory, module_len)


def interp_footprint(memory, module_len):
    """(total, block) of an interpreted load, by the boards' sizing
    (native/moy_wasm/moy_wasm_footprint.h)."""
    return _wb().interp_footprint(int(memory), int(module_len), PAGES_FROM)


def mem():
    """A board's mem() in shape: (None, None, None, free, largest), the
    cart memory the host gives (`MEMORY_LIMIT`)."""
    return None, None, None, MEMORY_LIMIT, MEMORY_LIMIT


def usable(memory, module_len, interp):
    """(free, largest) a load of these numbers can count on, by the boards'
    own answer (wasm_binding.usable_free): MEMORY_LIMIT where no block is
    pages, else what `PAGES_ROOM` gives as whole pages. Always interpreted."""
    del interp
    free = _wb().usable_free(int(memory), int(module_len), True, PAGES_FROM,
                             MEMORY_LIMIT, PAGES_ROOM)
    return free, MEMORY_LIMIT


def fit(folder, main, pages, room=False):
    """A board's fit() in shape: (need, need_block, free, largest) of the
    cart in `folder` whose main is `main` declaring `pages` of linear memory,
    its main.wasm interpreted (moy_play.module), or None with no module or
    no pages. `room` is a board's (its caches dropped first): the host's
    limit holds no cache, so it reads the same."""
    import moy_play
    if not pages or pages <= 0:
        return None
    found = moy_play.module(folder, main, CHIP, FORMAT)
    if found is None:
        return None
    memory = min(int(pages), 16384) * 65536
    need = interp_footprint(memory, found[2])
    have = usable(memory, found[2], True)
    return need[0], need[1], have[0], have[1]


# -- a WASI command (native/moy_wasm/moy_wasi.h) ---------------------------------

def command_start(path, want_sha, interp, allow_unsigned, argv, roots, bg_pid, budget_ms,
                  run=None):
    """The module at `path` started as `argv` in the shell session running on
    this thread, reaching `roots` (NUL-terminated folders, None for none), its
    app rows answered for `run`: (0, None) or (-3, why). `want_sha`, `interp`
    and `allow_unsigned` choose and admit a board's compiled module; the host
    interprets the file it is given."""
    del want_sha, interp, allow_unsigned
    joined = [r for r in (roots or "").split("\0") if r]
    return _wb().start_command(path, list(argv), joined, bg_pid, budget_ms, run)


def command_step(max_ms):
    """The command's calls served for `max_ms` at most: (RUNNING, None)
    while it goes on, else (exit status, None) or (-1, the trap)."""
    return _wb().step_command(max_ms)


def command_stop():
    """The command ended as Ctrl-C ends it: 130 unless it had exited."""
    return _wb().stop_command()


# -- a WASI service (native/moy_wasm/moy_wasi.h, A SERVICE) ----------------------

def service_start(path, want_sha, interp, allow_unsigned, pid, app_id, run=None):
    """The module at `path` started as service `pid`, its argv `app_id`, its
    `_start` on a thread of its own: None, or why it did not start."""
    del want_sha, interp, allow_unsigned
    return _wb().start_service(path, pid, app_id, run)


def service_stop(pid):
    """Service `pid` stopped: its exit status, or -1 for no such service."""
    return _wb().stop_service(pid)


def service_reap():
    """[(pid, exit status)] of the services that ended."""
    return _wb().reap_services()


def service_info(pid):
    """(linear memory bytes, its wakes' cost in us), or None once ended."""
    return _wb().service_info(pid)


def service_keep(pid):
    """Service `pid` made a Player app's run: whether there is one."""
    return _wb().keep_service(pid)


def service_done(pid):
    """Whether service `pid`'s `_start` has returned."""
    return _wb().service_done(pid)
