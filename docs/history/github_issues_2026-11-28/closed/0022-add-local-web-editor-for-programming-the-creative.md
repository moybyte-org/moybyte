# #22 — Add local web editor for programming the creative computer from another computer

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/22

## Description

Labels: `feature`, `developer-experience`, `local-first`, `web`, `editor`

### Summary

Add an optional local web server on the KidCode/Spryte device so a parent, advanced kid, or developer can open a browser on another computer and edit cartridges remotely.

The device would host a local webpage, for example:

```text
http://kidcode.local
````

From there, the user can edit files, save changes, and run/reload the cartridge on the physical device.

### Goal

Make development easier without turning the product into a cloud service.

This gives us:

* full-size keyboard editing
* easier debugging
* parent/helper mode
* faster cartridge development
* local-first workflow
* no account required

### Proposed behavior

When enabled, the device starts a local web server on Wi-Fi.

The browser UI should allow:

* list cartridges/projects
* open a cartridge folder
* edit text files like `main.lua` and `manifest.json`
* upload/download assets later
* save changes back to SD/internal storage
* press Run/Reload on the device
* view logs/errors from the runtime

Initial MVP can be very simple:

```text
Project list
File list
Text editor
Save button
Run button
Log output
```

### Security / parent mode

This should not be enabled silently.

Rules:

* disabled by default
* parent/dev setting required
* local network only
* show visible status on device when server is running
* optional pairing code or temporary session code
* no internet exposure in child mode
* no access to protected system cartridges unless parent/dev mode allows read-only or duplicate-only access

### Implementation notes

This maps well to the existing architecture:

```text
Browser IDE
  ↓ HTTP/WebSocket
Device local web server
  ↓
KidKernel project/storage/runtime APIs
  ↓
.kcart cartridge files
```

Possible endpoints:

```text
GET  /api/projects
GET  /api/projects/:id/files
GET  /api/projects/:id/files/:path
PUT  /api/projects/:id/files/:path
POST /api/projects/:id/run
GET  /api/logs
```

WebSocket can be added later for live logs/runtime events.

### Acceptance criteria

* Parent/dev setting can enable/disable the local web server.
* Device shows local URL or IP address when enabled.
* Browser can list user cartridges.
* Browser can open and edit a Lua file from a cartridge.
* Browser can save changes to the device.
* Browser can trigger Run/Reload.
* Device runtime reflects the saved change.
* Web server cannot modify protected system cartridges by default.
* Feature works fully on local network without cloud accounts.

## Comments (11)

### nikola-j — 2026-06-25

### The web editor is the natural home for *real* Blockly/Scratch-engine block authoring

Block programming is a planned middle rung of the learning ladder (icons → blocks → code) — tracked in #29. That issue covers a **native, on-device** editor that borrows Scratch's *syntax/look* but is implemented with the indexed canvas (because Blockly/Scratch-Blocks are web/JS and can't run on the ESP32).

This web editor is where the **full-fidelity, real-engine** path fits: embed **Blockly** (Apache-2.0) or **Scratch Blocks** in the browser, define custom KidCode blocks that map to the v0.4 cart API (`cls/spr/print/btn/btnp/touch/cfg/...`), and use Blockly's code generator to emit a `.kcart` `main.py`. Store the workspace serialization in the cart so it round-trips; the device just runs the generated cart.

So the two are complementary:
- **#29** — lightweight Scratch-*style* block editor that runs *on the device*.
- **here (#22)** — the heavier, browser-hosted *real* Blockly/Scratch editor for authoring from another computer, compiling to `.kcart`.

Worth keeping in mind when designing the web editor's surface (it shouldn't be only a text-code editor — block authoring is a first-class use case). Related: #29, #3 (code editor), #16 (audio blocks).

### nikola-j — 2026-06-26

**Decision needed: scope + whether-now for the web editor.** Two choices gate it:
1. **What is it?** (a) a plain text-code editor in the browser, or (b) the home for the *real* Blockly/Scratch block editor (per #29 — Blockly is web/JS and can't run on the device, so the browser is its natural host). (b) is the higher-value framing.
2. **When?** It needs a small on-device HTTP server (MicroPython, over Wi-Fi) + a static page that reads/writes `.kcart` files via the live-SD path.

**My recommendation:** defer until the on-device editors (code/paint/map) settle, then build it as the **Blockly host** (it also delivers #29's block programming). **To decide:** (a) text-only now, (b) Blockly host later, or (c) park it — and the priority.

### nikola-j — 2026-06-26

Networking prerequisite filed: #38 (WiFi manager). The web editor needs the device on WiFi (to serve the page / be reachable) — #38 provides the connection + IP this depends on.

### nikola-j — 2026-06-26

My ideal solution would be for that webpage to use the current kidcode backend partially and remder everything above it. 
So you go into web edit mode, then visit the website, then on the website you get the full on kidcode desktop, only this time renedered using web, and you have full access to the device functions same as if you were using it locally

### nikola-j — 2026-06-26

**Scope decided (owner):** the web page is the **live KidCode desktop, remote-rendered** — the existing Python console (backend) stays authoritative; the browser renders its framebuffer + forwards input, so you drive the full device (carts/editors/everything) from your computer as if local. A thin client / framebuffer stream, NOT a JS rewrite or a standalone editor.

**Build plan:**
- **v1 — host-first (testable on the desktop now):** a small web server (new `tools/` files) wraps the *host* `Workstation`, runs the console loop, serves a page with a `<canvas>` that draws the streamed 320×240 indexed framebuffer (KID64 palette → RGB), and POSTs browser input back (mouse → `touch` x/y/click, keys → keyboard) into the Workstation (reusing the ConsoleDriver input mapping). Open localhost → the full desktop in the browser. Real host networking is already wired (#38 follow-up).
- **device port (follow-up):** the same protocol from a MicroPython HTTP server on the device — gated on **#38 (WiFi)** and the single-threaded-loop constraint (serve between frames, never mid-flush). Block-authoring (real Blockly, per the earlier comment) can layer on later as a *page*, since the surface is now a full desktop.

Starting v1 now (host-first). Left as *working on it*.

### nikola-j — 2026-06-26

**v1 (host-first) implemented + on master.** Thin client over the live host `Workstation` — the browser renders the console framebuffer + forwards input; reimplements nothing. New files only: `tools/web_console.py` (stdlib ThreadingHTTPServer; `GET /frame.png` = the live 320×240 framebuffer as PNG, `POST /input` = events replayed through the existing `ConsoleDriver`, all serialized under one lock like the device loop) + `tools/web_console.html` (scaled `<canvas>`, polls frames + captures mouse/keyboard). 283 tests. **Try it:** `python tools/web_console.py` → open the printed URL → full KidCode desktop in your browser (mouse = touch, WASD/Enter/Z/X/H = buttons, arrows = trackball, typing in the code editor works). Confirmed it renders the real launcher + a running cart. **Follow-up (tracked, not built):** the device port — a MicroPython HTTP server streaming the real T-Deck framebuffer over WiFi, serving between frames — gated on #38. Left OPEN; v1 is desktop-testable now.

### nikola-j — 2026-06-26

**Cutoff decided (owner): #2 — the web is a new *canvas backend* (draw-command streaming), not a framebuffer stream.** The console draws through an injected canvas (host `Canvas` / device `DeviceCanvas`); add a 3rd backend that records the draw calls (`cls/spr/rect/print/map…`), ships the per-frame command list to the browser, and a JS replayer redraws them on an HTML canvas (crisp, scalable). Device authoritative; ~a few calls/frame vs 76k pixels. v1's HTTP server + ConsoleDriver input-forwarding are kept; the PNG-framebuffer transport is replaced. Reworking now.

### nikola-j — 2026-06-26

**Reworked to cutoff #2 (canvas backend) + on master.** `tools/command_canvas.py` is a 3rd canvas backend (same API as `runtime/canvas.py`) that **records draw calls** instead of rasterizing; the server ships `GET /frame` (JSON command list, ~137–185 cmds/frame vs 76,800 pixels) + `GET /assets` (palette/font/sheet/tilemap), and `tools/web_console.html` replays them onto a scaled `<canvas>`. **`runtime/console.py`/`host_app.py` untouched** (just swaps `ws.canvas` post-build). **Pixel-identical cross-check: PASS** — a Python reference replayer reproduces the rasterized buffer byte-for-byte (launcher + running cart + map cart). 319 tests. **Try it:** `python tools/web_console.py` → open the URL. **Device port (follow-up, gated #38):** a MicroPython command-recording canvas + HTTP server — far lighter than pixels (the device only records the calls it already issues; never reads back/encodes its framebuffer). Left OPEN for your browser test.

### nikola-j — 2026-06-26

The cutoff-2 web canvas backend is the display path for a **displayless ESP32 dongle** (phone as screen) — see #41. A device port serving the draw-command stream over WiFi *or* USB-NCM turns a screenless ESP into a phone-rendered KidCode, sidestepping the on-device LCD memory/flush problems entirely.

### nikola-j — 2026-06-26

🧪 **Verified working** — the web console opens and remote-renders the live desktop in the browser (owner: "works mostly"). One papercut: it renders **a bit small** (the 320×240 canvas at a small scale on a laptop). Adding a CSS upscale / zoom / fit-window control is folded into the UI/shell overhaul **#46**. Keeping #22 OPEN as the active web direction (ties to the displayless-dongle #41).

### nikola-j — 2026-06-26

✅ Verified working — the local web editor remote-renders the live desktop in a browser and drives it (owner: "web editor works"). The only papercut, the canvas renders a bit small, is folded into the UI/shell overhaul (#46, the web-view scale/zoom item). Closing the feature.
