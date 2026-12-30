"""tools/video_cut.py: the release's one video, whole without a phone's files, and with them laid
over it in their time, beside the console's picture and never on it."""

import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import video  # noqa: E402
import video_cut as cut  # noqa: E402

LIST = os.path.join(ROOT, "docs", "releases", "next.cut")
PLACE = "+12.3456-065.4321/"
SMALL = """title A title
about A few words.
show screen 0-2 One
show screen 2-4 Two
still 1
over tall 0.5-1.5 window
over wide 2.5-3.5 full
"""
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="no ffmpeg")


def _ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y"] + [str(x) for x in a], check=True)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("clips")
    _ff("-f", "lavfi", "-i", "color=green:s=1920x1080:r=30:d=4", "-pix_fmt", "yuv420p", d / "screen.mp4")
    return d


@pytest.fixture(scope="module")
def filmed(clips, tmp_path_factory):
    """...and a phone's two files: one it turned itself, one sideways and longer than its place."""
    d = tmp_path_factory.mktemp("filmed")
    shutil.copy(clips / "screen.mp4", d)
    for name, colour in (("flat", "red"), ("wide", "blue")):
        _ff("-f", "lavfi", "-i", "color=%s:s=640x360:r=25:d=2" % colour, "-f", "lavfi", "-i", "sine=d=2",
            "-shortest", "-pix_fmt", "yuv420p", "-metadata", "location=" + PLACE, d / (name + ".mp4"))
    _ff("-i", d / "flat.mp4", "-c", "copy", "-metadata:s:v", "rotate=90", d / "tall.MOV")
    os.rename(d / "wide.mp4", d / "Wide.mp4")
    return d


def _make(folder, out):
    (out / "a.cut").write_text(SMALL)
    cut.main([str(out / "a.cut"), "all", "--clips", str(folder), "--out", str(out)])
    return video.probe(str(out / "all.mp4"))


def _at(out, second):
    from PIL import Image
    _ff("-ss", second, "-i", out / "all.mp4", "-frames:v", "1", out / "f.png")
    return Image.open(out / "f.png").convert("RGB")


def _main_colour(px):
    return "red green blue".split()[max(range(3), key=px.__getitem__)] if max(px) > 60 else "dark"


@needs_ffmpeg
def test_without_a_phone_s_files_it_is_whole_and_silent(clips, tmp_path, capsys):
    got = _make(clips, tmp_path)
    assert [s["codec_type"] for s in got["streams"]] == ["video"]
    assert abs(float(got["format"]["duration"]) - 4) < 0.05
    said = capsys.readouterr().out
    assert "tall is not there yet" in said and "0 of 2 recordings" in said
    for t in (0, 1, 3, 3.9):
        assert _main_colour(_at(tmp_path, t).getpixel((960, 500))) == "green"
    text = (tmp_path / "all.txt").read_text()
    assert text == "Title: A title\n\nDescription:\nA few words.\n\n%s\n" % cut.SAID
    from PIL import Image
    assert Image.open(tmp_path / "all.webp").size == video.STILL


@needs_ffmpeg
def test_a_phone_s_files_stand_in_their_place_and_time_with_their_sound(filmed, tmp_path):
    got = _make(filmed, tmp_path)
    assert [s["codec_type"] for s in got["streams"]] == ["video", "audio"]
    assert abs(float(got["format"]["duration"]) - 4) < 0.05
    x, y, w, h = cut.BESIDE["tall"][1]
    im = _at(tmp_path, 1.0)
    assert _main_colour(im.getpixel((x + w // 2, y + 8))) == "red", "the phone's own turn makes it upright"
    assert _main_colour(im.getpixel((700, 500))) == "green"
    assert {_main_colour(_at(tmp_path, 3.0).getpixel(p)) for p in ((4, 4), (1915, 1075))} == {"blue"}
    assert _main_colour(_at(tmp_path, 2.1).getpixel((960, 500))) == "green"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "all.mp4"), "-vn", "-ac", "1", "-ar",
                          "1000", "-f", "u8", "-"], check=True, capture_output=True).stdout
    loud = [max(raw[i:i + 100]) - min(raw[i:i + 100]) > 8 for i in range(0, 3900, 100)]
    assert loud[7:13] == [True] * 6 and loud[27:33] == [True] * 6
    assert not any(loud[:4] + loud[17:24] + loud[37:])
    assert PLACE[:8].encode() not in (tmp_path / "all.mp4").read_bytes()


def test_a_window_covers_nothing_of_the_console_s_picture():
    for (x, y, w, h), (wx, wy, ww, wh) in cut.BESIDE.values():
        assert x + w <= wx and wx + ww <= cut.W and wy + wh <= cut.H and y + h + 60 <= cut.H
        assert abs(w / h - cut.PICTURE[0] / cut.PICTURE[1]) < 0.01
    assert abs(cut.ALONE[2] / cut.ALONE[3] - cut.PICTURE[0] / cut.PICTURE[1]) < 0.01


@pytest.mark.parametrize("line, why", [
    ("over a 1-2 corner", "line 2"), ("over a 1-9 full", "the video at 4 s"), ("over a 2-1 full", "ends after"),
    ("over a 0-2 full\nover b 1-3 full", "b begins before"), ("play a 1-2 full", "line 2")])
def test_a_list_that_cannot_be_is_said(line, why):
    with pytest.raises(video.Bad, match=why):
        cut.read("show screen 0-4 One\n" + line)


def test_the_list_in_this_tree_is_a_minute_of_clips_there_are():
    import release_videos
    with open(LIST, encoding="utf-8") as f:
        got = cut.read(f.read())
    assert {s.clip for s in got["show"]} <= set(release_videos.CLIPS)
    assert 50 <= cut.length(got) <= 70 and got["still"] < cut.length(got) and got["title"] and got["about"]
