# Map (grep -n a name to jump there):
#   CardImages.tidy    after an update that went back, `cur` is the image that runs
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
PIECE = 8192
STEMS = ("old", "cur")


class CardImages:
    dir = "/sd/update"          # moy_ota.CARD_BIN's: the installer's own, on the card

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
        """(sha256 in hex, size) of `stem`.bin, read whole."""
        import hashlib
        from binascii import hexlify

        h, n, buf = hashlib.sha256(), 0, bytearray(PIECE)
        f = self._open(self._path(stem + ".bin"), "rb")
        try:
            while True:
                got = f.readinto(buf)
                if not got:
                    return hexlify(h.digest()).decode(), n
                h.update(memoryview(buf)[:got])
                n += got
        finally:
            f.close()

    def _names(self, manifest, sha, size):
        """Whether `manifest`.json is signed, this board's, and names those bytes."""
        import json

        try:
            f = self._open(self._path(manifest + ".json"), "rb")
        except OSError:
            return False
        try:
            text = f.read().decode()
            m = json.loads(text)
        except ValueError:
            return False
        finally:
            f.close()
        return (moy_net.ota_judge(text, self._u.board(), True, self._u.keys()) is None
                and m.get("sha256") == sha and m.get("size") == size)

    def tidy(self):
        """The running image's copy named `cur`, where the card has one."""
        try:
            self._u._with_sd(self._tidy)
        except OSError as exc:
            print("Moybyte update: the card's images are not in order: %s" % exc)

    def _tidy(self):
        me = self.elf()
        if self._elf_of("cur") == me and self._has("cur.json"):
            return
        for image in STEMS:
            if self._elf_of(image) == me:
                sha, size = self._hash(image)
                for manifest in STEMS:
                    if self._names(manifest, sha, size):
                        self._make_cur(image, manifest)
                        return

    def _make_cur(self, image, manifest):
        if manifest != "cur":
            self._gone("cur.json")
        if image != "cur":
            self._gone("cur.bin")
        for stem, ext in ((manifest, ".json"), (image, ".bin")):
            if stem != "cur":
                self._os.rename(self._path(stem + ext), self._path("cur" + ext))
