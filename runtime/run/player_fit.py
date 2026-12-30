# Map (grep -n a name to jump there):
#   _nativize             a cart's source with @micropython.native over every top-level def
#   _verdict              a run's cart by the kernel's VM-free rule
#   _exc_cart_line        the cart line a Python exception was raised at
#   _unbound_hint         what to do when a function changed a module name without `global`
#   _compiled             a compiled ("runtime": "wasm") cart
#   newer_notice          the notice for a cart built for a newer console
#   _format_newer         a cart whose format level is above this console's
#   _api_newer            a cart whose console API level is above this console's
#   fit_notice            the notice for a cart too big to load
#   _cart_fit             what a cart's load needs against what the console has; _fits its verdict
#   _out_of_memory        a start that failed for want of memory
#   _lua_cart_where       which of a Lua cart's scripts raised, and its line
#   board_share           the PROCS row admission counts (THE SHARES' rows)
#   given_back            what closing the running set would give a load back
#   app_need              what one app of the running set holds
#   _module_left          a cart's module whose wasm this copy went without
#   admit                 whether a cart fits beside the running set, else what to close
"""What the Player decides about a cart before and after it runs, as
functions of the cart and its runtime: whether it fits and whether it was
built for a newer console (the notices it is refused with), whether it is
compiled, the source the native emitter takes, and the cart line an error
names (a Python traceback's, a Lua error text's).

The Player's own module imports these names directly, so a call costs what it
did when they lived there. A leaf over chrome_ops (the panels' words),
widgets' `_err_text`, moy_carts' `cart_sources` and moy_play's census.
MicroPython-safe.
"""

import sys

import chrome_ops as _ch
from widgets import _err_text
import moy_carts as _carts
import moy_fs
from moy_store_base import api_above as _api_above, needs_why as _needs_why, needs_text as _needs_text, screen_why as _screen_why
import moy_play as _moy_play


def _nativize(src):
    """Insert @micropython.native above every top-level def. Returns the new
    source plus the 1-based NEW-source line numbers of the inserted decorator
    lines, so a crash line reported against the rewritten source can be mapped
    back to the kid's original line (#24 stays exact)."""
    out = []
    ins = []
    for line in src.split("\n"):
        if line.startswith("def "):
            out.append("@micropython.native")
            ins.append(len(out))          # the decorator's own (new) line number
        out.append(line)
    return "\n".join(out), ins


def _verdict(cart):
    """(runtime, vm_free, why) of a run's cart by the kernel's VM-free rule
    (moy_play.census over its folder, native/moy_play/moy_play.h): the
    verdict `state` reports for the run in front and the census pins. None for
    a cart with no folder, or an image whose module has no rule."""
    path = cart.get("path") if cart is not None else None
    census = getattr(_moy_play, "census", None)
    if not path or census is None:
        return None
    try:
        return census(path)
    except Exception:  # noqa: BLE001 -- a meter must never block a run
        return None


def _exc_cart_line(exc, fname="<cart>"):
    """Best-effort: the 1-based source line INSIDE the cart where `exc` was
    raised, or None -- so a runtime crash can drop the kid on the offending line
    (#24), like a syntax error does. Both backends rely on the cart being
    compiled with the filename `fname` (see Player.start). Host (CPython) walks the
    traceback objects; the device (MicroPython, which exposes no tb objects)
    parses sys.print_exception's rendered output. The DEEPEST cart frame wins."""
    tb = getattr(exc, "__traceback__", None)
    line = None
    while tb is not None:
        try:
            if tb.tb_frame.f_code.co_filename == fname:
                line = tb.tb_lineno
        except AttributeError:
            pass
        tb = tb.tb_next
    if line is not None:
        return line
    try:
        import sys
        import io
        buf = io.StringIO()
        sys.print_exception(exc, buf)              # MicroPython only
        for ln in buf.getvalue().split("\n"):
            if fname in ln:
                p = ln.find("line ")
                if p >= 0:
                    num = ""
                    for ch in ln[p + 5:]:
                        if "0" <= ch <= "9":
                            num += ch
                        elif num:
                            break
                    if num:
                        line = int(num)            # keep the last (deepest) match
    except Exception:  # noqa: BLE001
        pass
    if line is not None:
        return line
    return getattr(exc, "lineno", None)            # SyntaxError caught at compile


# How the console calls each hook: what a hook's own TypeError is told, which
# MicroPython words without the hook's name ("function takes 0 positional
# arguments but 1 were given").
HOOK_CALLS = {"_update": "_update(dt)", "_draw": "_draw()", "_init": "_init()",
              "_layout": "_layout(w, h, fs)"}


def _hook_where(text, hook, src):
    """An error raised calling `hook` itself, before any of its body ran (a
    `_update` defined without `dt`, a hook that is not a function): the
    1-based line that defines it in `src` (a top-level `def hook` or
    `hook =`), or None, and the error text naming how the console calls it
    when the error is the call's TypeError."""
    if text.startswith("TypeError") and hook in HOOK_CALLS:
        text = text + "; the console calls " + HOOK_CALLS[hook]
    n = 0
    for ln in (src or "").split("\n"):
        n += 1
        if ln.startswith("def " + hook):
            rest = ln[4 + len(hook):].lstrip()
            if rest.startswith("("):
                return n, text
        elif ln.startswith(hook):
            rest = ln[len(hook):].lstrip()
            if rest.startswith("=") and not rest.startswith("=="):
                return n, text
    return None, text


def _indent(ln):
    return len(ln) - len(ln.lstrip())


def _words(text):
    """The identifiers in `text`, in order."""
    out = []
    w = ""
    for ch in text + " ":
        if ch.isalpha() or ch == "_" or (w and ch.isdigit()):
            w += ch
        else:
            if w:
                out.append(w)
            w = ""
    return out


def _assigned(ln):
    """The names a line of source binds: the left of its `=` or augmented
    `+=`-style assignment, or a `for` loop's names."""
    st = ln.strip()
    if st.startswith("for ") and " in " in st:
        return _words(st[4:st.index(" in ")])
    i = 0
    n = len(st)
    while i < n:
        ch = st[i]
        if ch in "\"'#(":
            return ()
        if ch == "=":
            if i + 1 < n and st[i + 1] == "=":
                return ()
            if i and st[i - 1] in "<>!=":
                return ()
            return _words(st[:i])
        i += 1
    return ()


def _unbound_hint(text, src, line):
    """The error text a cart dies with when a function changes a module-level
    name it did not declare `global` (#356): CPython's `UnboundLocalError`,
    MicroPython's `NameError: local variable referenced before assignment`,
    which names no variable. It says what to do -- "`score` is changed inside
    `_update`: add `global score` at the top of `_update`" -- when `line`
    (1-based, in `src`) is in a function that assigns a name the module
    assigns too; any other text comes back as it was."""
    if not (text.startswith("UnboundLocalError")
            or (text.startswith("NameError") and "before assignment" in text)):
        return text
    lines = (src or "").split("\n")
    if line is None or not 1 <= line <= len(lines):
        return text
    at = _indent(lines[line - 1])
    fn = None
    i = line - 1
    while i >= 0:
        ln = lines[i]
        st = ln.lstrip()
        if st.startswith("def ") and _indent(ln) < at:
            fn = _words(st[4:])[0] if _words(st[4:]) else None
            break
        i -= 1
    if fn is None:
        return text
    top = _indent(lines[i])
    body = []
    for ln in lines[i + 1:]:
        if ln.strip() and _indent(ln) <= top:
            break
        body.append(ln)
    module = set()
    for ln in lines:
        if ln.strip() and not _indent(ln) and ln[0] not in "#@" \
                and not ln.startswith("def ") and not ln.startswith("class "):
            module.update(_assigned(ln))
    q = text.find("'")
    if q >= 0 and text.find("'", q + 1) > q:
        cands = [text[q + 1:text.find("'", q + 1)]]
    else:
        mine = set()
        for ln in body:
            mine.update(_assigned(ln))
        cands = [w for w in _words(lines[line - 1]) if w in mine]
    for name in cands:
        if name in module:
            return "`%s` is changed inside `%s`: add `global %s` at the top of `%s`" % (
                name, fn, name, fn)
    return text


# The cart runtimes a manifest may name besides the console's own Python, and
# how the runtime-missing panel says each. A build carries a runtime when
# `ws.runtimes` maps its name to a factory; an absent key is the panel.
RUNTIME_NAMES = {"lua": "Lua", "wasm": "wasm", "elf": "native"}


def _compiled(cart):
    """True for a compiled ("runtime": "wasm") or native cart: no source to
    show, no line to mark, no EDIT action on its error panel."""
    return _carts.is_compiled(cart)


# A compiled cart bigger than this console can hold (native/moy_wasm/README.md:
# a cart above the floor is allowed, and a board that cannot fit it says so).
# It is refused before it loads, on the runtime-missing panel's mechanism --
# the run never starts and cart_error holds the text -- and the panel is drawn
# as a NOTICE rather than an error: nothing went wrong, the cart is bigger than
# this console. A load that still runs out of memory gets the same notice; the
# engines on every tier begin that failure's text with _OUT_OF_MEMORY.
#
# A compiled cart whose module imports a name this console's import table
# lacks was built for a newer console (moy-spec SPEC.md 16.3), and is refused
# the same way, before it loads, with a notice naming what is missing: never
# a load error, never a trap when the cart first calls the import. Every
# tier's runtime answers `missing(cart)` through one comparison in C,
# native/moycore/moycore_imports.h (moycore.wasm_missing).
#
# A module that imports a name the table has at another type was built
# against an older type of that verb (`touch(out)` before level 2's
# `touch(i, out)`), and is refused before it loads on UPDATE_NOTICE: the cart
# needs its update, which nothing on the console can stand in for. A load the
# engine refuses for an import at another type (one `missing` cannot see, an
# extension's) gets the same notice, and no interpreter retries it
# (device/moycore_glue.WasmRun): it links against the same table.
#
# The notices' words, and the error panel's, are the kernel's one table
# (native/moy_play/moy_chrome.h's THE PANELS' WORDS, #143): chrome_ops's
# say_title, crash_title, fit_text and newer_text, and the strings
# `say.update` and `update.text`.
_OUT_OF_MEMORY = ("out of memory", "not enough memory")     # (the second is Lua's)
_IMPORT_TYPE = "at that type"

# A compiled cart whose module does not run natively on this console -- none
# for this chip and compiled-code format, one with no signature whose cart's
# consent does not grant `full_access`, or one whose content is corrupt -- is never
# refused for it (native/moy_wasm/README.md, "A cart survives its
# firmware", 2026-09-30): device/moycore_glue.WasmRun retries it on the
# interpreter before this layer ever sees an error, so the cart plays, only
# slower, and INTERP_NOTICE is the short system NOTICE that says so
# (`ws.notices.notice`, runtime/shell/console_notices.py's `_draw_notice` -- the same body
# "Moybyte updated" uses, never `_draw_toast`'s achievement banner, and it
# expires on its own rather than needing a dismissal). A module whose
# SIGNATURE is present and does not verify keeps the ordinary error panel --
# that module was changed after it was signed, which is tamper evidence, not
# staleness, and no consent and no interpreter runs it.
#
# The sub-line says what to do, by cause (`WasmRun.interp_cause`): a cart
# with no module by this console's own name -- none built yet, or one left
# over from a format this console has moved past -- needs a fresh build;
# one whose module matched but carried no signature, its cart not granted
# `full_access`, is simply not signed; one whose module calls a helper this firmware's
# runtime does not register is waiting on the CONSOLE, not the cart. Any
# other non-tamper refusal (a corrupt or foreign-chip key despite a matching
# file name) reads the same as "missing": this console's copy is not one it
# can use, whatever the reason.
# "off" is the console's own, before any of these: the cart carries a native
# module for this chip and Settings' switch for it is off, turned off or, for
# one Moybyte did not sign, never turned on (app_perms.native_choice), which
# is what the person can change.
# The sub-lines are the shell's strings (`slow.<cause>`), in a kid's words:
# the cause's detail is the cart log's (moycore_glue's interp line).
INTERP_NOTICE_TITLE = "Running slowly"
INTERP_NOTICE_SUB = {
    "missing": "slow.missing",
    "unsigned": "slow.unsigned",
    "firmware": "slow.firmware",
    "off": "slow.off",
}
INTERP_NOTICE_SUB_DEFAULT = INTERP_NOTICE_SUB["missing"]


class _Refused(Exception):
    """A compiled cart refused before it loads: args are the notice and
    the title it is drawn under."""


class _NoRoom(_Refused):
    """The refusal of a cart its load has no room for with the VM up."""


# The moy-spec format level this console implements (SPEC.md 13). A cart whose
# `format` names a level above it was built for a newer console, and is refused
# before any of its code runs, whatever its runtime, on the notice a compiled
# cart missing an import gets. A `format` that names no level -- Moybyte's own
# "moybyte-cart-v1", or none -- is a Moybyte cart and runs.
FORMAT_LEVEL = 6


def _format_newer(cart):
    """The cart's `format` when it names a level above FORMAT_LEVEL ("moy-"
    and a decimal integer from 1, no sign, no leading zero), else None."""
    fmt = cart.get("format") if cart else None
    if not isinstance(fmt, str) or not fmt.startswith("moy-") or len(fmt) < 5 \
            or fmt[4] == "0":
        return None
    n = 0
    for i in range(4, len(fmt)):
        d = ord(fmt[i]) - 48
        if d < 0 or d > 9:
            return None
        n = n * 10 + d
    return fmt if n > FORMAT_LEVEL else None


def _api_newer(cart):
    """"API level N" when the cart's `api` (its manifest's `moybyte.api`)
    names a console API level above moy_store_base.API_LEVEL, else None: a
    cart refused the way a newer `format` is."""
    level = _api_above((cart or {}).get("api"))
    return None if level is None else "API level %d" % level


def newer_notice(missing):
    """The notice for a cart whose module imports `missing`, names this
    console's import table lacks."""
    return _ch.newer_text(missing)


def touches(ws):
    """How many touches at once this console reads (docs/multitouch_2026-12.md
    5.4): its touch panel's (`ws.touch_panel`, the driver's `max`), 1 for a
    pointer that is no panel (a mouse), None with no pointer."""
    n = getattr(getattr(ws, "touch_panel", None), "max", 0)
    if n:
        return n
    return 1 if getattr(ws, "pointer", None) is not None else None


def needs_notice(cart, have, glass=None):
    """(text, title) of the notice for a cart whose `needs` (moy-spec SPEC.md
    7.3) a console reading `have` touches at once cannot meet, or that is for
    a larger screen than `glass` (w, h; None: not asked), else None."""
    title = _needs_why(cart or {}, have)
    if title is None:
        small = None if glass is None else _screen_why(cart or {}, glass, True)
        if small is None:
            return None
        return "This console's has %d x %d." % (max(glass), min(glass)), small + "."
    return _needs_text(cart, have), title + "."


def fit_notice(title, need, have):
    """The notice for a cart whose load needs `need` -- (total, largest
    block) -- where the console has `have` -- (free, largest free block):
    the cart, what it needs and what this console has free. Either figure
    may be None when it could not be read; the notice then says what it can."""
    if need is None or have is None:
        return _ch.fit_text(title, 0, 0, 0, 0)
    return _ch.fit_text(title, need[0], need[1], have[0], have[1])


def _cart_fit(make, cart, room=False):
    """(need, need_block, free, largest) from a runtime that can say what a
    cart's load takes against what it can give that load (`fit(cart)`: for a
    compiled cart, the free its load can count on as the kernel counts it,
    moy_wasm_footprint.h's moy_wasm_usable_free, read in C), or None when it
    cannot: a runtime with no such report, a cart with nothing to measure,
    or a report that failed -- the load then answers for itself. With
    `room`, the runtime's `fit_room(cart)` where it has one: the same after
    the caches the load's takes would drop are dropped (#389)."""
    if room:
        got = _report(getattr(make, "fit_room", None), cart)
        if got is not None:
            return got
    return _report(getattr(make, "fit", None), cart)


def _report(fn, cart):
    if fn is None:
        return None
    try:
        return fn(cart)
    except Exception:  # noqa: BLE001 -- a report is advisory; the load decides
        return None


def _fits(fit):
    """A `_cart_fit` answer's verdict: the total and the largest block each
    within what the console has free."""
    return fit[0] <= fit[2] and fit[1] <= fit[3]


def _module_left(ws, cart):
    """Whether `cart` is a run of a cart's module (cart_modules.py) whose wasm
    this copy of the cart does not have: a console whose store had no room
    for the whole cart installed it without (cart_index.plan)."""
    main = cart.get("main") or ""
    if not cart.get("opened") or not cart.get("path") or not main.endswith(".wasm"):
        return False

    def there():
        return moy_fs._exists(cart["path"] + "/" + main)
    gate = getattr(ws, "with_sd", None)
    return not (gate(there) if gate is not None else there())


def _cart_missing(make, cart):
    """None, or `(absent, retyped)`: what the cart imports that the runtime's
    table lacks, and what it has at another type, from a runtime that can
    say (`missing`); None too for a runtime with no such report or a report
    that failed -- the load then answers for itself."""
    fn = getattr(make, "missing", None)
    if fn is None:
        return None
    try:
        return fn(cart)
    except Exception:  # noqa: BLE001 -- a report is advisory; the load decides
        return None


def _import_retyped(exc):
    """True for a load refused for an import its table holds at another type
    (libmoy's moy_wasm_check: "..., which is not in the import table at that
    type"): the cart's update notice, never the error panel."""
    return _IMPORT_TYPE in _err_text(exc)


def _cart_unbuilt(make, cart):
    """True when a native cart carries no module for this console's chip
    (the runtime's `module`): it is refused before it loads, with the
    notice that says so, as a cart too big for the console is."""
    fn = getattr(make, "module", None)
    if fn is None:
        return False
    try:
        return fn(cart) is None
    except Exception:  # noqa: BLE001 -- a report is advisory; the load decides
        return False


def _out_of_memory(exc):
    """True for a start that failed for want of memory."""
    if isinstance(exc, MemoryError):
        return True
    text = _err_text(exc)
    return _OUT_OF_MEMORY[0] in text or _OUT_OF_MEMORY[1] in text


def _memory_said():
    """What held the memory a run ended for: PSRAM free and its largest piece, the ledger's rows by
    kind, and its last refusal."""
    import moy_mem as m
    st = m.stats()
    held = " ".join("%s=%dK" % (m.kind_name(k), m.held(k) >> 10) for k in range(m.KINDS) if m.held(k) >> 10)
    return "memory: free=%dK largest=%dK %s; last refusal: %s" % (st[0] >> 10, st[1] >> 10, held, m.why() or "none")


def _lua_err_text(exc):
    """_err_text minus any appended "stack traceback:" block (#67 Phase 5): the
    panel is the same kid-short one-liner on every backend, and the raise
    position (`cart:N:`) lives in the message head."""
    t = _err_text(exc)
    p = t.find("\nstack traceback:")
    if p < 0:
        return t
    from moy_store_base import gone_text
    return gone_text(t[:p])


def _lua_cart_at(text, chunk="cart"):
    """`(offset, line)` of the FIRST `chunk:N:` position in a Lua error text,
    or `(None, None)`.

    The OFFSET is what lets a caller holding several chunk names pick the
    earliest rather than whichever name it happened to ask about first --
    see `_lua_cart_where`. No regex: this runs frozen on MicroPython like its
    Python twin above."""
    if not text:
        return None, None
    s = str(text)
    for pat in ('[string "%s"]:' % chunk, chunk + ":"):
        p = s.find(pat)
        while p >= 0:
            prev = s[p - 1] if p > 0 else " "
            # a real position, not a word ending in the chunk name ("restart:")
            if not (prev.isalpha() or prev.isdigit() or prev == "_"):
                num = ""
                for ch in s[p + len(pat):]:
                    if "0" <= ch <= "9":
                        num += ch
                    else:
                        break
                if num:
                    return p, int(num)
            p = s.find(pat, p + 1)
    return None, None


def _lua_cart_line(text, chunk="cart"):
    """Best-effort: the 1-based cart line inside a Lua error text (#67 Phase 5).
    Every tier loads the cart chunk as "@cart" (moycore's load), so a load or raise position renders `cart:12:`;
    a plain-named chunk renders `[string "cart"]:12:` -- both parsed. The FIRST
    position in the text is the raise point (any traceback frames come after
    it), the deepest-frame rule the Python parser applies.

    `_lua_cart_where` is the several-scripts form, and is what the crash paths
    use: this one cannot say WHICH file it read."""
    return _lua_cart_at(text, chunk)[1]


def _lua_cart_where(text, cart):
    """`(file, line)` -- which of the cart's scripts raised, and where in it.

    `lua_ext.cart_chunks` names main's chunk "@cart" and every OTHER script
    after its own file, so a port's error reads `p8.lua:412:` where the cart's
    own code reads `cart:12:`. Asking only about main was right while a cart was
    one file; on a ported cart it finds NOTHING -- no line, no marker, no
    crash-to-code -- for the two thirds of the code that is not main.lua, which
    is exactly where a generated shim raises.

    Earliest position wins whichever file it names: that is the raise point, and
    traceback frames come after it."""
    mainf = (cart or {}).get("main", "main.py")
    at = None
    where = (None, None)
    for name in _carts.cart_sources(cart) or (mainf,):
        pos, line = _lua_cart_at(text, "cart" if name == mainf else name)
        if pos is not None and (at is None or pos < at):
            at, where = pos, (name, line)
    return where


# -- admission over the running set (docs/os_2026-11/processes.md §6) --------
#
# Admission counts THE SHARES' PROCS row (native/moy_play/moy_play.h): the
# PSRAM the running set's apps hold together, from the image's own line
# (`moy_play.shares()`), or a named board's when a host stands in for one. A
# build with no line (the host, the browser, the Zero) has no share to count
# against: None, never 0.
# A Python run's world on the heap -- its namespace, its objects, the
# closures of its _update and _draw (Player.release_world's figure).
PY_WORLD = 384 << 10
RUN_MAX = 4         # the owner tags a run's loans and audio session take


def board_share(board=None):
    """The PROCS row of this image's line (`board`: that board's), or None
    where there is none."""
    fn = getattr(_moy_play, "shares", None)
    rows = fn(board) if fn is not None else None
    return rows[0] if rows else None


def given_back():
    """The PSRAM a big compiled cart launched from the home can have beside
    what is free now: what the running set holds -- its apps (PROCS), the
    media service (MEDIA), native modules (ELF), as the shares count them --
    and, on a board that stops the VM for such a cart, what the stop gives
    back (`stop_gives`: the Python heap, the shell's idle session)."""
    held = getattr(_moy_play, "share_held", None)
    stop = getattr(_moy_play, "stop_gives", None)
    return ((0 if held is None else held(0) + held(1) + held(3))
            + (0 if stop is None else stop()))


def app_need(cart, make=None):
    """The bytes an app of the running set holds: a compiled cart's load
    footprint where its runtime can say, else its canvas (RGB565) and, for
    every tier, a Python world beside it."""
    cart = cart or {}
    need = None
    if make is not None and cart.get("runtime", "python") == "wasm":
        fp = getattr(make, "footprint", None)
        if fp is not None:
            try:
                got = fp(cart)
                need = got[0] if got is not None else None
            except Exception:  # noqa: BLE001 -- a report is advisory
                need = None
    if need is None:
        cv = cart.get("canvas")
        w, h = (cv[0], cv[1]) if isinstance(cv, (tuple, list)) and len(cv) == 2 \
            else (320, 240)
        need = int(w) * int(h) * 2
    return need + PY_WORLD


# The browser's engine holds one compiled session (native/moy_wasm_web); a
# board's and the host's hold one per run.
SHARED_RUNTIMES = ("python", "lua") if sys.platform == "webassembly" \
    else ("python", "lua", "wasm")


def shares_runtime(cart):
    """Whether `cart`'s runtime runs beside others: Python in the shell's
    VM, Lua in a row of its own (native/moycore/moycore_lua.h), a compiled
    cart in a session of its own where the engine holds several
    (native/moy_wasm/moy_wasm_session.h). Whether two FIT is the share's
    to say (`admit`)."""
    return (cart or {}).get("runtime", "python") in SHARED_RUNTIMES


def admit(new, running, share, rows, held=()):
    """Whether a run of `new` -- (need, shares) -- fits beside `running`,
    the running set oldest first as (key, need, shares), and the services'
    `held` PSRAM as (key, bytes): None when it does, else the keys whose
    closing makes room, fewest first. The rules, in order: the share
    (`share` None: none to count), the audio table's `rows` free for a
    run's session (a fifth source is refused), and the tiers -- a run
    `shares` when its runtime holds several runs at once
    (`shares_runtime`); one that does not runs alone. A service counts in
    the share alone."""
    need, py = new
    if share is not None and need <= share:
        total = need
        for r in running:
            total += r[1]
        for r in held:
            total += r[1]
        if total > share:
            out = []
            for r in sorted(list(running) + list(held), key=lambda r: -r[1]):
                out.append(r[0])
                total -= r[1]
                if total <= share:
                    break
            return out
    if running and (len(running) >= rows or len(running) >= RUN_MAX):
        return [running[0][0]]
    if running and not py:
        return [r[0] for r in running]
    out = [r[0] for r in running if not r[2]]
    return out or None
