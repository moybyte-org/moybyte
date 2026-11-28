"""tools/release_store.py seed: a GitHub release into its bucket folder,
unchanged, its body as notes.md, the indexes and manifests last, and a rerun
uploading only what the folder lacks."""

import hashlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import release_store  # noqa: E402
from release_fixtures import fake_store  # noqa: E402

FILES = {"tdeck-moybyte_tdeck_install.bin": b"\x00" * 300,
         "carts-tdeck.json": b'{"carts": []}',
         "latest-tdeck.json": b'{"version": 1}',
         "moybyte_web-ab12.moy.zip": b"PK zip"}


@pytest.fixture
def github(monkeypatch, tmp_path):
    """A GitHub release of FILES whose downloads `got` records."""
    got = []
    assets = {n: (len(b), hashlib.sha256(b).hexdigest()) for n, b in FILES.items()}
    monkeypatch.setattr(release_store, "_gh_release",
                        lambda tag, repo: (dict(assets), "what each board's image is"))

    def download(tag, repo, out):
        got.append(tag)
        for name, data in FILES.items():
            path = os.path.join(out, name)
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(data)
    monkeypatch.setattr(release_store, "_gh_download", download)
    return assets


def _logged():
    lines = []
    return lines, lines.append


def test_seed_copies_the_release_and_its_notes(github, monkeypatch, tmp_path):
    root = fake_store(monkeypatch, tmp_path / "bucket")
    puts = []
    store = release_store.Release("firmware-latest")
    real = store.put
    monkeypatch.setattr(store, "put", lambda paths: (puts.extend(map(os.path.basename, paths)),
                                                     real(paths)))
    lines, log = _logged()
    want = release_store.seed(store, "o/r", str(tmp_path / "dl"), log)
    folder = root / "firmware-latest"
    assert sorted(os.listdir(folder)) == sorted(list(FILES) + ["notes.md"])
    for name, data in FILES.items():
        assert (folder / name).read_bytes() == data
    assert (folder / "notes.md").read_text() == "what each board's image is\n"
    assert want["notes.md"] == len("what each board's image is\n")
    assert puts[-2:] == ["carts-tdeck.json", "latest-tdeck.json"]
    # A rerun uploads nothing the folder holds at its size.
    puts.clear()
    release_store.seed(store, "o/r", str(tmp_path / "dl"), log)
    assert puts == [] and "0 of 5 files to upload" in "\n".join(lines)


def test_seed_refuses_a_bad_download_and_a_stray_object(github, monkeypatch, tmp_path):
    root = fake_store(monkeypatch, tmp_path / "bucket")
    store = release_store.Release("firmware-beta")
    dl = tmp_path / "dl"
    dl.mkdir()
    (dl / "carts-tdeck.json").write_bytes(b'{"carts": [1]}')       # skipped, and wrong
    with pytest.raises(release_store.StoreError, match="carts-tdeck.json"):
        release_store.seed(store, "o/r", str(dl), _logged()[1])
    (dl / "carts-tdeck.json").write_bytes(FILES["carts-tdeck.json"])
    (root / "firmware-beta").mkdir()
    (root / "firmware-beta" / "old.bin").write_bytes(b"x")
    with pytest.raises(release_store.StoreError, match="old.bin"):
        release_store.seed(store, "o/r", str(dl), _logged()[1])
    assert os.listdir(root / "firmware-beta") == ["old.bin"]


def test_the_upload_order_puts_the_indexes_then_the_manifests_last():
    names = ["latest-p4.json", "a.bin", "carts-p4.json", "notes.md", "p4-source.json"]
    assert release_store.upload_order(names) == [
        "a.bin", "notes.md", "p4-source.json", "carts-p4.json", "latest-p4.json"]
