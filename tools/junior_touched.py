#!/usr/bin/env python3
"""The carts on a board that Editor Junior wrote into and nobody made in it.

    tools/junior_touched.py elecrow_p4                     # lists them; writes nothing
    tools/junior_touched.py elecrow_p4 --private own.md    # a cart not shipped goes there
    tools/junior_touched.py elecrow_p4 --repair moybyte.star_catcher.moy --backup DIR

A cart is held to the folder it was shipped as (`system_carts/`, and each
`--shipped DIR`): a `junior` field or an fps the shipped manifest has not is
Junior's, and beside them its art and code are compared. `--repair` puts one
shipped cart back: its manifest and what differs of its art and code, a scene
Junior added taken away, each first copied to `--backup`. Its config.json, its
saves and its journal stay. Any other cart is only listed.

`--net`, `--asked` and `--in-use` are `tools/board.py`'s.
"""

import argparse
import ast
import binascii
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = "manifest.json"
FILES = ("sprites.moygfx", "flags.moyflags", "map.moymap", "sounds.json", "blocks.json")

# Run on the console: a cart's fields, and every file's (size, crc).
LOOK = '''
def _jt(d):
    import os, binascii, json
    def crc(p):
        c = n = 0
        with open(p, 'rb') as f:
            while True:
                b = f.read(4096)
                if not b:
                    return (n, c & 0xffffffff)
                c = binascii.crc32(b, c)
                n += len(b)
    base = ws.carts_root + '/' + d
    names = os.listdir(base)
    with open(base + '/manifest.json') as f:
        man = json.loads(f.read())
    out = {}
    for n in names:
        if (n in %r or n[:5] == 'main.' or n[-7:] == '.moybak'):
            out[n] = crc(base + '/' + n)
    if 'scenes' in names:
        for n in os.listdir(base + '/scenes'):
            if n[0] != '.':
                out['scenes/' + n] = crc(base + '/scenes/' + n)
    log = {}
    try:
        with open(base + '/journal/journal.jsonl') as f:
            for l in f:
                i = l.find('"file": "')
                if i >= 0:
                    k = l[i + 9:l.index('"', i + 9)]
                    log[k] = log.get(k, 0) + 1
    except OSError:
        pass
    m = man.get('moybyte') or {}
    return (man.get('id'), man.get('version'), man.get('fps'), 'junior' in m, out, log)
ws._g['_jt'] = _jt
''' % ((MANIFEST,) + FILES,)
CARTS = ("[d for d in __import__('os').listdir(ws.carts_root) if d[-4:] == '.moy' or "
         "any(c.get('path') == ws.carts_root + '/' + d for c in ws.carts.all)]")


def shipped(dirs):
    """{folder: (its path, manifest, {file: [(size, crc), ...]})} of the carts
    published: a file as it lies there, and a .json as a console stores it."""
    out = {}
    for root in dirs:
        for at, _subs, names in os.walk(root):
            if MANIFEST not in names or os.path.basename(at) in out:
                continue
            with open(os.path.join(at, MANIFEST), encoding="utf-8") as f:
                man = json.load(f)
            have = {n for n in names if n in FILES or n.startswith("main.")}
            sc = os.path.join(at, "scenes")
            have |= {"scenes/" + n for n in (os.listdir(sc) if os.path.isdir(sc) else ())}
            crcs = {}
            for n in have:
                with open(os.path.join(at, n), "rb") as f:
                    b = f.read()
                crcs[n] = [(len(t), binascii.crc32(t)) for t in (b, stored(n, b))]
            out[os.path.basename(at)] = (at, man, crcs)
    return out


def stored(name, data):
    """A published file's bytes as a console's store holds them."""
    return json.dumps(json.loads(data)).encode() if name.endswith(".json") else data


def compare(row, ship):
    """What of a board's cart `row` (LOOK's) is not as `ship` was published:
    None where Junior left no mark, else {"fields", "files", "added", "version"}."""
    _id, version, fps, junior, files, _log = row
    _at, man, crcs = ship
    fields = {}
    if junior and "junior" not in (man.get("moybyte") or {}):
        fields["junior"] = True
    if fps != man.get("fps"):
        fields["fps"] = (fps, man.get("fps"))
    if not fields:
        return None
    mine = {n: c for n, c in files.items()
            if n != MANIFEST and not n.endswith((".moybak", ".mpy", ".luac"))}
    return {"fields": fields, "version": (version, man.get("version")),
            "files": sorted(n for n, c in crcs.items() if tuple(mine.get(n, ())) not in c),
            "added": sorted(set(mine) - set(crcs))}


class Board:
    def __init__(self, name, flags):
        self.name, self.flags = name, flags

    def run(self, verb, *args):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "board.py"), self.name, verb]
                           + self.flags + list(args), capture_output=True, text=True, timeout=300)
        if r.returncode:
            raise SystemExit("board.py %s: %s" % (verb, (r.stdout + r.stderr)[-600:]))
        return r.stdout

    def py(self, *exprs):
        got = [ln.split(" -> ", 1)[1] for ln in self.run("py", *exprs).splitlines() if " -> " in ln]
        if len(got) != len(exprs) or any(g.startswith("ERR") for g in got):
            raise SystemExit("the console answered %r" % got)
        return [ast.literal_eval(g) for g in got]

    def look(self):
        """{folder: LOOK's row} of every cart on the store."""
        self.run("py", "--exec", LOOK)
        dirs, out = self.py(CARTS)[0], {}
        for i in range(0, len(dirs), 6):
            part = dirs[i:i + 6]
            out.update(zip(part, self.py(*["ws._g['_jt'](%r)" % d for d in part])))
        self.run("py", "--exec", "ws._g.pop('_jt', None)")
        return out


def say(folder, row, got):
    f = got["fields"]
    bits = ["junior field"] if "junior" in f else []
    if "fps" in f:
        bits.append("fps %s, shipped %s" % f["fps"])
    if got["version"][0] != got["version"][1]:
        bits.append("version %s, shipped %s" % got["version"])
    if got["files"]:
        bits.append("differs: " + ", ".join(got["files"]))
    if got["added"]:
        bits.append("added: " + ", ".join(got["added"]))
    return "%s: %s; kept: %s" % (folder, "; ".join(bits), kept(row))


def kept(row):
    """What a .moybak or the journal still holds of the cart."""
    held = [n for n in row[4] if n.endswith(".moybak")]
    held += ["journal %s x%d" % kv for kv in sorted(row[5].items())]
    return ", ".join(held) or "nothing"


def repair(board, folder, row, ship, got, backup):
    if got["version"][0] != got["version"][1]:
        raise SystemExit("%s: version %s on the board, %s here: give the folder it was shipped "
                         "from with --shipped" % ((folder,) + got["version"]))
    base = "ws.carts_root + '/%s/'" % folder
    added = [n for n in got["added"] if n.startswith("scenes/")]
    for n in [MANIFEST] + [f for f in got["files"] if f in row[4]] + added:
        size = row[4][n][0]
        data = b"".join(board.py("(lambda f: (f.seek(%d), f.read(2048), f.close())[1])"
                                 "(open(%s + %r, 'rb'))" % (at, base, n))[0]
                        for at in range(0, size, 2048))
        if (len(data), binascii.crc32(data)) != tuple(row[4][n]):
            raise SystemExit("%s: %s did not come across whole; nothing changed" % (folder, n))
        to = os.path.join(backup, folder, n)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with open(to, "wb") as f:
            f.write(data)
    for n in got["files"] + [MANIFEST]:             # the manifest last: until then it is still named
        with open(os.path.join(ship[0], n), "rb") as f:
            data = stored(n, f.read())
        put = "(lambda f: (f.write(%r), f.close())[0])(open(%s + '.jt', %r))"
        board.py(*[put % (data[i:i + 700], base, "ab" if i else "wb")
                   for i in range(0, max(1, len(data)), 700)])
        board.py("__import__('os').rename(%s + '.jt', %s + %r)" % (base, base, n))
    if added:
        board.py(*["__import__('os').remove(%s + %r)" % (base, n) for n in added])
    board.py("ws.carts.synced([%r]) and None" % folder)
    row = board.look()[folder]
    left = compare(row, ship)
    print("%s: %s" % (folder, "as shipped" if left is None else "NOT whole: %r" % left))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("board")
    p.add_argument("--shipped", action="append", default=[], metavar="DIR")
    p.add_argument("--private", metavar="FILE", help="where a cart that was not shipped is named")
    p.add_argument("--repair", metavar="FOLDER")
    p.add_argument("--backup", metavar="DIR")
    for f in ("--net", "--asked", "--in-use"):
        p.add_argument(f, action="store_true")
    a = p.parse_args(argv)
    if a.repair and not a.backup:
        p.error("--repair needs --backup")
    flags = [f for f, on in (("--net", a.net), ("--asked", a.asked), ("--in-use", a.in_use)) if on]
    board, ships = Board(a.board, flags), shipped(a.shipped + [os.path.join(ROOT, "system_carts")])
    rows = board.look()
    if a.repair:
        ship, row = ships.get(a.repair), rows.get(a.repair)
        got = compare(row, ship) if row and ship else None
        if got is None:
            raise SystemExit("%s: not a shipped cart Junior wrote into" % a.repair)
        repair(board, a.repair, row, ship, got, a.backup)
        return
    own = []
    for folder, row in sorted(rows.items()):
        if folder in ships:
            got = compare(row, ships[folder])
            if got:
                print(say(folder, row, got))
        elif row[3]:
            own.append("- %s: %s: junior field, fps %s, %s; kept: %s" % (
                a.board, folder, row[2], "has blocks" if "blocks.json" in row[4] else "no blocks", kept(row)))
    print("%s: %d carts read, %d not shipped with a junior field" % (a.board, len(rows), len(own)))
    if own and a.private:
        with open(a.private, "a", encoding="utf-8") as f:
            f.write("\n".join(own) + "\n")


if __name__ == "__main__":
    main()
