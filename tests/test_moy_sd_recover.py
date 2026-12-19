"""native/moy_sd/moy_sd_recover.h, compiled on the host: the policy that
brings a stuck SPI card back on the bus (moy_sd.c's THE STUCK CARD).

A card_init that fails gets an unstick pass and a retry, at most
MOY_SD_RECOVER_PASSES of them; a pass that finds no card answering idle ends
the retries, and a card that answered idle and still fails is the stuck one,
whose power the bring-up then has cut."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_MAIN = r"""
#include <stdio.h>
#include "moy_sd_recover.h"

typedef struct {
    int fails;          // card_inits that fail before one succeeds (-1: all)
    int answers;        // unstick passes that find the card idle (-1: all)
    int inits, unsticks;
} card_t;

static int init(void *c_) {
    card_t *c = c_;
    c->inits++;
    return c->fails < 0 || c->inits <= c->fails ? 0x107 : 0;
}

static bool unstick(void *c_) {
    card_t *c = c_;
    c->unsticks++;
    return c->answers < 0 || c->unsticks <= c->answers;
}

int main(void) {
    static const int cases[][2] = {{0, -1}, {1, -1}, {2, -1}, {-1, 0}};
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        card_t c = {cases[i][0], cases[i][1], 0, 0};
        int passes;
        bool stuck;
        int err = moy_sd_init_recovering(init, unstick, &c, &passes, &stuck);
        printf("%d %d %d %d %d\n", err, passes, c.inits, c.unsticks, stuck);
    }
    static const unsigned char quiet[] = {0xff, 0xff, 0xff};
    static const unsigned char idle[] = {0xff, 0xff, 0x01, 0x00};
    static const unsigned char busy[] = {0xff, 0x00, 0x01};
    printf("%u %u %u\n", moy_sd_r1(quiet, 3), moy_sd_r1(idle, 4), moy_sd_r1(busy, 3));
    return 0;
}
"""


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    if shutil.which("cc") is None:
        pytest.skip("no host C compiler")
    d = tmp_path_factory.mktemp("moy_sd_recover")
    (d / "main.c").write_text(_MAIN, encoding="utf-8")
    exe = d / "main"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(ROOT / "native" / "moy_sd"),
                    str(d / "main.c"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
    return out.split("\n")


def test_a_card_that_initialises_takes_no_pass(run):
    assert run[0] == "0 0 1 0 0"


def test_a_card_the_bus_brings_back_is_up(run):
    assert run[1] == "0 1 2 1 0"


def test_a_card_that_answers_idle_and_still_fails_is_stuck(run):
    """One pass, then the power cut: the bus is not tried again."""
    assert run[2] == "263 1 2 1 1"


def test_an_empty_slot_is_not_stuck(run):
    assert run[3] == "263 1 1 1 0"


def test_the_r1_is_the_first_byte_with_its_top_bit_clear(run):
    assert run[4] == "255 1 0"
