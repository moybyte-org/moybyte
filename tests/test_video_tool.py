"""tools/video.py: a phone's video comes out cut, turned and scaled, with its
sound unless asked otherwise, and with nothing of where or when it was filmed."""

import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import video  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="no ffmpeg")
PLACE = "+12.3456-065.4321/"


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    """Six seconds as a phone writes them: 640x360 stored, turned a quarter as
    it is shown, with a sound, a place, a date, a chapter and a cover."""
    d = tmp_path_factory.mktemp("phone")
    (d / "meta").write_text(";FFMETADATA1\ntitle=Kitchen\n[CHAPTER]\nTIMEBASE=1/1\nSTART=0\nEND=3\n"
                            "title=one\n")
    flat, out = d / "flat.mp4", d / "IMG_1.mov"
    run = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)  # noqa: E731
    run("-f", "lavfi", "-i", "color=red:s=320x360:r=30:d=6", "-f", "lavfi", "-i",
        "color=blue:s=320x360:r=30:d=6", "-f", "lavfi", "-i", "sine=d=6", "-i", d / "meta",
        "-filter_complex", "[0][1]hstack", "-map_metadata", "3", "-shortest",
        "-metadata", "creation_time=2026-12-24T18:00:00Z", flat)
    run("-i", flat, "-c", "copy", "-map_metadata", "0", "-metadata:s:v", "rotate=90",
        "-movflags", "use_metadata_tags", "-metadata", "com.apple.quicktime.location.ISO6709=" + PLACE,
        "-metadata", "com.apple.quicktime.model=Phone 9", "-metadata", "location=" + PLACE, out)
    return out


def _make(phone, tmp_path, *more):
    video.main([str(phone), "clip", "--out", str(tmp_path)] + list(more))
    got = video.probe(str(tmp_path / "clip.mp4"))
    pic = next(s for s in got["streams"] if s["codec_type"] == "video")
    return got, (pic["width"], pic["height"])


def test_the_phone_s_file_says_where_and_this_one_does_not(phone, tmp_path):
    assert PLACE.encode() in phone.read_bytes() and b"Phone 9" in phone.read_bytes()
    assert set(video.left_over(str(phone))) >= {"location", "creation_time", "title", "chapters"}
    _make(phone, tmp_path)
    data = (tmp_path / "clip.mp4").read_bytes()
    assert video.left_over(str(tmp_path / "clip.mp4")) == []
    for what in (PLACE, "12.3456", "Phone 9", "Kitchen", "2026-12-24", "ISO6709"):
        assert what.encode() not in data, what


def test_a_clip_that_kept_something_is_not_written(phone, tmp_path, monkeypatch):
    real = video.command
    monkeypatch.setattr(video, "command", lambda *a: [
        x for x in real(*a) if x not in ("-map_metadata", "-map_chapters", "-1")])
    with pytest.raises(SystemExit, match="still holds .*location"):
        _make(phone, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_it_stays_upright_and_is_cut_and_keeps_its_sound(phone, tmp_path):
    got, size = _make(phone, tmp_path, "--from", "0:01", "--to", "3.5")
    assert size == (360, 640)
    assert abs(float(got["format"]["duration"]) - 2.5) < 0.1
    assert [s["codec_type"] for s in got["streams"]] == ["video", "audio"]


@pytest.mark.parametrize("more, size, kinds", [
    (("--turn", "left"), (640, 360), ["video", "audio"]), (("--turn", "over"), (360, 640), ["video", "audio"]),
    (("--mute",), (360, 640), ["video"]), (("--size", "180"), (180, 320), ["video", "audio"])])
def test_turn_mute_and_size(phone, tmp_path, more, size, kinds):
    got, was = _make(phone, tmp_path, "--to", "1", *more)
    assert was == size and [s["codec_type"] for s in got["streams"]] == kinds


def test_the_still_is_the_notes_size_whole_and_says_nothing_either(phone, tmp_path):
    from PIL import Image
    _make(phone, tmp_path, "--to", "2")
    with Image.open(tmp_path / "clip.webp") as im:
        assert im.size == video.STILL and "exif" not in im.info
        px = im.convert("RGB").load()
    top, foot, side = px[320, 40], px[320, 320], px[20, 180]
    assert {max(range(3), key=top.__getitem__), max(range(3), key=foot.__getitem__)} == {0, 2}
    assert max(side) < 40, "an upright video has the dark beside it"
    assert os.path.getsize(tmp_path / "clip.webp") <= video.STILL_BYTES
    assert (tmp_path / "clip.txt").read_text() == video.TEXT


def test_a_clip_and_its_words_are_not_written_over(phone, tmp_path):
    _make(phone, tmp_path, "--to", "1")
    (tmp_path / "clip.txt").write_text("Title: mine\n")
    with pytest.raises(SystemExit, match="there already"):
        _make(phone, tmp_path, "--to", "1")
    _make(phone, tmp_path, "--to", "1", "--again")
    assert (tmp_path / "clip.txt").read_text() == "Title: mine\n"


@pytest.mark.parametrize("more", [("--from", "9"), ("--from", "3", "--to", "2")])
def test_a_part_that_is_none_is_said(phone, tmp_path, more):
    with pytest.raises(SystemExit, match="nothing to keep"):
        _make(phone, tmp_path, *more)
