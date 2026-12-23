"""An ESP32-S3's compare-and-set is not atomic between its cores in external
RAM, where a native module's data is: the build refuses a module that has one,
naming its functions, unless the module says its words are not shared
(sdk/include/moybyte/atomics.h, tools/elf_cart.py's external_cas)."""

import pytest

from tools import elf_cart

SHARES = """
#include <pthread.h>
#include "moybyte/atomics.h"
%s
static int word, other;
__attribute__((noinline)) int take_it(int *w) { return %s; }
static void *beside(void *a) { take_it(&word); return a; }
int main(void) {
    pthread_t t;
    pthread_create(&t, 0, beside, 0);
    take_it(&word);
    __atomic_store_n(&other, 1, __ATOMIC_RELEASE);
    return __atomic_load_n(&other, __ATOMIC_ACQUIRE);
}
"""
SAID = "MOYBYTE_ATOMICS_NOT_SHARED;"


def _build(tmp_path, chip, how, says=""):
    if not elf_cart.available(chip):
        pytest.skip("no toolchain for " + chip)
    src = tmp_path / "m.c"
    src.write_text(SHARES % (says, how))
    return elf_cart.build_module([str(src)], chip, str(tmp_path / "m.elf"), signed=False)


@pytest.mark.parametrize("how", ("__atomic_exchange_n(w, 1, __ATOMIC_ACQUIRE)",
                                 "__atomic_fetch_add(w, 1, __ATOMIC_RELAXED)",
                                 "__sync_bool_compare_and_swap(w, 0, 1)"))
def test_an_s3_module_with_a_compare_and_set_is_refused_by_name(tmp_path, how):
    with pytest.raises(elf_cart.ToolError) as said:
        _build(tmp_path, "esp32s3", how)
    assert "take_it" in str(said.value) and "pthread mutex" in str(said.value)


def test_a_module_that_says_its_words_are_not_shared_is_built(tmp_path):
    _build(tmp_path, "esp32s3", "__atomic_fetch_add(w, 1, __ATOMIC_RELAXED)", SAID)


def test_a_mutex_and_atomic_loads_and_stores_are_built(tmp_path):
    _build(tmp_path, "esp32s3", "*w")


def test_a_p4_s_atomics_are_whole_in_external_ram(tmp_path):
    _build(tmp_path, "esp32p4", "__atomic_exchange_n(w, 1, __ATOMIC_ACQUIRE)")
