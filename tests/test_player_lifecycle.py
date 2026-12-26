"""Player lifecycle pins: the run's WORLD dies at exit, HOME drops the
workspace pins, and the text-mode flip survives a PLAY-then-exit round trip."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _open_game(ws, title="Star Catcher"):
    for i, c in enumerate(ws.launcher.items):
        if c["title"] == title:
            ws.launcher.sel = i
            ws.open()
            return
    raise AssertionError("no seed cart titled " + title)


def test_release_world_on_exit_drops_the_cart_world(tmp_path):
    """#66 repeat-run fragmentation fix: exiting a run releases the WORLD at
    exit (ns cleared in place + _update/_draw dropped), so the next cart builds
    into a compact heap instead of around the previous world's corpse. go_home's
    old `ns = None` kept everything alive through _update's closure."""
    import gc
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_game(ws)
    for _ in range(10):
        ws.frame(1 / 60)
    assert ws.run.player.update is not None
    ns = ws.run.player.ns
    assert ns and "_update" in ns
    ws.home.go_home()
    # The run's world is gone: hooks nulled, the ns dict itself emptied (so any
    # lingering function object no longer pins its globals).
    assert ws.run.player.update is None and ws.run.player.draw is None
    assert ws.run.player.ns is None
    assert len(ns) == 0
    gc.collect()
    # And the pause menu's Quit path funnels through the same release.
    _open_game(ws)
    for _ in range(5):
        ws.frame(1 / 60)
    ns2 = ws.run.player.ns
    assert ns2 and ws.run.player.update is not None
    ws.spine.exit_to_caller()
    assert ws.run.player.update is None
    assert len(ns2) == 0


def test_go_home_drops_the_workspace_pins(tmp_path):
    """#66 pin-field fix: returning HOME re-slims the fat cart (its rehydrated
    src/sprites strings were permanent mid-heap pins when the same cart was
    reopened) and swaps in a fresh empty Project (the old sheet/tilemap/images
    were pins too). The editor path is untouched -- only go_home."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_game(ws)
    cart = ws.cart
    proj = ws.run.project
    assert cart.get("lazy") is False          # rehydrated fat for the run
    assert proj.sheet is not None
    ws.home.go_home()
    assert cart.get("lazy") is True           # re-slimmed at exit
    assert "src" not in cart
    assert ws.run.project is not proj             # fresh empty workspace
    assert ws.run.project.sheet is None
    assert ws.run.fat_cart is None
    # And the cart still reopens fine (rehydrates from the store).
    _open_game(ws)
    assert ws.cart.get("lazy") is False
    for _ in range(3):
        ws.frame(1 / 60)
    assert ws.cart_error is None


def test_text_mode_restored_on_play_exit_to_code_tab(tmp_path):
    """#80: PLAY from the CODE tab -> exit returns to the SAME tab, which is not
    a tab CHANGE, so set_menu_view's text-mode flip never fired -- the keyboard
    stayed in the cart's raw/game mode and sym+digit typed nothing. The mode
    is the input policy's, derived from the tab the exit lands on."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.home.set_home_tab("make")
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("title") == "Bench")   # Moy's Jump opens in Junior
    ws.home.launch_selected()
    ws.text.set_menu_view("code")
    ws.input_policy.sync()                  # the frame's look at the mode
    assert ws.input.text_mode is True          # code tab = typing mode
    ws.text.leave_menu()                            # PLAY: cart wants game keys
    ws.input_policy.sync()                  # the frame's look at the mode
    assert ws.input.text_mode is False
    ws.spine.exit_to_caller()                        # Quit back to the code tab
    assert ws.wm.top_is("menu")
    ws.input_policy.sync()                  # the frame's look at the mode
    assert ws.input.text_mode is True          # the #80 fix: mode restored
    # And returning to a NON-text tab stays in game-key mode.
    ws.text.set_menu_view("config")
    ws.text.leave_menu()
    ws.spine.exit_to_caller()
    ws.input_policy.sync()                  # the frame's look at the mode
    assert ws.input.text_mode is False


def test_the_exit_boundary_reports_the_sram_headroom_the_run_had(tmp_path, capsys,
                                                                 monkeypatch):
    """#211: at the exit boundary -- where pmem already flushes -- a Lua run
    says what internal SRAM it actually had and whether the floor ever pushed
    it into the ~2x-slower PSRAM regime. The report is read AFTER the VM is
    closed, which is why moycore's meters survive close() and reset at
    run_begin instead.

    A PYTHON cart has no such allocator, so it reports None -- and must not
    inherit the last Lua run's verdict, which is what the clear in start() is
    for. None, never zeros: "fitted with nothing to spare" and "could not have
    tipped at all" are different answers.
    """
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_game(ws)                                  # a Python cart
    for _ in range(5):
        ws.frame(1 / 60)
    assert ws.run.player.sram_report() is None, \
        "a Python cart run reported an allocator it does not have"

    # The host's moycore with a Lua run's report: the next Python run still
    # reads its sheet through it (moycore.sheet_read).
    import moycore
    monkeypatch.setattr(moycore, "sram_report", lambda: (21504, True, 24576),
                        raising=False)
    ws.diag_live = True
    ws.run.player.lua = type("L", (), {"close": lambda _s: None})()
    ws.home.go_home()                                    # release_world, the boundary
    assert ws.run.player.sram_report() == {
        "sram_free_min": 21504, "psram_fallback": True, "floor": 24576}
    line = [l for l in capsys.readouterr().out.splitlines() if " SRAM " in l]
    assert len(line) == 1 and "min=21504 fallback=1 floor=24576" in line[0], line

    _open_game(ws)                                  # the next run is Python again
    for _ in range(3):
        ws.frame(1 / 60)
    assert ws.run.player.sram_report() is None, \
        "a Python cart inherited the previous Lua run's headroom report"


def test_the_exit_line_reads_the_heap_and_allocates_nothing_to_measure_it(
        tmp_path, capsys, monkeypatch):
    """Measurement mode's MEMX line reads the largest free run and the
    system's largest block after the exit's one collect: an allocation that
    probed for them would grow a split heap by an area of its own size, which
    held the PSRAM the next compiled cart's launch counts (on the Guition S3 it
    stopped the VM for Hello Wasm)."""
    import gc
    import sys
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    player_diag = sys.modules[type(ws.run.player)._diag_frag.__module__]
    _open_game(ws)
    for _ in range(5):
        ws.frame(1 / 60)
    events = []
    real_collect = gc.collect
    monkeypatch.setattr(gc, "collect", lambda *a: events.append("collect") or real_collect())
    monkeypatch.setattr(gc, "mem_free", lambda: events.append("free") or (64 << 20),
                        raising=False)
    monkeypatch.setattr(gc, "area_map", lambda: events.append("map") or (
        (0, 0, 1 << 20, 0, 96 << 10, 0), (0, 0, 1 << 20, 0, 200 << 10, 0)), raising=False)
    monkeypatch.setattr(player_diag, "bytearray",
                        lambda n: events.append(n) or b"", raising=False)
    ws.diag_live = True
    ws.home.go_home()
    assert not [e for e in events if isinstance(e, int)], "the exit allocated to measure: %r" % events
    collects = [i for i, e in enumerate(events) if e == "collect"]
    assert len(collects) == 1, "the exit collected other than once: %r" % events
    assert "free" in events[collects[0]:] and "map" in events[collects[0]:], events
    line = [l for l in capsys.readouterr().out.splitlines() if " MEMX " in l]
    assert len(line) == 1 and "free=65536k big=200k grow=- int=-/-" in line[0], line


def test_a_front_run_ends_with_its_machine_code_given_back(tmp_path, monkeypatch):
    """#360: the esp32 port's exec arena (the native emitter's blobs, internal
    SRAM) goes back as the last Python run ends, its code cache with it; on the Guition S3 the last roster cart's blobs were held at the
    desk to the next compile and read as the session's internal SRAM drift.
    While another world runs its code stays."""
    from runtime import host_app
    from runtime import player as player_mod
    freed = []
    monkeypatch.setattr(player_mod, "_free_native_code", lambda: freed.append(1) or True)
    monkeypatch.setattr(player_mod, "_CODE_RUNS", set())
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_game(ws)
    for _ in range(5):
        ws.frame(1 / 60)
    assert player_mod._CODE_CACHE
    ws.home.go_home()
    assert freed == [1] and not player_mod._CODE_CACHE

    _open_game(ws)
    for _ in range(5):
        ws.frame(1 / 60)
    was = len(freed)
    player_mod._CODE_RUNS.add(-1)               # another run's
    ws.spine.exit_to_caller()
    assert len(freed) == was and player_mod._CODE_CACHE


def test_a_lua_run_s_bound_methods_go_with_it(tmp_path):
    """The Player's handles on a Lua run (its flag applier and pmem reader)
    are dropped at exit with its hooks: each is a bound method of the run,
    and one kept held the dead run, its whole object graph, until the next
    launch, on the gc heap wherever that run had left it."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_game(ws, "Brick Siege Lua")
    for _ in range(5):
        ws.frame(1 / 60)
    pl = ws.run.player
    assert pl.lua is not None and pl._flag_put is not None
    ws.home.go_home()
    assert pl._flag_put is None and pl._pmem_read is None
