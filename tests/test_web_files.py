"""A person's own files in a page that keeps its own store: a rename, a move, a
delete and what a program writes stand at the next start, whatever the file
holds. Page loads of the REAL console (dist/worker.js and its wasm) over one
fake OPFS (firmware/web_runner/files_test.mjs, which says the cases); the
sweep's half is tests/test_moy_sync.py's, the Trash's tests/test_page_trash.py's.
And a board's files in the page it
serves, over the board's own C (board_files_test.mjs): whatever is done to one
the page was not sent whole, the board's bytes are as they were; and what the
page's Files deletes is in the board's own Trash (board_trash_test.mjs).

Needs a built dist/ (firmware/web_runner/build.sh) and node; skipped without
them, like the worker protocol suite.
"""

import json
import os
import shutil
import subprocess

import pytest

import web_e2e

_HERE = os.path.dirname(os.path.abspath(__file__))
_RUNNER = os.path.abspath(os.path.join(_HERE, os.pardir, "firmware", "web_runner"))


needs_page = pytest.mark.skipif(
    shutil.which("node") is None or not all(
        os.path.isfile(os.path.join(_RUNNER, "dist", n))
        for n in ("worker.js", "carts.json", "micropython.mjs")),
    reason="no node, or web_runner dist/ not built")


@needs_page
def test_a_persons_files_stand_at_the_next_start():
    p = subprocess.run(["node", "files_test.mjs"], cwd=_RUNNER,
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout[-6000:] + p.stderr[-3000:]


@needs_page
def test_each_page_load_of_a_node_test_has_a_vm_of_its_own():
    """The tests here load page after page in one process
    (console_page.mjs). The port keeps a worker's one VM on globalThis, and
    a closed page's proxies, freed late, would take the next page's
    `moy_sync` with them."""
    p = subprocess.run(["node", "--expose-gc", "console_page_test.mjs"], cwd=_RUNNER,
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout[-6000:] + p.stderr[-3000:]


def _on_board(tmp_path, script, *args):
    """`script` over a board's twin that serves the files of `tmp_path`."""
    for name in "xy":                       # two: a page of one cart opens it
        cart = tmp_path / "carts" / ("local.%s.moy" % name)
        cart.mkdir(parents=True)
        (cart / "manifest.json").write_text('{"title": "%s", "main": "main.lua"}' % name.upper())
        (cart / "main.lua").write_text("function _draw() cls(1) end\n")
    server, base = web_e2e.serve("dist", web_e2e.free_port(), "--carts", str(tmp_path / "carts"))
    try:
        p = subprocess.run(["node", script, base, str(tmp_path / "files"), *args],
                           cwd=_RUNNER, capture_output=True, text=True, timeout=200)
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert p.returncode == 0, p.stdout[-6000:] + p.stderr[-3000:]


@needs_page
def test_a_boards_files_are_whole_after_a_page_had_them(tmp_path):
    rom = bytes(range(256)) * 400
    held = {"Roms/cut%d.gb" % n: b"t" * n + b"\xff" + rom[:n] for n in (4090, 4095, 4096, 4097, 9000)}
    held["Roms/tail.gb"] = b"t" * 4095 + b"\xe2\x82"       # it ends inside a character
    held["Roms/disc.bin"] = rom * 11                       # past the pull's largest
    sent = {"Roms/game.bin": rom, "Roms/small.bin": rom[:9000],
            "Roms/zeros.gb": bytes(5000), "Documents/note.md": b"hello"}
    files = tmp_path / "files"
    for rel, data in dict(held, **sent).items():
        (files / rel).parent.mkdir(parents=True, exist_ok=True)
        (files / rel).write_bytes(data)
    _on_board(tmp_path, "board_files_test.mjs", json.dumps(sorted(held)))
    now = {q.relative_to(files).as_posix(): q.read_bytes() for q in files.rglob("*")
           if q.is_file() and not q.name.endswith(".moybak")}
    assert {rel: now.get(rel) == data for rel, data in held.items()} == dict.fromkeys(held, True)
    assert now["Roms/game.bin"] == rom, "a rename whose new name cannot cross took the board's only copy"
    assert set(now) - set(held) == {"Roms/game.bin", "Roms/zeros.gb", "Roms/little.bin", "Documents/letter.md"}
    assert now["Roms/little.bin"] == rom[:9000] and now["Documents/letter.md"] == b"hello"


@needs_page
def test_what_a_boards_page_deletes_is_in_the_boards_trash(tmp_path):
    rom = bytes(range(256)) * 200
    for rel, data in {"Roms/game.bin": rom, "Recordings/one/part0.pcm": rom,
                      "Recordings/one/take.json": b"{}", "Documents/note.md": b"hello",
                      ".Trash/music/old.moysong": b"{}", ".Trash/roms/far.gb": b"far" * 100}.items():
        (tmp_path / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "files" / rel).write_bytes(data)
    os.utime(tmp_path / "files/.Trash/roms/far.gb", (1000, 1000))
    _on_board(tmp_path, "board_trash_test.mjs")


@needs_page
def test_a_cut_list_of_files_is_asked_for_again(tmp_path):
    notes = {"Documents/note.md": b"hello", "Documents/other.md": b"there"}
    for rel, data in notes.items():
        (tmp_path / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "files" / rel).write_bytes(data)
    _on_board(tmp_path, "board_cut_test.mjs")
    assert {rel: (tmp_path / "files" / rel).read_bytes() for rel in notes} == notes
