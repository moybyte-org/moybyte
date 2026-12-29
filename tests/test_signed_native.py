"""A cart Moybyte built and signed runs its native module by default, without a
switch, on a console that does not confine native code too (owner,
2026-12-23): runtime/shell/app_perms.py's `native_on`, the one decision a
launch, a service, a command, a cart's modules, Settings' switch and the
"Running slowly" notice read.

The signature is read off each module's last bytes by the board's own C
(moy_ota_signed_tail, native/moy_net/moy_ota.h) through the host's binding,
under the throwaway key tests/test_ota_signing.py publishes standing for the
image's; whether the module is the one signed is the load's admission's
(moy_ota_admit_module) to say, and what the decision leaves to it is held here.
"""

import json
import os
import types

import pytest

import app_perms
import cart_modules
from runtime import host_app, net_binding
from test_compiled_cart import _DT, _built, _frame, DUAL
from test_ota_signing import TEST_KEYS
from test_wasm_signing import sign_with_test_key
from tools import elf_cart, wasm_module
from ws_helpers import no_unlock_banner

OPTED = {"perms": ["prefs", "full_access"], "off": []}
OFF = {"perms": ["prefs"], "off": ["full_access"]}
OPTED_OFF = {"perms": ["prefs", "full_access"], "off": ["full_access"]}
ASKED = {"perms": ["prefs"], "off": []}
MODULE = b"\x7fELF" + bytes(range(256)) * 8


def _sign(data, chip):
    return wasm_module.sign(data, chip, sign_with_test_key, scheme=elf_cart.sig_scheme())


@pytest.fixture
def here(monkeypatch):
    """app_perms on a console of the test's choosing, whose image's key is the
    test's."""
    was = dict(app_perms._HERE)
    monkeypatch.setattr(app_perms, "_net", lambda: types.SimpleNamespace(
        ota_signed_tail=lambda t: net_binding.ota_signed_tail(t, TEST_KEYS)))
    app_perms.forget_signed()
    yield app_perms
    app_perms._HERE.update(was)
    app_perms.forget_signed()


def _cart(tmp_path, files, **more):
    """A dual cart whose folder holds `files`, {name: bytes}."""
    d = tmp_path / "dual.moy"
    d.mkdir()
    for name, data in files.items():
        (d / name).write_bytes(data)
    app_perms.forget_signed()
    return dict({"id": "local.dual", "title": "Dual", "runtime": "wasm", "main": "main.wasm",
                 "native": ["esp32s3", "esp32p4"], "permissions": ["prefs"], "path": str(d)},
                **more)


def _both(data_of):
    return {"main.%s.elf" % c: data_of(c) for c in ("esp32s3", "esp32p4")}


SIGNED, UNSIGNED = _both(lambda c: _sign(MODULE, c)), _both(lambda c: MODULE)


@pytest.mark.parametrize("chip, files, rec, tier", [
    ("esp32s3", SIGNED, None, "elf"),           # Moybyte's, on an S3: by default
    ("esp32s3", SIGNED, ASKED, "elf"),          # ...an install that never asked for it too
    ("esp32s3", SIGNED, OFF, "wasm"),           # the switch off wins
    ("esp32s3", SIGNED, OPTED, "elf"),
    ("esp32s3", SIGNED, OPTED_OFF, "wasm"),
    ("esp32s3", UNSIGNED, None, "wasm"),        # anybody else's waits for the user
    ("esp32s3", UNSIGNED, ASKED, "wasm"),
    ("esp32s3", UNSIGNED, OPTED, "elf"),
    ("esp32s3", UNSIGNED, OPTED_OFF, "wasm"),
    ("esp32p4", SIGNED, None, "elf"),           # a P4 confines it: signed or not
    ("esp32p4", UNSIGNED, None, "elf"),
    ("esp32p4", SIGNED, OFF, "wasm"),
    ("esp32p4", UNSIGNED, OFF, "wasm"),
    (None, SIGNED, None, "wasm"),               # the browser
])
def test_the_one_decision(here, tmp_path, chip, files, rec, tier):
    cart = _cart(tmp_path, files)
    here._HERE.update(chip=chip, wasm=True)
    assert here.tier_of(cart, rec) == tier
    if chip is not None:
        assert here.native_on(cart, rec) == (tier == "elf")     # what Settings shows
        assert here.check(cart, rec, ())[2] is None             # and nothing refuses it


def test_a_trailer_no_key_of_the_image_made_is_unsigned(here, tmp_path, monkeypatch):
    """A module another key signed, one whose trailer was changed and one
    whose length word lies: each reads as nobody's, so it waits for the
    user. The key an index is reviewed under is none of the image's."""
    from runtime.carts import cart_index
    here._HERE.update(chip="esp32s3", wasm=True)
    good = SIGNED["main.esp32s3.elf"]
    changed = bytearray(good)
    changed[-40] ^= 1
    short = bytearray(good)
    short[-13] ^= 1
    for i, bad in enumerate((bytes(changed), bytes(short), good[:-1], good[-20:], b"")):
        (tmp_path / str(i)).mkdir()
        cart = _cart(tmp_path / str(i), {"main.esp32s3.elf": bad})
        assert not here.signed_native(cart) and here.tier_of(cart) == "wasm"
    monkeypatch.setattr(app_perms, "_net", lambda: net_binding)     # the image's own keys
    here.forget_signed()
    cart["path"] = str(tmp_path / "x")
    os.makedirs(cart["path"])
    with open(cart["path"] + "/main.esp32s3.elf", "wb") as f:
        f.write(good)
    assert here.tier_of(cart) == "wasm"
    baked = {k.hex() for k in net_binding.ota_keys()}
    assert baked and not baked & {n for n, _e in cart_index.REVIEW_KEYS}


def test_a_run_by_the_signature_never_admits_an_unsigned_module(here, tmp_path):
    """The run holds no `full_access`, so its load takes a signature that
    verifies and nothing else: a module changed under its trailer is refused,
    and so is one whose trailer went after the decision."""
    here._HERE.update(chip="esp32s3", wasm=True)
    cart = _cart(tmp_path, SIGNED)
    for rec in (None, ASKED):
        granted, absent, refusal = here.check(cart, rec, ())
        assert (granted, absent, refusal) == (["prefs"], [], None)
        assert not here.admits_unsigned(granted)
    good = SIGNED["main.esp32s3.elf"]
    body = bytearray(good)
    body[100] ^= 1
    assert net_binding.ota_signed_tail(bytes(body), TEST_KEYS)      # its trailer is ours
    for consented in (False, True):
        assert net_binding.ota_admit_module(bytes(body), elf_cart.sig_scheme(), "esp32s3",
                                            consented, TEST_KEYS)[0] == "bad signature"
    assert net_binding.ota_admit_module(good, elf_cart.sig_scheme(), "esp32s3", False,
                                        TEST_KEYS)[0] is None
    assert net_binding.ota_admit_module(MODULE, elf_cart.sig_scheme(), "esp32s3", False,
                                        TEST_KEYS)[0] == "unsigned module"
    # a P4's record from before the cart had a native module: by the signature too
    here._HERE.update(chip="esp32p4")
    assert here.check(cart, ASKED, ())[2] is None
    assert not here.admits_unsigned(here.check(cart, ASKED, ())[0])


def test_one_answer_a_cart_for_its_main_and_its_modules(here, tmp_path):
    """Retro's shape: a main and a module a type. Signed, each runs native;
    with one of them unsigned, none does until the user says so, so one
    switch is true of every run."""
    here._HERE.update(chip="esp32s3", wasm=True)
    man = {"moybyte": {"modules": {
        "gbc": {"types": ["application/x-gameboy-rom"], "native": ["esp32s3"]},
        "gba": {"types": ["application/x-gba-rom"], "native": ["esp32p4"], "wasm": "browser"}}}}
    s3 = _sign(MODULE, "esp32s3")
    files = {"main.esp32s3.elf": s3, "gbc.esp32s3.elf": s3, "gba.esp32p4.elf": MODULE,
             "manifest.json": json.dumps(man).encode()}
    cart = _cart(tmp_path, files, native=["esp32s3"], handles=["application/x-gameboy-rom"])
    run = cart_modules.run_of(cart, "application/x-gameboy-rom", "/r/a.gb")
    assert here.tier_of(cart) == here.tier_of(run) == "elf"
    with open(cart["path"] + "/gbc.esp32s3.elf", "wb") as f:
        f.write(MODULE)
    here.forget_signed([cart["path"]])
    assert here.tier_of(cart) == here.tier_of(run) == "wasm"
    assert here.native_choice(run) and not here.native_on(cart)
    assert here.tier_of(run, OPTED) == "elf"
    # a main with no native module still has the switch its modules are under
    bare = dict(cart, native=None)
    assert here.native_switch(bare) and not here.native_choice(bare)
    here._HERE.update(chip="esp32c3")
    assert not here.native_switch(bare)


def test_the_prompt_says_the_signed_code_and_is_not_asked_for_it(here, tmp_path):
    here._HERE.update(chip="esp32s3", wasm=True)
    cart = _cart(tmp_path, SIGNED)
    assert here.prompt(cart) == ["Keep its own settings", here.SIGNED]
    assert "full access to the console" in here.SIGNED
    assert here.perms_of(cart) == ["prefs"]                 # what a yes records
    assert here.prompt(dict(cart, permissions=[])) is None
    assert here.prompt(cart, ASKED) is None                 # an update asks nothing new
    here._HERE.update(chip="esp32p4")
    assert here.prompt(cart) == ["Keep its own settings", here.SIGNED_CONFINED]
    (tmp_path / "u").mkdir()
    (tmp_path / "p").mkdir()
    assert here.prompt(_cart(tmp_path / "p", UNSIGNED)) == \
        ["Keep its own settings", here.line("full_access")]
    here._HERE.update(chip="esp32s3")
    assert here.prompt(_cart(tmp_path / "u", UNSIGNED)) == ["Keep its own settings"]


def test_an_install_reads_the_signature_of_the_build_it_checks(here, tmp_path):
    """The prompt of a download names the native code of the files on hand,
    each install's own though they share one staging folder."""
    from runtime.shell import pkg
    here._HERE.update(chip="esp32s3", wasm=True)
    man = {"id": "local.dual", "title": "Dual", "runtime": "wasm",
           "moybyte": {"native": ["esp32s3"], "permissions": ["prefs"]}}
    consent = app_perms.Consent({})
    inst = types.SimpleNamespace(root=lambda: str(tmp_path), consent=lambda: consent,
                                 screen=lambda: (320, 240))
    stage = tmp_path / "install"
    stage.mkdir()
    (stage / "manifest.json").write_text(json.dumps(man))
    for files, said in ((SIGNED, True), (UNSIGNED, False)):
        (stage / "main.esp32s3.elf").write_bytes(files["main.esp32s3.elf"])
        aid, perms, lines, _un = pkg.install_check(inst, str(stage), "local.dual.moy", [])
        assert perms == ["prefs"] and (here.SIGNED in lines) is said


class _Store(dict):
    def set(self, k, v, save=True):
        self[k] = json.loads(json.dumps(v))


def test_the_switch_off_outlives_an_update():
    c = app_perms.Consent(_Store())
    c.record("local.dual", ["prefs"])
    c.turn("local.dual", "full_access", False)
    c.record("local.dual", ["prefs"])
    assert c.get("local.dual") == OFF
    c.turn("local.dual", "full_access", True)
    assert c.get("local.dual") == ASKED                     # it consented to nothing more


@pytest.mark.parametrize("files, rec, tier", [
    (SIGNED, ASKED, "elf"), (SIGNED, OFF, "wasm"), (UNSIGNED, ASKED, "wasm"),
    (UNSIGNED, OPTED, "elf")])
def test_a_service_and_a_command_run_the_module_the_decision_picks(here, tmp_path, monkeypatch,
                                                                   files, rec, tier):
    import scheduler
    import sh_door
    here._HERE.update(chip="esp32s3", wasm=True)
    ran = []
    # a service
    svc = _cart(tmp_path, files, type="service")
    sched = scheduler.Scheduler()
    monkeypatch.setattr(sched.compiled, "start", lambda p, ws, cart, t: ran.append(t) or p.pid)
    sched.start(svc, rec, (), {})
    # a command, through the shell's door
    cmd = dict(svc, type="command")

    def rt(name):
        return types.SimpleNamespace(command=lambda *a, **k: (ran.append(name), (0, None))[1])

    ws = types.SimpleNamespace(
        runtimes={"wasm": rt("wasm"), "elf": rt("elf")},
        consent=types.SimpleNamespace(for_run=lambda c: rec))
    monkeypatch.setattr(scheduler, "compiled_run", lambda *a: None)
    door = sh_door.ShellDoor(ws, types.SimpleNamespace(write=lambda fd, b: ran.append(b)))
    monkeypatch.setattr(here, "services", lambda ws: ())
    assert door.run_command(cmd, "dual", ["dual"], False) == 0, ran
    assert ran == [tier, tier]


# -- the console, on the host's module: its chip confines nothing, as an S3's --------------


@pytest.fixture
def ws(here, tmp_path):
    """A console holding the dual cart, its host module signed by the test's
    key, which the decision trusts and the load does not (moyhost_elf.c takes
    the image's keys): a signature that turns out not to verify."""
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = _built(DUAL, os.path.join(root, "dual.moy"))
    with open(dst + "/main.host.elf", "rb") as f:
        plain = f.read()
    with open(dst + "/main.host.elf", "wb") as f:
        f.write(_sign(plain, "host"))
    ws = no_unlock_banner(host_app.build_workstation(root))
    ws.plain = plain
    yield ws
    ws.spine.exit()


def _dual(ws, title="Dual C"):
    return next(c for c in ws.carts.all if c["title"] == title)


def test_a_signature_that_does_not_verify_is_refused_by_name(ws):
    ws.open(_dual(ws))
    p = ws.run.player
    assert "bad signature" in (p.cart_error or ""), p.cart_error
    assert p.lua is None
    ws.consent.opt(app_perms.app_id(_dual(ws)), "full_access", True)    # nor under a consent
    ws.open(_dual(ws))
    assert "bad signature" in (p.cart_error or ""), p.cart_error


def test_a_module_that_lost_its_trailer_is_refused_until_the_shelf_reads_it(ws):
    cart = _dual(ws)
    assert app_perms.tier_of(cart) == "elf"
    with open(cart["path"] + "/main.host.elf", "wb") as f:
        f.write(ws.plain)
    ws.open(cart)
    assert "unsigned module" in (ws.run.player.cart_error or ""), ws.run.player.cart_error
    ws.carts.rescan([cart["path"]])
    assert _frame(ws, "Dual C")[0] == "WasmRun"


def test_settings_the_run_and_the_notice_agree(ws):
    """The switch is on for the signed cart; off, the cart runs on its wasm
    module, and "Running slowly" sends the person to that switch."""
    import perms_ui
    aid = app_perms.app_id(_dual(ws))

    def shown():
        ws.open_settings()
        ws.settings_layer.open_page("permissions")
        ws.frame(_DT)
        return next(r for r in perms_ui.s.grants if r.app == "Dual C" and r.note)

    row = shown()
    assert (row.line, row.note, row.on) == ("Native code in Dual C", app_perms.SIGNED_NOTE, True)
    sl = ws.settings_layer
    x, y, w, h = sl._sub.box(aid + " signed/on")
    for down in (True, False):
        sl.handle_pointer(x + w // 2, y + h // 2, down)
        ws.mark_dirty()
        ws.frame(_DT)
    assert not app_perms.native_opted(ws.consent.get(aid))
    assert app_perms.tier_of(_dual(ws), ws.consent.get(aid)) == "wasm"
    sl.back()
    make = ws.runtimes["wasm"]

    def slow(ns, src):
        run = make(ns, src)
        run.interp, run.interp_cause = True, "missing"
        return run

    ws.runtimes["wasm"] = slow
    assert _frame(ws, "Dual C")[0] == "WasmRun"
    assert ws.notice_up[1] == "turn on its native code in Settings"
    assert shown().on is False


def test_the_two_rows_of_full_access_move_together(ws):
    """A cart whose manifest asks for `full_access` itself has its row and the
    native code switch, one record behind both."""
    import perms_ui
    cart = _dual(ws)
    cart["permissions"] = ["full_access"]
    aid = app_perms.app_id(cart)
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("permissions")
    ws.frame(_DT)

    def rows():
        return {r.perm: r.on for r in perms_ui.s.grants if r.aid == aid}

    assert rows() == {"full_access": True, "signed": True}
    for perm, on in (("signed", False), ("full_access", True)):
        x, y, w, h = sl._sub.box("%s %s/on" % (aid, perm))
        for down in (True, False):
            sl.handle_pointer(x + w // 2, y + h // 2, down)
            ws.mark_dirty()
            ws.frame(_DT)
        assert rows() == {"full_access": on, "signed": on}
        assert app_perms.native_on(cart, ws.consent.get(aid)) is on


def test_a_copy_keeps_the_signature_and_a_changed_module_loses_it(ws):
    """The signature vouches for the module's bytes and nothing else: a copy
    made on the console holds them, so it runs natively as the cart does; a
    module built again does not."""
    import moy_catalogue
    got = moy_catalogue.duplicate(_dual(ws)["h"], root=ws.carts_root, new_title="Mine")
    ws.carts.rescan()
    mine = _dual(ws, "Mine")
    assert mine["path"] != _dual(ws)["path"] and got is not None
    assert app_perms.tier_of(mine) == "elf"
    with open(mine["path"] + "/main.host.elf", "wb") as f:
        f.write(ws.plain)
    ws.carts.rescan([mine["path"]])
    assert app_perms.tier_of(_dual(ws, "Mine")) == "wasm"
    assert app_perms.tier_of(_dual(ws)) == "elf"
