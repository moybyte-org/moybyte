"""One C source, two targets (sdk/include/moybyte/cart.h): a compiled cart's C
builds to its wasm module and, through the SDK's adapter (sdk/src/moycart.c),
to a native module a chip, both in one .moy, and the console picks which runs
(runtime/shell/app_perms.py's tier_of):

  * the two draw the same frame from the same cart: tests/fixtures/wasm/
    dual.moy uses every kind of verb, the sheet, the map, a layer, a paint
    image, a scene, the config, par's items and a file's round trip, on the
    host's WAMR and as the host's module, and so does a game
    `moy app new --tier wasm --type game` writes;
  * the native module keeps what the wasm one keeps and plays what it plays
    (native/moy_elf/moy_os.h, A GAME'S CHANNELS): pmem, a pref and a written
    file across runs, a blit through a palette, blit565 and a blit of
    indices, and the audio verbs and the stream on the run's session;
  * the routing: the native module where the console confines it (the P4s)
    unless Settings turned its full access off, the wasm one elsewhere unless
    the user chose the native one (or Moybyte signed it,
    tests/test_signed_native.py), the other where one is missing, and the
    wasm one in the browser;
  * the consent: full access is asked for only where the native module runs;
  * `moy app build` writes main.wasm and a module a chip it is asked for, and
    `moy app check` reads a dual cart as a wasm one;
  * every verb of moy-spec's header has a native body.
"""

import json
import os
import re
import shutil
import time

import pytest

from runtime import host_app
from tools import elf_cart, wasm_cart
from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUAL = os.path.join(ROOT, "tests", "fixtures", "wasm", "dual.moy")
SAKURA = os.path.join(ROOT, "system_carts", "moybyte.sakura_c.moy")
_DT = 1.0 / 30.0


def _built(src, dst):
    from runtime import moy_wasm
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    try:
        wasm_cart.build(src, dst, [], signed=False)
    except wasm_cart.ToolchainMissing as exc:
        pytest.skip(str(exc))
    elf_cart.build(dst, dst, ["host"], signed=False)
    return dst


def _ws(tmp_path, src=DUAL, folder="dual.moy"):
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    _built(src, os.path.join(root, folder))
    return no_unlock_banner(host_app.build_workstation(root))


def _frame(ws, title, frames=4):
    quiesce(ws)
    open_cart(ws, title)
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    drv = make_drv(ws)
    for _ in range(frames):
        drv.frame(_DT)
    assert p.cart_error is None, p.cart_error
    quiesce(ws)
    kind = type(p.lua).__name__
    px = bytes(ws.run.canvas._buf)
    ws.input.cart_quit = True
    for _ in range(2):
        drv.frame(_DT)
    return kind, px


def _opt(ws, cid, title, on=True):
    import app_perms
    ws.consent.opt(app_perms.app_id({"id": cid, "title": title}), "full_access", on)


def test_one_source_draws_the_same_frame_on_both_targets(tmp_path):
    ws = _ws(tmp_path)
    try:
        kind, wasm = _frame(ws, "Dual C")
        assert kind == "WasmRun"
        _opt(ws, "local.dual", "Dual C")
        kind, native = _frame(ws, "Dual C")
        assert kind == "ElfGame"
        assert wasm == native
        assert len(set(wasm)) > 8               # it drew something
    finally:
        ws.spine.exit()


def _twins(tmp_path, **cfg):
    """A workstation holding two copies of the built dual cart under their own
    ids, its config `cfg` added: "Dual W", run on the wasm module, and "Dual
    N", run on the native one, so each keeps its own pmem, prefs and files."""
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    built = _built(DUAL, os.path.join(root, "dual.moy"))
    for tag in ("w", "n"):
        dst = os.path.join(root, "dual_%s.moy" % tag)
        shutil.copytree(built, dst)
        mp = os.path.join(dst, "manifest.json")
        with open(mp) as f:
            man = json.load(f)
        man["id"], man["title"] = "local.dual_" + tag, "Dual " + tag.upper()
        man["moybyte"]["config"].update(cfg)
        with open(mp, "w") as f:
            json.dump(man, f)
    ws = no_unlock_banner(host_app.build_workstation(root))
    _opt(ws, "local.dual_n", "Dual N")
    return ws


def _pair(ws, frames=4):
    """Dual W's frame and Dual N's, each from its own tier."""
    kind, wasm = _frame(ws, "Dual W", frames)
    assert kind == "WasmRun"
    kind, native = _frame(ws, "Dual N", frames)
    assert kind == "ElfGame"
    return wasm, native


def test_pmem_a_pref_and_a_file_last_across_runs_on_both_targets(tmp_path):
    ws = _twins(tmp_path, mode=1)
    try:
        first = _pair(ws)
        assert first[0] == first[1]
        second = _pair(ws)
        assert second[0] == second[1]
        assert second[0] != first[0]            # each counted the second run
        third = _pair(ws)
        assert third[0] == third[1] and third[0] not in (first[0], second[0])
    finally:
        ws.spine.exit()


@pytest.mark.parametrize("mode", [2, 3, 4, 6, 7, 8, 9])
def test_a_blit_shows_the_same_frame_on_both_targets(tmp_path, mode):
    """2: a palette blit once, drawn over each frame after (the kept frame);
    3: blit565 and 4: a blit of indices, each frame, drawn over; 6: blit565
    each frame, nothing over it (the frame the adapter owes); 7: blit565
    once with nothing over it, drawn over from the next frame (the frame it
    showed); 8: a palette blit each frame, nothing over it (the indices and
    colours the adapter owes); 9: a palette blit once, nothing after (the
    palette frame shown again)."""
    ws = _twins(tmp_path, mode=mode)
    try:
        wasm, native = _pair(ws)
        assert wasm == native
        assert len(set(wasm)) > 16
    finally:
        ws.spine.exit()


def test_a_native_cart_that_only_blits_holds_no_frame_to_draw_over(tmp_path):
    """The SDK's two RGB565 frames, four bytes a pixel, are mapped at the first
    verb over a blitted frame (sdk/src/moycart.c's direct_room): never where
    each frame is a blit565 (6) or a palette blit (8) alone, from the first
    where a verb draws over each (3), from the next where it does later (7)."""
    from runtime import elf_binding
    held = {}
    for mode in (6, 8, 3, 7):
        ws = _twins(tmp_path / str(mode), mode=mode)
        try:
            quiesce(ws)
            open_cart(ws, "Dual N")
            p = ws.run.player
            assert p.cart_error is None, p.cart_error
            drv = make_drv(ws)
            for _ in range(4):
                drv.frame(_DT)
            assert type(p.lua).__name__ == "ElfGame"
            held[mode] = elf_binding.info(p.lua.pid)["mapped"]
            cv = ws.run.canvas
        finally:
            ws.spine.exit()
    assert held[6] == held[8]
    assert held[3] == held[7] == held[6] + 4 * cv.w * cv.h


def _audio_run(ws, title, frames=6):
    from runtime import audio_binding
    a = audio_binding.get()
    if a is None:
        pytest.skip("no host audio library")
    a.trace(True)
    quiesce(ws)
    open_cart(ws, title)
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    drv = make_drv(ws)
    for _ in range(frames):
        drv.frame(_DT)
    assert p.cart_error is None, p.cart_error
    kind = type(p.lua).__name__
    # (queued, mixed out, output frames mixed with it empty, room): a wasm run's
    # own stream on the host, the speaker's render-ahead ring for the native one
    counts = __import__("moycore").snd_counts() if kind == "WasmRun" else a.snd_counts()
    verbs = [tuple(r[1:]) for r in a.trace()
             if r[1] in (4, 5, 6, 7, 8, 9)]         # moy_aud.h's T_SFX .. T_LEVEL
    a.trace(False)
    ws.input.cart_quit = True
    for _ in range(2):
        drv.frame(_DT)
    return kind, verbs, counts[:3]


def test_the_audio_verbs_and_the_stream_reach_the_session_on_both_targets(tmp_path):
    ws = _twins(tmp_path, mode=5)
    try:
        kind, wasm, w_snd = _audio_run(ws, "Dual W")
        assert kind == "WasmRun"
        kind, native, n_snd = _audio_run(ws, "Dual N")
        assert kind == "ElfGame"
        assert len(wasm) == 8, wasm
        assert native == wasm
        # the cart keeps its stream full, and neither runs dry
        assert w_snd[0] > 2048 and w_snd[0] % 256 == 0 and w_snd[2] == 0, w_snd
        assert n_snd[0] % 256 == 0 and abs(n_snd[0] - w_snd[0]) <= 1024, n_snd
        assert n_snd[1] > 0 and n_snd[2] == 0, n_snd
    finally:
        ws.spine.exit()


INIT_SND_C = """
#include "moybyte/cart.h"
static int16_t pcm[1024];
MOY_EXPORT("_init") void init(void) { moy_snd(pcm, 1024); }
MOY_EXPORT("_update") void update(float dt) { (void)dt; }
MOY_EXPORT("_draw") void draw(void) { moy_cls(1); }
"""


def test_the_sound_a_game_queues_in_init_plays_on_both_targets(tmp_path, monkeypatch):
    """A native game's thread runs its init as soon as it is made, so its
    stream is there before it (moy_os_game)."""
    from runtime import elf_binding
    from sdk.moybyte_sdk import cli
    src = cli.new_cart("Early", tier="wasm", typ="game", into=str(tmp_path))
    for f in os.listdir(os.path.join(src, "src")):
        os.remove(os.path.join(src, "src", f))
    with open(os.path.join(src, "src", "main.c"), "w") as f:
        f.write(INIT_SND_C)
    ws = _ws(tmp_path, src, "early.moy")
    start = elf_binding.game

    def and_run(*a):
        why = start(*a)
        time.sleep(0.2)                 # its init done before the console goes on
        return why
    monkeypatch.setattr(elf_binding, "game", and_run)
    try:
        kind, _verbs, wasm = _audio_run(ws, "Early")
        assert kind == "WasmRun" and wasm[0] == 1024
        with open(os.path.join(src, "manifest.json")) as f:
            _opt(ws, json.load(f)["id"], "Early")
        kind, _verbs, native = _audio_run(ws, "Early")
        assert kind == "ElfGame" and native[0] == 1024
    finally:
        ws.spine.exit()


BACKDROP_C = """
#include "moybyte/cart.h"
static int32_t dot, n;
MOY_EXPORT("_init") void init(void) { dot = image("dot", 3); image_background(dot); }
MOY_EXPORT("_update") void update(float dt) { (void)dt; n++; }
MOY_EXPORT("_draw") void draw(void) { moy_rect(n * 9, 50, 4, 4, 8); moy_camera(3, 3, 0); moy_clip(0, 0, 2, 2); }
"""


def test_a_compiled_games_declared_picture_is_a_scripts_background(tmp_path):
    """image_background(h) is background(img): the picture on a clear screen
    under each draw(), whatever camera and clip the last one left."""
    from sdk.moybyte_sdk import cli
    src = cli.new_cart("Backdrop", tier="wasm", typ="game", into=str(tmp_path))
    for f in os.listdir(os.path.join(src, "src")):
        os.remove(os.path.join(src, "src", f))
    with open(os.path.join(src, "src", "main.c"), "w") as f:
        f.write(BACKDROP_C)
    shutil.copytree(os.path.join(DUAL, "images"), os.path.join(src, "images"), dirs_exist_ok=True)
    mp = os.path.join(src, "manifest.json")
    with open(mp) as f:
        man = json.load(f)
    man["extensions"] = sorted(set(man.get("extensions") or ()) | {"moybyte.images"})
    with open(mp, "w") as f:
        json.dump(man, f)
    ws = _ws(tmp_path, src, "backdrop.moy")
    try:
        kind, wasm = _frame(ws, "Backdrop")
        assert kind == "WasmRun"
        c = ws.run.canvas
        with open(os.path.join(DUAL, "images", "dot.moyimg")) as f:
            from runtime.moyimg import decode_moyimg
            w, h, idx = decode_moyimg(f.read())
        want = [c._wire[i] if i < 64 else c._wire[0] for i in idx]
        at = lambda x, y: int.from_bytes(wasm[(y * c.w + x) * 2:][:2], "little")  # noqa: E731
        assert [at(x, y) for y in range(h) for x in range(w)] == want
        assert sum(at(x, 52) == c._wire[8] for x in range(c.w)) <= 4, "each frame starts clear"
        _opt(ws, "local.backdrop", "Backdrop")
        kind, native = _frame(ws, "Backdrop")
        assert kind == "ElfGame"
        assert wasm == native
    finally:
        ws.spine.exit()


def test_a_new_compiled_game_draws_the_same_frame_on_both_targets(tmp_path):
    from sdk.moybyte_sdk import cli
    src = cli.new_cart("Fresh", tier="wasm", typ="game", into=str(tmp_path))
    ws = _ws(tmp_path, src, "fresh.moy")
    try:
        kind, wasm = _frame(ws, "Fresh")
        assert kind == "WasmRun"
        _opt(ws, "local.fresh", "Fresh")
        kind, native = _frame(ws, "Fresh")
        assert kind == "ElfGame"
        assert wasm == native
        assert len(set(wasm)) > 2               # it drew something
    finally:
        ws.spine.exit()


def test_the_sound_ops_are_the_audio_queue_s():
    """moy_os.h's MOY_OS_SOUND_*, moycart.c's SOUND_* and elf_run's SOUND_OPS
    are moycore_run.h's AQ_* in its order."""
    import elf_run
    with open(os.path.join(ROOT, "native", "moycore", "moycore_run.h")) as f:
        aq = re.search(r"enum \{ (AQ_SFX = 0, [^}]*)\}", f.read()).group(1)
    assert [n.split("=")[0].strip() for n in aq.split(",")] == [
        "AQ_SFX", "AQ_MUSIC", "AQ_BEEP", "AQ_MUSIC_STOP", "AQ_SOUND_STOP", "AQ_VOLUME"]
    with open(os.path.join(ROOT, "native", "moy_elf", "moy_os.h")) as f:
        os_h = dict(re.findall(r"#define MOY_OS_SOUND_(\w+) (\d+)", f.read()))
    assert [int(os_h[k]) for k in ("SFX", "MUSIC", "BEEP", "MUSIC_STOP", "STOP", "VOLUME")] \
        == list(elf_run.SOUND_OPS)
    assert int(os_h["MAX"]) == elf_run.SOUND_MAX == 32
    from runtime import elf_binding
    aq_slots = int(re.search(r"#define AQ_SLOTS (\d+)", open(os.path.join(
        ROOT, "native", "moycore", "moycore_run.h")).read()).group(1))
    assert int(os_h["ROW"]) == elf_run.SOUND_ROW == elf_binding.SOUND_ROW == aq_slots
    with open(os.path.join(ROOT, "sdk", "src", "moycart.c")) as f:
        assert ("enum { SOUND_SFX, SOUND_MUSIC, SOUND_BEEP, SOUND_MUSIC_STOP, SOUND_STOP, "
                "SOUND_VOLUME };") in f.read()


def test_sakura_c_runs_on_both_targets(tmp_path):
    ws = _ws(tmp_path, SAKURA, "moybyte.sakura_c.moy")
    try:
        assert _frame(ws, "Sakura C", 10)[0] == "WasmRun"
        _opt(ws, "moybyte.sakura_c", "Sakura C")
        assert _frame(ws, "Sakura C", 10)[0] == "ElfGame"
    finally:
        ws.spine.exit()


@pytest.fixture
def here():
    import app_perms
    was = dict(app_perms._HERE)
    yield app_perms
    app_perms._HERE.update(was)


DUAL_CART = {"id": "local.dual", "title": "Dual", "runtime": "wasm", "native": ["esp32p4",
                                                                                 "esp32s3"],
             "permissions": ["graphics"]}


@pytest.mark.parametrize("chip, wasm, native, rec, tier", [
    ("esp32p4", True, ["esp32p4"], None, "elf"),             # a P4 runs the native module
    ("esp32p4", True, ["esp32p4"], {"perms": ["full_access"], "off": ["full_access"]},
     "wasm"),                                                # ...unless its access is off
    ("esp32p4", True, ["esp32s3"], None, "wasm"),            # none for it: the wasm one
    ("esp32s3", True, ["esp32s3"], None, "wasm"),            # an S3 runs the wasm module
    ("esp32s3", True, ["esp32s3"], {"perms": ["full_access"], "off": []}, "elf"),  # chosen
    ("esp32s3", False, ["esp32s3"], None, "elf"),            # no wasm tier: the native one
    (None, True, ["esp32p4", "esp32s3"], None, "wasm"),      # the browser
])
def test_the_console_and_its_consent_pick_the_module(here, chip, wasm, native, rec, tier):
    here._HERE.update(chip=chip, wasm=wasm)
    assert here.tier_of(dict(DUAL_CART, native=native), rec) == tier


def test_a_match_plays_the_module_the_console_picks(here):
    """A native module's frame carries every player's buttons and a match
    hands it one tick a message (tests/test_elf_seats.py), so a match runs
    the module a solo run would (app_perms.run_tier)."""
    import types
    here._HERE.update(chip="esp32p4", wasm=True)
    solo, match = types.SimpleNamespace(netplay=None), types.SimpleNamespace(netplay=object())
    assert here.run_tier(solo, DUAL_CART) == here.run_tier(match, DUAL_CART) == "elf"


def test_a_native_cart_and_a_wasm_cart_route_as_before(here):
    here._HERE.update(chip="esp32s3", wasm=True)
    assert here.tier_of({"native": ["esp32s3"], "permissions": ["full_access"]}) == "elf"
    assert here.tier_of({"runtime": "wasm"}) == "wasm"
    assert here.tier_of({"runtime": "lua"}) == "lua"


def test_a_signed_cart_on_a_console_that_confines_it_is_not_called_unsigned(here, monkeypatch):
    """The P4s' install prompt named unsigned code for Moybyte's own carts."""
    monkeypatch.setattr(here, "_board", lambda: "p4")
    here._HERE.update(chip="esp32p4", wasm=True)
    assert here.FULL_ACCESS_LINES["p4"] in here.prompt(DUAL_CART)
    monkeypatch.setattr(here, "signed_native", lambda cart: True)
    lines = here.prompt(DUAL_CART)
    assert here.SIGNED_CONFINED in lines and not any("nsigned" in ln for ln in lines)
    assert here.line("full_access", DUAL_CART) == here.SIGNED_CONFINED     # Settings' row
    here._HERE.update(chip="esp32s3")
    assert here.SIGNED_CONFINED not in (here.prompt(DUAL_CART) or ())


def test_full_access_is_asked_for_only_where_the_native_module_runs(here):
    here._HERE.update(chip="esp32p4", wasm=True)
    assert here.perms_of(DUAL_CART) == ["graphics", "full_access"]
    assert here.FULL_ACCESS_LINES["p4"] in (here.line("full_access"),
                                            here.FULL_ACCESS_LINES["p4"])
    assert any("machine code" in ln or "full access" in ln.lower()
               for ln in here.prompt(DUAL_CART))
    refusal = here.check(DUAL_CART, {"perms": ["graphics"], "off": []}, ())[2]
    assert refusal is not None and "full_access" in refusal
    here._HERE.update(chip="esp32s3")
    assert here.perms_of(DUAL_CART) == ["graphics"]
    assert here.check(DUAL_CART, {"perms": ["graphics"], "off": []}, ())[2] is None
    assert here.native_choice(DUAL_CART)
    opted = {"perms": ["graphics", "full_access"], "off": []}
    assert here.perms_of(DUAL_CART, opted) == ["graphics", "full_access"]
    granted, _absent, refusal = here.check(DUAL_CART, opted, ())
    assert refusal is None and "full_access" in granted


class _Store(dict):
    def set(self, k, v):
        self[k] = json.loads(json.dumps(v))


def test_the_choice_outlives_a_reinstall_and_turns_off():
    import app_perms
    c = app_perms.Consent(_Store())
    c.record("local.dual", ["graphics"])
    assert not app_perms.native_opted(c.get("local.dual"))
    c.opt("local.dual", "full_access", True)
    assert app_perms.native_opted(c.get("local.dual"))
    c.record("local.dual", ["graphics"])
    assert app_perms.native_opted(c.get("local.dual"))
    c.opt("local.dual", "full_access", False)
    assert not app_perms.native_opted(c.get("local.dual"))
    c.made("local.made")
    c.opt("local.made", "full_access", True, ["graphics"])
    assert c.get("local.made")["perms"] == ["graphics", "full_access"]


def test_moy_app_build_writes_both_and_check_reads_a_wasm_cart(tmp_path):
    from runtime import moy_wasm  # noqa: F401
    from sdk.moybyte_sdk import cli
    cart = str(tmp_path / "dual.moy")
    shutil.copytree(DUAL, cart)
    try:
        built = dict(cli.build_cart(cart, ["host"], signed=False)[0])
    except cli.Refused as exc:
        pytest.skip(str(exc))
    assert set(built) >= {"main", "host"}
    with open(os.path.join(cart, "manifest.json")) as f:
        man = json.load(f)
    assert man["moybyte"]["native"] == ["host"] and man["runtime"] == "wasm"
    assert cli.tier_of(man, cart) == "wasm"
    errors, warnings = [], []
    cli.check_manifest(man, cart, errors, warnings)
    assert errors == [], errors


def test_every_verb_of_the_header_has_a_native_body():
    with open(os.path.join(ROOT, "sdk", "include", "moy_cart.h")) as f:
        verbs = re.findall(r"MOY_IMPORT\(\w+\) [\w ]*?\b(moy_\w+)\(", f.read())
    with open(os.path.join(ROOT, "sdk", "include", "moybyte", "cart.h")) as f:
        head = f.read()
    with open(os.path.join(ROOT, "sdk", "src", "moycart.c")) as f:
        body = f.read()
    assert len(verbs) > 50
    for v in verbs:
        assert "#define %s moy_cart_%s\n" % (v, v[4:]) in head, v
        assert re.search(r"^[\w ]+\*?\b%s\(" % v, body, re.M), v


@pytest.mark.parametrize("native, sub", [(["host"], "slow.off"), (["esp32p4"], "slow.missing")])
def test_running_slowly_names_the_switch_that_is_off(tmp_path, native, sub):
    """A cart on the interpreter says what the person can do: its native
    module is here and Settings' switch for it is off, or there is none."""
    with open(os.path.join(ROOT, "native", "moy_spine", "strings", "en.json"), encoding="utf-8") as f:
        said = json.load(f)["strings"]
    ws = _ws(tmp_path)
    try:
        next(c for c in ws.carts.all if c["title"] == "Dual C")["native"] = native
        make = ws.runtimes["wasm"]

        def slow(ns, src):
            run = make(ns, src)
            run.interp, run.interp_cause = True, "missing"
            return run

        ws.runtimes["wasm"] = slow
        assert _frame(ws, "Dual C")[0] == "WasmRun"
        assert ws.notice_up[:2] == ("Running slowly", said[sub])
    finally:
        ws.spine.exit()


def test_settings_switch_runs_the_native_module_and_remembers(tmp_path):
    """On a console that does not confine a native module (the host's chip, as
    an S3's), App permissions carries the cart's switch, off; turning it on
    runs the native module from the next launch, and the record keeps it."""
    import app_perms
    ws = _ws(tmp_path)
    try:
        aid = app_perms.app_id(next(c for c in ws.carts.all if c["title"] == "Dual C"))
        ws.open_settings()
        sl = ws.settings_layer
        sl.open_page("permissions")
        ws.frame(_DT)
        import perms_ui
        rows = {}
        for r in perms_ui.s.grants:           # the page's model: a row per switch
            rows[r.app] = rows.get(r.app, ()) + ((r.perm, r.line, r.note),)
        assert rows["Dual C"] == (("native", "Native code in Dual C", app_perms.NATIVE_NOTE),)
        sid = aid + " native" + "/on"           # the switch on that row
        x, y, w, h = sl._sub.box(sid)
        for down in (True, False):
            sl.handle_pointer(x + w // 2, y + h // 2, down)
            ws.mark_dirty()
            ws.frame(_DT)
        assert app_perms.native_opted(ws.consent.get(aid))
        sl.back()
        assert _frame(ws, "Dual C")[0] == "ElfGame"
    finally:
        ws.spine.exit()


def test_sakura_c_is_a_wallpaper_on_both_targets(tmp_path, monkeypatch):
    import elf_run
    shown = []
    draw = elf_run.ElfGame._draw
    monkeypatch.setattr(elf_run.ElfGame, "_draw", lambda g: (shown.append(g._shown), draw(g)))
    ws = _ws(tmp_path, SAKURA, "moybyte.sakura_c.moy")
    try:
        drv = make_drv(ws)
        for opted, kind in ((False, "WasmRun"), (True, "ElfGame")):
            _opt(ws, "moybyte.sakura_c", "Sakura C", opted)
            ws.look.select_wallpaper("moybyte.sakura_c", persist=False)
            seen = set()
            for _ in range(6):
                drv.frame(_DT)
                seen.add(bytes(ws.wallpaper._wp_run.run.canvas._buf))
            assert type(ws.wallpaper._wp_run.h).__name__ == kind
            assert len(seen) > 1                    # the petals fall
            assert all(len(set(px)) > 16 for px in seen)    # over the tree's picture
            assert (True in shown) == opted     # the native frame reaches the canvas
            ws.look.select_wallpaper(None, persist=False)
            assert ws.wallpaper._wp_run is None
            assert ws.run.player.cart_error is None if ws.run.player else True
    finally:
        ws.spine.exit()


def test_a_native_wallpaper_is_scaled_from_its_own_memory(tmp_path, monkeypatch):
    """On a desk whose system canvas is not the game canvas (the P4s), a
    native wallpaper's frame is never copied into the game canvas: the cover
    scale reads it from the run's screen slot, through the game canvas's
    palette, and lays the pixels the copy and the canvas's cover made
    (tests/test_screen_slot.py holds the slot keeping it between ticks)."""
    import device_canvas
    from runtime import host_canvas
    copies = []
    blit = device_canvas.DeviceCanvas.blit_indices
    monkeypatch.setattr(device_canvas.DeviceCanvas, "blit_indices",
                        lambda cv, *a: (copies.append(cv), blit(cv, *a))[1])
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    _built(SAKURA, os.path.join(root, "moybyte.sakura_c.moy"))
    ws = no_unlock_banner(host_app.build_workstation(root, sys_size=(1024, 600)))
    try:
        drv = make_drv(ws)
        _opt(ws, "moybyte.sakura_c", "Sakura C")
        ws.look.select_wallpaper("moybyte.sakura_c", persist=False)
        hosted = ws.wallpaper._wp_run
        gc = hosted.run.canvas
        assert type(hosted.h).__name__ == "ElfGame" and gc is not ws.sys_canvas
        frames = set()
        for _ in range(6):
            drv.frame(_DT)
            frames.add(bytes(hosted.kept()[0]))
        assert hosted.h.from_slot and hosted.h.presented >= 2 and len(frames) > 1
        assert gc not in copies                 # no frame went into the game canvas

        frame = hosted.kept()
        new = host_canvas.make_system_canvas(1024, 600)
        new.blit_cover(gc, frame)
        old_gc = host_canvas.make_canvas(320, 240)
        old_gc._wire = gc._wire
        old_gc.blit_indices(frame[0], 320, 240, 0, 0)
        old = host_canvas.make_system_canvas(1024, 600)
        old.blit_cover(old_gc)
        assert bytes(new._buf) == bytes(old._buf)
        assert len(set(memoryview(new._buf).cast("H"))) > 16
    finally:
        ws.look.select_wallpaper(None, persist=False)   # its game's thread ends here
        ws.spine.exit()


def test_a_cart_with_no_room_names_the_switch_before_the_memory(tmp_path, monkeypatch):
    """A cart too big for the interpreter's memory whose native module is
    here and switched off (Retro on an S3): the switch comes first, and the
    stop card's button opens the page it is on."""
    from runtime import moy_wasm
    ws = _ws(tmp_path)
    try:
        cart = next(c for c in ws.carts.all if c["title"] == "Dual C")
        cart["native"] = ["host"]
        monkeypatch.setattr(moy_wasm, "MEMORY_LIMIT", 1024)
        ws.open(cart)
        said = ws.run.player.notice
        assert said.startswith("Turn on its native code in Settings, then try again. Dual C needs "), said
        assert ws.pause.stopped and ws.pause.rows[:2] == ("Open Settings", "Home")
        ws.pause.choose(0)
        assert ws.settings_layer.page == "permissions"
        cart["native"] = ["esp32p4"]
        ws.open(cart)
        assert ws.run.player.notice.startswith("Dual C needs "), ws.run.player.notice
        assert "Open Settings" not in ws.pause.rows
    finally:
        ws.spine.exit()


FRAMES_C = """
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include "moybyte/cart.h"

void moy_cart_frames_(void);
static int g_updates, g_over;

static void ended(void) {
    fprintf(stderr, "ended: %d %d\\n", g_updates > 0, g_over);
}

#if HOW == 1
static void *frames(void *arg) {
    moy_cart_frames_();
    return arg;
}
#endif

void init(void) {
    atexit(ended);
#if HOW == 1                            // on a thread, main waiting for their end
    pthread_t t;
    if (pthread_create(&t, NULL, frames, NULL) == 0) {
        pthread_join(t, NULL);
    }
    g_over = 1;
#elif HOW == 2                          // here, and once more
    moy_cart_frames_();
    moy_cart_frames_();
    g_over = 1;
#endif
}

void update(float dt) {
    (void)dt;
    g_updates++;
}

void draw(void) {
    moy_cls(3);
    moy_circ(20 + 10 * g_updates, 60, 12, 9);
    moy_print("frames", 6, 8, 8, 7);
}
"""


def test_a_native_carts_frames_run_once_wherever_they_are_called(tmp_path):
    """sdk/src/moycart.c's moy_cart_frames_: main's own (0), a thread's that
    init() starts and waits for (1), or init()'s with a second call after
    them, which does nothing (2). Each draws the same frame and, quit, ends by
    its own exit path."""
    import moy_log
    shown = []
    for how in range(3):
        root = str(tmp_path / str(how) / "carts")
        host_app.moy_carts.ensure_dirs(root)
        cart = os.path.join(root, "frames.moy")
        os.makedirs(os.path.join(cart, "src"))
        with open(os.path.join(cart, "src", "main.c"), "w") as f:
            f.write("#define HOW %d\n" % how + FRAMES_C)
        with open(os.path.join(cart, "main.wasm"), "wb") as f:
            f.write(b"\0asm\1\0\0\0")          # the main the store asks for; the native one runs
        with open(os.path.join(cart, "manifest.json"), "w") as f:
            json.dump({"format": "moy-6", "title": "Frames", "id": "local.frames", "runtime": "wasm",
                       "main": "main.wasm", "canvas": "320x240",
                       "moybyte": {"type": "game", "native": ["host"], "permissions": []}}, f)
        elf_cart.build(cart, cart, ["host"], signed=False)
        ws = no_unlock_banner(host_app.build_workstation(root))
        _opt(ws, "local.frames", "Frames")
        since = moy_log.next()
        try:
            kind, px = _frame(ws, "Frames")
            said = [rec[4] for rec in moy_log.read(since, 40) if "ended:" in rec[4]]
        finally:
            ws.spine.exit()
        assert kind == "ElfGame"
        assert said == ["ended: 1 %d" % (how > 0)]
        shown.append(px)
    assert len(set(shown[0])) > 3
    assert shown[0] == shown[1] == shown[2]
