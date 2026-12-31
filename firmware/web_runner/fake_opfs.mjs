// A FAKE OPFS for node: the directory and file handles moy_store.mjs uses,
// both write paths (a sync access handle, the createWritable fallback), a
// reload injected between any two changes, and the whole tree to and from a
// plain object, so a store can outlive one node process the way OPFS outlives
// a tab. store_test.mjs and system_persist_test.mjs drive the store over it.

const enc = new TextEncoder(), dec = new TextDecoder();

// `crash.at`, when set to {left: n}, counts every change the fake makes to its
// contents and throws once it has allowed `left` of them -- a reload at that
// exact point, with the store left as far as it got (truncate and write are
// two changes, as they are on a real sync access handle).
export const crash = { at: null };
function change() {
    if (crash.at && crash.at.left-- <= 0) throw new Error("the page went away here");
}

// How many bytes the fake has room for in one write, a full storage's refusal
// past it (null: any).
export const room = { left: null };

// A file's File: its bytes as they were when it was asked for, and dead once
// the file is moved, removed or written, as a browser's is. `reads` counts
// the bytes asked of any.
export const reads = { bytes: 0 };
class FakeFile extends Blob {
    constructor(fh, name, at = 0, end = fh.data.length) {
        super([]);
        Object.assign(this, { fh, name, at, end, was: fh.gen, lastModified: fh.mtime });
    }
    get size() { return this.end - this.at; }
    slice(a = 0, b = this.size) {
        const f = new FakeFile(this.fh, this.name, this.at + Math.min(a, this.size),
                               this.at + Math.min(b, this.size));
        f.was = this.was;
        return f;
    }
    now() {
        if (this.was !== this.fh.gen) throw new DOMException("the file moved on", "NotFoundError");
        reads.bytes += this.size;
        return this.fh.data.slice(this.at, this.end);
    }
    async arrayBuffer() { return this.now().buffer; }
    async text() { return dec.decode(this.now()); }
}
globalThis.FileReaderSync = class {
    readAsArrayBuffer(f) { return f.now().buffer; }
};

export function makeDir(sync) {
    const children = new Map();
    const dir = {
        kind: "directory",
        _put(name, c) { children.set(name, c); c.home = [dir, name]; },
        _drop(name) { children.delete(name); },
        async getDirectoryHandle(name, opts) {
            let c = children.get(name);
            if (!c) {
                if (!opts || !opts.create) throw new DOMException(name, "NotFoundError");
                change();
                c = makeDir(sync);
                children.set(name, c);
            }
            if (c.kind !== "directory") throw new Error("TypeMismatchError: " + name);
            return c;
        },
        async getFileHandle(name, opts) {
            let c = children.get(name);
            if (!c) {
                if (!opts || !opts.create) throw new DOMException(name, "NotFoundError");
                change();
                c = makeFile(sync);
                dir._put(name, c);
            }
            if (c.kind !== "file") throw new Error("TypeMismatchError: " + name);
            return c;
        },
        async removeEntry(name, opts) {
            const c = children.get(name);
            if (!c) throw new DOMException(name, "NotFoundError");
            if (c.kind === "directory" && !(opts && opts.recursive) && c._size())
                throw new Error("InvalidModificationError");
            // A recursive removal is not atomic on a real filesystem: entry by
            // entry, so a reload can land half way through one.
            if (c.kind === "directory") {
                const inner = [];
                for await (const [k] of c.entries()) inner.push(k);
                for (const k of inner) await c.removeEntry(k, { recursive: true });
            }
            if (c.locked) throw new DOMException("in use", "NoModificationAllowedError");
            change();
            if (c.kind === "file") c.gen++;
            children.delete(name);
        },
        async *entries() { for (const [k, v] of children) yield [k, v]; },
        _size() { return children.size; },
    };
    return dir;
}

function makeFile(sync) {
    const fh = {
        kind: "file",
        data: new Uint8Array(0), gen: 0, mtime: 1700000000000, home: null, locked: false,
        get name() { return fh.home[1]; },
        async getFile() { return new FakeFile(fh, fh.home ? fh.home[1] : ""); },
        async move(dir, name) {
            change();
            fh.home[0]._drop(fh.home[1]);
            fh.gen++;
            dir._put(name, fh);
        },
    };
    if (sync) {
        fh.createSyncAccessHandle = async () => {
          if (fh.locked) throw new DOMException("in use", "NoModificationAllowedError");
          fh.locked = true;
          return {
            truncate(n) { change(); fh.gen++; fh.data = fh.data.slice(0, n); },
            write(bytes, o) {
                change();
                fh.gen++;
                if (room.left !== null && (room.left -= bytes.length) < 0)
                    throw new DOMException("no room", "QuotaExceededError");
                const at = (o && o.at) || 0;
                const out = new Uint8Array(Math.max(fh.data.length, at + bytes.length));
                out.set(fh.data, 0);
                out.set(bytes, at);
                fh.data = out;
                return bytes.length;
            },
            flush() { }, close() { fh.locked = false; },
          };
        };
    } else {
        fh.createWritable = async () => ({
            async write(bytes) { change(); fh.gen++; fh.data = bytes; },
            async close() { },
        });
    }
    return fh;
}

export const fakeNav = (sync, root = makeDir(sync)) =>
    ({ storage: { getDirectory: async () => root } });

// The tree under `dir` as {"a/b": base64}, and back: what a second process
// reads is what the first one left, byte for byte.
export async function dumpTree(dir, prefix = "", out = {}) {
    for await (const [name, h] of dir.entries()) {
        const rel = prefix ? prefix + "/" + name : name;
        if (h.kind === "directory") await dumpTree(h, rel, out);
        else out[rel] = Buffer.from(h.data).toString("base64");
    }
    return out;
}

// The file at `rel` under `dir`, or null, and every path there with how often
// it changed.
export async function fileAt(dir, rel) {
    const parts = rel.split("/");
    try {
        for (const p of parts.slice(0, -1)) dir = await dir.getDirectoryHandle(p);
        return (await dir.getFileHandle(parts[parts.length - 1])).data;
    } catch (e) { return null; }
}

export async function listTree(dir, prefix = "", out = {}) {
    for await (const [name, h] of dir.entries()) {
        const rel = prefix ? prefix + "/" + name : name;
        if (h.kind === "directory") await listTree(h, rel, out);
        else out[rel] = h.gen;
    }
    return out;
}

export async function loadTree(tree, sync = true) {
    const root = makeDir(sync);
    for (const rel of Object.keys(tree)) {
        const parts = rel.split("/");
        let d = root;
        for (const seg of parts.slice(0, -1)) d = await d.getDirectoryHandle(seg, { create: true });
        const fh = await d.getFileHandle(parts[parts.length - 1], { create: true });
        fh.data = new Uint8Array(Buffer.from(tree[rel], "base64"));
    }
    return root;
}

// The rules a worker hands the store from its VM (worker.js, bindStore),
// answered here by CPython's copy of the same modules over the same C
// (moy_sync.roots_json and local_segs/local_folder/local_song,
// cart_index.plain_name, plain_path and its names, moy_pack.pack_skip over the native
// store's skip): one long-lived
// process the store asks synchronously, as the worker asks its VM, through
// two FIFOs. Returns what it handed the store.
const RULES_PY = `
import json, sys
sys.path.insert(0, sys.argv[1])
from runtime import cart_index, moy_pack, moy_sync
fns = {"skip": moy_pack.pack_skip, "path": moy_sync.local_segs,
       "folder": moy_sync.local_folder,
       "big": moy_sync.local_big,
       "song": moy_sync.local_song, "plain": cart_index.plain_name,
       "file": cart_index.plain_path}
asks = open(sys.argv[2])
out = open(sys.argv[3], "w")
out.write(json.dumps({"roots": json.loads(moy_sync.roots_json("/moy/carts")),
                      "record": cart_index.RECORD_NAME,
                      "stage": cart_index.STAGE_DIR}) + "\\n")
out.flush()
for line in asks:
    fn, args = json.loads(line)
    out.write(json.dumps(fns[fn](*args)) + "\\n")
    out.flush()
`;

export async function vmRules(store) {
    const { execFileSync, spawn } = await import("node:child_process");
    const fs = await import("node:fs");
    const os = await import("node:os");
    const repo = new URL("../..", import.meta.url).pathname;
    const dir = fs.mkdtempSync(os.tmpdir() + "/moy-rules-");
    const ask = dir + "/ask", say = dir + "/say";
    execFileSync("mkfifo", [ask, say]);
    const py = spawn(process.env.MOY_PY || "python3", ["-c", RULES_PY, repo, ask, say],
                     { stdio: ["ignore", "inherit", "inherit"] });
    py.unref();
    const w = fs.openSync(ask, "w"), r = fs.openSync(say, "r");
    fs.rmSync(dir, { recursive: true });
    const buf = Buffer.alloc(65536);
    let held = "";
    const line = () => {
        for (;;) {
            const at = held.indexOf("\n");
            if (at >= 0) {
                const got = held.slice(0, at);
                held = held.slice(at + 1);
                return got;
            }
            const n = fs.readSync(r, buf, 0, buf.length, null);
            if (!n) throw new Error("the rules process ended");
            held += buf.toString("utf-8", 0, n);
        }
    };
    const call = (fn, ...args) => {
        fs.writeSync(w, JSON.stringify([fn, args]) + "\n");
        return JSON.parse(line());
    };
    const first = JSON.parse(line());
    const rules = {
        roots: first.roots, record: first.record, stage: first.stage,
        skip: (name, history) => call("skip", name, !!history),
        path: (id, rel, dc) => call("path", id, rel, !!dc),
        folder: (id, rel) => call("folder", id, rel),
        song: (rel) => call("song", rel),
        big: (id, rel, size) => call("big", id, rel, size),
        plain: (name) => call("plain", name),
        file: (path) => call("file", path),
    };
    store.bind(rules);
    return rules;
}
