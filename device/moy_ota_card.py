# Map (grep -n a name to jump there):
#   CardImages.tidy    after an update that went back, `cur` is the image that runs
#   CardImages.pick    the running image's signed copy on the card
"""The OS images an installer's console keeps on its card (native/moy_installer),
each a `.bin` and its signed `.json` in `update/`:

    new    the one the installer writes next
    cur    the one that runs
    old    the one before it: what the installer writes back when cur fails

An install renames cur to old and new to cur, and an installer that wrote `old`
back names it cur. One built before that renames nothing there, so the image
that failed is still called `cur`, and the next update would keep it as the one
to go back to. The boot that finds
the update went back (moy_ota_health.py, boot_check) therefore finds the
running image's copy by what it holds and names it `cur` (`tidy`).

An image knows itself by the ELF hash in its app description (ELF_AT); that a
copy is whole and signed is its manifest's sha256 and signature. The manifest
is renamed before the image, and every step is one rename or one remove, so a
power cut after any of them leaves what the next start finishes."""

import moy_net

APP_DESC_AT = 32                # after the image's header and its first segment's
APP_DESC_MAGIC = b"\x32\x54\xcd\xab"
ELF_AT = APP_DESC_AT + 144      # esp_app_desc_t's app_elf_sha256
PIECE = 32768


def _hex(b):
    from binascii import hexlify

    return hexlify(bytes(b)).decode()


def _run(gen):
    """A generator run to its answer, nothing else going on."""
    try:
        while True:
            next(gen)
    except StopIteration as e:
        return e.value


class CardImages:
    dir = "/sd/update"          # moy_ota.CARD_BIN's: the installer's own, on the card
    stems = ("cur", "old")      # where the running image's copy may be

    def __init__(self, updater, files=None):
        if files is None:
            import os as files
        self._u = updater
        self._os = files
        self._open = getattr(files, "open_file", open)
        self._elf = None

    def _path(self, name):
        return self.dir + "/" + name

    def _has(self, name):
        try:
            self._os.stat(self._path(name))
            return True
        except OSError:
            return False

    def _gone(self, name):
        try:
            self._os.remove(self._path(name))
        except OSError:
            pass

    def _move(self, a, b):
        """`a` renamed `b`, whose own file goes first (FAT renames onto none)."""
        self._gone(b)
        self._os.rename(self._path(a), self._path(b))

    def elf(self):
        """The running image's ELF hash."""
        if self._elf is None:
            import esp32

            head = bytearray(ELF_AT - APP_DESC_AT + 32)
            esp32.Partition(esp32.Partition.RUNNING).readblocks(0, head, APP_DESC_AT)
            self._elf = bytes(head[-32:])
        return self._elf

    def _elf_of(self, stem):
        """The ELF hash the image `stem`.bin carries, or None."""
        try:
            f = self._open(self._path(stem + ".bin"), "rb")
        except OSError:
            return None
        try:
            f.seek(APP_DESC_AT)
            head = f.read(ELF_AT - APP_DESC_AT + 32)
        except OSError:
            return None
        finally:
            f.close()
        if len(head) != ELF_AT - APP_DESC_AT + 32 or head[:4] != APP_DESC_MAGIC:
            return None
        return head[-32:]

    def _hash(self, stem):
        """A generator over `stem`.bin's pieces, answering (sha256, size), or
        None where it does not read."""
        import hashlib

        h, n, buf = hashlib.sha256(), 0, bytearray(PIECE)

        def piece(at):
            f = self._open(self._path(stem + ".bin"), "rb")
            try:
                f.seek(at)
                return f.readinto(buf)
            finally:
                f.close()

        while True:
            try:
                got = self._u._with_sd(lambda: piece(n))
            except OSError:
                return None
            if not got:
                return h.digest(), n
            h.update(memoryview(buf)[:got])
            n += got
            yield True

    def _manifest(self, name):
        """(the manifest `name` as a dict, None), or (None, why it is refused):
        signed, and this board's, as the installer asks."""
        import json

        try:
            f = self._open(self._path(name), "rb")
        except OSError:
            return None, "there is no update/%s on the card" % name
        try:
            raw = f.read()
        finally:
            f.close()
        try:
            text = raw.decode()
            why = moy_net.ota_judge(text, self._u.board(), True, self._u.keys())
            m = None if why else json.loads(text)
        except ValueError:
            why = "its manifest does not read"
        return (None, why) if why else (m, None)

    def pick(self):
        """A generator answering (image, manifest, sha256, size): the stems
        that hold the running image whole and its signed manifest; None where
        the card has no such copy."""
        me = self.elf()
        for image in self.stems:
            if self._u._with_sd(lambda: self._elf_of(image)) != me:
                continue
            got = yield from self._hash(image)
            if got is None:
                continue
            for manifest in self.stems:
                m, _why = self._u._with_sd(lambda: self._manifest(manifest + ".json"))
                if m and m.get("sha256") == _hex(got[0]) and m.get("size") == got[1]:
                    return (image, manifest) + got
        return None

    def tidy(self):
        """The running image's copy named `cur`, where the card has one."""
        try:
            self._u._with_sd(self._tidy)
        except OSError as exc:
            print("Moybyte update: the card's images are not in order: %s" % exc)

    def _tidy(self):
        if self._elf_of("cur") == self.elf() and self._has("cur.json"):
            return
        got = _run(self.pick())
        if got is not None:
            self._make_cur(got[0], got[1])

    def _make_cur(self, image, manifest):
        if manifest != "cur":
            self._gone("cur.json")
        if image != "cur":
            self._gone("cur.bin")
        if manifest != "cur":
            self._move(manifest + ".json", "cur.json")
        if image != "cur":
            self._move(image + ".bin", "cur.bin")
