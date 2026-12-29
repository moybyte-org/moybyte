"""G9 on the Python front: where an app's pictures come from.

The picture body is C, one for every front (native/moy_uitree/moy_uitree.h,
THE PICTURE BODY): it owes the pictures a frame's cards ask for, decodes one
an idle step, keeps them under the budget and draws them into the card's
tile. What stays here is the front's half, the sources, read under the app's
own grants: a store file through the files the app holds (`image.store`),
its own puts (`ui.pictures`, held by its engine), and a cart's cover lent by
the shell's cover cache (`covers`, runtime/shell/cover_cache.py's
CoverPictures, which the body neither copies nor counts: it asks for the
pixels each time it draws them, and one the cache let go is owed again).

A picture the app draws (`render=`) is asked for at the card's size; the
body copies its pixels and the layer goes back at once.
"""
import uitree as S

NONE, BYTES, IDX, RGB, LENT, WAIT = range(6)     # moy_uitree.h's UIT_PIC_*


def budget_for(w, h):
    """The app's picture budget: two glasses of RGB565, so a view of
    drawings' cards (My Art's, twelve on a T-Deck) fits it."""
    return w * h * 4


def stamp(blob):
    """What tells a file's bytes from those of another save."""
    if not isinstance(blob, (str, bytes)):
        blob = bytes(blob)
    return (len(blob), hash(blob))


class PicEngine:
    """The front's half over engine `app`'s store `x`."""

    def __init__(self, app, x, files, covers=None):
        self.app, self.x, self.files, self.covers = app, x, files, covers
        self.carts = {}             # (pic, w, h) -> the cover cache's picture it lent
        self.read = {}              # store path -> `stamp` of the bytes its picture was made of
        self._drawn = []            # the layers an app's drawers answered this step
        self._budget = None         # set once, from the first canvas a frame draws on
        x.pics_on(self._source, 0)

    # -- the source -------------------------------------------------------------------

    def _source(self, pic, w, h, lend):
        kind, _c, key = pic.partition(":")
        if kind == "cart":
            if lend:
                img = self.carts.get((pic, w, h))
                if img is None or img.pix is None:
                    return None
                return (LENT, img.pix, img.w, img.h, 0)
            ask = getattr(self.covers, "picture", None)
            img = ask(key, max(w, h)) if ask is not None else None
            if img:
                self.carts[(pic, w, h)] = img
                return (LENT, img.pix, img.w, img.h, 0)
            return (WAIT, None, 0, 0, 0) if img is False else (NONE, "no cover", 0, 0, 0)
        if kind == "store":
            sk, _s, name = key.partition("/")
            blob, err = self.files.load(sk, name) if self.files is not None else (None, "no files")
            if err is not None or not blob:
                return (NONE, "no file %s" % key, 0, 0, 0)
            self.read[key] = stamp(blob)
            return (BYTES, blob, 0, 0, 0)
        src = S.pictures.source(self.app, key)
        if src is None:
            return (NONE, "no picture %r put" % key, 0, 0, 0)
        if src[0] == "idx":
            return (IDX, src[3], src[1], src[2], 0)
        if src[0] == "render":
            lay = src[1](w, h)
            if lay is None or lay.w != w or lay.h != h:
                return (NONE, "not drawn at %dx%d" % (w, h), 0, 0, 0)
            self._drawn.append(lay)
            return (RGB, lay._buf, w, h, 1 if src[2] else 0)
        return (BYTES, src[1], 0, 0, 0)

    # -- the body's -------------------------------------------------------------------

    def begin_frame(self, cv):
        if self._budget is None:
            self.budget = budget_for(cv.w, cv.h)
        self._lender()

    def _lender(self):
        g = getattr(self.covers, "gen", None)       # CoverPictures' gen(); the cache's own is an int
        if g is not None:
            self.x.pics_lender(g() if callable(g) else g)

    @property
    def budget(self):
        return self._budget or 0

    @budget.setter
    def budget(self, n):
        self._budget = n
        self.x.pics_budget(n)

    @property
    def stats(self):
        s = self.x.pics_stats()
        return {"decoded": s[0], "failed": s[1], "refused": s[2], "evicted": s[3]}

    @property
    def used(self):
        return self.x.pics_stats()[4]

    @property
    def idle_owed(self):
        return self.x.pics_owed()

    def idle_step(self):
        """One owed picture found and decoded, or a large drawing's next
        slice: whether one landed."""
        self._lender()
        try:
            got = self.x.pics_step()
        finally:
            for lay in self._drawn:
                lay.release()
            self._drawn.clear()
        drain = getattr(self.app, "_drain", None)       # its trace lines, where it is an engine
        if S.TRACING and drain is not None:
            drain()
        return got

    def peek(self, pic, w, h):
        """What a frame does for `pic` at w x h: whether it is held, else owed."""
        return self.x.pics_ask(str(pic), w, h)

    def held(self, pic, w, h):
        """(its pixels' w, h, the bytes it counts, its first pixel) where
        `pic` is held at w x h, else None."""
        return self.x.pics_held(str(pic), w, h)

    def sizes(self):
        """The sizes the cards ask their pictures at."""
        return self.x.pics_sizes()

    def release(self):
        """Its page let go whole (`Engine.forget`): the covers it was lent
        and the layers its drawers answered go; the decoded pixels are the C
        body's and go with the engine it is part of (`uit_free`)."""
        self.carts.clear()
        self.read.clear()
        self._drawn = []

    def forget_own(self, key):
        """The app put or dropped own picture `key`: its pixels let go.
        Whether any were held."""
        return self.x.pics_changed("own:" + key)

    def forget_store(self, path):
        """Store picture `path`'s file changed: its pixels and its failure go."""
        return self.x.pics_changed("store:" + path)
