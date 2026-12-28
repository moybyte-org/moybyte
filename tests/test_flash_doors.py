"""Flash from a task whose stack is in PSRAM hangs the console: the cache is off
for the read, and the stack with it (native/moy_kernel/moy_nvs.h). NVS has one
door, which refuses such a task; the files that use flash itself are named
here, each with what keeps it on an internal stack."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NVS = re.compile(r"(?<!moy_)\bnvs_open\w*\(")
FLASH = re.compile(r"\besp_(?:partition_(?:read|write|erase)\w*|flash_\w+|ota_(?:begin|write|end|(?:set|mark)_\w+))\(")

# Who may use flash itself, and on which task it does.
USES_FLASH = {
    "native/moy_store/moy_kvfs.c": "reads through a map; a write hops off a PSRAM stack (moy_kvfs_raw)",
    "native/moy_kernel/moy_loop_board.c": "the loop's task: a new image confirmed",
    "native/moy_kernel/moy_trial_board.c": "a trial's end: its own task's internal stack, or the VM's",
    "native/moy_net/moy_net_port.c": "an update: the VM's task, or the recovery floor's",
}


def _sources():
    """The boards' own C: not the vendored runtime, not the installer (an app
    with no PSRAM task), not a build's copy."""
    for p in sorted((ROOT / "native").rglob("*.[ch]")):
        rel = p.relative_to(ROOT).as_posix()
        if not rel.startswith(("native/moy_wasm/", "native/moy_installer/")) and "/.staged/" not in rel:
            text = re.sub(r"//[^\n]*|/\*.*?\*/", "", p.read_text(errors="replace"), flags=re.S)
            yield rel, text


def test_nvs_has_one_door():
    around = [rel for rel, text in _sources() if NVS.search(text)]
    assert around == ["native/moy_kernel/moy_nvs.h"], "use moy_nvs_open (native/moy_kernel/moy_nvs.h)"


def test_who_uses_flash_is_named_with_its_task():
    assert {rel for rel, text in _sources() if FLASH.search(text)} == set(USES_FLASH)


def test_the_boot_animations_task_asks_the_kernel_for_no_kept_setting():
    """Its stack is in PSRAM; what it needs is handed to it (moy_boot_play_begin)."""
    text = dict(_sources())["native/moy_kernel/moy_boot_play.c"]
    assert not re.findall(r"\bmoy_kernel_(?:light|volume_kept|boot_anim_kept|card_kept|turn_kept)\(", text)


def test_no_file_uses_a_freertos_timer():
    """One use links its timer task in: 2.4 KB of internal SRAM on every console,
    beside the esp_timer task that runs anyway."""
    assert [rel for rel, text in _sources() if re.search(r"\bxTimer\w+\(", text)] == []
