// The site's board flasher: writes a CI-built image onto a board over USB,
// from the page, with esptool-js driving the Web Serial port.
//
// What the page ships is the SAME image the `make firmware-flash-*` targets
// write over a cable -- same file, same offset, same "keep the header as built"
// flash parameters. site/build.py owns that table (site/build.py BOARDS) and
// emits it as the JSON blob read below, so the two can only disagree by an edit
// to one file.
//
// Nothing here is loaded from a CDN: the esptool-js bundle is vendored under
// site/vendor/ and the .bin comes from this site's own origin. That is not
// tidiness -- GitHub serves neither Actions artifacts nor release assets with
// CORS headers, so a cross-origin fetch of a firmware image is impossible and
// the file HAS to be same-origin. See tools/fetch_ci_firmware.py.

import { ESPLoader, Transport } from "./vendor/esptool-js/bundle.js";
import { playLines, restLines } from "./flash_reset.js";
import { wrongRevision } from "./flash_image.js";

const blob = document.getElementById("fw-manifest");
const MANIFEST = blob ? JSON.parse(blob.textContent) : { boards: [] };
const BOARDS = {};
for (const b of MANIFEST.boards || []) BOARDS[b.id] = b;

const SUPPORTED = "serial" in navigator;
let busy = false;

// --- one board card ---------------------------------------------------------

class Card {
  constructor(el) {
    this.el = el;
    this.board = BOARDS[el.dataset.board];
    this.go = el.querySelector(".go");
    this.hand = el.querySelector(".manual input");
    this.bar = el.querySelector(".prog i");
    this.progress = el.querySelector(".prog");
    this.log = el.querySelector(".log");
    this.state = el.querySelector(".state");
    // The card's choice (site/build.py's kind_choice): Update or Fresh
    // install, none picked until the visitor picks, and the channel where the
    // site carries more than one. The page's CSS shows the lines of the build
    // picked; this names the button for it. A card with no build list falls
    // back to the board's own record, so everything below reads one shape.
    this.kinds = [...el.querySelectorAll(".kinds input")];
    this.chans = [...el.querySelectorAll(".chan input")];
    this.nogo = el.querySelector(".nogo");
    this.confirm = el.querySelector(".confirm");
    this.file = el.querySelector(".older input[type=file]");
    this.builds = (this.board && this.board.builds && this.board.builds.length)
      ? this.board.builds : [this.board];
    this.armed = false;
    if (this.go) this.go.addEventListener("click", () => this.press());
    if (this.nogo) this.nogo.addEventListener("click", () => this.showBuild());
    for (const i of this.kinds.concat(this.chans)) i.addEventListener("change", () => this.showBuild());
    if (this.file) this.file.addEventListener("change", () => this.showBuild());
    this.showBuild();
  }

  kind() {
    const k = this.kinds.find((i) => i.checked);
    return k ? k.value : null;
  }

  // Which build the buttons act on: the kind and channel picked (null for an
  // Update on a board that updates itself, or before a kind is picked).
  build() {
    const kind = this.kind(), c = this.chans.find((i) => i.checked);
    const chan = c ? c.value : this.builds[0] && this.builds[0].variant;
    if (!this.kinds.length) return this.builds[0];
    return this.builds.find((b) => b && b.kind === kind && b.variant === chan) || null;
  }

  chosenFile() {
    return this.file && this.file.files && this.file.files[0];
  }

  // The button names what it will do: Update to v..., Erase and install
  // v..., or what is missing. Any change of choice disarms a Fresh install's
  // second press.
  showBuild() {
    this.armed = false;
    if (this.nogo) this.nogo.hidden = true;
    if (this.confirm) this.confirm.hidden = true;
    if (!this.go) return;
    this.go.classList.remove("erase-go");
    const file = this.chosenFile(), b = this.build(), kind = this.kind();
    const v = b ? (b.version || b.variant_label || "this build") : "";
    this.go.disabled = busy || !SUPPORTED || (!file && !b);
    this.go.hidden = !file && !!kind && !b;
    this.go.textContent = file ? "Flash " + file.name
      : !kind && this.kinds.length ? "Pick Update or Fresh install"
      : !b ? "Updates on the board itself"
      : b.kind === "update" ? "Update to " + v
      : "Erase and install " + v;
    if (b && b.kind === "install" && !file) this.go.classList.add("erase-go");
  }

  // A Fresh install asks once: the first press says what goes and arms the
  // button; the second, its own gesture (requestPort needs one), flashes.
  press() {
    const b = this.build();
    if (!this.chosenFile() && b && b.kind === "install" && !this.armed) {
      this.armed = true;
      this.go.textContent = "Yes, erase it and install " + (b.version || "this build");
      if (this.nogo) this.nogo.hidden = false;
      if (this.confirm) {
        this.confirm.textContent = "This erases everything on the board: its carts, saves, "
          + "Wi-Fi and password. Press again to go on, or Cancel.";
        this.confirm.hidden = false;
      }
      return;
    }
    this.armed = false;
    if (this.nogo) this.nogo.hidden = true;
    if (this.confirm) this.confirm.hidden = true;
    this.flash();
  }

  say(line) {
    if (!this.log) return;
    this.log.hidden = false;
    this.log.textContent += line + "\n";
    this.log.scrollTop = this.log.scrollHeight;
  }

  status(text, kind) {
    if (!this.state) return;
    // textContent, always: this carries esptool-js's error strings too.
    this.state.textContent = text;
    this.state.className = "state" + (kind ? " " + kind : "");
  }

  // The one status line that is markup rather than a message: the per-board
  // "what now" from site/build.py's BOARDS table.
  finished(html) {
    if (!this.state) return;
    this.state.innerHTML = html;
    this.state.className = "state ok";
  }

  pct(fraction) {
    if (!this.progress) return;
    this.progress.hidden = false;
    this.bar.style.width = Math.max(0, Math.min(1, fraction)) * 100 + "%";
  }

  // esptool-js logs through this. A RAW sink, deliberately: it writes progress
  // without newlines ("Connecting..." then a dot per attempt), so anything that
  // buffers until a newline swallows exactly the messages you need when a
  // connect fails -- which is how the first failure here arrived with an empty
  // log. Append verbatim, like a terminal.
  terminal() {
    const put = (d) => {
      if (!this.log) return;
      this.log.hidden = false;
      this.log.textContent += String(d).replace(/\r/g, "");
      this.log.scrollTop = this.log.scrollHeight;
    };
    return {
      clean: () => { if (this.log) this.log.textContent = ""; },
      writeLine: (d) => put(d + "\n"),
      write: put,
    };
  }

  // What to try next. esptool-js reports how it failed but never what to do,
  // and one of these is a host-side trap nobody would guess:
  //
  // "The device has been lost" -- the port is fine and still enumerated. Any
  // pyserial-based tool (esptool, miniterm, the on-glass test driver) leaves
  // VMIN=0/VTIME=0 on the tty, that setting outlives the process, and Chrome
  // maps the resulting zero-byte read to a disconnect. Replugging resets the
  // termios; so does `stty -F <port> min 1`. Reproduced and confirmed on a
  // P4 by opening an idle port with no data flowing at all.
  advice(msg) {
    if (/device has been lost/i.test(msg))
      return " — unplug the board and plug it back in, then try again. A "
           + "serial tool used before this leaves the port in a state Chrome "
           + "reads as a disconnect; replugging clears it.";
    if (/connect/i.test(msg) && this.hand && !this.hand.checked)
      return " — try the checkbox above: put the board in download mode "
           + "yourself, then flash again.";
    return "";
  }

  // The image, checked against the hash the site was built with. Same-origin
  // over HTTPS makes corruption unlikely, but a half-cached 4 MB file is
  // exactly the thing you want to catch BEFORE it is on the board.
  async image() {
    const b = this.build() || this.builds[0];
    // A file the visitor downloaded from a release tag. There is no expected
    // size or hash for it -- the site was not built with it -- so it is checked
    // the two ways that still work: it must LOOK like an ESP32 app image, and
    // the chip check after connect still refuses another board's build.
    const picked = this.chosenFile();
    if (picked) {
      const buf = await picked.arrayBuffer();
      const bytes = new Uint8Array(buf);
      if (!bytes.length) throw new Error("that file is empty");
      if (bytes[0] !== 0xe9)
        throw new Error("that file does not start like an ESP32 image (0x"
                        + bytes[0].toString(16) + ") — pick the board's .bin "
                        + "from a release, not a .zip or a manifest");
      this.say("flashing " + picked.name + " from your machine ("
               + bytes.length + " bytes, not checksummed by this page)");
      return bytes;
    }
    // The gzip beside it where the browser inflates one: an install is mostly
    // erased flash, a tenth of its size on the wire.
    const zipped = b.gz && typeof DecompressionStream !== "undefined";
    const res = await fetch(zipped ? b.gz : b.url, { cache: "no-store" });
    if (!res.ok) throw new Error("could not download the image (HTTP " + res.status + ")");
    const buf = zipped
      ? await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer()
      : await res.arrayBuffer();
    if (buf.byteLength !== b.size)
      throw new Error("the image is " + buf.byteLength + " bytes, expected " + b.size);
    if (crypto.subtle) {
      const digest = await crypto.subtle.digest("SHA-256", buf);
      const hex = [...new Uint8Array(digest)]
        .map((x) => x.toString(16).padStart(2, "0")).join("");
      if (hex !== b.sha256) throw new Error("the image failed its checksum");
      this.say("image verified: sha256 " + hex.slice(0, 16) + "…");
    }
    return new Uint8Array(buf);
  }

  async flash() {
    if (busy) return;
    const b = this.build() || this.builds[0];
    let port, transport, loader, written = false;
    try {
      // Must be the first thing after the click: requestPort() needs the user
      // activation, and an await before it can spend it.
      port = await navigator.serial.requestPort();
    } catch (err) {
      this.status("No port chosen.", "wip");
      return;
    }
    busy = true;
    document.querySelectorAll(".board .go").forEach((g) => (g.disabled = true));
    if (this.log) this.log.textContent = "";
    this.pct(0);
    try {
      this.status("Reading the image…");
      const data = await this.image();

      this.status("Connecting…");
      transport = new Transport(port, false);
      loader = new ESPLoader({
        transport,
        baudrate: b.baud,
        romBaudrate: 115200,
        terminal: this.terminal(),
        // On for the CONNECT only (turned off below, before the write). This is
        // where flashing fails, and esptool-js throws away its own diagnosis at
        // that point: connect() reports a bare "Failed to connect with the
        // device" while the useful line -- wrong boot mode vs. in the loader but
        // no sync reply -- goes only to debug.
        debugLogging: true,
        serialOptions: {
          // Chrome's default is 255 bytes, which is a lot of round trips for a
          // multi-megabyte image. Measured as making no difference to the
          // connect failures this was first added for -- kept because it is
          // the right size for the transfer, not as a fix for anything.
          bufferSize: 16384,
        },
      });
      // "I put it in the loader myself" -- the escape hatch for when the
      // auto-reset does not take, offered as a checkbox on every board whose
      // reset the page drives.
      const manual = this.hand && this.hand.checked;
      await loader.main(manual ? "no_reset" : b.reset);
      loader.debugLogging = false;

      // A wrong image is worse than no image: an S3 build on a P4 leaves a
      // board that will not boot until it is flashed again over a cable.
      const found = loader.chip && loader.chip.CHIP_NAME;
      if (found && found !== b.chip)
        throw new Error("this is a " + found + ", and that image is for a " + b.chip);
      if (found === "ESP32-P4") {
        const bad = wrongRevision(data, await loader.chip.getChipRevision(loader));
        if (bad) throw new Error(bad);
      }

      this.status("Writing — do not unplug the board…");
      await loader.writeFlash({
        fileArray: [{ data, address: b.offset }],
        // "keep" everywhere: the image already carries the mode/size/frequency
        // the build baked into its header, exactly as the cable flash relies on.
        flashMode: "keep",
        flashFreq: "keep",
        flashSize: "keep",
        // Never the whole chip: an install writes its own store, and an
        // update keeps the board's.
        eraseAll: false,
        compress: true,
        reportProgress: (_i, written, total) => {
          this.pct(written / total);
          this.status("Writing — " + Math.round((written / total) * 100) + "%");
        },
      });
      this.pct(1);

      // The board's own exit (site/flash_reset.js), not esptool-js's
      // after("hard_reset"), which only ever releases RTS and so pulses
      // nothing. Only where the page can reset the board at all (`after_lines`
      // is null otherwise, and the card's finish line says what to do), and
      // skipped when the board was put in the loader by hand: whatever stopped
      // the reset working on the way in stops it working on the way out.
      if (b.after_lines && !manual) {
        try {
          this.say("resetting: " + b.after_lines);
          await playLines(port, b.after_lines);
        } catch (err) {
          this.say("reset failed (" + err.message + ") — power-cycle the board");
        }
      }
      this.finished(manual && b.after_lines
        ? "Written. Press the board&rsquo;s <b>reset</b> button to start it."
        : b.done);
      written = true;
    } catch (err) {
      const msg = err && err.message ? err.message : String(err);
      this.say("failed: " + msg);
      this.status(msg + this.advice(msg), "warn");
    } finally {
      busy = false;
      cards.forEach((c) => c.showBuild());
      // The lines go back to the board's resting state before the port
      // closes, on every way out: a port left with them asserted holds the
      // chip in reset or in the loader.
      if (transport) {
        try { await restLines(port, b.rest); } catch (e) { /* not open, or gone */ }
        try { await transport.disconnect(); } catch (e) { /* gone already */ }
      }
    }
    if (written && b.improv) this.offerSetup(port, b);
  }

  // Flash, set up, use, as one path (docs/web_console_online_2026-11.md §2,
  // flow 1): on a board that answers Improv, the port it was flashed through
  // carries its Wi-Fi and its name (site/os/setup.js, My consoles' own), the
  // console goes into My consoles, and the page offers to open it.
  offerSetup(port, b) {
    const box = document.createElement("div");
    box.className = "setup";
    const go = document.createElement("button");
    go.className = "btn pri go";
    go.textContent = "Connect it to Wi-Fi";
    box.append(go);
    this.el.append(box);
    go.onclick = async () => {
      go.remove();
      try {
        await self.moySetup.run(box, port, {
          lines: b.rest,
          wait: 120000,
          did: ["Flashed " + (b.version || "the build") + (b.kind === "update"
            ? ": an update, which kept its carts" : ": a fresh install"),
                "The board restarted into it"],
          done: (c, secret) => {
            self.moyLink.init({ show: (_c, text, cls, link) => {
              said.textContent = text + (link ? " " : "");
              said.className = "state" + (cls ? " " + cls : "");
              if (link) { const a = document.createElement("a"); a.href = link; a.target = "_blank"; a.textContent = link; said.append(a); }
            } });
            const open = document.createElement("button");
            open.className = "btn pri go";
            open.textContent = "Open " + c.name;
            open.onclick = () => self.moyLink.open(c, secret);
            const mine = document.createElement("a");
            mine.href = "/console/";
            mine.textContent = "My consoles";
            const said = document.createElement("p");
            said.className = "state";
            box.append(open, " ", mine, said);
          },
        });
      } catch (e) { /* setup said why */ }
    };
  }
}

// --- wire up ----------------------------------------------------------------

const cards = [...document.querySelectorAll(".board")].map((el) => new Card(el));

// An address that names a board and a build (`?board=c3_zero&build=beta_update`,
// a board's update screen sends its owner here) has that build's kind and
// channel picked on its card; the page's own script picked the card.
{
  const q = new URLSearchParams(location.search);
  const card = cards.find((c) => c.board && c.board.id === q.get("board"));
  const b = card && card.builds.find((x) => x && x.pick === q.get("build"));
  if (b) {
    for (const i of card.kinds) i.checked = i.value === b.kind;
    for (const i of card.chans) i.checked = i.value === b.variant;
    card.showBuild();
  }
}

if (!SUPPORTED) {
  for (const c of cards) {
    if (c.go) {
      c.go.disabled = true;
      c.go.title = "This browser has no Web Serial";
    }
  }
  const note = document.getElementById("fw-nowebserial");
  if (note) note.hidden = false;
}
