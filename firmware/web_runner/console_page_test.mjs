// Two loads of console_page.mjs in one process: each page's VM is its own, so
// what a closed page still does, and its proxies dying, leave the next page's
// VM alone.
//
//   node --expose-gc console_page_test.mjs
import { load, sleep } from "./console_page.mjs";

let fail = 0;
function ok(name, cond, extra = "") {
    if (cond) console.log("  ok   " + name);
    else { fail++; console.log("  FAIL " + name + (extra ? "  " + extra : "")); }
}
Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true });
const answers = (sync) => {
    try { return String(sync.local_segs("files", "Roms/a.gb")); } catch (e) { return e.message; }
};

const first = await load(() => "");
const old = first.mp.pyimport("moy_sync");
// The registry a page's proxies die into, alive as one with a callback due is.
const due = globalThis.pyProxyFinalizationRegistry;
first.close();
const next = await load(() => "");
const sync = next.mp.pyimport("moy_sync");
ok("the next page's VM answers", answers(sync) === "2", answers(sync));
ok("so does the closed one's, asked late", answers(old) === "2", answers(old));
const late = (n) => { try { return first.mp.pyimport(n) && ""; } catch (e) { return String(e); } };
let said = "";
for (let i = 0; i < 50; i++) said = said || late(i % 2 ? "json" : "moy_sync");
ok("a closed page's import finds its own VM", said === "", said);
for (let i = 0; i < 5; i++) { gc(); await sleep(50); }
ok("the closed page's proxies die into its own VM", answers(sync) === "2", answers(sync));
ok("the next page still imports", answers(next.mp.pyimport("moy_sync")) === "2" && !due);

if (fail) { console.log(fail + " failed"); process.exit(1); }
console.log("all ok");
process.exit(0);
