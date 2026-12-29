"""moycore's services part (native/moycore/micropython.cmake, THE SERVICES
PART): the Lua tier's services without the cart runtime, which a board takes
with `part = "services"` on its moycore take: the Zeros, which run no carts
(owner, 2026-12-07, #320, the C3; 2026-12-29, the XIAO).

The part's sources are read from the cmake's own services block and compiled
here as the board compiles them: with the include dirs of the native modules
that board stages and nothing else, so a services source that reaches for
libmoy's moy.h, the raster or the glass fails here instead of in the board's
build. Their objects' own symbols must each be defined by a source the board
compiles, so a call into the cart runtime fails here instead of at the
board's link. The module's two files need MicroPython's headers, which the
host has none of: their includes are resolved by name instead."""

import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATIVE = os.path.join(ROOT, "native")
MOYCORE = os.path.join(NATIVE, "moycore")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import board_config  # noqa: E402

C3 = os.path.join(ROOT, "firmware", "esp32c3_zero")
XIAO = os.path.join(ROOT, "firmware", "seeed_xiao_esp32s3_zero")
ZEROS = pytest.mark.parametrize("board", [C3, XIAO], ids=["c3_zero", "xiao_zero"])
CC = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")


def _services_block():
    text = open(os.path.join(MOYCORE, "micropython.cmake")).read()
    m = re.search(r'if\(MOYCORE_PART STREQUAL "services"\)(.*?)\nelseif', text, re.S)
    assert m, "micropython.cmake has no services block"
    return m.group(1)


def _block_paths(block, call):
    body = re.search(r"%s\(usermod_moycore INTERFACE(.*?)\)" % call, block, re.S).group(1)
    return [os.path.normpath(p.replace("${CMAKE_CURRENT_LIST_DIR}", MOYCORE))
            for p in body.split()]


def _sources():
    return _block_paths(_services_block(), "target_sources")


def _include_dirs(board=C3):
    """The services block's own dirs, then every other module `board` stages:
    a board's usermods share their include dirs."""
    dirs = _block_paths(_services_block(), "target_include_directories")
    for m in board_config.native_modules(board):
        d = os.path.join(NATIVE, m)
        if d not in dirs:
            dirs.append(d)
    return dirs


@ZEROS
def test_a_zero_takes_moycore_as_its_services_part(board):
    assert board_config.native_parts(board)["moycore"] == "services"
    mods = board_config.native_modules(board)
    assert {"moycore", "moy_lua", "moy_app"} <= set(mods)
    assert not {"moy_gfx", "moy_glass", "moy_ui"} & set(mods), "the services part needs no raster"


def test_a_part_a_module_does_not_have_is_refused(tmp_path, monkeypatch):
    takes = {"moycore": {"module": "moycore", "part": "carts", "why": "x"}}
    monkeypatch.setattr(board_config, "native_takes", lambda _d: takes)
    with pytest.raises(ValueError, match="part 'carts'"):
        board_config.native_parts(str(tmp_path))
    takes["moy_lua"] = takes.pop("moycore")
    takes["moy_lua"]["part"] = "services"
    with pytest.raises(ValueError, match="native moy_lua as part 'services'"):
        board_config.native_parts(str(tmp_path))


def test_the_services_block_is_its_own_sources_and_no_cart_runtime():
    names = {os.path.basename(p) for p in _sources()}
    assert names == {"modmoycore_services.c", "modmoycore_svc.c", "moycore_svc.c",
                     "moycore_moybyte.c", "moycore_sandbox.c"}
    dirs = {os.path.relpath(d, NATIVE) for d in _include_dirs()}
    assert not {"moy_gfx", "moy_gfx/libmoy", "moy_glass", "moycore/libmoy"} & dirs


def _binds_python(src):
    return '#include "py/' in open(src).read()


def test_the_module_s_files_include_only_what_the_part_has():
    dirs = _include_dirs()
    module = [src for src in _sources() if _binds_python(src)]
    assert {os.path.basename(p) for p in module} == {"modmoycore_services.c", "modmoycore_svc.c"}
    for src in module:
        for name in re.findall(r'#include "([^"]+)"', open(src).read()):
            if name.startswith("py/"):
                continue
            assert any(os.path.exists(os.path.join(d, name)) for d in dirs), (
                "%s includes %s, which the services part's dirs do not hold"
                % (os.path.basename(src), name))


def test_the_services_module_registers_with_no_define():
    # MicroPython's qstr and module scan preprocesses a usermod's sources
    # without the usermod's compile definitions: a table behind an #if is
    # never registered (the C3's first build of this part, 2026-12-08).
    text = open(os.path.join(MOYCORE, "modmoycore_services.c")).read()
    assert "MP_REGISTER_MODULE(MP_QSTR_moycore" in text
    assert not re.search(r"^\s*#\s*if", text, re.M)


def test_the_services_module_has_every_svc_row_the_whole_one_has():
    rows = re.compile(r"MP_QSTR_(svc_\w+)\)\s*,\s*MP_ROM_PTR\(&(\w+)\)")
    whole = set(rows.findall(open(os.path.join(MOYCORE, "modmoycore.c")).read()))
    alone = set(rows.findall(open(os.path.join(MOYCORE, "modmoycore_services.c")).read()))
    assert whole and whole == alone


def test_a_service_runs_on_the_same_sources_in_the_whole_module():
    """A service that ran under a board's whole moycore runs under its services
    part: the state, the `moybyte` table and the sandbox are the same files,
    and none of them asks which of the two it is in."""
    text = open(os.path.join(MOYCORE, "micropython.cmake")).read()
    whole = text[text.index("\nelseif", text.index('STREQUAL "services"')):]
    for src in _sources():
        name = os.path.basename(src)
        if name != "modmoycore_services.c":
            assert "/" + name in whole, name
            assert "MOYCORE_PART" not in open(src).read(), name


@ZEROS
def test_a_zero_asks_of_moycore_only_its_services(board):
    """No cart runs on a Zero, in either form of the module, so nothing it
    could run before is missing: its own code names the svc_* rows alone."""
    asked = set()
    for name in board_config.staged_modules(board, ROOT):
        for top in ("device", "runtime"):
            for at, _dirs, files in os.walk(os.path.join(ROOT, top)):
                if name in files:
                    text = open(os.path.join(at, name), encoding="utf-8").read()
                    if re.search(r"^\s*import moycore\b", text, re.M):
                        asked |= set(re.findall(r"\bmoycore\.(\w+)\(", text))
                    assert not re.search(r"import (moycore_glue|moy_gfx|moy_glass)\b", text), name
    assert "svc_room" in asked and all(n.startswith("svc_") for n in asked), asked


def _definers(symbol):
    """The .c files under native/ that define `symbol` at file scope."""
    head = re.compile(r"^[A-Za-z_][\w \*]*\b%s\s*\([^;]*$" % re.escape(symbol))
    out = []
    for dirpath, _dirs, files in os.walk(NATIVE):
        for f in files:
            if not f.endswith(".c"):
                continue
            path = os.path.join(dirpath, f)
            with open(path, errors="replace") as fh:
                for line in fh:
                    if head.match(line) and not line.startswith("static"):
                        out.append(path)
                        break
    return out


@pytest.mark.skipif(not CC, reason="no C compiler")
@ZEROS
def test_the_services_sources_compile_and_link_as_a_zero_builds_them(tmp_path, board):
    flags = ["-I" + d for d in _include_dirs(board)]
    objs = []
    for src in _sources():
        if _binds_python(src):
            continue                    # MicroPython's headers: the include test above
        obj = str(tmp_path / (os.path.basename(src) + ".o"))
        r = subprocess.run([CC, "-c", "-o", obj] + flags + [src],
                           capture_output=True, text=True)
        assert r.returncode == 0, "%s does not compile in the services part:\n%s" % (
            os.path.relpath(src, ROOT), r.stderr[-3000:])
        objs.append(obj)
    nm = shutil.which("nm")
    if nm is None:
        pytest.skip("no nm")
    defined = set(subprocess.run([nm, "--defined-only", "-g"] + objs, capture_output=True,
                                 text=True, check=True).stdout.split())
    undefined = {line.split()[-1] for line in subprocess.run(
        [nm, "-u"] + objs, capture_output=True, text=True, check=True).stdout.splitlines()
        if line.strip() and not line.endswith(":")}
    ours = sorted(s for s in undefined - defined if s.startswith("moy"))
    assert ours, "the services sources call the kernel's queues and moy_app's tables"
    staged = {os.path.join(NATIVE, m) for m in board_config.native_modules(board)} - {MOYCORE}
    services = set(_sources())
    missing = {}
    for s in ours:
        where = _definers(s)
        if not any(p in services or os.path.dirname(p) in staged for p in where):
            missing[s] = [os.path.relpath(p, ROOT) for p in where]
    assert not missing, "the services part calls what the board does not compile: %s" % missing
