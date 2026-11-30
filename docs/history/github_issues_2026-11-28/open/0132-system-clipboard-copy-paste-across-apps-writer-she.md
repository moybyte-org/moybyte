# #132 — System clipboard: copy/paste across apps (Writer / Sheets / code / Paint)

- **State:** OPEN
- **Labels:** area:editor, maturity:prototype, area:wm, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-09-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/132

## Description

# System clipboard: copy/paste across apps (Writer ↔ Sheets ↔ code editor ↔ Paint)

**Status:** OPEN — idea.
**Relates to:** #73/#58 (the windowed desk tier that makes cross-app paste visible), #89 (code editor clipboard), #88 (editors tracker), #78 (Writer/Sheets)

## One line

Every editor keeps its own deliberately-internal clipboard (`editors_code.py` — a plain string, for host/device parity), which was right when apps were one-at-a-time. On the desk tier Writer, Sheets, and the code editor sit side by side in windows — and copy in one, paste in another, doesn't exist.

## Shape

- **`ws.clipboard`** on the Workstation: a tiny typed holder — `{"kind": "text", ...}` or `{"kind": "pixels", w, h, data}` — with `set/get` verbs. No OS-clipboard integration anywhere; it's ours end-to-end, so host/device parity is preserved by construction.
- **Editors read THROUGH it, keeping their local behavior**: each editor's copy also writes `ws.clipboard`; paste prefers a foreign `ws.clipboard` entry newer than its local one, else the local. When no Workstation is attached (unit tests, embedding), the local-only behavior is exactly today's — zero test churn.
- **Text lane v1**: code editor ↔ Writer ↔ Sheets cells (Sheets paste of multi-line text can be naive v1: one cell). **Pixels lane v2**: Paint/Sprite region copy → paste into another cart's sheet or a drawing — this one is a genuinely magical kid moment ("steal the cat from sakura into MY game") and pairs with the closed #18 sprite-reuse story.
- **Web-view/host**: nothing extra — the clipboard lives console-side, so it works identically over the web transport.

## Non-goals (v1)

- No clipboard history/manager UI, no paste-between-devices (that's ESP-NOW territory, #99), no host-OS clipboard bridge (parity trap).

## Comments (1)

### nikola-j — 2026-09-20

## Text lane v1 shipped; the pixels lane is what is left (2026-09-20)

`ws.clipboard` exists in the shape this issue specified — `runtime/widgets.py:439`, built at `console.py:893`, a small typed holder carrying `kind`/`data`/`seq` (the seq bump is what lets a lane detect an update), with no host-OS bridge anywhere, so host/device parity holds by construction. It reaches apps as a granted capability, `ctx.clipboard` (`app_context.py:36`/`:103`/`:879`, `system_api.py:156`), and editors write through it while keeping their local behavior — exactly the read-through rule the body asked for.

**What is not done is the pixels lane.** The class says so itself: `kind` is `"text"` (v1) or `"pixels"` (*the planned Paint lane*), and only `put_text`/`text` are implemented — there is no `put_pixels`/`pixels`. `editors_paint_map.py:524` still copies a selected region into its own local `(w, h, bytes)` clipboard and `:544` stamps from it, so Paint-to-Paint works inside one editor and "steal the cat from sakura into MY game" still does not.

Re-scoping this issue to the v2 pixels lane, which is the half with the kid moment in it: `put_pixels(w, h, data)` + `pixels()` on the holder, Paint/Sprite region copy writing through it, and paste preferring a newer foreign entry over the local one — the same rule the text lane already follows.
