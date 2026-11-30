# #240 — UI: masked password fields (secret key on ui.field)

- **State:** CLOSED
- **Labels:** maturity:idea, area:input, area:launcher
- **Author:** nikola-j
- **Created:** 2026-10-19
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/240

## Description

The Wi-Fi password field in Settings shows the password in clear text. On 2026-10-19 the owner decided it should be masked (look review quick call m18): one bullet per character, the last typed character visible for about 1 s, and an eye toggle at the field's right edge.

The UI API is public (moy-spec), so the change starts there:
- A new override key on `ui.field`, for example `secret`, added to the override block `moy_ui_over_t`. It is packed in `runtime/ui.py` `_over`, and the block is append-only so existing callers still parse.
- The Lua face (`native/moycore/moycore_ui.h`) and the wasm `ui_field` row both get the key.
- The engine (`native/moy_ui/moy_ui_api.c`) draws the bullets. A per-field timer in the context reveals the last typed character, and the eye adds a focus and tap stop that toggles the reveal.
- Python, Lua and wasm must draw identical pixels, and a golden pins each.

Then Settings' password row passes `secret`.

## Comments (1)

### nikola-j — 2026-11-27

Folded into #353, the one checklist of small fixes (owner, 2026-11-27). What's left of this issue is its item there.
