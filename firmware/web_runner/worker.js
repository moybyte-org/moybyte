// The console, off the main thread (#176 smoothness).
//
// WHY: the browser's main thread must only REPLAY and BLIT. When the wasm console
// stepped inside the rAF callback, a frame cost ~7ms of console work + ~2ms of blit
// on a 16.7ms budget, so any worst-case frame (a full repaint, a GC sweep) missed
// vsync and dropped -- visible judder, even though total frame cost was LOWER than
// the host web console's. That transport looks smoother precisely because its
// console runs in another process and the page only replays. This worker gives the
// wasm the same division of labour, minus the network.
//
// The worker owns the VM and self-drives the frame loop, POSTING frames as they are
// ready (the push model the WebSocket transport uses). The page keeps only the most
// recent frame, so a slow main thread drops stale frames instead of queueing them.
//
// SINCE MOYCORE STAGE 4 the worker ships PIXELS, not draw commands: the wasm
// rasterizes into an RGB565 framebuffer (moy_gfx, the boards' own kernel) and
// this loop hands the finished bytes to the page, which blits them. The page's
// JS replayer, the wire protocol and the per-surface delta are gone.
//
// Protocol -- main -> worker:
//   {t:"init", search, coarse, touches, channel, scheme, rate, assets, base}  boot the
//                        console; `assets` the loader's Blob URLs by name (null
//                        where none ran) and `base` the page's address; `search` is
//                        location.search (tier + cart), `coarse` the page's
//                        (pointer: coarse), `touches` the touches it reads at
//                        once (web_boot.boot's), `channel` its MOY_CHANNEL, `rate`
//                        its AudioContext's sample rate, the output's (0: none)
//   {t:"input", json}    an {"events":[...]} batch, applied before the next step
//   {t:"sink", port?, rate}  where a frame's samples go: the worklet's MessagePort,
//                        which reports its counters back on it, or (no port)
//                        the page, which reports them as {t:"played", s}
//   {t:"played", s}      the page's sink's counters (page_core.html, THE SINK)
//   {t:"state"}          the console's `state` (web_boot.state_json), for a harness
//   {t:"run"}            start stepping (the page has the console's assets)
//   {t:"fbret", b}       a framebuffer being handed BACK for reuse (see below)
//   {t:"reload"}         dev hot-reload: re-read carts/files/apps.json, restart
//   {t:"kept", state}    the page's answer to {t:"keep"}: "granted" | "denied"
//   {t:"carts"}          list the cart folders (the export picker)
//   {t:"export", cart}   zip one cart out of the VFS
//   {t:"import", name, file}  a dropped File into the store: an MP3 (Music), a .moy zip, a
//                        PICO-8 .p8 / .p8.png, which is CONVERTED first (#194), or
//                        any other file, into its shared folder (a ROM into Roms)
//   {t:"edit", cart, tab}  open a cart in the Editor (the import report's
//                        action); `tab` optionally lands on paint/map/music
//   {t:"backup", file}   the backup its person chose, a File, for the serving
//                        console (THE BACKUP)
//   {t:"open", cart}     play a cart the console holds, as ?cart= does at boot
//   {t:"picked", id, name, buf}  the player's own copy of a file Get Carts
//                        asked for ({t:"pick"}), TRANSFERRED; or
//   {t:"picked", id, cancel}     ...the player closed the question
//   {t:"pod", cart}      play `cart` on the serving board (POST /run)
//   {t:"claim", claim, id, pw, name}  set a board's password by the claim
//                        its Improv answer carried (its first, or a new one
//                        the cable asked for), then pair by it (THE SIGN-IN,
//                        the claim)
//   {t:"takeback"}       its user takes the board back from the browser
//                        that took it (TAKEN)
//   {t:"convert", name, buf, assets, base}  to a CONVERTER (THE CONVERTER):
//                        the one PICO-8 cart it converts, TRANSFERRED
// worker -> main:
//   {t:"status", s}      boot progress text
//   {t:"load", got, n}   the wasm's bytes so far, of n (0: the host compressed them)
//   {t:"assets", json}   the page's metadata payload (size/title/audio/input)
//   {t:"frame", s, fb}   frame metadata + the RGB565 framebuffer, TRANSFERRED
//   {t:"cursor", c, i}   the pointer's shape turned: its name and its family's
//                        picture (web_boot's _cursor_images), the page's CSS cursor
//   {t:"sounds"}         a sound starts after a silence (a `fresh` chunk): the
//                        page asks for a tap where its context cannot play yet
//   {t:"pcm", p, at, fresh}  a frame's samples (Int16Array, TRANSFERRED) for the
//                        page's sink; to a worklet sink the same over its port
//   {t:"error", s, msg}  fatal: the page shows it and stops. msg is the
//                        thrown value's String() (an abort's reason, a
//                        traceback), s that plus the stack's frames
//   {t:"persist", mode, s}   where carts are being kept, in the page's words
//   {t:"keep"}           site mode: ask the browser to make this origin
//                        durable. Sent to the PAGE because storage.persist()
//                        is window-only -- a Worker cannot ask, only look.
//   {t:"pair", pw, cable, why, wait}  this board has not paired this browser,
//                        so the boot waits before its store: the page asks.
//                        `pw` a password can pair it (else only the QR can),
//                        `cable` the board pairs over the cable (a Zero: no
//                        screen, so no QR; My consoles' Manage by cable), `why`
//                        what failed last ("" the first time), `wait`
//                        signInWaitSays' sentence while the board holds wrong
//                        tries off, else ""; `taken` another browser took
//                        the board (TAKEN): the page offers to take it back
//   {t:"key", id, kid, key, reload}  a pairing's new device key for board `id`:
//                        the page keeps it; a boot that waited at the pairing
//                        goes on, and `reload` (a console that ran) loads again
//   {t:"unkey", id}      board `id` refused this browser's key: the page drops it
//   {t:"claimed", ok, why}  the answer to {t:"claim"}: the password set (a
//                        pairing's {t:"key"} follows), or why not
//   {t:"wait", s}        the sync push meets a sign-in wait: the link panel says
//                        `s`, and "" (a push landed) takes it down
//   {t:"pod", s}         the play-on-device link's text after {t:"pod"}
//   {t:"carts", names}   the shelf's folder names
//   {t:"exported", name, buf}  a .moy zip, TRANSFERRED, or a console's backup, a Blob
//                        (`quiet`: its page says itself that it is saved)
//   {t:"imported", s, ok, report, dir}  the result of an import, in the page's
//                        words; `report` is the p8 compatibility summary (the
//                        shared writer's own lines) when there was one
//   {t:"edited", s, ok}  the result of an "open in editor"
//   {t:"ask", a}         the console's rows' asks of the browser (page_link.py)
//   {t:"pick", id, name, size, host}  Get Carts needs a file this page cannot
//                        fetch from `host`: the page asks the player for theirs
//   {t:"unpick", id}     ...and the question is over
//   {t:"installed", folder, d}  an install reached the browser's store
//   {t:"state", json, sink, loop, p8}  the answer to {t:"state"}, with the
//                        sink's counters, the loop's longest waits and the last
//                        conversion's cost (THE CONVERTER)
// a converter -> the console's worker:
//   {t:"stage", s}       the stage it starts (web_p8's words)
//   {t:"converted", r, files, boot, ms, mem}  web_p8.convert_json's answer and
//                        the folder's files by path, TRANSFERRED, with its
//                        VM's boot and its whole run in ms and its wasm memory
// THE MODULES, by name (docs/web_console_online_2026-11.md §3): a page the
// loader (loader.html) booted hands init the pack's assets as Blob URLs, and
// the VM's module, the store's and the wasm come from them; a page served
// whole has none, and they sit beside this script. A Blob URL resolves no
// relative name, so the worker's own requests resolve against the page's
// address (init's `base`) through `fetch` below.
let loadMicroPython = null, store = null, wasmUrl = undefined;
let BASE = self.location ? self.location.href : undefined, ASSETS_IN = null;

async function loadModules(assets) {
    const at = (name, beside) => (assets && assets[name]) || beside;
    ({ loadMicroPython } = await import(at("micropython.mjs", "./micropython.mjs")));
    store = await import(at("moy_store.mjs", "./moy_store.mjs"));
    wasmUrl = assets ? assets["micropython.wasm"] : undefined;
}

function fetch(url, opt) {
    return globalThis.fetch(typeof url === "string" && BASE ? new URL(url, BASE).href : url, opt);
}

let mp = null, step = null, applyEvents = null, assets = null, reload = null;
// The drop's and the export's Python entry points (#194), bound at boot like
// the rest.
let importP8Json = null, p8Target = null, importArchiveJson = null, exportCart = null, dropKind = null;
let dropFile = null;
let editCart = null, openCart = null, stateJson = null;
let wantAssets = false;   // an assets request that arrived before the VM was up
let idleCollect = null;
let fbAddr = null, fbLen = null;
// The 3.4 sync push: about once a second, ask the console (moy_sync's
// watchers) for a batch of committed changes and POST it to the RELATIVE
// /sync -- a page served from a board writes back to that board; one served
// by a static host gets a 404/405/501 on the first try and push turns off
// for good. ONE batch in flight at a time, so ops arrive in order and a
// failed send simply requeues on the Python side (syncAck false).
//
// The batch is an OPAQUE string here, which is what lets the carts store and
// the #108 user files share this pump untouched: which root a batch speaks
// for is inside the body, chosen by web_boot, and the disable-on-404 above is
// about the ENDPOINT, not about either store. Whether the files half runs at
// all is settled once at boot by the files.json fetch (see writeFiles).
let syncPoll = null, syncKept = null, syncAck = null, syncOff = null, syncRoot = null, syncTooBusy = null,
    syncTheirs = null, syncBlocked = null, syncLanded = null, rescan = null,
    trashWants = null, trashOwes = null, trashPulled = null, trashListed = null;
let openJson = null, openSaid = null;
let syncBusy = false, lastSyncAt = 0;
const SYNC_MS = 1000;
// How long the board may stay silent before this page admits it is gone. A
// board that is merely busy serving can miss a few sweeps, and 15 seconds of
// silence is not busy.
//
// TIME, NOT A COUNT (2026-08-30). It was "15 consecutive failed pushes", which
// is 15 seconds ONLY while there is something to push every second -- and a
// page nobody is typing into pushes NOTHING, so the counter never advanced and
// an idle tab watching a board that had been switched off sat there for
// minutes. Reported from a real session: "I turned off wasm while I was
// connected... I only got this after like a minute or more". A clock cannot
// have that bug, and it also makes the sentence below TRUE, which the count
// only was by coincidence.
const SYNC_GIVE_UP_MS = 15000;
// What an idle page asks with. GET /sync is the capability marker: open on a
// pinned board by design, no store walk behind it, `{"sync":1, ...}` either way --
// the cheapest question that has an answer. Slower than the push sweep because
// nothing is waiting on it; still well inside the give-up.
const HEARTBEAT_MS = 3000;
let lastHeartbeatAt = 0;
// The clock the give-up reads: when the board last answered ANYTHING.
let lastSyncOkAt = 0;
let syncFailing = false;      // at least one failure since the last answer
// Is there work this page holds that the board has not taken? Set when a poll
// hands us a batch, cleared when one is accepted. THIS is what decides whether
// a disconnect is frightening or merely inconvenient -- see syncLost.
let outstanding = false;
let syncLostSaid = false;
let syncWaitSaid = false;     // the link panel is showing a sign-in wait

function syncFailed(now) {
    syncFailing = true;
    if (wifiMove) return;                       // THE MOVE: silence is expected
    if (!lastSyncOkAt) lastSyncOkAt = now;      // first contact never made
    if (now - lastSyncOkAt >= SYNC_GIVE_UP_MS) syncLost();
}

function syncOk(now) {
    lastSyncOkAt = now;
    syncFailing = false;
    syncLostSaid = false;
}

// The board stopped answering. In BOARD MODE this page keeps no local store by
// design, so whatever has not been pushed lives only in this tab -- which is
// why this is the one disconnect that can carry a data-loss warning.
//
// CAN, not does. The warning is for work at risk, and this page KNOWS whether
// it is holding any: `outstanding` is true only when a batch was polled and
// never accepted. Telling an idle reader that "anything you changed in the last
// few seconds is only in this tab" when they changed nothing is the cry-wolf
// half of the same mistake the expected/lost split exists to avoid -- and it
// was what a real session got after switching the console off deliberately.
function syncLost(head, body) {
    if (syncLostSaid) return;
    syncLostSaid = true;
    persist("none", outstanding
        ? "the console is not answering -- recent changes are only here"
        : "the console is not answering");
    self.postMessage({ t: "lost", kind: "lost", risk: outstanding,
        head: head || "the console stopped answering",
        body: body || ("It has not answered for "
                       + Math.round(SYNC_GIVE_UP_MS / 1000) + " seconds.") });
}
// #9 physical I/O: the same pump shape as the sync push, at a physical-I/O
// rate. A cart's pin_write QUEUES (gpio_link.py: it must never stall a frame
// on the wire), so the pace here IS the latency a kid feels between the cart
// deciding and the LED changing. 33ms is one console frame; below that the
// round trip is the limit anyway, and above it a blink starts to look laggy.
// The busy flag is what keeps it honest: one POST in flight, and whatever
// happened while it was away coalesces into the next batch.
let gpioPoll = null, gpioAck = null, gpioOff = null;
let gpioBusy = false, lastGpioAt = 0;
const GPIO_MS = 33;
// The board's UPDATER, reached through the same shape (#41/#53). One second,
// not GPIO's 33ms: nothing here is felt by a running cart, and the numbers this
// carries change on the scale a flash write takes. The pump only speaks when a
// SCREEN is waiting -- `updateWants` is false on an idle console, so a page
// nobody is updating from never touches the wire.
let updatePoll = null, updateWants = null, updateAck = null, updateOff = null;
// A board's WI-FI (wifi_link.py over the board's sealed /wifi), the same shape
// again: asked once a second while a scan, a move or the open panel waits on
// it, and seldom otherwise. THE MOVE: a join takes the board off the network
// this page reaches it over, so from its answer until the board's two windows
// have passed (`wifiMove.until`) a silence is the move, never a loss, and the
// sync's give-up waits. The board found again settles it (it failed and came
// back, or the new network reaches this page too); still silent at the end,
// it moved, and the page says where it went.
let wifiPoll = null, wifiWants = null, wifiAck = null, wifiMoved = null;
let wifiBusy = false, lastWifiAt = 0, wifiMove = null;
const WIFI_MS = 1000;
let updateBusy = false, lastUpdateAt = 0;
// Settings' Backups page on a page a console serves (backup_link.py): THE BACKUP, below.
let backupPoll = null, backupEvent = null, backupRun = 0, backupJob = 0;
const UPDATE_MS = 1000;
// GET CARTS (#124), site mode: the console's carts_link queues what it needs
// -- a fetch, a drop, an install to keep, a record, a file from the player --
// and this pump does it and answers through cartsSay. Polled every frame
// while anything is under way and every CARTS_IDLE_MS otherwise: the answers
// themselves never wait on the poll, only a new request does.
//
// A fetch's body is written into a SPOOL FILE in the VFS as fetch hands it
// over, and the console reads that file as far as it has grown: the bytes
// live in this worker's memory and never in the VM's heap. Python can only
// read between frames, which is exactly when these callbacks run.
let cartsPoll = null, cartsEvent = null, lastCartsAt = 0;
const CARTS_IDLE_MS = 100;
const cartsLive = new Map();          // id -> {ac, stream, path} or {pick, path}
function cartsSay(ev) {
    if (!cartsEvent) return;
    try { cartsEvent(JSON.stringify(ev)); }
    catch (e) { console.log("[moy] carts: answer refused -- " + e); }
}
// One OPFS writer at a time: the sweep's batches and an install's commit both
// write the carts store, in the order they were asked for.
let opfsChain = Promise.resolve();
function opfsSerial(fn) {
    const p = opfsChain.then(fn);
    opfsChain = p.catch(() => { });
    return p;
}

// MODE 1 (#193): the same batches, applied into OPFS instead of POSTed. `mode`
// is decided ONCE at boot, before anything is written, because it decides where
// the VFS is seeded FROM -- a board's carts.json, or the browser's own store.
//   "board"  a console served this page; it owns the carts, nothing is kept here
//   "site"   a static host; OPFS is the truth and survives the reload
//   "none"   site mode with no usable OPFS: in memory, and the page SAYS so
// ONE OPFS store per registered root (site mode), keyed by root id -- so the
// carts store and the #108 files store persist side by side and a new root
// would be one more entry, not a second variable. null for a root whose OPFS
// could not be opened (that root then runs in memory; the page says so).
let mode = null, persistFails = 0, persistSaid = false;
const opfsStores = {};
let persistBatches = 0;
const PERSIST_GIVE_UP = 3;
// What the browser answered when asked to KEEP this origin (site mode only;
// moy_store's requestPersistence has the three outcomes). "granted" is the
// only one that lets the chip say the carts are safe here -- every other one
// means saved-but-evictable, and #193's rule is that eviction is never the
// silent kind. `sitePartial` is the seed tally's "some roots had no OPFS", kept
// so a later batch cannot quietly upgrade a partial store's sentence.
let keep = null, sitePartial = false;
let running = false, inbox = [];
// The audio sink (page_core.html, THE SINK): null before the page names it,
// "page", or the worklet's port; `played` its count of samples played, -1
// with no sink, and `heardAt` when that count arrived.
let sink = null, sinkStats = null, played = -1, sinkRate = 0, heardAt = 0;
// What the console's pull tops its depth up from: the count as of now, the
// last one heard moved on at the sink's rate for the time since it arrived.
// A count is late whenever the thread that sends it (the audio thread's
// port, the page's frame) is held up, and the sink plays on meanwhile: read
// as it was, it says the sink still holds what it has played, the pull
// renders nothing, and a count late by the depth empties it. Moved on from
// when it ARRIVED, it is never ahead of a sink that plays. A sink that
// stops (a suspended context, a hidden page's frames) is taken to play on
// for SINK_AGE_MAX_MS at most, which the worklet's ring (1<<16 samples)
// holds on top of the depth.
const SINK_AGE_MAX_MS = 250;
function playedNow() {
    if (played < 0 || !sinkRate || !heardAt) return played;
    const age = Math.min(performance.now() - heardAt, SINK_AGE_MAX_MS);
    return played + Math.floor(age * sinkRate / 1000);
}
function sinkSet(port, rate) {
    sink = port || "page";
    sinkRate = +rate || 0;
    played = 0;
    heardAt = 0;
    if (port) port.onmessage = (e) => { sinkHeard(e.data); };
}
function sinkHeard(s) {
    const now = performance.now();
    if (LOOP && waitFrom.heard) longest("heard", now - waitFrom.heard);
    waitFrom.heard = now;
    sinkStats = s;
    played = s.played;
    heardAt = now;
}
// The loop's longest waits since the stream that plays began (its `fresh`
// chunk), for `__moyState().loop`, each in ms with the sink's play time in s
// (`played` as this worker last heard it) when it ended: `frame` between two
// frames, `step` one step of the console (a collection the VM's allocation
// triggers lands in it), `gc` the loop's own collect, `sweep` the store's
// sweep (syncPump), `ship` between two chunks sent to the sink, `heard`
// between two of the sink's counts arriving.
// Set against the sink's `lull` they say which side a stall was on. And the
// HOLDS: every `frame` or `heard` wait of HOLD_MS or more, half the media
// depth (web_boot._AUDIO_MEDIA_TARGET), counted (`holds`) and summed in ms
// (`held`): this thread, or the one that sends the sink's count, held up
// long enough to empty most of the sink, which no pull can make up for.
let LOOP = null;
const waitFrom = { frame: 0, ship: 0, heard: 0 };
const HOLD_MS = 125;
function longest(k, ms) {
    if (ms >= HOLD_MS && (k === "frame" || k === "heard")) {
        LOOP.holds++;
        LOOP.held += Math.round(ms);
    }
    if (ms <= LOOP[k]) return;
    LOOP[k] = Math.round(ms);
    LOOP[k + "At"] = sinkRate ? Math.round(Math.max(0, played) * 1000 / sinkRate) / 1000 : 0;
}
// A frame's samples, read out of the wasm heap where the pull rendered them,
// to the sink: step_frame_json leaves their count, the first's index, whether
// they start a stream and their address at `pcmAt` (web_boot._PCM, four
// 64-bit integers), so a frame that only moves samples crosses back with no
// string.
// Answers whether there were any.
let pcmAt = 0;
function shipPCM() {
    const heap = mp._module.HEAPU8;
    const r = new BigInt64Array(heap.buffer, pcmAt, 4);
    const n = Number(r[0]);
    if (!n) return false;
    if (!sink) return true;
    const at = Number(r[1]), fresh = Number(r[2]), pa = Number(r[3]), b = new Int16Array(n);
    new Uint8Array(b.buffer).set(heap.subarray(pa, pa + 2 * n));
    const c = { p: b, at: at, fresh: fresh }, now = performance.now();
    if (fresh) LOOP = { frame: 0, frameAt: 0, step: 0, stepAt: 0, gc: 0, gcAt: 0,
                          sweep: 0, sweepAt: 0, ship: 0, shipAt: 0, heard: 0, heardAt: 0,
                          holds: 0, held: 0 };
    else if (LOOP) longest("ship", now - waitFrom.ship);
    waitFrom.ship = now;
    if (fresh) self.postMessage({ t: "sounds" });
    if (sink === "page") self.postMessage(Object.assign({ t: "pcm" }, c), [b.buffer]);
    else sink.postMessage(c, [b.buffer]);
    return true;
}
// Framebuffer ping-pong. A painted frame is copied out of the wasm heap into a
// plain ArrayBuffer and TRANSFERRED to the page (zero-copy handoff); the page
// posts the buffer back once it has blitted, and we reuse it. Allocating a
// fresh 1.2MB buffer 60 times a second instead would hand V8 a major GC to do
// during play, which is exactly the class of hitch this build spent months
// removing on the Python side.
//
// SharedArrayBuffer would avoid the copy entirely and is deliberately NOT used:
// it requires COOP/COEP response headers, and dist/ must stay a folder of
// static files anyone can host (GitHub Pages included).
let fbPool = [];
const FRAME_MS = 1000 / 60;
// GC scheduling (the surface-model gate-0 finding): web_boot raises the VM's
// collect trigger from the port's 16KB (which made EVERY painted frame pay a
// full ~67ms collect at this boundary) to megabytes of allocation, and the
// worker lands one collect of its own on the 3rd consecutive quiet frame (idle
// -- the hitch is invisible), once per quiet streak. While a stream plays no
// frame is quiet (STREAM_FRAMES since its last samples): its frames ship
// nothing only while the sink's count is late, its lead at its lowest.
// Through sustained activity the VM's trigger is what bounds the heap:
// SPLIT_HEAP_AUTO grows the heap instead of collecting only inside one call,
// and the trigger's collect lands as the call that crossed it returns. The
// worker adds no periodic collect of its own: a frame path that allocates
// meets the trigger anyway (a playing station's desk does, every few
// seconds), one that does not has nothing to free, and a pause is the mark of
// the live set plus the sweep of the heap whatever the garbage, taken out of
// the sink's lead while a stream plays. Asking the VM how much it allocated
// (gc.mem_alloc walks the heap's table) costs about what a collect does.
const IDLE_QUIET_FRAMES = 3, STREAM_FRAMES = 30;
let quietStreak = 0, idleCollected = false, sincePcm = STREAM_FRAMES;
// Worker-side perf accounting, reported every WP_MS and printed by the page's
// plog line: step mean/max, painted frames, >20ms stalls, and the cost of the
// out-of-band calls (assets/collect/input) that block this same loop.
const WP_MS = 2000;
let WP = { n: 0, sum: 0, max: 0, maxB: 0, painted: 0, bytes: 0, slow: 0,
           assets: 0, assetsN: 0, gc: 0, gcN: 0, inp: 0, inpN: 0, t: 0 };
function wpFlush() {
    const now = performance.now();
    if (!WP.t) { WP.t = now; return; }
    const dt = (now - WP.t) / 1000;
    if (dt <= 0) return;
    self.postMessage({ t: "wperf", s:
        "step " + (WP.n ? WP.sum / WP.n : 0).toFixed(2) + "/" + WP.max.toFixed(1) +
        " ms mean/max (worst frame " + (WP.maxB / 1024).toFixed(1) + "KB)" +
        " | steps " + (WP.n / dt).toFixed(1) + "/s painted " + (WP.painted / dt).toFixed(1) +
        "/s | >20ms " + WP.slow +
        " | assets " + WP.assetsN + "x" + (WP.assetsN ? WP.assets / WP.assetsN : 0).toFixed(0) +
        "ms gc " + WP.gcN + "x" + (WP.gcN ? WP.gc / WP.gcN : 0).toFixed(0) +
        "ms input " + WP.inpN + "x" + (WP.inpN ? WP.inp / WP.inpN : 0).toFixed(1) + "ms" });
    WP = { n: 0, sum: 0, max: 0, maxB: 0, painted: 0, bytes: 0, slow: 0,
           assets: 0, assetsN: 0, gc: 0, gcN: 0, inp: 0, inpN: 0, t: now };
}
setInterval(wpFlush, WP_MS);

function say(s) { self.postMessage({ t: "status", s: s }); }

// A COMPILED CART ("runtime": "wasm"), run beside the console as a SIBLING
// WebAssembly module: this worker's own engine compiles and instantiates the
// cart's main.wasm, never an engine inside the VM. The console drives it
// exactly as a board's does -- moycore through the session surface
// (native/moy_wasm/moy_wasm_session.h), which native/moy_wasm_web implements
// by calling `Module.moyEngine` below to open, bind, run a hook and close --
// so the Player, the fit check, the canvas and the verbs are the boards'.
//
// The cart's "moy" imports are adapters over libmoy's import table, generated
// from the table's own signature strings (moy_web_natives): every verb the
// cart calls is the C function every host calls (moycore's libmoy/moy_wasm.c),
// with the same marshalling, blit, read and traps. This is moy-spec's web
// player's adapter (runner/cart.js) on this worker's VM. A compiled app's
// "moybyte.app" imports are the same adapters over the app ABI's rows
// (moy_web_app_natives, native/moy_app/moy_app_wasm.h), and so are a cart's
// imports from Moybyte's own extensions (moy_web_ext_natives,
// native/moycore/moycore_wasm_ext.h). The two modules have
// separate memories, so a pointer the cart hands over is an offset into ITS
// memory: where a row says '*~' -- a pointer and the length it covers -- the
// range is bounds-checked against the cart's memory, copied into the VM's,
// passed to C as that copy, and copied back when the call returns. A pointer
// a row carries as a plain i32 (blit's frame, camera's out) is the binding's
// to reach, through span() and store() (`Module.moyCart`, libmoy's embed.c).
// A trap the binding raises is thrown as a JavaScript exception, which
// unwinds the cart exactly as a wasm trap does.
//
// A cart's par items run here, on this one thread, one after another: the
// cart's memory is not shared, so no other worker could reach it. The binding
// calls item() for each, which moves the cart's own stack pointer as every
// host does.
const OUT_OF_BOUNDS = "out of bounds memory access";
class CartTrap extends Error {}

export function installCartEngine(M) {
    const dec = new TextDecoder();
    const u32 = () => new Uint32Array(M.HEAPU8.buffer);   // fresh: growth replaces it
    const cstr = (p) => {
        const h = M.HEAPU8;
        let e = p;
        while (h[e]) e++;
        return dec.decode(h.subarray(p, e));
    };
    // '*~' is one pointer-and-length pair; every other letter one scalar.
    const params = (sig) => {
        const inner = /^\((.*)\)(.?)$/.exec(sig)[1];
        const out = [];
        for (let k = 0; k < inner.length; k++) {
            if (inner[k] === "*" && inner[k + 1] === "~") { out.push("span"); k++; }
            else out.push(inner[k]);
        }
        return out;
    };
    let C = null;              // the VM's exports this engine calls (open's `vm`)
    let w = 0;                 // the binding the table is called with
    let instance = null, memory = null, imports = null, limit = -1;
    let owned = [];            // the VM-side copies of the current import call
    const cartBytes = () => new Uint8Array(memory.buffer);
    const scratch = (n) => {
        const p = C.malloc(n > 0 ? n : 1);
        owned.push(p);
        return p;
    };
    const trapText = (p) => (p ? cstr(p) : "");
    const reach = {
        // One of par's items: _par(i, arg) with the cart's stack pointer at sp,
        // then the stack pointer as it was. 0 when it returned; 1 when it threw,
        // with the trap recorded unless the binding recorded its own.
        item(i, arg, sp) {
            const ex = instance.exports;
            const g = ex.__stack_pointer;
            const saved = g.value;
            g.value = sp;
            try {
                ex._par(i, arg);
                return 0;
            } catch (e) {
                if (!(e instanceof Error)) throw e;
                if (!C.trapped(w)) {
                    const msg = String(e.message || e);
                    const b = new TextEncoder().encode(msg + "\0");
                    const p = C.malloc(b.length);
                    M.HEAPU8.set(b, p);
                    C.itemTrap(w, p);
                    C.free(p);
                }
                return 1;
            } finally {
                g.value = saved;
            }
        },
        span(off, n) {
            const mem = cartBytes();
            if (off + n > mem.length) return 0;
            const p = scratch(n);
            M.HEAPU8.set(mem.subarray(off, off + n), p);
            return p;
        },
        store(off, src, n) {
            const mem = cartBytes();
            if (off + n > mem.length) return 0;
            mem.set(M.HEAPU8.subarray(src, src + n), off);
            return 1;
        },
    };
    // One import per row of a table (`natives`: the "moy" table's, the app
    // extension's "moybyte.app" rows, or one of Moybyte's own extensions'
    // modules, native/moycore/moycore_wasm_ext.h), each an adapter over the
    // row's C.
    function adapters(natives) {
        const cp = C.malloc(4);
        const base = natives(cp);
        const n = u32()[cp >> 2];
        C.free(cp);
        const out = {};
        for (let i = 0; i < n; i++) {
            const h = u32(), at = (base >> 2) + i * 4;   // NativeSymbol: four words
            const name = cstr(h[at]), fn = C.fn(h[at + 1]), kinds = params(cstr(h[at + 2]));
            out[name] = (...args) => {
                if (!w) throw new CartTrap("moy: an import ran before the cart was bound");
                const cargs = [w];
                const copies = [];
                const outer = owned;
                let a = 0;
                owned = [];
                try {
                    for (const k of kinds) {
                        if (k !== "span") { cargs.push(args[a++]); continue; }
                        const off = args[a++] >>> 0, len = args[a++] >>> 0;
                        const mem = cartBytes();
                        if (off + len > mem.length) throw new CartTrap(OUT_OF_BOUNDS);
                        const p = scratch(len);
                        M.HEAPU8.set(mem.subarray(off, off + len), p);
                        copies.push([off, p, len]);
                        cargs.push(p, len);
                    }
                    const r = fn(...cargs);
                    for (const [off, p, len] of copies)
                        cartBytes().set(M.HEAPU8.subarray(p, p + len), off);
                    const t = C.trapped(w);
                    if (t) throw new CartTrap(trapText(t));
                    return r;
                } finally {
                    for (const p of owned) C.free(p);
                    owned = outer;
                }
            };
        }
        return out;
    }
    // The table's `read`, a long one made in pieces, so a game's file is in the
    // page once, in the cart's memory, and never whole in the VM's beside it.
    function pieced(table) {
        const read = table.read;
        if (read) table.read = (name, n, at, dst, len) => {
            let got = 0;
            do {
                const k = len > WINDOW ? Math.min(WINDOW, len - got) : len;
                const r = read(name, n, at + got, dst + got, k);
                if (r <= 0) return got || r;
                got += r;
                if (r < k) break;
            } while (got < len);
            return got;
        };
        return table;
    }
    M.moyEngine = {
        // Compile and instantiate the cart (the session's load, which the host
        // half has already checked against SPEC.md 16's shape). "" when it
        // stands, else why it does not, in the words the Player reads: a
        // memory the browser would not give is "out of memory".
        open(bytes, vm) {
            C = vm;
            try {
                // COMPILE FIRST. `bytes` is a view into the VM's own HEAPU8
                // (web_open's HEAPU8.subarray). On the FIRST open ever,
                // `adapters()` below calls into the VM (C.malloc/C.natives)
                // to build the import table, and that call can GROW the
                // VM's memory -- which DETACHES every view taken before the
                // growth, `bytes` included, reading back length 0
                // ("BufferSource argument is empty"). WebAssembly.Module()
                // only ever needs `bytes` for this one call, so nothing
                // after it may still depend on that view.
                // cart_engine_test.mjs pins it with a VM that grows on its
                // first malloc.
                const module = new WebAssembly.Module(bytes);
                if (!imports) {
                    imports = { moy: pieced(adapters(C.natives)) };
                    if (C.appNatives) imports["moybyte.app"] = adapters(C.appNatives);
                    for (let i = 0; C.extModule && C.extModule(i); i++)
                        imports[cstr(C.extModule(i))] = adapters((cp) => C.extNatives(i, cp));
                }
                instance = new WebAssembly.Instance(module, imports);
            } catch (e) {
                instance = null;
                const msg = whyOf(e);
                if (e instanceof RangeError) return "out of memory: " + msg;
                return (e instanceof WebAssembly.CompileError ? "load: " : "instantiate: ") + msg;
            }
            memory = instance.exports.memory;
            M.moyCart = reach;
            return "";
        },
        bind(binding) { w = binding; },
        // One hook: null when it returned, else what it threw. Only an Error is
        // the cart's: anything else is the VM's own unwinding passing through.
        hook(h, dt) {
            const ex = instance.exports;
            try {
                if (h === 0) ex._init();
                else if (h === 1) ex._update(dt);
                else ex._draw();
                return null;
            } catch (e) {
                if (!(e instanceof Error)) throw e;
                return String(e.message || e);
            }
        },
        // A compiled cart's `world_event` (the C face's moy_wasm_session_event),
        // answered as a hook is.
        event(id, self, other) {
            const fn = instance.exports.world_event;
            if (!fn) return "the module exports no world_event(i32, i32, i32)";
            try {
                fn(id, self, other);
                return null;
            } catch (e) {
                if (!(e instanceof Error)) throw e;
                return String(e.message || e);
            }
        },
        // A compiled app's canvas draw, its `_uitree_draw` (the C face's
        // moycore_ui_draw_call): 1 drawn, 0 it exports none, -1 it threw.
        draw(node, x, y, w, h) {
            const fn = instance && instance.exports._uitree_draw;
            if (!fn) return 0;
            try {
                fn(node, x, y, w, h);
                return 1;
            } catch (e) {
                if (!(e instanceof Error)) throw e;
                return -1;
            }
        },
        // A compiled app's canvas keys=, its `_uitree_keys` (the C face's
        // moycore_ui_keys_call): 1 it took the keys, 0 it left them or exports
        // none, -1 it threw.
        keys(node) {
            const fn = instance && instance.exports._uitree_keys;
            if (!fn) return 0;
            try {
                return fn(node) ? 1 : 0;
            } catch (e) {
                if (!(e instanceof Error)) throw e;
                return -1;
            }
        },
        close() {
            instance = memory = null;
            w = 0;
            M.moyCart = null;
        },
        // The largest memory, in pages, this browser gives one module: the
        // fit check's figure, found once by allocating it.
        limitPages() {
            if (limit < 0) {
                limit = 0;
                for (let p = 65536; p >= 16; p >>= 1) {
                    try {
                        new WebAssembly.Memory({ initial: p, maximum: p });
                        limit = p;
                        break;
                    } catch (e) { }
                }
            }
            return limit;
        },
    };
}

// A WASI COMMAND the site's shell runs (native/moy_wasm_web/moy_wasi_web.h):
// the module compiled and instantiated here, a sibling of the VM as a
// compiled cart is, its imports the rows the VM's C registers
// (moy_web_cmd_row), each called with the module's own arguments -- a
// pointer is an offset in the module's memory -- or, where the C hands a
// row's signature, each pointer and length it marks `*~` copied into the VM
// first. What a row's C reaches of that memory is copied into the VM's
// (span) and its changed bytes copied back when the row returns; then, where
// the C says the module unwinds (proc_exit, Ctrl-C, the budget), it is thrown
// through the module. `_start` runs inside
// the shell door's crossing, to its end. Every decision is the C's: this only
// compiles, instantiates, calls and moves bytes.
class CommandEnd extends Error {}

export function installCommandEngine(M) {
    let C = null, run = 0, module = null, instance = null, spans = [];
    const bytes = () => new Uint8Array(instance.exports.memory.buffer);
    const cstr = (p) => {
        const h = M.HEAPU8;
        let e = p;
        while (h[e]) e++;
        return new TextDecoder().decode(h.subarray(p, e));
    };
    M.moyCommand = {
        load(code) {
            try {
                module = new WebAssembly.Module(code);
            } catch (e) {
                return { why: "load: " + whyOf(e) };
            }
            const out = [];
            for (const i of WebAssembly.Module.imports(module))
                out.push(["i", i.kind, i.module, i.name].join("\t"));
            for (const x of WebAssembly.Module.exports(module))
                out.push(["e", x.kind, x.name].join("\t"));
            return { listing: out.map((l) => l + "\n").join("") };
        },
        instantiate(r, vm) {
            C = vm;
            run = r;
            const imports = {};
            const at = C.malloc(12);
            try {
                for (let i = 0; ; i++) {
                    const fi = C.row(i, at, at + 4, at + 8);
                    if (fi < 0) break;
                    const h = new Uint32Array(M.HEAPU8.buffer, at, 3);
                    const mod = cstr(h[0]), name = cstr(h[1]), fn = C.fn(fi);
                    // the argument indices a `*~` pair starts at, where copied
                    const pairs = [];
                    if (h[2]) {
                        const sig = /^\((.*)\)/.exec(cstr(h[2]))[1];
                        for (let k = 0, n = 0; k < sig.length; k++, n++) {
                            if (sig[k] === "*" && sig[k + 1] === "~") { pairs.push(n); k++; n++; }
                        }
                    }
                    (imports[mod] = imports[mod] || {})[name] = (...a) => {
                        const outer = spans;
                        spans = [];
                        let r;
                        try {
                            for (const k of pairs) {
                                const p = M.moyCommand.span(a[k] >>> 0, a[k + 1] >>> 0);
                                if (!p) throw new Error("out of bounds memory access");
                                a[k] = p;
                            }
                            r = fn(run, ...a);
                            for (const [off, p, was] of spans) {
                                const mem = bytes(), now = M.HEAPU8;
                                for (let k = 0; k < was.length; k++)
                                    if (now[p + k] !== was[k]) mem[off + k] = now[p + k];
                            }
                        } finally {
                            for (const s of spans) C.free(s[1]);
                            spans = outer;
                        }
                        if (C.thrown(run)) throw new CommandEnd("exit");
                        return r;
                    };
                }
            } finally {
                C.free(at);
            }
            try {
                instance = new WebAssembly.Instance(module, imports);
            } catch (e) {
                instance = null;
                const msg = whyOf(e);
                return (e instanceof RangeError ? "out of memory: " : "instantiate: ") + msg;
            }
            if (!(instance.exports.memory instanceof WebAssembly.Memory)) {
                instance = null;
                return "instantiate: the module exports no memory";
            }
            return "";
        },
        // `_start` to its end: null, or what it threw. Only an Error is the
        // module's: anything else is the VM's own unwinding, and is rethrown.
        run() {
            try {
                instance.exports._start();
                return null;
            } catch (e) {
                if (!(e instanceof Error)) throw e;
                return String(e.message || e);
            }
        },
        span(off, n) {
            const mem = bytes();
            if (off + n > mem.length) return 0;
            const p = C.malloc(n > 0 ? n : 1);
            if (!p) return 0;
            const was = mem.slice(off, off + n);
            M.HEAPU8.set(was, p);
            spans.push([off, p, was]);
            return p;
        },
        close() {
            module = instance = null;
            run = 0;
        },
    };
}

// THE BIG FILES. A person's file of moy_sync.BIG or more (a ROM, a disc, a
// recording, a long text) stays in the browser's storage while the console
// runs: the VFS holds a node with its name, size and date and none of its
// bytes, and a read takes them from the storage at the place it asks for. The
// node is MEMFS's own with its `read` turned to the store's File
// (FileReaderSync: the VM cannot wait, and a File is read by any number of
// tabs at once, OPFS's and IndexedDB's alike, where a sync access handle is
// made asynchronously and is one tab's), so a listing, a stat, a rename, a move
// and a delete are the VFS's as any file's.
//
//   A READ goes through one WINDOW a file holds while it is open: a disc read
//     by the sector asks the storage once every WINDOW bytes. One as long as
//     the window goes straight to who asked.
//   A WRITE makes the node an ordinary memory file again: emptied first, as
//     every whole-file write does, without reading it, else read whole
//     (WARM_MAX at most: EFBIG). The sweep names it changed and it goes back
//     to the storage (keepOne).
//   A COPY (moy_fs_clone: Files' Duplicate, the shell's cp) is a node over the
//     same File until the pump has copied it in the storage.
//   THE PLACES. `held` has each node's place in the store; the pump (bigPump)
//     follows a node the VFS moved or let go, before the sweep's batch goes
//     out. A File dies with its path, so a move gives the node the new one
//     with the frame loop held (still), and a file still open is deleted once
//     it is closed.
const WINDOW = 262144, WARM_MAX = 33554432;
const E_FBIG = 22, E_IO = 29;             // emscripten's errno values

function bigFiles(FS, vfs) {
    // node -> its place in the store: a path, a parked file's handle, or null
    // for a copy the store has yet to make
    const held = new Map();
    const empty = new Uint8Array(0);
    let own = null;                      // MEMFS's ops for a file
    const node = (path) => {
        try { return FS.lookupPath(path).node; } catch (e) { return null; }
    };
    const bytes = (file, at, n) => {
        try {
            const b = new Uint8Array(new FileReaderSync().readAsArrayBuffer(file.slice(at, at + n)));
            if (b.length === n) return b;
        } catch (e) { console.log("[moy] files: " + file.name + " not read -- " + e); }
        throw new FS.ErrnoError(E_IO);
    };
    const warm = (n, whole) => {
        if (whole && n.usedBytes > WARM_MAX) throw new FS.ErrnoError(E_FBIG);
        n.contents = whole ? bytes(n.file, 0, n.usedBytes) : empty;
        if (!whole) n.usedBytes = 0;
        n.file = n.win = null;
        n.node_ops = own.node;
        n.stream_ops = own.stream;
    };
    const ops = () => ({
        node: Object.assign({}, own.node, {
            setattr(n, a) {
                if (n.file && a.size !== undefined) warm(n, a.size > 0);
                own.node.setattr(n, a);
            },
        }),
        // An open stream keeps the ops it opened with, so each asks the node.
        stream: Object.assign({}, own.stream, {
            read(st, buf, off, len, pos) {
                const n = st.node;
                if (!n.file) return own.stream.read(st, buf, off, len, pos);
                const end = Math.min(pos + len, n.usedBytes);
                let at = pos;
                while (at < end) {
                    if (end - at >= WINDOW) {
                        buf.set(bytes(n.file, at, WINDOW), off + at - pos);
                        at += WINDOW;
                        continue;
                    }
                    let w = n.win;
                    if (!w || at < w.at || at >= w.at + w.b.length) {
                        const from = at - at % 65536;
                        w = n.win = { at: from, b: bytes(n.file, from,
                                                         Math.min(WINDOW, n.usedBytes - from)) };
                    }
                    const k = Math.min(end, w.at + w.b.length) - at;
                    buf.set(w.b.subarray(at - w.at, at - w.at + k), off + at - pos);
                    at += k;
                }
                return Math.max(0, end - pos);
            },
            write(st, ...a) {
                if (st.node.file) warm(st.node, true);
                return own.stream.write(st, ...a);
            },
            mmap(st, ...a) {
                if (st.node.file) warm(st.node, true);
                return own.stream.mmap(st, ...a);
            },
            close(st) { st.node.win = null; },
        }),
    });
    let mine = null;
    const big = {
        held, node: (rel) => node(vfs + "/" + rel),
        // `n`'s bytes left to `file`, which the store has at `rel`.
        leave(n, rel, file) {
            if (!own) {
                own = { node: n.node_ops, stream: n.stream_ops };
                mine = ops();
            }
            n.contents = empty;
            n.usedBytes = file.size;
            n.mtime = n.ctime = file.lastModified;
            n.file = file;
            n.win = null;
            n.node_ops = mine.node;
            n.stream_ops = mine.stream;
            held.set(n, rel);
        },
        // `file` at `rel` of the VFS and of the store.
        put(rel, file) {
            const path = vfs + "/" + rel;
            mkdirs(dirOf(path));
            FS.writeFile(path, empty);
            big.leave(node(path), rel, file);
        },
        // Where the VFS has `n`: its path under the root, null once it is
        // gone, "" anywhere else.
        at(n) {
            const top = node(vfs);
            let rel = "";
            for (; n !== top; n = n.parent) {
                if (n.parent === n) return "";
                if (n.parent.contents[n.name] !== n) return null;
                rel = rel ? n.name + "/" + rel : n.name;
            }
            return rel;
        },
        open: (n) => FS.streams.some((st) => st && st.node === n),
        warm(n) { if (n.file) warm(n, true); },
        // A copy of the big file at `from`, or false for any other.
        clone(from, to) {
            const src = node(from);
            if (!src || !src.file || node(to) === src) return false;
            try { FS.writeFile(to, empty); } catch (e) { return false; }
            const n = node(to);
            if (!big.at(n)) return false;       // not among the files: bytes
            big.leave(n, null, src.file);
            return true;
        },
        // Every node out of the VFS, and back (siteDoor).
        away() {
            const out = [...held].map(([n, rel]) => [rel, n.file]);
            for (const [rel] of out) FS.unlink(vfs + "/" + rel);
            held.clear();
            return out;
        },
        back(files) { for (const [rel, file] of files) big.put(rel, file); },
    };
    return big;
}

function mkdirs(p) {
    let cur = "";
    for (const part of p.split("/")) {
        if (!part) continue;
        cur += "/" + part;
        try { mp.FS.mkdir(cur); } catch (e) { /* exists */ }
    }
}

// Where the console keeps things in the VFS (web_vfs), from the VM by
// bindStore: the carts folder, from which the registry places every other
// root, the seed's staging, Music's listing, a drop's and an export's file.
let VFS = null;
function dirOf(p) { return p.slice(0, p.lastIndexOf("/")); }
// The files compiled carts wrote (moy-spec SPEC.md 16.12), the apps root, and
// their store of record in OPFS: site mode only, where a page keeps its own
// carts.
let writtenStore = null;
// Get Carts' record, beside the carts folder as on every console
// (cart_index.RECORD_NAME, from the VM by bindStore).
let installRecord = null;
// The storage every store opens through: the origin's OPFS, or IndexedDB in
// its shape where the context has no OPFS (plain http, moy_store.pageNav), or
// the page's channel's within it (moy_store.channelNav), set by init before
// anything is seeded.
let opfsNav = navigator;
// The files root's big files (bigFiles), in a page that keeps its own.
let bigs = null;
// The roots initStore seeded, which web_boot builds its watchers over.
let seededRoots = null;
// What the board's first pulls did not send whole, by root id (writePull).
const theirs = {};
// What the board's Trash holds, as web_boot.store_mode takes it (askTrash).
let boardTrash = "";

function writeStore(root, files) {
    // mkdirs(root) even for an empty set: a root with no files YET (a board's
    // files layer with no drawings; a site-mode files store on first visit)
    // must still create its directory, because web_boot builds a watcher only
    // for a root whose store is present -- the empty dir IS the capability
    // signal, and skipping it would leave the kid's first drawing with nothing
    // watching for it.
    mkdirs(root);
    for (const rel in files) {
        const data = store.fileData(files[rel]);   // text, or a cover's bytes
        if (data === null) continue;
        if (data instanceof Blob) { bigs.put(rel, data); continue; }
        const full = root + "/" + rel;
        mkdirs(full.slice(0, full.lastIndexOf("/")));
        mp.FS.writeFile(full, data);
    }
}

// A pull of root `r` a board answered, `doc`, into the VFS, or of what lies
// under `pre` alone. A null is a file the board holds and did not send whole
// (moy_webhost.c, THE PULLS): an older copy here goes, and the VM is told its
// name, so no batch writes over it (StoreWatcher's `theirs`).
// The board's list of the carts it deleted last (native/moy_store/moy_gone.h),
// taken out of the carts' pull: the VM's `store_deleted` reads it before the
// pull is written, so a game deleted there leaves this page's copy before
// another of its name comes in.
let boardDeleted = "", storeDeleted = null;
function takeDeleted(doc) {
    const d = doc["%deleted"];
    delete doc["%deleted"];
    return d ? JSON.stringify(d) : "";
}

function writePull(r, doc, pre = "") {
    const files = {}, held = [];
    for (const rel in doc) {
        if (!rel.startsWith(pre)) continue;
        if (doc[rel] !== null) { files[rel] = doc[rel]; continue; }
        held.push(rel);
        try { mp.FS.unlink(r.vfs + "/" + rel); } catch (e) { /* no copy here */ }
    }
    writeStore(r.vfs, files);
    if (syncTheirs) syncTheirs(r.id, JSON.stringify(held), pre);
    else theirs[r.id] = held;                // the watchers' at their start (store_mode)
}

// `d` is the DETAIL -- how many files moved and how long it took. It rides the
// message rather than a console.log because that is the only form a test (or a
// curious owner) can read back: log lines are trimmed by whatever is capturing
// them, and this is the evidence that the store is actually being written.
function persist(m, s, d) {
    mode = m;
    self.postMessage({ t: "persist", mode: m, s: s, d: d || "", n: persistBatches });
    console.log("[moy] persist: " + m + " -- " + s + (d ? " (" + d + ")" : ""));
}

// The SITE-mode sentence, in one place: the boot says it, every later batch
// repeats it, and the page's answer to {t:"keep"} re-says it. It promises
// exactly what the browser granted -- an evictable store is still a store, and
// which one this is has to be readable BEFORE a cart goes missing, not after.
function siteSaid() {
    const base = sitePartial ? "carts saved here (some kinds could not)"
                             : "carts, drawings & settings saved in this browser";
    if (keep && keep.state === "granted") return base;
    return base + " -- the browser may clear them if space runs short";
}

// ...and one site-mode REPORT, so the two halves of the detail line cannot come
// apart. `siteDetail` is the evidence of the last thing that happened to the
// store ("loaded in 79ms", "carts 3 ops in 5.6ms"); the storage note is appended
// at SEND time, because the page's answer lands whenever it lands. Re-emitting
// with the note ALONE would drop that evidence the moment a late answer arrives,
// and the evidence is what the E2E reads back.
let siteDetail = "";
function sitePersist(detail) {
    if (detail !== undefined) siteDetail = detail;
    const note = store.storageNote(keep);
    persist("site", siteSaid(), siteDetail + (siteDetail && note ? ", " : "") + note);
}

// The page asked on our behalf (see initStore) and this is what it got. Re-word
// the chip, but only while site mode is still the truth: a store that has since
// given up is saying something more important.
function keptAnswer(state) {
    if (!keep || (state !== "granted" && state !== "denied")) return;
    keep.state = state;
    if (mode === "site") sitePersist();
}

// Seed ONE root into the VFS, and in site mode into that root's OWN OPFS store.
// `data` is the served bundle for this root ({} / null when the host does not
// serve it). Returns "board" | "site" | "none" for the caller's tally, and sets
// opfsStores[root.id]. The carts and files roots go through the identical body,
// which is the whole point of the registry: files persistence is not a second
// path, it is this path run once more.
async function seedRoot(root, data, site) {
    data = data || {};
    if (!site) {                             // board mode: the console owns it
        if (root.id === "carts") boardDeleted = takeDeleted(data);
        writePull(root, data);
        return "board";
    }
    const s = await store.openStore(opfsNav, root.id);
    opfsStores[root.id] = s;
    if (!s) {                                // no OPFS for this root: in memory
        writeStore(root.vfs, data);
        return "none";
    }
    try {
        if (root.id === "carts") {
            // An install a reload interrupted finishes or goes BEFORE the
            // store is read, and the record comes with the carts it describes.
            const n = await store.recoverInstalls(s);
            if (n) console.log("[moy] carts: " + n + " interrupted install(s) finished");
            const rec = await store.readRecord(s);
            if (rec !== null) {
                const at = store.rootById("system").vfs;
                mkdirs(at);
                mp.FS.writeFile(at + "/" + installRecord, rec);
            }
        }
        return await seedLocal(root, s, data);
    } catch (e) {
        writeStore(root.vfs, data);
        opfsStores[root.id] = null;
        console.log("[moy] persist: OPFS failed for " + root.id + " -- " + e);
        return "none";
    }
}

// A root's store of record, and what of the served bundle it takes. The VM
// decides (moy_sync.seed_store: the carts by moy_seed.seed_folders --
// everything on a first visit, else the system carts a board would seed and
// a torn seed of any -- every other root the bundle whole on a first visit);
// this only moves bytes: OPFS into the VFS, the bundle into a staging folder
// the VM reads, and back into OPFS what the VM wrote and removed, in its
// order -- each cart's manifest last, so a reload part-way is seeded again.
// "seed" (a first visit) vs "load" is the evidence the E2E reads back.
async function seedLocal(root, s, data) {
    const at = [];                       // when the Trash's files were written: its order
    if (root.songs) {
        bigs = bigFiles(mp.FS, root.vfs);
        mp._module.moyClone = bigs.clone;
    }
    writeStore(root.vfs, await store.readAll(s, (rel, ms) => {
        if (rel.startsWith(".")) at.push([root.vfs + "/" + rel, ms]);
    }));
    for (const [path, ms] of at) mp.FS.utime(path, ms, ms);
    writeStore(VFS.seed, data);
    mp.runPython("import moy_sync, moy_seed, json\n_moy_seeded = json.dumps(moy_sync.seed_store("
                 + [root.id, VFS.seed, VFS.carts].map((v) => JSON.stringify(v)).join(", ")
                 + "))\nmoy_seed._rmtree(" + JSON.stringify(VFS.seed) + ")\n");
    const got = JSON.parse(mp.globals.get("_moy_seeded"));
    mp.runPython("del _moy_seeded");
    for (const rel of got.removed) await store.removeFile(s, rel);
    const wrote = {};
    for (const rel of got.wrote) wrote[rel] = mp.FS.readFile(root.vfs + "/" + rel);
    await store.seed(s, wrote);
    return got.first ? "seed" : "load";
}

// The store module's rules, from the VM before any store is opened
// (moy_store.mjs's `bind`).
function bindStore() {
    const v = mp.pyimport("web_vfs");
    VFS = { carts: v.CARTS, seed: v.SEED, listing: v.LISTING, drop: v.DROP, export: v.EXPORT };
    mp.runPython("import moy_sync\n_moy_roots = moy_sync.roots_json("
                 + JSON.stringify(VFS.carts) + ")\n");
    const roots = JSON.parse(mp.globals.get("_moy_roots"));
    mp.runPython("del _moy_roots");
    const native = mp.pyimport("moy_store"), sync = mp.pyimport("moy_sync");
    const ci = mp.pyimport("cart_index");
    installRecord = ci.RECORD_NAME;
    store.bind({
        roots,
        skip: (name, history) => native.skip(name, history),
        path: (id, rel, dc) => sync.local_segs(id, rel, dc),
        folder: (id, rel) => sync.local_folder(id, rel),
        song: (rel) => sync.local_song(rel),
        big: (id, rel, size) => sync.local_big(id, rel, size),
        plain: (name) => ci.plain_name(name),
        file: (path) => ci.plain_path(path),
        record: installRecord,
        stage: ci.STAGE_DIR,
    });
}

// Decide the world and seed EVERY registered root. Runs BEFORE the console
// boots, because web_boot constructs a StoreWatcher over each root and rebases
// on what it finds: seed first and the baseline is correct with nothing pending,
// seed after and the whole store ships as "changed".
async function initStore(fetched) {
    const t0 = performance.now();
    const site = (await store.probeMode((u, o) => fetch(u, o))) !== "board";
    // Ask the browser to KEEP this origin BEFORE a byte is written -- OPFS is
    // best-effort and an origin under pressure is evicted whole. Here in the
    // Worker this can only READ the answer (persist() is window-only), so an
    // origin that is not already durable gets a {t:"keep"} sent to the page,
    // which can ask; its {t:"kept"} re-words the chip when it lands. That half
    // is deliberately NOT awaited: Firefox raises a permission PROMPT on
    // persist(), and a console that boots behind a dialog looks hung.
    keep = site ? await store.requestPersistence(navigator) : null;
    if (keep && keep.state !== "granted") self.postMessage({ t: "keep" });
    let anySite = false, anyNone = false, loaded = false;
    seededRoots = [];
    const sync = mp.pyimport("moy_sync");
    for (const root of store.roots()) {
        const data = fetched[root.id];
        // Which roots a page seeds is the VM's (moy_sync.seeds); a root it
        // skips gets no watcher and no empty directory.
        if (!sync.seeds(root.id, site, data != null)) continue;
        seededRoots.push(root.id);
        const w = await seedRoot(root, data, site);
        if (w === "seed" || w === "load") anySite = true;
        if (w === "load") loaded = true;
        if (w === "none") anyNone = true;
    }
    if (site) await seedWritten();
    if (site) await siteDoor();
    if (!site && fetched.files) {
        boardTrash = "null";             // unanswered: each Delete is asked about
        for (let tries = 1; tries <= GONE_TRIES; tries++) {
            const names = await askTrash();
            if (names !== undefined) {
                boardTrash = names === false ? "" : JSON.stringify(names);
                break;
            }
            await new Promise((ok) => setTimeout(ok, GONE_MS * tries));
        }
    }
    if (!site) {
        persist("board", "carts are kept on the console");
    } else if (!anySite) {
        // No storage at all, OPFS's nor IndexedDB's (moy_store.pageNav):
        // blocked site data, file://, a private window that refuses both.
        // The work is lost with the tab, and the page says so, once.
        persist("none", "This tab keeps nothing");
    } else {
        // "loaded" once any root read the kid's work back from OPFS (a revisit);
        // "seeded" on a first visit. The word is the persistence evidence the
        // E2E reads back, and the storage note behind it is the OTHER evidence:
        // whether the browser agreed to keep any of it, and how close the store
        // is to the quota it would be evicted at.
        sitePartial = anyNone;
        sitePersist((loaded ? "loaded" : "seeded") + " in "
                    + (performance.now() - t0).toFixed(0) + "ms");
    }
}

// moy_sync's rules for a big file of the files root: whether one stays in the
// storage, and where the store keeps it.
function isBig(rel, size) { return mp.pyimport("moy_sync").local_big("files", rel, size); }
function mayPlace(rel) { return mp.pyimport("moy_sync").local_segs("files", rel) > 0; }

// The store's door (moy_sync.site_door: moy_seed's format steps, the backup
// export first, then the folders of retired seeds removed), run once every root is in the VFS and before the console
// boots; each file it wrote goes into its root's store of record, in the
// order written, so a reload part-way steps again from where the store is, and
// each folder it removed goes from the carts' store of record.
// The big files are out of the VFS meanwhile: they never left the storage, so
// no step touches them and the export need not hold them.
async function siteDoor() {
    const away = bigs ? bigs.away() : [];
    try {
        mp.runPython("import moy_sync, json\n_moy_door = json.dumps(moy_sync.site_door("
                     + JSON.stringify(VFS.carts) + "))\n");
    } finally { if (bigs) bigs.back(away); }
    const { wrote, gone } = JSON.parse(mp.globals.get("_moy_door"));
    mp.runPython("del _moy_door");
    for (const [id, rel] of wrote) {
        const root = store.rootById(id);
        let data;
        try { data = mp.FS.readFile(root.vfs + "/" + rel); } catch (e) { continue; }
        try {
            if (id === "apps") {
                const cut = rel.indexOf("/");
                if (writtenStore) await store.commitWritten(writtenStore, rel.slice(0, cut),
                                                           rel.slice(cut + 1), data);
            } else if (opfsStores[id]) {
                await store.seed(opfsStores[id], { [rel]: data });
            }
        } catch (e) {
            console.log("[moy] store door: " + id + "/" + rel + " not kept -- " + e);
            return;
        }
    }
    if (gone.length && opfsStores.carts)
        await store.applyOps(opfsStores.carts, gone.map((p) => ({ p, dc: 1 })));
    if (wrote.length || gone.length) {
        console.log("[moy] store door: " + wrote.length + " file(s), " + gone.length
                    + " folder(s) removed");
    }
}

// The written files OPFS keeps, into the VFS before the console boots, with
// every write a reload interrupted finished or discarded first.
async function seedWritten() {
    writtenStore = await store.openStore(opfsNav, "apps");
    if (!writtenStore) return;
    try {
        const files = await store.readWritten(writtenStore);
        for (const rel in files) {
            const full = writtenStore.root.vfs + "/" + rel;
            mkdirs(full.slice(0, full.lastIndexOf("/")));
            mp.FS.writeFile(full, files[rel]);
        }
    } catch (e) {
        writtenStore = null;
        console.log("[moy] written: OPFS failed -- " + e);
    }
}

// A file a compiled cart wrote, from the VFS into OPFS, read as it is now:
// writes reach the store in the order the cart made them.
function writtenKeep(j) {
    if (!writtenStore) return;
    let data;
    try { data = mp.FS.readFile(writtenStore.root.vfs + "/" + j.cart + "/" + j.key); }
    catch (e) { return; }
    opfsSerial(() => store.commitWritten(writtenStore, j.cart, j.key, data))
        .then(() => cartsRoom())
        .catch((e) => console.log("[moy] written: not kept -- " + e));
}

function writtenDrop(j) {
    if (!writtenStore) return;
    opfsSerial(() => store.dropWritten(writtenStore, j.cart, j.key))
        .catch((e) => console.log("[moy] written: not dropped -- " + e));
}

function vfsIsDir(p) {
    const m = mp.FS.stat(p).mode;
    return typeof mp.FS.isDir === "function" ? mp.FS.isDir(m) : (m & 0o170000) === 0o040000;
}

function vfsExists(p) {
    try { mp.FS.stat(p); return true; } catch (e) { return false; }
}

// The shelf's cart folders (moy_sync_watch.folders_json), from the moment the
// store's rules are bound.
function cartNames() {
    return VFS ? JSON.parse(mp.pyimport("moy_sync_watch").folders_json(VFS.carts)) : [];
}

// A dropped `.moy` zip onto the shelf, unpacked, named and adopted by the
// VM (web_boot.import_archive_json over moy_carts.import_archive: a theme
// under its own name, a cart under the store's import rule), then a re-scan
// WITHOUT rebasing the watcher: the imported files stay pending, so the very
// next sweep writes them to the local store like any other commit.
async function importZip(name, buf) {
    if (!importArchiveJson) throw new Error("this console cannot import zips");
    const tmp = VFS.drop;
    mkdirs(dirOf(tmp));
    mp.FS.writeFile(tmp, new Uint8Array(buf));
    const r = JSON.parse(importArchiveJson(tmp, name, VFS.carts));
    if (r.error) throw new Error(r.error);
    if (rescan) rescan();
    return { dir: r.dir };
}

// The cart as it sits in the VFS RIGHT NOW (the live shelf, not the local
// store, which lags it by up to one sweep), packed by the VM with the wire's
// skip rule: an exported zip carries exactly what a board would be sent.
function exportZip(cart) {
    if (!exportCart) throw new Error("this console cannot export carts");
    const tmp = VFS.export;
    mkdirs(dirOf(tmp));
    try {
        if (!vfsIsDir(VFS.carts + "/" + cart) || !exportCart(VFS.carts + "/" + cart, tmp))
            throw new Error("no such cart");
        return mp.FS.readFile(tmp);
    } finally {
        try { mp.FS.unlink(tmp); } catch (e) { /* none written */ }
    }
}

// -- the PICO-8 drop (#194) --------------------------------------------------
//
// A `.p8` / `.p8.png` is CONVERTED on the way in and is an ordinary editable
// `.moy` from then on -- there is deliberately no "run a p8 directly" tier
// (issue #194, 2026-08-28): a cart you can play but not open would be the one
// thing on this console that lies about what the console is.
//
// NOTHING IS CONVERTED IN JAVASCRIPT HERE, and that is the load-bearing part.
// The page could reach a `.p8.png`'s ROM without inflating anything --
// createImageBitmap + getImageData hands over the pixels and the low bits are
// two lines of JS -- and it would be a SECOND reader of a format the vendored
// converter already reads. That is the shape that cost this repo ten days of
// carts imported two octaves flat. So the bytes go into the VFS and the
// converter reads them there, in Python, exactly as it does on a desktop.

// A dropped song into this browser's music folder, where Music finds it; a
// board-served page's songs are the board's own.
async function importSong(name, file) {
    if (mode === "board") throw new Error("songs play from the console's own music folder");
    const s = opfsStores.files;
    if (!s) throw new Error("this browser keeps no songs");
    const base = String(name).slice(String(name).lastIndexOf("/") + 1);
    const land = await pour(s, s.root.songs + "/" + base, base, file);
    await opfsSerial(land);
    await mediaList(siteSongs);
    return "added " + base + " to your music";
}

// A user file into its shared folder, as the VM names it (web_boot.drop_file_json):
// kept in the files store, and in the VFS, so the console has it now: a big
// one's name there, a small one's bytes. A page a board serves keeps no files
// of its own.
async function importFile(name, file) {
    if (mode === "board") throw new Error("a file goes onto the console from the console");
    if (!dropFile) throw new Error("this console cannot import files yet");
    const s = opfsStores.files;
    if (!s) throw new Error("this browser keeps no files");
    const t = JSON.parse(dropFile(String(name || "")));
    if (t.error) throw new Error(t.error);
    const rel = t.folder + "/" + t.name;
    const land = await pour(s, rel, t.name, file);
    await opfsSerial(() => still(async () => {
        await clearPlace(s, rel);
        const f = await land();
        writeStore(s.root.vfs, { [rel]: isBig(rel, f.size) ? f : new Uint8Array(await f.arrayBuffer()) });
    }));
    return "added " + t.name + " to " + t.folder;
}

// A dropped file's bytes into the store, the console running on and saying how
// far it is; the step that puts it in its place. One the browser has no room
// for leaves nothing behind: refused by the browser's own estimate before a
// byte is copied, or by its storage on the way.
async function pour(s, rel, name, file) {
    const mb = (n) => (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + " MB";
    const full = (left) => new Error("no room in this browser for " + name + " (" + mb(file.size)
                                     + (left === undefined ? ")" : ", " + mb(left) + " left)"));
    let est = null;
    try { est = await navigator.storage.estimate(); } catch (e) { /* none on plain http */ }
    if (est && est.quota && est.quota - est.usage < file.size)
        throw full(Math.max(0, est.quota - est.usage));
    let at = 0;
    const said = (done) => {
        const now = performance.now();
        if (now - at < P8_BEAT_MS / 2) return;
        at = now;
        p8Say("Adding " + name, Math.floor(100 * done / file.size) + "% of " + mb(file.size), P8_SAY_MS);
    };
    let land;
    try { land = await store.keepFile(s, rel, file, said); }
    catch (e) { throw e && e.name === "QuotaExceededError" ? full() : e; }
    if (!land) throw new Error("a file cannot be named " + name);
    return land;
}

// Which importer a dropped file goes to: the VM's call, from its name and
// its first bytes (web_boot.drop_kind).
async function dropped(name, file) {
    if (!dropKind) throw new Error("this console cannot import yet");
    const head = new Uint8Array(await file.slice(0, 8).arrayBuffer());
    return dropKind(String(name || ""), JSON.stringify(Array.from(head)));
}

// THE CONVERTER. A conversion holds its thread for seconds (an iPhone's,
// with no JIT, for minutes), so it runs in a VM of its own: a second worker
// running this file, started for the one cart and ended once it answers.
// The console's loop goes on drawing meanwhile, and the console says which
// stage the converter is on (web_p8's words) and for how long, in a busy
// notice said again each second (page_link.py's `say`), taken down at the end. The
// converted files come back by path and land where the console's own VM
// names (web_boot.p8_target_json), asked once they are here, so two drops
// never take one folder. A worker that can start no worker of its own (an
// old Safari's) converts on its own thread, the console still meanwhile.
const P8_BEAT_MS = 1000, P8_SAY_MS = 2500;
let p8Last = null;

function p8Say(title, sub, ms) {
    inbox.push(JSON.stringify({ events: [{ type: "page", say: [title, sub, "busy", ms] }] }));
}

// The converter's end: its first message, the cart.
async function convertHere(m) {
    ASSETS_IN = m.assets || null;
    if (m.base) BASE = m.base;
    await loadModules(ASSETS_IN);
    const t0 = performance.now();
    mp = await loadMicroPython({ heapsize: 16 * 1024 * 1024, url: wasmUrl,
        stdout: (l) => console.log("[moy p8]", l) });
    const boot = performance.now() - t0;
    const drop = mp.pyimport("web_vfs").DROP;
    mkdirs(dirOf(drop));
    mp.FS.writeFile(drop, new Uint8Array(m.buf));
    const r = JSON.parse(mp.pyimport("web_p8").convert_json(drop, String(m.name || ""),
        (s) => self.postMessage({ t: "stage", s: String(s) })));
    const files = {}, moved = [];
    const take = (dir, rel) => {
        for (const n of mp.FS.readdir(dir)) {
            if (n === "." || n === "..") continue;
            if (vfsIsDir(dir + "/" + n)) { take(dir + "/" + n, rel + n + "/"); continue; }
            const b = mp.FS.readFile(dir + "/" + n);
            files[rel + n] = b;
            moved.push(b.buffer);
        }
    };
    if (r.ok) take(r.out, "");
    self.postMessage({ t: "converted", r: r, files: files, boot: Math.round(boot),
                       ms: Math.round(performance.now() - t0),
                       mem: mp._module.HEAPU8.byteLength }, moved);
    self.close();
}

// The console's end: the cart to a converter, its stages to `heard`, and
// its answer.
function convertAside(name, buf, heard) {
    return new Promise((ok, fail) => {
        const w = new Worker(self.location.href, { type: "module" });
        const end = (e) => { w.terminate(); fail(e); };
        w.onmessage = (e) => {
            const c = e.data;
            if (c.t === "stage") heard(c.s);
            else if (c.t === "converted") { w.terminate(); ok(c); }
            else if (c.t === "error") end(new Error(c.msg || "the converter stopped"));
        };
        w.onerror = (e) => { e.preventDefault(); end(new Error(e.message || "the converter did not start")); };
        w.postMessage({ t: "convert", name: name, buf: buf, assets: ASSETS_IN, base: BASE }, [buf]);
    });
}

// One conversion at a time: each lands before the next asks for its folder.
let p8Line = Promise.resolve();

function importP8(name, buf) {
    if (!importP8Json) throw new Error("this console cannot import PICO-8 carts");
    const go = typeof Worker === "function" ? () => importP8Aside(name, buf)
                                             : () => importP8Here(name, buf);
    const run = p8Line.then(go, go);
    p8Line = run.catch(() => {});
    return run;
}

async function importP8Aside(name, buf) {
    const title = "Importing " + name, t0 = performance.now();
    let stage = "";
    const beat = () => {
        const secs = Math.floor((performance.now() - t0) / 1000);
        p8Say(title, stage + (secs ? " (" + secs + "s)" : ""), P8_SAY_MS);
    };
    beat();
    const every = setInterval(beat, P8_BEAT_MS);
    let c;
    try {
        c = await convertAside(name, buf, (s) => { stage = s; beat(); });
    } finally {
        clearInterval(every);
        p8Say(title, "", 0);
    }
    p8Last = { boot: c.boot, ms: c.ms, mem: c.mem, all: Math.round(performance.now() - t0) };
    if (!c.r.ok) return { ok: false, report: c.r.report || ["that cart could not be imported"] };
    const t = JSON.parse(p8Target(name, VFS.carts));
    writeStore(t.out, c.files);
    // Same rule as importZip: do NOT rebase the sync watcher. An import is a
    // CHANGE, so the new files must stay pending and reach the local store on
    // the next sweep like any other commit.
    if (rescan) rescan();
    return { ok: true, dir: t.dir, title: c.r.title, report: c.r.report };
}

async function importP8Here(name, buf) {
    // The frames that paint the page's "Importing" notice go first.
    await new Promise((ok) => setTimeout(ok, 150));
    // One fixed path rather than the dropped name: the name is attacker-shaped
    // text (it came off a file a browser handed us) and the converter only ever
    // needs SOME path to read. The real name still travels as `name`, which is
    // what upstream titles the cart from when its Lua has no title comment.
    const tmp = VFS.drop;
    mkdirs(dirOf(tmp));
    mp.FS.writeFile(tmp, new Uint8Array(buf));
    const r = JSON.parse(importP8Json(tmp, name, VFS.carts));
    if (!r.ok) return { ok: false, report: r.report || ["that cart could not be imported"] };
    if (rescan) rescan();
    return { ok: true, dir: r.dir, title: r.title, report: r.report };
}

// THE SIGN-IN (native/moy_net/moy_seal.h; the threat model is
// docs/os_2026-11/system.md section 3). A board's store, shell, pins and
// updater answer only a sealed session: AES-GCM under keys a sign-in made.
// Plain HTTP has no secure context, so there is no WebCrypto here; every MAC,
// key and seal is the wasm's own C (moy_seal_web.c, the same mbedTLS the board
// runs), and this file only moves bytes. The sign-in, once per page:
//
//   a hello, then the first of: this browser's DEVICE KEY for
//   the board's id (the page keeps them, page_tail.js), the QR's single-use
//   token from the url's # (which pairs this browser: the board mints its key
//   and the page stores it), or nothing -- the page asks to pair: by the
//   console's password (SPAKE2+, `{t:"password"}`), or by scanning the code.
//
// Each exchange is one POST /auth, or, on a board with the live socket
// (its probe names "req"), one request to it on that socket in the clear,
// where the board signs its page in and nowhere else (liveAuth).
//
// THE CLAIM: a board takes its password from the browser holding the claim
// its Improv answer carried over the cable (moy_webauth.c, THE CLAIM): its
// first, or a new one replacing it when the cable asked for a fresh claim
// (My consoles' Manage by cable). `{t:"claim"}` comes from My consoles over
// the link or from the pairing prompt of a page opened at the URL Improv
// answered. The record is made here (moy_sw_claim), the password never
// leaves the browser, and the same password pairs this browser at once. A
// claim that fails says why in the pairing prompt, or over the link alone
// while the console runs signed in.
//
// A credential whose hello's nonce the board no longer holds is answered 409
// {"error":"nonce"} (other hellos took its place, or it ran out): the page
// asks again, a few times, and nothing it holds is spent. A key the board
// does not know (403 {"error":"kid"}) is forgotten; a wrong one is kept, and
// the page asks to pair. A QR's token is spent once the board has judged it.
//
// A sealed call that meets 401 signs in again once and retries. A host that
// answers the hello {"open": true} (the dev server, a test) is spoken to in
// the clear, and so is a static host (no /auth, no board marker), but only by
// a page that holds no key and has never signed in: a board always seals, so
// to any other page an open answer, a missing /auth (404, 405, 501) or a 2xx
// in the clear to a sealed call is an error.
//
// THE BACKOFF, said one way. A source that gave too many wrong credentials
// waits (native/moy_net/moy_webhost.c, the backoff), and while it waits the
// sign-in answers 429 {"error":"wait","ms":N} with its credential unread.
// Each call that meets one says signInWaitSays' sentence, wherever it says it:
// the pairing prompt, the link panel, Settings' update screen, the play-on-
// device link. "--", not a dash: the console's font draws Latin-1 and a few
// symbols, and the update screen is drawn in it. The Terminal says its own
// (native/moy_sh/moy_sh_link.c), from termWhy's ms.
function signInWaitSays(ms) {
    return "Too many wrong tries -- try again in "
        + Math.max(1, Math.ceil(ms / 1000)) + " s";
}

let auth = { keys: {}, token: null, board: null, name: "a browser" };
let authOpen = false;           // the host has no sign-in: plain requests
let openBoard = false;          // ...and said so itself, as a board's twin does
// A boot whose sign-in met no answer asks again this many times, the n-th
// wait n times GONE_MS, before it says the console does not answer.
const GONE_TRIES = 5, GONE_MS = 1000;
let signedIn = false;
let sealedOnce = false;         // this page has signed in: never plain again
const NONCE_TRIES = 3;          // hellos a credential is sent after
let signingIn = null;           // the sign-in in flight, which every caller shares
let authNeed = null;            // why the last sign-in failed: {pw, wait, why}
// TAKEN: another browser's page took this board's live socket (its close
// 4001 "taken", moy_webauth.c's moy_wa_take). The page is disconnected: no
// sign-in, so nothing reaches the board, until its user takes the board back
// ({t:"takeback"}), never by itself, so two pages never take it from each
// other in turn.
let taken = false;
// The session this page signed in to, and the one its live socket was last up
// under, which a sign-in nobody asked for names: the board gives the socket
// back to it only where no other page took it since (moy_wa_take).
let mySid = "", liveSid = "";
const TAKEN_SAYS = "Another browser signed in to this console, so this one was disconnected.";
let authCable = false;          // the last hello's "cable": the board pairs over the cable
let pairWait = null;            // resolves the boot a board that has not paired this
                                // browser waits in: a pairing goes on with it, no reload
let SW = null;                  // moy_seal_web.c's entry points
const utf8 = new TextEncoder(), utf8d = new TextDecoder();

function sw() {
    if (SW) return SW;
    const M = mp._module;
    const f = (n) => M["_moy_sw_" + n];
    SW = { M, buf: f("buf"), hello: f("hello"), board: f("board"), key: f("key"),
           token: f("token"), pake: f("pake"), claim: f("claim"), confirm: f("confirm"), done: f("done"),
           kid: f("kid"), devkey: f("device_key"), seal: f("seal"), target: f("target"),
           seq: f("seq"), open: f("open"), ws: f("ws"), up: f("ws_up"), down: f("ws_down"),
           reset: f("reset") };
    return SW;
}
// The exchange buffer: bytes in, bytes out. HEAPU8 read fresh: growth replaces it.
function swPut(u8) {
    const C = sw();
    const p = C.buf(u8.length);
    C.M.HEAPU8.set(u8, p);
    return u8.length;
}
function swGet(n) {
    const C = sw();
    const p = C.buf(0);
    return C.M.HEAPU8.slice(p, p + n);
}
// A C call with string arguments, each copied in and freed after.
function swCall(fn, ...strs) {
    const M = sw().M;
    const ps = strs.map((s) => {
        const n = M.lengthBytesUTF8(s) + 1;
        const p = M._malloc(n);
        M.stringToUTF8(s, p, n);
        return p;
    });
    try { return fn(...ps); }
    finally { for (const p of ps) { M.HEAPU8.fill(0, p, p + 1); M._free(p); } }
}
function b64urlHex(s) {
    try {
        const b = atob(s.replace(/-/g, "+").replace(/_/g, "/"));
        let h = "";
        for (let i = 0; i < b.length; i++) h += b.charCodeAt(i).toString(16).padStart(2, "0");
        return h;
    } catch (e) { return ""; }
}

// One exchange: {status, text, doc, live}, `live` the socket it went on.
async function authPost(text) {
    let r, live = null;
    if (reqPiece) ({ r, live } = await liveAuth(text));
    else r = await fetch("auth", { method: "POST", body: text,
        headers: { "Content-Type": "application/json" } });
    const t = await r.text();
    let doc = null;
    try { doc = JSON.parse(t); } catch (e) { }
    return { status: r.status, text: t, doc: doc || {}, live };
}

// A hello: the board's id, or the answer that stopped it (a wait, an error),
// or {open} from a host with no sign-in to a page that may believe it: one
// that holds no key and never signed in, told so by a host that answers
// {"open": true} (the dev server, a test) or by one with no /auth that is no
// board either (a static host: no GET /sync marker, moy_store.probeMode).
async function hello() {
    const r = await authPost('{"op":"hello"}');
    const open = r.status === 200 && r.doc.open === true;
    const none = r.status === 404 || r.status === 405 || r.status === 501;
    if (open || none) {
        if (!sealedOnce && Object.keys(auth.keys).length === 0
            && (open || (await store.probeMode((u, o) => fetch(u, o))) !== "board")) {
            return { open: true, board: open };
        }
        return { r: open ? { status: 0, doc: {} } : r };
    }
    if (r.status !== 200) return { r };
    if (sw().hello(swPut(utf8.encode(r.text))) !== 0) return { r: { status: 0, doc: {} } };
    authCable = r.doc.cable === true;
    return { id: sw().M.UTF8ToString(sw().board()), pw: !!r.doc.pw };
}

// The answer to a key login or a pairing: signed in, its key handed to the
// page when it is new.
function finish(r, fresh) {
    if (r.status !== 200) return false;
    if (sw().done(swPut(utf8.encode(r.text))) !== 0) {
        if (r.live) liveDrop(r.live, "proof");     // it waits for a seal that will not come
        return false;
    }
    mySid = (r.doc && r.doc.sid) || "";
    if (r.live) liveSealNow(r.live);
    signedIn = true;
    sealedOnce = true;
    if (fresh) {
        const C = sw();
        const id = C.M.UTF8ToString(C.board());
        const kid = C.M.UTF8ToString(C.kid()), key = C.M.UTF8ToString(C.devkey());
        auth.keys[id] = { kid, key };
        // A boot waiting at the pairing goes on from its pulls; a console
        // already running (a new password over the link) starts again.
        const resume = fresh === "reload" ? pairWait : null;
        self.postMessage({ t: "key", id, kid, key, reload: fresh === "reload" && !resume });
        if (resume) { pairWait = null; resume(); }
    }
    return true;
}

// A credential built by `build` (from the last hello's nonce) and its
// answer, asked again after a fresh hello while the board says the nonce is
// gone: {h, r}, `h` the hello it went with.
async function withNonce(h, build) {
    for (let i = 0; ; i++) {
        const r = await authPost(utf8d.decode(swGet(build())));
        if (r.status !== 409 || i + 1 >= NONCE_TRIES) return { h, r };
        h = await hello();
        if (!h.id) return { h, r: h.r || { status: 0, doc: {} } };
    }
}

async function signInOnce() {
    let h = await hello();
    if (h.open) {
        authOpen = true;
        openBoard = h.board;
        if (liveWs && liveWs.readyState === 1) liveUp(liveWs);
        return true;
    }
    if (!h.id) return need(h.r, false);
    const k = auth.keys[h.id];
    if (k) {
        let r;
        ({ h, r } = await withNonce(h, () => swCall(sw().key, k.kid, k.key)));
        if (finish(r, false)) return true;
        if (r.status !== 403) return need(r, h.pw);
        if (r.doc.error === "kid") {
            delete auth.keys[h.id];          // this board does not know it: pair again
            self.postMessage({ t: "unkey", id: h.id });
        }
        h = await hello();
        if (!h.id) return need(h.r, false);
    }
    const tok = auth.token ? b64urlHex(auth.token) : "";
    const mine = auth.board ? b64urlHex(auth.board) : "";
    if (tok && (!mine || h.id.startsWith(mine))) {
        let r;
        ({ h, r } = await withNonce(h, () => swCall(sw().token, tok, auth.name)));
        if (r.status === 200 || r.status === 403) auth.token = null;   // judged: spent
        if (finish(r, true)) return true;
        if (r.status === 403) {
            return need(null, h.pw, "that code was used or has run out -- scan it again");
        }
        return need(r, h.pw);
    }
    auth.token = null;
    return need(null, h.pw, tok ? "that code is another console's" : "");
}
// `gone`: no answer from the board at all (a fetch that failed, a 5xx from
// whatever stands between), which the Terminal says apart from a refusal.
function need(r, pw, why, gone) {
    let wait = "", ms = -1;
    if (r && r.status === 429) { ms = r.doc.ms | 0; wait = signInWaitSays(ms); }
    else if (r && !why) {
        why = "the console did not answer the sign-in (" + r.status + ")";
        gone = gone || r.status >= 500;
    }
    authNeed = { pw: !!pw, wait, ms, why: why || "", gone: !!gone };
    return false;
}
function signIn() {
    if (taken) return Promise.resolve(false);
    if (authOpen || signedIn) return Promise.resolve(true);
    if (!signingIn) {
        signingIn = signInOnce().catch(() => need(null, false, "the console did not answer", true))
            .finally(() => { signingIn = null; });
    }
    return signingIn;
}

// Pairing by the console's password (the page's prompt): SPAKE2+, then the
// key, and the boot that waited for it goes on signed in. Only the
// password's own refusals say the password is wrong: the board's
// confirmation failing to check (which a wrong password, or another console,
// makes) or its 403 "password". A board busy with another browser's pairing
// (503) is asked again, BUSY_TRIES times BUSY_MS apart.
const BUSY_TRIES = 6, BUSY_MS = 1000;
async function pairPassword(pw, name) {
    const wrong = "that password did not work -- try again";
    let why = "", gone = false;
    try {
        for (let i = 0, busy = 0; i < NONCE_TRIES; i++) {
            const h = await hello();
            if (!h.id) return need(h.r, true);
            const n = swCall(sw().pake, pw, name || auth.name);
            if (n < 0) { why = "the console's answer did not check -- try again"; break; }
            let r = await authPost(utf8d.decode(swGet(n)));
            if (r.status === 409) continue;            // the nonce went: ask again
            if (r.status === 503 && ++busy < BUSY_TRIES) {
                await new Promise((ok) => setTimeout(ok, BUSY_MS));
                i--;
                continue;
            }
            if (r.status === 200) {
                const c = sw().confirm(swPut(utf8.encode(r.text)));
                if (c < 0) why = wrong;
                else {
                    r = await authPost(utf8d.decode(swGet(c)));
                    if (finish(r, "reload")) return true;
                    if (r.status === 409) why = "the console waited too long -- try again";
                }
            }
            if (r.status === 429) return need(r, true);
            why = why || (r.doc.error === "nopw" ? "the console has no password set"
                          : r.doc.error === "password" ? wrong
                          : r.status === 503 ? "the console is busy -- try again in a moment"
                          : "the console did not take the sign-in (" + r.status + ")");
            break;
        }
    } catch (e) { why = "the console did not answer"; gone = true; }
    liveAuthDone();
    return need(null, true, why || "the console did not answer", gone);
}
// The claim's {t:"claim"}: {ok, why}. `id`, when given, is the board the
// claim was made by, held against the hello's before the claim is spent.
async function claimPassword(claim, id, pw, name) {
    try { return await claimOnce(claim, id, pw, name); }
    catch (e) { return { ok: false, why: "the console did not answer" }; }
    finally { liveAuthDone(); }
}
async function claimOnce(claim, id, pw, name) {
    const h = await hello();
    if (!h.id) { need(h.r, false); return { ok: false, why: (authNeed && (authNeed.wait || authNeed.why)) || "the console did not answer" }; }
    if (id && h.id !== id) return { ok: false, why: "that setup is another console's" };
    if (pw.length < 8 || pw.length > 64) return { ok: false, why: "a password is 8 to 64 characters" };
    const n = swCall(sw().claim, claim, pw);
    if (n < 0) return { ok: false, why: "that setup is not this console's" };
    const r = await authPost(utf8d.decode(swGet(n)));
    if (r.status === 200) return { ok: true, why: "" };
    if (r.status === 429) return { ok: false, why: signInWaitSays(r.doc.ms | 0) };
    const cable = "plug the console in and choose Manage by cable in My consoles";
    if (r.doc.error === "claimed") return { ok: false, why: "the console has a password already: to set a new one, " + cable };
    if (r.doc.error === "claim") return { ok: false, why: "that link has run out (it was used, or a newer one was made): " + cable };
    return { ok: false, why: "the console did not take the password (" + r.status + ")" };
}
function askToPair() {
    self.postMessage(Object.assign({ t: "pair" }, authNeed || { pw: false, wait: "", why: "" },
                                   { cable: authCable, taken }));
}
// The board taken by another browser's page: this one stops, and says so.
function takenAway() {
    if (taken) return;
    taken = true;
    signedIn = false;
    authNeed = { pw: false, wait: "", ms: -1, why: TAKEN_SAYS, gone: false };
    say("disconnected");
    askToPair();
}
// Its user's word: sign in again and take the board's live socket back.
function takeBack() {
    if (!taken) return;
    taken = false;
    liveSid = "";
    authNeed = null;
    liveRetry = 0;
    if (livePump) { liveOn = true; liveOpen(); }
    say("live");
}

// A call to a sealed route: {status, text, wait}. `text` is the answer's
// plaintext, opened; `wait` the ms of a backoff, else -1. A refusal in the
// clear (no session, a goodbye) is {status, text} as it came, never opened,
// so nothing the network says without the session's key reads as the board's.
// On a board with the live socket it goes there alone (boardFetch): a
// request the socket lost is asked again, sealed anew, once the socket is
// back, for LIVE_DOWN_MS, the page saying meanwhile that it reconnects.
async function sealed(method, path, body, bin) {
    const until = performance.now() + LIVE_DOWN_MS;
    for (let tries = 0; tries < 2;) {
        if (!(await signIn())) {
            const ms = authNeed ? authNeed.ms : -1;
            return { status: ms >= 0 ? 429 : 401, text: "", wait: ms };
        }
        const raw = body === undefined ? null : body instanceof Uint8Array ? body : utf8.encode(body);
        let r;
        try {
            if (reqPiece && !(await liveWait(false))) {
                if (!signedIn && !authOpen) continue;      // signed out meanwhile
                throw liveFailed("down");
            }
            if (authOpen) {
                r = await boardFetch(method, path, raw);
                if (bin) return { status: r.status, bytes: new Uint8Array(await r.arrayBuffer()), wait: -1 };
                return { status: r.status, text: await r.text(), wait: -1 };
            }
        } catch (e) {
            if (!e.live || performance.now() > until) throw e;
            continue;
        }
        const C = sw();
        const n = swCall((m, p) => C.seal(m, p, raw ? swPut(raw) : 0), method, path);
        if (n < 0) return { status: 0, text: "", wait: -1 };
        const target = C.M.UTF8ToString(C.target()), seq = C.seq();
        try { r = await boardFetch(method, target, n ? swGet(n) : null); }
        catch (e) {
            if (!e.live || performance.now() > until) throw e;
            continue;                   // the socket went: asked again once it is back
        }
        if (r.status === 401) { signedIn = false; tries++; continue; }
        if ((r.headers.get("Content-Type") || "").indexOf("application/octet-stream") < 0) {
            // In the clear: a refusal at most, never the board's answer.
            if (r.status >= 200 && r.status < 300) return { status: 0, text: "", wait: -1 };
            return { status: r.status, text: await r.text(), wait: -1, clear: true };
        }
        const got = new Uint8Array(await r.arrayBuffer());
        const m = C.open(seq, r.status, got.length ? swPut(got) : 0);
        if (m < 0) return { status: 0, text: "", wait: -1 };
        if (bin) return { status: r.status, bytes: swGet(m), wait: -1 };
        return { status: r.status, text: utf8d.decode(swGet(m)), wait: -1 };
    }
    return { status: 401, text: "", wait: -1 };
}
function sealedJson(res) {
    try { return JSON.parse(res.text); } catch (e) { return null; }
}
// What the boot asks a board once, before the console exists (does it have
// pins, an updater, a Wi-Fi to manage...): the answer {status, text}, or null.
// A board that did not answer (a frame of its own held it past the request's
// time, a link that broke off) is asked again, PROBE_TRIES times in all,
// since what one lost answer leaves out is missing from the page until it is
// loaded again. A board without the route says so with a 404, and a host
// that is no board is asked once.
const PROBE_TRIES = 4, PROBE_MS = 250;
async function probe(method, path, body) {
    for (let tries = 1; ; tries++) {
        const r = await sealed(method, path, body).catch(() => null);
        if (r && r.status > 0 && r.status < 500) return r;
        if (!(signedIn || openBoard) || tries >= PROBE_TRIES) return r;
        console.log("[moy] " + path + ": no answer (" + (r ? r.status : "lost") + "), asking again");
        await new Promise((ok) => setTimeout(ok, PROBE_MS * tries));
    }
}

// A fatal error as {t:"error"}. V8's e.stack leads with String(e), JSC's
// (Safari's) and SpiderMonkey's hold the frames alone -- so on an iPhone the
// stack without the message is an abort with no reason. The message goes first
// by hand when the stack does not already carry it.
function crashMessage(e) {
    const msg = String(e);
    const stack = (e && typeof e.stack === "string") ? e.stack : "";
    return { t: "error", msg,
             s: !stack ? msg : stack.startsWith(msg) ? stack : msg + "\n" + stack };
}

// The wasm, fetched here where the loader handed none over (its Blob URL),
// its bytes said to the page as they arrive (its start's bar, `load`): on a
// slow link that download is most of a boot. A Blob URL of it for the VM; the VM
// fetches it itself where a body cannot be read here. The total is said
// where the length is the bytes' (none where the host compressed them).
async function wasmFetched() {
    if (wasmUrl) return wasmUrl;
    for (let tries = 1; ; tries++) {
        try {
            return await wasmOnce();
        } catch (e) {
            if (tries >= GONE_TRIES) throw e;
            console.log("[moy] the engine's download broke off (" + e + "): asking again");
            await new Promise((ok) => setTimeout(ok, GONE_MS * tries));
        }
    }
}

async function wasmOnce() {
    const r = await fetch("micropython.wasm").catch(() => null);
    if (!r || !r.ok || !r.body) return undefined;
    const n = r.headers.get("content-encoding") ? 0 : +r.headers.get("content-length") || 0;
    const rd = r.body.getReader(), parts = [], mb = (b) => (b / 1048576).toFixed(1);
    let got = 0, at = 0;
    for (let c = await rd.read(); !c.done; c = await rd.read()) {
        parts.push(c.value);
        got += c.value.length;
        if (performance.now() - at > 100) {
            at = performance.now();
            say("Loading the console, " + mb(got) + (n >= got ? " of " + mb(n) : "") + " MB");
            self.postMessage({ t: "load", got: got, n: n });
        }
    }
    return URL.createObjectURL(new Blob(parts, { type: "application/wasm" }));
}

async function init(search, coarse, touches, channel, scheme, signin, rate) {
    await loadModules(ASSETS_IN);
    opfsNav = store.channelNav(navigator, channel);
    const qs = new URLSearchParams(search || "");
    if (signin) auth = Object.assign(auth, signin, { keys: Object.assign({}, signin.keys) });
    const wasmAt = await wasmFetched();
    say("Starting the console");
    // 16MB: the per-frame GC sweep scales with heap SIZE under this build's
    // GC_SPLIT_HEAP_AUTO (~0.13ms/MB/frame, #176), so a generous heap is a
    // permanent frame tax, not headroom.
    try {
        mp = await loadMicroPython({ heapsize: 16 * 1024 * 1024, url: wasmAt,
            stdout: (l) => console.log("[moy]", l) });
    } finally {
        if (wasmAt !== wasmUrl) URL.revokeObjectURL(wasmAt);
    }
    installCartEngine(mp._module);
    installCommandEngine(mp._module);
    // FROZEN-first, like the page was: a ship build bakes the console into the wasm
    // and has no modules.json; a --stage-only dev dist adds one, and loading it into
    // /modules (first on sys.path) shadows the frozen copies.
    // indexes.json: the shelves Get Carts lists, chosen by whoever SERVES this
    // page -- written as the console's system/sources, a board's twin -- and
    // the release index whose official carts it lists (`own`, which counts
    // only once its signature verifies: web_boot.site_sources). Absent (a
    // board, a local serve.py) means the console's default shelves.
    //
    // Every body is READ as soon as its head arrives, carts.json's included. A
    // board serves one connection at a time and cuts off a client that stops
    // reading for its send budget (native/moy_net, MOY_HTTP_SEND_MS). A body
    // left unread until the other answers are in -- and they queue behind it
    // -- stops draining once the browser's buffer is full, and the board cuts
    // it off: a board with more carts than that serves a console that cannot
    // boot. tests/test_web_store_e2e.py boots one over a board-shaped link.
    // Each sealed read as {status, wait, json}, json for a 2xx alone (a host
    // with no sign-in answers in the clear: worker's THE SIGN-IN).
    const gated = (path) => sealed("GET", path)
        .then((r) => ({ status: r.status, wait: r.wait,
                        json: r.status >= 200 && r.status < 300 ? sealedJson(r) : null }));
    const none = () => ({ status: 0, wait: -1, json: null });
    const [mods, shelves] = await Promise.all([
        fetch("modules.json").then((r) => r.ok ? r.json() : null).catch(() => null),
        fetch("indexes.json").then((r) => r.ok ? r.json() : null).catch(() => null)]);
    if (mods) {
        mkdirs("/modules");
        for (const n in mods) mp.FS.writeFile("/modules/" + n, mods[n]);
        // Before the store's rules and the seed, which are the VM's too.
        mp.runPython("import sys\nsys.path.insert(0, '/modules')\n");
    }
    bindStore();
    // Every root's pull, at the endpoint the VM's registry names: the carts,
    // and the roots firmware before them 404s (the files layer, the console's
    // own documents, the apps' private folders).
    let pulled = [], fetched, lacks, live = null, probed = false;
    for (let tries = 1; ; tries++) {
        // The live socket first (its probe is open; a host without one
        // answers it 404): where the board takes requests on it (THE
        // REQUESTS), the sign-in, the pulls and every sealed call after go
        // there and nowhere else.
        if (!probed) {
            probed = true;
            live = await probeLive();
            if (live && live.req) {
                reqPiece = live.req;
                liveOn = true;
                liveOpen();
            }
        }
        // What came whole is not asked for twice.
        pulled = await Promise.all(store.roots().map((r, i) => pulled[i] && pulled[i].json !== null
            ? pulled[i] : gated("/" + r.endpoint).catch(none)));
        fetched = {};
        store.roots().forEach((r, i) => { fetched[r.id] = pulled[i].json; });
        // A board that has a root sends it whole or not at all: only its 404
        // says there is none. A static host answers what it likes for the rest.
        lacks = store.roots().filter((r, i) => pulled[i].json === null
            && (r.id === "carts" || ((signedIn || openBoard) && pulled[i].status !== 404)));
        if ((signedIn || authOpen) && !lacks.length) break;
        if (signedIn || authOpen || (authNeed && authNeed.gone)) {
            // NO ANSWER AT ALL (a fetch that failed, a 5xx), or a root's
            // answer did not come whole (a sealed record that does not
            // open): a slow phone's first requests can meet a link or a
            // host still busy with the boot's downloads, so the boot asks
            // again, saying what it does, before it says the console does
            // not answer. A console is never seeded without a root its
            // board has: Files would be empty, and what a person made there
            // would reach the board never.
            if (tries >= GONE_TRIES) break;
            say("Loading your carts");
            await new Promise((ok) => setTimeout(ok, GONE_MS * tries));
            continue;
        }
        // A BOARD THAT HAS NOT PAIRED THIS BROWSER: the boot waits here --
        // there is nothing to boot, and seeding the VFS from a refusal would
        // build a shelf out of it. The page asks; a pairing (finish) goes on
        // from the pulls, with the VM already up, so the console starts
        // without loading the page again. A host that answered nothing boots
        // on as before: no board behind it.
        const a = authNeed || { pw: false, wait: "", why: "" };
        say(a.wait || "pair this browser with the console");
        askToPair();
        console.log("[moy] sign-in: " + (a.wait || a.why || "not paired"));
        await new Promise((ok) => { pairWait = ok; });
        say("Loading your carts");
    }
    if (lacks.length) {
        // The board went away between the page and its pulls, or never sent
        // a root of its store whole: nothing to seed.
        say("the console does not answer");
        console.log("[moy] sign-in: the console did not send " + lacks.map((r) => r.endpoint).join(", "));
        return;
    }
    await initStore(fetched);
    // Music's songs: the serving board's music folder, or this browser's.
    await mediaList(mode === "board" ? () => gated("/media").then((r) => r.json) : siteSongs);
    say("Starting the console");

    // #9: does whoever served this page have PINS? ONE probe, here, before the
    // console exists -- so `pin_write`/`pin_read` are decided once and a cart
    // either has the names or has never heard of them. An empty batch is the
    // probe (the board answers it with its allowlist), a sealed call like
    // every write it later makes.
    const gpioPins = await probeGpio();
    const updateDoc = await probeUpdate();
    const official = mode === "board" && await probeOfficial();
    const wifiDoc = mode === "board" ? await probeWifi() : null;
    const backupDoc = mode === "board" ? await probeBackup() : null;
    mp.runPython("import web_boot\n"
        // BEFORE boot(): the mode is what decides whether the carts watcher
        // sweeps the journal, and boot() is where that watcher is built.
        // `mode || ""` and not `mode`: JSON.stringify(null) is the token `null`,
        // which is a NameError in the Python this string becomes.
        + "web_boot.store_mode(" + JSON.stringify(mode || "") + ", "
        + JSON.stringify(seededRoots || []) + ", " + JSON.stringify(JSON.stringify(theirs))
        + ", " + JSON.stringify(boardTrash) + ")\n"
        // indexes.json: the shelves Get Carts lists and the release it lists
        // official carts from, chosen by whoever SERVES this page.
        + (shelves ? "web_boot.site_sources(" + JSON.stringify(VFS.carts) + ", "
            + JSON.stringify(JSON.stringify(shelves)) + ")\n" : "")
        + (gpioPins ? "web_boot.gpio_enable(" + JSON.stringify(JSON.stringify(gpioPins)) + ")\n" : "")
        // The board's Wi-Fi, BEFORE boot(), which wires it as the console's.
        + (wifiDoc ? "web_boot.wifi_enable(" + JSON.stringify(JSON.stringify(wifiDoc)) + ")\n" : "")
        // A console whose backup this page can keep (it answers /backup):
        // BEFORE boot(), which gives Settings its page.
        + (backupDoc && backupDoc.state ? "web_boot.backup_enable(" + (backupDoc.restore ? "True" : "False") + ")\n" : "")
        // A console that installs carts into its own store when this page
        // asks (it answers /official): BEFORE boot(), which hands Get Carts the asking.
        + (official ? "web_boot.official_enable(" + (official.offline ? "True" : "False") + ")\n" : "")
        // The device kinds the board relays on the live socket, BEFORE
        // boot(): an install check and the shelves ask for them.
        // `?pins=0` keeps the pin verbs on /gpio's batches (the A/B's other arm).
        + (live && live.kinds ? "web_boot.live_kinds(" + JSON.stringify(
            qs.get("pins") === "0" ? live.kinds.split(";").filter((k) => k !== "pins").join(";")
                                   : live.kinds) + ")\n" : "")
        // The console this page's address asks for: its tier, size and cart
        // (web_boot.page_boot), on the page's pointer and colour scheme
        // (page_tail.js: ?scheme= or prefers-color-scheme).
        // The output's rate: the page's AudioContext's (web_boot.audio_rate).
        + "web_boot.audio_rate(" + Math.round(rate) + ")\n"
        + "web_boot.page_boot(" + JSON.stringify(VFS.carts) + ", "
        + JSON.stringify(JSON.stringify(Object.fromEntries(qs))) + ", "
        + (coarse ? "True" : "False") + ", " + JSON.stringify(scheme || "") + ", "
        + touches + ")\n"
        // AFTER boot(), unlike gpio_enable: this one hangs the updater on the
        // live Workstation, which boot() is what creates.
        + (updateDoc ? "web_boot.update_enable("
            + JSON.stringify(JSON.stringify(updateDoc)) + ")\n" : "")
        // The board's radio, a link on the live Workstation: after boot(),
        // which creates it, and before the address's cart starts, whose
        // launch grants "multiplayer" only where the console has a link.
        + (live ? "web_boot.live_enable(" + JSON.stringify(live.mac) + ")\n" : "")
        // What the address starts it on (web_boot.page_start).
        + "web_boot.page_start()\n"
        + "from web_boot import assets_json, step_frame_json, apply_events_json, "
        + "reload_cart, idle_collect, fb_addr, fb_len, "
        + "sync_poll_json, sync_kept_json, sync_ack, sync_busy, sync_off, sync_root, store_mode, "
        + "sync_theirs, sync_blocked_json, sync_landed, "
        + "trash_wants_json, trash_owes, trash_pulled, trash_listed, "
        + "open_json, open_said, "
        + "rescan_store, gpio_poll_json, gpio_ack_json, gpio_off, "
        + "update_poll_json, update_wants_poll, update_ack_json, update_off, "
        + "wifi_poll_json, wifi_wants_poll, wifi_ack_json, wifi_moved, "
        + "services_json, carts_poll_json, carts_event_json, backup_poll_json, backup_event_json, "
        + "import_p8_json, p8_target_json, import_archive_json, export_cart, drop_kind, drop_file_json, "
        + "edit_cart, open_cart, state_json, pcm_addr, "
        + "term_enable, term_poll_json, term_feed, term_state, "
        + "live_pump, live_feed, live_state, live_hints, official_hint, store_pulled, store_deleted");
    step = mp.globals.get("step_frame_json");
    pcmAt = mp.globals.get("pcm_addr")();
    applyEvents = mp.globals.get("apply_events_json");
    assets = mp.globals.get("assets_json");
    reload = mp.globals.get("reload_cart");
    idleCollect = mp.globals.get("idle_collect");
    fbAddr = mp.globals.get("fb_addr");
    fbLen = mp.globals.get("fb_len");
    syncPoll = mp.globals.get("sync_poll_json");
    syncKept = mp.globals.get("sync_kept_json");
    syncAck = mp.globals.get("sync_ack");
    syncOff = mp.globals.get("sync_off");
    syncTooBusy = mp.globals.get("sync_busy");
    syncRoot = mp.globals.get("sync_root");
    syncTheirs = mp.globals.get("sync_theirs");
    syncBlocked = mp.globals.get("sync_blocked_json");
    syncLanded = mp.globals.get("sync_landed");
    trashWants = mp.globals.get("trash_wants_json");
    trashOwes = mp.globals.get("trash_owes");
    trashPulled = mp.globals.get("trash_pulled");
    trashListed = mp.globals.get("trash_listed");
    trashListed(boardTrash || "null");
    openJson = mp.globals.get("open_json");
    openSaid = mp.globals.get("open_said");
    rescan = mp.globals.get("rescan_store");
    cartsPoll = mp.globals.get("carts_poll_json");
    cartsEvent = mp.globals.get("carts_event_json");
    if (keep) cartsSay({ room: [keep.usage, keep.quota] });
    importP8Json = mp.globals.get("import_p8_json");
    p8Target = mp.globals.get("p8_target_json");
    importArchiveJson = mp.globals.get("import_archive_json");
    exportCart = mp.globals.get("export_cart");
    dropKind = mp.globals.get("drop_kind");
    dropFile = mp.globals.get("drop_file_json");
    editCart = mp.globals.get("edit_cart");
    openCart = mp.globals.get("open_cart");
    stateJson = mp.globals.get("state_json");
    mp.globals.get("term_enable")(mode === "board");
    if (mode === "board") {
        termPoll = mp.globals.get("term_poll_json");
        termFeed = mp.globals.get("term_feed");
        termState = mp.globals.get("term_state");
    }
    if (mode === "board") {
        storePulled = mp.globals.get("store_pulled");
        storeDeleted = mp.globals.get("store_deleted");
        storeDeleted(boardDeleted);
    }
    if (live) {
        liveTerm = live.term;
        liveHints = live.hints;
        officialHint = mp.globals.get("official_hint");
        liveHintsSay = mp.globals.get("live_hints");
        livePump = mp.globals.get("live_pump");
        liveFeed = mp.globals.get("live_feed");
        liveState = mp.globals.get("live_state");
        liveOn = true;
        liveOpen();
    }
    if (gpioPins) {
        gpioPoll = mp.globals.get("gpio_poll_json");
        gpioAck = mp.globals.get("gpio_ack_json");
        gpioOff = mp.globals.get("gpio_off");
        console.log("[moy] gpio: " + gpioPins.length + " pins on the host");
    }
    if (wifiDoc) {
        wifiPoll = mp.globals.get("wifi_poll_json");
        wifiWants = mp.globals.get("wifi_wants_poll");
        wifiAck = mp.globals.get("wifi_ack_json");
        wifiMoved = mp.globals.get("wifi_moved");
    }
    if (backupDoc && backupDoc.state) {
        backupPoll = mp.globals.get("backup_poll_json");
        backupEvent = mp.globals.get("backup_event_json");
    }
    if (updateDoc) {
        updatePoll = mp.globals.get("update_poll_json");
        updateWants = mp.globals.get("update_wants_poll");
        updateAck = mp.globals.get("update_ack_json");
        updateOff = mp.globals.get("update_off");
        console.log("[moy] update: the host serves " + updateDoc.running
                    + (updateDoc.screen ? " (has its own screen)"
                                        : " (headless -- this page IS it)"));
        // Tell the PAGE too. Nothing in the chrome draws an update any more --
        // the console's own Settings row does -- but "did the bridge bind?" is
        // otherwise observable only in a devtools log, and that is not
        // something a harness or a person can check. One message, no UI.
        //
        // `bound` is ASKED OF THE CONSOLE, not inferred from this branch. It
        // used to be inferred, and the difference is the whole bug: this block
        // runs because the PROBE answered, so the message reported an updater
        // whether or not web_boot.update_enable had actually hung one on the
        // Workstation -- and a browser test asserting on it proved the probe.
        let bound = null;
        try { bound = JSON.parse(mp.globals.get("services_json")()); }
        catch (e) { }
        if (bound && !bound.updater) {
            console.log("[moy] update: the PROBE answered but the console has "
                        + "no updater -- Settings will have no update row");
        }
        self.postMessage({ t: "update", running: updateDoc.running,
                           screen: !!updateDoc.screen,
                           bound: bound ? !!bound.updater : null,
                           services: bound });
    }
    self.postMessage({ t: "assets", json: assets() });
    wantAssets = false;      // the boot payload answers any pre-boot request
    say("live");
}

// Copy the finished framebuffer out of the wasm heap and transfer it to the
// page. HEAPU8 is read FRESH every time on purpose: the port builds with
// ALLOW_MEMORY_GROWTH, and a grown heap replaces the view, detaching any cached
// one. A frame that only carries audio (the redraw was skipped) ships without
// pixels and the page keeps what it has.
function shipFrame(s) {
    let fb = null;
    try {
        if (s.indexOf('"paint": 1') >= 0 || s.indexOf('"paint":1') >= 0) {
            const heap = mp._module.HEAPU8;
            const addr = fbAddr(), n = fbLen();
            let out = fbPool.pop();
            if (!out || out.byteLength !== n) out = new ArrayBuffer(n);
            new Uint8Array(out).set(heap.subarray(addr, addr + n));
            fb = out;
        }
    } catch (e) {
        self.postMessage({ t: "error", s: "framebuffer export failed: " + e });
        running = false;
        return;
    }
    if (fb) self.postMessage({ t: "frame", s: s, fb: fb }, [fb]);
    else self.postMessage({ t: "frame", s: s });
}

// The #9 probe. Returns the host's GPIO allowlist, or null for "this page is
// not served by anything with pins" -- a static host (moybyte.com, an export),
// a console board that spends its GPIOs on a panel, or a Zero this page is not
// signed in to. All four are the same answer to a cart: no verbs.
// What the board relays on the live socket (GET /live without the upgrade,
// native/moy_net/moy_live.h): {mac, kinds, term, hints, req}, its address on
// the air where it relays its radio ("" where not), the device kinds it
// relays (moy_dev_relayed's text), whether its shell's face is there,
// whether it says when its routes' answers change, and the most a request's
// piece carries where it takes requests (0 where not), or null where it
// carries none of them. A board without the socket 404s it.
async function probeLive() {
    try {
        let r = null;
        for (let tries = 1; !r; tries++) {      // a board that did not answer is asked again, as `probe` does
            const got = await fetch("live").catch(() => null);
            if (got && got.status < 500 || tries >= PROBE_TRIES) r = got || { status: 0 };
            else await new Promise((ok) => setTimeout(ok, PROBE_MS * tries));
        }
        const d = r.status === 200 ? await r.json() : null;
        if (!d || !d.live) return null;
        const mac = d.link && /^[0-9a-f]{12}$/.test(d.mac || "") ? d.mac : "";
        const kinds = typeof d.kinds === "string" ? d.kinds : "";
        const term = d.term === 1, hints = d.hints === 1;
        const req = d.req >= 64 ? d.req | 0 : 0;
        return mac || kinds || term || hints || req ? { mac, kinds, term, hints, req } : null;
    } catch (e) {
        return null;
    }
}

// Does the serving board manage its Wi-Fi from here (its /wifi)? One
// GET before the console exists, which then has that board's station or none.
async function probeWifi() {
    const r = await probe("GET", "/wifi");
    const d = r && r.status === 200 ? sealedJson(r) : null;
    return (d && "connected" in d) ? d : null;
}

// THE HINTS (native/moy_net/moy_live.c): a board whose live socket says when
// what its routes answer changed ('H' + a letter a topic) is asked then, not
// on a clock, while that socket is open: the Wi-Fi panel's GET /wifi on 'w',
// the update screen's GET /update on 'u', Get Carts' GET /official on 'o', the
// store pulled again on 's' (an SSH session's edit, another page's sync),
// once this page's own sync and Get Carts' request in hand are through (an
// install this page asked for brings its own copy). A queued POST still goes
// at its pump's pace; each GET a topic
// waits HINT_MIN_MS after the last, and PUSH_BACKSTOP_MS without a hint, in
// case one went with a dropped socket. The socket's own beat is the board's
// liveness then, so the idle heartbeat asks nothing. A page with no live
// socket (or a board without the hints) keeps its clocks.
// A pull reads the whole store, and a console writing on (its Editor's saves)
// draws its frames beside it: the next waits PULL_REST times what the last took.
const HINT_MIN_MS = 250, PUSH_BACKSTOP_MS = 15000, STORE_QUIET_MS = 300, PULL_REST = 4;
let storeNextAt = 0;
let liveHints = false, officialHint = null, storePulled = null, liveHintsSay = null;
let wifiHint = false, updateHint = false, storeHintAt = 0, storeBusy = false;
let pushedWas = false;
const HINTS = { w: 0, u: 0, o: 0, s: 0, pulls: 0 };
function pushed() {
    return liveHints && liveUpNow();
}
function liveHinted(u8) {
    for (const c of u8) {
        const k = String.fromCharCode(c);
        if (k in HINTS) HINTS[k]++;
        if (k === "w") wifiHint = true;
        else if (k === "u") updateHint = true;
        else if (k === "o" && officialHint) { try { officialHint(); } catch (e) { } }
        else if (k === "s") storeHintAt = performance.now();
    }
}
// What a pump that asks on a hint does this turn: "post" (its poll may hold
// a queued body), "get" too, or nothing.
function hintDue(now, last, hinted, gap) {
    if (!pushed()) return now - last >= gap ? "get" : null;
    if (now - last < HINT_MIN_MS) return null;
    return hinted || now - last >= PUSH_BACKSTOP_MS ? "get" : "post";
}
function pushPump() {
    const on = pushed();
    if (on !== pushedWas) {
        pushedWas = on;
        if (liveHintsSay) { try { liveHintsSay(on); } catch (e) { } }
    }
    const now = performance.now();
    if (!storeHintAt || storeBusy || !storePulled || now - storeHintAt < STORE_QUIET_MS) return;
    if (outstanding) return;                 // this page's own change goes first
    if (cartsLive.size) return;              // ...and Get Carts' request in hand, which brings its own
    if (trashOwes()) return;                 // ...and what goes into its Trash
    if (now < storeNextAt) return;           // ...and the board has a rest from the last pull
    storeHintAt = 0;
    storeBusy = true;
    storePull().finally(() => {
        const end = performance.now();
        storeNextAt = end + (end - now) * PULL_REST;
        storeBusy = false;
    });
}
// The served store over this page's copy (the reload's pull, no cart
// restarted): every root the VM reads from the store, the carts first, a cart
// folder the board no longer has taken off.
async function storePull() {
    const roots = JSON.parse(mp.pyimport("moy_sync").reload_json())
        .map((id) => store.rootById(id));
    let got;
    try {
        got = await Promise.all(roots.map((r, i) => {
            const pull = sealed("GET", "/" + r.endpoint);
            return i ? pull.catch(() => ({ status: 0 })) : pull;
        }));
    } catch (e) {
        return;
    }
    const docs = got.map((r) => r.status === 200 ? sealedJson(r) : null);
    if (!docs[0]) return;
    storeDeleted(takeDeleted(docs[0]));
    roots.forEach((r, i) => {
        if (!docs[i]) return;
        if (i === 0) {
            let names = [];
            try { names = mp.FS.readdir(r.vfs); } catch (e) { }
            for (const n of names) {
                if (n === "." || n === ".." || n.startsWith(".")) continue;
                const pre = n + "/";
                if (!Object.keys(docs[0]).some((rel) => rel.startsWith(pre))) rmTree(r.vfs + "/" + n);
            }
        }
        writePull(r, docs[i]);
    });
    HINTS.pulls++;
    try { storePulled(); } catch (e) { }
    if (boardTrash) await trashAgain();
}

// THE BOARD'S TRASH (trash_link.py). Its names: a list, null from a board
// that has none, false from firmware without the question (404), undefined
// where it did not answer.
async function askTrash() {
    try {
        const r = await sealed("GET", "/trash.json");
        if (r.status === 404) return false;
        const doc = r.status === 200 ? sealedJson(r) : null;
        if (doc) return doc.trash;
    } catch (e) { }
    return undefined;
}
async function trashAgain() {
    const names = await askTrash();
    if (Array.isArray(names)) trashListed(JSON.stringify(names));
}
// What its moves left to ask: the files a Restore brought back there, each
// pulled by itself, and the Trash's names again.
let trashBusy = false;
function trashPump() {
    if (trashBusy || outstanding || !trashWants) return;
    const doc = trashWants();
    if (!doc) return;
    trashBusy = true;
    trashAsk(JSON.parse(doc)).catch((e) => console.log("[moy] trash: " + e))
        .finally(() => { trashBusy = false; });
}
async function trashAsk(want) {
    const root = store.rootById("files");
    for (const rel of want.pull) {
        const r = await sealed("GET", "/" + root.endpoint + "?f=" + hexUtf8(rel));
        const doc = r.status === 200 ? sealedJson(r) : null;
        if (!doc) {
            self.postMessage({ t: "imported", ok: false,
                s: rel.slice(rel.lastIndexOf("/") + 1) + " is back on the console, which did not "
                   + "send it. Load this page again to open it." });
            continue;
        }
        writePull(root, doc, doc[rel] === undefined ? rel + "/" : rel);
        trashPulled(rel);
    }
    if (want.list) await trashAgain();
}

function wifiPump() {
    if (!wifiPoll) return;
    const now = performance.now();
    if (wifiMove && now > wifiMove.until) {
        const m = wifiMove;
        wifiMove = null;
        const port = BASE ? new URL(BASE).port : "";
        const url = "http://" + m.host + (port ? ":" + port : "") + "/";
        try { wifiMoved(m.ssid); } catch (e) { }
        expected("the console moved to " + m.ssid,
                 "It is on " + m.ssid + " now. Join " + m.ssid + " and open " + url
                 + " to carry on.", url);
        return;
    }
    if (wifiBusy) return;
    const due = hintDue(now, lastWifiAt, wifiHint, WIFI_MS);
    if (!due) return;
    let body = "";
    try { body = wifiPoll(); } catch (e) { return; }
    if (!body) {
        if (due !== "get") return;
        let wants = false;
        try { wants = wifiWants(); } catch (e) { return; }
        wifiHint = false;
        lastWifiAt = now;
        if (!wants) return;
    }
    wifiHint = false;
    lastWifiAt = now;
    wifiBusy = true;
    if (body) wifiHint = true;      // what a POST asked may change the answer at once
    const req = body ? sealed("POST", "/wifi", body) : sealed("GET", "/wifi");
    req.then((r) => {
            const ok = r.status >= 200 && r.status < 300 ? 1 : 0;
            wifiSaid(wifiAck(ok, ok || r.status === 409 ? (r.text || "") : ""));
        })
        .catch(() => { try { wifiSaid(wifiAck(0, "")); } catch (e) { } })
        .finally(() => { wifiBusy = false; });
}

function wifiSaid(t) {
    let d = null;
    try { d = t ? JSON.parse(t) : null; } catch (e) { }
    if (!d) return;
    if (d.move) {
        wifiMove = { until: performance.now() + d.move.ms, ssid: d.move.ssid,
                     host: d.move.host || (BASE ? new URL(BASE).hostname : "") };
        console.log("[moy] wifi: the console is moving to " + d.move.ssid);
    } else if (d.settled) {
        wifiMove = null;
        syncOk(performance.now());
        console.log("[moy] wifi: the move " + (d.ok ? "worked" : "failed") + " -- the console answers");
    }
}

// THE BACKUP (backup_link.py, device/page_backup.py). The page's Backups page
// asks (`backupPoll`), this fetches the archive a piece at a time into Blobs,
// which the browser keeps on its disk once they are big, and hands the page
// one file; or it sends the file a person chose, a slice a request. One run
// at a time: a newer one, or a stop, ends the one before at its next answer
// (`backupRun`). A piece asked for again is the same piece (the socket went,
// the console was short of memory), so nothing here is lost or doubled. The
// console drops a job its page has no word for: a question that waits for its
// person says one every BACKUP_ALIVE_MS.
const BACKUP_ALIVE_MS = 5000, BACKUP_TRIES = 8, BACKUP_ROLL = 4 << 20;
const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));

// One /backup request's document, with its status as `st`; null where the
// console gave none.
async function backupAsk(doc, path, bytes) {
    for (let tries = 0; ; tries++) {
        let r = null;
        try {
            r = await sealed(doc || bytes ? "POST" : "GET", path || "/backup", bytes || (doc ? JSON.stringify(doc) : undefined));
        } catch (e) { }
        if (r && r.status > 0 && r.status < 500) {
            const d = r.clear ? null : sealedJson(r);
            return d && Object.assign(d, { st: r.status });
        }
        if (tries >= BACKUP_TRIES) return null;
        await pause(250);
    }
}

// Does the console that served this page keep a backup here (it answers /backup)?
async function probeBackup() {
    const r = await probe("GET", "/backup");
    return r && r.status === 200 ? sealedJson(r) : null;
}

function backupSay(ev) {
    try { backupEvent(JSON.stringify(ev)); }
    catch (e) { console.log("[moy] backup: " + e); }
}
// Why it ended, off the console's document (null: it said nothing).
function backupWhy(d) {
    backupRun++;
    const why = d && d.why !== "gone" && d.why || d && d.error || "gone";
    backupSay(Object.assign({}, d, { on: "why", why: why }));
}

function backupPump() {
    if (!backupPoll) return;
    const t = backupPoll();
    if (!t) return;
    const ask = JSON.parse(t), run = ++backupRun;
    if (ask.do === "look") backupLook(run);
    else if (ask.do === "write") backupTake(run, ask.files);
    else backupAsk({ action: "stop", job: backupJob });
}

async function backupLook(run) {
    let d = await backupAsk({ action: "look" });
    if (run !== backupRun) return;
    if (!d || d.st !== 200) { backupWhy(d); return; }
    backupJob = d.job;
    while (d && d.state === "looking") {
        await pause(200);
        d = await backupAsk(null, "/backup?job=" + backupJob);
        if (run !== backupRun) return;
    }
    if (!d || d.state !== "ready") { backupWhy(d); return; }
    backupSay(Object.assign({ on: "ready" }, d));
    for (;;) {
        await pause(BACKUP_ALIVE_MS);
        if (run !== backupRun) return;
        d = await backupAsk(null, "/backup?job=" + backupJob);
        if (run !== backupRun) return;
        if (!d || d.state !== "ready" || d.job !== backupJob) { backupWhy(d); return; }
    }
}

// The name a console gives an archive (backups_ui.new_name), by this computer's clock.
function backupName(short) {
    const t = new Date(), p = (n) => String(n).padStart(2, "0");
    return "moybyte-" + t.getFullYear() + "-" + p(t.getMonth() + 1) + "-" + p(t.getDate()) + "-"
        + p(t.getHours()) + p(t.getMinutes()) + (short ? "-partial.zip" : ".zip");
}

async function backupTake(run, files) {
    let d = await backupAsk({ action: "write", job: backupJob, files: !!files });
    if (run !== backupRun) return;
    if (!d || d.st !== 200) { backupWhy(d); return; }
    const of = files ? d.all : d.few, at = "/backup?job=" + backupJob;
    let got = 0, parts = [], held = 0, said = 0, tries = 0;
    for (;;) {
        let r = null;
        try { r = await sealed("GET", at + "&at=" + got, undefined, true); } catch (e) { }
        if (run !== backupRun) return;
        const n = r && r.status === 200 && r.bytes ? r.bytes.length : -1;
        if (n > 0) {
            parts.push(r.bytes);
            got += n;
            held += n;
            tries = 0;
            if (held >= BACKUP_ROLL) { parts = [new Blob(parts)]; held = 0; }
            if (performance.now() - said > 200) {
                said = performance.now();
                backupSay({ on: "at", done: got, of: Math.max(got, of) });
            }
            continue;
        }
        // Nothing more yet, or nothing more at all, or it ended: the document says.
        if (n < 0 && ++tries > BACKUP_TRIES) { backupWhy(null); return; }
        d = await backupAsk(null, at);
        if (run !== backupRun) return;
        if (!d || d.job !== backupJob || (d.state !== "copying" && d.state !== "done")) { backupWhy(d); return; }
        if (d.state === "done" && d.size === got) break;
        await pause(n < 0 ? 250 : 20);
    }
    backupRun++;
    backupAsk({ action: "stop", job: backupJob });
    const name = backupName(d.short);
    self.postMessage({ t: "exported", name: name, quiet: 1, buf: new Blob(parts, { type: "application/zip" }) });
    backupSay({ on: "saved", name: name, size: got, short: d.short, lacks: d.lacks });
}

async function backupSend(file) {
    const run = ++backupRun;
    backupSay({ on: "sending", size: file.size });
    let d = await backupAsk({ action: "restore", name: file.name, size: file.size });
    if (run !== backupRun) {
        if (d && d.st === 200) backupAsk({ action: "stop", job: d.job });
        return;
    }
    if (!d || d.st !== 200) { backupWhy(d); return; }
    backupJob = d.job;
    let said = 0;
    for (let at = 0; at < file.size;) {
        let b;
        try { b = new Uint8Array(await file.slice(at, at + d.piece).arrayBuffer()); }
        catch (e) {                     // the file went, or changed, under us
            backupAsk({ action: "stop", job: backupJob });
            backupWhy({ why: "file" });
            return;
        }
        if (run !== backupRun) return;
        const a = await backupAsk(null, "/backup?job=" + backupJob + "&at=" + at, b);
        if (run !== backupRun) return;
        if (!a || a.st !== 200) { backupWhy(a); return; }
        d = a;
        at += b.length;
        if (performance.now() - said > 200) {
            said = performance.now();
            backupSay({ on: "at", done: at, of: file.size });
        }
    }
    // All of it is there: the console shows its own question, once it can.
    while (d && d.state === "asking") {
        await pause(300);
        d = await backupAsk(null, "/backup?job=" + backupJob);
        if (run !== backupRun) return;
    }
    if (!d || d.state !== "asked") { backupWhy(d); return; }
    backupRun++;
    backupSay({ on: "arrived" });
}

async function probeGpio() {
    const r = await probe("POST", "/gpio", JSON.stringify({ v: 1, ops: [] }));
    if (r && r.wait >= 0) console.log("[moy] gpio: " + signInWaitSays(r.wait));
    if (!r || r.status !== 200) return null;    // no such host, no such endpoint: fine
    const d = sealedJson(r);
    return (d && d.pins && d.pins.length) ? d.pins : null;
}

// Does whoever served this page have an UPDATER? One GET, before the console
// exists, so `ws.updater` is decided exactly once and Settings either has an
// update row or has never heard of one -- the same rule as the GPIO verbs, and
// the reason a static host (moybyte.com, an export) shows nothing rather than a
// row that fails when tapped.
async function probeUpdate() {
    const r = await probe("GET", "/update");
    if (r && r.wait >= 0) console.log("[moy] update: " + signInWaitSays(r.wait));
    if (!r || r.status !== 200) return null;    // no such host, no such endpoint: fine
    const d = sealedJson(r);
    return (d && d.running) ? d : null;
}

// Does the console that served this page install carts when the page asks
// (it answers /official)? One GET, before the console
// exists, so Get Carts either asks it or says the console gets its own. Its
// answer, or null; one naming "offline" offers the console's own copy
// (Settings' Works offline, offline_link.py).
async function probeOfficial() {
    const r = await probe("GET", "/official");
    return r && r.status === 200 ? sealedJson(r) : null;
}

function updatePump() {
    if (updateBusy || !updatePoll) return;
    const now = performance.now();
    const due = hintDue(now, lastUpdateAt, updateHint, UPDATE_MS);
    if (!due) return;
    let body = "";
    try { body = updatePoll(); } catch (e) { return; }
    if (!body) {
        // Nothing queued. GET the status only while a screen is waiting on
        // something (and, on a pushing board, it said something changed);
        // otherwise say nothing at all.
        if (due !== "get") return;
        let wants = false;
        try { wants = updateWants(); } catch (e) { return; }
        updateHint = false;
        lastUpdateAt = now;
        if (!wants) return;
    }
    updateHint = false;
    lastUpdateAt = now;
    updateBusy = true;
    if (body) updateHint = true;    // what a POST asked may change the answer at once
    const req = body ? sealed("POST", "/update", body) : sealed("GET", "/update");
    req.then((r) => {
            // A wait is the board answering: the screen says it and the link
            // stays up (update_link.RemoteUpdater.ack).
            if (r.wait >= 0) {
                try { updateAck(0, JSON.stringify({ wait: signInWaitSays(r.wait) })); }
                catch (e) { }
                return null;
            }
            // The boot probe already cleared these, so meeting one HERE means
            // the host changed under us -- rebooted into setup, this browser's
            // key dropped.
            // Go inert once rather than retry-logging: the SCREEN stays up and
            // reads an error, which is the most a person looking at it can be
            // told.
            if (r.status === 404 || r.status === 405 || r.status === 501
                || r.status === 401 || r.status === 0) {
                try { updateAck(0, ""); updateOff(); } catch (e) { }
                updatePoll = null;
                console.log("[moy] update off: host stopped answering ("
                            + r.status + ")");
                return null;
            }
            const ok = r.status >= 200 && r.status < 300 ? 1 : 0;
            return Promise.resolve(r.text).then((t) => {
                try { updateAck(ok, t); } catch (e) { }
                // The board said it is about to reboot. Said HERE rather than
                // from the board's closing window because during an install the
                // board must keep answering /update -- on a headless console
                // this page IS the progress screen -- so it cannot go quiet the
                // way a switch-off can. And "first reason wins" in the panel
                // means the silence that follows reads as this, not as a loss.
                try {
                    if ((JSON.parse(t) || {}).state === "reboot") {
                        expected("the console is restarting",
                                 "It is booting the version it just installed.");
                    }
                } catch (e) { }
            });
        })
        .catch(() => { try { updateAck(0, ""); } catch (e) { } })
        .finally(() => { updateBusy = false; });
}

function gpioPump() {
    if (gpioBusy || !gpioPoll) return;
    const now = performance.now();
    if (now - lastGpioAt < GPIO_MS) return;
    lastGpioAt = now;
    let body = "";
    try { body = gpioPoll(); } catch (e) { return; }
    if (!body) return;               // nothing queued and nothing watched
    gpioBusy = true;
    sealed("POST", "/gpio", body)
        .then((r) => {
            // The probe already cleared 404/405/401, so reaching one HERE means
            // the host changed under us (rebooted into setup, this browser's
            // key dropped).
            // Stop for good rather than retry-logging: the verbs go inert and
            // say so once, which is the most a running cart can be told.
            if (r.status === 404 || r.status === 405 || r.status === 501
                || r.status === 401 || r.status === 0) {
                try { gpioAck(0, ""); gpioOff(); } catch (e) { }
                gpioPoll = null;
                console.log("[moy] gpio off: host stopped answering ("
                            + r.status + ")");
                return null;
            }
            try { gpioAck(r.status === 200 ? 1 : 0, r.text); } catch (e) { }
        })
        .catch(() => { try { gpioAck(0, ""); } catch (e) { } })
        .finally(() => { gpioBusy = false; });
}

// THE TERMINAL on a board-served page is a face of the board's shell
// (web_boot's term_*, native/moy_sh/moy_sh_link.h): one WebSocket to the
// board's GET /term (native/moy_tty), opened when the Terminal asks and
// closed when it lets go. The upgrade is a sealed request of the page's
// session and every frame after it is sealed (moy_seal.h: 'k' keys and 's'
// the size up, the face's bytes down). Its bytes and its fate queue here in
// arrival order and are handed to the VM between steps, never inside one. A
// socket that fails before it opens says nothing of why, so the same route
// without the upgrade is asked: 401 this browser refused, a wait, 404 no
// shell here, and an answer (a board that restarted, its 401 having signed
// this page in again) opens it again.
const TERM = { OPEN: 2, ENDED: 3, LOST: 4, UNREACHABLE: 5, REFUSED: 6, WAIT: 7, BUSY: 8, NONE: 9,
               TAKEN: 10, LOW: 11 };
let termPoll = null, termFeed = null, termState = null;
let termWs = null, termSealed = false;
let termSize = null;             // the grid's size taken while no socket was open, sent at its open
const termQ = [];
function termB64(u8) {
    let s = "";
    for (let i = 0; i < u8.length; i += 0x8000) {
        s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
    }
    return btoa(s);
}
let termGen = 0;                 // one a termOpen or termClose: a retry's own open is the last
function termClose() {
    termGen++;
    const ws = termWs;
    termWs = null;
    if (ws) { try { ws.close(1000); } catch (e) { } }
}
async function termWhy() {
    try {
        const r = await sealed("GET", "/term?probe=1");
        if (r.wait >= 0) return [TERM.WAIT, r.wait];
        if (r.status === 401 || r.status === 0) return [TERM.REFUSED, 0];
        if (r.status === 404) return [TERM.NONE, 0];
        if (r.status === 200) return [TERM.OPEN, 0];
    } catch (e) { }
    return [TERM.UNREACHABLE, 0];
}
// One frame up: `kind` 'k' (keys) or 's' (the size), sealed on a signed-in
// page; the open host's plain messages otherwise.
function termSend(ws, kind, u8) {
    if (!termSealed) {
        ws.send(kind === "s" ? utf8d.decode(u8) : u8);
        return;
    }
    const raw = new Uint8Array(u8.length + 1);
    raw[0] = kind.charCodeAt(0);
    raw.set(u8, 1);
    const n = sw().up(0, swPut(raw));
    if (n > 0) ws.send(swGet(n));
}
// A shell another page just gave up (moy_wa_take: its bridge lets go at its
// next turn) answers 1013 "busy" for that moment: the open is asked again,
// TERM_BUSY_TRIES times TERM_BUSY_MS apart, before the Terminal says busy.
const TERM_BUSY_TRIES = 4, TERM_BUSY_MS = 300;
async function termOpen(cols, rows, tries = 0) {
    termClose();
    const gen = termGen;
    const path = "/term?cols=" + cols + "&rows=" + rows;
    let target = path;
    termSealed = false;
    if (!(await signIn())) {
        const a = authNeed || { ms: -1 };
        termQ.push({ s: a.ms >= 0 ? TERM.WAIT : a.gone ? TERM.UNREACHABLE : TERM.REFUSED,
                     n: a.ms >= 0 ? a.ms : 0 });
        return;
    }
    if (!authOpen) {
        const C = sw();
        if (swCall((m, p) => C.seal(m, p, 0), "GET", path) < 0) {
            termQ.push({ s: TERM.REFUSED, n: 0 });
            return;
        }
        target = C.M.UTF8ToString(C.target());
        C.ws(0, C.seq());
        termSealed = true;
    }
    const u = new URL(target.slice(1), BASE);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    let ws;
    try { ws = new WebSocket(u.href, "moy.sh"); } catch (e) {
        termQ.push({ s: TERM.UNREACHABLE, n: 0 });
        return;
    }
    ws.binaryType = "arraybuffer";
    let opened = false;
    termWs = ws;
    ws.onopen = () => {
        if (termWs !== ws) return;
        opened = true;
        if (termSize) {
            termSend(ws, "s", utf8.encode(JSON.stringify({ size: termSize })));
            termSize = null;
        }
        termQ.push({ s: TERM.OPEN, n: 0 });
    };
    ws.onmessage = (m) => {
        if (termWs !== ws || typeof m.data === "string") return;
        let u8 = new Uint8Array(m.data);
        if (termSealed) {
            const n = sw().down(0, swPut(u8));
            if (n < 0) {                 // a frame that does not open: the session is over
                termWs = null;
                try { ws.close(1000); } catch (e) { }
                termQ.push({ s: TERM.LOST, n: 0 });
                return;
            }
            u8 = swGet(n);
        }
        termQ.push({ d: termB64(u8) });
    };
    ws.onclose = (c) => {
        if (termWs !== ws) return;
        termWs = null;
        const exit = /^exit (-?\d+)$/.exec(c.reason || "");
        if (c.code === 1000 && exit) termQ.push({ s: TERM.ENDED, n: +exit[1] });
        else if (c.code === 1013 && !opened && tries + 1 < TERM_BUSY_TRIES) {
            setTimeout(() => { if (termGen === gen) termOpen(cols, rows, tries + 1); }, TERM_BUSY_MS);
        } else if (c.code === 1013) termQ.push({ s: TERM.BUSY, n: 0 });
        else if (c.code === 1008 && c.reason === "revoked") termQ.push({ s: TERM.REFUSED, n: 0 });
        else if (c.code === 4001) termQ.push({ s: TERM.TAKEN, n: 0 });
        else if (opened) termQ.push({ s: TERM.LOST, n: 0 });
        else termWhy().then(([st, n]) => {
            if (termGen !== gen) return;
            if (st !== TERM.OPEN) termQ.push({ s: st, n: n });
            else if (tries + 1 < TERM_BUSY_TRIES) termOpen(cols, rows, tries + 1);
            else termQ.push({ s: TERM.UNREACHABLE, n: 0 });
        });
    };
}
// ...and where the board's live socket carries its shell (the probe's
// "term", native/moy_tty/moy_tty_live.c), the Terminal's face is that
// socket's 't' channel and no /term is asked: 'O' with the grid's size opens
// it, 'k' keys and 's' sizes go up, 'C' closes it; the board answers 'A' (open),
// 'B' (another transport's face, or no memory), 'D' the face's bytes and 'X'
// its exit status. The socket's end ends the face: LOST, TAKEN by another
// session's page, REFUSED when its session ended. A face asked for before the
// socket is open is opened when it is.
let liveTerm = false;
let termLive = null;             // {cols, rows, opened, tries} while the Terminal holds the face
function u16s(a, b) { return new Uint8Array([a & 255, a >> 8, b & 255, b >> 8]); }
function termLiveSay(kind, u8) {
    const ws = liveWs;
    if (!liveUpNow()) return false;
    const b = new Uint8Array(2 + u8.length);
    b[0] = 0x74;
    b[1] = kind.charCodeAt(0);
    b.set(u8, 2);
    liveSend(ws, b);
    LIVE.up++;
    return true;
}
function termLiveOpen(cols, rows, tries = 0) {
    termLive = { cols: cols, rows: rows, opened: false, tries: tries };
    termLiveSay("O", u16s(cols, rows));     // or at the socket's open
}
function termLiveClose() {
    if (termLive) termLiveSay("C", new Uint8Array(0));
    termLive = null;
}
function termLiveLost(st) {
    if (!termLive || !termLive.opened) return;
    termLive = null;
    termQ.push({ s: st, n: 0 });
}
function termLiveIn(u8) {
    const t = termLive;
    if (!t) return;
    const k = u8[1];
    if (k === 0x44) termQ.push({ d: termB64(u8.subarray(2)) });                        // D
    else if (k === 0x41) {                                                             // A
        t.opened = true;
        if (termSize) {
            termLiveSay("s", u16s(termSize[0], termSize[1]));
            termSize = null;
        }
        termQ.push({ s: TERM.OPEN, n: 0 });
    } else if (k === 0x58 && u8.length >= 6) {                                         // X
        termLive = null;
        termQ.push({ s: TERM.ENDED, n: new DataView(u8.buffer, u8.byteOffset + 2, 4).getInt32(0, true) });
    } else if (k === 0x42) {                                                           // B
        if (u8[2] === 2) {              // too little memory behind the secure door
            termLive = null;
            termQ.push({ s: TERM.LOW, n: 0 });
        } else if (u8[2] === 0 && t.tries + 1 < TERM_BUSY_TRIES) {
            setTimeout(() => { if (termLive === t) termLiveOpen(t.cols, t.rows, t.tries + 1); },
                       TERM_BUSY_MS);
        } else {
            termLive = null;
            termQ.push({ s: TERM.BUSY, n: 0 });
        }
    }
}

function termPump() {
    if (!termPoll) return;
    let j = "";
    try { j = termPoll(); } catch (e) { return; }
    if (j && liveTerm) {
        const d = JSON.parse(j);
        if (d.want === 2) termLiveClose();
        if (d.want === 1) termLiveOpen(d.cols, d.rows);
        if (d.size) termSize = d.size;
        if (termLive && termLive.opened) {
            if (termSize) termLiveSay("s", u16s(termSize[0], termSize[1]));
            termSize = null;
            if (d.out) termLiveSay("k", new Uint8Array(d.out));
        }
    } else if (j) {
        const d = JSON.parse(j);
        if (d.want === 2) termClose();
        if (d.want === 1) termOpen(d.cols, d.rows);
        if (d.size) termSize = d.size;
        if (termWs && termWs.readyState === 1) {
            if (termSize) termSend(termWs, "s", utf8.encode(JSON.stringify({ size: termSize })));
            termSize = null;
            if (d.out) termSend(termWs, "k", new Uint8Array(d.out));
        }
    }
    while (termQ.length) {
        const q = termQ.shift();
        try { if (q.d !== undefined) termFeed(q.d); else termState(q.s, q.n); } catch (e) { }
    }
}

// THE LIVE SOCKET (#256; native/moy_net/moy_live.h is the wire) on a page
// whose board relays its radio or a device: one WebSocket to GET /live,
// sealed as the terminal's is (seal slot 1), its frames' first byte their
// channel. A page holding a session opens it sealed under that session; one
// without opens it in the clear and signs in on it (liveAuth), and once the
// board's proof checks says 'c' 'S' and seals it (liveSealNow): nothing but
// the sign-in and the beat goes on it before (liveUp). The worker opens it
// at boot, keeps it beating, reopens a dropped one after LIVE_RETRY_MS
// (saying so while it is down), and moves the link channel ('n'), the device
// channel ('d') and the apps' messages ('m') between the socket and the VM
// between frames (web_boot's live_*), never inside one: the console runs a
// console's match over it (native/moy_net/moy_link_web.c), its relayed
// devices' handles (moy_dev_web.c) and its windows' messages to their
// services on the board (moy_svc_web.c). Every
// beat is an echo ('c' 'e', answered 'E'), the page's round trip to its
// board, which a harness reads in `__moyState().live`.
const LIVE_BEAT_MS = 1000, LIVE_LOST_MS = 3000;
const LIVE_RETRY_MS = [250, 500, 1000, 2000, 5000];
let livePump = null, liveFeed = null, liveState = null, liveOn = false;
let liveWs = null, liveSealed = false, liveRetry = 0, liveHidden = 0, liveWasHidden = 0;
let liveHeard = 0, liveSaid = 0;
// A sign-in wants the next socket in the clear (liveAuth); the socket was
// up and went (the page says so until it is back).
let liveClear = false, liveDown = false, liveAuthing = 0;
const liveQ = [];
// The socket's counters, in the page's state: `held` the sockets the board's
// bridge took, each counted at its first sealed frame down once it is up
// (the sign-in's frames are in the clear, and a socket handed to a bridge
// still serving another page hears nothing until that page's ends).
const LIVE = { opens: 0, drops: 0, held: 0, up: 0, down: 0, reqs: 0, rtt: [],
               why: "" };                       // its last close: code and reason
function liveSend(ws, pl) {
    if (!liveSealed) { ws.send(pl); return; }
    const n = sw().up(1, swPut(pl));
    if (n > 0) ws.send(swGet(n));
}
// THE REQUESTS (moy_live.c's; the worker's one wrapper for its board): a
// board whose probe names "req" (the most plaintext a piece up carries)
// answers its sign-in and its sealed routes on its live socket alone (over
// HTTP it refuses them 410), so every sealed request (`sealed`) goes on it,
// sealed as a sealed route's, the socket's seal around it: 'r' 'Q' id len
// and the request's first piece, 'B' id and the rest, "METHOD TARGET\n" and
// the body; its answer comes back 'A' (the status, the type, the body's
// first bytes), 'D's (the body's next) and 'Z' (its last), or one 'W' (the
// head and the whole body), made into the Response a fetch would have
// given. One request is on the socket at a time, as the board serves one
// connection at a time. A request waits LIVE_UP_MS for the socket to be up
// (opening it), and one the socket lost (it closed, or no byte of its
// answer came for LIVE_REQ_MS) is asked again on the next socket (`sealed`,
// sealed anew) for LIVE_DOWN_MS. A board without the channel (a console) is
// asked over HTTP.
const LIVE_REQ_MS = 15000, LIVE_UP_MS = 10000, LIVE_DOWN_MS = 60000;
let reqPiece = 0, reqId = 0, reqNow = null, reqChain = Promise.resolve();
function liveFailed(why) {
    const e = new Error("live socket: " + why);
    e.live = true;
    return e;
}
function reqEnd(err) {
    const r = reqNow;
    if (!r) return;
    reqNow = null;
    clearTimeout(r.timer);
    if (err) { r.no(err); return; }
    if (r.status < 200 || r.status > 599) { r.no(liveFailed("answer")); return; }
    let n = 0;
    for (const p of r.parts) n += p.length;
    const b = new Uint8Array(n);
    n = 0;
    for (const p of r.parts) { b.set(p, n); n += p.length; }
    const none = r.status === 204 || r.status === 304;
    LIVE.reqs++;
    r.ok(new Response(none ? null : b, { status: r.status,
                                         headers: { "Content-Type": r.ctype } }));
}
function reqTimer(r) {
    clearTimeout(r.timer);
    r.timer = setTimeout(() => { if (reqNow === r) reqEnd(liveFailed("timeout")); }, LIVE_REQ_MS);
}
// An 'r' message down: the asked request's answer, a piece at a time.
function liveAnswer(u8) {
    const r = reqNow;
    if (!r || u8.length < 4 || (u8[2] | (u8[3] << 8)) !== r.id) return;
    reqTimer(r);
    const k = u8[1];
    let at = 4;
    if (k === 0x41 || k === 0x57) {             // 'A' or 'W': the head, then bytes
        if (u8.length < 7 || u8.length < 7 + u8[6]) return;
        r.status = u8[4] | (u8[5] << 8);
        r.ctype = utf8d.decode(u8.subarray(7, 7 + u8[6]));
        at = 7 + u8[6];
    } else if (k !== 0x44 && k !== 0x5a) return;
    if (u8.length > at) r.parts.push(u8.slice(at));
    if (k === 0x5a || k === 0x57) reqEnd(null);
}
function liveRequest(method, target, body) {
    const run = () => new Promise((ok, no) => {
        const ws = liveWs;
        if (!ws || ws.readyState !== 1) { no(liveFailed("shut")); return; }
        const id = reqId = (reqId + 1) & 0xffff;
        const head = utf8.encode(method + " " + target + "\n");
        const req = new Uint8Array(head.length + (body ? body.length : 0));
        req.set(head);
        if (body) req.set(body, head.length);
        reqNow = { id, ok, no, status: 0, ctype: "", parts: [], timer: 0 };
        reqTimer(reqNow);
        for (let at = 0, first = true; first || at < req.length; first = false) {
            const k = first ? 8 : 4, take = Math.min(reqPiece - k, req.length - at);
            const pl = new Uint8Array(k + take);
            pl[0] = 0x72; pl[1] = first ? 0x51 : 0x42; pl[2] = id & 255; pl[3] = id >> 8;
            if (first) new DataView(pl.buffer).setUint32(4, req.length, true);
            pl.set(req.subarray(at, at + take), k);
            liveSend(ws, pl);
            at += take;
        }
    });
    const p = reqChain.then(run, run);
    reqChain = p.catch(() => { });
    return p;
}
// Whether the socket is up: open, and sealed (or the open host's).
function liveUpNow() {
    const ws = liveWs;
    return !!ws && ws.readyState === 1 && ws.up === true;
}
// Whether the socket is ready within LIVE_UP_MS, opened if it is not: up
// for a request, or open in the clear for a sign-in (`clear`). A request
// finds a socket in the clear with no sign-in to seal it: false at once.
async function liveWait(clear) {
    for (const end = performance.now() + LIVE_UP_MS; performance.now() < end;) {
        if (taken || !liveOn) return false;
        const ws = liveWs;
        if (!ws) liveOpen();
        else if (ws.readyState === 1) {
            if (clear ? !liveSealed : ws.up) return true;
            if (!clear && !signedIn && !authOpen) return false;
        }
        await new Promise((ok) => setTimeout(ok, 50));
    }
    return false;
}
// A board request: on the live socket where the board takes them, else
// HTTP. Throws an Error with `live` when the socket lost it.
async function boardFetch(method, target, body) {
    if (reqPiece) return liveRequest(method, target, body);
    return fetch(target.slice(1), body ? { method, body } : { method });
}
// THE SIGN-IN ON THE LIVE SOCKET (moy_live.c's header, THE SIGN-IN): one
// exchange as a request to POST /auth on the socket in the clear, a sealed
// one let go first (the sign-in makes a new session): {r, live}.
async function liveAuth(text) {
    if (liveWs && liveSealed) liveDrop(liveWs, "sign-in", true);
    if (!liveWs) liveClear = true;
    liveAuthing++;
    try {
        if (!(await liveWait(true))) throw liveFailed("down");
        const ws = liveWs;
        return { r: await liveRequest("POST", "/auth", utf8.encode(text)), live: ws };
    } finally { liveAuthing--; }
}
// The answer that made a session was the board's last frame in the clear,
// and the board's proof checked (finish): the page's last one, and the
// socket sealed under the session (seq 0) from the next frame each way.
function liveSealNow(ws) {
    if (liveWs !== ws || ws.readyState !== 1 || liveSealed) return;
    const had = (liveSid.match(/../g) || []).map((h) => parseInt(h, 16));
    ws.send(new Uint8Array([0x63, 0x53, ...had]));
    sw().ws(1, 0);
    liveSealed = true;
    liveUp(ws);
}
// A pairing that made no session leaves the socket in the clear while the
// page still holds its session: let it go, so the next opens sealed.
function liveAuthDone() {
    if (reqPiece && liveWs && !liveSealed && !authOpen && signedIn) liveDrop(liveWs, "resume", true);
}
// The socket up: its channels' state to the VM, the Terminal's face asked
// again, and the page told it is back.
function liveUp(ws) {
    if (ws.up) return;
    ws.up = true;
    liveQ.push({ s: 1 });
    if (termLive) termLiveSay("O", u16s(termLive.cols, termLive.rows));
    if (liveDown) { liveDown = false; say("live"); }
}
// A socket that was up went: the page says so until the next is (liveUp).
function liveGone(ws) {
    if (!ws.up || taken) return;
    liveDown = true;
    say("the console's connection dropped -- reconnecting...");
}
// The socket's beat and its silence: each frame's (liveStep), and before
// the console's frames run, its boot's (liveOpen), which minds no silence:
// the VM's start holds this thread for seconds at a time, and a board gone
// meanwhile ends the request in flight (LIVE_REQ_MS) or closes the socket.
// The silence is counted only while this thread listens: a frame that held
// it (a cart's launch, a slow phone's frame) left what the board said
// meanwhile queued unread, so after such a stall the count starts again.
let liveBootBeat = 0, liveBeatAt = 0;
function liveBeat(ws, booting) {
    const now = performance.now();
    if (now - liveBeatAt > LIVE_BEAT_MS) liveHeard = Math.max(liveHeard, now);
    liveBeatAt = now;
    if (!booting && now - liveHeard > LIVE_LOST_MS) { liveDrop(ws, "silent"); return; }
    if (now - liveSaid >= LIVE_BEAT_MS) {
        liveSaid = now;
        const e = new Uint8Array(10);
        e[0] = 0x63; e[1] = 0x65;
        e.set(new Uint8Array(new Float64Array([now]).buffer), 2);
        liveSend(ws, e);
    }
}

function liveLater() {
    if (!liveOn) return;
    const ms = LIVE_RETRY_MS[Math.min(liveRetry++, LIVE_RETRY_MS.length - 1)];
    setTimeout(liveOpen, ms);
}
// The socket let go: `quiet` when the page did it to sign in again. It
// opens another, so it closes this one saying so (MOY_LIVE_AGAIN,
// native/moy_net/moy_live.h): the board then keeps the page's goodbye to
// itself, which it says for a page whose socket just closes (its tab gone).
const LIVE_AGAIN = 4000;
function liveDrop(ws, why, quiet) {
    if (liveWs !== ws) return;
    liveWs = null;
    try { ws.close(LIVE_AGAIN); } catch (e) { }
    reqEnd(liveFailed("dropped"));
    LIVE.drops++;
    if (ws.up) liveQ.push({ s: 0, why: why });
    termLiveLost(TERM.LOST);
    if (!quiet) liveGone(ws);
    liveLater();
}
// The socket opened: sealed under the page's session where it holds one
// (and no sign-in wants it in the clear), else in the clear, where the page
// signs in.
function liveOpen() {
    if (liveWs || !liveOn || taken) return;
    let target = "/live";
    liveSealed = false;
    // a session the board never gave the socket to resumes nothing: the page
    // signs in anew, naming the one it had
    const resume = signedIn && !authOpen && !liveClear && (!liveSid || liveSid === mySid);
    liveClear = false;
    if (resume) {
        const C = sw();
        if (swCall((m, p) => C.seal(m, p, 0), "GET", target) < 0) { liveLater(); return; }
        target = C.M.UTF8ToString(C.target());
        C.ws(1, C.seq());
        liveSealed = true;
    }
    const u = new URL(target.slice(1), BASE);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    let ws;
    try { ws = new WebSocket(u.href, "moy.live"); } catch (e) { liveLater(); return; }
    ws.binaryType = "arraybuffer";
    liveWs = ws;
    let opened = false;
    ws.onopen = () => {
        if (liveWs !== ws) return;
        opened = true;
        liveRetry = 0;
        LIVE.opens++;
        liveHeard = liveSaid = performance.now();
        if (liveSealed || authOpen) liveUp(ws);
        else {
            // in the clear: the page signs in on it, anew unless a sign-in
            // opened it for itself
            if (!liveAuthing) signedIn = false;
            signIn();
        }
        if (!livePump && !liveBootBeat) {
            liveBootBeat = setInterval(() => {
                if (livePump || !liveWs) { clearInterval(liveBootBeat); liveBootBeat = 0; return; }
                if (liveWs.readyState === 1) liveBeat(liveWs, true);
            }, LIVE_BEAT_MS / 4);
        }
    };
    ws.onmessage = (m) => {
        if (liveWs !== ws || typeof m.data === "string") return;
        let u8 = new Uint8Array(m.data);
        if (liveSealed) {
            const n = sw().down(1, swPut(u8));
            if (n < 0) { liveDrop(ws, "seal"); return; }
            u8 = swGet(n);
            if (ws.up && !ws.held) { ws.held = true; LIVE.held++; liveSid = mySid; }
        }
        liveHeard = performance.now();
        LIVE.down++;
        if (u8[0] === 0x6e || u8[0] === 0x64 || u8[0] === 0x6d) liveQ.push({ d: u8 });
        else if (u8[0] === 0x74) termLiveIn(u8);
        else if (u8[0] === 0x72) liveAnswer(u8);
        else if (u8[0] === 0x63 && u8[1] === 0x48) liveHinted(u8.subarray(2));
        else if (u8[0] === 0x63 && u8[1] === 0x45 && u8.length === 10) {
            const t = new Float64Array(u8.slice(2).buffer)[0];
            LIVE.rtt.push(performance.now() - t);
            if (LIVE.rtt.length > 512) LIVE.rtt.shift();
        }
    };
    ws.onclose = (c) => {
        if (liveWs !== ws) return;
        liveWs = null;
        reqEnd(liveFailed("closed"));
        LIVE.drops++;
        LIVE.why = c.code + (c.reason ? " " + c.reason : "");
        console.log("[moy] live socket closed: " + LIVE.why);
        // a sealed upgrade refused: the board forgot the session (it
        // restarted), so the next socket signs in
        if (!opened && resume) signedIn = false;
        if (ws.up) liveQ.push({ s: 0, why: c.code + (c.reason ? " " + c.reason : "") });
        termLiveLost(c.code === 4001 ? TERM.TAKEN : c.code === 1008 && c.reason === "revoked"
                     ? TERM.REFUSED : TERM.LOST);
        if (c.code === 4001) takenAway();
        else { liveGone(ws); liveLater(); }
    };
}
function liveFeedAll(parts) {
    if (!parts.length) return;
    let n = 0;
    for (const p of parts) n += 2 + p.length;
    const b = new Uint8Array(n);
    let at = 0;
    for (const p of parts) {
        b[at] = p.length & 255; b[at + 1] = p.length >> 8;
        b.set(p, at + 2);
        at += 2 + p.length;
    }
    try { liveFeed(termB64(b)); } catch (e) { }
}
// What the socket brought since the last frame, into the VM before the
// frame runs: the match drains the link before it decides whether its tick
// can advance (runtime/run/player.py, the pre-tick drain), so a peer's input
// fed after the frame would wait a whole frame more.
function liveIn() {
    if (!livePump) return;
    let parts = [];
    while (liveQ.length) {
        const q = liveQ.shift();
        if (q.d) { parts.push(q.d); continue; }
        liveFeedAll(parts);
        parts = [];
        try { liveState(q.s, q.why || ""); } catch (e) { }
    }
    liveFeedAll(parts);
}
// ...and after it, the link's poll and what the frame queued for the board.
function liveStep(gap) {
    if (!livePump) return;
    let out = "";
    try { out = livePump(Math.round(gap), liveHidden || liveWasHidden); } catch (e) { return; }
    if (!liveHidden) liveWasHidden = 0;
    const ws = liveWs;
    if (!ws || ws.readyState !== 1) return;
    if (out && ws.up) {
        const b = Uint8Array.from(atob(out), (c) => c.charCodeAt(0));
        for (let at = 0; at + 2 <= b.length;) {
            const n = b[at] | (b[at + 1] << 8);
            liveSend(ws, b.slice(at + 2, at + 2 + n));
            LIVE.up++;
            at += 2 + n;
        }
    }
    liveBeat(ws, false);
}

// MODE 1 delivery: the batch the sweep just built, applied into OPFS.
// Per-op failures are LOGGED and still ack true, exactly as the board path
// treats a 200 carrying `err` entries -- a malformed op is poison that would
// otherwise replay forever. Only a store-level failure requeues.
async function pumpLocal(body) {
    const t0 = performance.now();
    try {
        const ops = JSON.parse(body).ops || [];
        // Into the OPFS store of the root the VM took the batch from -- so a
        // files batch persists drawings and a carts batch persists carts,
        // from the one pump.
        const rootId = syncRoot();
        const s = opfsStores[rootId];
        if (!s) {                            // no store for this root: nothing to
            try { syncAck(1); } catch (e) { }  // keep; ack so it does not requeue
            return;
        }
        const r = await opfsSerial(() => store.applyOps(s, ops));
        if (r.errors.length)
            console.log("[moy] persist: " + r.errors.length + " op(s) refused, first "
                + JSON.stringify(r.errors[0]));
        persistFails = 0;
        persistBatches++;
        try { syncAck(1, JSON.stringify({ ok: r.applied, err: r.errors })); } catch (e) { }
        sitePersist(rootId + " " + ops.length + " ops in "
                    + (performance.now() - t0).toFixed(1) + "ms");
    } catch (e) {
        // Quota, or the browser evicted the store under us. Requeue; after a
        // few consecutive failures stop pretending, once, and tell the page --
        // #193's requirement is that this is never silent.
        try { syncAck(0); } catch (e2) { }
        persistFails++;
        console.log("[moy] persist: apply failed -- " + e);
        if (persistFails >= PERSIST_GIVE_UP && !persistSaid) {
            persistSaid = true;
            for (const id in opfsStores) opfsStores[id] = null;
            persist("none", "this browser stopped saving (storage full?): export your cart");
        }
    } finally {
        syncBusy = false;
    }
}

// The files the sweep found changed that no batch carries (a ROM moved or
// renamed in Files, a recording, whatever is big), written into their store by
// their bytes; the old name of one goes once the VM hears that the new one is
// there (syncLanded), and stays where it could not be. A big one then
// leaves the VFS its name alone, once nothing has it open. One the browser has
// no room for is said once and stays in this tab.
const keptLate = new Set();              // the big ones open or changed meanwhile
function keptPump() {
    let doc = "";
    try { doc = syncKept(); }
    catch (e) { console.log("[moy] persist: " + e); return; }
    const files = doc ? JSON.parse(doc).files || [] : [];
    for (const rel of new Set([...files, ...keptLate])) opfsSerial(() => keepOne(rel));
    keptLate.clear();
}

async function keepOne(rel) {
    const s = opfsStores.files;
    if (!s) return;
    const t0 = performance.now();
    const n = bigs.node(rel);
    if (!n) return;                      // gone again: the sweep finds it
    if (n.file) { syncLanded("files", rel, 1); return; }     // the storage has it: bigPump's
    const size = n.usedBytes, big = isBig(rel, size), was = n.mtime;
    if (big && bigs.open(n)) { keptLate.add(rel); return; }
    try {
        const land = await store.keepFile(s, rel, new Blob([n.contents.subarray(0, size)]));
        if (!land) { syncLanded("files", rel, 0); return; }
        await still(async () => {
            await clearPlace(s, rel);
            const f = await land();
            // Gone meanwhile, it is the sweep's to delete, once what it became
            // is kept: it has not landed.
            if (bigs.node(rel)) syncLanded("files", rel, 1);
            if (bigs.at(n) !== rel) return;
            if (n.mtime !== was || n.usedBytes !== size) keptLate.add(rel);
            else if (big && !bigs.open(n)) bigs.leave(n, rel, f);
            else if (big) keptLate.add(rel);
        });
        persistBatches++;
        sitePersist("files kept " + rel + " in " + (performance.now() - t0).toFixed(1) + "ms");
    } catch (e) {
        syncLanded("files", rel, 0);
        console.log("[moy] persist: " + rel + " not kept -- " + e);
        self.postMessage({ t: "imported", ok: false,
            s: "this browser could not keep " + rel.slice(rel.lastIndexOf("/") + 1) });
    }
}

// The frame loop held over `fn`: no step runs while a File is between two
// paths.
let stillN = 0;
async function still(fn) {
    stillN++;
    try { return await fn(); } finally { stillN--; }
}

// The big files the VFS copied, moved or let go since the last sweep, in the
// store: the copies first, while the File each is made from is there.
function bigPump() {
    for (const [n, place] of bigs.held)
        if (place === null) opfsSerial(() => bigCopied(n));
    for (const [n, place] of bigs.held)
        if (place !== null && bigs.at(n) !== place) opfsSerial(() => still(() => bigMoved(n)));
}

async function bigCopied(n) {
    const s = opfsStores.files, at = bigs.at(n);
    if (!s || bigs.held.get(n) !== null) return;
    if (!n.file || !at || !mayPlace(at)) { bigs.held.delete(n); return; }
    try {
        const land = await store.keepFile(s, at, n.file);
        await still(async () => {
            await clearPlace(s, at);
            const f = await land();
            if (n.file) n.file = f;
            bigs.held.set(n, at);        // where it went meanwhile is bigMoved's
        });
    } catch (e) {
        console.log("[moy] persist: " + at + " not copied -- " + e);
        bigs.held.delete(n);
        if (bigs.at(n) !== null) mp.FS.unlink(mp.FS.getPath(n));
        self.postMessage({ t: "imported", ok: false,
            s: "this browser could not copy to " + at.slice(at.lastIndexOf("/") + 1) });
    }
}

async function bigMoved(n) {
    const s = opfsStores.files, place = bigs.held.get(n), at = bigs.at(n);
    if (!s || place === undefined || place === null || at === place) return;
    if (at === "") {                     // out of the files: that root's to keep
        try { bigs.warm(n); } catch (e) { return; }
    }
    if (!n.file || at === null) {
        // Gone, or written over: the store's copy goes, unless a file the
        // sweep keeps stands there now.
        if (bigs.open(n) && n.file) return;
        bigs.held.delete(n);
        if (typeof place !== "string" || !bigs.node(place)) await store.removeFile(s, place);
        return;
    }
    if (!mayPlace(at)) return;       // a name the store does not take: it keeps the old one
    try {
        await clearPlace(s, at);
        const got = await store.moveFile(s, place, at);
        n.file = got.file;
        bigs.held.set(n, at);
    } catch (e) {
        console.log("[moy] persist: " + place + " not moved to " + at + " -- " + e);
        // another tab took it: no later sweep finds it either
        if (e && e.name === "NotFoundError") bigs.held.delete(n);
    }
}

// Whether a node's bytes stand at `rel` of the store.
function placed(rel) {
    for (const [n, place] of bigs.held) if (place === rel) return n;
    return null;
}

// `rel` of the store free for other bytes: a node whose bytes stand there and
// that the VFS has elsewhere (two files that swapped names), or that is gone and
// still read, is parked until its own turn.
async function clearPlace(s, rel) {
    const n = placed(rel);
    if (!n || bigs.at(n) === rel) return;
    if (!n.file || (bigs.at(n) === null && !bigs.open(n))) { bigs.held.delete(n); return; }
    const got = await store.moveFile(s, rel, null);
    n.file = got.file;
    bigs.held.set(n, got.at);
}

function cartsPump() {
    if (!cartsPoll) return;
    const now = performance.now();
    if (!cartsLive.size && now - lastCartsAt < CARTS_IDLE_MS) return;
    lastCartsAt = now;
    let jobs = "";
    try { jobs = cartsPoll(); } catch (e) { return; }
    if (!jobs) return;
    for (const j of JSON.parse(jobs)) {
        if (j.op === "get") cartsGet(j);
        else if (j.op === "mget") mediaGet(j);
        else if (j.op === "drop") cartsDrop(j.id);
        else if (j.op === "keep") cartsKeep(j);
        else if (j.op === "record") cartsRecord(j);
        else if (j.op === "wput") writtenKeep(j);
        else if (j.op === "wdel") writtenDrop(j);
        else if (j.op === "official") cartsOfficial(j);
        else if (j.op === "refold") cartsRefold(j);
        else if (j.op === "pick") {
            cartsLive.set(j.id, { pick: true, path: j.path });
            self.postMessage({ t: "pick", id: j.id, name: j.name, size: j.size, host: j.host });
        } else if (j.op === "unpick") {
            cartsDrop(j.id);
            self.postMessage({ t: "unpick", id: j.id });
        }
    }
}

async function cartsGet(j) {
    const path = j.path;
    mkdirs(dirOf(path));
    mp.FS.writeFile(path, new Uint8Array(0));
    const live = { ac: new AbortController(), stream: null, path };
    cartsLive.set(j.id, live);
    const mine = () => cartsLive.get(j.id) === live;
    let r;
    try {
        // no-cache: revalidate, so CHECK reads the shelf as it is now. A
        // range (part of a release asset, cart_index's ranged read) is one
        // `bytes=a-b`, which a page may send any host without a preflight.
        const opt = { signal: live.ac.signal, cache: "no-cache" };
        if (j.range) opt.headers = { Range: "bytes=" + j.range[0] + "-" + j.range[1] };
        r = await fetch(j.url, opt);
    } catch (e) {
        // CORS and no network look the same from here, and both mean this
        // page cannot read that host: status 0.
        if (mine()) cartsSay({ id: j.id, status: 0, error: whyOf(e) });
        return;
    }
    if (!mine()) return;
    cartsSay({ id: j.id, status: r.status });
    if ((r.status !== 200 && r.status !== 206) || !r.body) {
        try { live.ac.abort(); } catch (e) { }
        return;
    }
    try {
        const reader = r.body.getReader();
        live.stream = mp.FS.open(path, "w");
        for (;;) {
            const { done, value } = await reader.read();
            if (!mine()) return;
            if (done) break;
            mp.FS.write(live.stream, value, 0, value.length);
        }
        mp.FS.close(live.stream);
        live.stream = null;
        cartsSay({ id: j.id, end: 1 });
    } catch (e) {
        if (mine()) cartsSay({ id: j.id, error: whyOf(e) });
    }
}

// Get Carts on a page a console that answers /official serves (carts_link.BoardCarts):
// its sealed /official asked, a POST of `body` or a GET, the answer's text in
// the job's spool.
async function cartsOfficial(j) {
    const live = { path: j.path };
    cartsLive.set(j.id, live);
    const mine = () => cartsLive.get(j.id) === live;
    let r;
    try {
        r = j.body == null ? await sealed("GET", "/official")
                           : await sealed("POST", "/official", j.body);
    } catch (e) {
        if (mine()) cartsSay({ id: j.id, status: 0, error: whyOf(e) });
        return;
    }
    if (!mine()) return;
    mkdirs(dirOf(j.path));
    mp.FS.writeFile(j.path, r.clear ? "" : (r.text || ""));
    cartsSay({ id: j.id, status: r.status });
    cartsSay({ id: j.id, end: 1 });
}

// ...and the cart that console installed, brought over this page's copy: its
// carts pulled again and the one folder replaced, in one turn of this
// thread, so the console's sweep never sees it half written; the VM adopts
// it on the answer.
async function cartsRefold(j) {
    let r;
    try {
        r = await sealed("GET", "/" + store.rootById("carts").endpoint);
    } catch (e) {
        r = { status: 0 };
    }
    const doc = r.status === 200 ? sealedJson(r) : null;
    if (!doc) {
        cartsSay({ id: j.id, error: "the console did not send its carts (" + r.status + ")" });
        return;
    }
    rmTree(j.root + "/" + j.folder);
    writePull(store.rootById("carts"), doc, j.folder + "/");
    cartsSay({ id: j.id, kept: 1 });
}

function rmTree(p) {
    let names;
    try { names = mp.FS.readdir(p); } catch (e) { return; }
    for (const n of names) {
        if (n === "." || n === "..") continue;
        const c = p + "/" + n;
        if (mp.FS.isDir(mp.FS.stat(c).mode)) rmTree(c);
        else mp.FS.unlink(c);
    }
    mp.FS.rmdir(p);
}

// The console let an answer (or a question to the player) go: stop it, and
// take its spool or its picked file with it.
function cartsDrop(id) {
    const live = cartsLive.get(id);
    cartsLive.delete(id);
    if (!live) return;
    if (live.ac) { try { live.ac.abort(); } catch (e) { } }
    if (live.stream) { try { mp.FS.close(live.stream); } catch (e) { } }
    if (live.segs !== undefined) {
        for (let k = 0; k <= live.segs; k++) {
            try { mp.FS.unlink(live.spool + "." + k); } catch (e) { }
        }
        return;
    }
    try { mp.FS.unlink(live.path); } catch (e) { }
}

// -- Music's bytes (media_link.py): a song or a URL, into spool segments ----
// A song is the browser's OPFS's (site) or the serving board's, read by its
// sealed GET /media a range at a time (board); a URL is the page's fetch.
// The bytes land in SEG-byte segments the console reads and removes, at
// "<spool>.<k>" (the job's spool), and the read waits while AHEAD of them
// are unread, so a live stream holds a few segments of the page's memory
// however long it plays.
const SEG = 32768, AHEAD = 4;
const EACCES = 13, EIO = 5, EHOSTUNREACH = 113, ENOENT = 2;

// The songs this page plays and does not keep, listed for media_link.
async function mediaList(fetchSongs) {
    let doc = null;
    try { doc = await fetchSongs(); } catch (e) { doc = null; }
    mkdirs(dirOf(VFS.listing));
    mp.FS.writeFile(VFS.listing, JSON.stringify(doc && typeof doc === "object" ? doc : {}));
}
function siteSongs() {
    const s = opfsStores.files;
    return s ? store.songs(s) : Promise.resolve({});
}

async function mediaGet(j) {
    mkdirs(dirOf(j.spool));
    const live = { ac: new AbortController(), segs: 0, stream: null, low: 0, n: 0,
                   spool: j.spool };
    cartsLive.set(j.id, live);
    const mine = () => cartsLive.get(j.id) === live;
    const fail = (errno, why) => {
        live.failed = true;
        if (mine()) cartsSay({ id: j.id, error: why, errno: errno });
    };
    // Appends across segment boundaries, saying each whole one.
    const put = (u8) => {
        let at = 0;
        while (at < u8.length) {
            if (!live.stream) live.stream = mp.FS.open(j.spool + "." + live.segs, "w");
            const k = Math.min(SEG - live.n, u8.length - at);
            mp.FS.write(live.stream, u8, at, k);
            at += k;
            live.n += k;
            if (live.n === SEG) {
                mp.FS.close(live.stream);
                live.stream = null;
                live.n = 0;
                live.segs++;
                cartsSay({ id: j.id, seg: live.segs });
            }
        }
    };
    const room = async () => {
        for (;;) {
            while (live.low < live.segs && !vfsExists(j.spool + "." + live.low)) live.low++;
            if (live.segs - live.low < AHEAD || !mine()) return;
            await new Promise((ok) => setTimeout(ok, 50));
        }
    };
    const end = () => {
        if (live.stream) { mp.FS.close(live.stream); live.stream = null; }
        if (live.n) { live.segs++; live.n = 0; }
        cartsSay({ id: j.id, end: 1, segs: live.segs });
    };
    try {
        if (j.url) await mediaUrl(j, live, mine, put, room, fail);
        else if (mode === "board") await mediaBoard(j, mine, put, room, fail);
        else await mediaSite(j, mine, put, room, fail);
        if (mine() && !live.failed) end();
    } catch (e) {
        if (!live.failed) fail(EIO, whyOf(e));
    }
}

async function mediaUrl(j, live, mine, put, room, fail) {
    // A page served over https may not fetch http (mixed content): it asks
    // for the same station over https, which a station without it refuses.
    // A station's request names no page: SomaFM's servers answer 403 to a
    // Referer naming a github.io or localhost page, and a board's request
    // names none either.
    // `send` are the request's headers and `head` the response's to read
    // back, null where the station does not expose one; without `probe` a
    // failed fetch is reported as it failed.
    let url = j.url;
    if (BASE && new URL(BASE).protocol === "https:" && /^http:/i.test(url)) url = "https:" + url.slice(5);
    const how = { cache: "no-store", referrerPolicy: "no-referrer" };
    let r;
    try {
        r = await fetch(url, Object.assign({ signal: live.ac.signal, headers: j.send || {} }, how));
    } catch (e) {
        if (!mine()) return;
        if (!j.probe) { fail(EIO, whyOf(e)); return; }
        // CORS and no network look the same from here; a no-cors fetch that
        // answers says the station is there and will not let a page read it.
        let there = false;
        const ac = new AbortController();
        const t = setTimeout(() => ac.abort(), 8000);
        try { await fetch(url, Object.assign({ mode: "no-cors", signal: ac.signal }, how)); there = true; }
        catch (e2) { /* not there */ }
        clearTimeout(t);
        ac.abort();
        fail(there ? EACCES : EHOSTUNREACH, there ? "the station does not let a page read it"
                                                  : whyOf(e));
        return;
    }
    if (!mine()) return;
    const len = r.headers.get("Content-Length");
    const head = {};
    for (const h of j.head || []) head[h] = r.headers.get(h);
    cartsSay({ id: j.id, status: r.status, size: len !== null && /^\d+$/.test(len) ? +len : null, head });
    if (r.status !== 200 || !r.body) {
        try { live.ac.abort(); } catch (e) { }
        fail(EIO, "HTTP " + r.status);
        return;
    }
    const reader = r.body.getReader();
    for (;;) {
        await room();
        if (!mine()) { try { live.ac.abort(); } catch (e) { } return; }
        const { done, value } = await reader.read();
        if (!mine()) return;
        if (done) break;
        put(value);
    }
}

async function mediaSite(j, mine, put, room, fail) {
    const f = opfsStores.files ? await store.songFile(opfsStores.files, j.song) : null;
    if (!f) { fail(ENOENT, "no such song"); return; }
    cartsSay({ id: j.id, status: 200, size: f.size });
    for (let at = j.at || 0; at < f.size; at += SEG) {
        await room();
        if (!mine()) return;
        put(new Uint8Array(await f.slice(at, at + SEG).arrayBuffer()));
    }
}

function hexUtf8(s) {
    return Array.from(utf8.encode(s), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function mediaBoard(j, mine, put, room, fail) {
    const f = hexUtf8(j.song);
    cartsSay({ id: j.id, status: 200, size: typeof j.size === "number" ? j.size : null });
    for (let at = j.at || 0; ; ) {
        await room();
        if (!mine()) return;
        const r = await sealed("GET", "/media?f=" + f + "&at=" + at + "&len=" + SEG, undefined, true);
        if (!mine()) return;
        if (r.status !== 200 || !r.bytes) {
            fail(r.status === 404 ? ENOENT : EIO, "the console answered " + r.status);
            return;
        }
        if (!r.bytes.length) return;
        put(r.bytes);
        at += r.bytes.length;
        if (r.bytes.length < SEG) return;
    }
}

// What went wrong, in words: a browser's error has a message, and the VM's
// file system throws a plain object with an errno.
function whyOf(e) {
    if (e && e.message) return String(e.message);
    if (e && typeof e === "object") return (e.name || "error") + " " + (e.errno ?? "");
    return String(e);
}

// The staged folder the console checked, made durable with its record
// (moy_store.commitInstall). Twice the cart's bytes must fit what the browser
// will keep, because the commit writes a staging copy before the shelf's:
// short of that it says FULL now, with nothing changed.
async function cartsKeep(j) {
    const t0 = performance.now();
    const s = opfsStores.carts;
    const live = { keep: true };
    cartsLive.set(j.id, live);
    const answer = (ev) => { cartsLive.delete(j.id); cartsSay(Object.assign({ id: j.id }, ev)); };
    if (!s) { answer({ error: "this browser is not keeping carts" }); return; }
    let files = [], bytes = 0;
    const read = (under) => {
        for (const name of mp.FS.readdir(j.stage + "/" + under)) {
            if (name === "." || name === "..") continue;
            const at = j.stage + "/" + under + name;
            if (mp.FS.isDir(mp.FS.stat(at).mode)) { read(under + name + "/"); continue; }
            const data = mp.FS.readFile(at);
            files.push({ name: under + name, data });
            bytes += data.length;
        }
    };
    try {
        read("");
    } catch (e) {
        answer({ error: "the build is not there: " + whyOf(e) });
        return;
    }
    try {
        const est = await navigator.storage.estimate();
        if (est && typeof est.quota === "number" && typeof est.usage === "number"
                && est.quota - est.usage < 2 * bytes) {
            answer({ error: "needs " + 2 * bytes + " bytes, the browser keeps "
                     + (est.quota - est.usage) + " more", full: 1 });
            return;
        }
    } catch (e) { /* no estimate: try, and the write says if it cannot */ }
    try {
        await opfsSerial(() => store.commitInstall(s, j.folder, files, j.record));
    } catch (e) {
        const full = !!(e && (e.name === "QuotaExceededError"));
        answer({ error: whyOf(e), full: full ? 1 : 0 });
        return;
    }
    files = null;
    const d = "installed " + j.folder + " in " + (performance.now() - t0).toFixed(0) + "ms";
    answer({ kept: 1 });
    self.postMessage({ t: "installed", folder: j.folder, d: d });
    if (mode === "site") sitePersist(d);
    cartsRoom();
}

function cartsRecord(j) {
    const s = opfsStores.carts;
    if (!s) return;
    opfsSerial(() => store.writeRecord(s, j.record))
        .then(() => cartsRoom())
        .catch((e) => console.log("[moy] carts: the record was not kept -- " + e));
}

function cartsRoom() {
    if (!navigator.storage || typeof navigator.storage.estimate !== "function") return;
    navigator.storage.estimate()
        .then((e) => cartsSay({ room: [e.usage, e.quota] }))
        .catch(() => { });
}

// The player's answer to {t:"pick"}: the file into the VFS where the console
// checks it against the index, or the question closed.
function cartsPicked(m) {
    const live = cartsLive.get(m.id);
    if (!live) return;
    if (m.cancel || !m.buf) { cartsSay({ id: m.id, cancel: 1 }); return; }
    const path = live.path;
    mkdirs(dirOf(path));
    mp.FS.writeFile(path, new Uint8Array(m.buf));
    cartsSay({ id: m.id, picked: path });
}

function syncPump() {
    if (syncBusy || !syncPoll) return;
    const now = performance.now();
    if (now - lastSyncAt < SYNC_MS) return;
    lastSyncAt = now;
    if (mode === "none") {
        // Nowhere to deliver: stop the sweep for good rather than take batches
        // and drop them. One decision, then silence.
        try { syncOff(); } catch (e) { }
        syncPoll = null;
        return;
    }
    if (bigs) bigPump();
    let body = "";
    try { body = syncPoll(); } catch (e) { return; }
    if (LOOP) longest("sweep", performance.now() - now);
    if (bigs) keptPump();
    if (mode === "board") { blockedSaid(); trashPump(); }
    if (!body) { heartbeat(now); holdsSay(now); return; }
    outstanding = true;
    syncBusy = true;
    if (mode === "site") { pumpLocal(body); return; }
    sealed("POST", "/sync", body)
        .then((r) => {
            const ok = r.status >= 200 && r.status < 300;
            if (r.wait >= 0) {
                // The board answered, so this is no loss: the batch requeues
                // and the sweep holds off until the window ends, saying so on
                // the link panel until a push lands.
                syncOk(now);
                try { syncAck(0); } catch (e) { }
                lastSyncAt = performance.now() + r.wait - SYNC_MS;
                syncWaitSaid = true;
                self.postMessage({ t: "wait", s: signInWaitSays(r.wait) });
                return;
            }
            if (ok && syncWaitSaid) {
                syncWaitSaid = false;
                self.postMessage({ t: "wait", s: "" });
            }
            if (r.status === 404 || r.status === 405 || r.status === 501) {
                // A host with no push half (moybyte.com, an export, an older
                // read-only board): one probe, then off for good.
                try { syncAck(0); syncOff(); } catch (e) { }
                syncPoll = null;
                console.log("[moy] sync off: host has no /sync (" + r.status + ")");
                return;
            }
            if (r.status === 401 || r.status === 0) {
                // The board no longer takes this browser's key (it was
                // removed from its paired browsers), or its answer did not
                // open. Retrying the same batch forever is noise.
                try { syncAck(0); syncOff(); } catch (e) { }
                syncPoll = null;
                console.log("[moy] sync off: the board refused this browser");
                // SAY SO. This is the silent-loss case in its purest form: the
                // board is right there and answering, the page looks entirely
                // healthy, and nothing a kid types will ever reach the console
                // again. A devtools line is not a person being told.
                syncLostSaid = false;
                syncLost("the console refused this page",
                         "This browser is no longer paired with it. "
                         + "Scan the code in its Settings, Browser console, to pair again.");
                return;
            }
            if (ok) { syncOk(now); outstanding = false; syncBusyRun = 0; refusedSaid(r.text); }
            else if (r.status === 503 && goodbye(r.text)) closingSaid(r.text);
            else if (r.status === 503) { syncOk(now); busySaid(); return; }
            else syncFailed(now);
            try { syncAck(ok ? 1 : 0, r.text); } catch (e) { }
        })
        .catch(() => {
            // The board is unreachable, not merely unhappy: no status at all.
            syncFailed(now);
            try { syncAck(0); } catch (e) { }
        })
        .finally(() => { syncBusy = false; });
}

// A BOARD TOO BUSY FOR A BATCH. A 503 that is not the goodbye is a board
// that answered with no room for this batch now: a Zero's one heap, which
// holds a request on the live socket whole (moy_live.c, THE REQUESTS). The batch
// goes again on the next sweep, the batches after it smaller
// (web_boot.sync_busy) down to one op each. A board still too busy for one
// after SYNC_BUSY_TRIES answers in a row has the batch dropped, as a full
// store's is (nothing replays), and the person is told that what they saved
// is in this tab alone.
const SYNC_BUSY_TRIES = 30;
let syncBusyRun = 0;
function busySaid() {
    if (++syncBusyRun < SYNC_BUSY_TRIES) {
        // each smaller size gets its own tries
        try { if (syncTooBusy(0)) syncBusyRun = 0; } catch (e) { try { syncAck(0); } catch (e2) { } }
        return;
    }
    syncBusyRun = 0;
    let n = 0;
    try { n = Number(syncTooBusy(1)) || 0; } catch (e) { }
    console.log("[moy] sync: the console stayed too busy for a batch, " + n + " file(s) dropped");
    self.postMessage({ t: "imported", ok: false,
        s: "The console was too busy for what you saved: " + n
           + (n === 1 ? " file was" : " files were") + " not saved on it. "
           + "Leave its game or free some memory (Settings, Running in the background), and save again." });
}

// WHAT THE CONSOLE REFUSED. A batch the console took is answered 200 with
// each write it could not keep named, and it is acked like any other, so
// nothing replays: the person is told, once per batch, that the change is in
// this tab alone. A full store refuses "OSError: [Errno 28]"
// (moy_sync_apply.c), a write into what the console holds open "open on the
// board", one into a cart deleted there since this page read the store
// "deleted since" (this page then reads it again); any other reason is said as it came.
function refusedSaid(text) {
    let err;
    try { err = ((JSON.parse(text || "{}").err) || []).map((e) => String(e && e[1])); } catch (e) { return; }
    const full = err.filter((e) => /\[Errno 28\]/.test(e)).length;
    const held = err.filter((e) => e === "open on the board").length;
    const gone = err.includes("deleted since");
    const rest = err.filter((e) => !/\[Errno 28\]/.test(e) && e !== "open on the board" && e !== "deleted since");
    const files = (n) => n + (n === 1 ? " file was" : " files were");
    const say = (log, s) => {
        console.log("[moy] sync: " + log);
        self.postMessage({ t: "imported", ok: false, s: s });
    };
    if (held) say(held + " write(s) refused, open on the console",
        "That cart is open on the console: what you changed here was not saved "
        + "on it. Close it there and edit it again.");
    if (gone) {
        storeHintAt = performance.now();     // the store as it is now, over this page's copy
        say("write(s) refused, their cart was deleted on the console",
            "What you changed here was not saved: the console deleted that game in the "
            + "meantime. If it is still open in the Editor, copy what you need from there.");
    }
    if (rest.length) say(rest.length + " write(s) refused, first " + rest[0],
        "The console could not save what you changed: " + files(rest.length)
        + " not saved on it (" + rest[0] + "). Save again.");
    if (full) say("the console's storage is full, " + full + " write(s) refused",
        "The console's storage is full: " + files(full)
        + " not saved on it. Remove a cart there and save again.");
}

// THE TWO WRITERS (runtime/system/open_guard.py, moy_webhost.c): a page a
// console serves says what it holds open (POST /open, sealed) every
// OPEN_MS, well inside the board's keep (MOY_WEB_OPEN_MS, 15 s), and its
// answer names what the console's own Editor holds, which this page opens
// read-only. A board with no /open (older firmware) answers 404 once and
// is not asked again.
const OPEN_MS = 5000;
let lastOpenAt = 0, openOff = false;
function holdsSay(now) {
    if (mode !== "board" || openOff || !openJson || syncBusy) return;
    if (now - lastOpenAt < OPEN_MS) return;
    lastOpenAt = now;
    let body;
    try { body = openJson(); } catch (e) { return; }
    syncBusy = true;
    sealed("POST", "/open", body)
        .then((r) => {
            if (r.status === 404 || r.status === 405) { openOff = true; return; }
            if (r.status === 200) { try { openSaid(r.text); } catch (e) { } }
        })
        .catch(() => { })
        .finally(() => { syncBusy = false; });
}

// A file saved under a name the console has one under that this page was not
// sent whole (writePull) goes nowhere: the console's stays.
function blockedSaid() {
    let doc = "";
    try { doc = syncBlocked(); } catch (e) { return; }
    if (!doc) return;
    const names = JSON.parse(doc).map((rel) => rel.slice(rel.lastIndexOf("/") + 1));
    self.postMessage({ t: "imported", ok: false,
        s: "The console has another " + names.join(", ") + " that this page cannot open: "
           + "yours was not saved on it. Save it under another name." });
}

// WHAT AN IDLE PAGE ASKS. With nothing to push there is no POST, and with no
// POST there was nothing to fail -- so a tab left sitting on a console that was
// then switched off noticed only when the reader happened to change something.
// This is the question that keeps the clock honest: GET /sync, the open
// capability marker, no sign-in and no store walk behind it.
//
// It shares syncOk/syncFailed with the push, so both paths feed ONE give-up
// rather than two thresholds that could disagree about when a board is gone.
function heartbeat(now) {
    if (mode !== "board") return;
    if (!lastSyncOkAt) lastSyncOkAt = now;      // start the clock at first idle
    if (now - lastHeartbeatAt < HEARTBEAT_MS) return;
    lastHeartbeatAt = now;
    if (pushed()) {                              // the socket's beat says it answers
        syncOk(now);
        return;
    }
    syncBusy = true;
    fetch("sync", { method: "GET" })
        .then((r) => {
            if (r.ok) syncOk(now);
            else if (r.status === 503) closing(r, now);
            else syncFailed(now);
        })
        .catch(() => syncFailed(now))
        .finally(() => { syncBusy = false; });
}

// PLAY ON DEVICE (page_tail.js's link): POST /run, sealed, and the link's new
// text back as {t:"pod", s} -- "" puts its old text back.
async function podRun(cart) {
    let s = "";
    try {
        const r = await sealed("POST", "/run", JSON.stringify({ cart: cart }));
        if (r.wait >= 0) s = signInWaitSays(r.wait);
        else if (r.status === 200) s = "playing on device: " + ((sealedJson(r) || {}).run || cart);
        else if (r.status === 401) s = "device refused this browser";
        if (!s) console.log("[moy] play on device failed: " + r.status);
    } catch (e) {
        console.log("[moy] play on device failed: " + e);
    }
    self.postMessage({ t: "pod", s: s });
}

// THE BOARD'S GOODBYE (moy_webhost's closing window). A console that is going
// away on purpose keeps answering for a few seconds to say so, because from out
// here a deliberate switch-off and an unplugged board look identical -- and
// guessing wrong means either an alarm nobody needed or a silence at the moment
// it mattered. This is the board removing the guess.
//
// It is EXPECTED, so it carries no data-loss warning: the board is right there
// and took everything it was given.
//
// Only a 503 that says so ({"error":"closing"}, moy_webhost.c's route) is the
// goodbye. Any other is a board too busy for this request now (a Zero with no
// room on its one heap for the batch: A BOARD TOO BUSY FOR A BATCH, above):
// it answered, so it is no loss, and the batch goes again on the next sweep.
function goodbye(t) {
    try { return (JSON.parse(t) || {}).error === "closing"; } catch (e) { return false; }
}
function closing(r, now) {
    r.text().then((t) => { if (goodbye(t)) closingSaid(t); else syncOk(now); })
        .catch(() => expected("the console is shutting down", ""));
}
function closingSaid(t) {
    let why = "";
    try { why = (JSON.parse(t) || {}).why || ""; } catch (e) { }
    if (why === "update") {
        expected("the console is updating itself",
                 "It will restart on the new version. This page will not "
                 + "work until it is back.");
    } else {
        expected("the console took its screen back",
                 "WEB CONSOLE was switched off on the device. Turn it on "
                 + "again there to carry on here.");
    }
}

function expected(head, body, go) {
    if (syncLostSaid) return;
    syncLostSaid = true;
    self.postMessage({ t: "lost", kind: "expected", risk: false,
                       head: head, body: body, go: go || "" });
}

// Self-driven frame loop. setTimeout (not rAF -- workers have none) against a
// deadline, so a slow frame catches up instead of quantizing to a slower rate.
let nextAt = 0, lastStep = 0, simTime = 0, wallFrom = 0;
function loop() {
    if (!running) return;
    if (stillN) { setTimeout(loop, 1); return; }
    const now = performance.now();
    if (nextAt && now < nextAt - 1) {
        setTimeout(loop, Math.max(0, nextAt - now));
        return;
    }
    // dt is REAL elapsed time since the previous step -- never derived from the
    // deadline. Deadlines advance by exactly FRAME_MS, but `now` is always late by
    // however long the last step took, so measuring deadline->now overstated dt by
    // that lateness EVERY frame and the game ran fast (~1.5x with an 8ms step).
    // Real elapsed is correct by construction: simulated time tracks the clock.
    const gap = lastStep ? now - lastStep : 0;
    const dt = lastStep ? Math.min(0.1, (now - lastStep) / 1000) : 1 / 60;
    if (LOOP && lastStep) longest("frame", now - lastStep);
    lastStep = now;
    simTime += dt;
    if (!wallFrom) wallFrom = now;
    nextAt = nextAt ? Math.max(nextAt + FRAME_MS, now - 30) : now + FRAME_MS;
    try {
        if (inbox.length) {
            // ONE JS->Python crossing per frame, however fast the mouse fires:
            // merge every queued {"events":[...]} batch into a single batch.
            // A long drag on a high-poll mouse posts hundreds of move events a
            // second; crossing per batch multiplied the boundary overhead and
            // could land a pending GC collect mid-gesture on whichever crossing
            // came first. Event ORDER is preserved (paint strokes keep their
            // intermediate points).
            const batch = inbox;
            inbox = [];
            const _i0 = performance.now();
            if (batch.length === 1) {
                applyEvents(batch[0]);
            } else {
                const all = [];
                for (const j of batch) {
                    try { all.push(...JSON.parse(j).events); } catch (e) { }
                }
                applyEvents(JSON.stringify({ events: all }));
            }
            WP.inp += performance.now() - _i0; WP.inpN++;
        }
        liveIn();
        const _t0 = performance.now();
        let s = step(dt, playedNow(), liveHidden);
        const _d = performance.now() - _t0;
        // WORKER-SIDE PERF: the page's `recv` fps says the worker is behind but
        // not WHY. Track step cost + the worst offender's payload so the HUD
        // line names it (headless probes have repeatedly failed to reproduce
        // what the browser does -- measure where it actually runs).
        WP.n++; WP.sum += _d; if (_d > WP.max) { WP.max = _d; WP.maxB = s ? s.length : 0; }
        if (_d > 20) WP.slow++;
        if (LOOP) longest("step", _d);
        const sounded = shipPCM();
        if (s && (s.indexOf('"clip"') >= 0 || s.indexOf('"ask"') >= 0
                  || s.indexOf('"cursor"') >= 0 || s.indexOf('"unsaved"') >= 0
                  || s.indexOf('"paste_at"') >= 0 || s.indexOf('"keys"') >= 0)) {
            // A copy in the console: the page puts its text on the browser's
            // clipboard. An ask of a console row: the page does it
            // (page_link.py). The pointer's shape turned: the page sets its
            // CSS cursor. A held finger's menu shows or drops its Paste row:
            // the page reads the browser's clipboard in the tap that lands
            // there. A finger's typing begins or ends: the page brings the
            // phone's keyboard. Each from a message of its own, since the page keeps
            // only its newest frame.
            const o = JSON.parse(s);
            if (o.clip !== undefined) self.postMessage({ t: "clip", s: o.clip });
            if (o.ask) self.postMessage({ t: "ask", a: o.ask });
            if (o.cursor) self.postMessage({ t: "cursor", c: o.cursor, i: o.cimg || null });
            if (o.unsaved !== undefined) self.postMessage({ t: "unsaved", on: !!o.unsaved });
            if (o.paste_at !== undefined) self.postMessage({ t: "paste_at", r: o.paste_at || null });
            if (o.keys !== undefined) self.postMessage({ t: "keys", k: o.keys || null });
            if (!o.paint) s = "";
        }
        if (s) { WP.painted++; WP.bytes += s.length; shipFrame(s); }
        // GC scheduling (see IDLE_QUIET_FRAMES). A painted frame re-arms the
        // idle collect, and so does one within STREAM_FRAMES of shipped samples;
        // a moving wallpaper's picture (`pic`), fifteen a second, does not.
        if (sounded) sincePcm = 0;
        else if (sincePcm < STREAM_FRAMES) sincePcm++;
        if ((s && s.indexOf('"pic"') < 0) || sincePcm < STREAM_FRAMES) { quietStreak = 0; idleCollected = false; }
        else { quietStreak++; }
        if (idleCollect && quietStreak >= IDLE_QUIET_FRAMES && !idleCollected) {
            const _g0 = performance.now();
            idleCollect();               // the collect lands as this call returns
            const _g = performance.now() - _g0;
            WP.gc += _g; WP.gcN++;
            if (LOOP) longest("gc", _g);
            idleCollected = true;
        }
        syncPump();
        gpioPump();
        termPump();
        liveStep(gap);
        updatePump();
        wifiPump();
        pushPump();
        cartsPump();
        backupPump();
    } catch (e) {
        self.postMessage(crashMessage(e));
        running = false;
        return;
    }
    setTimeout(loop, Math.max(0, nextAt - performance.now()));
}

self.onmessage = async (ev) => {
    const m = ev.data;
    try {
        if (m.t === "convert") {
            await convertHere(m);
        } else if (m.t === "init") {
            ASSETS_IN = m.assets || null;
            if (m.base) BASE = m.base;
            await init(m.search, !!m.coarse, Math.max(0, Math.min(5, m.touches | 0)),
                       m.channel || "", m.scheme, m.auth, +m.rate || 0);
        } else if (m.t === "claim") {
            let a;
            try { a = await claimPassword(String(m.claim || ""), String(m.id || ""), String(m.pw || ""), m.name); }
            catch (e) { a = { ok: false, why: "the console did not answer" }; }
            self.postMessage({ t: "claimed", ok: a.ok, why: a.why });
            if (!a.ok) {
                // Signed in, the console runs on: the link's answer says why.
                if (!signedIn) {
                    authNeed = Object.assign({ pw: false, wait: "", ms: -1, gone: false }, authNeed,
                                             { why: a.why });
                    askToPair();
                }
            } else if (!(await pairPassword(m.pw, m.name))) askToPair();
        } else if (m.t === "takeback") {
            takeBack();
        } else if (m.t === "password") {
            // The pairing prompt's password: a pairing goes on with the boot
            // (its {t:"key"}), anything else asks again with why.
            if (!(await pairPassword(m.pw, m.name))) askToPair();
        } else if (m.t === "input") {
            inbox.push(m.json);
        } else if (m.t === "sink") {
            sinkSet(m.port, m.rate);
        } else if (m.t === "played") {
            sinkHeard(m.s);
        } else if (m.t === "vis") {
            liveHidden = m.hidden ? 1 : 0;
            if (liveHidden) liveWasHidden = 1;
        } else if (m.t === "state") {
            self.postMessage({ t: "state", json: stateJson ? stateJson() : "null", sink: sinkStats,
                               loop: LOOP, live: liveOn ? LIVE : null, hints: liveHints ? HINTS : null,
                               p8: p8Last });
        } else if (m.t === "run") {
            // lastStep too: a (re)start must begin with a clean 1/60 dt, not a
            // clamped jump measured from whenever the loop last ran.
            if (!running) { running = true; nextAt = 0; lastStep = 0; loop(); }
        } else if (m.t === "assets") {
            // BEFORE BOOT this is a no-op, not a crash. onmessage is async, so a
            // request arriving while init() is still awaiting does NOT queue
            // behind it -- it ran against a null `assets` and threw
            // "assets is not a function", which the page reports as a console
            // crash (owner, 2026-07-31). The page asks as soon as it wants an
            // image it lacks, which can easily precede a slow VM boot (and does
            // reliably if dist/ is rewritten by a rebuild mid-load). Remember
            // the ask; init() answers it the moment it is ready.
            if (!assets) { wantAssets = true; return; }
            const _a0 = performance.now();
            // Assets ON DEMAND. Covers/paint images are created LAZILY, so the
            // payload built at boot does not have them yet; the page's imgWant
            // latch re-requests when a draw references an image it lacks. Serving
            // that from a cached copy (which the first worker cut did) meant cover
            // thumbnails could never arrive.
            self.postMessage({ t: "assets", json: assets() });
            WP.assets += performance.now() - _a0; WP.assetsN++;
        } else if (m.t === "clock") {
            // Simulated vs wall time since the first step. Their ratio must be ~1:
            // anything else is a pacing bug, and it is invisible from frame counts
            // alone (a wrong dt changes game SPEED, not frame rate).
            self.postMessage({ t: "clock", sim: simTime,
                wall: wallFrom ? (performance.now() - wallFrom) / 1000 : 0 });
        } else if (m.t === "fbret") {
            // The page finished with a framebuffer: keep it for reuse. Two is
            // plenty (one in flight, one being filled); a deeper pool would just
            // hold megabytes hostage.
            if (m.b && fbPool.length < 2) fbPool.push(m.b);
        } else if (m.t === "reload") {
            // The roots the VM pulls again (moy_sync.reload_json), the
            // carts first: without them there is nothing to reload.
            const roots = JSON.parse(mp.pyimport("moy_sync").reload_json())
                .map((id) => store.rootById(id));
            const got = await Promise.all(roots.map((r, i) => {
                const pull = sealed("GET", "/" + r.endpoint);
                return i ? pull.catch(() => ({ status: 0 })) : pull;
            }));
            if (got[0].wait >= 0) { say(signInWaitSays(got[0].wait)); return; }
            const docs = got.map((r) => r.status === 200 ? sealedJson(r) : null);
            if (!docs[0]) { say("the console did not send its carts"); return; }
            const went = takeDeleted(docs[0]);
            if (storeDeleted) storeDeleted(went);
            roots.forEach((r, i) => { if (docs[i]) writePull(r, docs[i]); });
            reload();
            self.postMessage({ t: "assets", json: assets() });
        } else if (m.t === "pod") {
            podRun(m.cart);
        } else if (m.t === "kept") {
            keptAnswer(m.state);
        } else if (m.t === "carts") {
            self.postMessage({ t: "carts", names: cartNames() });
        } else if (m.t === "export") {
            // A failed export is a MESSAGE, never the fatal {t:"error"} the
            // outer catch would send -- the console is fine, the ask was not.
            try {
                const zip = exportZip(m.cart);
                self.postMessage({ t: "exported", name: m.cart + ".zip",
                                   buf: zip.buffer }, [zip.buffer]);
            } catch (e) {
                self.postMessage({ t: "imported", ok: false,
                    s: "export failed: " + ((e && e.message) || e) });
            }
        } else if (m.t === "import") {
            try {
                const kind = await dropped(m.name, m.file);
                if (kind === "song") {
                    const s = await importSong(m.name, m.file);
                    self.postMessage({ t: "imported", ok: true, s: s });
                } else if (kind === "file") {
                    const s = await importFile(m.name, m.file);
                    self.postMessage({ t: "imported", ok: true, s: s });
                } else if (kind === "p8") {
                    const r = await importP8(m.name, await m.file.arrayBuffer());
                    if (!r.ok) {
                        self.postMessage({ t: "imported", ok: false,
                            s: "could not import " + m.name, report: r.report });
                    } else {
                        // IT RUNS ON THE NEXT TAP (#194): the converted cart
                        // is an ordinary cart, and the console's report card
                        // (page_link.py's `offer`) says where it will stop
                        // agreeing with PICO-8, its Open playing it.
                        self.postMessage({ t: "imported", ok: true,
                            s: "imported " + r.dir + " into your carts",
                            report: r.report, dir: r.dir });
                    }
                } else {
                    const r = await importZip(m.name, await m.file.arrayBuffer());
                    self.postMessage({ t: "imported", ok: true,
                        s: "imported " + r.dir + " into your carts" });
                }
                if (assets) self.postMessage({ t: "assets", json: assets() });
            } catch (e) {
                self.postMessage({ t: "imported", ok: false,
                    s: "import failed: " + ((e && e.message) || e) });
            }
        } else if (m.t === "backup") {
            if (backupPoll) backupSend(m.file);
        } else if (m.t === "picked") {
            cartsPicked(m);
        } else if (m.t === "open") {
            if (openCart) openCart(m.cart);
        } else if (m.t === "edit") {
            // The import report's one action. Like export, a failure is a
            // MESSAGE and never the fatal {t:"error"}: the console is fine.
            try {
                if (!editCart) throw new Error("no editor on this console");
                const st = JSON.parse(editCart(m.cart, m.tab || null));
                if (st.held) {          // the other side's to edit: its notice is up
                    self.postMessage({ t: "edited", ok: false, held: true, s: st.held });
                } else {
                    self.postMessage({ t: "edited", ok: !!st.ok,
                        s: st.ok ? ("editing " + (st.title || m.cart)
                                    + " (" + (st.screen || "?") + "/"
                                    + (st.tab || "?") + ")")
                                 : ("no cart called " + m.cart) });
                    if (assets) self.postMessage({ t: "assets", json: assets() });
                }
            } catch (e) {
                self.postMessage({ t: "edited", ok: false,
                    s: "could not open the editor: " + ((e && e.message) || e) });
            }
        }
    } catch (e) {
        self.postMessage(crashMessage(e));
    }
};
