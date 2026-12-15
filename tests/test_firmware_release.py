"""The delivery pipeline: a build -> the `firmware-latest` release -> the website.

Two programs have to agree on one thing here. tools/publish_firmware_release.py
flattens each board's image into a release file (`<board>-<image>`, because
a release is one flat folder), and tools/fetch_ci_firmware.py unflattens it
again into the per-board tree site/build.py reads. Nothing in between checks
that they still agree -- a rename on either side would publish a page whose
flash buttons quietly vanish.

So this runs the whole path over the bucket as a folder (release_fixtures):
stage files the way the publisher would, hold them the way a release does,
fetch them back, and build the site from the result. What is asserted at the
end is the manifest the BROWSER reads.
"""

import glob
import importlib.util
import json
import os
import re
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


publish = _load("tools/publish_firmware_release.py", "_moy_publish")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import gen_web_blob as gwb  # noqa: E402
import web_pack  # noqa: E402
from release_fixtures import fake_store  # noqa: E402
fetch = _load("tools/fetch_ci_firmware.py", "_moy_fetch")
build = _load("site/build.py", "_moy_site_build")

# What the publisher writes into the release, as the build's environment names it.
ENV = {
    "GITHUB_SHA": "abc1234def5678000000000000000000000000ff",
    "GITHUB_REF_NAME": "master",
}
LABEL = "0.21.1"


@pytest.fixture
def released(tmp_path, monkeypatch):
    """A fake `firmware-latest` release, staged by the real publisher."""
    artifacts = tmp_path / "artifacts"
    for board in build.BOARDS:
        folder = artifacts / ("moybyte-firmware-%s" % board["id"])
        folder.mkdir(parents=True)
        for _kind, name in build.downloads(board):
            (folder / name).write_bytes(
                b"IMAGE:" + board["id"].encode() + bytes(range(256)))
        (folder / "decoy.bin").write_bytes(b"\xff" * 32)
        # The build's stamp (build.sh's ota_build.json), which names its release.
        (folder / publish.OTA_STAMP).write_text(json.dumps(
            {"channel": "stable", "version": 21, "label": LABEL, "board": board["id"]}))

    release = fake_store(monkeypatch, tmp_path / "bucket") / fetch.RELEASE_TAG
    release.mkdir()
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    staged = publish.stage(build.BOARDS, str(artifacts), str(release))
    assert len(staged) == len(build.BOARDS)
    return release


def test_board_ids_survive_being_an_asset_prefix():
    """`<board>-<image>` is split on the first dash on the way back."""
    for board in build.BOARDS:
        assert "-" not in board["id"], board["id"]


def test_the_publisher_names_assets_the_fetcher_can_read(released):
    names = sorted(os.listdir(str(released)))
    for board in build.BOARDS:
        for _kind, name in build.downloads(board):
            assert "%s-%s" % (board["id"], name) in names
        assert "%s-source.json" % board["id"] in names
    src = json.load(open(os.path.join(str(released), "tdeck-source.json")))
    assert src["commit"] == ENV["GITHUB_SHA"]
    assert src["built"].endswith("Z")


def test_round_trip_to_the_page_the_browser_reads(released, tmp_path):
    out = tmp_path / "ci-firmware"
    sys.argv = ["fetch_ci_firmware.py", "--out", str(out)]
    assert fetch.main() == 0

    # Unflattened: the per-board tree site/build.py expects.
    for board in build.BOARDS:
        image = out / board["id"] / build.downloads(board)[0][1]
        assert image.exists(), "release asset did not land as %s" % image
        assert image.read_bytes().startswith(b"IMAGE:" + board["id"].encode())
        src = json.load(open(str(out / board["id"] / "source.json")))
        assert src["commit"] == ENV["GITHUB_SHA"]

    site = tmp_path / "_site"
    sys.argv = ["build.py", "--out", str(site), "--no-player",
                "--firmware", str(out)]
    build.main()
    manifest = json.load(open(str(site / "firmware" / "manifest.json")))
    assert [b["id"] for b in manifest["boards"]] == [b["id"] for b in build.BOARDS]
    for entry, board in zip(manifest["boards"], build.BOARDS):
        assert entry["file"] == build.downloads(board)[0][1]
        assert entry["offset"] == board["offset"]
        assert entry["commit"] == ENV["GITHUB_SHA"]
        assert entry["size"] == os.path.getsize(str(site / entry["url"]))
    html = open(str(site / "index.html"), encoding="utf-8").read()
    assert ENV["GITHUB_SHA"][:7] in html          # the page names its build


def test_every_card_names_its_release_the_c3_with_no_manifest_too(released, tmp_path):
    """Every card's channel switch names each channel by its release
    ("Latest 0.21.1"): the OTA manifest's label where the board has one, and
    source.json's, which the publisher writes from the build's stamp, on the
    C3, which has none. The release is fetched as both channels, as the site
    publishes them, so the switch is on the page."""
    out = tmp_path / "ci-firmware"
    sys.argv = ["fetch_ci_firmware.py", "--out", str(out / "stable")]
    assert fetch.main() == 0
    shutil.copytree(str(out / "stable"), str(out / "beta"))
    assert not (out / "stable" / "c3_zero" / "manifest.json").exists()
    assert json.load(open(str(out / "stable" / "c3_zero" / "source.json")))["label"] == LABEL
    site = tmp_path / "_site"
    sys.argv = ["build.py", "--out", str(site), "--no-player", "--firmware", str(out)]
    build.main()
    manifest = json.load(open(str(site / "firmware" / "manifest.json")))
    c3 = next(b for b in manifest["boards"] if b["id"] == "c3_zero")
    assert [b["version"] for b in c3["builds"]] == [LABEL] * 4
    html = open(str(site / "index.html"), encoding="utf-8").read()
    for board in build.BOARDS:
        card = html[html.index('data-board="%s"' % board["id"]):]
        card = card[:card.index("</li>")]
        for chan, label in (("stable", "Latest"), ("beta", "Dev")):
            assert 'value="%s"' % chan in card, (board["id"], chan)
            assert '> %s <span class="ver">%s</span></label>' % (label, LABEL) in card, (
                board["id"], label)


def test_a_board_missing_from_the_release_is_left_alone(tmp_path, monkeypatch):
    """A single-board dispatch must not withdraw the other board's image."""
    artifacts = tmp_path / "artifacts"
    only = build.BOARDS[1]
    folder = artifacts / ("moybyte-firmware-%s" % only["id"])
    folder.mkdir(parents=True)
    (folder / build.downloads(only)[0][1]).write_bytes(b"one board only")
    release = tmp_path / "release"
    release.mkdir()
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    staged = publish.stage(build.BOARDS, str(artifacts), str(release))
    assert [b["id"] for b, _, _ in staged] == [only["id"]]
    # Nothing for the other board is staged, so the upload cannot replace or
    # remove what is already published for it.
    assert not [n for n in os.listdir(str(release))
                if n.startswith(build.BOARDS[0]["id"] + "-")]


def test_the_publish_collects_what_the_publisher_reads(tmp_path, monkeypatch):
    """tools/release_publish.py's artifacts are the folders the publisher
    reads: one per board, named by its OTA id, holding its dist/'s images
    and the stamps beside them."""
    import release_publish
    assert publish.TAG == fetch.RELEASE_TAG
    for ota, d in release_publish.board_caps.board_dirs().items():
        assert release_publish.dist_dir(d).startswith(ROOT + os.sep), ota
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in ("moybyte_tdeck.bin", "moybyte_tdeck_app.bin", publish.OTA_STAMP,
                 web_pack.PACK_FILE, "build.log"):
        (dist / name).write_bytes(b"x")
    monkeypatch.setattr(release_publish, "dist_dir", lambda d: str(dist) if d == "T" else "none")
    out = tmp_path / "artifacts"
    assert release_publish.collect({"tdeck": "T", "p4": "P"}, str(out)) == ["tdeck"]
    assert sorted(os.listdir(str(out))) == ["moybyte-firmware-tdeck"]
    assert sorted(os.listdir(str(out / "moybyte-firmware-tdeck"))) == sorted(
        ["moybyte_tdeck.bin", "moybyte_tdeck_app.bin", publish.OTA_STAMP, web_pack.PACK_FILE])


def test_every_tree_an_image_is_built_from_triggers_a_build():
    """A push that changes firmware must BUILD firmware.

    The filter began as firmware/ + runtime/ + system_carts/ and stayed that way
    after the 2026-08-17 refactor moved the device tier and the C modules to the
    repo root -- so a change to `device/` or `native/` is compiled into every
    board's image and triggered nothing at all. Found 2026-08-20: the OTA
    payload fix (device/moy_ota.py) landed on dev, no beta was built, and it
    reached an image only because the release merge dragged firmware paths along
    with it.

    This fails by publishing NOTHING, which is the kind of failure nobody
    notices -- hence a test rather than a comment."""
    wf = open(os.path.join(ROOT, ".github", "workflows", "firmware-build.yml"),
              encoding="utf-8").read()
    head = wf.split("workflow_dispatch:", 1)[0]      # the push filter only
    for tree in ("firmware/**", "runtime/**", "system_carts/**",
                 "device/**", "native/**", "patches/**"):
        assert '"%s"' % tree in head, (
            "%s is compiled or frozen into board images but does not trigger a "
            "build -- a change there would publish nothing" % tree)


# -- the two channels are the two branches ----------------------------------
#
# `dev` publishes beta images and `master` publishes the ones people get. The
# tests below are about the seam where that can silently break: an image that
# introduces itself with the wrong channel, a manifest advertising a version its
# image does not carry (which offers the same install forever), or a beta asset
# reaching the site's flasher.

STAMP = {"channel": "unstable", "version": 1754161200, "label": "beta 2026-08-02 18:00"}


def _load_moy_ota():
    return _load("device/moy_ota.py",
                 "_moy_ota_device")


def _artifacts_with_ota(tmp_path, stamp=STAMP, board="tdeck", app=True):
    """An artifacts folder as the build job uploads it: the flashable image, the
    OTA app image, and build.sh's identity stamp beside them."""
    folder = tmp_path / "artifacts" / ("moybyte-firmware-%s" % board)
    folder.mkdir(parents=True)
    spec = next(b for b in build.BOARDS if b["id"] == board)
    (folder / spec["images"][0]).write_bytes(b"IMAGE:" + board.encode())
    if app:
        # The page its build writes beside it, named in the image.
        asset = folder / "page.html"
        asset.write_bytes(b"<p>" + board.encode())
        data, named = gwb.pack([("index.html.gz", str(asset), 4 + len(board), "-")])
        asset.unlink()
        (folder / web_pack.PACK_FILE).write_bytes(data)
        (folder / publish.OTA_IMAGES[board]).write_bytes(
            b"\xe9APP:" + board.encode() * 8 + named)
    if stamp is not None:
        (folder / publish.OTA_STAMP).write_text(json.dumps(dict(stamp, board=board)))
    return tmp_path / "artifacts"


def test_each_channel_rolls_its_own_release():
    assert publish.CHANNELS["stable"]["tag"] == fetch.RELEASE_TAG
    assert publish.CHANNELS["unstable"]["tag"] != fetch.RELEASE_TAG
    # ... which is what keeps a dev build off the site: the fetcher (and so the
    # page's flasher) only ever reads the stable tag.
    assert publish.CHANNELS["stable"]["branch"] == "master"
    assert publish.CHANNELS["unstable"]["branch"] == "dev"


def test_a_dev_build_s_image_is_refused_by_the_publisher(tmp_path):
    """A build with no channel chosen stamps itself a dev build, whose own
    index is the dev channel's (moy_ota.FIRMWARE_DEV): published, its
    console would list none of the release's official carts or its add-on."""
    artifacts = _artifacts_with_ota(tmp_path, stamp=dict(STAMP, dev=True))
    out = tmp_path / "release"
    out.mkdir()
    with pytest.raises(web_pack.PageError, match="dev build"):
        publish.stage_ota("firmware-beta", "unstable", str(artifacts), str(out))
    refused = []
    assert publish.stage_ota_all("firmware-beta", "unstable", str(artifacts), str(out),
                                 refused) == {}
    assert refused == ["tdeck"]


def test_the_ota_manifest_describes_the_app_image_not_the_flashed_one(tmp_path):
    """An OTA writes the app slot; the site flashes the whole chip at 0x0. The
    manifest must point at the former -- handing a device a 0x0 image would
    write a bootloader into an app partition."""
    artifacts = _artifacts_with_ota(tmp_path)
    out = tmp_path / "release"
    out.mkdir()
    manifest = publish.stage_ota("firmware-beta", "unstable", str(artifacts), str(out))
    name = "tdeck-%s" % publish.OTA_IMAGES["tdeck"]
    assert manifest["url"].endswith("/firmware-beta/" + name)
    assert manifest["filename"] == name
    assert (out / name).exists()
    assert (out / publish.manifest_name("tdeck")).exists()
    # size + sha256 are of the bytes actually staged, not of anything remembered.
    payload = (out / name).read_bytes()
    assert manifest["size"] == len(payload)
    on_disk = json.load(open(str(out / publish.manifest_name("tdeck"))))
    assert on_disk == manifest

    flashed = next(b for b in build.BOARDS if b["id"] == "tdeck")["images"][0]
    assert publish.OTA_IMAGES["tdeck"] != flashed


def test_the_manifest_version_is_the_one_baked_into_the_image(tmp_path):
    """A beta's version is a build-time epoch. Re-deriving it at publish time
    would advertise a number the image does not carry, so every check after the
    install would offer that same install again."""
    artifacts = _artifacts_with_ota(tmp_path)
    out = tmp_path / "release"
    out.mkdir()
    manifest = publish.stage_ota("firmware-beta", "unstable", str(artifacts),
                                 str(out))
    assert manifest["version"] == STAMP["version"]
    assert manifest["label"] == STAMP["label"]
    assert manifest["channel"] == "unstable"


def test_the_image_says_which_channel_it_is(tmp_path, capsys):
    """Publisher and image disagreeing means the build was stamped for the other
    channel. The image is what the device will run, so it wins -- loudly."""
    artifacts = _artifacts_with_ota(tmp_path)          # stamped unstable
    out = tmp_path / "release"
    out.mkdir()
    manifest = publish.stage_ota("firmware-latest", "stable", str(artifacts),
                                 str(out))
    assert manifest["channel"] == "unstable"
    assert "WARNING" in capsys.readouterr().out


def test_a_board_without_an_app_image_leaves_its_manifest_alone(tmp_path):
    """Same rule as an unbuilt board's flashable image: publish nothing rather
    than something stale."""
    artifacts = _artifacts_with_ota(tmp_path, stamp=None, app=False)
    out = tmp_path / "release"
    out.mkdir()
    assert publish.stage_ota("firmware-latest", "stable", str(artifacts),
                             str(out)) is None
    assert os.listdir(str(out)) == []


def test_each_board_gets_its_own_manifest_and_payload(tmp_path):
    """An OTA payload is an app-partition image -- Xtensa on the T-Deck, RISC-V
    on the P4 -- so one manifest per board, named for it, and the board is IN
    the manifest (and inside the signature) so neither can be served as the
    other."""
    artifacts = _artifacts_with_ota(tmp_path)
    _artifacts_with_ota(tmp_path, board="p4")
    out = tmp_path / "release"
    out.mkdir()
    got = publish.stage_ota_all("firmware-beta", "unstable", str(artifacts),
                                str(out))
    assert set(got) == {"tdeck", "p4"}
    for board, manifest in got.items():
        assert manifest["board"] == board
        assert (out / publish.manifest_name(board)).exists()
        assert manifest["filename"] == "%s-%s" % (board, publish.OTA_IMAGES[board])
    assert got["tdeck"]["sha256"] != got["p4"]["sha256"]


def _matrix_rows():
    """{matrix board: its firmware dir}, the build job's include rows."""
    wf = open(os.path.join(ROOT, ".github", "workflows", "firmware-build.yml"),
              encoding="utf-8").read()
    return dict(re.findall(r"^\s+- board: (\S+)\n\s+dir: (\S+)", wf, re.M))


def _app_slots(board_dir):
    """The app partitions' subtypes of the table a board's sdkconfig names."""
    sdk, = glob.glob(os.path.join(ROOT, board_dir, "boards", "*", "sdkconfig.board"))
    name = re.search(r'^CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="([^"]+)"',
                     open(sdk, encoding="utf-8").read(), re.M).group(1)
    rows = []
    with open(os.path.join(os.path.dirname(sdk), os.path.basename(name))) as f:
        for line in f:
            row = [c.strip() for c in line.split("#", 1)[0].split(",")]
            if len(row) >= 3 and row[0]:
                rows.append((row[1], row[2]))
    return {sub for kind, sub in rows if kind == "app"}, ("data", "ota") in rows


def test_every_board_ci_builds_publishes_by_its_partition_table():
    """A board CI builds and the publisher does not name publishes nothing (a
    warning in a log nobody reads): the CoreS3 SE and the Elecrow P4 built
    green for weeks with no manifest, image or add-on on the release. So each
    matrix row is in OTA_IMAGES or NO_OTA, and which one is its partition
    table's answer: otadata and two OTA slots take a payload, and so do
    otadata and one OTA slot beside the installer in `factory` (#385,
    native/moy_installer); anything else cannot. The payload is the app image
    build.sh writes beside the merged one board.toml's `[flash] image`
    names."""
    from tools import board_config
    rows = _matrix_rows()
    assert rows and set(rows) == set(publish.OTA_IMAGES) | set(publish.NO_OTA)
    assert not set(publish.OTA_IMAGES) & set(publish.NO_OTA)
    for board, board_dir in rows.items():
        slots, otadata = _app_slots(board_dir)
        dual = otadata and ({"ota_0", "ota_1"} <= slots or slots == {"factory", "ota_0"})
        assert dual == (board in publish.OTA_IMAGES), (board, sorted(slots))
        image = str(board_config.load(os.path.join(ROOT, board_dir))["flash"]["image"])
        app = (publish.OTA_IMAGES if dual else publish.NO_OTA)[board]
        assert app == os.path.basename(image)[:-len(".bin")] + "_app.bin", board


def test_the_device_looks_where_ci_publishes():
    """moy_ota's baked defaults and the publisher's asset URLs are two halves of
    one contract, written in two languages and never executed together."""
    moy_ota = _load_moy_ota()
    assert set(moy_ota.DEFAULT_CHANNEL_RELEASES) == set(publish.CHANNELS)
    for channel, spec in publish.CHANNELS.items():
        for board in publish.OTA_IMAGES:
            want = publish.asset_url(spec["tag"], publish.manifest_name(board))
            got = moy_ota.default_manifest_url(channel, board)
            assert got == want, (channel, board)


def test_the_workflows_keep_the_branches_apart():
    wf = open(os.path.join(ROOT, ".github", "workflows", "firmware-build.yml"),
              encoding="utf-8").read()
    # The channel is derived from the ref, so a dev build cannot introduce
    # itself to a device as a stable release.
    assert "MOYBYTE_OTA_CHANNEL: ${{ github.ref == 'refs/heads/master' " \
           "&& 'stable' || 'unstable' }}" in wf
    # A push builds master alone: a push to dev runs no workflow, and no
    # workflow publishes (the channels publish from tools/release_publish.py).
    assert "branches: [master]" in wf
    assert "python3 tools/publish_firmware_release.py" not in wf
    # The stamp has to reach the artifact or a manifest's version is a guess.
    assert publish.OTA_STAMP in wf
    assert "path: out/*\n" in wf
    # EVERY board's stamp, not just the one whose dist/ lives under firmware/.
    # Collecting only the T-Deck's published a P4 beta whose manifest said
    # "unstable" over an image stamped "stable v2" -- so a P4 on the beta
    # channel was offered that same install on every check, forever.
    for board, path in (("tdeck", "dist/tdeck_mainline"),
                        ("p4", "dist/p4")):
        assert "cp %s/%s out/" % (path, publish.OTA_STAMP) in wf, board

    site = open(os.path.join(ROOT, "tools", "site_local.sh"), encoding="utf-8").read()
    # The site is two: this tree at the root, dev's under dev/ with its own
    # channel. Every deploy replaces the whole site, so every run builds both.
    assert '"${PY}" site/build.py --out "${OUT}"' in site
    assert '"${DEV}/site/build.py" --channel dev --out "${OUT}/dev"' in site
    assert site.index('site/build.py --out "${OUT}"') < \
        site.index('"${DEV}/site/build.py" --channel dev'), "the stable build replaces the folder whole"


# -- the notes name every board, and name them in Markdown --------------------


def test_the_release_notes_offer_a_cable_command_for_every_board():
    """The block was hand-written until 2026-08-30 and had drifted exactly the
    way a hand-written copy of a growing list does: it named the T-Deck and the
    P4 while four boards were being published, so a Guition or a Zero owner was
    told there was no cable command for their board. It is derived now, from
    the same BOARDS table the row list above it comes from."""
    block = publish.cable_block(publish.boards_table())
    for board in build.BOARDS:
        assert board["cli"] in block, board["id"]
    assert block.count("make firmware-flash") == len(build.BOARDS)


def test_board_names_reach_the_notes_as_markdown_not_html():
    """site/build.py's labels are HTML source, because their home is a web page.
    Release notes render as Markdown, where `3.5&Prime;` is just those nine
    characters -- which is how every release before 2026-08-30 named the
    Guition."""
    for board in build.BOARDS:
        assert "&" not in publish.label(board), (
            "%s reaches the notes carrying an HTML entity" % board["id"])
    # ...and the unescaping is real, not a table that happens to be plain: at
    # least one label must actually contain an entity, or this proves nothing.
    assert any("&" in b["label"] for b in build.BOARDS), (
        "no label carries an entity any more -- this check has stopped biting")


def test_a_beta_board_is_named_beta_in_the_notes(tmp_path, monkeypatch):
    """The release notes carry the same `beta` reason the flasher card shows."""
    monkeypatch.setattr(publish, "existing_source", lambda *a: None)
    boards = publish.boards_table()
    body = publish.notes("firmware-beta", "unstable", boards, str(tmp_path),
                         "https://example/")
    for board in boards:
        if "beta" in board:
            assert "%s (beta)" % publish.label(board) in body
            assert board["beta"] in body
        else:
            assert "%s (beta)" % publish.label(board) not in body


def test_an_image_its_manifest_does_not_hash_is_refused(released, tmp_path):
    """The fetch holds an image to the sha256 its board's manifest names,
    and refuses the release when the bucket's copy is another file."""
    import hashlib
    name = "tdeck-%s" % build.downloads(build.BOARDS[0])[0][1]
    good = hashlib.sha256((released / name).read_bytes()).hexdigest()
    manifest = released / "latest-tdeck.json"
    manifest.write_text(json.dumps({"filename": name, "sha256": good}))
    sys.argv = ["fetch_ci_firmware.py", "--out", str(tmp_path / "ok"), "--board", "tdeck"]
    assert fetch.main() == 0
    manifest.write_text(json.dumps({"filename": name, "sha256": "0" * 64}))
    sys.argv = ["fetch_ci_firmware.py", "--out", str(tmp_path / "bad"), "--board", "tdeck"]
    assert fetch.main() == 1


def test_the_notes_name_a_cable_manifest_s_image(tmp_path, monkeypatch):
    """A board with no OTA slot publishes a cable manifest, and the notes name
    its app image rather than look for an OTA one it has none of."""
    monkeypatch.setattr(publish, "existing_source", lambda *a: None)
    boards = publish.boards_table()
    manifests = {b: {"label": "x", "version": 1} for b in publish.NO_OTA}
    body = publish.notes("firmware-beta", "unstable", boards, str(tmp_path),
                         "https://example/", manifests)
    for b, image in publish.NO_OTA.items():
        assert "`%s-%s`" % (b, image) in body
