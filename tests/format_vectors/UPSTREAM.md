# moy-spec format vectors — vendored

`format.json` is copied unmodified from
[moy-spec](https://gitlab.com/moybyte-group/moy-spec)'s `conformance/format.json`.

| | |
|---|---|
| vendored at | `a3fce28` (a level-2 host's cases, 2026-12-01) |

SPEC.md §13 says how a host compares a manifest's `format` with its own level;
each case gives a `format`, the host's level and the verdict: `runs`, `newer`
(refused as a newer console's cart) or `not moy`. `tests/test_cart_format_level.py`
holds `runtime/run/player_fit.py`'s `_format_newer` to every case: a `newer`
case is refused, and every other runs, `not moy` included, because a `format`
that names no level is a Moybyte cart here.

## Re-vendoring

```sh
cp ../../moy-spec/conformance/format.json .
```
