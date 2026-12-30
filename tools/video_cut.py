#!/usr/bin/env python3
"""One video out of several clips, with a phone's recordings laid over it.

    tools/video_cut.py docs/releases/next.cut release

reads the list and writes release.mp4 (1080p), release.webp (its still) and
release.txt (title and description) into ~/.cache/moybyte/videos, or --out.
The files the list names lie there too, by their names without an ending. A
line of the list is one of

    show CLIP FROM-TO CAPTION     seconds FROM to TO of tools/release_videos.py's
                                  CLIP, one after another, CAPTION under them
    over FILE FROM-TO full|window [from S] [turn left|right|over]
                                  seconds FROM to TO of the finished video show a
                                  phone's FILE, from its second S, with its sound
    still S                       the second the still shows
    title, about                  the words for YouTube

A phone's file that is not there yet is left out, and the video is whole
without it. `full` fills the frame. For a `window` the console's picture draws
back to the left and the window stands beside it, an upright one tall and a
sideways one wide, so it covers nothing. What a phone writes about the place
and the day stays out, as in tools/video.py. Needs ffmpeg and Pillow.
"""

import argparse
import collections
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import video  # noqa: E402
from video import Bad  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "site", "petme128.woff2")
FPS = 30
W, H = 1920, 1080
NIGHT = (8, 15, 30)
PICTURE = 1842, 1080                    # a recording's own part of its frame
ALONE = 128, 24, 1664, 975              # x, y, w, h of the console's picture
BESIDE = {"tall": ((40, 116, 1360, 797), (1440, 149, 440, 782)),
          "wide": ((40, 192, 1120, 656), (1200, 328, 680, 383))}
EASE_S = 0.4
SAID = "The console's screens were recorded on a PC."
SPAN = r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)"
_SHOW = re.compile(r"^show (\S+)\s+%s\s+(\S.*)$" % SPAN)
_OVER = re.compile(r"^over (\S+)\s+%s\s+(full|window)(?:\s+from (\d+(?:\.\d+)?))?"
                   r"(?:\s+turn (left|right|over))?$" % SPAN)

Show = collections.namedtuple("Show", "clip start end caption")
Over = collections.namedtuple("Over", "file start end where skip turn")


def read(text):
    """{show, over, still, title, about} of a list's text."""
    out = {"show": [], "over": [], "still": 0.0, "title": "", "about": ""}
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        show, over = _SHOW.match(line), _OVER.match(line)
        word, _, rest = line.partition(" ")
        if show:
            out["show"].append(Show(show[1], float(show[2]), float(show[3]), show[4]))
        elif over:
            out["over"].append(Over(over[1], float(over[2]), float(over[3]), over[4],
                                    float(over[5] or 0), over[6]))
        elif word in ("title", "about") and rest.strip():
            out[word] = rest.strip()
        elif word == "still" and re.match(r"^\d+(\.\d+)?$", rest.strip()):
            out["still"] = float(rest)
        else:
            raise Bad("line %d is no show, over, still, title or about line: %s" % (no, line))
    if not out["show"]:
        raise Bad("the list shows nothing")
    if any(s.end <= s.start for s in out["show"] + out["over"]):
        raise Bad("a part ends after it begins")
    long, last = length(out), 0.0
    for o in sorted(out["over"], key=lambda o: o.start):
        if o.start < last:
            raise Bad("%s begins before the recording ahead of it ends" % o.file)
        if o.end > long + 0.01:
            raise Bad("%s ends at %g s, the video at %g s" % (o.file, o.end, long))
        last = o.end
    return out


def length(cut):
    return sum(round((s.end - s.start) * FPS) for s in cut["show"]) / FPS


def find(folder, name):
    """The file called `name`, whatever its ending."""
    for n in sorted(os.listdir(folder)):
        stem, ext = os.path.splitext(n)
        if stem.lower() == name.lower() and ext.lower() in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
            return os.path.join(folder, n)
    return None


def frames(path, start, count, size, chain=()):
    """`count` pictures of `path` from its second `start`, `size` each; the
    last one stands where the file ends sooner."""
    from PIL import Image
    p = subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", "%.3f" % start, "-i", path, "-an", "-sn", "-dn",
         "-vf", ",".join(list(chain) + ["fps=%d" % FPS]), "-frames:v", str(count),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    im, n = None, size[0] * size[1] * 3
    try:
        for _ in range(count):
            data = p.stdout.read(n)
            if len(data) == n:
                im = Image.frombytes("RGB", size, data)
            if im is None:
                raise Bad("%s has no picture at %g s" % (path, start))
            yield im
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


class Laid:
    """A phone's recording in its place."""

    def __init__(self, over, path):
        self.over, self.path = over, path
        info = video.probe(path)
        track, chain = video.picture(path, info, over.turn)
        left = float(info["format"].get("duration") or 0) - over.skip
        if left <= 0.2:
            raise Bad("%s is over before its second %g" % (path, over.skip))
        self.start = round(over.start * FPS)
        self.count = min(round((over.end - over.start) * FPS), int(left * FPS))
        self.sound = any(s["codec_type"] == "audio" for s in info["streams"])
        w, h = self._shown(track, over.turn)
        self.shape = "tall" if h > w else "wide"
        x, y, bw, bh = (0, 0, W, H) if over.where == "full" else BESIDE[self.shape][1]
        k = min(bw / w, bh / h)
        self.size = max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)
        self.at = x + (bw - self.size[0]) // 2, y + (bh - self.size[1]) // 2
        self.pictures = frames(path, over.skip, self.count, self.size,
                               chain + ["scale=%d:%d:flags=lanczos,setsar=1" % self.size])

    @staticmethod
    def _shown(track, turn):
        """The width and height it is seen at, a phone's own turn included."""
        w, h = track["width"], track["height"]
        turned = (track.get("tags") or {}).get("rotate") or next(
            (d["rotation"] for d in track.get("side_data_list") or () if "rotation" in d), 0)
        return (h, w) if (int(float(turned)) % 180 != 0) != (turn in ("left", "right")) else (w, h)

    def strength(self, n):
        """0 to 1: how far it has come in at the video's frame `n`."""
        i = n - self.start
        if not 0 <= i < self.count:
            return 0.0
        ease = EASE_S * FPS
        t = min(1.0, (i + 1) / ease if self.start else 1.0, (self.count - i) / ease)
        return t * t * (3 - 2 * t)


def _between(a, b, t):
    return tuple(round(p + (q - p) * t) for p, q in zip(a, b))


def compose(base, caption, laid, n, font):
    """The video's frame `n`: the console's picture `base` with its caption,
    and the recording that is on."""
    from PIL import Image, ImageDraw
    out = Image.new("RGB", (W, H), NIGHT)
    on = next((o for o in laid if o.start <= n < o.start + o.count), None)
    k = on.strength(n) if on else 0.0
    window = on is not None and on.over.where == "window"
    if on is None or window or k < 1:
        x, y, w, h = _between(ALONE, BESIDE[on.shape][0], k) if window else ALONE
        out.paste(base.resize((w, h), Image.LANCZOS), (x, y))
        ImageDraw.Draw(out).text((x, y + h + 24), caption, font=font, fill=(238, 238, 238))
    if on is not None:
        im = next(on.pictures)
        if not window:
            whole = Image.new("RGB", (W, H), NIGHT)
            whole.paste(im, on.at)
            return whole if k >= 1 else Image.blend(out, whole, k)
        at = W - round((W - on.at[0]) * k), on.at[1]        # it slides in from the right
        out.paste(im, at)
    return out


def _sound(laid, secs):
    """ffmpeg's inputs and graph for the recordings' sound, each in its time."""
    ins, graph, names = [], [], []
    for o in laid:
        if not o.sound:
            continue
        d = o.count / FPS
        ins += ["-ss", "%.3f" % o.over.skip, "-t", "%.3f" % d, "-i", o.path]
        k = len(names) + 1
        graph.append("[%d:a:0]aformat=sample_rates=48000:channel_layouts=stereo,afade=t=in:d=0.2,"
                     "afade=t=out:st=%.3f:d=0.2,adelay=%d:all=1,apad=whole_dur=%.3f[a%d]"
                     % (k, max(0, d - 0.2), round(o.start * 1000 / FPS), secs, k))
        names.append("[a%d]" % k)
    if not names:
        return [], []
    graph.append("%samix=inputs=%d:normalize=0:duration=longest,alimiter=limit=0.95[a]"
                 % ("".join(names), len(names)))
    return ins, ["-filter_complex", ";".join(graph), "-map", "[a]", "-c:a", "aac", "-b:a", "160k",
                 "-t", "%.3f" % secs]


def make(cut, folder, out, name):
    from PIL import ImageFont
    clips = {s.clip: find(folder, s.clip) for s in cut["show"]}
    gone = sorted(c for c, p in clips.items() if p is None)
    if gone:
        raise Bad("no %s in %s: tools/release_videos.py makes it" % (", ".join(gone), folder))
    laid = []
    for o in cut["over"]:
        path = find(folder, o.file)
        if path:
            laid.append(Laid(o, path))
        else:
            print("%s is not there yet: %g to %g s stay the console's" % (o.file, o.start, o.end))
    font = ImageFont.truetype(FONT, 32)
    secs, still_at = length(cut), round(cut["still"] * FPS)
    ins, sound = _sound(laid, secs)
    clip = os.path.join(out, name + ".mp4")
    part = clip + ".part.mp4"
    ff = subprocess.Popen(
        ["nice", "-n", "10", "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-"] + ins + ["-map", "0:v"] + sound
        + ["-map_metadata", "-1", "-map_chapters", "-1", "-vf", "format=yuv420p", "-c:v", "libx264",
           "-preset", "medium", "-crf", "17", "-threads", "4", "-movflags", "+faststart", part],
        stdin=subprocess.PIPE)
    n, kept = 0, None
    try:
        for s in cut["show"]:
            crop = ["crop=%d:%d" % PICTURE]
            for base in frames(clips[s.clip], s.start, round((s.end - s.start) * FPS), PICTURE, crop):
                im = compose(base, s.caption, laid, n, font)
                if n == still_at:
                    kept = base         # the still is the console's own picture
                ff.stdin.write(im.tobytes())
                n += 1
        ff.stdin.close()
        if ff.wait():
            raise Bad("ffmpeg could not make the video")
        rest = video.left_over(part)
        if rest:
            raise Bad("the video still holds %s: nothing written" % ", ".join(rest))
        os.replace(part, clip)
    finally:
        if ff.poll() is None:
            ff.kill()
            ff.wait()
        if os.path.exists(part):
            os.remove(part)
    if kept is not None:
        video.write_still(kept, os.path.join(out, name + ".webp"))
    with open(os.path.join(out, name + ".txt"), "w", encoding="utf-8") as f:
        f.write("Title: %s\n\nDescription:\n%s\n\n%s\n" % (cut["title"], cut["about"], SAID))
    print("%s  %.1f s  %.1f MB, %d of %d recordings in it" % (
        clip, secs, os.path.getsize(clip) / 1e6, len(laid), len(cut["over"])))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("list")
    ap.add_argument("name", help="what the video is called")
    ap.add_argument("--clips", default=video.OUT, help="where the files the list names are")
    ap.add_argument("--out", default=video.OUT)
    a = ap.parse_args(argv)
    try:
        with open(a.list, encoding="utf-8") as f:
            cut = read(f.read())
        os.makedirs(a.out, exist_ok=True)
        make(cut, a.clips, a.out, a.name)
    except Bad as e:
        sys.exit("!! %s" % e)


if __name__ == "__main__":
    main()
