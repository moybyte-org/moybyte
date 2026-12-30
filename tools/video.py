#!/usr/bin/env python3
"""A phone's video made ready for YouTube, and its still for the release notes.

    tools/video.py ~/Downloads/IMG_1234.mp4 moy-home-rain --from 0:04 --to 0:16

writes, in ~/.cache/moybyte/videos (or --out):

    moy-home-rain.mp4       the file to upload
    moy-home-rain.webp      its still, 640x360, for docs/releases/media/next/
    moy-home-rain.txt       a title and a description to fill in, unless it is there

    --from, --to     the part to keep: seconds, 0:04 or 1:02:03
    --turn           left, right or over: a quarter turn, or half of one
    --mute           leave the sound out
    --size           the short side's most pixels (1080; never made larger)
    --still          the moment the still shows (the middle)

A phone writes into a video where and when it was filmed and which phone it
was. None of that is kept: picture and sound are encoded anew, every other
track is left out, and the finished file is read back and refused where
anything but picture and sound is in it. An upright video stays upright.

The clips stay out of the repository, which holds their stills alone
(tools/release_notes.py, A VIDEO). Needs ffmpeg and Pillow.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

OUT = os.path.join(os.path.expanduser("~"), ".cache", "moybyte", "videos")
STILL = (640, 360)
STILL_BYTES = 40 * 1024                 # tests/test_release_notes.py's STILL_BUDGET
TURNS = {"left": "transpose=2", "right": "transpose=1", "over": "hflip,vflip"}
# What a container and an encoder always write; any other tag stops the tool.
TAGS = {"major_brand", "minor_version", "compatible_brands", "encoder", "language", "handler_name",
        "vendor_id"}
HDR = ("smpte2084", "arib-std-b67")
TEXT = "Title: \n\nDescription:\n\n"


class Bad(Exception):
    pass


def seconds(text):
    """12, 4.5, 0:04 or 1:02:03 as seconds."""
    if not re.match(r"^(\d+:){0,2}\d+(\.\d+)?$", text):
        raise argparse.ArgumentTypeError("a time is 12, 4.5, 0:04 or 1:02:03")
    n = 0.0
    for part in text.split(":"):
        n = n * 60 + float(part)
    return n


def probe(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams",
                        "-show_chapters", path], capture_output=True, text=True)
    if p.returncode:
        raise Bad("%s is no video ffmpeg can read" % path)
    return json.loads(p.stdout)


def left_over(path):
    """What `path` holds beside picture and sound: tags, tracks, chapters."""
    got = probe(path)
    out = ["track %s" % s["codec_type"] for s in got["streams"]
           if s["codec_type"] not in ("video", "audio")]
    out += ["chapters"] if got.get("chapters") else []
    for part in [got["format"]] + got["streams"]:
        out += sorted(set(part.get("tags") or {}) - TAGS)
        out += [d.get("side_data_type", "side data") for d in part.get("side_data_list") or ()]
    return out


def picture(src, info, turn=None):
    """The video track of `src` and the filters that set it upright and in a
    plain screen's colours."""
    video = next((s for s in info["streams"] if s["codec_type"] == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    if video is None:
        raise Bad("%s has no picture" % src)
    chain = [TURNS[turn]] if turn else []
    if video.get("color_transfer") in HDR:
        chain += ["zscale=t=linear:npl=100", "format=gbrpf32le", "tonemap=hable:desat=0",
                  "zscale=p=bt709:t=bt709:m=bt709:r=tv"]
    return video, chain


def command(src, dst, info, a, end):
    video, chain = picture(src, info, a.turn)
    n = a.size
    chain += ["scale=w='if(gt(iw,ih),-2,trunc(min(%d,iw)/2)*2)':"
              "h='if(gt(iw,ih),trunc(min(%d,ih)/2)*2,-2)':flags=lanczos" % (n, n), "format=yuv420p"]
    sound = ["-an"] if a.mute else ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "160k", "-ac", "2"]
    return (["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(a.start), "-t", str(end - a.start),
             "-i", src, "-map", "0:%d" % video["index"]] + sound
            + ["-map_metadata", "-1", "-map_chapters", "-1", "-dn", "-sn", "-vf", ",".join(chain),
               "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-threads", "4",
               "-movflags", "+faststart", dst])


def still(clip, at, dst):
    """The picture `at` seconds into `clip`, whole on 640x360, dark beside an
    upright one's."""
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, "a.png")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(at), "-i", clip,
                        "-frames:v", "1", png], check=True)
        if not os.path.exists(png):
            raise Bad("the clip has no picture at %.1f s" % at)
        write_still(Image.open(png), dst)


def write_still(im, dst):
    from PIL import Image
    im = im.convert("RGB")
    im.thumbnail(STILL, Image.LANCZOS)
    if im.width < STILL[0] and im.height < STILL[1]:
        k = min(STILL[0] / im.width, STILL[1] / im.height)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    out = Image.new("RGB", STILL, (8, 15, 30))
    out.paste(im, ((STILL[0] - im.width) // 2, (STILL[1] - im.height) // 2))
    for quality in range(88, 20, -8):
        out.save(dst, quality=quality, method=6)
        if os.path.getsize(dst) <= STILL_BYTES:
            break


def make(a):
    info = probe(a.file)
    long = float(info["format"].get("duration") or 0)
    end = min(a.end if a.end is not None else long, long) if long else a.end
    if not end or not 0 <= a.start < end:
        raise Bad("nothing to keep: the video is %.1f s long" % long)
    os.makedirs(a.out, exist_ok=True)
    clip, picture, text = [os.path.join(a.out, a.name + x) for x in (".mp4", ".webp", ".txt")]
    if os.path.exists(clip) and not a.again:
        raise Bad("%s is there already: --again writes over it" % clip)
    part = clip + ".part.mp4"
    try:
        if subprocess.run(["nice", "-n", "10"] + command(a.file, part, info, a, end)).returncode:
            raise Bad("ffmpeg could not make the clip")
        rest = left_over(part)
        if rest:
            raise Bad("the clip still holds %s: nothing written" % ", ".join(rest))
        os.replace(part, clip)
    finally:
        if os.path.exists(part):
            os.remove(part)
    at = a.still - a.start if a.still is not None else (end - a.start) / 2
    still(clip, at, picture)
    if not os.path.exists(text):
        with open(text, "w", encoding="utf-8") as f:
            f.write(TEXT)
    v = next(s for s in probe(clip)["streams"] if s["codec_type"] == "video")
    print("%s  %dx%d  %.1f s  %.1f MB\n%s\n%s\n" % (
        clip, v["width"], v["height"], end - a.start, os.path.getsize(clip) / 1e6, picture, text))
    print("In docs/releases/next.md, under its bullet, once the still is in media/next/:\n"
          "  [![What the video shows](media/next/%s.webp)](https://youtu.be/VIDEO)" % a.name)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("name", help="what the clip is called: small letters, digits and dashes")
    ap.add_argument("--from", dest="start", type=seconds, default=0.0)
    ap.add_argument("--to", dest="end", type=seconds)
    ap.add_argument("--turn", choices=sorted(TURNS))
    ap.add_argument("--mute", action="store_true")
    ap.add_argument("--size", type=int, default=1080)
    ap.add_argument("--still", type=seconds, help="a moment of the file given, as --from is")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--again", action="store_true", help="write over a clip of that name")
    a = ap.parse_args(argv)
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", a.name):
        ap.error("a name is small letters, digits and dashes")
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        sys.exit("!! ffmpeg is not installed")
    if a.still is not None and not (a.start <= a.still and (a.end is None or a.still < a.end)):
        ap.error("--still is a moment of the part you keep")
    try:
        make(a)
    except Bad as e:
        sys.exit("!! %s" % e)


if __name__ == "__main__":
    main()
