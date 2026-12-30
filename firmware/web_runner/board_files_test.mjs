// A board's files in the page it serves: the REAL console against the real C
// webhost (serve.py's board twin, its address in argv[2]). What a person does
// to them here is done in the VM by the Files app's own verbs; what became of
// the board's own files is read by tests/test_web_files.py, which runs this:
//
//   node board_files_test.mjs http://127.0.0.1:PORT BOARD-FILES-DIR HELD-JSON
import { readdirSync, statSync } from "node:fs";
import { load, network } from "./console_page.mjs";

const [base, dir] = process.argv.slice(2);
const held = JSON.parse(process.argv[4]);    // what the board does not send whole
let fail = 0;
function ok(name, cond, extra = "") {
    if (cond) console.log("  ok   " + name);
    else { fail++; console.log("  FAIL " + name + (extra ? "  " + extra : "")); }
}
// The wasm stays dist/'s own, which node reads as a file and not from a Blob.
globalThis.fetch = async (url, o) => String(url).includes(".wasm")
    ? new Response(null, { status: 404 }) : network(new URL(url, base + "/"), o);
Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true });

// (a file the board lets go between the list and its size has none)
const page = await load(() => readdirSync(dir, { recursive: true }).sort()
    .map((p) => p + " " + statSync(dir + "/" + p, { throwIfNoEntry: false })?.size));
const has = page.py("ls('Roms', 'Documents')");
ok("the page has what came whole and nothing else", JSON.stringify(has) === JSON.stringify(
    [["game.bin", "small.bin", "zeros.gb"], ["note.md"]]), JSON.stringify(has));
ok("a file of zeros is all there", page.py("len(open('/moy/files/Roms/zeros.gb').read())") === 5000);

// Each file the page was not sent: renamed, moved, deleted, and one made by
// its name, as a person who knows it is there might.
page.py("1", `
for rel in ${JSON.stringify(held)}:
    n = rel.split("/")[1]
    for verb in (lambda: uf.rename_file("roms", n, "other", "/moy/carts"),
                 lambda: uf.move_file("roms", n, "downloads", "/moy/carts"),
                 lambda: uf.delete_file("roms", n, "/moy/carts"),
                 lambda: os.remove("/moy/files/" + rel)):
        try:
            verb()
        except Exception:
            pass
`);
await page.settle();
page.py("1", `
for rel in ${JSON.stringify(held)}:
    with open("/moy/files/" + rel, "w") as f:
        f.write("mine")
`);
await page.settle();
const said = page.posted.filter((m) => m.t === "imported" && !m.ok).map((m) => m.s).join("\n");
ok("a file made here under such a name is said to go nowhere",
   held.every((rel) => said.includes(rel.split("/")[1])), said);
page.py("1", `for rel in ${JSON.stringify(held)}:\n    os.remove("/moy/files/" + rel)`);
await page.settle();

// A rename that drops the suffix a ROM crosses by, and two that keep one.
page.py("uf.rename_file('roms', 'game.bin', 'mine', '/moy/carts')");
page.py("os.rename('/moy/files/Roms/small.bin', '/moy/files/Roms/little.bin')");
page.py("uf.rename_file('docs', 'note', 'letter', '/moy/carts')");
await page.settle();
page.close();
if (fail) { console.log(fail + " failed"); process.exit(1); }
console.log("all ok");
process.exit(0);
