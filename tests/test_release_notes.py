"""The releases' notes (docs/releases/, tools/release_notes.py) and the site's
What's new, which reads them (site/build.py's whats_new).

The guard: the release a tree ships (FIRMWARE_NAME, from release_notes.FIRST
on) has its notes, and the stable site's build stops where it has none."""

import importlib.util
import os
import struct
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import release_notes as rn  # noqa: E402

MEDIA = os.path.join(rn.NOTES_DIR, "media")
MEDIA_BUDGET = 256 * 1024          # every release's pictures together
SHOT = (320, 240)                  # tools/release_shots.py's glass
STILL = (640, 360)                 # a video's (tools/video.py)
STILL_BUDGET = 40 * 1024
ID = "aB3_-xYz901"
FILM = '  [![%s](media/0.2/a.webp%s)](%s)\n'
TOP = "# Moybyte 0.2\n\ndate: 2026-01-01\nlead: x\n\n- **A.** b\n"


def _load_build():
    path = os.path.join(ROOT, "site", "build.py")
    spec = importlib.util.spec_from_file_location("_moy_site_build_notes", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


build = _load_build()


def test_the_release_this_tree_ships_has_its_notes():
    name = rn.firmware_name()
    notes = build.whats_new_release()
    if rn.due(name):
        assert notes["name"] == name
    else:
        assert notes is None


def test_a_stable_site_whose_release_has_no_notes_stops_before_it_builds(
        tmp_path, monkeypatch):
    out = tmp_path / "site"
    out.mkdir()
    (out / "keep").write_text("x")
    monkeypatch.setattr(build.release_notes, "firmware_name", lambda root=None: "0.99")
    monkeypatch.setattr(sys, "argv", ["build.py", "--no-player", "--out", str(out)])
    with pytest.raises(SystemExit, match="release 0.99 has no notes"):
        build.main()
    assert (out / "keep").exists()                     # nothing was touched
    assert build.whats_new_release("dev")["name"] == rn.names()[0]


def test_a_name_before_the_first_notes_is_held_to_nothing():
    assert rn.due(rn.FIRST) and rn.due("0.24") and rn.due("1.0")
    assert not rn.due("0.8") and not rn.due("0.17") and not rn.due("v0.24")


def test_every_release_s_notes_are_in_shape_and_dated_in_order():
    names = rn.names()
    assert names[-1] == rn.FIRST and "0.24" in names
    assert names == sorted(names, key=rn.key, reverse=True)
    dates = [rn.read(n)["date"] for n in names]
    assert dates == sorted(dates, reverse=True)
    for n in names:
        notes = rn.read(n)
        assert 1 <= len(notes["items"]) <= 10, n
        assert len([i for i in notes["items"] if i["image"]]) <= build.TOP_SHOTS, n


def _png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", head[16:24])


def test_every_picture_is_named_once_has_alt_text_and_fits_the_budget():
    from PIL import Image
    named, stills = [], 0
    for notes in [rn.read_draft("2026-01-01")] + [rn.read(n) for n in rn.names()]:
        n = notes["name"]
        for i in notes["items"]:
            if i["image"]:
                assert i["alt"] and len(i["alt"]) >= 20, (n, i["image"])
                assert i["image"].startswith("media/%s/" % n), i["image"]
                named.append(i["image"])
                path = os.path.join(rn.NOTES_DIR, i["image"])
                if i["video"] is None:
                    assert _png_size(path) == SHOT, i["image"]
                    continue
                with Image.open(path) as im:
                    assert im.size == STILL and not im.getexif() and "exif" not in im.info, i["image"]
                assert os.path.getsize(path) <= STILL_BUDGET, i["image"]
                stills += os.path.getsize(path)
    on_disk = sorted(os.path.relpath(os.path.join(d, f), rn.NOTES_DIR)
                     for d, _, fs in os.walk(MEDIA) for f in fs)
    assert sorted(named) == on_disk                    # no picture unnamed, none named twice
    assert sum(os.path.getsize(os.path.join(rn.NOTES_DIR, p)) for p in on_disk) - stills <= MEDIA_BUDGET


def test_nothing_under_docs_releases_reaches_a_board_image_or_the_console_pack():
    """The stagers take docs/handbook/ and docs/api_reference.md alone."""
    for rel in ("tools/esp32_build_lib.sh", "firmware/web_runner/build.sh",
                "tools/gen_web_blob.py", "tools/web_pack.py", "tools/handbook_build.py"):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            assert "docs/releases" not in f.read(), rel


@pytest.mark.parametrize("text, why", [
    ("# Moybyte 0.3\n\ndate: 2026-01-01\nlead: x\n\n- a\n", "first line"),
    ("# Moybyte 0.2\n\nlead: x\n\n- a\n", "date"),
    ("# Moybyte 0.2\n\ndate: 2026-01-01\n\n- a\n", "lead"),
    ("# Moybyte 0.2\n\ndate: 2026-01-01\nlead: x\n", "no bullets"),
    ("# Moybyte 0.2\n\ndate: 2026-01-01\nlead: x\n\n- a\n  ![](media/0.2/a.png)\n", "picture"),
    ("# Moybyte 0.2\n\ndate: 2026-01-01\nlead: x\n\n- a\n  ![a](http://x/a.png)\n", "picture"),
    ("# Moybyte 0.2\n\ndate: 2026-01-01\nlead: x\n\nstray\n", "expected"),
])
def test_notes_out_of_shape_are_named(text, why):
    with pytest.raises(rn.NotesError, match=why):
        rn.parse(text, "0.2")


@pytest.mark.parametrize("link", [
    "https://youtu.be/" + ID, "https://youtu.be/%s?si=abc123" % ID,
    "https://www.youtube.com/watch?v=" + ID, "https://youtube.com/watch?v=%s&t=3s" % ID,
    "https://youtube.com/shorts/" + ID])
def test_a_video_is_its_youtube_id_whichever_link_was_copied(link):
    item = rn.parse(TOP + FILM % ("What it shows", ' "Recorded on a PC"', link), "0.2")["items"][0]
    assert (item["video"], item["said"]) == (ID, "Recorded on a PC")
    assert (item["alt"], item["image"]) == ("What it shows", "media/0.2/a.webp")
    assert rn.parse(TOP + FILM % ("What it shows", "", link), "0.2")["items"][0]["said"] is None


@pytest.mark.parametrize("line", [
    FILM % ("a", "", "https://vimeo.com/123"), FILM % ("a", "", "https://youtu.be/short"),
    FILM % ("a", "", "http://youtu.be/" + ID), FILM % ("a", "", "https://youtu.be.evil.com/" + ID),
    FILM % ("", "", "https://youtu.be/" + ID), "  [![a](https://i.ytimg.com/x.webp)](https://youtu.be/%s)\n" % ID,
    FILM % ("a", "", "https://youtu.be/" + ID) * 2])
def test_a_video_that_is_none_of_that_is_named(line):
    with pytest.raises(rn.NotesError, match="line 7: a video is|line 8: a bullet has one"):
        rn.parse(TOP + line, "0.2")


def test_a_release_refuses_a_video_nobody_uploaded_and_the_draft_takes_it():
    line = FILM % ("What it shows", "", rn.NO_VIDEO)
    draft = "# Moybyte next\n\nlead: x\n\n- **A.** b\n" + line.replace("0.2", "next")
    with pytest.raises(rn.NotesError, match="not on YouTube yet"):
        rn.parse(TOP + line, "0.2")
    with pytest.raises(rn.NotesError, match="not on YouTube yet"):
        rn.from_draft(draft, "0.2", "2026-01-01")
    got = rn.from_draft(draft, "0.2", "2026-01-01", draft=True)
    assert "](media/0.2/a.webp)" in got
    assert rn.parse(got, "0.2", draft=True)["items"][0]["video"] == ""


@pytest.mark.parametrize("bullets", [
    ["w"] * (rn.MOST_BULLETS + 1), [" ".join(["w"] * (rn.MOST_WORDS + 1))],
    [" ".join(["w"] * rn.MOST_WORDS)] * (rn.MOST_TOTAL // rn.MOST_WORDS + 1)])
def test_a_draft_too_long_to_be_read_is_refused(bullets):
    head = "# Moybyte next\n\nlead: x\n\n"
    rn.from_draft(head + "- w\n", "0.2", "2026-01-01")
    with pytest.raises(rn.NotesError, match="too long"):
        rn.from_draft(head + "".join("- %s\n" % b for b in bullets), "0.2", "2026-01-01")


def test_a_video_is_our_still_and_a_plain_link_until_it_is_pressed():
    item = {"text": "**A.** b", "image": "media/0.2/a.webp", "alt": 'It "falls"', "video": ID,
            "said": "Recorded on a PC"}
    page = build.notes_body({"items": [item]}, "")
    assert 'href="https://youtu.be/%s"' % ID in page and 'data-video="%s"' % ID in page
    assert 'src="media/0.2/a.webp"' in page and "Recorded on a PC. Plays from YouTube." in page
    assert page.count('It &quot;falls&quot;') == 3      # the still's, the button's, the player's title
    assert "iframe" not in page and "nocookie" not in page and "ytimg" not in page


def test_the_notes_page_may_frame_the_player_and_load_nothing_else():
    page = build.notes_page(build.palette())
    policy = dict(d.strip().split(" ", 1) for d in build.NOTES_POLICY.split(";"))
    assert 'content="%s"' % build.NOTES_POLICY in page
    assert policy["default-src"] == "'none'" and policy["script-src"] == "'self'"
    assert policy["frame-src"] == "https://www.youtube-nocookie.com"
    assert [v for k, v in policy.items() if "http" in v] == [policy["frame-src"]]
    assert "<script>" not in page and " onclick" not in page      # the policy runs none


def test_a_bullet_takes_bold_and_https_links_and_escapes_the_rest():
    assert rn.inline('**A <b>.** see [the spec](https://spec.moybyte.com/) & '
                     '[x](javascript:alert(1))') == (
        '<b>A &lt;b&gt;.</b> see <a href="https://spec.moybyte.com/">the spec</a> &amp; '
        '[x](javascript:alert(1))')


def test_the_home_page_s_section_shows_the_release_and_its_pictures():
    notes = rn.read("0.24")
    html = build.whats_new_section(notes)
    assert "What&rsquo;s new in 0.24" in html and 'datetime="2026-12-18"' in html
    # a line and a link, not the notes: they live on whats-new/
    assert "<img " not in html and "<li>" not in html
    assert 'href="whats-new/#v0.24"' in html
    assert build.whats_new_section(None) == ""
    assert html in build.page(build.palette(), False, [], notes=notes)


def test_every_page_s_menu_leads_to_the_notes():
    pal = build.palette()
    assert '<a class="l" href="whats-new/">What\'s new</a>' in build.site_nav(pal)
    assert '<a class="l" href="/whats-new/">What\'s new</a>' in build.site_nav(pal, home="/", here="/console/")
    assert '<a class="l" href="./" aria-current="page">What\'s new</a>' in build.notes_page(pal)


def test_the_notes_page_lists_every_release_newest_first_with_its_pictures(tmp_path):
    build.write_whats_new(str(tmp_path), build.palette(), "dev")
    page = (tmp_path / "whats-new" / "index.html").read_text()
    at = [page.index('id="v%s"' % n) for n in rn.names()]
    assert at == sorted(at)
    assert 'href="../favicon.ico"' in page and 'href="../../">Stable site' in page
    for n in rn.names():
        for i in rn.read(n)["items"]:
            if i["image"]:
                assert (tmp_path / "whats-new" / i["image"]).is_file()
                assert 'src="%s"' % i["image"] in page
