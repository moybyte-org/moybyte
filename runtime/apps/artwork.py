# Map (grep -n a name to jump there):
#   picture_size                  a drawing's (w, h) from its blob's head
#   read_cover                    a drawing streamed into a w x h screen, by rows
#   colour_name                   a MOY64 colour's number and name, as Paint says it
#   ArtworkService                Paint's document model and the wallpaper copy
#   ArtworkService.load           the open drawing as (w, h, index bytes)
#   ArtworkService.save           persist the canvas to its named drawing
#   ArtworkService.set_wallpaper  a drawing as the desktop wallpaper
#   ArtworkService.attach         copy a drawing into a cart
"""Paint's document model: a drawing, the open picture and its copies.

PaintDocument (runtime/toolkit/paint_doc.py) holds one drawing's indices and
the marks that change them; ArtworkService, which Paint builds over its own roles, owns the open picture
(persisting it) and the wallpaper copy (the ``Wallpaper`` slot). Publishing a
drawing through the slot (copied into the theme as its picture,
docs/theme_and_shell_2026-11.md §3.9) or into a project as ``images/bg.moyimg`` is
runtime/apps/picture_copies.py's, which Files and My Art use too. The app is
runtime/apps/paint_app.py; the drawings' page is runtime/apps/myart_app.py.

Drawings are USER FILES (#108): named ``files/Pictures/*.moyimg`` items in the
store, auto-named (naming is never a gate), browsed by My Art and Files, and
autosaved. Publishing is copy-on-use everywhere: Use as wallpaper and Put in a
game copy the named file's pixels at that moment (editing the drawing
afterwards changes nothing until it is sent again -- the photo-roll model).

A desk board's drawings are 1024 x 600, a handheld's 320 x 240 (owner,
2026-10-21). A handheld opens a 1024 x 600 drawing to look at, never to draw
on, and reads it a row at a time (`read_cover`) into a screen of the size it
shows, so no whole raster of it is ever held on the small boards.

The Player hands the service only to the shipped Paint cart, by its identity
(``is_paint_app``). Ordinary kid cartridges keep the frozen cart API unchanged
and cannot reach the store through this object.
"""

import open_guard
from moy_store_base import builtin_name, COVER_FILE
from file_widgets import Bitmap
from app_context import NO_STORE
from picture_copies import PictureCopies, DESK_W, DESK_H, PAPER

try:
    import moy_gfx as _gfx
except ImportError:  # pragma: no cover - host: the kernel through its binding
    from runtime import gfx_binding as _gfx

try:
    import io as _io
except ImportError:  # pragma: no cover - every tier has io
    import uio as _io

try:
    import moy_ufiles as _uf
except ImportError:  # pragma: no cover - a board without the layer
    _uf = None


# A cart's cover is this square, always (SPEC.md 3.6).
COVER_SIDE = 128
PAINT = "paint"                 # Paint's hold on its picture (open_guard.py)

# MOY64's base sixteen by the names Paint says them in ("12 · Blue").
_NAMES = ("Black", "Dark blue", "Dark purple", "Dark green", "Brown", "Dark grey",
          "Light grey", "White", "Red", "Orange", "Yellow", "Green", "Blue", "Indigo",
          "Pink", "Peach")


def colour_name(c, dot=" · "):
    """Colour `c`'s number and, for the base sixteen, its name: "12 · Blue"."""
    c = int(c) & 63
    return str(c) + dot + _NAMES[c] if c < len(_NAMES) else str(c)


def _number(text, key):
    """The number `key` names in a piece of a blob's JSON, 0 where it names none."""
    i = text.find(key)
    if i < 0:
        return 0
    i = text.find(":", i) + 1
    while i < len(text) and text[i] == " ":
        i += 1
    j = i
    while j < len(text) and "0" <= text[j] <= "9":
        j += 1
    return int(text[i:j] or 0)


def picture_size(blob):
    """A drawing's (w, h) from the two ends of its blob (its data is between
    them), without decoding it; None when the blob is not a picture's."""
    if not blob:
        return None
    ends = [blob[:160], blob[-160:]]
    if not isinstance(blob, str):
        ends = [str(bytes(t), "utf-8", "ignore") for t in ends]
    w, h = [_number(ends[0], k) or _number(ends[1], k) for k in ('"w"', '"h"')]
    return (w, h) if w > 0 and h > 0 else None


def read_cover(blob, dst, dw, dh):
    """Drawing `blob` read into `dst` (dw * dh indices) a row at a time,
    cropped about its centre to dw:dh and sampled nearest -- the picture
    decoder the backdrop reads with (native/moy_store/moy_img.h,
    `moy_ufiles.cover_image`), so a 1024 x 600 drawing never stands
    whole in memory. Its (w, h), or None when it is not a picture."""
    if not blob or _uf is None:
        return None
    raw = blob.encode() if isinstance(blob, str) else blob
    f = _io.BytesIO(raw)
    return _uf.cover_image(f, dst, dw, dh, DESK_W, DESK_H)


class ArtworkService:
    """Paint's DOCUMENT model: the open picture, its load and save, and the
    wallpaper copy (the Wallpaper slot), which a pick copies into the theme. Paint builds it
    over Paint's own context and keeps it as `PaintAppLayer.service`, which
    is how the console reaches it; the copy-on-use verbs are Paint's
    `PictureCopies` (runtime/apps/picture_copies.py), over the same roles. The open
    picture lives in Paint's prefs, whose namespace is "paint" (`paint_doc` has
    been the key in real cards' system/settings since #108), which the `artwork`
    role's C rows read for every other app."""

    # The largest document Paint holds -- and it is Paint's OWN largest, the
    # desk boards' 1024 x 600 drawing, not a number picked for the gate below.
    # Smaller pictures are editable at every size, because PaintDocument.load
    # re-sizes to what it is given. So "Too big to edit" is about a picture
    # bigger than anything this system makes. A handheld never decodes one
    # larger than its own drawings: it views it (`peek`, `read_cover`).
    MAX_W = DESK_W
    MAX_H = DESK_H
    PAINT_TITLE = "Paint"

    def __init__(self, ctx):
        self.ctx = ctx
        self._files = ctx.files
        self._carts = ctx.carts
        self._wall = ctx.wallpaper
        self._prefs = ctx.prefs
        self._notify = ctx.notify
        self.copies = PictureCopies(ctx)
        self.last_error = ""
        self._thumb_bitmap = None
        self._thumb_key = None
        # The copy's generation (the wallpaper role's save_copy bumps it, from
        # any app): the decode above is the copy of the generation last seen.
        self._copy_gen = getattr(ctx, "copy_gen", None)
        self._copy_seen = None
        self._read_only = False        # the open picture is show-only
        self._why = ""
        self.on_leave = None           # called before the pointer moves to another picture
        self.moves = 0                 # counts the pointer's sets: a frame compares one int

    def _ready(self):
        return self._files.ready()

    @classmethod
    def is_paint_app(cls, cart):
        """True only for the shipped Paint identity, not a renamed/copied cart."""
        if (not cart or cart.get("title") != cls.PAINT_TITLE
                or "artwork" not in (cart.get("permissions") or ())):
            return False
        path = cart.get("path")
        if not path:                 # embedded fallback cart (no writable store)
            return int(cart.get("version", 0)) >= 1
        return builtin_name(path) == "moybyte.paint.moy"

    def available(self):
        return self._ready()

    # -- the open document (a named files item) -------------------------------
    #
    # The doc pointer is a `(kind, name)` PAIR, because a picture is not only a
    # drawing: a cart's own images (`images/<name>.moyimg`, #108) and its cover
    # (`cover.png`, SPEC.md 3.6) open here too, on the project kind
    # (`moy_carts.PROJECT_KIND`), and are written back to the cart's folder
    # rather than into the gallery. `drawings` is the default and the only kind
    # the auto-naming, trash and copy-on-use verbs know -- a project image was
    # NAMED by the format, so there is nothing to auto-name.
    #
    # THE COVER is a 128 x 128 canvas in the console palette, saved as an
    # indexed cover.png. A cover in direct colour opens with each pixel mapped
    # to its nearest palette colour, and is rewritten only once the kid draws
    # on it -- opening and leaving writes nothing. A cover.png outside the
    # profile (or one that does not decode) opens as a BLANK 128 x 128 cover,
    # editable, that replaces the bad file the first time it is saved.

    DRAWINGS = "drawings"

    def doc_name(self):
        """The open picture's file name, or None before the first save."""
        return self._prefs.get("doc")

    def doc_kind(self):
        """The files kind the open picture lives in ("drawings" by default; a
        `project:<folder>` kind for a cart's own image)."""
        return self._prefs.get("doc_kind") or self.DRAWINGS

    def editable(self):
        """False while the open picture is one Paint can SHOW but not change --
        a shape it has no editor for. Never a refusal to open: a picture always
        opens somewhere a kid can look at it."""
        return not self._read_only

    def why_read_only(self):
        return self._why

    def _cover_doc(self):
        """True while the open picture is a cart's cover.png."""
        return self.doc_kind() != self.DRAWINGS and self.doc_name() == COVER_FILE

    def _open_drawing(self):
        """The open picture's name IF it is a gallery drawing, else None. The
        copy-on-use verbs (WALL / GAME) are about the gallery: a cart's own
        image was never copied FROM anywhere, so it is not a source."""
        return self.doc_name() if self.doc_kind() == self.DRAWINGS else None

    def _set_doc_name(self, name, kind=None):
        self.moves += 1
        prefs = self._prefs
        kind = kind or self.DRAWINGS
        if prefs.get("doc_kind") != (None if kind == self.DRAWINGS else kind):
            if kind == self.DRAWINGS:
                prefs.clear("doc_kind")
            else:
                prefs.set("doc_kind", kind)
        if prefs.get("doc") == name:
            return
        if name is None:
            prefs.clear("doc")
        else:
            prefs.set("doc", name)

    def open_named(self, name, kind=None):
        """Point Paint at another picture (Files' and My Art's Open, and the
        cart-image door). The next load() reads it; `on_leave`, where Paint
        set it, writes the open one first."""
        if self.on_leave is not None and (kind or self.DRAWINGS, name) != \
                (self.doc_kind(), self.doc_name()):
            self.on_leave()
        self._set_doc_name(name, kind)
        self._read_only = False
        self._why = ""

    @staticmethod
    def let_go():
        """Paint closed: the page a console serves may change the picture."""
        open_guard.drop(PAINT)

    def peek(self):
        """The open picture as its file: (w, h, blob) of a gallery drawing,
        read but not decoded -- what a handheld views a desk's drawing from
        -- or None for no drawing, a cart's own image or one that is not a
        picture. Resolves the doc pointer as `load` does."""
        if self.doc_kind() != self.DRAWINGS:
            return None
        files = self._files
        name = self.doc_name()
        if not name:
            names, err = files.list(self.DRAWINGS)
            if err is not None or not names:
                return None
            name = names[0]
        blob, err = files.load(self.DRAWINGS, name)
        if err is not None or not blob:
            return None
        size = picture_size(blob)
        if size is None:
            return None
        self._set_doc_name(name, self.DRAWINGS)
        return (size[0], size[1], blob)

    def load(self, into=None):
        """Return ``(w, h, index_bytes)`` for the open picture, or ``None``.
        `into(w, h)`, where given, answers the buffer a gallery drawing is
        read straight into, row by row (`read_cover` at its own size), and
        the third item is that buffer: a desk drawing never stands whole on
        the gc heap on its way to the document.
        Resolves the doc pointer (running the one-shot #108 migration first):
        no pointer -> the newest drawing; an empty kind -> fresh canvas; a
        pointer at a since-deleted file -> a fresh canvas under that name.

        A picture Paint cannot EDIT still loads -- it comes back read-only with
        a reason, and only a blob that will not decode at all comes back None.
        A cart's own image is asked for by name and never falls back to the
        gallery: there is exactly one file behind that door."""
        files = self._files
        kind = self.doc_kind()
        self._read_only = False
        self._why = ""

        name = self.doc_name()
        blob, err = None, None
        if kind == self.DRAWINGS and not name:
            names, err = files.list(kind)
            name = names[0] if names else None
        if name is not None and err is None:
            blob, err = files.load(kind, name)
        if err is not None:      # a bad/missing drawing is non-fatal
            if err is not NO_STORE:
                self.last_error = str(err)
            return None
        if name is not None:
            self._set_doc_name(name, kind)
            why = open_guard.hold(PAINT, kind, name)
            if why is not None:
                self._read_only = True
                self._why = why
        if self._cover_doc():
            got = files.decode_cover(blob)
            if got is None:
                got = (COVER_SIDE, COVER_SIDE,
                       bytes((PAPER,)) * (COVER_SIDE * COVER_SIDE))
            return got
        size = picture_size(blob) if into is not None else None
        if size is not None and size[0] <= self.MAX_W and size[1] <= self.MAX_H:
            pix = into(size[0], size[1])
            try:
                if read_cover(blob, pix, size[0], size[1]) == size:
                    return (size[0], size[1], pix)
            except MemoryError:
                raise
            except Exception:  # noqa: BLE001 -- the decoder below says what it is
                pass
            _gfx.ifill(pix, size[0], size[1], 0, 0, size[0], size[1], PAPER)
        got = files.decode_image(blob)
        if got is None:
            if blob:
                self._read_only = True
                self._why = "Can't read this picture"
        elif got[0] > self.MAX_W or got[1] > self.MAX_H:
            # Bigger than Paint's largest document. It still OPENS -- refusing a
            # picture outright is what "no editor for this" was, and a kid with a
            # picture they cannot look at learns nothing.
            self._read_only = True
            self._why = "Too big to edit"
        return got

    def save(self, indices, width=320, height=240):
        """Persist Paint's canvas to its named drawing file (auto-naming a
        first save). Publishing is copy-on-use: saving never touches the
        wallpaper or any project copy (#108)."""
        if not self._ready():
            self.last_error = "Storage is off"
            return False
        if self._read_only:
            self.last_error = self._why or "Only to look at"
            return False
        if open_guard.deleted(PAINT):
            self.last_error = "Its game was deleted"
            return False
        w = int(width)
        h = int(height)
        if w <= 0 or h <= 0 or w > self.MAX_W or h > self.MAX_H:
            self.last_error = "Can't save this size"
            return False
        files = self._files
        kind = self.doc_kind()
        if self._cover_doc():
            if w != COVER_SIDE or h != COVER_SIDE:
                self.last_error = "Can't save this size"
                return False
            blob = files.encode_cover(indices)
        else:
            blob = files.encode_image(w, h, indices)
        # A cart's own image keeps its name: the FORMAT chose it, and an
        # auto-name would write a file the cart does not look for.
        got, err = self.doc_name(), None
        if not got:
            got, err = files.new_name(kind)
        if err is None:
            _v, err = files.save(kind, got, blob)
        if err is not None:      # surface failure in the app
            self.last_error = str(err)
            return False
        self._set_doc_name(got, kind)
        self.last_error = ""
        self._notify.award("first_paint")
        return True

    def new_doc(self, width, height):
        """Start a fresh auto-named drawing (the old one keeps its file). The
        name is assigned now but written only by the first save, so an
        untouched new canvas never litters the gallery."""
        if not self._ready():
            self._set_doc_name(None)
            return None
        name, err = self._files.new_name(self.DRAWINGS)
        if err is not None:
            self.last_error = str(err)
            return None
        # NEW always lands in the gallery, so it also LEAVES a cart's image --
        # a fresh canvas is not a new cover.
        self._set_doc_name(name, self.DRAWINGS)
        self._read_only = False
        self._why = ""
        open_guard.hold(PAINT, self.DRAWINGS, name)
        return name

    # -- the wallpaper copy (#108 copy-on-set) --------------------------------
    #
    # The artwork.moyimg sibling is the WALLPAPER COPY: set_wallpaper snapshots
    # a named drawing into it (and into My Art's images/bg for the launcher
    # shelf), and picking My Art copies it into the theme as its picture
    # (`Appearance.change`). Editing the drawing afterwards changes nothing
    # until it is set again -- so deleting/renaming drawings can never break
    # the desktop.

    def sync_wallpaper(self):
        """Restore ``My Art/bg`` from the re-seed-proof wallpaper-copy file."""
        if not self._ready():
            return False
        wall = self.copies.wall_cart()
        if wall is None or not wall.get("path"):
            return False
        blob, err = self._wall.load_copy()
        if err is not None:
            self.last_error = str(err)
            return False
        if not blob:
            return False
        images, err = self._carts.images(wall)
        if err is None and (images or {}).get("bg") != blob:
            _v, err = self._carts.save_image(wall, "bg", blob)
        if err is not None:
            self.last_error = str(err)
            return False
        return True

    def set_wallpaper(self, name=None):
        """Copy the named drawing (default: the open one) into the wallpaper
        slot and make it the theme's picture."""
        ok = self.copies.set_wallpaper(name or self._open_drawing())
        self.last_error = self.copies.last_error
        self._copy_check()
        return ok

    def copy_changed(self):
        """The wallpaper copy was written (the wallpaper role's `save_copy`,
        from any app, which moves the copy's generation): the thumbnail goes,
        read again at the next ask."""
        self._thumb_bitmap = None
        self._thumb_key = None

    def _copy_check(self):
        """Drop the thumbnail when the copy's generation moved since it was
        read."""
        cg = self._copy_gen
        if cg is not None:
            gen = cg()
            if gen != self._copy_seen:
                if self._copy_seen is not None:
                    self.copy_changed()
                self._copy_seen = gen

    def thumbnail(self, width, height):
        """The wallpaper copy at `width` x `height` for the visual Appearance
        picker, read a row at a time from the copy (`read_cover`) and kept
        until the copy changes; None with no copy."""
        self._copy_check()
        w = max(1, int(width))
        h = max(1, int(height))
        key = (w, h)
        if self._thumb_key == key:
            return self._thumb_bitmap
        bmp = None
        if self._ready():
            blob, err = self._wall.load_copy()
            if err is not None:
                self.last_error = str(err)
                return None
            if blob:
                pix = bytearray(w * h)
                try:
                    if read_cover(blob, pix, w, h) is not None:
                        bmp = Bitmap(w, h, pix)
                except MemoryError:
                    raise
                except Exception:  # noqa: BLE001 -- a bad copy draws nothing
                    bmp = None
        self._thumb_bitmap = bmp
        self._thumb_key = key
        return bmp

    def targets(self):
        """Project titles Paint can offer in Put in a game."""
        return self.copies.targets()

    def attach(self, index, name=None):
        """Copy the named drawing (default: the open one) into one project as
        ``images/bg.moyimg``: the project's title, or None."""
        got = self.copies.attach(index, name or self._open_drawing())
        self.last_error = self.copies.last_error
        return got
