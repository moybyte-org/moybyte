# Map (grep -n a name to jump there):
#   Trial.settle      a boot's: the card's three images put in order
#   Trial.stage       `update try`: checked, armed, handed to the installer
#   Trial.pick        the running image's signed copy on the card
#   Trial.keep        `update keep`
#   Trial.back        `update back`
#   Trial.words       what the screens say while a trial runs
"""An OS image tried from afar, on a board that updates through the installer
(moy_ota.h, THE INSTALLER). A computer puts a signed image and its manifest on
the card as `update/try.*`, `update try` checks them and hands them to the
installer, and the new image runs on trial until `update keep`
(native/moy_kernel/moy_trial.h: the record, the clock, going back).

THE CARD holds three images, each a `.bin` and its signed `.json`:

    new    the one the installer writes next; its .json arrives last, so a
           manifest there always names a whole image
    cur    the one that runs
    old    the one before it: what the installer writes back

The installer renames cur to old and new to cur once the slot is written, and
renames nothing when it writes `old` back. So this module holds one rule, that
`cur` is the image that runs, and puts it right in two places:

  - a trial's start finishes the renaming a power cut stopped (`_finish`);
  - after going back, and before a new trial, the copy of the running image is
    found by what it holds and not by its name, and made `cur` again (`pick`,
    `_make_cur`): else the bad image, still named `cur`, would be saved as the
    one to go back to.

An image knows itself on the card by the ELF hash in its app description
(ELF_AT); that a copy is whole and signed is its manifest's sha256 and
signature, which `stage` checks before anything is armed. Each step is one
rename or one remove, and every order here can be stopped after any of them and
run again (tests/test_ota_trial.py cuts the power at each)."""

import moy_net

ON, BACK = 2, 3                 # moy_trial.h's phases, the two with work here
UNINSTALLED = 3                 # ... and its why, for a trial no boot of which ever ran
PHASES = ("none", "armed", "on", "back", "kept", "other", "on")
WHY = ("it did not stay up", "nobody kept it in time",
       "it needs the store in another format: it goes on by cable",
       "it was not installed", "it was sent back")
ASKED = 4
APP_DESC_AT = 32                # after the image's header and its first segment's
APP_DESC_MAGIC = b"\x32\x54\xcd\xab"
ELF_AT = APP_DESC_AT + 144      # esp_app_desc_t's app_elf_sha256
PIECE = 32768
SPARE = 1 << 20                 # what an install leaves free on the card
STEMS = ("cur", "old", "was")   # where the running image's copy may be; `was`: just sent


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


class Trial:
    dir = "/sd/update"          # moy_ota.CARD_BIN's: the installer's own, on the card

    def __init__(self, updater, kernel=None, files=None):
        if kernel is None:
            import moy_kernel as kernel
        if files is None:
            import os as files
        self._u = updater
        self._k = kernel
        self._os = files
        self._open = getattr(files, "open_file", open)
        self._elf = None
        self.live = kernel.trial()[0] == ON     # this boot's image is on trial, not kept yet
        self.old = True         # the card has the image to go back to, as far as its names say

    # -- the card -----------------------------------------------------------------

    def _path(self, name):
        return self.dir + "/" + name

    def _gone(self, name):
        try:
            self._os.remove(self._path(name))
        except OSError:
            pass

    def _move(self, a, b):
        """`a` renamed `b`, whose own file goes first (FAT renames onto none)."""
        self._gone(b)
        self._os.rename(self._path(a), self._path(b))

    def _has(self, name):
        try:
            self._os.stat(self._path(name))
            return True
        except OSError:
            return False

    def _read(self, name):
        try:
            f = self._open(self._path(name), "rb")
        except OSError:
            return None
        try:
            return f.read()
        finally:
            f.close()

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

    def elf(self):
        """The running image's ELF hash."""
        if self._elf is None:
            import esp32

            head = bytearray(ELF_AT - APP_DESC_AT + 32)
            esp32.Partition(esp32.Partition.RUNNING).readblocks(0, head, APP_DESC_AT)
            self._elf = bytes(head[-32:])
        return self._elf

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

        raw = self._read(name)
        if raw is None:
            return None, "there is no update/%s on the card" % name
        try:
            text = raw.decode()
            why = moy_net.ota_judge(text, self._u.board(), True, self._u.keys())
            m = None if why else json.loads(text)
        except ValueError:
            why = "its manifest does not read"
        return (None, why) if why else (m, None)

    # -- in order -------------------------------------------------------------------

    def settle(self):
        """The boot's: a trial finishes the installer's renaming, and an image
        that is back takes its own name again. Neither may cost a boot."""
        phase = self._k.trial()[0]
        if phase not in (ON, BACK):
            return
        try:
            self._u._with_sd(self._finish if phase == ON else self._tidy)
        except OSError as exc:
            print("Moybyte trial: the card's images are not in order: %s" % exc)
        if phase == ON:
            self._look()

    def _look(self):
        """Whether the previous image and its manifest are there: two power
        cuts in the installer's renaming can cost it, and the screens say so
        from the start, not once the time is up."""
        def go():
            elf = self._elf_of("old")
            return elf is not None and elf != self.elf() and self._has("old.json")
        try:
            self.old = self._u._with_sd(go)
        except OSError:
            self.old = False

    def _finish(self):
        """cur to old and new to cur, from wherever the installer stopped. The
        new manifest steps aside first: an installer that finds none leaves
        the card alone, where one that found it would rename over the pieces."""
        me = self.elf()
        cur = self._elf_of("cur")
        if self._elf_of("new") == me or cur == me:
            if self._has("new.json"):
                self._move("new.json", "now.json")
        if not self._has("now.json"):
            return
        if self._has("cur.json"):           # still the previous image's
            if cur is not None and cur != me:
                self._move("cur.bin", "old.bin")
            self._move("cur.json", "old.json")
        if self._has("new.bin"):
            self._move("new.bin", "cur.bin")
        self._move("now.json", "cur.json")

    def _tidy(self):
        """After going back: an image that was never installed is staged no
        more, nor half of one, and the running image's copy is `cur`."""
        me = self.elf()
        new = self._elf_of("new")
        if new is None or (new != me and (self._has("now.json")
                                          or self._k.trial()[1] == UNINSTALLED)):
            self._gone("new.json")
            self._gone("new.bin")
            self._gone("now.json")
        if self._elf_of("cur") != me or not self._has("cur.json"):
            got = _run(self.pick())
            if got is not None:
                self._make_cur(got[0], got[1])

    def _make_cur(self, image, manifest):
        if manifest != "cur":
            self._gone("cur.json")
        if image != "cur":
            self._move(image + ".bin", "cur.bin")
        if manifest != "cur":
            self._move(manifest + ".json", "cur.json")

    def pick(self):
        """A generator answering (image, manifest, sha256, size): the stems
        that hold the running image whole and its signed manifest; None where
        the card has no such copy."""
        me = self.elf()
        for image in STEMS:
            if self._u._with_sd(lambda: self._elf_of(image)) != me:
                continue
            got = yield from self._hash(image)
            if got is None:
                continue
            for manifest in STEMS:
                m, _why = self._u._with_sd(lambda: self._manifest(manifest + ".json"))
                if m and m.get("sha256") == _hex(got[0]) and m.get("size") == got[1]:
                    return (image, manifest) + got
        return None

    # -- the three verbs --------------------------------------------------------------

    def _cannot(self, m):
        """Why this manifest's image is no trial's, or None."""
        table = moy_net.ota_layout()
        if not table or m.get("layout") != table:
            return "it needs another partition table: it goes on by cable"
        blk = m.get("installer")
        if blk and not moy_net.ota_installer_current(int(blk.get("size") or 0),
                                                     (blk.get("sha256") or "").lower()):
            return "it brings another installer: it goes on by cable, or from Settings, Updates"
        c6 = m.get("c6")
        if c6 and (moy_net.ota_c6_version() or 0) < int(c6.get("version") or 0):
            return "it brings newer radio firmware: that goes on first, from Settings, Updates"
        return None

    def free(self):
        def go():
            s = self._os.statvfs(self.dir)
            return s[0] * s[3]
        try:
            return self._u._with_sd(go)
        except OSError:
            return -1

    def stage(self):
        """`update try`: a generator answering None once the next restart is the
        installer's, or why nothing was changed."""
        u, sd = self._u, self._u._with_sd
        if self._k.trial()[0] == ON:
            return "a version is on trial already: `update keep` or `update back` first"
        if not u.installer() & 1:
            return "this console's installer reads no card"
        if not u.confirmed:
            return "the version that runs has not settled yet: again in a minute"
        if not u._card_in():
            return "the card is out, or its store is not the one in use"
        m, why = sd(lambda: self._manifest("try.json"))
        why = why or self._cannot(m)
        if why:
            return why
        elf = sd(lambda: self._elf_of("try"))
        if elf is None:
            return "update/try.bin is no image of an OS"
        if elf == self.elf():
            return "that version runs already"
        got = yield from self._hash("try")
        if got is None or _hex(got[0]) != m.get("sha256") or got[1] != m.get("size"):
            return "update/try.bin is not the image its manifest names: send it again"
        if self.free() < SPARE:
            return "the card is full"
        cur = yield from self.pick()
        if cur is None:
            return ("the card has no signed copy of the version that runs, so nothing could be put "
                    "back: send it as update/was.bin and update/was.json")
        try:
            sd(lambda: self._stage(cur, elf))
        except OSError as exc:
            return "the card or the board's memory did not take it: %s" % exc
        return None

    def _stage(self, cur, elf):
        self._gone("new.json")
        self._make_cur(cur[0], cur[1])
        self._move("try.bin", "new.bin")
        self._k.trial_arm(elf, cur[2], cur[3])
        try:
            self._move("try.json", "new.json")
            moy_net.ota_installer_boot(None)
        except OSError:
            self._gone("new.json")
            self._k.trial_arm()
            raise

    def keep(self):
        """`update keep`: None, or why not."""
        if self._k.trial()[0] != ON:
            return "no version is on trial"
        try:
            self._k.trial_keep()
        except OSError as exc:
            return "the board's memory did not take it: %s" % exc
        self._u.confirmed = True
        self.live = False
        return None

    def back(self):
        """`update back`: a generator that ends in a restart into the
        installer, which writes the previous image back; or answers why not.
        Where the card lost that image, it is taken from `was.*`, just sent."""
        sd = self._u._with_sd
        if self._k.trial()[0] != ON:
            return "no version is on trial"
        got = yield from self._hash("was")
        if got is not None:
            m, why = sd(lambda: self._manifest("was.json"))
            if why is None and (m.get("sha256") != _hex(got[0]) or m.get("size") != got[1]):
                why = "update/was.bin is not the image its manifest names: send it again"
            if why:
                return why
            try:
                sd(self._was_is_old)
            except OSError as exc:
                return "the card did not take it: %s" % exc
        try:
            self._k.trial_end(ASKED)
        except OSError:
            pass
        sd(self._look)
        return ("the card has no whole copy of the version before this one: send its signed pair as "
                "update/was.bin and update/was.json")

    def _was_is_old(self):
        self._gone("old.json")
        self._move("was.bin", "old.bin")
        self._move("was.json", "old.json")

    def left(self):
        """The minutes until the old version is put back; 0 where it cannot be."""
        t = self._k.trial()
        return 0 if t[7] or not self.old else max(1, (t[4] - t[3] + 59) // 60)

    def words(self):
        """What Settings and the update screen say while a trial runs, or None."""
        if not self.live:
            return None
        n = self.left()
        if n == 0:
            return "New version, not confirmed: the old one cannot be put back"
        return "New version on trial, back to the old one in %d minute%s" % (n, "" if n == 1 else "s")

    def status(self):
        """`update status`: a sentence, and one line of `key=value` for the
        computer (tools/board_update.py)."""
        phase, why, starts, s, limit, spent, of, held = self._k.trial()
        name = PHASES[phase]
        if phase == ON:
            self._look()
            said = "%s. Start %d, %d of the %d its restarts may cost; %d of %d minutes used." % (
                self.words(), starts, spent, of, min(s, limit) // 60, limit // 60)
            if self.left() == 0:
                said += (" It runs on until it is kept (`update keep`), or the old version is sent again "
                         "and put back (`update back`).")
        elif phase == BACK:
            said = "The last trial is over, the version before it runs: %s." % WHY[why]
        elif name == "kept":
            said = "The last version tried was kept."
        else:
            said = "No version is on trial."
        me = self.elf()
        copy = "none"
        for stem in STEMS:
            if self._u._with_sd(lambda: self._elf_of(stem)) == me:
                copy = stem
                break
        return "%s\nUPDATE trial=%s why=%d starts=%d spent=%d/%d s=%d/%d held=%d old=%d elf=%s copy=%s free=%d label=%s\n" % (
            said, name, why, starts, spent, of, s, limit, 1 if held else 0, 1 if self.old else 0, _hex(me)[:16], copy,
            self.free(), self._u.version_label().replace(" ", "_"))
