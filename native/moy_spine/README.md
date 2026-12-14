# moy_spine — the kernel's spine, native

The data half of the kernel's spine, in C (#224 sprint 2; the design record is
`docs/history/kernel_spine_2026-10.md`):
`tests/spine_twin.py` is its Python oracle, call for call, and
`tests/test_moy_spine.py` pins both. It is built the three ways
`native/moy_index/` is (see its README), with no hook: every image, the
desktop MicroPython and the CPython host (`runtime/host/moy_spine_binding.py`, which
the `runtime` package registers as `moy_spine`) run it;
`tools/native_check.py --component spine` runs its host suite and
sanitizers.

| file | what it is |
|---|---|
| `moy_htab.h`, `moy_htab.c` | the handle table: `gen << 12 \| kind << 8 \| slot`, never 0, generation-checked, lowest-first reuse. Unkinded (kind 0, 12 bits of slot) it is `native/moy_index`'s slot bookkeeping too |
| `moy_route.h`, `moy_route.c` | the app registry (a kinded `moy_htab`), the back-stack, the return records and `route()`, and the kernel's own copies of them and of the settings rows (`moy_spine_kernel`) |
| `moy_settings.h`, `moy_settings.c` | system/settings as rows of JSON text, the count of changes since it was last clean, the saver a flush writes the file through, and the plain-text file's one reader and one writer (`Settings.load_file`, `Settings.file`), which `runtime/carts/moy_docs.py` and the C shell's `settings` both call; and THE APPS' PREFS, a table of such stores, one an app's prefs namespace, each kept in its app's own folder |
| `moy_json.h`, `moy_json.c` | the kernel's JSON scanner, one body for the settings store, the cart store (manifests, journal lines, the seed roster) and the theme loader (`native/moy_ui/moy_theme.c`, which takes it as RFC 8259 alone and reads numbers in hundredths): spans walked in place, CPython's json.loads as the reference, and json.dumps's text for a span. `native/moy_store`'s fragment compiles it, since every image links the store |
| `moy_ledger.h`, `moy_ledger.c` | the strike ledger's slot (`runtime/shell/crash_guard.py`) as text in, text out: the edits `CrashGuard` makes, written as `json.dumps` would write them |
| `modmoy_spine.c` | the MicroPython binding: the module `moy_spine`, registered extensible so a Python module of that name on the path wins (how a suite runs the oracle on a VM). `Settings.set` encodes a value, marks the store dirty and flushes it through the rows' saver, the save hook behind a thunk, which it calls with the dump as a read-only memoryview over the flush's copy; `file_view()` is the file's text the same way, what a hook writes, so a write copies nothing the file's length into the Python heap; `kernel_settings(save, fresh)` is a view of the kernel's rows. `Prefs(save)` is the apps' prefs, `rows(ns)` a namespace's store as a Settings, each store's write landing through `save(ns)`, `agree(ns, text)` and `merge(ns, text)` THE MERGE (`moy_settings.h`), and `kernel_prefs(save, fresh)` a view of the kernel's. It also exports the allocator and a Prefs' C table to `native/moy_app`'s and `native/moy_net`'s bindings |
| `moy_str.h`, `moy_str.c` | the strings C draws, as data: `moy_str(id)` reads a language pack's entry or English, and a pack entry whose conversions differ from English's is refused (`native/moy_ui/README.md`). Here because every image links the spine and the kernel's floor draws these words with no toolkit; a pack's text lives in this file's own allocation (PSRAM on a board) |
| `strings/en.json`, `moy_str_table.h`, `moy_str_table.c` | English for every string C draws, by dotted id; the pair GENERATED from it by `tools/gen_os_table.py` (`tools/gen_os/style.py`) and committed (`tests/test_ui_tables.py` fails a stale pair) |
| `moy_sb.h` | the one byte builder, header-only: GROWN from a `moy_htab_mem_t` (doubled as it fills, NUL-terminated, a refused block sets `failed`) or FIXED in a caller's buffer (copies what fits, counts all, snprintf's rule). `tests/test_native_codecs.py` refuses a private builder anywhere else |
| `moy_codec.h` | base64 (binascii.a2b_base64's reading; padded or base64url out), hex and UTF-8 (`next`, `valid`, `whole`, `put`, `count`), header-only, each with one rule: UTF-8's is the strict one, and the outline font (`native/moy_gfx/moy_path.c`) keeps its own reading of what it refuses. `tests/test_native_codecs.py` refuses a private codec anywhere else; `fuzz_spine.c` holds the codecs and the builder to their properties |
| `moy_spine_host.c` | the allocator over calloc, and the table calls the header has only inline, for the ctypes binding (`runtime/host/moy_spine_binding.py`) |
| `fuzz_spine.c` | every component against a model with allocation failure injected, the scanner on raw and corrupted text, and the codecs and the builder on the raw input: libFuzzer or a seeded driver |

Every byte a component holds comes from the `moy_htab_mem_t` it is made with:
PSRAM under `modmoy_spine.c` on a board (`native/moy_kernel/moy_kernel.h`),
calloc on the host, a counting allocator under the fuzzer; the placement is
asserted in the sources. The one thing the binding keeps on the VM's heap is a
`Table`'s row objects, which the collector must see. An object frees its C
state in `__del__`.

A kind (an app id, a back-stack kind) is 1..15 bytes of any value, held as a
length and 15 bytes; the binding hands it back as an interned str, so `top()`,
`has()` and `index()` allocate nothing. Settings keys and values carry explicit
lengths, so a key may hold a NUL. `Settings.get` decodes a row afresh; null, the
booleans, small integers and strings without escapes are made in C, so a read
on the frame path does not go through the json module.

The nets are `tests/test_moy_spine.py`, `tests/test_moy_spine_twins.py` (the
suite on both desktop MicroPython builds, the VM-only properties, a random walk
against the Python twin, the scanner against CPython's json, the fuzz under the
sanitizers) and the spine trace in `tests/test_semantic_traces.py`, pinned over
the native module on both object models.
