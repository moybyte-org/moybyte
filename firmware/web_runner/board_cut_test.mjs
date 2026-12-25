// A board's list of files that ends in the middle: the REAL console against
// serve.py's board twin (its address in argv[2], the board's files in
// argv[3]), whose answer this cuts. tests/test_web_files.py runs it:
//
//   node board_cut_test.mjs http://127.0.0.1:PORT BOARD-FILES-DIR
import { readFileSync } from "node:fs";
import { load, network, sleep } from "./console_page.mjs";

const [base, dir] = process.argv.slice(2);
let fail = 0;
function ok(name, cond, extra = "") {
    if (cond) console.log("  ok   " + name);
    else { fail++; console.log("  FAIL " + name + (extra ? "  " + extra : "")); }
}
// `cut`: how many of the answers for the files end in the middle; `asked`:
// what was asked of the board, `sent` what the page wrote to it.
let cut = 0, asked = [], sent = 0;
globalThis.fetch = async (url, o) => {
    const u = String(url);
    if (u.includes(".wasm")) return new Response(null, { status: 404 });
    const name = u.replace(/^\//, "");
    if (/^\w+\.json$/.test(name)) asked.push(name);
    if (name === "sync" && o && o.method === "POST") sent++;
    const r = await network(new URL(u, base + "/"), o);
    if (name !== "files.json" || cut-- <= 0) return r;
    const t = await r.text();
    return new Response(t.slice(0, t.length >> 1));
};
Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true });
const count = (n) => asked.filter((x) => x === n).length;
const start = () => load(() => "");

cut = 2;
let page = await start();
ok("a page whose files came cut asks again until they are whole",
   JSON.stringify(page.py("ls('Documents')")) === '[["note.md","other.md"]]' && count("files.json") === 3,
   JSON.stringify(page.py("ls('Documents')")) + " " + asked.join());
ok("and for nothing it has", count("carts.json") === 1, asked.join());
page.py("uf.save_file('docs', 'new', 'mine', '/moy/carts')");
await page.settle();
ok("what is written there is the board's", readFileSync(dir + "/Documents/new.md", "utf-8") === "mine");
page.close();

cut = 1000; asked = []; sent = 0;
page = await start();
const said = page.posted.filter((m) => m.t === "status").map((m) => m.s);
await sleep(1000);
ok("one that never has them starts no console", said.includes("the console does not answer")
   && !page.posted.some((m) => m.t === "ready") && count("files.json") > 2, said.slice(-3).join("|"));
ok("and writes nothing", sent === 0, String(sent));
page.close();

if (fail) { console.log(fail + " failed"); process.exit(1); }
console.log("all ok");
process.exit(0);
