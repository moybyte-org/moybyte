// A person's own files across reloads, on the REAL console: dist/worker.js
// and its wasm over a fake OPFS (fake_opfs.mjs) that outlives each load, on a
// static host. The steps the Files app takes (rename, move, delete, copy) are
// its store's own verbs, run in the VM, and what the next load finds is read
// back in the VM. Run from firmware/web_runner by tests/test_web_files.py:
//
//   node files_test.mjs
import { readFileSync, existsSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { crash, fileAt, listTree, makeDir, fakeNav, reads, room } from "./fake_opfs.mjs";

let fail = 0;
function ok(name, cond, extra = "") {
    if (cond) console.log("  ok   " + name);
    else { fail++; console.log("  FAIL " + name + (extra ? "  " + extra : "")); }
}
const dec = new TextDecoder();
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
            const now = JSON.stringify(await listTree(root)) + posted.filter((m) => m.t === "persist").length;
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
const kept = async (under) => Object.keys(await listTree(root))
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


// ---- a big file stays in the storage ----------------------------------------
const DISC = 3 * 1024 * 1024 + 77;
const disc = rom(DISC, 9);
await put("files/Roms/disc.bin", disc);
await put("files/Documents/long.txt", new TextEncoder().encode("line\n".repeat(40000)));
reads.bytes = 0;
page = await load();
const left = (rel) => { try { return !!page.mp.FS.lookupPath(FILES + rel).node.file; } catch (e) { return null; } };
const stored = (rel) => fileAt(root, "files/" + rel);
ok("a start reads none of a big file", reads.bytes < 1024 * 1024 && left("Roms/disc.bin") && left("Documents/long.txt"),
   String(reads.bytes));
ok("its size and its date are the storage's",
   JSON.stringify(page.py("list(os.stat('/moy/files/Roms/disc.bin'))[6::2]"))
   === JSON.stringify([DISC, 1700000000]), JSON.stringify(page.py("list(os.stat('/moy/files/Roms/disc.bin'))")));
reads.bytes = 0;
const at = (rel, pos, n) => {
    const st = page.mp.FS.open(FILES + rel, "r"), b = new Uint8Array(n);
    const got = page.mp.FS.read(st, b, 0, n, pos);
    page.mp.FS.close(st);
    return b.subarray(0, got);
};
let good = true;
for (const [pos, n] of [[0, 16], [262143, 2], [1000000, 2352], [DISC - 5, 100], [DISC, 4], [5, 700000], [65535, 262144]])
    good = good && same(at("Roms/disc.bin", pos, n), disc.subarray(pos, pos + n));
ok("a read at any place is the file's bytes there", good);
reads.bytes = 0;
const run = page.mp.FS.open(FILES + "Roms/disc.bin", "r"), sector = new Uint8Array(2352);
for (let k = 0; k < 400; k++) {
    page.mp.FS.read(run, sector, 0, 2352, k * 2352);
    good = good && same(sector, disc.subarray(k * 2352, (k + 1) * 2352));
}
ok("a disc read by the sector asks the storage a window at a time", good && reads.bytes <= 5 * 262144,
   String(reads.bytes));

// ---- renamed and let go while a program reads it -------------------------------
page.py("uf.rename_file('roms', 'disc.bin', 'other', '/moy/carts')");
const other = page.py("ls('Roms')")[0].find((x) => x.startsWith("other"));
await page.settle();
page.mp.FS.read(run, sector, 0, 2352, 2000000);
ok("a file renamed while it is read goes on being read",
   same(sector, disc.subarray(2000000, 2002352)));
ok("and has its new name in the store", await stored("Roms/disc.bin") === null
   && same(await stored("Roms/" + other), disc));
page.py("uf.delete_file('roms', '" + other + "', '/moy/carts')");
await page.settle();
ok("a deleted one is in the store's Trash", same(await stored(".Trash/roms/" + other) || [], disc)
   && await stored("Roms/" + other) === null);
page.py("uf.empty_trash('/moy/carts')");
await page.settle();
page.mp.FS.read(run, sector, 0, 2352, 1500000);
ok("one gone while it is read stays until it is closed",
   same(sector, disc.subarray(1500000, 1502352)) && await stored(".Trash/roms/" + other) !== null);
page.mp.FS.close(run);
await page.settle();
ok("and is then gone from the store", await stored(".Trash/roms/" + other) === null);

// ---- two names swapped, the Trash across a start ---------------------------------
await put("files/Roms/a.bin", rom(200000, 1));
await put("files/Roms/b.bin", rom(210000, 2));
page.close();
page = await load();
page.py("[os.rename('/moy/files/Roms/' + a, '/moy/files/Roms/' + b) for a, b in "
        + "(('a.bin', 't.bin'), ('b.bin', 'a.bin'), ('t.bin', 'b.bin'))]");
await page.settle();
ok("two files that swapped names swapped them in the store",
   same(await stored("Roms/a.bin"), rom(210000, 2)) && same(await stored("Roms/b.bin"), rom(200000, 1)));
page.py("uf.delete_file('roms', 'a.bin', '/moy/carts')");
await page.settle();
page.close();
page = await load();
ok("the Trash lists a big file at the next start", page.py("uf.trash_list('/moy/carts')").length === 1
   && left(".Trash/roms/a.bin"), JSON.stringify(page.py("uf.trash_list('/moy/carts')")));
page.py("uf.restore_file('roms', 'a.bin', '/moy/carts')");
await page.settle();
ok("and gives it back", same(await stored("Roms/a.bin") || [], rom(210000, 2))
   && await stored(".Trash/roms/a.bin") === null && same(at("Roms/a.bin", 0, 210000), rom(210000, 2)));

// ---- what a program writes ---------------------------------------------------------
const story = "It began.\n".repeat(20000);
page.py("1", "with open('/moy/files/Documents/story.md', 'w') as f:\n    f.write('It began.\\n' * 20000)");
page.py("1", "with open('/moy/files/Downloads/take.wav', 'wb') as f:\n    f.write(bytes(range(256)) * 1000)");
await page.settle();
ok("a long text a program writes goes to the storage", left("Documents/story.md")
   && dec.decode(await stored("Documents/story.md")) === story);
ok("so does a recording", left("Downloads/take.wav") && (await stored("Downloads/take.wav")).length === 256000);
page.py("1", "with open('/moy/files/Documents/story.md', 'a') as f:\n    f.write('The end.')");
page.py("1", "with open('/moy/files/Documents/long.txt', 'w') as f:\n    f.write('short')");
await page.settle();
ok("one written on is whole and stored again", left("Documents/story.md")
   && dec.decode(await stored("Documents/story.md")) === story + "The end.");
ok("one written over with a short text is the console's again", left("Documents/long.txt") === false
   && dec.decode(await stored("Documents/long.txt")) === "short");
page.close();
page = await load();
ok("and a start has them all", dec.decode(page.mp.FS.readFile(FILES + "Documents/story.md")) === story + "The end."
   && page.py("open('/moy/files/Documents/long.txt').read()") === "short"
   && page.mp.FS.readFile(FILES + "Downloads/take.wav").length === 256000);
// Open for longer than a sweep: written once it is closed.
const st = page.mp.FS.open(FILES + "Downloads/open.wav", "w");
page.mp.FS.write(st, rom(100000, 3), 0, 100000);
await page.settle();
const early = await stored("Downloads/open.wav");
page.mp.FS.write(st, rom(100000, 4), 0, 100000);
page.mp.FS.close(st);
await page.settle();
ok("a file still being written is stored once it is closed", early === null
   && (await stored("Downloads/open.wav") || []).length === 200000 && left("Downloads/open.wav"));

// ---- a copy ----------------------------------------------------------------------------
reads.bytes = 0;
const copy = page.py("uf.duplicate_file('docs', 'story', '/moy/carts')") + ".md";
const seen = reads.bytes;
await page.settle();
ok("a copy is made in the storage, none of it read by the console", seen === 0 && left("Documents/" + copy)
   && same(await stored("Documents/" + copy) || [], await stored("Documents/story.md")), copy + " " + seen);
page.py("(uf.duplicate_file('docs', 'story', '/moy/carts'), uf.delete_file('docs', 'story', '/moy/carts'), "
        + "uf.empty_trash('/moy/carts'))");
await page.settle();
const copies = page.py("ls('Documents')")[0].filter((x) => x.startsWith("story"));
ok("a copy outlives the file it was made from", copies.length === 2 && !copies.includes("story.md")
   && dec.decode(await stored("Documents/" + copies.find((x) => x !== copy))) === story + "The end.", JSON.stringify(copies));

// ---- a dropped file --------------------------------------------------------------------
const drop = async (name, data) => {
    const n = page.posted.length;
    await page.send({ t: "import", name, file: new File([data], name) });
    return page.posted.slice(n).filter((m) => m.t === "imported")[0];
};
const huge = rom(9 * 1024 * 1024, 11);
let got = await drop("new.gb", huge);
ok("a dropped file is in the storage and the console has its name", got.ok && left("Roms/new.gb")
   && same(await stored("Roms/new.gb"), huge), JSON.stringify(got));
got = await drop("tiny.gb", rom(1000, 1));
ok("a small one is the console's too", got.ok && left("Roms/tiny.gb") === false
   && same(await stored("Roms/tiny.gb"), rom(1000, 1)));
const before = JSON.stringify(await kept(""));
room.left = 6 * 1024 * 1024;
got = await drop("nofit.gb", huge);
room.left = null;
ok("one the storage refuses half way leaves nothing behind", !got.ok && /no room .*nofit\.gb \(9\.0 MB\)/.test(got.s)
   && JSON.stringify(await kept("")) === before && left("Roms/nofit.gb") === null, got.s);
room.left = 6 * 1024 * 1024;
got = await drop("new.gb", rom(huge.length, 12));
room.left = null;
ok("and the file it would have replaced is as it was", !got.ok && same(await stored("Roms/new.gb"), huge)
   && same(at("Roms/new.gb", 5000000, 100), huge.subarray(5000000, 5000100)));
navigator.storage.estimate = async () => ({ quota: 10000000, usage: 9000000 });
got = await drop("nofit.gb", huge);
delete navigator.storage.estimate;
ok("one past the browser's own estimate is refused unread", !got.ok && got.s.includes("1.0 MB left"), got.s);
got = await drop("new.gb", rom(huge.length, 12));
ok("a file dropped over one takes its place", got.ok && same(at("Roms/new.gb", 5000000, 100),
   rom(huge.length, 12).subarray(5000000, 5000100)));

// ---- another tab ----------------------------------------------------------------------
// What a second tab does to the storage under this one: it renames a file.
await put("files/Roms/two.bin", rom(200000, 7));
await put("files/Roms/three.bin", rom(200000, 8));
page.close();
page = await load();
const roms = await (await root.getDirectoryHandle("files")).getDirectoryHandle("Roms");
await (await roms.getFileHandle("two.bin")).move(roms, "theirs.bin");
let eio = "";
try { at("Roms/two.bin", 0, 100); } catch (e) { eio = String(e.errno); }
ok("a file another tab renamed is not read here, and says so", eio === "29", eio);
page.py("uf.rename_file('roms', 'two.bin', 'mine', '/moy/carts')");
page.py("uf.rename_file('roms', 'three.bin', 'four', '/moy/carts')");
await page.settle();
ok("nor renamed again, and the ones beside it are", same(await stored("Roms/theirs.bin"), rom(200000, 7))
   && await stored("Roms/mine") === null && same(await stored("Roms/four") || [], rom(200000, 8)));
page.close();
page = await load();
ok("the next start has the other tab's name", left("Roms/theirs.bin") && left("Roms/mine") === null);

// ---- a tab closed in the middle ----------------------------------------------------
crash.at = { left: 2 };
got = await drop("cut.gb", huge);
crash.at = null;
const litter = (await kept("poured/")).length;
page.close();
page = await load();
ok("what a closed tab left half poured goes at the next start",
   (await kept("poured/")).length === 0 && left("Roms/cut.gb") === null, String(litter));
page.close();

if (fail) { console.log(fail + " failed"); process.exit(1); }
console.log("all ok");
process.exit(0);
