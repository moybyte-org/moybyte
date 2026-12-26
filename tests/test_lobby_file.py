"""The lobby's file (native/moy_play/moy_match.h, THE LOBBY'S FILE;
runtime/run/link_file.py): a cart the host runs opened with a ROM hosts its
lobby for that ROM, the guest finds its own copy of the same bytes or is
beamed them, and the match launches on that copy or not at all. Two
consoles over test_espnow_link's fake air and test_link_beam's stores."""

import json
import os
import random
import types

import pytest

from runtime import cart_modules
from runtime import link_beam
from runtime import link_file
from runtime import players as players_mod
import test_espnow_link as tel
import test_link_beam as tlb

ITEM = "Roms/gbc/ucity.gbc"
TITLE = "Retro"


def _rom(ws, item=ITEM, size=40000, seed=5):
    path = os.path.dirname(ws.carts_root) + "/files/" + item
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(random.Random(seed).randbytes(size))
    return path


def _bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _pair(tmp_path, air=None):
    launched = []
    air, clock, a, b, wsa, wsb = tlb._setup(tmp_path, air)
    for lk in (a, b):
        lk._launch = lambda ws, title, path: launched.append((ws, title, path)) or True
    return air, clock, a, b, wsa, wsb, launched


def _host(a, b, clock, wsa, wsb, path):
    """A hosts a lobby for TITLE opened with `path`; B joins it."""
    cart = {"title": TITLE, "id": "local.retro", "opened": path}
    assert a.lobby_host(wsa, TITLE, cart_id="local.retro", version=1, cart=cart)
    b.looking(TITLE)
    clock.advance(10)
    b.poll(wsb)
    p = b.sessions_for("local.retro", TITLE)[0]
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)


def _ready(a):
    return lambda: a.lobby_info().guest_ready


def _asked(a, b, wsa, wsb, clock):
    """The guest's person asked about the host's file, before a byte of it."""
    assert tlb._run(a, b, wsa, wsb, clock, 5000, until=lambda: wsb.confirm.open)
    assert b.beam_role() == link_beam.RECEIVE and wsb.confirm.title == "Get ucity.gbc?"
    assert not os.path.isdir(os.path.dirname(wsb.carts_root) + "/install/" + link_beam.IN) \
        or not os.listdir(os.path.dirname(wsb.carts_root) + "/install/" + link_beam.IN)


def test_a_guest_with_the_same_rom_is_ready_and_launches_its_own_copy(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    host_rom, guest_rom = _rom(wsa), _rom(wsb)
    _host(a, b, clock, wsa, wsb, host_rom)
    assert tlb._run(a, b, wsa, wsb, clock, 2000, until=_ready(a))
    lob = b.lobby_info()
    assert (lob.file, lob.file_size, lob.file_has) == (ITEM, 40000, True)
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert [(t, p) for _ws, t, p in launched] == [(TITLE, guest_rom)]
    assert b.session is not None and a.session is not None
    assert not wsb.confirm.asked, "nothing crossed, nothing asked"
    assert a._m._m.s.whole, "an emulator's ticks are whole sixtieths: 60 or 30, no rate between"


def test_a_rom_with_a_long_name_is_named_and_launched_like_any_other(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    item = "Roms/gbc/02. A Long Named Game - The Sequel 2 (USA, Europe) (SGB Enhanced) (GB Compatible).gbc"
    assert len(item) > 64, "past the old 64-byte ROSTER field"
    host_rom, guest_rom = _rom(wsa, item), _rom(wsb, item)
    _host(a, b, clock, wsa, wsb, host_rom)
    assert tlb._run(a, b, wsa, wsb, clock, 2000, until=_ready(a))
    lob = b.lobby_info()
    assert (lob.file, lob.file_has) == (item, True)
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert [(t, p) for _ws, t, p in launched] == [(TITLE, guest_rom)]


def test_the_same_bytes_under_another_name_are_found(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    host_rom = _rom(wsa)
    guest_rom = _rom(wsb, "Roms/gbc/µCity (homebrew).gbc")
    _host(a, b, clock, wsa, wsb, host_rom)
    assert tlb._run(a, b, wsa, wsb, clock, 2000, until=_ready(a))
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert [p for _ws, _t, p in launched] == [guest_rom]


def test_a_guest_without_the_rom_is_beamed_it_over_a_lossy_air_and_then_ready(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path, tlb._BadAir())
    host_rom = _rom(wsa, size=150000)
    _host(a, b, clock, wsa, wsb, host_rom)
    assert tlb._run(a, b, wsa, wsb, clock, 500, until=lambda: b.lobby_info().file_want)
    assert not a.lobby_info().guest_ready, "a guest without the bytes is not ready"
    assert not a.lobby_start(wsa)
    _asked(a, b, wsa, wsb, clock)
    wsb.confirm.yes()
    assert tlb._run(a, b, wsa, wsb, clock, 60000, until=_ready(a))
    landed = os.path.dirname(wsb.carts_root) + "/files/" + ITEM
    assert _bytes(landed) == _bytes(host_rom)
    assert len(wsb.confirm.asked) == 1
    assert a.lobby_start(wsa)
    tlb._run(a, b, wsa, wsb, clock, 3000, until=lambda: launched)    # START re-said on loss
    assert [p for _ws, _t, p in launched] == [landed]


def test_a_different_file_of_the_name_is_kept_and_the_rom_lands_beside_it(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    host_rom = _rom(wsa)
    theirs = _rom(wsb, seed=9)
    before = _bytes(theirs)
    _host(a, b, clock, wsa, wsb, host_rom)
    _asked(a, b, wsa, wsb, clock)
    wsb.confirm.yes()
    assert tlb._run(a, b, wsa, wsb, clock, 30000, until=_ready(a))
    assert _bytes(theirs) == before
    landed = os.path.dirname(theirs) + "/ucity_2.gbc"
    assert _bytes(landed) == _bytes(host_rom)
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert [p for _ws, _t, p in launched] == [landed]


def test_a_guest_that_says_no_leaves_the_lobby_with_nothing_kept(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    _host(a, b, clock, wsa, wsb, _rom(wsa))
    _asked(a, b, wsa, wsb, clock)
    wsb.confirm.cancel()
    assert tlb._run(a, b, wsa, wsb, clock, 3000, until=lambda: b.lobby_info() is None)
    assert tlb._run(a, b, wsa, wsb, clock, 3000, until=lambda: not a.lobby_info().has_guest)
    assert not os.path.exists(os.path.dirname(wsb.carts_root) + "/files/" + ITEM)


def test_a_rom_the_guest_has_no_room_for_is_refused_before_it_is_asked(tmp_path, monkeypatch):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    monkeypatch.setattr(link_beam, "free_bytes", lambda root: 1000)
    _host(a, b, clock, wsa, wsb, _rom(wsa))
    tlb._run(a, b, wsa, wsb, clock, 3000)
    assert not wsb.confirm.asked and not a.lobby_info().guest_ready
    assert any(t == "No room" for t, _s, _k in wsb.notices.said)


def test_a_copy_whose_whole_hash_differs_is_not_the_host_s(tmp_path, monkeypatch):
    """The prefix START carries only names the file: the guest's copy is
    hashed whole against the ROSTER's SHA-256, and the arrival too."""
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    host_rom = _rom(wsa)
    _rom(wsb)
    real = link_file.digest

    def forged(path):                   # the guest's copy: the same prefix, another tail
        d = real(path)
        return d if path == host_rom or d is None else d[:link_file.START_HASH] + bytes(24)
    monkeypatch.setattr(link_file, "digest", forged)
    _host(a, b, clock, wsa, wsb, host_rom)
    assert tlb._run(a, b, wsa, wsb, clock, 3000, until=lambda: wsb.confirm.open)
    assert b.lobby_info().file_want and not a.lobby_info().guest_ready


CUE = "Roms/ps1/disc.cue"
SHEET = ('FILE "disc (Track 1).bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'
         'FILE "disc (Track 2).bin" BINARY\n  TRACK 02 AUDIO\n    INDEX 00 00:00:00\n')


def _disc(ws, seeds=(11, 12), sheet=SHEET):
    """A disc under `ws`'s Roms/ps1: its sheet and the two tracks it names."""
    folder = os.path.dirname(ws.carts_root) + "/files/Roms/ps1"
    os.makedirs(folder, exist_ok=True)
    with open(folder + "/disc.cue", "w") as f:
        f.write(sheet)
    for k, seed in enumerate(seeds):
        if seed is not None:
            with open(folder + "/disc (Track %d).bin" % (k + 1), "wb") as f:
                f.write(random.Random(seed).randbytes(30000 + 5000 * k))
    return folder + "/disc.cue"


def test_a_disc_is_its_sheet_and_its_tracks(tmp_path):
    """A PlayStation disc's `.cue` names its tracks beside it: the lobby's
    file is all of them, so a guest holding the same sheet over a different
    track is not ready, and its own track is left as it was."""
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    sheet = _disc(wsa)
    theirs = _disc(wsb, seeds=(11, 99))
    track2 = os.path.dirname(theirs) + "/disc (Track 2).bin"
    before = _bytes(track2)
    assert link_file.parts(sheet) == [sheet, os.path.dirname(sheet) + "/disc (Track 1).bin",
                                      os.path.dirname(sheet) + "/disc (Track 2).bin"]
    assert link_file._size(sheet) == len(SHEET) + 30000 + 35000
    assert link_file.digest(sheet) != link_file.digest(theirs)
    _host(a, b, clock, wsa, wsb, sheet)
    assert a.lobby_info().file == CUE and a.lobby_info().file_size == len(SHEET) + 65000
    assert tlb._run(a, b, wsa, wsb, clock, 500, until=lambda: b.lobby_info().file_want)
    assert tlb._run(a, b, wsa, wsb, clock, 5000, until=lambda: wsb.confirm.open)
    wsb.confirm.yes()
    assert not tlb._run(a, b, wsa, wsb, clock, 40000, until=_ready(a)), \
        "a guest with another track 2 said it holds the disc"
    assert _bytes(track2) == before
    assert len(wsb.confirm.asked) == 1
    assert sorted(os.listdir(os.path.dirname(theirs))) == [
        "disc (Track 1).bin", "disc (Track 2).bin", "disc.cue", "disc_2.cue"]


def test_a_guest_without_the_disc_is_beamed_its_sheet_and_every_track(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    sheet = _disc(wsa)
    _host(a, b, clock, wsa, wsb, sheet)
    assert tlb._run(a, b, wsa, wsb, clock, 5000, until=lambda: wsb.confirm.open)
    assert wsb.confirm.title == "Get disc.cue?"
    wsb.confirm.yes()
    assert tlb._run(a, b, wsa, wsb, clock, 90000, until=_ready(a))
    assert len(wsb.confirm.asked) == 1, "asked again for a track"
    there = os.path.dirname(wsb.carts_root) + "/files/Roms/ps1"
    for name in ("disc.cue", "disc (Track 1).bin", "disc (Track 2).bin"):
        assert _bytes(there + "/" + name) == _bytes(os.path.dirname(sheet) + "/" + name), name
    assert a.lobby_start(wsa)
    tlb._run(a, b, wsa, wsb, clock, 3000, until=lambda: launched)
    assert [p for _ws, _t, p in launched] == [there + "/disc.cue"]


def test_a_sheet_naming_a_file_elsewhere_hosts_no_file(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    sheet = _disc(wsa, sheet='FILE "../gbc/ucity.gbc" BINARY\n')
    assert link_file.parts(sheet) is None and link_file.digest(sheet) is None
    _host(a, b, clock, wsa, wsb, sheet)
    assert not a.lobby_info().file


def test_a_received_rom_lands_in_its_system_folder_under_a_safe_name():
    assert link_file.land_item("Roms/gbc/ucity.gbc") == "Roms/gbc/ucity.gbc"
    assert link_file.land_item("Roms/nes/a:b?c.nes") == "Roms/nes/" + link_beam.safe_name("a:b?c.nes")
    for bad in ("Roms/a/b/c.gbc", "Documents/x.gbc", "Roms/../x.gbc", "Roms/.x/y.gbc"):
        assert link_file.land_item(bad) is None, bad


def test_a_start_naming_other_bytes_launches_nothing_and_ends_the_match(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    _host(a, b, clock, wsa, wsb, _rom(wsa))
    _rom(wsb)
    assert tlb._run(a, b, wsa, wsb, clock, 2000, until=_ready(a))
    lob = b.lobby_info()
    start = (bytes([players_mod.PROTO, players_mod.T_START, 4, 1, 7, 0, 0, 0]) + b.mac
             + bytes([players_mod.TICK_HZ]) + int(lob.id).to_bytes(4, "little")
             + b"\x01" * 8 + TITLE.encode() + b"\x00{}")
    b._dispatch(wsb, a.mac, start)
    assert launched == [], "another ROM's bytes: no launch"
    assert b.session is None


def test_a_cart_opened_with_no_file_hosts_a_lobby_with_none(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    cart = {"title": TITLE, "id": "local.retro"}
    assert a.lobby_host(wsa, TITLE, cart_id="local.retro", version=1, cart=cart)
    b.looking(TITLE)
    clock.advance(10)
    b.poll(wsb)
    p = b.sessions_for("local.retro", TITLE)[0]
    b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    assert tlb._run(a, b, wsa, wsb, clock, 2000, until=_ready(a))
    assert b.lobby_info().file == ""
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert [(t, p) for _ws, t, p in launched] == [(TITLE, None)]
    assert not a._m._m.s.whole


def test_a_file_outside_the_granted_folders_is_never_named(tmp_path):
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    doc = tlb._file(wsa)                  # Documents/notes.txt
    _host(a, b, clock, wsa, wsb, doc)
    assert a.lobby_info().file == ""
    for bad in ("Documents/notes.txt", "Roms/../x.gbc", "Roms/.hidden/x.gbc", "Roms/x.gbc/",
                "Downloads/x.gbc", "Roms/" + "x" * 160 + ".gbc", "Roms/" + "\u00e9" * 80 + ".gbc",
                "Roms/a/b/x.gbc"):
        assert not link_file.ok_item(bad), bad
    assert link_file.ok_item(ITEM) and link_file.ok_item("Roms/x.nes")


def test_a_console_receiving_nearby_never_takes_a_lobby_s_file(tmp_path):
    """The host's offer is made to its guest alone: a third console whose
    person opened RECEIVE NEARBY hears it and is never asked about it."""
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path)
    c = tlb._link(air, clock, b"\x03" * 6, "Cy")
    wsc = tlb._console(tmp_path, "c")
    assert c.beam_receive(wsc)
    _host(a, b, clock, wsa, wsb, _rom(wsa))
    for _ in range(30000 // 16):
        clock.advance(16)
        for lk, ws in ((a, wsa), (b, wsb), (c, wsc)):
            lk.poll(ws)
        if wsb.confirm.open:
            wsb.confirm.yes()
        if a.lobby_info().guest_ready:
            break
    assert a.lobby_info().guest_ready
    assert not wsc.confirm.asked
    assert not os.path.exists(os.path.dirname(wsc.carts_root) + "/files/" + ITEM)


def test_the_launch_opens_the_cart_s_module_with_the_guest_s_copy(tmp_path):
    """players.launch_cart: the cart the host named, run as the module that
    opens the file's type, the file its own (cart_modules.run_of)."""
    folder = tmp_path / "local.retro.moy"
    folder.mkdir()
    (folder / "manifest.json").write_text(
        '{"title": "Retro", "moybyte": {"modules": {"gbc": {"types": '
        '["application/x-gameboy-color-rom"], "native": ["esp32s3"]}}}}')
    opened = []

    class _Launcher:
        items = [{"title": "Retro", "path": str(folder), "main": "main.wasm"}]
        sel = 0

    ws = tel._Ws()
    ws.launcher, ws.cart, ws.play_sheet = _Launcher(), None, None
    ws.open = lambda cart, plan=None: opened.append((cart, plan))
    assert players_mod.launch_cart(ws, "Retro", "/f/Roms/gbc/ucity.gbc")
    run, plan = opened[0]
    assert (run["main"], run["opened"], run["native"], plan) == \
        ("gbc.wasm", "/f/Roms/gbc/ucity.gbc", ["esp32s3"], "nearby")
    assert not players_mod.launch_cart(ws, "Retro", "/f/Roms/x.txt"), \
        "a file no module opens launches nothing"
    assert link_beam.FILE == 2


# -- the number of the module that plays the file (cart_modules.py's `match`) --

def _retro(ws, match=None):
    """A Retro on `ws`'s shelf whose module for Game Boy Color states `match`."""
    path = str(ws.carts_root) + "/retro.moy"
    os.makedirs(path, exist_ok=True)
    row = {"types": ["application/x-gameboy-color-rom"], "native": ["esp32s3"]}
    if match is not None:
        row["match"] = match
    with open(path + "/manifest.json", "w") as f:
        json.dump({"title": TITLE, "moybyte": {"modules": {"gbc": row}}}, f)
    ws.launcher = types.SimpleNamespace(items=[{"path": path, "title": TITLE}], sel=0)
    return ws.launcher.items[0]


class _Sheet:
    open, said = True, None

    def __init__(self, link, ws):
        self.link, self.ws = link, ws

    def cancel(self, why=""):
        self.said = why
        self.link.lobby_leave(self.ws)


class _NoJoin(tel._Air):
    """An air that loses every JOIN: the guest hears the host's ROSTERs alone."""

    def carry(self, src, dst, payload):
        if payload[1] != players_mod.T_JOIN:
            super().carry(src, dst, payload)


def _numbered(tmp_path, host, guest, rom=True, air=None):
    """A lobby for a ROM whose host's module states `host` and guest's `guest`."""
    air, clock, a, b, wsa, wsb, launched = _pair(tmp_path, air)
    path = _rom(wsa)
    if rom:
        _rom(wsb)
    _retro(wsb, guest)
    wsb.play_sheet = _Sheet(b, wsb)
    run = cart_modules.run_of(_retro(wsa, host), "application/x-gameboy-color-rom", path)
    assert a.lobby_host(wsa, TITLE, cart_id="local.retro", version=1, cart=run)
    b.looking(TITLE)
    clock.advance(10)
    b.poll(wsb)
    p = b.sessions_for("local.retro", TITLE)[0]
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    tlb._run(a, b, wsa, wsb, clock, 2000)
    return a, b, wsb


@pytest.mark.parametrize("number", (None, "3f2a9c01", "FFFFFFFF"))
def test_two_modules_of_one_number_play(tmp_path, number):
    a, b, wsb = _numbered(tmp_path, number, number)
    assert a.lobby_info().guest_ready and wsb.play_sheet.said is None
    assert b.lobby_info().file_module == int(number or "0", 16)


@pytest.mark.parametrize("host, guest", (("3f2a9c01", "3f2a9c02"), ("3f2a9c01", None),
                                         (None, "3f2a9c01")))
@pytest.mark.parametrize("rom", (True, False))
def test_a_guest_whose_module_has_another_number_leaves_with_the_reason(tmp_path, host, guest, rom):
    a, b, wsb = _numbered(tmp_path, host, guest, rom)
    assert wsb.play_sheet.said == "Both consoles need the same version of Retro"
    assert b.lobby_info() is None and not a.lobby_info().has_guest
    assert a.lobby_info().note == wsb.play_sheet.said


def test_the_host_says_the_reason_of_a_guest_whose_join_it_never_heard(tmp_path):
    a, b, wsb = _numbered(tmp_path, "3f2a9c01", "3f2a9c02", air=_NoJoin())
    assert b.lobby_info() is None and not a.lobby_info().has_guest
    assert a.lobby_info().note == wsb.play_sheet.said \
        == "Both consoles need the same version of Retro"
    assert not wsb.confirm.asked and b.beam_role() is None, "refused before the ROM is offered"
