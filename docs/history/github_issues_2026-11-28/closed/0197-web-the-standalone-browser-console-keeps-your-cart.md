# #197 — Web: the standalone browser console keeps your carts (local store, no account)

- **State:** CLOSED
- **Labels:** maturity:idea, area:carts, area:webview
- **Author:** nikola-j
- **Created:** 2026-08-14
- **Updated:** 2026-08-25
- **Closed:** 2026-08-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/197

## Description

## One line

The moybyte website should be an **editable console**: you make a game in the browser, close the tab, come back, and it is still there — with no board and no account.

## Why it is its own issue

This is one of two web modes the owner named (2026-08-14). They share the wasm head and share nothing else:

| | store lives | needs |
|---|---|---|
| **this issue** — moybyte.com, standalone | in the **browser** | persistence, eventually an account |
| **mode 2** — page served *from a console* | on the **board** | a remote `carts_store` backend + device endpoints |

Mode 2 is the [#100](https://github.com/moybyte-org/moybyte/issues/100) web-view successor and is being built now; it needs no browser store at all, because the store it edits is the console's. This one is the opposite: no board anywhere, so the browser has to keep the carts.

Distinct from **#195** (play/remix a *gallery* cart in the browser), which is about reading #123's public index — it shares the "open in the editor" seam but says nothing about where a kid's own work is kept.

## The shape

`carts_store` is an injected seam on every tier, so the console needs no new concept — this is a backend behind the existing interface, exactly as mode 2's device-backed one is.

- **Substrate:** OPFS vs IndexedDB — the moycore plan §9 lists this as open. OPFS is file-shaped (which `moy_carts` already is) and is the better fit if the target browsers have it; IndexedDB is the compatible floor.
- **Seeding:** a first visit should not be an empty shelf. The seed carts already ship in the build.
- **Export/import:** a `.moy` in and out of the page is the escape hatch that makes "no account" survivable — and it is also how a browser cart reaches a board before any sync exists.

## What it does NOT include

**Accounts, sync and cloud storage.** The owner's call: *"would probably need an account or similar at some point, but not now."* Local-only, and honest about it — a kid who clears site data loses their work, which is exactly why export matters more here than it does on a board.

## Why not now

Mode 2 gets webview parity back, which is the thing currently missing from the tree. This one adds a capability nothing has yet, and its hardest question (durability without an account) is a product question, not a technical one.

## Comments (3)

### nikola-j — 2026-08-25

**Mode 2's push half shipped** (branch `wasm-sync`, commit `782fa86`): a page served from a board now writes BACK. `runtime/moy_sync.py` is the one body — the browser-side `StoreWatcher` (a ~1/s stat-sweep of the wasm VFS; no store hooks, so every writer is caught by construction), the `POST /sync` wire (commit-shaped batches under the transport's 64KB cap; big files chunk + publish atomically), and `apply_ops`, shared verbatim by the board endpoint (`moy_webhost`), the dev twin (`serve.py --carts DIR`) and the CI convergence harness (`tests/test_sync_convergence.py` — two real stores, drop-and-reattach, a two-sided collision, both journals still replayable).

Per-file last-writer-wins, journals stay home in both directions, and a batch that changes the shelf fires `ws.rescan_carts()` — verified on the Guition's glass with real headless Chrome: Make → +New clicked in the browser, the cart landed on the TF card AND on the live launcher, no reboot anywhere (`test_guition_on_glass.py` grew the sync test, 11/11).

The write endpoint takes an optional `pin` (403 without it; the page forwards `?pin=`) but the boards pass none today — same standing as the open read half; wiring a PIN into the Settings row's displayed URL is the named follow-up before this points at a classroom.

Mode 1 (this issue's browser-local store) stays open and untouched — the sync push is exactly the mode-2 half of the table above.

### nikola-j — 2026-08-25

**Owner decisions, 2026-08-25** (recorded from the design discussion so they are not re-litigated):

**The two modes are total — no crossover.** A page served FROM a board always uses the board's store (no browser-local store, no merge question); a page on moybyte.com always uses the browser-local store, with `.moy` export/import and the p8 converter as its escape hatches. This kills the `StoreWatcher.rebase()` ambiguity before it exists — a board-served page never has a second source of truth. Mode 1's browser-local persistence (#193) is greenlit and should be cheap now: the watcher already does change detection, so an OPFS/IndexedDB mirror is a second apply target for the same sweep that feeds `POST /sync`.

**Wasm mode is a SWITCH, not a session.** Deliberately not automated — no heartbeat, no presence detection, no timeout: the WEB CONSOLE toggle itself is the mode. While ON, the glass parks on a connection screen with a turn-off button; the browser owns authoring. The page (when board-served) gets a **PLAY ON DEVICE** button that launches the current cart on the glass — cart exit returns to the connection screen, toggle-off returns the console. This dissolves the two-writer collision class instead of presenting it (the glass never authors while the browser does), and it stays safely clear of the buried docked-mode machinery precisely because there is no session object — just a toggle. The full-access-with-editing-disabled variant (device-hosts-multiplayer: a friend joins from a phone) is the recorded future, deliberately not built.

**Consent: PIN + QR.** The webhost surface shows a QR encoding url+pin (tap to reveal the address as text — the IP barely fits the row), the page arrives paired via `?pin=`. The endpoint-side gate already ships; this is its display half.

**The screenshot verb is DROPPED** (moycore plan §9 amended in-tree): the wasm head covers show-and-tell; the capture job dies with the mirror, as §3.2 priced in.

**Still OPEN, explicitly:** whether the #108 user-files layer (drawings, Writer/Sheets docs) joins sync — it needs the pull half too (carts.json does not ship `files/`), so it is a real slice awaiting an owner call, not a flag.

### nikola-j — 2026-08-25

**DONE — both web modes shipped** (branch `wasm-sync`, merged to `dev`). The two-mode table this issue drew is now real, with no crossover:

| | store lives | state |
|---|---|---|
| **this issue** — moybyte.com, standalone | in the **browser** (OPFS) | shipped (#193) |
| **mode 2** — page served from a console | on the **board** | shipped (the 3.4 sync RPC) |

Where a page is served from decides its store, once, at boot (`moy_store.probeMode`). A board-served page pulls the board's store and writes back via `POST /sync`; a static-host page keeps carts + drawings in OPFS and survives a reload. `carts_store` stayed the single injected seam — no new console concept.

Shipped alongside: the wasm-mode **switch** (WEB CONSOLE parks the glass on a QR connection screen; **PLAY ON DEVICE**), the **pin** gating every read and write with an in-page prompt, the journal at the store of record, and a **root registry** that made "a syncable store" data — so the user-files layer became a first-class synced/persisted root with no new plumbing, and a future store is one descriptor.

Deliberately NOT built (recorded, not lost): device-hosts-multiplayer (a friend joins from a phone) — the switch's mechanism-free "either wasm or not" design was the owner's call over that. **Accounts** remain the one future product question this issue named ("would probably need an account at some point, but not now") — out of scope here.

Closing: the local-only, no-account console this issue asked for exists.
