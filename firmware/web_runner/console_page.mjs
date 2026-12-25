// A page load of the REAL console under node: dist/worker.js and its wasm, over
// what `navigator` and `fetch` a test sets. Used by files_test.mjs and
// board_files_test.mjs, from firmware/web_runner.
import { readFileSync, existsSync } from "node:fs";
import { pathToFileURL } from "node:url";

const realTimeout = globalThis.setTimeout;
export const sleep = (ms) => new Promise((r) => realTimeout(r, ms));
// A load's timers go with it, as a closed tab's do: its frame loop is one.
let loads = 0;
globalThis.setTimeout = (fn, ms) => {
    const mine = loads;
    return realTimeout(() => { if (mine === loads) fn(); }, ms);
};
const DIST = pathToFileURL(process.cwd() + "/dist/").href;

export const network = globalThis.fetch;
// dist/'s files as a static host serves them.
globalThis.fetch = async (url) => {
    const p = "dist/" + String(url).split("?")[0];
    const hit = existsSync(p);
    const txt = hit ? readFileSync(p, "utf-8") : "not found";
    return { ok: hit, status: hit ? 200 : 404,
             headers: { get: () => (hit ? "application/json" : "text/plain") },
             json: async () => JSON.parse(txt), text: async () => txt };
};

// The VM's loader handed to the worker as a loader page hands it its assets,
// wrapped so that this test has the VM the worker made. Each load's is a module
// of its own AND keeps its VM to itself. The port's glue keeps the one VM of a
// worker on globalThis: its Module, the tables of proxies between JS and Python,
// and the registry whose callbacks free a dead proxy's slot. A test's loads
// share one globalThis, where a closed page's last promises would call into the
// next page's VM and its dead proxies free that VM's slots.
const OWN = ["proxy_js_ref", "proxy_js_ref_next", "proxy_js_ref_map", "proxy_js_map",
             "proxy_js_existing", "pyProxyFinalizationRegistry"];
const GLUE = (() => {
    const at = new URL("micropython.mjs", DIST);
    const glue = readFileSync(at, "utf-8").replaceAll("import.meta.url", JSON.stringify(at.href))
        .replace(/globalThis\.Module\s*=\s*(\w+)/, "__own($1)")
        .replace(new RegExp("globalThis\\.(" + OWN.join("|") + ")\\b", "g"), "$1");
    if (!glue.includes("__own(") || /globalThis\.(Module|\w*[pP]roxy)/.test(glue))
        throw new Error("console_page.mjs: the port's glue keeps its VM some other way");
    return glue + "\nvar Module, " + OWN.join(", ") + ";\nfunction __own(m) { Module = m; }\n";
})();
const door = (n) => "data:text/javascript," + encodeURIComponent(
    GLUE.replace("export async function loadMicroPython(", "async function __load(")
    + "export async function loadMicroPython(o) { return globalThis.__vm = await __load(o); }\n// load " + n);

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

// One page load: {mp, posted, send, py, settle, close}. `still` is what must
// stop changing for the store to have settled, `more` what else the page says
// as it starts (its `auth`).
export async function load(still, more = {}) {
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
                 assets: { "micropython.mjs": door(loads), "moy_store.mjs": DIST + "moy_store.mjs" }, ...more });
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
            const now = JSON.stringify(await still()) + posted.filter((m) => m.t === "persist").length;
            quiet = now === last ? quiet + 1 : 0;
            last = now;
        }
    };
    const close = () => { loads++; };
    return { mp, posted, send, py, settle, close };
}
