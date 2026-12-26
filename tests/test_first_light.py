"""experiments/first_light/first_light.py: a new board's first image goes onto
that board or onto none."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "first_light", ROOT / "experiments" / "first_light" / "first_light.py")
fl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fl)

KNOWN = {"AA:00:00:00:00:01": "guition_p4", "AA:00:00:00:00:02": "tdeck"}
NEW, OTHER = "BB:00:00:00:00:01", "BB:00:00:00:00:02"
IN_USE = [("/dev/ttyACM0", fl.USB, "AA:00:00:00:00:01"),
          ("/dev/ttyACM1", fl.USB, "AA:00:00:00:00:02"), ("/dev/ttyACM2", "1a86:55d3", "5B3E")]


def said(rev="3.1", mac=NEW, size="16MB", boot="Disabled", crypt="Disabled"):
    return ("Chip is ESP32-P4 (revision v%s)\nMAC: %s\nDetected flash size: %s\n"
            "Secure Boot: %s\nFlash Encryption: %s\n" % (rev, mac.lower(), size, boot, crypt))


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """A PC with two boards in use and the new one, and an esptool that notes
    what it is asked."""
    ran = []
    table = IN_USE + [("/dev/ttyACM7", fl.USB, NEW)]
    flash = bytearray(b"\xff" * (16 << 20))
    flash[0x2000] = 0xE9

    def esptool(chip, port, *args, tool="esptool", keep=False):
        ran.append((chip, port) + args)
        if args[0] == "read_flash":
            Path(args[3]).write_bytes(flash)
        return said() if args[0] == "flash_id" else ""
    monkeypatch.setattr(fl, "BACKUPS", str(tmp_path / "backups"))
    monkeypatch.setattr(fl, "ROOT", str(tmp_path))
    monkeypatch.setattr(fl, "esptool", esptool)
    monkeypatch.setattr(fl.board_tool, "port_table", lambda: table)
    monkeypatch.setattr(fl.board_tool, "load_identities", lambda: KNOWN)
    monkeypatch.setattr(fl.board_tool, "refuse_if_held", lambda port: None)
    monkeypatch.setattr(fl.board_tool, "stable", lambda port: "/by-id/" + dict(
        (p, s) for p, _u, s in table)[port])
    image = tmp_path / "dist" / "p4x_eye" / "first_light.bin"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"\xe9" + bytes(11) + b"\x12\x00" + bytes(40))
    return ran, table, flash


def writes(ran):
    return [r for r in ran if r[2] == "write_flash"]


def test_only_a_board_nobody_here_uses_is_taken():
    table = IN_USE + [("/dev/ttyACM7", fl.USB, NEW)]
    assert fl.find("p4x_eye", table, KNOWN) == ("/dev/ttyACM7", NEW)
    for bad, known in ((IN_USE, KNOWN), (table + [("/dev/ttyACM8", fl.USB, OTHER)], KNOWN),
                       (table, {}), (IN_USE + [("/dev/ttyACM7", fl.USB, None)], KNOWN)):
        with pytest.raises(fl.Stop):
            fl.find("p4x_eye", bad, known)


def test_the_chip_itself_must_be_the_board_named():
    fl.verdict("p4x_eye", NEW, said())
    for bad in (said(rev="1.3"), said(rev="3.0"), said(mac=OTHER), said(size="32MB"),
                said(boot="Enabled"), said(crypt="Enabled"), "no answer"):
        with pytest.raises(fl.Stop):
            fl.verdict("p4x_eye", NEW, bad)


def test_nothing_is_written_before_a_backup_and_every_command_names_the_board(desk):
    ran, _table, _flash = desk
    assert fl.main(["p4x_eye", "flash"]) == 1 and fl.main(["p4x_eye", "restore"]) == 1
    assert writes(ran) == []
    assert fl.main(["p4x_eye", "backup"]) == 0 and fl.main(["p4x_eye", "flash"]) == 0
    assert fl.main(["p4x_eye", "restore"]) == 0
    assert [w[3] for w in writes(ran)] == ["0x2000", "0"]
    assert {r[:2] for r in ran} == {("esp32p4", "/by-id/" + NEW)}


def test_a_backup_goes_back_onto_its_own_board_alone(desk, monkeypatch):
    ran, table, _flash = desk
    assert fl.main(["p4x_eye", "backup"]) == 0
    table[-1] = ("/dev/ttyACM7", fl.USB, OTHER)
    monkeypatch.setattr(fl, "verdict", lambda *a: None)
    assert fl.main(["p4x_eye", "restore"]) == 1 and writes(ran) == []


def test_a_backup_that_is_not_whole_is_no_backup(desk):
    ran, _table, flash = desk
    flash[0x2000] = 0xFF                                    # no bootloader in it
    assert fl.main(["p4x_eye", "backup"]) == 1
    flash[0x2000] = 0xE9
    assert fl.main(["p4x_eye", "backup"]) == 0
    kept = Path(fl.home_of("p4x_eye", NEW)) / "factory.bin"
    assert json.loads(Path(str(kept) + ".json").read_text())["serial"] == NEW
    kept.write_bytes(kept.read_bytes()[:-1])
    assert fl.main(["p4x_eye", "restore"]) == 1 and writes(ran) == []


def test_an_image_for_another_chip_is_not_written(desk, tmp_path):
    ran, _table, _flash = desk
    assert fl.main(["p4x_eye", "backup"]) == 0
    (tmp_path / "dist" / "p4x_eye" / "first_light.bin").write_bytes(b"\xe9" + bytes(11) + b"\x09\x00" + bytes(40))
    assert fl.main(["p4x_eye", "flash"]) == 1 and writes(ran) == []


def test_the_shared_page_gives_every_step_and_each_board_s_page_leads_there():
    pages = ROOT / "experiments"
    shared = (pages / "first_light" / "README.md").read_text()
    for step in fl.STEPS:
        assert "experiments/first_light/first_light.py $BOARD %s\n" % step in shared, step
    assert "experiments/first_light/build.sh $BOARD\n" in shared
    for name in fl.BOARDS:
        page = (pages / name / "README.md").read_text()
        assert "`BOARD=%s`" % name in page and "../first_light/README.md#the-steps" in page, name
        assert "`%s`" % name in shared, name
