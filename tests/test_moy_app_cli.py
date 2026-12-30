"""`moy app` (sdk/moybyte_sdk, moy-spec's `moy` runs it as the plugin `moy-app`):
each verb on the host.

  * new: every tier's cart, and an app with its own service in every
    service tier, checks with no error and no permission warning;
  * check: the manifest as the readers take it (a Moybyte field at the top
    level, an unknown permission, `required` outside `permissions`, a native
    cart without `full_access`), and the permissions a program uses against
    the declared ones -- a Python or Lua name, a wasm module's moybyte.app
    import, a native module's .moy.rows -- each undeclared one warned, each
    declared one nothing uses warned, a row the SDK's C library links only
    noted;
  * build: a compiled template built into its own folder on the host chip
    checks with nothing left to build; a new compiled game builds from its
    one source to main.wasm and a native module per chip named; a script
    cart has nothing to build, and a native one needs a chip;
  * stubs: what it writes is tools/gen_os_table.py's output byte for byte;
  * push: into a simulator store, the stubs left behind, a cart that does
    not check refused;
  * the package: pyproject's entry point is the CLI's main.
"""

import glob
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "sdk"))

from moybyte_sdk import cli, os_table  # noqa: E402
from tools import gen_os_table, wat  # noqa: E402

PERM_WORDS = ("needs", "declared and nothing")


def _new(tmp_path, name, **kw):
    return cli.new_cart(name, into=str(tmp_path), **kw)


def _manifest(cart, edit):
    path = os.path.join(cart, "manifest.json")
    with open(path) as f:
        man = json.load(f)
    edit(man)
    with open(path, "w") as f:
        json.dump(man, f)


def _perm_warnings(warnings):
    return [w for w in warnings if any(k in w for k in PERM_WORDS)]


@pytest.mark.parametrize("tier,service", [
    ("python", None), ("lua", None), ("wasm", None), ("wasi", None), ("c", None),
    ("python", "lua"), ("lua", "python"), ("python", "wasi"), ("lua", "c"), ("wasm", "wasi"),
])
def test_a_new_cart_checks_clean(tmp_path, tier, service):
    cart = _new(tmp_path, "My Cart", tier=tier, service=service)
    errors, warnings, _notes = cli.check_cart(cart)
    assert errors == []
    assert _perm_warnings(warnings) == []
    built = [w for w in warnings if "not built" in w]
    assert warnings == built                    # only a compiled program's build is left
    if tier in ("python", "lua") and service in (None, "python", "lua"):
        assert warnings == []
    man = cli.read_manifest(cart)
    assert man["id"] == "local.my_cart"
    if service is not None:
        assert man["moybyte"]["entries"] == {"service": cli.SERVICE_FILE[service]}
        assert man["moybyte"]["type"] == "app"


def test_new_refuses_what_no_cart_is(tmp_path):
    with pytest.raises(cli.Refused):
        _new(tmp_path, "x", tier="wasi", typ="app")
    with pytest.raises(cli.Refused):
        _new(tmp_path, "x", tier="python", typ="game", service="lua")
    _new(tmp_path, "x")
    with pytest.raises(cli.Refused):
        _new(tmp_path, "x")                     # it exists


def test_an_undeclared_script_use_is_warned(tmp_path):
    py = _new(tmp_path, "py")
    with open(os.path.join(py, "main.py"), "a") as f:
        f.write('\n\ndef _update():\n    moybyte.notify("hi")  # clipboard.text() in a comment\n'
                '    s = "files.load in a string"\n')
    _errors, warnings, _n = cli.check_cart(py)
    assert _perm_warnings(warnings) == [
        'main uses moybyte.notify, which needs "notifications": not in "permissions" '
        '(read from its source: build it for the exact list)']
    lua = _new(tmp_path, "lua", tier="lua")
    with open(os.path.join(lua, "main.lua"), "a") as f:
        f.write('\nfunction _update()\n  clipboard.put_text("x") -- moybyte.notify()\nend\n')
    _errors, warnings, _n = cli.check_cart(lua)
    assert [w.split(",")[0] for w in _perm_warnings(warnings)] == [
        "main uses clipboard.put_text"]


@pytest.mark.parametrize("before", [
    'local none = "--"', "local none = '--'", 'local s = "a \\"--\\" b"', "local s = 'it\\'s -- so'",
    'local s = "ends in \\\\"', "local s = [[ -- one ]]", "local s = [==[ ]] -- \" ]==]",
    "-- it isn't closed", '-- a lone " in a comment', "--[[ it isn't\n closed ]]", '--[==[ ]] " ]==]',
    'local s = "--[[" .. "]]"',
])
def test_a_lua_comment_and_string_hold_what_stands_in_them(tmp_path, before):
    """Whichever begins first: the call beside it on its line and the one below are both read,
    and what a string or a comment spells is no call."""
    text = before + '\nclipboard.put_text("x") say("themes()") -- files.list()\nprefs.set("a", 1)\n'
    if not before.startswith("--"):
        text = before + ' ' + text.split("\n", 1)[1]
    assert {"clipboard.put_text", "say", "prefs.set"} <= cli.lua_names(text), text
    assert not cli.lua_names(text) & {"themes", "files.list", "one", "ends", "so", "closed", "lone"}
    cart = _new(tmp_path, "lua", tier="lua")
    man = cli.read_manifest(cart)
    man["moybyte"]["permissions"] = ["prefs"]
    with open(os.path.join(cart, "manifest.json"), "w") as f:
        json.dump(man, f)
    with open(os.path.join(cart, "main.lua"), "a") as f:
        f.write("\n" + text)
    _errors, warnings, _n = cli.check_cart(cart)
    assert [w.split(",")[0] for w in _perm_warnings(warnings)] == ["main uses clipboard.put_text"], warnings


def test_a_lua_comment_or_string_binds_no_name():
    """`prefs = 1` in a comment is no name of the script's own."""
    text = '-- prefs = 1\nlocal s = "files = 2"\nlocal net = 3\n'
    assert cli._bound(text, "lua") == {"s", "net"}


def test_a_declared_permission_nothing_uses_is_warned(tmp_path):
    cart = _new(tmp_path, "py")
    _manifest(cart, lambda m: m["moybyte"]["permissions"].extend(["clipboard", "autostart"]))
    _errors, warnings, _n = cli.check_cart(cart)
    # autostart grants what no call shows: never called unused
    assert _perm_warnings(warnings) == [
        '"clipboard" is declared and nothing the cart calls needs it']


def test_front_is_needed_only_from_the_background(tmp_path):
    cart = _new(tmp_path, "py")
    with open(os.path.join(cart, "main.py"), "a") as f:
        f.write('\nmoybyte.open_with("x", 0)\n')
    assert _perm_warnings(cli.check_cart(cart)[1]) == []
    _manifest(cart, lambda m: m["moybyte"].update(type="service"))
    assert [w.split(",")[0] for w in _perm_warnings(cli.check_cart(cart)[1])] == [
        "main uses moybyte.open_with"]


def test_a_wasm_module_s_imports_are_its_uses(tmp_path):
    cart = _new(tmp_path, "w", tier="wasm")
    _manifest(cart, lambda m: m["moybyte"]["permissions"].append("prefs"))
    os.remove(os.path.join(cart, "src", "main.c"))
    module = wat.assemble(
        '(module (import "moybyte.app" "moybyte_notify" '
        '(func (param i32 i32 i32 i32) (result i32)))'
        ' (import "moybyte.app" "prefs_get" (func (param i32 i32 i32 i32) (result i32)))'
        ' (import "moy" "cls" (func (param i32)))'
        ' (memory (export "memory") 1) (func (export "_draw")))')
    with open(os.path.join(cart, "main.wasm"), "wb") as f:
        f.write(module)
    assert cli.wasm_imports(module) == [("moybyte.app", "moybyte_notify"),
                                        ("moybyte.app", "prefs_get"), ("moy", "cls")]
    errors, warnings, notes = cli.check_cart(cart)
    assert errors == []
    assert _perm_warnings(warnings) == [
        'main uses moybyte.app.moybyte_notify, which needs "notifications": '
        'not in "permissions"']
    assert "main uses prefs: moybyte.app.prefs_get" in notes
    _manifest(cart, lambda m: m.pop("extensions"))
    assert any("does not declare the extension" in e for e in cli.check_cart(cart)[0])


def _module(tmp_path, ordinals):
    """A relocatable ELF whose .moy.rows names `ordinals`, as the SDK's stubs
    record them."""
    c = tmp_path / "rows.c"
    c.write_text("".join('__asm__(".pushsection .moy.rows,\\"\\",@progbits\\n.4byte %d\\n'
                         '.popsection");\n' % o for o in ordinals) + "int x;\n")
    out = tmp_path / "rows.o"
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    subprocess.run([cc, "-c", str(c), "-o", str(out)], check=True)
    return out.read_bytes()


def test_a_native_module_s_rows_are_its_uses(tmp_path):
    ordinal = {name: o for o, (name, _p) in os_table.ELF.items()}
    data = _module(tmp_path, [ordinal["moy_notify"], ordinal["open"], ordinal["moy_prefs_get"]])
    assert cli.elf_rows(data) == sorted([ordinal["moy_notify"], ordinal["open"],
                                         ordinal["moy_prefs_get"]])
    cart = _new(tmp_path, "n", tier="c")
    shutil.rmtree(os.path.join(cart, "src"))
    with open(os.path.join(cart, "main.host.elf"), "wb") as f:
        f.write(data)
    _manifest(cart, lambda m: m["moybyte"].update(native=["host"],
                                                   permissions=["full_access", "prefs"]))
    errors, warnings, notes = cli.check_cart(cart)
    assert errors == []
    assert _perm_warnings(warnings) == [
        'main uses moy_notify, which needs "notifications": not in "permissions"']
    # open is the C library's (stdio links it): noted, never warned
    assert 'main links open through the C library: "files" where it reaches them' in notes
    with open(os.path.join(cart, "main.host.elf"), "wb") as f:
        f.write(_module(tmp_path, [os_table.GONE[0], 4000]))
    errors = cli.check_cart(cart)[0]
    assert any("gone" in e for e in errors)
    assert any("needs a newer console" in e for e in errors)


@pytest.mark.parametrize("edit,want", [
    (lambda m: m.update(permissions=["prefs"]), '"permissions" is at the top level'),
    (lambda m: m["moybyte"].update(permision=["prefs"]), '"moybyte.permision" is no Moybyte'),
    (lambda m: m["moybyte"]["permissions"].append("prefz"), '"prefz" is no permission'),
    (lambda m: m["moybyte"].update(required=["files"]), '"required" names "files"'),
    (lambda m: m["moybyte"].update(type="widget"), '"type" "widget" is none of'),
    (lambda m: m["moybyte"].update(entries={"service": "../x.py"}), '"entries" does not read'),
    (lambda m: m["moybyte"].update(native=["host"]), "main.host.elf is missing"),
    (lambda m: m["moybyte"].update(modules={"nes": {"buttons": "select"}}), '"modules.nes.buttons" is not a list'),
    (lambda m: m["moybyte"].update(modules={"nes": {"buttons": ["selct"]}}), '"modules.nes.buttons" is not a list'),
    (lambda m: m["moybyte"].update(modules={"nes": {"faces": "AB"}}), '"modules.nes.faces" is not the four'),
])
def test_a_manifest_the_readers_would_misread_is_an_error(tmp_path, edit, want):
    cart = _new(tmp_path, "m")
    _manifest(cart, edit)
    errors = cli.check_cart(cart)[0]
    assert any(want in e for e in errors), errors


def test_a_native_cart_must_ask_for_full_access(tmp_path):
    cart = _new(tmp_path, "c", tier="c")
    _manifest(cart, lambda m: m["moybyte"].update(permissions=[]))
    assert any('"full_access"' in e for e in cli.check_cart(cart)[0])


def test_the_command_line_exits_by_its_verdict(tmp_path):
    cart = _new(tmp_path, "m")
    run = [sys.executable, "-m", "moybyte_sdk"]
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "sdk") + os.pathsep + ROOT)
    assert subprocess.run(run + ["check", cart], env=env, capture_output=True).returncode == 0
    _manifest(cart, lambda m: m["moybyte"]["permissions"].append("prefz"))
    p = subprocess.run(run + ["check", cart], env=env, capture_output=True, text=True)
    assert p.returncode == 1 and '"prefz" is no permission' in p.stdout


def _wasi_sdk_or_skip():
    from tools import jet_cart
    try:
        jet_cart.wasi_sdk(fetch=True)
    except Exception as exc:  # noqa: BLE001
        pytest.skip("no wasi-sdk: %s" % exc)


@pytest.mark.parametrize("tier,service", [("c", None), ("lua", "c"), ("wasi", None),
                                          ("wasm", "c"), ("python", "wasi")])
def test_build_leaves_a_template_nothing_to_build(tmp_path, tier, service):
    if "wasi" in (tier, service) or tier == "wasm":
        _wasi_sdk_or_skip()
    cart = _new(tmp_path, "b", tier=tier, service=service)
    built, skipped = cli.build_cart(cart, ["host"])
    built = dict(built)
    assert skipped == []
    for path in built.values():
        assert os.path.dirname(path) == cart and os.path.getsize(path) > 0
    if tier == "c":
        assert built["host"] == os.path.join(cart, "main.host.elf")
        assert cli.read_manifest(cart)["moybyte"]["native"] == ["host"]
    if service == "c":
        assert built["service.host"] == os.path.join(cart, "service.host.elf")
    if tier in ("wasm", "wasi"):
        assert built["main"] == os.path.join(cart, "main.wasm")
        assert not os.path.exists(os.path.join(cart, "main.host.elf"))
    errors, warnings, _notes = cli.check_cart(cart)
    assert errors == [] and warnings == []


def test_a_new_compiled_game_builds_wasm_and_a_module_per_chip(tmp_path, capsys):
    _wasi_sdk_or_skip()
    from tools import elf_cart
    chips = ["host"] + [c for c in ("esp32s3", "esp32p4") if elf_cart.available(c)]
    assert cli.main(["new", "My Game", "--tier", "wasm", "--type", "game",
                     "--dir", str(tmp_path)]) == 0
    cart = str(tmp_path / "my_game.moy")
    hint = capsys.readouterr().out
    assert "build %s\n" % cart in hint and "--chip" not in hint
    man = cli.read_manifest(cart)
    assert man["runtime"] == "wasm" and man["moybyte"]["native"] == []
    assert cli.tier_of(man, cart) == "wasm"
    args = ["build", cart, "--unsigned"]
    for c in chips:
        args += ["--chip", c]
    assert cli.main(args) == 0
    assert os.path.getsize(os.path.join(cart, "main.wasm")) > 0
    for c in chips:
        assert os.path.getsize(os.path.join(cart, "main.%s.elf" % c)) > 0
    assert cli.read_manifest(cart)["moybyte"]["native"] == [
        c for c in elf_cart.CHIPS if c in chips]
    errors, warnings, _notes = cli.check_cart(cart)
    assert errors == [] and warnings == []


def test_build_has_nothing_for_a_script(tmp_path, capsys):
    cart = _new(tmp_path, "s", tier="lua")
    assert cli.build_cart(cart) == ([], [])
    assert cli.main(["build", cart]) == 0
    assert "runs from its source: nothing to build" in capsys.readouterr().out


def _fake_modules(monkeypatch):
    """Every chip's toolchain present and each module a stub: the chips a
    build asked tools/elf_cart.py for, in order."""
    from tools import elf_cart
    made = []

    def build_module(sources, chip, out, signed=True, sign_with=None, ui=False, cart=False):
        made.append((chip, signed))
        with open(out, "wb") as f:
            f.write(b"\x7fELF" + chip.encode())
        return out
    monkeypatch.setattr(elf_cart, "toolchain", lambda chip: ("cc", "ar", "strip"))
    monkeypatch.setattr(elf_cart, "build_module", build_module)
    return made


def test_build_with_no_chip_builds_every_chip_s_module(tmp_path, monkeypatch, capsys):
    from tools import elf_cart
    made = _fake_modules(monkeypatch)
    native = _new(tmp_path, "n", tier="c")
    assert cli.main(["build", native, "--unsigned"]) == 0
    assert made == [(c, False) for c in elf_cart.CHIPS]
    assert cli.read_manifest(native)["moybyte"]["native"] == list(elf_cart.CHIPS)
    out = capsys.readouterr().out.splitlines()
    for c in elf_cart.CHIPS:
        path = os.path.join(native, "main.%s.elf" % c)
        assert "%-16s %s (%d bytes)" % (c, path, os.path.getsize(path)) in out


def test_build_with_a_chip_builds_that_one(tmp_path, monkeypatch):
    from tools import wasm_module
    made = _fake_modules(monkeypatch)
    monkeypatch.setattr(wasm_module, "signing_key", lambda source=None: b"a key")
    native = _new(tmp_path, "n", tier="c")
    built, skipped = cli.build_cart(native, ["esp32p4"])
    assert made == [("esp32p4", True)] and skipped == []
    assert built == [("esp32p4", os.path.join(native, "main.esp32p4.elf"))]
    assert cli.read_manifest(native)["moybyte"]["native"] == ["esp32p4"]


def test_a_chip_whose_toolchain_is_missing_is_skipped_with_its_line(tmp_path, monkeypatch,
                                                                     capsys):
    from tools import elf_cart
    made = _fake_modules(monkeypatch)
    missing = {c: elf_cart.CHIPS[c]["tools"] for c in elf_cart.CHIPS if c != "host"}

    def toolchain(chip):
        if chip in missing:
            raise elf_cart.ToolError("no %s toolchain under ~/.espressif: the ESP-IDF's "
                                     "`install.sh %s` installs it" % (missing[chip], chip))
        return ("cc", "ar", "strip")
    monkeypatch.setattr(elf_cart, "toolchain", toolchain)
    native = _new(tmp_path, "n", tier="c")
    assert cli.main(["build", native, "--unsigned"]) == 0
    assert made == [("host", False)]
    out = capsys.readouterr().out
    for chip, tools in missing.items():
        line = ("skipped %s native module: no %s toolchain under ~/.espressif: the ESP-IDF's "
                "`install.sh %s` installs it" % (chip, tools, chip))
        assert out.count(line + "\n") == 1, out
    # the only chip asked for, skipped, is a build that made nothing
    other = _new(tmp_path, "o", tier="c")
    assert cli.main(["build", other, "--chip", "esp32s3"]) == 1
    assert "install.sh esp32s3" in capsys.readouterr().err
    assert not glob.glob(os.path.join(other, "*.elf"))


def test_with_no_signing_key_a_default_build_skips_the_board_modules(tmp_path, monkeypatch,
                                                                    capsys):
    from tools import elf_cart, wasm_module
    made = _fake_modules(monkeypatch)
    aot = []

    def build(blob, chip, out, signed=True):
        aot.append((chip, signed))
        with open(out, "wb") as f:
            f.write(b"aot " + chip.encode())
    monkeypatch.setattr(wasm_module, "build", build)
    monkeypatch.setattr(wasm_module, "compiler", lambda target, fetch=True: "wamrc")
    monkeypatch.setattr(wasm_module, "signing_key", lambda source=None: None)
    boards = [c for c in elf_cart.CHIPS if c != "host"]
    native = _new(tmp_path, "n", tier="c")
    assert cli.main(["build", native]) == 0
    assert made == [("host", True)]                  # the host's module is never signed
    out = capsys.readouterr().out
    for c in boards:
        assert "skipped %s native module: %s\n" % (c, cli.NO_KEY) in out
    cart = str(tmp_path / "hello.moy")
    shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "wasm", "hello.moy"), cart)
    assert cli.main(["build", cart]) == 0
    assert aot == [] and os.path.getsize(os.path.join(cart, "main.wasm")) > 0
    out = capsys.readouterr().out
    for c in wasm_module.targets():
        assert "skipped %s AOT module: %s\n" % (c, cli.NO_KEY) in out
    # a board chip named, and no key: nothing of it is built
    assert cli.main(["build", native, "--chip", boards[0]]) == 1
    assert "no signing key" in capsys.readouterr().err
    assert cli.main(["build", cart, "--chip", boards[0]]) == 1
    # --unsigned builds it
    assert cli.main(["build", cart, "--chip", boards[0], "--unsigned"]) == 0
    assert aot == [(boards[0], False)]


def test_a_wasm_cart_builds_an_aot_module_per_board_chip_less_a_missing_compiler(
        tmp_path, monkeypatch, capsys):
    from tools import wasm_cart, wasm_module
    cart = str(tmp_path / "hello.moy")
    shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "wasm", "hello.moy"), cart)
    made = []

    def build(blob, chip, out, signed=True):
        made.append((chip, signed))
        with open(out, "wb") as f:
            f.write(b"aot " + chip.encode())

    def compiler(target, fetch=True):
        if target == "riscv32":
            raise wasm_module.ToolError("no wamrc-riscv32 here")
        return "wamrc"
    monkeypatch.setattr(wasm_module, "build", build)
    monkeypatch.setattr(wasm_module, "compiler", compiler)
    assert list(wasm_module.targets()) == ["esp32s3", "esp32p4"]
    assert cli.main(["build", cart, "--unsigned"]) == 0
    assert made == [("esp32s3", False)]
    out = capsys.readouterr().out
    assert os.path.getsize(os.path.join(cart, "main.wasm")) > 0
    assert os.path.isfile(os.path.join(cart, wasm_cart.aot_name("main.wasm", "esp32s3")))
    assert ("skipped esp32p4 AOT module: no wamrc-riscv32 here "
            "(`python3 tools/wasm_module.py compilers` fetches it)\n") in out
    assert cli.main(["build", cart, "--chip", "esp32p4"]) == 1
    assert "nothing built" in capsys.readouterr().err


@pytest.mark.parametrize("tier,service", [("python", None), ("lua", None), ("wasm", None),
                                          ("wasi", None), ("c", None), ("lua", "c")])
def test_the_stubs_are_the_generator_s(tmp_path, tier, service):
    cart = _new(tmp_path, "s", tier=tier, service=service)
    wrote = cli.write_stubs(cart)
    made = dict(gen_os_table.outputs())
    want = [rel for t in cli.stub_tiers(cli.read_manifest(cart), cart)
            for rel, _src in cli.STUB_FILES[t]]
    assert sorted(set(wrote) - {"compile_flags.txt"}) == sorted(set(want))
    for t in cli.stub_tiers(cli.read_manifest(cart), cart):
        for rel, src in cli.STUB_FILES[t]:
            if src in made:
                want_text = made[src]
            else:                                    # a header the SDK keeps as it is
                with open(src) as f:
                    want_text = f.read()
            with open(os.path.join(cart, rel)) as f:
                assert f.read() == want_text, rel
    assert ("compile_flags.txt" in wrote) == (tier in ("wasm", "wasi", "c") or service == "c")


def test_push_copies_the_cart_without_its_stubs_into_a_store(tmp_path):
    cart = _new(tmp_path, "p", tier="lua", service="c")
    store = tmp_path / "store"
    ns = type("A", (), {"cart": cart, "board": None, "store": str(store)})
    assert cli.cmd_push(ns) == 0
    dst = store / "p.moy"
    got = sorted(str(p.relative_to(dst)) for p in dst.rglob("*") if p.is_file())
    assert got == ["main.lua", "manifest.json", "src/service/main.c"]
    with open(os.path.join(cart, "main.lua")) as f:
        assert (dst / "main.lua").read_text() == f.read()
    # a cart that does not check is not pushed
    _manifest(cart, lambda m: m["moybyte"]["permissions"].append("prefz"))
    shutil.rmtree(dst)
    assert cli.cmd_push(ns) == 1
    assert not dst.exists()


def test_the_simulator_s_store_is_the_simulator_s():
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import simulate_desktop
    assert cli.SIM_STORE == simulate_desktop.DEFAULT_SAVE_DIR


def test_the_package_puts_moy_app_on_path():
    with open(os.path.join(ROOT, "pyproject.toml")) as f:
        text = f.read()
    scripts = text.split("[project.scripts]", 1)[1].split("\n[", 1)[0]
    assert 'moy-app = "moybyte_sdk.cli:main"' in scripts
    found = text.split("[tool.setuptools.packages.find]", 1)[1].split("\n[", 1)[0]
    assert '"sdk"' in found and '"moybyte_sdk*"' in found
    assert callable(cli.main)


@pytest.mark.parametrize("tier,name,line", [
    ("python", "main.py", "\n\ndef _update():\n    moybyte.mic.read(bytearray(64))\n"),
    ("lua", "main.lua", "\nfunction _update()\n  moybyte.mic.read(64)\nend\n"),
    ("wasm", None, "\nvoid hear(void) { char b[64]; moy_mic_read(b, 64); }\n"),
    ("wasi", None, "\nvoid hear(void) { char b[64]; moy_mic_read(b, 64); }\n"),
    ("c", None, "\nvoid hear(void) { char b[64]; moy_mic_read(b, 64); }\n")])
def test_a_device_by_name_needs_its_permission_in_every_language(tmp_path, tier, name, line):
    cart = _new(tmp_path, "ears", tier=tier)
    src = os.path.join(cart, name) if name else next(
        os.path.join(cart, "src", f) for f in os.listdir(os.path.join(cart, "src")) if f.endswith(".c"))
    with open(src, "a") as f:
        f.write(line)
    warned = [w for w in _perm_warnings(cli.check_cart(cart)[1]) if "mic" in w]
    assert len(warned) == 1 and 'needs "mic"' in warned[0], warned
    _manifest(cart, lambda m: m["moybyte"]["permissions"].append("mic"))
    assert not [w for w in _perm_warnings(cli.check_cart(cart)[1]) if "mic" in w]


def test_network_on_a_lua_cart_is_an_error_that_names_http(tmp_path):
    """The console refuses a Lua cart that asks for `network` (app_perms:
    no Lua name serves it), so `check` says so first, with the door it has."""
    cart = _new(tmp_path, "lua", tier="lua")
    _manifest(cart, lambda m: m["moybyte"]["permissions"].append("network"))
    errors, _w, _n = cli.check_cart(cart)
    assert ('"network" is never granted on the lua tier: a cart there reaches the '
            'internet through "http"') in errors
    _manifest(cart, lambda m: m["moybyte"].update(permissions=["http"]))
    assert not [e for e in cli.check_cart(cart)[0] if "never granted" in e]


@pytest.mark.parametrize("tier", ["python", "lua"])
def test_a_name_that_went_is_an_error_that_says_what_to_use(tmp_path, tier):
    cart = _new(tmp_path, "old_" + tier, tier=tier, typ="game")
    main = os.path.join(cart, "main.py" if tier == "python" else "main.lua")
    with open(main, "a") as f:
        f.write("\nwifi.status()\non_net(cls)\nmoybyte.menuitem(1, 'x')\n")
    _manifest(cart, lambda m: m.update(extensions=["moybyte.net"]))
    errors, _w, _n = cli.check_cart(cart)
    gone = [e for e in errors if "is gone: " in e]
    assert sorted(e.split(" is gone")[0].split()[-1] for e in gone) == [
        "moybyte.menuitem", "net", "on_net", "wifi"], errors
    # a name the script binds itself is its own
    with open(main, "w") as f:
        f.write("def f(net):\n    return list(net)\nwifi = f([1])\nprint(wifi)\n" if tier == "python" else
                "local function list() return {1} end\nlocal wifi = 2\n"
                "function f(net) return net[1] + wifi end\nf(list())\n")
    _manifest(cart, lambda m: m.update(extensions=[]))
    assert not [e for e in cli.check_cart(cart)[0] if "is gone" in e]


def _front(warnings):
    return [w for w in warnings if "kernel's front" in w]


@pytest.mark.parametrize("tier", ["wasm", "lua"])
def test_check_says_when_a_game_misses_the_kernels_front(tmp_path, tier):
    """A game the console would play through its Python frame is told so,
    by the console's own rule (cli.front_warnings over moy_play.census): a
    new game is drawn by the kernel's front, and one that declares a
    permission outside its set is not."""
    pytest.importorskip("runtime.moy_play")
    cart = _new(tmp_path, "g_" + tier, tier=tier, typ="game")
    if tier == "wasm":                  # built: the rule reads its module
        with open(os.path.join(cart, "main.wasm"), "wb") as f:
            f.write(b"\0asm\x01\0\0\0")
    assert _front(cli.check_cart(cart)[1]) == []

    def add(man):
        man.setdefault("moybyte", {}).setdefault("permissions", []).append("network")
    _manifest(cart, add)
    front = _front(cli.check_cart(cart)[1])
    assert front and all('the permission "network"' in w and "(permission)" in w
                         for w in front), front


@pytest.mark.parametrize("tier", ["python", "lua"])
def test_the_event_world_s_verbs_want_its_extension(tmp_path, tier):
    cart = _new(tmp_path, "old_" + tier, tier=tier, typ="game")
    with open(os.path.join(cart, "main.py" if tier == "python" else "main.lua"), "a") as f:
        f.write("\nadd_actor('a', 1, 2, 3)\ntouching(1, 2)\ndraw_scene()\n")

    def said():
        return sorted(e for e in cli.check_cart(cart)[0] if "in the event world" in e)
    want = said()
    assert [e.split(" is ")[0].split()[-1] for e in want] == ["add_actor", "draw_scene", "touching"], want
    assert "spawn(kind, x, y)" in want[0] and all("moybyte.world" in e for e in want)
    _manifest(cart, lambda m: m.update(extensions=["moybyte.world"]))
    assert [e.split(" is ")[0].split()[-1] for e in said()] == ["add_actor"]


@pytest.mark.parametrize("said", ["NameError: name 'spawn' isn't defined",
                                  "cart:3: attempt to call a nil value (global 'draw_scene')"])
def test_a_run_that_wants_the_world_is_told_so(said):
    from runtime.moy_store_base import gone_text
    assert "moybyte.world" in gone_text(said)


def test_check_warns_of_a_pause_of_its_own_with_no_way_out(tmp_path):
    """`"moybyte": {"pause": "own"}` in a cart that never calls quit()."""
    cart = _new(tmp_path, "g_pause", tier="lua", typ="game")
    main = os.path.join(cart, "main.lua")
    says = lambda: [w for w in cli.check_cart(cart)[1] if "pause" in w]      # noqa: E731

    def put(field, tail=""):
        p = os.path.join(cart, "manifest.json")
        with open(p, encoding="utf-8") as f:
            man = json.load(f)
        man["moybyte"]["pause"] = field
        with open(p, "w", encoding="utf-8") as f:
            json.dump(man, f)
        with open(main, "a", encoding="utf-8") as f:
            f.write(tail)

    put("top_left")
    assert says() == []
    put("middle")
    assert len(says()) == 1 and "counts as none" in says()[0]
    put("own", "\n-- quit() goes home\n")
    assert len(says()) == 1 and "never calls quit()" in says()[0]
    put("own", "\nfunction leave() quit() end\n")
    assert says() == []
