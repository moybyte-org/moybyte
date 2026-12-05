"""tools/patch_hosted_rx_psram.py: ESP-Hosted's copy of a received frame is
taken from PSRAM first, every hunk or none."""

import pytest

from tools import patch_hosted_rx_psram as p

STOCK = (
    '#include "string.h"\n'
    '#include "sdio_drv.h"\n'
    '#include "sdio_reg.h"\n'
    "\n"
    "\t\t} else if((buf_handle->if_type == ESP_STA_IF) ||\n"
    "\t\t\t\t(buf_handle->if_type == ESP_AP_IF)) {\n"
    "\t\t\tif (chan_arr[buf_handle->if_type] && chan_arr[buf_handle->if_type]->rx) {\n"
    "\t\t\t\t/* TODO : Need to abstract heap_caps_malloc */\n"
    "\t\t\t\tuint8_t * copy_payload = (uint8_t *)g_h.funcs->_h_malloc(buf_handle->payload_len);\n"
    "\t\t\t\tassert(copy_payload);\n"
)


def _tree(tmp_path, text):
    f = tmp_path / p.FILE
    f.parent.mkdir(parents=True)
    f.write_text(text, encoding="utf-8")
    return f


def test_the_copy_is_taken_from_psram_first(tmp_path):
    f = _tree(tmp_path, STOCK)
    assert p.apply(str(tmp_path)) == "patched"
    out = f.read_text(encoding="utf-8")
    assert "g_h.funcs->_h_malloc(buf_handle->payload_len)" not in out
    assert out.index("MALLOC_CAP_SPIRAM") < out.index("MALLOC_CAP_INTERNAL")
    assert '#include "esp_heap_caps.h"' in out


def test_a_patched_tree_is_left_as_it_is(tmp_path):
    f = _tree(tmp_path, STOCK)
    p.apply(str(tmp_path))
    once = f.read_text(encoding="utf-8")
    assert p.apply(str(tmp_path)) == "already"
    assert f.read_text(encoding="utf-8") == once


def test_a_component_that_changed_shape_is_refused_and_not_written(tmp_path):
    f = _tree(tmp_path, STOCK.replace("(buf_handle->payload_len);", "(buf_handle->payload_len );"))
    before = f.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        p.apply(str(tmp_path))
    assert f.read_text(encoding="utf-8") == before
