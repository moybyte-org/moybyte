# moy-spec touch vectors — vendored

`touch.json` is copied unmodified from
[moy-spec](https://gitlab.com/moybyte-group/moy-spec)'s `conformance/touch.json`.

| | |
|---|---|
| vendored at | `a3fce28` (touch.json added there, 2026-12-01) |

SPEC.md §7.3 says which slot each finger takes: the pointer's in `touch(0)`,
every other in the lowest free of 1 to 4 from press to lift. Each case is a
run of ticks, the contacts down (and tapped) before each and the answers of
`touch(0)` .. `touch(4)` after it. `tests/test_touch_slots.py` holds the input
table's slots (`native/moy_input/moy_input.h`, CART SLOTS) to slots 1 to 4 of
every case; slot 0 is the pointer, which moy_touch.h's THE PRIMARY binds.

## Re-vendoring

```sh
cp ../../moy-spec/conformance/touch.json .
```
