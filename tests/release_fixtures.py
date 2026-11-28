"""tools/release_store.py's Release over a folder: the bucket as `root`, a
release as its subfolder, an object's publication time as its file's mtime.
`fake_store(monkeypatch, root)` puts it in the tools' place."""

import os
import shutil

import release_store


class FolderRelease:
    root = None

    def __init__(self, tag, local=None, bucket=None):
        self.tag = tag
        self.dir = os.path.join(self.root, tag)

    def listing(self):
        if not os.path.isdir(self.dir):
            return {}
        return {n: (os.path.getsize(os.path.join(self.dir, n)),
                    os.path.getmtime(os.path.join(self.dir, n)))
                for n in os.listdir(self.dir)}

    local = None

    def download(self, name, path, when=None, size=None, sha256=None):
        src = os.path.join(self.dir, name)
        if not os.path.exists(src):
            return False
        with open(src, "rb") as f:
            wrong = release_store._mismatch(f.read(), size, sha256)
        if wrong:
            raise release_store.StoreError("%s/%s %s" % (self.tag, name, wrong))
        shutil.copyfile(src, path)
        if when is not None:
            os.utime(path, (when, when))
        return True

    def read(self, name):
        src = os.path.join(self.dir, name)
        if not os.path.exists(src):
            return None
        with open(src, "rb") as f:
            return f.read()

    def put(self, paths):
        os.makedirs(self.dir, exist_ok=True)
        for path in paths:
            shutil.copyfile(path, os.path.join(self.dir, os.path.basename(path)))

    def delete(self, names):
        for name in names:
            os.remove(os.path.join(self.dir, name))


def fake_store(monkeypatch, root):
    """The bucket as the folder `root`: -> the folder."""
    os.makedirs(str(root), exist_ok=True)
    cls = type("Release", (FolderRelease,), {"root": str(root)})
    monkeypatch.setattr(release_store, "Release", cls)
    return root
