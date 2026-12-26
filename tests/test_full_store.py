"""A store with no room left: a cart opens on it all the same."""
import pytest

from runtime import moy_catalogue, moy_journal
from tests.test_undo_everywhere import _cart, _open


def _recover(monkeypatch, rc):
    """A save was cut, and putting it right meets errno `rc`."""
    def fail(_path):
        raise OSError(rc, "refused")
    monkeypatch.setattr(moy_journal, "journal_recover", fail)


def test_a_cart_opens_with_no_room_to_put_a_cut_save_right(tmp_path, monkeypatch):
    ws = _open(tmp_path, "blocks", "blocks")
    h = _cart(ws)["h"]
    _recover(monkeypatch, 28)
    assert moy_catalogue.load(h)["blocks"]
    _recover(monkeypatch, 5)
    with pytest.raises(OSError):
        moy_catalogue.load(h)
