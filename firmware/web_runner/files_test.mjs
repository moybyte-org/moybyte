// A person's own files across reloads, on the REAL console: dist/worker.js
// and its wasm over a fake OPFS (fake_opfs.mjs) that outlives each load, on a
// static host. The steps the Files app takes (rename, move, delete, copy) are
// its store's own verbs, run in the VM, and what the next load finds is read
// back in the VM. Run from firmware/web_runner by tests/test_web_files.py:
//
//   node files_test.mjs
import { readFileSync, existsSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { dumpTree, makeDir, fakeNav } from "./fake_opfs.mjs";

let fail = 0;
function ok(name, cond, extra = "") {
    if (cond) console.log("  ok   " + name);
    else { fail++; console.log("  FAIL " + name + (extra ? "  " + extra : "")); }
}
const realTimeout = globalThis.setTimeout;
const sleep = (ms) => new Promise((r) => realTimeout(r, ms));
// A load's timers go with it, as a closed tab's do: its frame loop is one.
let loads = 0;
globalThis.setTimeout = (fn, ms) => {
    const mine = loads;
    return realTimeout(() => { if (mine === loads) fn(); }, ms);
};
const DIST = pathToFileURL(process.cwd() + "/dist/").href;

globalThis.fetch = async (url) => {
    const p = "dist/" + String(url).split("?")[0];
    const hit = existsSync(p);
    const txt = hit ? readFileSync(p, "utf-8") : "not found";
    return { ok: hit, status: hit ? 200 : 404,
             headers: { get: () => (hit ? "application/json" : "text/plain") },
             json: async () => JSON.parse(txt), text: async () => txt };
};

// The VM's loader handed to the worker as a loader page hands it its assets,
// wrapped so that this test has the VM the worker made.
// Each load's is a module of its own, for the loader keeps its VM in one.
const door = (n) => "data:text/javascript," + encodeURIComponent(
    `import { loadMicroPython as real } from "${DIST}micropython.mjs?load=${n}";
     export const loadMicroPython = async (o) => (globalThis.__vm = await real(o));`);

const root = makeDir(true);
Object.defineProperty(globalThis, "navigator",
                      { value: fakeNav(true, root), configurable: true });

const PRE = `import json, os, moy_ufiles as uf
def ls(*dirs):
    out = []
    for d in dirs:
        try:
            out.append(sorted(os.listdir("/moy/files/" + d)))
        except OSError:
            out.append([])
    return out
`;

// One page load: {mp, posted, send, py, settle, close}.
async function load() {
    loads++;
    const posted = [];
    let onmsg = null;
    globalThis.self = {
        postMessage: (m) => posted.push(m),
        set onmessage(f) { onmsg = f; },
        get onmessage() { return onmsg; },
    };
    await import(DIST + "worker.js?load=" + loads);
    const send = (data) => onmsg({ data });
    await send({ t: "init", search: "?desktop=1",
                 assets: { "micropython.mjs": door(loads), "moy_store.mjs": DIST + "moy_store.mjs" } });
    const err = posted.filter((m) => m.t === "error");
    if (err.length) { console.log("FAIL boot " + JSON.stringify(err)); process.exit(1); }
    const mp = globalThis.__vm;
    await send({ t: "run" });
    // An expression's value in the VM, by JSON.
    const py = (expr, pre = "") => {
        mp.runPython(PRE + pre + "\n_t = json.dumps(" + expr + ")\n");
        return JSON.parse(mp.globals.get("_t"));
    };
    // Until the sweep has had its say and the store has been still a while.
    const settle = async () => {
        let last = "", quiet = 0;
        for (let i = 0; i < 40 && quiet < 5; i++) {
            await sleep(300);
            const now = JSON.stringify(Object.keys(await dumpTree(root))) + posted.length;
            quiet = now === last ? quiet + 1 : 0;
            last = now;
        }
    };
    const close = () => { loads++; };
    return { mp, posted, send, py, settle, close };
}

async function put(rel, bytes) {
    const parts = rel.split("/");
    let d = root;
    for (const p of parts.slice(0, -1)) d = await d.getDirectoryHandle(p, { create: true });
    (await d.getFileHandle(parts[parts.length - 1], { create: true })).data = bytes;
}
const kept = async (under) => Object.keys(await dumpTree(root))
    .filter((k) => k.startsWith(under)).map((k) => k.slice(under.length)).sort();

// Bytes no text holds, each file's its own.
function rom(n, seed) {
    const b = new Uint8Array(n);
    for (let i = 0; i < n; i++) b[i] = (Math.imul(i + seed, 2654435761) >>> 23) & 255;
    b[0] = 0xff;
    return b;
}
const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
const FILES = "/moy/files/";

// ---- what a person does to a ROM stands at the next start --------------------
const SMALL = 32 * 1024, BIG = 300 * 1024;
for (const [size, n] of [["small", SMALL], ["big", BIG]]) {
    for (const [i, name] of ["named", "moved", "gone"].entries())
        await put("files/Roms/" + size + "_" + name + ".gb", rom(n, i));
}
let page = await load();
ok("the store's ROMs are the console's", page.py("ls('Roms')")[0].length === 6);
for (const size of ["small", "big"]) {
    page.py("uf.rename_file('roms', '" + size + "_named.gb', '" + size + "_new', '/moy/carts')");
    page.py("uf.move_file('roms', '" + size + "_moved.gb', 'downloads', '/moy/carts')");
    page.py("uf.delete_file('roms', '" + size + "_gone.gb', '/moy/carts')");
}
const names = page.py("ls('Roms', 'Downloads')");
await page.settle();
page.close();
page = await load();
const after = page.py("ls('Roms', 'Downloads')");
ok("a rename, a move and a delete stand at the next start",
   JSON.stringify(after) === JSON.stringify(names) && after[0].length === 2 && after[1].length === 2,
   JSON.stringify([names, after]));
if (!fail) for (const [size, n] of [["small", SMALL], ["big", BIG]]) {
    ok("a renamed " + size + " ROM is the same bytes",
       same(page.mp.FS.readFile(FILES + "Roms/" + after[0].find((x) => x.startsWith(size))), rom(n, 0)));
    ok("a moved " + size + " ROM is the same bytes",
       same(page.mp.FS.readFile(FILES + "Downloads/" + after[1].find((x) => x.startsWith(size))), rom(n, 1)));
}

// ---- what a program writes is there at the next start ------------------------
page.mp.FS.writeFile(FILES + "Downloads/made.wav", rom(SMALL, 5));
await page.settle();
page.mp.FS.writeFile(FILES + "Downloads/made.wav", rom(SMALL, 6));
await page.settle();
page.close();
page = await load();
ok("a file a program wrote and wrote again is there",
   same(page.mp.FS.readFile(FILES + "Downloads/made.wav"), rom(SMALL, 6)));
page.close();

if (fail) { console.log(fail + " failed"); process.exit(1); }
console.log("all ok");
process.exit(0);
