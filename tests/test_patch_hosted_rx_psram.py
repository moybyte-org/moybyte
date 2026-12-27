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


HEAD = "#define MAX_PAYLOAD_SIZE (1536)\n#define HOSTED_MEM_ALIGNMENT_64     64\n"


def _tree(tmp_path, text, head=HEAD):
    for name, body in ((p.LINE_FILE, head), (p.FILE, text)):
        f = tmp_path / name
        f.parent.mkdir(parents=True)
        f.write_text(body, encoding="utf-8")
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


def test_a_transport_buffer_starts_on_the_configured_cache_line(tmp_path):
    _tree(tmp_path, STOCK)
    p.apply(str(tmp_path))
    head = (tmp_path / p.LINE_FILE).read_text(encoding="utf-8")
    assert "HOSTED_MEM_ALIGNMENT_64     CONFIG_CACHE_L2_CACHE_LINE_SIZE" in head


def test_a_tree_patched_before_the_line_was_gets_it(tmp_path):
    f = _tree(tmp_path, p.patch_text(STOCK))
    assert p.apply(str(tmp_path)) == "patched"
    assert f.read_text(encoding="utf-8") == p.patch_text(STOCK)
    assert p.LINE_HUNK[1] in (tmp_path / p.LINE_FILE).read_text(encoding="utf-8")


def test_a_port_that_names_the_line_another_way_is_refused(tmp_path):
    f = _tree(tmp_path, STOCK, "#define HOSTED_MEM_ALIGNMENT 64\n")
    with pytest.raises(SystemExit):
        p.apply(str(tmp_path))
    assert f.read_text(encoding="utf-8") == STOCK
