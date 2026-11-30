# #239 — Input: an on-screen keyboard on the boards, for touch-only and gamepad text entry

- **State:** OPEN
- **Labels:** maturity:spec, area:input
- **Author:** nikola-j
- **Created:** 2026-10-19
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/239

## Description

# Input: an on-screen keyboard on the boards, for touch-only and gamepad text entry

**Status:** OPEN — spec. Sub-issue of the input tracker (#98). Owner decision, 2026-10-18: build it, as its own issue rather than inside the 2026-10 look phase (review round 3's D-24).
**Relates to:** #42 (the browser's phone soft keyboard: the page's ⌨ opens the OS keyboard — that stays the browser's answer), #38 (Wi-Fi setup), #58 (the P4 has no physical keyboard), the per-input key hints (docs/ui_api_2026-10.md).

## The gap

On a board with no keyboard — the Guition S3 (touch only), a P4 with no keyboard paired, or anyone playing with a gamepad — nothing can type. So a Wi-Fi password can't be entered, which blocks OTA and Get Carts, and neither can a Name, a Search or a cart title. The gamepad hints even say "A Done" / "A Connect" on a field nothing can fill. Today the only text-entry widget besides real keys is the block editor's number pad. Found by the 2026-10 look review, round 3 (scratchpad judged list, D-24).

## Shape (the phone-OS answer)

- **One engine keyboard**, drawn by the shared UI engine (native/moy_ui), so the shell and Python, Lua and compiled apps get it through the same field verb. It pops up when a text field takes focus and no keyboard is the input in use (the last-input-used tracking that drives the hints), and goes away on Done/Back.
- **Touch:** tap keys; layouts for letters, numbers/symbols, and shift; a password field hides by default with a show toggle.
- **Gamepad / trackball:** the keyboard is a focus grid — d-pad moves, A types, B backspaces, Start is Done, a shoulder toggles the layout — so the same keyboard serves pad-only play.
- **Grows from what exists:** the block editor's number pad.
- **Theme-styled** (the look's keys, depth and marks), sized per metric class (320×240 handheld vs desk), and it never covers the field it types into (the field scrolls into view above it).
- **Until it lands:** a text field on a board with no keyboard says "Pair a keyboard to type" instead of a false "A Done" hint (small, separate fix).

## Size

About 3–5 days: the engine part and its layouts, the focus-grid navigation, the field integration and hint wiring, host tests per input profile, and on-glass checks on the Guition S3 (touch) and a P4.

## Comments (1)

### nikola-j — 2026-11-27

2026-11-27: the CoreS3 SE (gamepad, no keyboard) makes this a setup blocker: on glass it cannot type a Wi-Fi password, its name or the console password (it pairs a browser by QR, and the paired browser's Terminal can run passwd). The alternative weighed today was Improv over the cable on the console boards (MOY_IMPROV and moybyte_patch_usj_improv on the USB-Serial/JTAG consoles: CoreS3, T-Deck, Guition S3, Guition P4, plus a console-side answerer beside device/zero_improv.py). Every console build declines it today, because 'a console with a screen sets its Wi-Fi on glass'. The owner chose to wait until after v0.21 and decide then: maybe this keyboard makes Improv unnecessary.
