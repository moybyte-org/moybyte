"""`SystemStore` + `StoreHandle` + the achievement event push (#209 landing B).

Three mechanisms this landing introduced, each of which fails SILENTLY when it
breaks -- which is why they are pinned directly rather than left to the goldens:

  1. THE STORE IS NEVER REBOUND. `ws.system` is a plain alias of the store's own
     rows and `load()` replaces them in place. A landing that re-assigned either
     name would leave every alias in the shell (the settings writers, the
     launcher's favorites read, `app_context.Prefs`, the crash guard) writing
     into an orphan nobody persists -- and nothing would raise. Its one way in
     is `set`, which persists; a write that fails stays dirty for the next.
  2. THE GUARD IS ONE OBJECT. `StoreHandle` reads the store, the root,
     `can_manage` and the SD session wrapper THROUGH `ws` per call, because none
     of them exists when the collaborator is built.
  3. THE BANNER IS PUSHED, NOT POLLED. An unlock writes its deadline into a
     flat kernel field at event time; the per-frame gates read that int and
     must not call into `ach` / `ach_ui` at all.
"""

import sys
import types

import pytest

from runtime import crash_guard, host_app, moy_carts, system_store
from ws_helpers import build_ws, settle_badges

DT = 1 / 30.0


def _ws(tmp_path):
    """A console with every self-animating source stilled, so `_animating` is
    answering about the overlays and nothing else."""
    ws = build_ws(tmp_path)
    ws.look.select_wallpaper(None, persist=False)
    settle_badges(ws)
    ws.toast_until = 0
    ws.splash_until = None
    return ws


class _Tripwire:
    """Any attribute touch is a failure, and it names itself."""

    def __init__(self, what):
        self._what = what

    def __getattr__(self, name):
        raise AssertionError(
            "the per-frame gate reached %s.%s -- the overlay deadlines are "
            "pushed, not polled" % (self._what, name))


class _AngryStore:
    """A cart store whose every settings verb fails. Nothing here may raise out
    of the console: a card pulled mid-session is not a crash."""

    def saves_wait(self):
        """The saver holds nothing."""

    def load_system(self, root):
        raise OSError("card gone")

    def save_system(self, settings, root):
        raise OSError("card gone")

    def save_system_file(self, text, root):
        raise OSError("card gone")


# ---------------------------------------------------------------------------
# 1. the store identity
# ---------------------------------------------------------------------------

def test_ws_system_is_the_stores_own_rows(tmp_path):
    ws = _ws(tmp_path)
    assert ws.system is ws.prefs.rows


def test_a_load_replaces_the_rows_in_place(tmp_path):
    """The mechanism the whole landing rests on: `load_system()` must not rebind
    either name, or every alias in the shell goes stale at boot."""
    ws = _ws(tmp_path)
    alias = ws.system                       # what the writers/Prefs/the guard hold
    moy_carts.save_system({"font_scale": 1, "marker": "from-the-card"},
                          ws.carts_root)
    ws.spine.load_system()
    assert ws.system is alias
    assert ws.prefs.rows is alias
    assert alias.get("marker") == "from-the-card"


def test_a_load_replaces_what_was_there(tmp_path):
    """Not a merge: a key the card does not carry is GONE after the load, which
    is what "the file is the state" means."""
    ws = _ws(tmp_path)
    ws.system.set("stale", 1)
    moy_carts.save_system({"marker": 2}, ws.carts_root)
    ws.spine.load_system()
    assert ws.system.text("stale") is None
    assert ws.system.get("marker") == 2
    assert not ws.system.dirty()            # what was read is what is on the card


def test_a_load_with_no_store_keeps_what_is_there(tmp_path):
    """An embedded boot has no card to read: the in-RAM settings survive rather
    than being wiped by a load that could not happen."""
    ws = _ws(tmp_path)
    ws.system.set("chosen", "here")
    ws.carts_store = None
    ws.prefs.load()
    assert ws.system.get("chosen") == "here"


def test_a_store_that_raises_leaves_the_settings_empty_and_boots(tmp_path):
    ws = _ws(tmp_path)
    ws.system.set("stale", 1)
    ws.carts_store = _AngryStore()
    ws.prefs.load()                         # must not raise
    assert ws.system.keys() == []
    assert ws.system is ws.prefs.rows


def test_a_safe_start_ignores_the_file_and_leaves_it_alone(tmp_path, monkeypatch):
    """SAFE on the kernel's recovery screen (native/moy_kernel): the console
    starts on the defaults -- no wallpaper, nothing the settings would run --
    and writes nothing back, so the next ordinary boot reads the owner's file
    as it was."""
    kernel = types.ModuleType("moy_kernel")
    kernel.mode = lambda: "safe"
    monkeypatch.setitem(sys.modules, "moy_kernel", kernel)
    assert system_store.safe_mode()
    ws = _ws(tmp_path)
    ws.prefs.safe = system_store.safe_mode()
    moy_carts.save_system({"wallpaper": "aurora", "marker": 1}, ws.carts_root)
    ws.spine.load_system()
    assert ws.system.get("marker") is None and ws.system.get("wallpaper") is None
    assert ws.look.wallpaper_id is None            # no wallpaper cart runs
    ws.system.set("theme", "berry")
    assert moy_carts.load_system(ws.carts_root) == {"wallpaper": "aurora", "marker": 1}
    kernel.mode = lambda: "start"
    assert not system_store.safe_mode()


# ---------------------------------------------------------------------------
# 2. the crash guard over that dict
# ---------------------------------------------------------------------------

def test_the_crash_guard_sees_a_reload(tmp_path):
    """The wart this landing retired: the guard used to be handed a CALLABLE
    because `load_system()` rebound the dict. It holds the dict itself now, so
    the strikes a reload brings back have to land where it is counting -- a
    guard reading its own private copy would report the boot-time count forever
    and never raise."""
    ws = _ws(tmp_path)
    assert ws.app_guard.arm("some_app") is True
    assert ws.app_guard.strikes("some_app") == 1
    ws.app_guard.release()                          # that run ended unhealed
    # What a board that died twice holding this app comes back to.
    moy_carts.save_system(
        {crash_guard.KEY: {"strikes": {"some_app": 2}, "open": None}},
        ws.carts_root)
    ws.spine.load_system()
    assert ws.app_guard.strikes("some_app") == 2
    assert ws.app_guard.arm("some_app") is True     # its third and last
    assert ws.app_guard.disabled("some_app") is True


def test_the_crash_guard_persists_through_the_store(tmp_path):
    """`arm` writes a strike to system/settings through the rows' save hook -- so a
    board that DIED holding one still knows on the next boot."""
    ws = _ws(tmp_path)
    ws.app_guard.arm("some_app")
    on_card = moy_carts.load_system(ws.carts_root)
    assert on_card["app_guard"]["strikes"]["some_app"] == 1
    assert on_card["app_guard"]["open"] == "some_app"


# ---------------------------------------------------------------------------
# 3. StoreHandle
# ---------------------------------------------------------------------------

def test_the_handle_reads_the_store_through_ws_per_call(tmp_path):
    """The wiring-order trap, made structurally impossible: a handle built
    before `build_console` injected anything answers about the console
    as it is NOW, not as it was at construction."""
    ws = _ws(tmp_path)
    handle = system_store.StoreHandle(ws)   # as if built at __init__ time
    store, root = ws.carts_store, ws.carts_root
    ws.carts_store = None
    ws.carts_root = None
    assert handle.ready() is False
    assert handle.writable() is False
    ws.carts_store, ws.carts_root = store, root
    assert handle.ready() is True
    assert handle.writable() is True
    ws.can_manage = False                   # set AFTER the store, on real boards
    assert handle.ready() is True
    assert handle.writable() is False


def test_every_store_touch_runs_inside_one_sd_session(tmp_path):
    """On the T-Deck `_with_sd` mounts the card and releases it; a read or write
    that skipped it is the documented panic, so the handle is the only route."""
    ws = _ws(tmp_path)
    sessions = []
    inner = ws.with_sd

    def counting(fn):
        sessions.append(1)
        return inner(fn)

    ws.with_sd = counting
    ws.system.set("k", 1)
    ws.prefs.load()
    assert len(sessions) == 3           # the write; the settings' read, the apps' prefs'
    ws.app_prefs.rows("demo").set("k", 1)
    assert len(sessions) == 4


def test_a_stepped_save_is_two_sessions_and_yields_to_a_newer_write(tmp_path):
    """`save_steps` (the install prompt's consent) writes the rows in two
    store sessions a frame apart -- the backup, then the marker and the file
    -- and leaves them clean; a write of the rows between the two is the one
    that lands, whole."""
    ws = _ws(tmp_path)
    sessions = []
    inner = ws.with_sd

    def counting(fn):
        sessions.append(1)
        return inner(fn)
    ws.with_sd = counting
    ws.system.set("k", 1, False)
    steps = ws.prefs.save_steps()
    next(steps)
    assert len(sessions) == 1 and ws.system.dirty()
    assert next(steps, None) is None
    assert len(sessions) == 2 and not ws.system.dirty()
    assert moy_carts.load_system(ws.carts_root)["k"] == 1
    ws.system.set("k", 2, False)
    steps = ws.prefs.save_steps()
    next(steps)
    ws.system.set("other", 3)               # a toggle saves the rows meanwhile
    assert next(steps, None) is None and not ws.system.dirty()
    got = moy_carts.load_system(ws.carts_root)
    assert got["k"] == 2 and got["other"] == 3
    # a flush of the same rows between the two takes the rows' file view,
    # which on a board empties the one the first op wrote: the second op
    # takes the view again, so the file is the rows' whole
    ws.system.set("k", 4, False)
    steps = ws.prefs.save_steps()
    next(steps)
    ws.system.flush()
    assert next(steps, None) is None and not ws.system.dirty()
    with open(moy_carts.system_store_path(ws.carts_root)) as f:
        assert f.read() == ws.system.file()


def test_a_read_only_console_attempts_no_write(tmp_path):
    """`can_manage` False is a build with nowhere to put a write -- not a
    failure to report, and not a call to make."""
    ws = _ws(tmp_path)
    attempts = []
    ws.with_sd = lambda fn: attempts.append(1)
    ws.can_manage = False
    ws.system.set("k", 1)
    assert attempts == []
    assert ws.system.get("k") == 1 and not ws.system.dirty()   # not a failure


def test_a_failing_write_is_not_fatal(tmp_path):
    ws = _ws(tmp_path)
    good = ws.carts_store
    ws.carts_store = _AngryStore()
    ws.system.set("theme", "berry")         # must not raise
    assert ws.system.get("theme") == "berry"    # and the choice still holds in RAM
    assert ws.system.dirty()                # ...as a write that has not landed
    ws.carts_store = good
    ws.system.set("name", "Zed")            # the next write carries it
    assert not ws.system.dirty()
    assert moy_carts.load_system(ws.carts_root)["theme"] == "berry"


# ---------------------------------------------------------------------------
# 4. the event push (rev 3): every arm site -> one flat kernel field
# ---------------------------------------------------------------------------

def test_an_unlock_arms_the_toast_deadline(tmp_path):
    ws = _ws(tmp_path)
    assert ws.toast_until == 0
    assert ws.ach.award("first_open") is True
    settle_badges(ws)                       # the achievements process's post
    assert ws.toast_until, "the unlock hook did not arm the banner"
    assert ws.ach.toast[1] == "First Steps"
    assert ws.animating(DT) is True


def test_a_second_unlock_replaces_the_banner_and_extends_it(tmp_path):
    """There is no toast QUEUE and there never was -- `award` overwrites its
    payload. A later unlock must therefore also push the deadline out, or the
    second banner would inherit the first one's remaining time."""
    ws = _ws(tmp_path)
    ws.ach.award("first_open")
    settle_badges(ws)
    first = ws.toast_until
    ws.toast_until = first - 1000          # as if 1s of it had elapsed
    ws.ach.award("konami")
    settle_badges(ws)
    assert ws.ach.toast[1] == "Secret Coder"
    assert ws.toast_until >= first


def test_the_three_eggs_arm_the_banner_once(tmp_path):
    """An egg's first find is its secret's unlock banner; a second shows
    nothing."""
    for trigger in ("clock", "secret", "konami"):
        ws = _ws(tmp_path)
        au = ws.ach_ui

        def run():
            if trigger == "clock":
                for _ in range(au._CLOCK_TAP_GOAL):
                    au._tap_clock()
            elif trigger == "secret":
                for _ in range(au._SECRET_TAP_GOAL):
                    au._tap_secret_door()
            else:
                for name in au._KONAMI:
                    au._konami_step(name)
        run()
        settle_badges(ws)
        assert ws.toast_until and ws.ach.toast[3], trigger     # a secret's banner
        assert ws.animating(DT) is True, trigger
        settle_badges(ws)
        ws.toast_until = 0
        run()
        settle_badges(ws)
        assert ws.toast_until == 0, trigger


def test_the_banner_animates_until_its_deadline_and_then_stops(tmp_path):
    ws = _ws(tmp_path)
    ws.toast_until = host_app.console._ticks_ms() + 5000
    assert ws.animating(DT) is True
    ws.toast_until = host_app.console._ticks_ms() - 1
    assert ws.animating(DT) is False


def test_the_wm_gates_the_banner_on_its_deadline(tmp_path):
    """The other per-frame reader: the memoized stack's signature. Same field,
    same expiry -- an overlay that animates but never composites (or the
    reverse) is the failure mode of two independent predicates."""
    ws = _ws(tmp_path)
    layer = ws.toast_layer
    assert ws.wm.overlay_sig() & 32 == 0
    assert layer not in ws.wm.overlay_stack()
    ws.toast_until = host_app.console._ticks_ms() + 5000
    assert ws.wm.overlay_sig() & 32 == 32
    assert layer in ws.wm.overlay_stack()
    ws.toast_until = host_app.console._ticks_ms() - 1
    assert ws.wm.overlay_sig() & 32 == 0
    assert layer not in ws.wm.overlay_stack()


def test_the_frame_gates_never_call_into_the_achievement_objects(tmp_path):
    """The point of the flip. Both gates run on EVERY loop iteration of the
    console's life, and must not ask an object whether a banner is up."""
    ws = _ws(tmp_path)
    ws.ach = _Tripwire("ach")
    ws.ach_ui = _Tripwire("ach_ui")
    assert ws.animating(DT) is False
    assert ws.wm.overlay_sig() >= 0
    ws.toast_until = host_app.console._ticks_ms() + 5000
    assert ws.animating(DT) is True
    assert ws.wm.overlay_sig() & 32 == 32


def test_the_toast_still_draws_while_its_deadline_is_up(tmp_path):
    """The objects are cold, not gone: the payload is read at DRAW time, and
    the banner has to survive the round trip through the layer stack."""
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.pointer.visible = False
    ws.ach.award("first_open")
    settle_badges(ws)
    assert ws.toast_layer in ws.wm.overlay_stack()
    drv.frame(DT)                           # draws it -- an unset payload raises
    ws.toast_until = host_app.console._ticks_ms() - 1
    assert ws.toast_layer not in ws.wm.overlay_stack()


# ---------------------------------------------------------------------------
# 5. the write-behind (system_store.py, THE WRITE-BEHIND)
# ---------------------------------------------------------------------------

def _on_card(ws, key):
    return moy_carts.load_system(ws.carts_root).get(key)


def _behind(tmp_path):
    """A console whose frame has run: from here a write follows its set."""
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    ws.system.set("name", "Ann")
    return ws, drv


def test_before_the_first_frame_a_write_lands_as_it_is_made(tmp_path):
    ws = _ws(tmp_path)
    ws.system.set("name", "Ann")
    assert _on_card(ws, "name") == "Ann" and not ws.system.dirty()


def test_a_change_applies_at_once_and_the_card_follows_on_a_quiet_frame(tmp_path):
    ws, drv = _behind(tmp_path)
    assert ws.system.get("name") == "Ann"           # applied at once
    assert _on_card(ws, "name") is None and ws.system.dirty()
    for _ in range(6):                              # the desk goes quiet
        drv.frame(DT)
    assert _on_card(ws, "name") == "Ann" and not ws.system.dirty()


def test_ten_changes_are_one_write(tmp_path):
    ws, drv = _behind(tmp_path)
    writes = []
    store = ws.carts_store
    inner = store.save_system_behind

    def save(text, root):
        writes.append(1)
        return inner(text, root)
    ws.carts_store = types.SimpleNamespace(
        **{k: getattr(store, k) for k in dir(store) if not k.startswith("__")})
    ws.carts_store.save_system_behind = save
    for v in range(10):
        ws.system.set("volume", v)
    assert writes == []
    for _ in range(6):
        drv.frame(DT)
    assert writes == [1] and _on_card(ws, "volume") == 9


def test_a_write_that_failed_is_made_again_at_the_way_out(tmp_path, monkeypatch):
    """With no other change to carry it: a reboot's write_now makes it, and
    says so while it still fails."""
    ws, drv = _behind(tmp_path)
    full = [1]
    view = type(ws.system).file_view

    def file_view(self):
        if full:
            raise MemoryError()
        return view(self)
    monkeypatch.setattr(type(ws.system), "file_view", file_view)
    ws.system.set("volume", 7)
    for _ in range(6):
        drv.frame(DT)
    assert ws.system.dirty()
    assert not ws.prefs.write_now(), "nothing says it is kept"
    full.clear()
    assert ws.prefs.write_now()
    assert not ws.system.dirty() and _on_card(ws, "volume") == 7


def test_a_write_refused_with_the_heap_full_is_owed(tmp_path, monkeypatch):
    """Python's own heap full: the write is refused and so is the line that
    says it. The way out still makes the write, and until then does not
    answer that the rows are kept."""
    ws, drv = _behind(tmp_path)
    full = [1]
    view = type(ws.system).file_view

    def refused(fn):
        def call(*a):
            if full:
                raise MemoryError()
            return fn(*a)
        return call
    monkeypatch.setattr(type(ws.system), "file_view", refused(view))
    monkeypatch.setattr(system_store, "_err_text", refused(system_store._err_text))
    ws.system.set("volume", 7)
    for _ in range(2):
        with pytest.raises(MemoryError):
            ws.prefs.write_now()
    assert ws.system.dirty()
    full.clear()
    assert ws.prefs.write_now()
    assert not ws.system.dirty() and _on_card(ws, "volume") == 7


def _store_copy(ws):
    """The console's store, its functions this test's to replace; the store."""
    store = ws.carts_store
    ws.carts_store = types.SimpleNamespace(
        **{k: getattr(store, k) for k in dir(store) if not k.startswith("__")})
    return store


def test_the_saver_s_failed_write_is_owed_with_the_heap_full(tmp_path, monkeypatch):
    """The saver could not write, and Python's heap has room neither for a
    value nor for the line that says it: the way out makes the write again,
    and nothing answers that the rows are kept before it landed."""
    ws, drv = _behind(tmp_path)
    store = _store_copy(ws)
    ws.carts_store.save_system_behind = lambda text, root: None
    ws.carts_store.system_saved = lambda root, wait=False: False
    ws.system.set("volume", 7)

    def refused(*a, **kw):
        raise MemoryError()
    with monkeypatch.context() as full:
        for name in ("keys", "text", "set_text"):
            full.setattr(type(ws.system), name, refused)
        full.setattr(system_store, "print", refused, raising=False)
        for _ in range(2):
            with pytest.raises(MemoryError):
                ws.prefs.write_now()
    assert ws.system.dirty()
    ws.carts_store = store
    assert ws.prefs.write_now()
    assert not ws.system.dirty() and _on_card(ws, "volume") == 7


def test_an_app_s_prefs_the_store_refused_are_said_at_the_way_out(tmp_path):
    """A restart asks first: an app's prefs whose write failed wait in their
    store, and the way out makes the write or says it could not."""
    ws, drv = _behind(tmp_path)
    store = _store_copy(ws)

    def refused(*a):
        raise OSError(28, "full")
    ws.carts_store.save_prefs_rows = refused
    rows = ws.app_prefs.rows("demo")
    rows.set("level", 4)
    assert rows.dirty() and ws.keep_everything() == ["Settings"]
    ws.carts_store = store
    assert ws.keep_everything() == [] and not rows.dirty()
    assert "demo" in [ns for ns, _text in moy_carts.load_prefs(ws.carts_root)]


def test_a_busy_console_writes_within_the_second(tmp_path, monkeypatch):
    """No quiet frame comes (a slider dragged, a game's window ticking): the
    deadline writes it, a second after the change."""
    from ws_helpers import hold_ticks
    now = [10_000]
    hold_ticks(monkeypatch, now)
    ws, drv = _behind(tmp_path)
    ws.system.set("name", "Bo")
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(DT)
    assert _on_card(ws, "name") is None
    now[0] += system_store.SystemStore.BEHIND_MS
    ws.mark_dirty()
    drv.frame(DT)
    assert _on_card(ws, "name") == "Bo"


def test_a_power_cut_inside_the_second_loses_the_last_change_never_the_file(tmp_path):
    ws, drv = _behind(tmp_path)
    for _ in range(6):
        drv.frame(DT)
    ws.system.set("name", "Cy")                     # ... and the power goes
    again = build_ws(tmp_path)
    assert again.system.get("name") == "Ann"


def test_sleep_writes_first(tmp_path):
    from runtime import idle_ladder, moy_loop
    ws, _drv = _behind(tmp_path)
    ws.idle_ladder = idle_ladder.IdleLadder(ws, moy_loop, 300)
    ws.menu_ui._menu_sleep()
    assert _on_card(ws, "name") == "Ann"


def test_a_reboot_writes_first(tmp_path):
    ws, _drv = _behind(tmp_path)
    seen = []
    ws.reboot_hook = lambda: seen.append(_on_card(ws, "name"))
    ws.menu_ui.reboot()
    assert seen == ["Ann"]


def test_an_update_s_reset_writes_first(tmp_path):
    from ticks import _ticks_ms
    ws, _drv = _behind(tmp_path)
    seen = []

    class _Updater:
        def reset(self):
            seen.append(_on_card(ws, "name"))

    ws.updater = _Updater()
    ui = ws.update_ui
    ui._upd_phase = "done"
    ui._upd_at = _ticks_ms() - 5000             # past the "UPDATED!" pause
    ui._pump_update(DT)
    assert seen == ["Ann"]


def test_a_cart_s_launch_writes_first(tmp_path):
    from ws_helpers import open_cart
    ws, _drv = _behind(tmp_path)
    open_cart(ws, "Star Catcher")
    assert ws.run.player.ns is not None          # its code ran
    assert _on_card(ws, "name") == "Ann"


def test_the_crash_guard_s_strike_is_on_the_card_before_the_cart_runs(tmp_path, monkeypatch):
    from ws_helpers import open_cart
    ws, _drv = _behind(tmp_path)
    seen = []
    arm = ws.app_guard.arm

    def arming(cid, proof=None):
        got = arm(cid, proof)
        seen.append(cid)
        return got
    monkeypatch.setattr(ws.app_guard, "arm", arming)
    open_cart(ws, "Notes")
    assert seen
    assert moy_carts.load_system(ws.carts_root)["app_guard"]["open"] == seen[0]


def test_the_saver_s_failed_write_leaves_the_rows_for_the_next(tmp_path):
    """The store's saver writes the file off the frame (moy_save_file); one
    that failed says so at the next frame, and the rows go dirty again so
    the next write carries them."""
    ws, drv = _behind(tmp_path)
    store = ws.carts_store
    ws.carts_store = types.SimpleNamespace(
        **{k: getattr(store, k) for k in dir(store) if not k.startswith("__")})
    ws.carts_store.system_saved = lambda root, wait=False: False
    for _ in range(6):
        drv.frame(DT)
    assert ws.system.dirty() and ws.system.get("name") == "Ann"
    ws.carts_store = store
    ws.system.set("volume", 3)
    assert ws.prefs.write_now()
    assert _on_card(ws, "name") == "Ann" and _on_card(ws, "volume") == 3
