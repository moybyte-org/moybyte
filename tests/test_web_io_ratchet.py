"""The browser's JavaScript does I/O; the console's decisions are the VM's
(owner, 2026-11-08; docs/moycore_direction.md section 3, the audit).

A rule copied into JavaScript is a second implementation that drifts: Notes'
NameError came from the browser's own re-seed rule disagreeing with the
board's. `moy_store.mjs` holds no rule of its own: what a path, a name, a song
or a root is comes from the VM through the worker's `bind` (bindStore). This
holds it there:

  * `EXPORTS` -- the store's whole exported surface. The list only SHRINKS: a
    new export is new surface for a rule to grow back on.
  * `INTERNAL` -- its unexported names, the OPFS plumbing.
  * `WORDS` -- every string literal the store holds. A file, folder or suffix
    named here would be a layout rule, and the VM's registry hands those in;
    the store's own words are its op reasons, its keeper's file names (OPFS
    has no rename: `commitFile`, `commitInstall`) and the browser's API.
  * no regular expression but the channel's word: a channel is a page's
    (site/build.py), and no console has one.
  * `NUMBERS` -- every number the store holds, and no test of where a slash
    falls: how deep a store is read and which of its files are the kid's
    are the VM's rules (`folder`, `path`), never a count of segments here.

And worker.js may call only exported names on the store, names no file kind
by its suffix (what a dropped file is, is web_boot.drop_kind's call), no
store's endpoint (the registry's) and no path of the VFS (web_vfs, and the
jobs that name their spool), and no rule that moved into the VM comes back
under its old name.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "firmware" / "web_runner"

EXPORTS = (
    # the VM's rules, handed in (worker.js, bindStore)
    "bind", "skipName", "skipLocal", "roots", "rootById",
    # bytes
    "fromBase64", "toBase64", "fileData",
    # the mode probe and the browser's keep
    "probeMode", "requestPersistence", "storageNote", "CHANNEL_DIR_PREFIX", "channelNav",
    # the stores
    "openStore", "applyOps", "readAll", "seed", "removeFile",
    "songs", "songFile", "keepFile", "moveFile",
    "commitInstall", "recoverInstalls", "writeRecord", "readRecord",
    "commitWritten", "dropWritten", "readWritten",
)

INTERNAL = (
    "rules", "partsIn", "mbytes", "enc", "strict", "dirFor", "namedAt", "writeText",
    "writeIn", "writeUnder", "copyTree", "removeAt", "applyOne", "asValue", "walk", "readMarker",
    "rollForward", "PART", "rollFile", "hasFile", "commitFile", "dropFile",
    "settleFiles", "POURED", "pouredAt", "dropPoured",
    # OPFS's shape over IndexedDB, where a context has no OPFS (plain http)
    "IDB_NAME", "idbErr", "idbReq", "idbChildren", "idbGet", "idbDone", "idbPut",
    "BLOB_MIN", "idbData", "idbBlobs",
    "idbFile", "idbDir", "idbNav", "pageNav",
)

WORDS = {
    "", " ", "/", "MB", "utf-8",
    # the browser's vocabulary
    "string", "number", "object", "function", "file", "directory",
    "GET", "POST", "Content-Type", "application/json", "sync",
    "granted", "denied", "unsupported", "kept", "evictable",
    "evictable (cannot ask here)",
    # IndexedDB's and OPFS's own words, for OPFS's shape over IndexedDB, and
    # its database and object store
    "readonly", "readwrite", "path", "dir", "\\uffff", "/\\uffff",
    "NotFoundError", "TypeMismatchError", "InvalidModificationError", "moy-files", "fs",
    # the two modes, and the store a store opens by default
    "board", "site", "carts",
    # the keeper's own files in OPFS, and the channel's directory
    "~part", "~done", ".commit", "channel-", "poured", "-", "QuotaExceededError",
    # an op's or a keeper's refusal
    "not an op", "bad path", "not a Trash path", "not there", "bad dc target", "no staged parts", "no bytes",
    "no text", "bad folder ", "bad file ", "bad written file ",
}

CHANNEL_WORD = r"/^[a-z][a-z0-9-]{0,31}$/"

NUMBERS = {
    "0", "1",
    "0x8000",                       # base64's chunk of bytes
    "65536",                        # a row's bytes kept as a Blob (BLOB_MIN)
    "4194304",                      # a big file's bytes in memory at a time
    "1048576", "10",                # a size in MB, one decimal below ten
    "403", "404", "405", "501",     # the mode probe's HTTP statuses
}

# The rules that moved into the VM; none may come back under its old name.
MOVED = (
    "systemSeeds", "cartVersion", "preserved", "RESEED_PRESERVE",
    "crc32", "CRC_TABLE", "zipStore", "inflateRaw", "unzip", "zipTopDir",
    "cartBase", "uniqueCartDir", "themeOf", "themeName", "THEME_NAME_MAX",
    "uniqueThemeDir", "landedTheme", "renamedTheme", "p8Base", "walkVfs",
    "SKIP_DIRS", "SKIP_FILES", "SKIP_SUFFIXES", "SITE_SKIP_DIRS", "SITE_SKIP_FILES",
    "skipIn", "BINARY_FILES", "BINARY_SUFFIXES", "isBinary", "ROOTS", "isEmpty",
    "safeSegments", "localParts", "plainName", "writtenName", "isSong",
    "MUSIC_DIR", "RECORD_NAME", "STAGE_DIR", "WRITTEN_ROOT", "RECORD_VFS",
    "WRITTEN_VFS", "openWritten", "setSkip", "setRoots", "isP8Drop",
    "CARTS_ROOT", "SEED_VFS", "P8_TMP", "NET_DIR", "MEDIA_LIST", "segPath",
)

_TOP = re.compile(r"^(export\s+)?(?:(?:async\s+)?function\*?|const|let|var)\s+"
                  r"([A-Za-z_$][\w$]*)", re.M)


def _store():
    return (WEB / "moy_store.mjs").read_text(encoding="utf-8")


def _code(src):
    """`src` without its comments (a line comment is never inside a literal
    in these modules: none holds a "//")."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(^|[^:\"'])//.*$", r"\1", src, flags=re.M)


def _names(path):
    return {m.group(2) for m in _TOP.finditer(path.read_text(encoding="utf-8"))}


def test_the_store_exports_only_its_filed_surface():
    found = _TOP.findall(_store())
    exported = {n for e, n in found if e}
    internal = {n for e, n in found if not e}
    assert exported - set(EXPORTS) == set(), (
        "a new export of moy_store.mjs: the store's surface only shrinks, and a "
        "rule it would carry is the VM's (bind)")
    assert set(EXPORTS) - exported == set(), "an export left the store: drop it here too"
    assert internal - set(INTERNAL) == set(), (
        "a new name in moy_store.mjs: file it in INTERNAL when it is plumbing")
    assert set(INTERNAL) - internal == set(), "a name left the store: drop it here too"


def test_the_store_names_no_file_and_matches_no_pattern():
    code = _code(_store())
    words = set(re.findall(r'"((?:[^"\\]|\\.)*)"', code))
    assert words - WORDS == set(), (
        "a new string in moy_store.mjs: a file, folder or suffix it names is a "
        "layout rule the VM's registry hands in (moy_sync.roots_json)")
    bare = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
    assert "'" not in bare, "the store quotes with \""
    assert "`" not in bare, "no template strings in the store"
    regexes = re.findall(r"(?<![\w)\]\s])\s*(/(?![/*])(?:[^/\\\n]|\\.)+/[gimsuy]*)", bare)
    assert [r.strip() for r in regexes] == [CHANNEL_WORD], regexes


def test_the_store_counts_no_segments():
    bare = re.sub(r'"(?:[^"\\]|\\.)*"', '""', _code(_store())).replace(CHANNEL_WORD, "")
    nums = set(re.findall(r"(?<![\w$.])(0x[0-9a-fA-F]+|\d+(?:\.\d+)?)(?![\w$])", bare))
    assert nums - NUMBERS == set(), (
        "a new number in moy_store.mjs: a depth or a count of segments is the "
        "VM's rule (moy_sync.local_folder, local_segs)", nums - NUMBERS)
    assert ".indexOf(\"\")" not in bare, (
        "a test of where a slash falls in a path is the VM's rule (rules.path)")


def test_no_moved_rule_comes_back():
    for f in ("moy_store.mjs", "worker.js", "page_tail.js"):
        back = _names(WEB / f) & set(MOVED)
        assert not back, (f, back)


def test_the_worker_calls_only_exported_store_names():
    worker = (WEB / "worker.js").read_text(encoding="utf-8")
    used = set(re.findall(r"\bstore\.([A-Za-z_$][\w$]*)", worker))
    assert used - {"mjs"} <= set(EXPORTS), used - set(EXPORTS)


def test_the_worker_names_no_file_kind_and_no_endpoint():
    from runtime import moy_sync
    code = _code((WEB / "worker.js").read_text(encoding="utf-8"))
    assert not re.search(r'endsWith\(\s*"\.', code), "a suffix test is the VM's"
    assert not re.search(r"/\\\.\w+\$/", code), "a suffix pattern is the VM's"
    for root in moy_sync.SYNC_ROOTS:
        assert '"%s"' % root.endpoint not in code, root.endpoint
    paths = re.findall(r'"(/(?:moy|seed|sd)\b[^"]*)"', code)
    assert not paths, ("a VFS path is web_vfs's", paths)
