"""The station's transmit power (moy_net.h): every attempt of a join asks for
the board's cap, which is full power but where a board names less, whatever
refused the last one and whatever an older version remembered; and what the
driver says of a loss and of a scan."""

import ctypes
import os
import re
import shutil
import subprocess

import pytest

from runtime import net_binding as moy_net

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NET = os.path.join(ROOT, "native", "moy_net")
PLATFORM = os.path.join(ROOT, "native", "moy_kernel")
C3 = os.path.join(ROOT, "firmware", "esp32c3_zero", "boards", "MOYBYTE_C3_ZERO",
                  "mpconfigboard.cmake")
BEACON, NO_AP = 200, 201


@pytest.fixture(scope="module")
def lib():
    try:
        return moy_net._lib()
    except ImportError as e:
        pytest.skip(str(e))


def test_the_log_says_a_loss_its_signal_and_an_absence_ever_more_rarely(lib):
    def line(since, why, rssi):
        b = ctypes.create_string_buffer(80)
        n = lib.moy_net_host_lost_line(b, 80, since, why, rssi)
        assert n == len(b.value)
        return b.value.decode()
    assert line(0, BEACON, -71) == "Wi-Fi lost, reason 200, last signal -71 dBm"
    assert line(300000, NO_AP, -71) == "Wi-Fi away for 5 min, reason 201, last signal -71 dBm"
    assert line(0, NO_AP, 0) == "Wi-Fi lost, reason 201"
    assert len(line(0xFFFFFFFF, 255, -126)) < 80

    said, at = 0, []
    for t in range(0, 6 * 3600000, 8000):               # a retry every 8 s, six hours
        if lib.moy_net_host_say_due(t, said):
            said = t
            at.append(round(t / 60000))
    # Each a retry late at most: 5 min, doubled to an hour, then hourly.
    want = [5, 10, 20, 40, 80, 140, 200, 260, 320]
    assert len(at) == len(want) and all(0 <= g - w <= 2 for g, w in zip(at, want)), at


def test_a_scan_that_did_not_run_is_no_empty_street(lib):
    """moy_net.wifi_scan's answers: a count, none among them, only from a scan
    that ran to its end; the radio down, or busy with its joins, is an errno."""
    count, errno_ = lib.moy_net_host_scan_count, lib.moy_net_host_scan_errno
    assert count(0, 0) == 0 and count(4, 0) == 4 and count(4, 1) == 4
    assert [errno_(n) for n in (0, 4)] == [0, 0]
    assert errno_(count(0, 1)) == 16                    # EBUSY: each one was cut short
    assert errno_(-1) == 100 and errno_(-4) == 5        # ENETDOWN, EIO


def _wifi_c():
    with open(os.path.join(NET, "moy_wifi.c"), encoding="utf-8") as f:
        return f.read()


# moy_wifi.c's connect_now() over a radio that only writes down what it is
# asked: six attempts, the driver stopped and started, six more.
HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
#include "moy_net.h"
#define ESP_OK 0
#define STALL_MS 1
static uint8_t s_txp_set, s_txp_capped;
static volatile uint8_t s_stall;
static void *s_retry = NULL;
static int esp_wifi_set_max_tx_power(int8_t q) { printf("ask %%d\n", q); return ESP_OK; }
static int esp_wifi_connect(void) { printf("connect\n"); return ESP_OK; }
static void schedule_retry(void) {}
static void esp_timer_stop(void *t) { (void)t; }
static void esp_timer_start_once(void *t, uint64_t us) { (void)t; (void)us; }
%(connect_now)s
int main(void) {
    for (int i = 0; i < 6; i++) connect_now();
    s_txp_set = 0;
    printf("started again\n");
    for (int i = 0; i < 6; i++) connect_now();
    printf("capped %%d\n", s_txp_capped);
    return 0;
}
"""


@pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")
@pytest.mark.parametrize("board", ["a board with a cap", "every other board"])
def test_every_attempt_goes_out_at_the_boards_cap(board, tmp_path):
    """The SuperMini's image asks its 8.5 dBm at the first attempt of each
    start and holds it; a board that names no cap never asks the driver, which
    stays at its own maximum."""
    fn = re.search(r"^static void connect_now\(void\) \{\n.*?^\}\n", _wifi_c(), re.M | re.S)
    (tmp_path / "t.c").write_text(HARNESS % {"connect_now": fn.group(0)})
    flags = []
    if board == "a board with a cap":
        with open(C3, encoding="utf-8") as f:
            flags = ["-D" + re.search(r"MOY_WIFI_TXP_CAP=\w+", f.read()).group(0)]
    subprocess.run(["cc", "-Wall", "-Werror", "-Wno-unused", "-I", NET, "-I", PLATFORM, *flags,
                    "-o", str(tmp_path / "t"), str(tmp_path / "t.c")], check=True)
    got = subprocess.run([str(tmp_path / "t")], capture_output=True, text=True,
                         check=True).stdout.splitlines()
    ask = ["ask 34"] if flags else []
    want = ask + ["connect"] * 6
    assert got == want + ["started again"] + want + ["capped %d" % bool(flags)]


def test_nothing_else_sets_the_stations_power_and_nothing_remembers_one():
    """An older version kept a lowered power per network in NVS
    (`moy_wifi`/`txp`): a board that holds one joins at its cap."""
    src = _wifi_c()
    assert src.count("esp_wifi_set_max_tx_power(") == 1
    keys = set(re.findall(r'nvs_\w+\(\w+, (\w+|"[^"]*")', src))
    names = dict(re.findall(r'#define (\w+_KEY) "(\w+)"', src))
    assert keys and "txp" not in {names.get(k, k.strip('"')) for k in keys}
