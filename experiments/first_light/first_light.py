#!/usr/bin/env python3
"""A board never seen before: read it, back it up, write its first image, and
put it back as it came (README.md beside this file).

    first_light.py BOARD read      # what it is, and whether it is the BOARD named
    first_light.py BOARD backup    # its whole flash, read twice and compared
    first_light.py BOARD flash     # its first image; only after a backup
    first_light.py BOARD listen    # what its first image prints, until Ctrl+C
    first_light.py BOARD restore   # the backup, onto the board it came from

The port is found, never given. A board is taken by its USB serial number, which
on these is the chip's MAC and readable without opening the port: one that
tools/board.py has learned is a board already in use here and is never opened,
and with more than one new board plugged in nothing is. Then every step asks the
chip itself first, over that one port, and stops unless the chip, its revision,
its flash size and its MAC are the ones expected.

esptool alone does not see to this: it holds an image to the chip's revision
only at the bootloader's address, so a whole-flash backup, written at 0, goes
onto any board of the same chip, and a revision range tells no two ESP32-S3
boards apart."""

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import board as board_tool  # noqa: E402

USB = "303a:1001"               # the chip's own USB serial, which both boards flash over
BOARDS = {
    # chip, the oldest revision (major * 100 + minor), flash MB, the bootloader's address
    "p4x_eye": ("esp32p4", 301, 16, 0x2000),
    "xh_s3e_ai": ("esp32s3", 0, 16, 0x0),
}
BACKUPS = os.path.expanduser("~/moybyte-backups/first_light")


class Stop(Exception):
    """Why a step does not go on."""


def home_of(name, serial):
    return os.path.join(BACKUPS, "%s-%s" % (name, serial.replace(":", "").lower()))


def find(name, table, known):
    """(port, serial) of the one board plugged in that can be `name`."""
    if not known:
        raise Stop("tools/board.py knows no board on this machine, so a new one cannot be "
                   "told from the others")
    new = [(p, s) for p, usb, s in table if usb == USB and s and s not in known
           and not any(os.path.isdir(home_of(other, s)) for other in BOARDS if other != name)]
    if not new:
        raise Stop("no new board: every %s port here belongs to a board already in use. Is the "
                   "cable in the right socket, and does it carry data?" % USB)
    if len(new) > 1:
        raise Stop("%d new boards are plugged in (%s): leave one"
                   % (len(new), ", ".join(p for p, _s in new)))
    return new[0]


def by_serial(port, serial):
    """The port's name with the serial number in it: it is this board or no
    board, where a ttyACM number is whoever is plugged in next."""
    name = board_tool.stable(port)
    if serial not in name:
        raise Stop("%s has no /dev/serial/by-id name with its serial number" % port)
    return name


def esptool(chip, port, *args, tool="esptool", keep=False):
    """One esptool run on that port and chip alone, shown as it is run."""
    cmd = [sys.executable, "-m", tool, "--chip", chip, "--port", port] + list(args)
    print("+ " + " ".join(cmd), flush=True)
    if not keep:
        if subprocess.call(cmd):
            raise Stop("%s failed" % tool)
        return ""
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise Stop("%s failed:\n%s" % (tool, (p.stdout + p.stderr).strip()[-600:]))
    return p.stdout


def verdict(name, serial, said):
    """Whether what esptool `said` (flash_id, then get_security_info) is `name`."""
    _chip, oldest, mb, _boot = BOARDS[name]
    rev = re.search(r"^Chip is .*\(revision v(\d+)\.(\d+)\)", said, re.M)
    mac = re.search(r"^MAC:\s+(\S+)", said, re.M)
    size = re.search(r"^Detected flash size: (\S+)", said, re.M)
    if not (rev and mac and size):
        raise Stop("esptool did not say its revision, MAC and flash size:\n" + said[-600:])
    if mac.group(1).lower() != serial.lower():
        raise Stop("the chip that answered is not the board on that port")
    if int(rev.group(1)) * 100 + int(rev.group(2)) < oldest:
        raise Stop("its chip is v%s.%s; this board needs v%d.%d or later"
                   % (rev.group(1), rev.group(2), oldest // 100, oldest % 100))
    if size.group(1) != "%dMB" % mb:
        raise Stop("it has %s of flash, not %d MB" % (size.group(1), mb))
    if not re.search(r"^Secure Boot: Disabled", said, re.M) or \
            not re.search(r"^Flash Encryption: Disabled", said, re.M):
        raise Stop("secure boot or flash encryption is not off:\n" + said[-600:])
    print("%s: v%s.%s, %d MB, secure boot and flash encryption off" % (name, *rev.groups(), mb))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backed_up(name, serial):
    """The backup of the board with this serial, proven whole."""
    path = os.path.join(home_of(name, serial), "factory.bin")
    try:
        with open(path + ".json") as f:
            note = json.load(f)
        good = note["serial"] == serial and note["sha256"] == sha256(path)
    except (OSError, ValueError, KeyError):
        raise Stop("no backup of this very board: run `backup` first")
    if not good:
        raise Stop("%s is not the backup that was taken of this board" % path)
    return path


def step_read(name, port, serial):
    out = home_of(name, serial)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "efuse.txt"), "w") as f:
        f.write(esptool(BOARDS[name][0], port, "summary", tool="espefuse", keep=True))
    print("its fuses are written down in %s/efuse.txt" % out)


def step_backup(name, port, serial):
    chip, _oldest, mb, boot = BOARDS[name]
    out = home_of(name, serial)
    path = os.path.join(out, "factory.bin")
    os.makedirs(out, exist_ok=True)
    if os.path.exists(path + ".json"):
        backed_up(name, serial)
        print("there is a backup of this board already, and it is whole: %s" % path)
        return
    twice = [path + ".1", path + ".2"]
    for p in twice:
        esptool(chip, port, "read_flash", "0", hex(mb << 20), p)
    one, two = (sha256(p) for p in twice)
    if one != two or os.path.getsize(twice[0]) != mb << 20:
        raise Stop("the two reads differ: nothing was kept. Try another cable or port")
    with open(twice[0], "rb") as f:
        f.seek(boot)
        if f.read(1) != b"\xe9":
            raise Stop("there is no bootloader at %#x in what was read" % boot)
    os.replace(twice[0], path)
    os.remove(twice[1])
    with open(path + ".json", "w") as f:
        json.dump({"board": name, "serial": serial, "sha256": one}, f, indent=1)
    print("backed up, both reads the same: %s\nsha256 %s" % (path, one))


def step_flash(name, port, serial, image=None):
    chip, _oldest, _mb, boot = BOARDS[name]
    backed_up(name, serial)
    image = image or os.path.join(ROOT, "dist", name, "first_light.bin")
    try:
        with open(image, "rb") as f:
            head = f.read(24)
    except OSError:
        raise Stop("%s is not built: experiments/first_light/build.sh %s" % (image, name))
    want = {"esp32p4": 18, "esp32s3": 9}[chip]
    if len(head) < 24 or head[0] != 0xE9 or struct.unpack_from("<H", head, 12)[0] != want:
        raise Stop("%s is no image for this chip" % image)
    esptool(chip, port, "write_flash", hex(boot), image)
    print("written. No picture? Press the board's reset button once")


def step_restore(name, port, serial):
    esptool(BOARDS[name][0], port, "write_flash", "0", backed_up(name, serial))
    print("it is as it came. Press the board's reset button once")


def step_listen(name, port, serial):
    import serial as pyserial
    print("Ctrl+C ends it", flush=True)
    try:
        while True:
            try:
                with pyserial.Serial(port, 115200, timeout=1) as s:
                    while True:
                        print(s.readline().decode("utf-8", "replace"), end="", flush=True)
            except (pyserial.SerialException, OSError):
                time.sleep(0.3)         # a reset takes its USB port away and brings it back
    except KeyboardInterrupt:
        print()


STEPS = {"read": step_read, "backup": step_backup, "flash": step_flash, "listen": step_listen,
         "restore": step_restore}


def main(argv):
    if len(argv) != 2 or argv[0] not in BOARDS or argv[1] not in STEPS:
        print("first_light.py %s %s" % ("|".join(BOARDS), "|".join(STEPS)), file=sys.stderr)
        return 2
    name, step = argv
    try:
        port, serial = find(name, board_tool.port_table(), board_tool.load_identities())
        board_tool.refuse_if_held(port)
        port = by_serial(port, serial)
        print("the new board is on %s" % port)
        chip = BOARDS[name][0]
        if step != "listen":            # it writes nothing, and asking would restart the board
            verdict(name, serial, esptool(chip, port, "flash_id", keep=True)
                    + esptool(chip, port, "get_security_info", keep=True))
        STEPS[step](name, port, serial)
    except (Stop, board_tool.BoardError) as e:
        print("STOPPED: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
