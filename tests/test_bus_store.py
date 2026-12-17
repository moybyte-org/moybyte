"""`device/bus_store.py`'s store choice, EXECUTED: the card when it takes the
store, the internal flash when it does not, and the internal flash without
the card ever attached where Settings' Use SD card is off."""

import sys
import types

import pytest

from device import bus_store

FLASH = "/moy/carts"
FLASH_UPDATE = "/moy/update"


class _Boot:
    def __init__(self, root):
        self.root = root
        self.calls = []
        self.lines = []

    def say(self, line):
        self.lines.append(line)

    def load_carts(self, store, seed, root=None, session=None, media="SD",
                   fallback_root=None):
        self.calls.append(dict(root=root, session=session, media=media,
                               fallback_root=fallback_root))
        return [{"title": "a"}], self.root if root is None else root


def _kernel(monkeypatch, on):
    k = types.ModuleType("moy_kernel")
    k.card = lambda *a: on
    monkeypatch.setitem(sys.modules, "moy_kernel", k)


@pytest.fixture
def store():
    return bus_store.BusStore(object(), [], FLASH, FLASH_UPDATE)


def test_a_card_that_takes_the_store_is_the_store(monkeypatch, store):
    _kernel(monkeypatch, True)
    boot = _Boot("/sd/moybyte/carts")
    _carts, root, ota = store.load(boot, None)
    assert root == "/sd/moybyte/carts" and ota is None and store.on_sd
    assert boot.calls[0]["media"] == "SD" and boot.calls[0]["session"] is not None


def test_a_card_turned_off_in_settings_is_never_attached(monkeypatch, store):
    _kernel(monkeypatch, False)
    boot = _Boot("/sd/moybyte/carts")
    _carts, root, ota = store.load(boot, None)
    assert root == FLASH and ota == FLASH_UPDATE and not store.on_sd
    assert boot.calls == [dict(root=FLASH, session=None, media="flash", fallback_root=None)]
    assert boot.lines == ["SD: turned off in Settings -- carts on internal flash"]
