// The Trash of the page a board serves: the REAL console against the real C
// apply (serve.py's board twin, its address in argv[2]), a person's Delete,
// Restore and Empty done in the VM by the files layer's own verbs, and what
// became of the board's files read from its folder (argv[3]). The moves'
// rules are tests/test_page_trash.py's; tests/test_web_files.py runs this:
//
//   node board_trash_test.mjs http://127.0.0.1:PORT BOARD-FILES-DIR
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { load, network, sleep } from "./console_page.mjs";

const [base, dir] = process.argv.slice(2);
let fail = 0;
function ok(name, cond, extra = "") {
    if (cond) console.log("  ok   " + name);
    else { fail++; console.log("  FAIL " + name + (extra ? "  " + extra : "")); }
}
// What the board is asked, and how it answers for its Trash ("": as it does).
let sent = 0, pulls = [], trashSays = "";
globalThis.fetch = async (url, o) => {
    const u = String(url);
    if (u.includes(".wasm")) return new Response(null, { status: 404 });
    if (u.includes("trash.json") && trashSays)
        return trashSays === "404" ? new Response("not found", { status: 404 }) : new Response(trashSays);
    if (o && o.method === "POST" && u.replace(/^\//, "") === "sync") sent += o.body.length;
    if (u.includes("files.json")) pulls.push(u);
    return network(new URL(u, base + "/"), o);
};
Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true });

// The board moves files as this looks: one gone between the two is no file,
// and a folder gone while it is read is looked at again.
const names = () => {
    for (;;) {
        try {
            return readdirSync(dir, { recursive: true });
        } catch (e) {
            if (e.code !== "ENOENT" || !existsSync(dir)) throw e;
        }
    }
};
const isFile = (p) => { const s = statSync(p, { throwIfNoEntry: false }); return !!s && s.isFile(); };
const tree = () => names().filter((p) => !p.includes(".moybak")
    && !p.includes(".history") && isFile(dir + "/" + p)).sort();
const has = (rel) => existsSync(dir + "/" + rel);
const bytes = (rel) => readFileSync(dir + "/" + rel);
const start = () => load(tree);
let page = await start();
const trash = () => JSON.stringify(page.py("[list(t) for t in uf.trash_list('/moy/carts')]"));
const asked = () => page.py("[c.title, c.line, c.verb] if c.open else None",
                            "import web_boot\nc = web_boot._S['ws'].confirm");
const answer = (how) => page.py("c." + how + "()", "import web_boot\nc = web_boot._S['ws'].confirm");
const del = (kind, name) => page.py("uf.delete_file('" + kind + "', '" + name + "', '/moy/carts')");
const back = (kind, name) => page.py("uf.restore_file('" + kind + "', '" + name + "', '/moy/carts')");

ok("the page lists what the console's own Files deleted",
   trash() === JSON.stringify([["music", "old"], ["roms", "far.gb"]]), trash());

const game = bytes("Roms/game.bin"), take = bytes("Recordings/one/part0.pcm");
sent = 0;
del("roms", "game.bin");
del("recordings", "one");
await page.settle();
ok("a Delete puts the board's file in the board's Trash", !has("Roms/game.bin")
   && bytes(".Trash/roms/game.bin").equals(game), tree().join());
ok("and a folder item whole", !has("Recordings/one") && bytes(".Trash/recordings/one/part0.pcm").equals(take));
ok("with none of its bytes sent", sent > 0 && sent < 600, String(sent));

back("roms", "game.bin");
back("recordings", "one");
back("roms", "far.gb");
pulls = [];
await page.settle();
ok("a Restore brings each back", bytes("Roms/game.bin").equals(game) && has("Recordings/one/take.json")
   && has("Roms/far.gb") && !has(".Trash/roms/far.gb") && !has(".Trash/recordings/one"), tree().join());
ok("one the page had by name alone is pulled, by itself",
   page.py("list(open('/moy/files/Roms/far.gb', 'rb').read())").length === bytes("Roms/far.gb").length
   && pulls.length === 1 && pulls[0].includes("?f="), pulls.join());

// The board cannot take one into its Trash: a file stands where the folder goes.
rmSync(dir + "/.Trash/docs", { recursive: true, force: true });
writeFileSync(dir + "/.Trash/docs", "");
del("docs", "note");
await page.settle();
let q = asked();
ok("what cannot go into the Trash is asked about first", q && q[0] === "Delete for good?"
   && q[1] === "note.md can't go into the Trash." && q[2] === "delete", JSON.stringify(q));
ok("and is where it was until then", has("Documents/note.md")
   && page.py("ls('Documents')")[0].includes("note.md"));
answer("cancel");
await page.settle();
ok("Cancel leaves it", has("Documents/note.md") && asked() === null);
del("docs", "note");
await page.settle();
answer("answer");
await page.settle();
ok("Delete is for good", !has("Documents/note.md") && !page.py("ls('Documents')")[0].includes("note.md"));
rmSync(dir + "/.Trash/docs");

// Emptied here, all it showed goes there, and nothing it did not.
del("roms", "game.bin");
await page.settle();
mkdirSync(dir + "/.Trash/sprites", { recursive: true });
writeFileSync(dir + "/.Trash/sprites/unseen.moygfx", "x");
page.py("uf.empty_trash('/moy/carts')");
await page.settle();
ok("emptying it empties what it showed", trash() === "[]" && !has(".Trash/roms/game.bin")
   && !has(".Trash/music/old.moysong") && has(".Trash/sprites/unseen.moygfx"), tree().join());
page.close();

// A board with no Trash, and firmware that does not know the question.
trashSays = '{"trash":null}';
page = await start();
del("roms", "far.gb");
await sleep(1500);
q = asked();
ok("a board with no Trash is asked about first", q && q[1] === "far.gb can't go into the Trash."
   && has("Roms/far.gb"), JSON.stringify(q));
page.close();
trashSays = "404";
page = await start();
del("roms", "far.gb");
await page.settle();
ok("older firmware deletes it, as it did", !has("Roms/far.gb") && !has(".Trash/roms/far.gb") && asked() === null);
page.close();

if (fail) { console.log(fail + " failed"); process.exit(1); }
console.log("all ok");
process.exit(0);
