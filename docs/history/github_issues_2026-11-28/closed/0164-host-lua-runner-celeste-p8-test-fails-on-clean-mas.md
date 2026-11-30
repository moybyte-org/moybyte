# #164 — Host lua runner: celeste p8 test fails on clean master — 'function' object has no attribute 'remove' (lupa env drift?)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-27
- **Updated:** 2026-07-27
- **Closed:** 2026-07-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/164

## Description

`tests/test_p8_lua_port.py::test_celeste_plays_under_the_lua_runtime` fails deterministically on clean master (verified via stash on `d3a96f1`, 2026-07-27, during the #163 session — unrelated to that work):

```
Moybyte frame error: AttributeError: 'function' object has no attribute 'remove'
```

The shim's `del` is pure Lua (`tools/p8_lua_port.py:385`: `table.remove(t, i)`), so the error means **the name `table` resolved to a Python function object inside the sandboxed env** — pointing at `runtime/lua_host.py`'s stdlib sandboxing interacting badly with the installed lupa (the venv is `--system-site-packages`; system lupa is **2.8**, and the Lua-5.4 pin + sandbox env were built against an older one). The last recorded green for this test predates today.

To triage: pin/record the lupa version the sandbox was written against, reproduce under it, then either adapt `lua_host` to 2.8's env semantics or pin the dep in `pyproject`. Note the on-device `moy_lua` runtime is unaffected (vendored Lua, no lupa).

## Comments (1)

### nikola-j — 2026-07-27

Fixed — and the filed theory was WRONG, worth the correction: not lupa drift. The #78 `table()` cart verb clobbered Lua's `table` **library** (both runners inject every api verb as a global), so the p8 shim's `del` → `table.remove` called `.remove` on the injected Python closure. CI "passed" only because lupa is absent there and the test skips; the device roster "worked" only because the title screen never calls `del()` — real gameplay was broken on-device too.

Fix: the verb registers as `moy_table_verb` and both preludes graft it onto the library via a metatable `__call` — `table.insert/remove` AND `table("scores")` both work, host + device (staged to both boards). Pinned by a dual-role host test (fails on old code) and a spike grep over both runners; verified on the P4 by exec'ing `table.remove` inside the LIVE celeste VM (clean, no frame errors). `table` is the only api/stdlib collision (`print` shadows Lua's print deliberately — it is the drawing verb).
