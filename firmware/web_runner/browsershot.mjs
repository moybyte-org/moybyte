// Moybyte web runner BROWSER harness: the page in a REAL browser, driven over
// the Chrome DevTools Protocol (no puppeteer -- node 22 has a WebSocket client).
//
// pageshot.mjs runs the console + the page replayer in node, which covers the
// wasm side and the drawing side but NOT the browser plumbing: the worker
// postMessage pump, the async /assets fetch, rAF, canvas sizing. Owner-visible
// bugs have hidden in exactly that gap ("it doesn't appear until I drag"), so
// this drives the shipped page itself and screenshots the canvas.
//
//   node browsershot.mjs scenario.json [outdir]
//   node browsershot.mjs --serve [outdir]    scenarios on stdin, one Chrome for all
//
// {"choose": path} answers the file chooser the page opened (a js value,
// "CHOOSER opened" or "CHOOSER none").
// Same scenario vocabulary as pageshot.mjs where it makes sense --
//   {"wait":ms} {"shot":"name"} {"page":"name"} {"click":[x,y]} {"move":[x,y]}
//   {"drag":[x0,y0,x1,y1,steps]} {"key":"a"} {"key":"z","mods":["ctrl"]}
//   {"key":"v","mods":["ctrl"],"commands":["paste"]} (the browser's paste)
//   {"key":"Meta"} (a modifier alone) {"click":[x,y],"mods":["shift"]}
//   {"click":"<js expression>"} the point is the expression's [x,y], read as
//                  the click is made (a thing that stands for a few seconds);
//                  one that names none fails the step
//   {"tap":[x,y]} a finger's tap (touch events: a touch device's pointer),
//                  its point as a click's,
//                  held `hold` ms (80); `hold` 0 sends the lift with the
//                  press, so it reaches the page before anything the console
//                  answers to the press, however starved the machine
//   {"touch":"touchStart"|"touchMove"|"touchEnd"|"touchCancel","points":[[x,y,id,r],..]}
//                  fingers on the glass at once (Input.dispatchTouchEvent):
//                  `points` the fingers the event presses, moves or lifts,
//                  each by its id, `r` its radius in CSS px where given (a
//                  pointer's width and height are twice it); the others
//                  stay as they are
//   {"pen":"mousePressed"|"mouseMoved"|"mouseReleased","at":[x,y]}
//                  a pen on the glass (Input.dispatchMouseEvent's pen)
//   {"dblclick":[x,y]} (two clicks back to back, the second with Chrome's
//                       clickCount 2, as a person's double click arrives)
//   {"wheel":[x,y,dx,dy]} {"middle":[x0,y0,x1,y1,steps]} {"js":"..."} {"note":"..."}
//   {"viewport":{"width","height","dpr","mobile"}}  the page's viewport moved
//                                           (a resize, a rotation, a screen's dpr)
//   {"js":"...","timeout":ms}              how long its answer may take (300 s)
//   {"js":"...","gesture":true}            the js run as a user's gesture (what
//                                           requestFullscreen and the like need)
//   {"file":"path|$ENVVAR","as":"__name"}   local bytes -> window.__name
//                                           (an ArrayBuffer, for the drop paths)
//   {"waitFor":"<js expression>","timeout":ms}   poll the expression (as
//                                           truthy) instead of guessing how
//                                           long it takes; `timeout` is the
//                                           ceiling, not the wait. In a
//                                           scenario with "strict": true a
//                                           ceiling that runs out fails the
//                                           step: what the steps after it
//                                           assume never happened
//   {"hover":"<css selector>"}              the pointer over that element's middle
//   {"press":"<css selector>"}              a real click on that element's
//                                           centre: a user gesture, as a tap
//   {"shot":"name","canvas":"<js expression>"}  the pixels of the canvas
//                                           the expression names instead of
//                                           the console's (a frame the page
//                                           copied aside when it was the one
//                                           wanted)
//   {"open":"<url>"}                        a new tab there, which the steps
//                                           after it drive
//   {"tab":"<url prefix>","timeout":ms}     the steps after it drive the page
//                                           whose address starts so (a window
//                                           the page opened, or the first
//                                           again), once there is one
//   {"grant":["clipboardReadWrite",...]}    the page's origin granted those
//                                           permissions (Browser.grantPermissions:
//                                           the clipboard's read and write)
//   {"init":"<js>"}                         run before every document the
//                                           driven tab loads from then on (a
//                                           stand-in for a device API), then
//                                           reload it
// -- with coordinates in CANVAS pixels (the page's own 1024x600-style space);
// they are mapped through the canvas's on-screen rect for you.
//
// It serves dist/ itself and launches headless Chrome, so it is one command.
import { readFileSync, writeFileSync, mkdirSync, rmSync, existsSync } from "node:fs";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";
import { createServer } from "node:http";

const HERE = dirname(fileURLToPath(import.meta.url));
const DIST = resolve(process.env.MOY_DIST || join(HERE, "dist"));
const CHROME = process.env.MOY_CHROME || "google-chrome";
// Each phase's time, as `TIME <phase> <ms>` lines: Chrome's start, the boot
// to the status line's end, each step (its index and its kind).
const T0 = Date.now();
let tMark = T0;
function took(what) { const now = Date.now(); console.log("TIME " + what + " " + (now - tMark)); tMark = now; }

// -- static server (mjs/wasm mime types, like serve.py) ----------------------
const MIME = { ".html": "text/html", ".mjs": "text/javascript", ".js": "text/javascript",
               ".wasm": "application/wasm", ".json": "application/json" };
const server = createServer((req, res) => {
    let p = decodeURIComponent(req.url.split("?")[0]);
    if (p === "/") p = "/index.html";
    try {
        const body = readFileSync(join(DIST, p));
        const ext = p.slice(p.lastIndexOf("."));
        res.writeHead(200, { "content-type": MIME[ext] || "application/octet-stream",
                             "cross-origin-opener-policy": "same-origin",
                             "cross-origin-embedder-policy": "require-corp" });
        res.end(body);
    } catch (e) { res.writeHead(404); res.end("nope"); }
});
// MOY_BASE points this at a page served by SOMETHING ELSE -- in practice a
// BOARD running the WEB CONSOLE Settings row (moycore plan 3.4). Serving dist/
// locally proves the build; only fetching it from the console proves the
// feature, because the board is where the carts, the mime types and the
// generated carts.json actually come from.
//   MOY_BASE=http://192.168.1.151:8080 node browsershot.mjs scenario.json
const BASE = process.env.MOY_BASE || "";
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const PORT = server.address().port;
let ORIGIN = BASE || `http://127.0.0.1:${PORT}`;

// -- headless chrome + CDP ---------------------------------------------------
// MOY_PROFILE pins the Chrome profile across invocations. The default name is
// per-port and therefore per-RUN, which is right for a screenshot but wrong for
// anything that must survive a reload: the browser-local cart store (#193) lives
// in the profile, so proving persistence needs two runs to share one.
const profile = process.env.MOY_PROFILE
    || join(process.env.TMPDIR || "/tmp", "moy-browsershot-" + PORT);
// MOY_CHROME_FLAGS appends launch flags, for environments the defaults do not
// fit. CI sets `--no-sandbox`: Ubuntu 24.04 restricts unprivileged user
// namespaces under AppArmor, and where that bites, Chrome's zygote dies before
// it ever prints a debug port -- which reads here as "chrome did not report a
// debug port" and would be a red run about the runner, not about the console.
// The page under test is served from 127.0.0.1 out of our own dist/, so the
// sandbox is not what is keeping anything out.
// MOY_CHROME_ARGS is a scenario's own: a JSON list, one flag an item, spaces
// kept (`--host-resolver-rules=MAP board.test 127.0.0.1` serves a page from a
// name that is not localhost, so it has no secure context, as a board's does).
const EXTRA = (process.env.MOY_CHROME_FLAGS || "").split(/\s+/).filter(Boolean)
    .concat(JSON.parse(process.env.MOY_CHROME_ARGS || "[]"));
// A Chrome still running when the wait ends gets one more launch with a longer
// wait: on the Pages runners it prints D-Bus warnings and then takes over 20 s
// to report its port (every stable-site build from 2026-11-05 16:50). A Chrome
// that exited, or would not start, is not retried.
// Its audio is muted: a scenario that plays music never reaches the speakers.
// Chrome dies with this process: a run killed from outside (a caller's
// timeout sends SIGKILL, which no handler here sees) would otherwise leave it
// running its page, and a page served by a board keeps asking that board for
// as long as it runs. On Linux `setpriv --pdeathsig` execs Chrome (the same
// pid, so `chrome.kill()` still reaches it) with the kernel told to kill it
// when its parent goes.
const PDEATH = process.platform === "linux" && existsSync("/usr/bin/setpriv");
function launch(waitMs) {
    const args = [
        "--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile,
        "--no-first-run", "--no-default-browser-check", "--disable-gpu",
        "--window-size=1280,800", "--hide-scrollbars", "--mute-audio", ...EXTRA, "about:blank",
    ];
    const chrome = PDEATH
        ? spawn("/usr/bin/setpriv", ["--pdeathsig", "KILL", CHROME, ...args],
                { stdio: ["ignore", "ignore", "pipe"] })
        : spawn(CHROME, args, { stdio: ["ignore", "ignore", "pipe"] });
    const url = new Promise((ok, err) => {
        let buf = "";
        // ON TIMEOUT, SAY WHAT CHROME SAID. Without this the message is "chrome
        // did not report a debug port" and nothing else, which is true of a
        // missing browser, a dead zygote, a locked profile and a runner that was
        // merely slow -- four different fixes behind one sentence.
        const t = setTimeout(() => { const e = new Error(
            "chrome did not report a debug port in " + waitMs / 1000 + "s.\n" +
            "  chrome:  " + CHROME + "\n" +
            "  flags:   " + EXTRA.join(" ") + "\n" +
            "  profile: " + profile + "\n" +
            "  exited:  " + (chrome.exitCode === null
                ? "no, still running" : "yes, code " + chrome.exitCode) + "\n" +
            "  stderr:  " + (buf ? buf.slice(-1200) : "(nothing at all)"));
            e.running = chrome.exitCode === null; err(e); }, waitMs);
        chrome.on("error", (e) => { clearTimeout(t); err(
            new Error("chrome would not start (" + CHROME + "): " + e.message)); });
        chrome.stderr.on("data", (d) => {
            buf += d;
            const m = buf.match(/ws:\/\/[^\s]+/);
            if (m) { clearTimeout(t); ok(m[0]); }
        });
    });
    return { chrome, url };
}

let { chrome, url: firstUrl } = launch(45000);
let wsUrl;
try {
    wsUrl = await firstUrl;
} catch (e) {
    if (!e.running) throw e;
    console.error(e.message + "\n  -- launching once more, waiting 90s");
    const gone = new Promise((r) => chrome.once("exit", r));
    chrome.kill();
    await gone;
    const again = launch(90000);
    chrome = again.chrome;
    wsUrl = await again.url;
}

took("chrome");
let msgId = 0;
const pending = new Map();
const ws = new WebSocket(wsUrl);
await new Promise((ok) => ws.addEventListener("open", ok));
ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
});
function send(method, params = {}, sessionId = undefined) {
    const id = ++msgId;
    return new Promise((ok, err) => {
        pending.set(id, (m) => m.error ? err(new Error(method + ": " + JSON.stringify(m.error))) : ok(m.result));
        ws.send(JSON.stringify({ id, method, params, sessionId }));
    });
}

// The page the steps drive: the first tab, until a `tab` or `open` step
// moves them to another.
let sessionId = null;
const sessions = new Map();
const cdp = (method, params) => send(method, params, sessionId);
async function attach(targetId) {
    if (!sessions.has(targetId)) {
        sessions.set(targetId, (await send("Target.attachToTarget", { targetId, flatten: true })).sessionId);
        sessionId = sessions.get(targetId);
        await cdp("Page.enable");
        await cdp("Runtime.enable");
        // The page's file chooser never opens a dialog here: it is caught
        // (CHOOSERS), and a {"choose": path} step answers it.
        await cdp("Page.setInterceptFileChooserDialog", { enabled: true });
    }
    sessionId = sessions.get(targetId);
    await send("Target.activateTarget", { targetId });
}
async function useTab(prefix, timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    for (;;) {
        const { targetInfos } = await send("Target.getTargets");
        const t = targetInfos.find((i) => i.type === "page" && i.url.startsWith(prefix));
        if (t) return attach(t.targetId);
        if (Date.now() > deadline) throw new Error("no tab at " + prefix);
        await new Promise((ok) => setTimeout(ok, 100));
    }
}
await attach((await send("Target.createTarget", { url: "about:blank" })).targetId);
const logs = [], CHOOSERS = [];
ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.method === "Runtime.consoleAPICalled")
        logs.push(m.params.args.map((a) => a.value ?? a.description ?? "").join(" "));
    if (m.method === "Page.fileChooserOpened") CHOOSERS.push(m.params);
    if (m.method === "Runtime.exceptionThrown")
        logs.push("EXCEPTION " + (m.params.exceptionDetails?.exception?.description
            || m.params.exceptionDetails?.text));
});

const argv = process.argv.slice(2);
// `--serve` keeps this Chrome and its page for scenarios read from stdin,
// one JSON a line, each answered by its lines and `BATCH END <failed>`. A
// scenario with a `base` or a `query` loads the page there (`base` the
// origin from then on); one without drives the page as the last left it.
// Its `env` names the `$NAME`s its file steps read, and `out` where its
// shots go. stdin's end closes Chrome.
const SERVE = argv[0] === "--serve";
const scenario = SERVE ? null : JSON.parse(readFileSync(argv[0], "utf-8"));
// {"strict": true}: a waitFor whose ceiling runs out fails its step (a batch's own).
let STRICT = !!(scenario && scenario.strict);
let outdir = resolve(argv[1] || join(HERE, "shots-browser"));
mkdirSync(outdir, { recursive: true });

const evaluate = async (expr, gesture = false) => {
    const r = await cdp("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true,
                                              userGesture: gesture });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + " " + (r.exceptionDetails.exception?.description || ""));
    return r.result.value;
};
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
// `evaluate` in at most `ms`: an expression whose promise the page never
// settles (a worker that threw on the ask answers nothing) is an error here.
async function evaluateIn(expr, ms, gesture = false) {
    let t;
    const late = new Promise((ok, err) => {
        t = setTimeout(() => err(new Error("the page did not answer in " + ms + " ms")), ms);
    });
    try { return await Promise.race([evaluate(expr, gesture), late]); } finally { clearTimeout(t); }
}
const JS_MS = 300000;                   // a js step's answer, unless its "timeout" says

// PHONE/TABLET shape: {"device":{"width":390,"height":844,"dpr":3,"mobile":true}}.
// The small tiers are where the on-screen controls live, and their layout (plus
// the browser's own dynamic toolbar) is load-bearing -- a desktop-sized window
// never exercises it.
// A desktop shape ("mobile": false) keeps the mouse.
// A device's input: a phone's touch, which the page's controls take
// (pointer:coarse), or none, as on a desk with no touch screen.
let TOUCH = false;
async function viewport(d) {
    const touch = TOUCH = d.mobile !== false;
    await cdp("Emulation.setDeviceMetricsOverride", {
        width: d.width, height: d.height, deviceScaleFactor: d.dpr || 2, mobile: touch,
    });
    await cdp("Emulation.setTouchEmulationEnabled", { enabled: touch, maxTouchPoints: touch ? 5 : 1 });
    await cdp("Emulation.setEmitTouchEventsForMouse", { enabled: touch, configuration: "mobile" });
}
// READY, not a guess: `#s` is the page's own status line, mirroring every
// {t:"status"} the worker posts (worker.js's say()) -- "live" once boot()
// has run and the first assets landed, or the crash text when boot stops
// short of that -- and a page that asks a person something (the pin card:
// a console's pairing, a claim's password) is waiting on its steps, not
// booting; the card's own line, why it asks, is said with it. boot_ms stays only as the ceiling for a console that never
// answers.
async function waitLive(timeoutMs) {
    const terminal = new Set(["live", "console crash (see devtools)"]);
    const deadline = Date.now() + timeoutMs;
    let status = "";
    while (Date.now() < deadline) {
        try {
            status = (await evaluate(`(function(){var e=document.getElementById("s"),
                p=document.getElementById("pin"),s=e?e.textContent:"";
                    w=document.getElementById("pinm");w=w&&w.textContent;
                return p&&getComputedStyle(p).display=="flex"?"asks: "+s+(w?" ("+w+")":""):s;})()`)) || "";
        } catch (e) { status = ""; }           // mid-navigation: the DOM is not there yet
        if (terminal.has(status) || status.startsWith("asks: ")) return status;
        await sleep(100);
    }
    return status;
}
async function load(scenario) {
    if (scenario.base) ORIGIN = scenario.base.replace(/\/+$/, "");
    if (scenario.device) await viewport(scenario.device);
    // {"ua":"..."}: the browser's user agent (an iPhone's Safari, say).
    if (scenario.ua) await cdp("Emulation.setUserAgentOverride", { userAgent: scenario.ua });
    // The browser's time zone, an IANA name ("Europe/Belgrade"): what its Date reads.
    if (scenario.timezone) await cdp("Emulation.setTimezoneOverride", { timezoneId: scenario.timezone });
    // {"cpu":N}: the page's CPU N times slower (a phone's, roughly).
    if (scenario.cpu) await cdp("Emulation.setCPUThrottlingRate", { rate: scenario.cpu });
    // {"init":"<js>"}: run before every document from the first (a stand-in for
    // a device's API, as the step of that name, with no reload).
    if (scenario.init) await cdp("Page.addScriptToEvaluateOnNewDocument", { source: scenario.init });
    // {"scheme":"dark"|"light"}: the browser's prefers-color-scheme, which a console
    // with no saved theme boots in (page_tail.js moyScheme).
    if (scenario.scheme) {
        await cdp("Emulation.setEmulatedMedia", {
            features: [{ name: "prefers-color-scheme", value: scenario.scheme }] });
    }
    // A scenario with no device clicks the desk at 1024x600, the glass every
    // scenario was written for: a page sizes its glass by its room otherwise.
    // A handheld's is 320x240 unless its query names one.
    let query = scenario.query || "";
    if (!scenario.device && !/[?&](size|handheld)=/.test(query)) query += (query.includes("?") ? "&" : "?") + "size=1024x600";
    const nav = await cdp("Page.navigate", { url: `${ORIGIN}/${query}` });
    const bootMs = scenario.boot_ms || 6000;
    const bootStatus = await waitLive(bootMs);
    console.log("boot -> " + (bootStatus || "(still booting after " + bootMs + "ms)"));
    // Why no page came up: the navigation's own error, and what the document
    // is (Chrome's error page keeps the title of the host it could not open).
    if (nav.errorText) console.log("NAVIGATION FAILED " + nav.errorText);
    if (!bootStatus) {
        const seen = `JSON.stringify([document.readyState, document.title, (document.body||{}).innerText||"",
            performance.getEntriesByType("resource").map((r) => [r.name, Math.round(r.startTime), Math.round(r.duration)]).slice(-5)])`;
        console.log("PAGE " + String(await evaluate(seen).catch((e) => e)).slice(0, 600));
    }
    took("boot");
}

// A {"waitFor": expr} step's general form: poll until truthy, `timeout` the
// ceiling rather than the wait, same shape as waitLive above but over any
// expression a scenario needs -- a wall-clock guess races whatever it was
// covering for the moment something upstream (boot, here) gets faster.
async function waitForExpr(expr, timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    let last;
    while (Date.now() < deadline) {
        try { last = await evaluateIn(expr, Math.max(1, deadline - Date.now())); } catch (e) { last = undefined; }
        if (last) return last;
        await sleep(100);
    }
    return last;
}

// Canvas rect, so scenario coordinates are CANVAS pixels like every other probe.
async function canvasRect() {
    return await evaluate(`(function(){var c=document.getElementById("cv");if(!c)return null;
        var r=c.getBoundingClientRect();return {x:r.left,y:r.top,w:r.width,h:r.height,cw:c.width,ch:c.height};})()`);
}
async function toPage(x, y) {
    const r = await canvasRect();
    if (!r) throw new Error("no canvas element");
    return { x: r.x + (x / r.cw) * r.w, y: r.y + (y / r.ch) * r.h };
}
async function mouse(type, x, y, button = "left", clickCount = 1, modifiers = 0) {
    const p = await toPage(x, y);
    const buttons = type === "mouseMoved" ? 0 : (button === "middle" ? 4 : 1);
    await cdp("Input.dispatchMouseEvent", { type, x: p.x, y: p.y, button, clickCount, buttons, modifiers });
}
async function shot(name, canvas) {
    // The CANVAS pixels, not the page: element.toDataURL is exactly what the
    // console painted, with no browser chrome or CSS scaling in the way.
    const of = canvas || `document.getElementById("cv")`;
    const url = await evaluate(`(${of}).toDataURL("image/png")`);
    const b64 = url.split(",")[1];
    const path = join(outdir, name + ".png");
    writeFileSync(path, Buffer.from(b64, "base64"));
    const st = await evaluate(`JSON.stringify({fps:(typeof HUD!=="undefined"&&HUD.fps)||0,
        unknown:(typeof HUD!=="undefined"&&HUD.unknown)||0,
        surf:(typeof SURF!=="undefined")?Object.keys(SURF).length:-1,
        w:document.getElementById("cv").width,h:document.getElementById("cv").height})`);
    console.log(`shot ${name}: -> ${path}  ${st}`);
}

// {"page": name}: the whole viewport as the visitor sees it, the page's own
// controls and margins included.
async function pageShot(name) {
    const r = await cdp("Page.captureScreenshot", { format: "png" });
    const path = join(outdir, name + ".png");
    writeFileSync(path, Buffer.from(r.data, "base64"));
    console.log(`page ${name}: -> ${path}`);
}

// CDP's modifier bits, and each modifier's own key.
const VK = { Enter: 13, Backspace: 8, Escape: 27, Tab: 9, Delete: 46,
             ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40,
             F6: 117, F11: 122 };
const MODKEY = { alt: ["Alt", "AltLeft", 18, 1], ctrl: ["Control", "ControlLeft", 17, 2],
                 meta: ["Meta", "MetaLeft", 91, 4], shift: ["Shift", "ShiftLeft", 16, 8] };

// A `$NAME` of a file or choose step: the scenario's env, else this process's.
const named = (name, env) => (env[name] ?? process.env[name]) || "";
async function runSteps(steps, env = {}) {
    let failed = 0, stepNo = 0;
    for (const step of steps) {
        tMark = Date.now();
        try {
            if (step.note != null) console.log("--", step.note);
            if (step.wait != null) await sleep(step.wait);
            if (step.waitFor != null) {
                const ms = step.timeout || 10000, got = await waitForExpr(step.waitFor, ms);
                console.log("   waitFor ->", JSON.stringify(got));
                if (!got && STRICT) throw new Error("waitFor ran out after " + ms + " ms");
            }
            if (step.viewport) await viewport(step.viewport);
            if (step.grant) await send("Browser.grantPermissions", { permissions: step.grant, origin: ORIGIN });
            if (step.open) await attach((await send("Target.createTarget", { url: step.open })).targetId);
            if (step.tab != null) await useTab(step.tab, step.timeout || 15000);
            if (step.init) {
                await cdp("Page.addScriptToEvaluateOnNewDocument", { source: step.init });
                await cdp("Page.reload", {});
                await sleep(500);
            }
            if (step.press || step.hover) {
                const p = await evaluate(`(function(){var e=document.querySelector(${JSON.stringify(step.press || step.hover)});
                    if(!e)return null;var r=e.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};})()`);
                if (!p) throw new Error("nothing at " + (step.press || step.hover));
                for (const type of step.press ? ["mousePressed", "mouseReleased"] : ["mouseMoved"]) {
                    await cdp("Input.dispatchMouseEvent", { type, x: p.x, y: p.y, button: "left",
                                                            clickCount: 1, buttons: type === "mousePressed" ? 1 : 0 });
                }
                await sleep(step.settle ?? 200);
            }
            if (step.tap) {
                const at = typeof step.tap === "string" ? await evaluate(step.tap) : step.tap;
                if (!Array.isArray(at)) throw new Error("tap: no point at " + step.tap);
                const p = await toPage(at[0], at[1]);
                const press = cdp("Input.dispatchTouchEvent", { type: "touchStart",
                                                                touchPoints: [{ x: p.x, y: p.y }] });
                if (step.hold !== 0) { await press; await sleep(step.hold ?? 80); }
                await cdp("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
                await press;
                await sleep(step.settle ?? 400);
            }
            if (step.touch) {
                const pts = [];
                for (const [x, y, id, r] of step.points || []) {
                    const p = await toPage(x, y);
                    pts.push(r == null ? { x: p.x, y: p.y, id } : { x: p.x, y: p.y, id, radiusX: r, radiusY: r });
                }
                await cdp("Input.dispatchTouchEvent", { type: step.touch, touchPoints: pts });
                await sleep(step.settle ?? 120);
            }
            if (step.pen) {
                // A phone's emulation makes the mouse's events touches; a pen's are its own.
                const p = await toPage(step.at[0], step.at[1]);
                if (step.pen === "mousePressed" && TOUCH) {
                    await cdp("Emulation.setEmitTouchEventsForMouse", { enabled: false });
                }
                await cdp("Input.dispatchMouseEvent", { type: step.pen, x: p.x, y: p.y, button: "left",
                    buttons: step.pen === "mouseReleased" ? 0 : 1, clickCount: 1, pointerType: "pen" });
                if (step.pen === "mouseReleased" && TOUCH) {
                    await cdp("Emulation.setEmitTouchEventsForMouse", { enabled: true, configuration: "mobile" });
                }
                await sleep(step.settle ?? 120);
            }
            if (step.move) { await mouse("mouseMoved", step.move[0], step.move[1]); await sleep(60); }
            if (step.click) {
                const m = (step.mods || []).reduce((a, k) => a | MODKEY[k][3], 0);
                const at = typeof step.click === "string" ? await evaluate(step.click) : step.click;
                if (!Array.isArray(at)) throw new Error("click: no point at " + step.click);
                await mouse("mousePressed", at[0], at[1], "left", 1, m);
                await sleep(80);
                await mouse("mouseReleased", at[0], at[1], "left", 1, m);
                await sleep(step.settle ?? 400);
            }
            if (step.dblclick) {
                const p = await toPage(step.dblclick[0], step.dblclick[1]);
                for (const n of [1, 2]) {
                    for (const type of ["mousePressed", "mouseReleased"]) {
                        await cdp("Input.dispatchMouseEvent", { type, x: p.x, y: p.y,
                            button: "left", clickCount: n, buttons: type === "mousePressed" ? 1 : 0 });
                    }
                }
                await sleep(step.settle ?? 400);
            }
            if (step.wheel) {
                // {"wheel":[x,y,dx,dy]}: one wheel event, its deltas in pixels
                // (Chrome's 100 a notch), over a canvas point.
                const [x, y, dx, dy] = step.wheel;
                const p = await toPage(x, y);
                const m = (step.mods || []).reduce((a, k) => a | MODKEY[k][3], 0);
                await cdp("Input.dispatchMouseEvent", { type: "mouseWheel", x: p.x, y: p.y,
                    deltaX: dx, deltaY: dy, modifiers: m });
                await sleep(step.settle ?? 300);
            }
            if (step.middle) {
                // {"middle":[x0,y0,x1,y1,steps]}: the middle button pressed at the
                // first point, moved to the second and released there (a click
                // when they are the same).
                const [x0, y0, x1, y1, n = 6] = step.middle;
                await mouse("mousePressed", x0, y0, "middle");
                for (let i = 1; i <= n && (x1 !== x0 || y1 !== y0); i++) {
                    const p = await toPage(Math.round(x0 + (x1 - x0) * i / n), Math.round(y0 + (y1 - y0) * i / n));
                    await cdp("Input.dispatchMouseEvent", { type: "mouseMoved", buttons: 4, ...p });
                    await sleep(40);
                }
                await mouse("mouseReleased", x1, y1, "middle");
                await sleep(step.settle ?? 300);
            }
            if (step.drag) {
                const [x0, y0, x1, y1, n = 8] = step.drag;
                await mouse("mousePressed", x0, y0);
                for (let i = 1; i <= n; i++) {
                    await cdp("Input.dispatchMouseEvent", {
                        type: "mouseMoved", buttons: 1,
                        ...(await toPage(Math.round(x0 + (x1 - x0) * i / n), Math.round(y0 + (y1 - y0) * i / n))),
                    });
                    await sleep(30);
                }
                await mouse("mouseReleased", x1, y1);
                await sleep(step.settle ?? 300);
            }
            if (step.key != null) {
                // CDP takes `text` only for printable chars typed alone; a NAMED
                // key (Enter, ArrowDown, ...) or a chord goes as rawKeyDown with
                // its virtual keycode. `mods` (["ctrl", "shift", "alt", "meta"])
                // are pressed first and released after, as a hand does. A chord's
                // `commands` (["paste"], ["copy"]) are the editing commands the
                // browser runs on it, which CDP's key events run only when named.
                const k = String(step.key);
                const alone = Object.keys(MODKEY).find((m) => MODKEY[m][0] === k);
                const mods = alone ? [alone] : (step.mods || []);
                let held = 0;
                for (const m of mods) {
                    const [key, code, vk, bit] = MODKEY[m];
                    held |= bit;
                    await cdp("Input.dispatchKeyEvent", { type: "rawKeyDown", key, code,
                        windowsVirtualKeyCode: vk, modifiers: held });
                }
                const chord = held & (1 | 2 | 4);
                if (alone) {
                    // the modifier's own down and up are all there is
                } else if (k.length === 1 && !chord) {
                    await cdp("Input.dispatchKeyEvent", { type: "keyDown", text: k, key: k, modifiers: held });
                    await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: k, modifiers: held });
                } else {
                    const up = k.length === 1 ? k.toUpperCase() : k;
                    const code = k.length === 1 ? (/[A-Z]/.test(up) ? "Key" + up : "Digit" + up) : k;
                    const vk = k.length === 1 ? up.charCodeAt(0) : (VK[k] || 0);
                    const down = { type: "rawKeyDown", key: k, code, windowsVirtualKeyCode: vk, modifiers: held };
                    if (step.commands) down.commands = step.commands;
                    await cdp("Input.dispatchKeyEvent", down);
                    await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: k, code, windowsVirtualKeyCode: vk, modifiers: held });
                }
                for (const m of mods.slice().reverse()) {
                    const [key, code, vk, bit] = MODKEY[m];
                    held &= ~bit;
                    await cdp("Input.dispatchKeyEvent", { type: "keyUp", key, code,
                        windowsVirtualKeyCode: vk, modifiers: held });
                }
                await sleep(150);
            }
            // {"file": path, "as": "__name"} -- a LOCAL file's bytes as an
            // ArrayBuffer on window. The drop paths (#193's .moy zips, #194's
            // PICO-8 carts) take real bytes and nothing else, and a base64 blob
            // pasted into a scenario would be a fixture nobody could regenerate.
            // `$NAME` resolves from the environment, so a test can point one
            // scenario at a file it just built in a tmpdir.
            // {"choose": path}: the file chooser the page opened, answered with
            // the file at `path` (a "$ENV" name like "file"'s); {"choose": ""}
            // says how many choosers opened, and answers none.
            if (step.choose !== undefined) {
                const p = step.choose.startsWith("$") ? named(step.choose.slice(1), env)
                    : step.choose ? resolve(HERE, step.choose) : "";
                // a chooser to answer is waited for (`timeout` the ceiling): the
                // page opens it when the console's ask reaches it
                const until = Date.now() + (step.timeout || 10000);
                while (p && !CHOOSERS.length && Date.now() < until) await sleep(100);
                const c = CHOOSERS.shift();
                if (p && c) await cdp("DOM.setFileInputFiles", { files: [p], backendNodeId: c.backendNodeId });
                console.log("   js ->", JSON.stringify("CHOOSER " + (c ? "opened" : "none")));
            }
            if (step.file) {
                const p = step.file.startsWith("$")
                    ? named(step.file.slice(1), env)
                    : resolve(HERE, step.file);
                if (!p) throw new Error("no path for " + step.file);
                const b64 = readFileSync(p).toString("base64");
                const as = step.as || "__file";
                // ...and its NAME beside it, because a drop carries one and half of
                // what the p8 import does with a file is decided by its suffix.
                await evaluate(`window[${JSON.stringify(as)}] =`
                    + ` Uint8Array.from(atob(${JSON.stringify(b64)}),`
                    + ` c => c.charCodeAt(0)).buffer,`
                    + ` window[${JSON.stringify(as + "Name")}] =`
                    + ` ${JSON.stringify(p.split("/").pop())},`
                    + ` "loaded ${b64.length}b64"`);
                console.log("   file ->", p);
            }
            if (step.js) console.log("   js ->", JSON.stringify(await evaluateIn(step.js, step.timeout || JS_MS, !!step.gesture)));
            if (step.shot) await shot(step.shot, step.canvas);
            if (step.page) await pageShot(step.page);
        } catch (e) {
            failed++;
            console.log("STEP FAILED", JSON.stringify(step), "\n  ", e && e.message ? e.message : e);
        }
        took("step " + stepNo++ + " " + Object.keys(step).join(","));
    }
    return failed;
}
function pageConsole() {
    if (logs.length) { console.log("-- page console --"); for (const l of logs.slice(-25)) console.log("  " + l); }
    logs.length = 0;
}

let failed = 0;
if (!SERVE) {
    await load(scenario);
    failed = await runSteps(scenario.steps || []);
    pageConsole();
} else {
    const { createInterface } = await import("node:readline");
    for await (const line of createInterface({ input: process.stdin })) {
        if (!line.trim()) continue;
        let n = 0;
        try {
            const batch = JSON.parse(line);
            if (batch.out) { outdir = resolve(batch.out); mkdirSync(outdir, { recursive: true }); }
            STRICT = !!batch.strict;
            if (batch.base != null || batch.query != null) await load(batch);
            n = await runSteps(batch.steps || [], batch.env || {});
        } catch (e) {
            n++;
            console.log("STEP FAILED (the scenario)", e && e.message ? e.message : e);
        }
        pageConsole();
        console.log("BATCH END " + n);
    }
}
// The default profile is this run's own and goes with it; a pinned one
// (MOY_PROFILE) is the caller's to keep.
// Closed as a person closes it, so what the page put in its storage is on
// disk for the next run on a pinned profile: a SIGTERM drops the last few
// seconds of localStorage (a key paired just before the end). The kill is
// for a Chrome that does not go.
const chromeGone = new Promise((r) => chrome.once("exit", r));
send("Browser.close").catch(() => {});
const closed = await Promise.race([chromeGone.then(() => true),
                                   new Promise((r) => setTimeout(() => r(false), 5000))]);
if (!closed) {
    chrome.kill();
    await Promise.race([chromeGone, new Promise((r) => setTimeout(r, 5000))]);
}
server.close();
// Chrome's helpers can still be writing into it for a moment after the main
// process exits; a profile that will not go is left, never a failed run.
if (!process.env.MOY_PROFILE) {
    try { rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); }
    catch (e) { console.log("profile left behind:", profile, e && e.code); }
}
// Exit only once stdout has drained: process.exit() with a large write still
// pending on a pipe drops its tail, and a `js ->` line holding a framebuffer
// then reaches the reader cut off mid-string.
took("close");
process.stdout.write("", () => process.exit(failed ? 1 : 0));
