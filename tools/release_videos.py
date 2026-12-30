#!/usr/bin/env python3
"""Short videos of a release's features, recorded from the real shell on a PC.

    .venv/bin/python tools/release_videos.py              # every clip
    .venv/bin/python tools/release_videos.py wallpapers   # the clips named

Each clip boots a fresh workstation over the seed carts (a throwaway store),
plays its feature and writes, in ~/.cache/moybyte/videos (or --out), the file
to upload, its still and its title and description, as tools/video.py does for
a phone's (tools/release_notes.py says how the notes name them). The clips stay
out of the repository; what each one shows is a function here.

The console's clocks are the recorder's: a frame is a 30th of a second however
long this PC takes over it, and the hour is the clip's. A finger is a ring the
recorder draws over the glass. Everything in a clip is made up: Moy Home's house
is tests/fake_home.py's. A clip is silent.
"""

import argparse
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]
from runtime import host_app, moy_catalogue  # noqa: E402
from runtime.system import wallclock  # noqa: E402
from runtime.toolkit import ticks  # noqa: E402
from ws_helpers import _StoppedTime, no_unlock_banner  # noqa: E402
import video  # noqa: E402
from readme_shots import _image  # noqa: E402

FPS = 30
DT = 1 / FPS
CARTS = os.path.join(ROOT, "system_carts")
DAY = 1798502400                        # 29 December 2026, a Tuesday, at 0:00
SAID = "Recorded on a PC, with the same software the consoles run."


class _Wall:
    """`time` as runtime/system/wallclock.py reads it, at the reel's hour."""

    def __init__(self, reel):
        self._reel = reel

    def time(self):
        return DAY + self._reel.wall() * 3600

    def __getattr__(self, name):
        return getattr(time, name)


class Reel:
    """A clip on its way to ffmpeg: `show(ws, drv)` puts a console in front of
    it, `run(secs)` is that much of the clip."""

    def __init__(self, path):
        self.path, self.hour, self.per_s = path, 12.0, 0.0
        self._ms = [1000]
        self.finger, self._mark, self.told = None, (None, 0.0), None
        self.ff, self.frames, self.still = None, 0, None
        self.hourly = False
        self._was = ticks.time, wallclock.time
        ticks.time, wallclock.time = _StoppedTime(self._ms), _Wall(self)

    def show(self, ws, drv):
        self.ws, self.drv = ws, drv
        ws.look.HOUR_S = 0.0                    # Mode "By the sun" looks at each frame's hour
        ws.ach.mute = True
        no_unlock_banner(ws)
        ws.input_used("touch")
        ws.bar_layer.clock_hm = lambda: (int(self.hour), self.hour % 1 * 60)    # a wallpaper's light

    def wall(self):
        """The hour the console's clock says. `hourly`: whole hours alone, for
        a wallpaper stands still a moment after the bar was drawn."""
        return math.floor(self.hour + 1e-6) if self.hourly else self.hour

    def step(self):
        """A frame of the console that the clip doesn't have."""
        self._ms[0] += round((self.frames + 1) * 1000 / FPS) - round(self.frames * 1000 / FPS) or 33
        if self.ws.pointer is not None:
            self.ws.pointer.visible = False
        self.ws.toast_until = 0
        if self.told != self.wall():
            self.told = self.wall()
            self.ws.bar_layer.clock_at = -1     # ...as the bar does
        self.drv.frame(DT)

    def settle(self, secs):
        """The console's own workers given real time, unseen."""
        end = time.time() + secs
        while time.time() < end:
            self.step()
            time.sleep(0.005)

    def frame(self):
        self.hour += self.per_s * DT
        self.step()
        im = self._ringed(_image(self.ws))
        if self.ff is None:
            w, h = im.size
            self.ff = subprocess.Popen(
                ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                 "-s", "%dx%d" % (w, h), "-r", str(FPS), "-i", "-", "-vf",
                 "scale=iw*2:ih*2:flags=neighbor,scale=1920:1080:force_original_aspect_ratio=decrease:"
                 "flags=area,pad=1920:1080:-1:-1:0x080f1e,format=yuv420p",
                 "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-threads", "4",
                 "-movflags", "+faststart", self.path], stdin=subprocess.PIPE)
        self.ff.stdin.write(im.tobytes())
        self.frames += 1
        return im

    def run(self, secs, per_s=0.0):
        """`secs` of the clip, its clock going on by `per_s` hours a second."""
        self.per_s = per_s
        for _ in range(round(secs * FPS)):
            im = self.frame()
        self.per_s = 0.0
        return im

    def keep(self):
        """The frame now is the clip's still."""
        self.still = self.frame()

    # -- a finger --------------------------------------------------------------

    def down(self, x, y):
        self.finger = x, y
        self.drv.touch(x, y)

    def glide(self, x, y, secs):
        x0, y0 = self.finger
        n = max(1, round(secs * FPS))
        for i in range(1, n + 1):
            k = (1 - math.cos(math.pi * i / n)) / 2
            self.finger = round(x0 + (x - x0) * k), round(y0 + (y - y0) * k)
            self.drv.touch_drag(*self.finger)
            self.frame()

    def up(self):
        self.finger = None
        self.drv.touch_up()

    def tap(self, x, y, hold=0.14, after=0.35):
        self.down(x, y)
        self.run(hold)
        self.up()
        self.run(after)

    def _ringed(self, im):
        """`im` with the finger on it, which fades as it goes."""
        if self.finger is not None:
            self._mark = self.finger, 1.0
        at, strong = self._mark
        self._mark = at, strong - 0.12
        if strong <= 0:
            return im
        from PIL import Image, ImageDraw
        r = im.height // 26
        side = Image.new("L", (4 * r, 4 * r), 0)
        d = ImageDraw.Draw(side)
        w = max(4, r // 4)
        d.ellipse((2, 2, 4 * r - 3, 4 * r - 3), fill=round(170 * strong))
        edge = Image.new("L", side.size, 0)
        ImageDraw.Draw(edge).ellipse((2, 2, 4 * r - 3, 4 * r - 3), outline=255, width=w)
        side = side.resize((2 * r, 2 * r), Image.LANCZOS)
        ink = Image.new("RGB", side.size, (255, 255, 255))
        ink.paste((24, 24, 60), (0, 0), edge.resize(side.size, Image.LANCZOS))
        im.paste(ink, (at[0] - r, at[1] - r), side)
        return im

    def end(self):
        ticks.time, wallclock.time = self._was
        if self.ff is not None:
            self.ff.stdin.close()
            if self.ff.wait():
                sys.exit("!! ffmpeg could not make %s" % self.path)


def _desk(reel, tmp, size, inches, name="desk", variant="light", **kw):
    ws = host_app.build_workstation(os.path.join(tmp, name, "carts"), sys_size=size, font_scale=1, windowed=True,
                                    panel_diagonal_in=inches, pad=True, **kw)
    ws.look.set_theme("moy", persist=False, variant=variant)
    ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    reel.show(ws, host_app.ConsoleDriver(ws))
    return ws


def wallpapers(reel, tmp):
    """The four moving wallpapers on the desk, each through some hours."""
    ws = _desk(reel, tmp, (1024, 600), 7.0)       # the glass all four are drawn for
    reel.hourly = True
    for cid, hour, legs in (("harbour_town", 16.5, ((7, 0.75),)),
                            ("emerald_gorge", 14.5, ((8, 0.85),)),
                            ("firefly_meadow", 17.5, ((3.5, 1.0), (15, 0.05))),
                            ("the_hour_town", 8.0, ((9, 1.5),))):
        dst = os.path.join(tmp, "moybyte.%s.moy" % cid)
        shutil.copytree(os.path.join(CARTS, os.path.basename(dst)), dst)
        cart = moy_catalogue.load(moy_catalogue.handle(dst))
        ws.carts.all.append(cart)
        reel.hour = hour
        ws.look.set_theme("moy", variant="clock")
        ws.look.select_wallpaper("moybyte." + cid)
        reel.settle(1.0)
        for secs, per_s in legs:
            reel.run(secs, per_s)
            if cid == "harbour_town":
                reel.keep()


def moy_home(reel, tmp):
    """Moy Home from breakfast to bedtime: Moy in his room, a shower in the
    afternoon, the theme going over to its night, and the lights put out."""
    import try_moyhome
    reel.hour = 6.6
    ws, home = try_moyhome.console("1024x600", "moy:clock", save_dir=tmp, font_scale=1, inches=7.0)
    try:
        home.put("sensor.bedroom_temperature", 19.2, **home.states["sensor.kitchen_temperature"]["attributes"])
        reel.show(ws, host_app.ConsoleDriver(ws))

        def sky(state):
            home.put("weather.home", state, **home.states["weather.home"]["attributes"])
        sky("sunny")
        reel.settle(6.0)
        reel.run(1)
        reel.run(12, 0.65)
        sky("rainy")
        reel.run(5, 0.5)
        reel.keep()
        sky("partlycloudy")
        reel.run(8, 0.55)
        for lamp in [e for e in home.states if e.startswith("light.")]:
            home.put(lamp, "off", **home.states[lamp]["attributes"])
        reel.run(5, 0.3)
        reel.run(1.5)
    finally:
        ws.spine.exit()
        home.close()


CAT = (".O....O.", ".OOOOOO.", ".OKOOKO.", ".OOPPOO.", "..OOOO..", ".RRRRRR.", ".ORRRRO.", "..K..K..")
INKS = {"O": 9, "K": 1, "P": 14, "R": 8}


def junior(reel, tmp):
    """Editor Junior: a cat drawn, put on the level, made to walk, and played."""
    from ws_helpers import ship_shelf
    ws = _desk(reel, tmp, (1024, 600), 7.0)
    ship_shelf(ws, "device")
    ws.toggles.set_kids_desk(True)
    ws.home.open_library()
    reel.settle(0.5)
    for key in [ord("e")] * 4 + [13]:           # its Make tab, where New game stands first
        if key == 13 or ws.launcher.tab != "make":
            reel.drv.key_down(key)
            reel.step()
            reel.drv.key_up(key)
            reel.step()
    reel.settle(1.0)
    ws.input_used("touch")
    j = ws.editor_desk.junior_view()

    def at(*target):
        ox, oy = ws.editor_desk._origin()
        for (x, y, w, h), t in j._targets:
            if t == target:
                return ox + x + w // 2, oy + y + h // 2
        sys.exit("!! Junior shows no %r, but %r" % (target, [t for _r, t in j._targets]))

    def tap(*target, after=0.5):
        reel.tap(*at(*target), after=after)

    def stroke(row, a, b):
        x, y, s = j.paintview()._geo
        ox, oy = ws.editor_desk._origin()
        y = oy + y + row * s + s // 2
        reel.down(ox + x + a * s + s // 2, y)
        reel.run(0.07)
        if b > a:
            reel.glide(ox + x + b * s + s // 2, y, 0.05 * (b - a) + 0.05)
        reel.up()
        reel.run(0.1)

    reel.run(1.2)
    tap("tab", "paint", after=0.8)
    for ink in "ORPK":
        tap("swatch", INKS[ink], after=0.25)
        for row, line in enumerate(CAT):
            a = 0
            while a < 8:
                b = a
                while b < 7 and line[b + 1] == line[a]:
                    b += 1
                if line[a] == ink:
                    stroke(row, a, b)
                a = b + 1
    reel.run(0.6)
    hero = j.paintview().pic
    tap("drawer", "ground", after=0.3)          # ...and grass to stand on
    tap("new", "ground", after=0.4)
    tap("ptool", "fill", after=0.25)
    tap("swatch", 4, after=0.25)
    stroke(4, 4, 4)
    tap("ptool", "pen", after=0.25)
    tap("swatch", 11, after=0.25)
    stroke(0, 0, 7)
    stroke(1, 0, 7)
    reel.run(0.5)
    grass = j.paintview().pic

    def cell(cx, cy):
        x, y, _cols, _rows, side = j.mapview()._geo
        ox, oy = ws.editor_desk._origin()
        return ox + x + cx * side + side // 2, oy + y + cy * side + side // 2

    tap("tab", "map", after=0.6)
    tap("drawer", "ground", after=0.3)
    tap("stamp", grass, after=0.3)
    for cx in range(20):
        reel.tap(*cell(cx, 10), hold=0.07, after=0.05)
    reel.run(0.4)
    tap("drawer", "things", after=0.3)
    tap("stamp", hero, after=0.3)
    reel.tap(*cell(4, 9), after=0.9)
    tap("tab", "rules", after=0.8)
    tap("page", hero)
    tap("rule", -1, -1, after=0.8)
    tap("pick", "held:lr", after=0.8)
    tap("add", 0, -1, after=0.8)
    tap("pick", "walk", after=1.2)
    reel.keep()
    tap("play", after=1.0)
    _walk(reel, ws, (1, 1.6), (-1, 1.2), (1, 0.8))
    reel.run(0.8)


def _walk(reel, ws, *legs):
    """A thumb on the stick, `way` right (1) or left (-1) for `secs` each."""
    tp = ws.tpad
    x, y = tp.cx, tp.cy
    reel.down(x, y)
    reel.run(0.15)
    for way, secs in legs:
        reel.glide(x + way * tp.ring, y, 0.15)
        reel.run(secs)
    reel.up()


# name -> (what makes it, title, description)
CLIPS = {
    "wallpapers": (wallpapers, "Moybyte: four wallpapers that move",
                   "Harbour Town, Emerald Gorge, Firefly Meadow and The Hour Town, four free wallpapers for Moybyte "
                   "consoles with an ESP32-P4. They follow the clock, so evening comes when it does at home. "
                   "Here the hours go by in seconds."),
    "moy-home": (moy_home, "Moybyte: a day in Moy's room",
                 "Moy Home turns a console on the kitchen counter into the house's own page, and Moy lives behind "
                 "the clock. He waters the plant in the morning, plays in the afternoon and sleeps at night, when "
                 "the console's colours go dark too. Here a day goes by in half a minute. The house is made up."),
    "junior": (junior, "Moybyte: a child's first game in Editor Junior",
               "Draw a cat, put it on the level and make it walk, all with picture blocks for children who can't "
               "read yet. The white dot shows where the finger is."),
}


def record(name, out):
    make, title, about = CLIPS[name]
    random.seed(1)
    clip, picture, text = [os.path.join(out, name + x) for x in (".mp4", ".webp", ".txt")]
    part = clip + ".part.mp4"
    reel = Reel(part)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            make(reel, tmp)
    finally:
        reel.end()
    rest = video.left_over(part)
    if rest:
        sys.exit("!! %s holds %s" % (part, ", ".join(rest)))
    os.replace(part, clip)
    if reel.still is not None:
        video.write_still(reel.still, picture)
    else:
        video.still(clip, reel.frames / FPS / 2, picture)
    with open(text, "w", encoding="utf-8") as f:
        f.write("Title: %s\n\nDescription:\n%s\n\n%s\n" % (title, about, SAID))
    print("%s  %.1f s  %.1f MB" % (clip, reel.frames / FPS, os.path.getsize(clip) / 1e6), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="clips to make (default: all of %s)" % ", ".join(CLIPS))
    ap.add_argument("--out", default=video.OUT)
    a = ap.parse_args()
    bad = [n for n in a.names if n not in CLIPS]
    if bad:
        ap.error("no such clip: %s" % ", ".join(bad))
    os.makedirs(a.out, exist_ok=True)
    for name in a.names or CLIPS:
        record(name, a.out)


if __name__ == "__main__":
    main()
