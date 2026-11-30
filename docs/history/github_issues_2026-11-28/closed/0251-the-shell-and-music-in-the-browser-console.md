# #251 — The shell and Music in the browser console

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, area:audio
- **Author:** nikola-j
- **Created:** 2026-11-05
- **Updated:** 2026-11-10
- **Closed:** 2026-11-10
- **URL:** https://github.com/moybyte-org/moybyte/issues/251

## Description

Logged 2026-11-05 (owner): not in the OS phases; to do at some point.

Today the browser build compiles neither the C shell (`moy_sh`) nor the media service (`moy_media`). The Terminal says "No shell on this console" and Music shows its no-audio page. Nobody decided this; it diverges from the owner's 2026-10-20 rule that the browser and the boards don't diverge.

Where the page is served from decides whose console it is (`.claude/rules/web.md`, the two web modes):
- **A static host (site mode):** the shell is compiled into the wasm, over the browser's OPFS store: the core commands, `settings`, `pkg`, and device commands answering "not on this console". Music plays local files (the MP3 decoder is C; output is the page's audio ring), and radio plays only from stations that send CORS headers. Stations without CORS say so.
- **A board-served page (the Zero, or any board's web console):** the Terminal is the board's shell over the network, i.e. the phase 4 web terminal (`docs/os_2026-11/system.md` §3). The same C grid, compiled to wasm, draws it in the page. Until then the page says the board's shell arrives with the web terminal. Music plays in the browser, and the board's local files are streamed to it over a PIN-gated HTTP GET, since the sync wire carries no binaries.

One C shell, one C grid, one decoder; only where the session runs differs.

## Comments (3)

### nikola-j — 2026-11-07

The board-served half has landed, on the Zero too (dev 003b16225, after 75f92e1e9, 3a5887e79 and 671aabf1c):

- **Board-served page:** the Terminal is the board's own shell over `GET /term` (a WebSocket), drawn by the same C grid compiled to wasm. Since 671aabf1c the socket is sealed (AES-GCM) under the device-key sign-in, which pairs once by QR token or by the console password over SPAKE2. The pin is gone.
- **The Zero (003b16225):** it serves the same web Terminal, plus SSH and SFTP into its store. Its one password covers both SSH and browser pairing. Checked on the board: a headless browser on the Zero's own page paired with the password, and `echo zero-$((6*7))` printed `zero-42`.
- **3a5887e79:** the board-served Terminal draws what became of its connection ("[the shell exited N]", lost, the sign-in wait) on the next frame, not on the next key.

The site-mode half is built too: `firmware/web_runner/build.sh --site` compiles `moy_sh` into the wasm (`MOY_WEB_SHELL=1`, `dist_site/`), so the Terminal on a static host runs the shell over the browser's store. Still open here: Music in the browser.

### nikola-j — 2026-11-07

Music in the browser landed on dev f7890030e (CI green):
- **Site mode:** an MP3 dropped on the page is kept in OPFS `files/music` and plays through the boards' C decoder (`moy_media` built into the wasm) into the page's audio ring. A station that sends CORS headers plays; one that doesn't shows "Blocks browsers".
- **Board-served page:** Music lists and plays the board's `music/` folder over a sealed, ranged `GET /media` (32 KiB at most per request). Checked on the Waveshare P4 in real Chrome.
- **Not built:** ICY now-playing text in the browser; songs kept in OPFS aren't visible to the Files app.

The browser mixes at 22,050 Hz mono, the S3 boards' rate (dev e9b6a8c8e).

### nikola-j — 2026-11-10

Closing: the ICY stream title landed with batch 9 on dev (f9db0f06c).
