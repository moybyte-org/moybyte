# #10 — Explore HTML/CSS-lite UI rendering on top of the native ESP32 renderer

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-27
- **Closed:** 2026-06-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/10

## Description

## Context

We removed LVGL and are now using native C display rendering. This appears to give us much faster render speed and better control over the visual layer.

Instead of returning to LVGL or attempting to run a full browser, we should explore a very small HTML/CSS-inspired declarative UI layer that compiles/renders into our native renderer.

The goal is **not** web compatibility. The goal is to let KidCode apps/screens be described using simple, familiar markup and styling while keeping the runtime fast and predictable on ESP32-class hardware.

## Goal

Prototype a tiny HTML/CSS-lite renderer that can parse a constrained subset of markup and styles, perform simple layout, and emit draw commands to the existing native C renderer.

Example target syntax:

```html
<screen>
  <box class="card">
    <text size="large">Hello KidCode</text>
    <button id="run">Run</button>
  </box>
</screen>

## Comments (1)

### nikola-j — 2026-06-26

**Decision needed: pursue HTML/CSS-lite UI rendering, or close it?** Honest read: the console UI is already served by the shared **indexed canvas** + the planned Picotron-style **desktop shell (#28)**. An HTML/CSS-lite layer means writing a parser + box-model renderer on top of the native renderer — significant work for unclear gain, and it competes with the existing UI approach.

**My recommendation:** **close as wontfix** unless there's a specific use you have in mind (e.g. rendering external/web content). **To decide:** name the use case, or say "close it."
