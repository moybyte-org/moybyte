// moy_tasks: every task the native tier starts, in one table -- its name,
// stack, priority, core and where its stack lives -- and the one call that
// starts one and the one that deletes it (moy_tasks.c). The threading model, what each may touch and
// through which lock, is native/moy_kernel/README.md's.
//
// THE TABLE (MOY_TASKS, board only): X(id, name, stack bytes, priority, core,
// stack in PSRAM, on a board that has it: moy_platform.h; MOY_TASK_NETPOOL is
// PSRAM too, from the net's pool where the board has one, moy_netpool.h). A value the table leaves to the spawner is MOY_TASK_GIVEN
// (moy_task_spawn_as passes it: a name, a stack, a priority or a core);
// MOY_TASK_CALLER takes the spawning task's core. A row whose stack the
// spawner hands in whole is moy_task_spawn_static's.
//
// Outside the table: MicroPython's own mp_task (moy_kernel.c's pinned copy of
// the port's), the panel flush's feeder (native/moy_flush, whose harness builds
// it with no board) and the P4 C6 driver's transmit task (native/p4/moy_c6).

#ifndef MOY_TASKS_H
#define MOY_TASKS_H

#include "moy_platform.h"

#if defined(MOY_ON_BOARD) && __has_include("py/mpconfig.h")
#include "py/mpconfig.h"        // the board's own values (mpconfigboard.h)
#endif

// -- the sizes and priorities the modules share with the table ----------------------

#define MOY_LOOP_TASK_STACK 4096
// The USB host's two (native/moy_usb/moy_usb_host.c), in the host's own block.
#define MOY_USB_LIB_STACK 3072
#define MOY_USB_CLI_STACK 4096
// A game's start, in the VM's task's place (native/moy_kernel/moy_game_boot.c).
#define MOY_GAME_STACK 12288
// NimBLE's host task, as ESP-IDF's nimble_port_freertos.h sizes and pins it
// (NIMBLE_HS_STACK_SIZE, NIMBLE_CORE). The P4s make it once, at the boot
// (native/moy_input/moy_ble_task.c); the S3s keep NimBLE's own.
#ifdef CONFIG_BT_NIMBLE_HOST_TASK_STACK_SIZE
#define MOY_NIMBLE_HOST_STACK CONFIG_BT_NIMBLE_HOST_TASK_STACK_SIZE
#else
#define MOY_NIMBLE_HOST_STACK 4096
#endif
#ifdef CONFIG_BT_NIMBLE_PINNED_TO_CORE
#define MOY_NIMBLE_HOST_CORE CONFIG_BT_NIMBLE_PINNED_TO_CORE
#else
#define MOY_NIMBLE_HOST_CORE 0
#endif
#ifndef MOY_INPUT_TASK_STACK
#define MOY_INPUT_TASK_STACK 2560          // the measured high water plus a margin
#endif
#define MOY_MEDIA_STACK (20u * 1024u)       // a frame's decode takes 16.7 KB of it
// The media task decodes what the speaker plays next, a few hundred ms ahead
// (MOY_MEDIA_PCM_FRAMES): above the bulk work beside it on core 0 (the http
// worker's TLS, a USB disk, the C6's transmit, the mic), below the flush.
#define MOY_MEDIA_PRIO 7
#define MOYCORE_SVC_PRIO 2
#if defined(MOY_ON_BOARD) && !defined(MOY_HAS_PSRAM)
// a Lua service's on a board without PSRAM (the C3 Zero), where its stack is
// internal SRAM: Moy Mesh's deepest after its start (its node key made) is
// under 3 KB of it
#define MOYCORE_SVC_STACK 8192u
// a shell runner's on a board without PSRAM (the C3 Zero), the SSH face's
// size there (native/moy_tty/moy_tty_sys.c, FACE_STACK): a job's runner and
// its arena are internal SRAM (what a face used of it: #41)
#define MOY_SH_RUN_STACK (12u * 1024u)
#else
#define MOYCORE_SVC_STACK 12288u
#define MOY_SH_RUN_STACK (24u * 1024u)      // a shell runner's (the SSH face's task's)
#endif
#ifndef MOY_PAKE_STACK
#define MOY_PAKE_STACK 8192                 // a sign-in's PAKE (native/moy_net/moy_webauth.c)
#endif
// The boot animation's (native/moy_kernel/moy_boot_play.c): a frame's
// triangle list is 6.5 KB of it. Core 0, the VM's being 1, one above the
// idle task (at the idle task's own it shares the idle task's ticks: fewer
// frames, and no faster boot, 2026-12-02). In PSRAM: internal SRAM taken
// beside the booting VM lowers its low water, and a block freed under the
// VM's lasting ones splits the free heap for good.
#define MOY_BOOT_PLAY_STACK (16u * 1024u)
#define MOY_BOOT_PLAY_PSRAM 1
#ifndef MOY_LIVE_STACK
#define MOY_LIVE_STACK 4096                 // the live socket's bridge (native/moy_net/moy_live.c)
#endif
#define MOY_TLS_STACK 4096                  // the secure door (native/moy_net/moy_tls_srv.c): 2.6 KB used by a full handshake
#ifndef MOY_WEB_STACK
#define MOY_WEB_STACK 12288                 // the webhost's server (native/moy_net/moy_webhost.c, THE SERVER'S TASK)
#endif
#ifndef MOY_AUDIO_CORE
#define MOY_AUDIO_CORE 1                    // the VM's, unless the board names one
#endif

#ifdef MOY_ON_BOARD
#include "esp_task.h"
#include "sdkconfig.h"

// The VM's task, and the kernel loop's that stands in for it (moy_kernel_int.h's
// MP_TASK_PRIORITY). On a P4 the VM's is one more while a native game is live
// (native/moy_elf/moy_os_proc.c, THE VM OVER A GAME'S LANES), so what runs
// beside the VM names this and never the caller's.
#define MOY_VM_PRIO (ESP_TASK_PRIO_MIN + 1)

#define MOY_TASK_GIVEN (-2)
#define MOY_TASK_CALLER (-1)

// The audio feeder: near the top, but under the esp_timer task where the two
// share a core, since at its priority a block's render held every timer
// callback for its length.
#if (MOY_AUDIO_CORE == 0 && defined(CONFIG_ESP_TIMER_TASK_AFFINITY_CPU0)) \
    || (MOY_AUDIO_CORE == 1 && defined(CONFIG_ESP_TIMER_TASK_AFFINITY_CPU1))
#define MOY_AUDIO_PRIO (ESP_TASK_TIMER_PRIO - 1)
#else
#define MOY_AUDIO_PRIO (configMAX_PRIORITIES - 3)
#endif

// A Lua service: core 0 on the P4s and on a single-core chip; core 1 on the
// S3s, the VM's (core 0 has the flush feed and fold, input and the radios),
// with its stack in PSRAM so a service holds no internal SRAM past its control
// block (the shares' internal cap, moy_play.h). Its task never touches flash
// itself: its file rows hop to the VM's task.
#if CONFIG_IDF_TARGET_ESP32P4 || CONFIG_FREERTOS_NUMBER_OF_CORES == 1
#define MOY_TASK_SVC_CORE 0
#define MOY_TASK_SVC_PSRAM 0
#else
#define MOY_TASK_SVC_CORE 1
#define MOY_TASK_SVC_PSRAM 1
#endif

// The USB host (native/moy_usb/moy_usb_host.c): the host library's
// daemon and the class drivers' client, their stacks in PSRAM. Neither runs
// with the cache off (the controller's interrupt is not IRAM-safe, and
// neither task touches flash), and the controller's DMA never reads a stack.
// The pointer plane's follower (native/moy_glass/moy_cursor.h, FOLLOW) runs
// on the core of the VM that spawned it, above it, so its stamp goes through
// the same core's cache as the shows' and lands while a frame paints. Its
// stack is PSRAM: it touches no flash, and it lives from the desk's first
// pointer to the reboot, so an internal one is the idle desk's for good.
// The ESP-NOW link's service (native/moy_net/moy_link.c, THE SERVICE) runs
// on core 0 above lwIP's task and below the WiFi driver's, its stack in
// PSRAM: it touches no flash, and the radio copies every frame it is handed.
// The PPA's bounce worker (native/p4/moy_ppa, P4 boards) runs on the VM's
// core, above it, its stack in PSRAM: it queues copies and scales, touches no
// flash, and lives from the boot to the reboot.
// The webhost's server (native/moy_net/moy_webhost.c, THE SERVER'S TASK) runs
// on core 0 at the bottom, its stack in PSRAM as the saver's and a shell
// runner's are: it reaches the store only through the store's lock and bus
// gate, and lives only while a console serves its browser console.
// The live socket's bridge (native/moy_net/moy_live.c) has its stack in PSRAM
// on a board with a screen, where a page opened late finds internal SRAM in
// use: it seals and sends, and touches no flash. A Zero's starts the radio
// for its page and keeps an internal one.
#if __has_include("moy_scr.h")
#define MOY_TASK_LIVE_PSRAM 1
#else
#define MOY_TASK_LIVE_PSRAM 0
#endif
// The speaker's feeder (native/moy_audio/moy_aud_out.c) has its stack in
// PSRAM, its mix block with it: the driver copies the block into
// its own DMA ring, the task touches no flash, and it lives from the
// boot to the reboot, beside both radios on the chip's own internal heap
// (THE SRAM BUDGET, native/moy_play/moy_play.h).
// The input task (native/moy_input/moy_input_task.c) has its stack in PSRAM:
// its passes read the touch and keyboard buses and touch no flash,
// and it lives from the boot to the reboot, beside both radios. It runs above
// the Lua services and the live socket's bridge, whose core it shares on the
// P4s: at their rank a busy one makes its passes a tick late each.
// A WebSocket's (native/moy_net/moy_sock.c), one while it is open, has the
// fetch's stack: its handshake over TLS is the same.
// The house's device (native/moy_net/moy_house.c), while it is paired or its
// page is open, has a PSRAM stack: its ciphers' and one frame's bytes, no flash.
// The `http` API's fetch (native/moy_net/moy_fetch.c) and the LoRa radio's
// task (native/moy_net/moy_lora.c) have PSRAM stacks for the same reason:
// neither touches flash, the radio's SPI moves its own buffers (never one
// on the stack), and both live as long as the desk holds the API.
#define MOY_TASKS(X) \
    X(LOOP, "moy_loop", MOY_LOOP_TASK_STACK, MOY_VM_PRIO, MOY_TASK_CALLER, 0) \
    X(INPUT, "moy_input", MOY_INPUT_TASK_STACK, ESP_TASK_PRIO_MIN + 3, 0, 1) \
    X(CURSOR, "moy_cursor", 3072, ESP_TASK_PRIO_MIN + 3, MOY_TASK_CALLER, 1) \
    X(BOUNCE, "moy_rb", 4096, 10, 1, 1) \
    X(AUDIO, "moy_audio", MOY_TASK_GIVEN, MOY_AUDIO_PRIO, MOY_AUDIO_CORE, 1) \
    X(MIC, "moy_mic", 3072, 6, 0, 0) \
    X(MIDI, "midi", 2560, 12, 0, 0) \
    X(MEDIA, "moy_media", MOY_MEDIA_STACK, MOY_MEDIA_PRIO, 0, 0) \
    X(FETCH, "moy_fetch", 6144, 5, 0, MOY_TASK_NETPOOL) \
    X(SOCK, "moy_sock", 6144, 5, 0, MOY_TASK_NETPOOL) \
    X(HOUSE, "moy_house", 5120, 5, 0, MOY_TASK_NETPOOL) \
    X(LORA, "moy_lora", 4096, 10, 0, 1) \
    X(RADIO, "moy_radio", 3072, ESP_TASK_TCPIP_PRIO + 1, 0, 1) \
    X(USBDISK, "usbdisk", 4096, 5, 0, 0) \
    X(USBLIB, "usb_lib", MOY_USB_LIB_STACK, 6, 0, 1) \
    X(USBCLI, "usb_cli", MOY_USB_CLI_STACK, 5, 0, 1) \
    X(SVC, "moy_svc", MOYCORE_SVC_STACK, MOYCORE_SVC_PRIO, MOY_TASK_SVC_CORE, MOY_TASK_SVC_PSRAM) \
    X(SH, "moy_sh", MOY_SH_RUN_STACK, MOY_VM_PRIO, MOY_TASK_CALLER, 1) \
    X(TTY, NULL, MOY_TASK_GIVEN, 1, 0, 1) \
    X(PAKE, "moy_pake", MOY_PAKE_STACK, 1, 0, 1) \
    X(LIVE, "moy_live", MOY_LIVE_STACK, 2, 0, MOY_TASK_LIVE_PSRAM) \
    X(TLS, "moy_tls", MOY_TLS_STACK, 1, 0, 1) \
    X(WEB, "moy_web", MOY_WEB_STACK, 1, 0, 1) \
    X(ELF, "moy_elf", MOY_TASK_GIVEN, MOY_TASK_GIVEN, MOY_TASK_GIVEN, 1) \
    X(TRIAL, "moy_trial", 6144, 5, 0, 0) \
    X(SAVE, "moy_save", 8192, ESP_TASK_PRIO_MIN + 1, 0, 1) \
    X(BOOT, "moy_boot", MOY_BOOT_PLAY_STACK, ESP_TASK_PRIO_MIN + 1, 0, MOY_BOOT_PLAY_PSRAM) \
    X(NIMBLE, "nimble_host", MOY_NIMBLE_HOST_STACK, configMAX_PRIORITIES - 4, MOY_NIMBLE_HOST_CORE, 0) \
    X(GAME, "moy_game", MOY_GAME_STACK, MOY_VM_PRIO, 1, 0) \
    X(GAMEPLUG, "moy_plug", 3072, MOY_VM_PRIO, 1, 0)

#define MOY_TASK_NETPOOL 2

typedef enum {
    #define MOY_TASK_ID(id, name, stack, prio, core, psram) MOY_TASK_##id,
    MOY_TASKS(MOY_TASK_ID)
    #undef MOY_TASK_ID
    MOY_TASK_COUNT
} moy_task_id_t;

typedef struct {
    const char *name;
    int32_t stack;
    int prio;
    int core;
    int psram;
} moy_task_row_t;

const moy_task_row_t *moy_task_row(moy_task_id_t id);

// The row's task, its handle into *out (out may be NULL): whether it started.
bool moy_task_spawn(moy_task_id_t id, TaskFunction_t fn, void *arg, TaskHandle_t *out);
// The same with the values the row leaves to the spawner (MOY_TASK_GIVEN);
// each argument is read only where the row gives it.
bool moy_task_spawn_as(moy_task_id_t id, const char *name, uint32_t stack, int prio, int core,
                       TaskFunction_t fn, void *arg, TaskHandle_t *out);
// The row's task over the spawner's stack (the row's size) and control block.
TaskHandle_t moy_task_spawn_static(moy_task_id_t id, TaskFunction_t fn, void *arg,
                                   StackType_t *stack, StaticTask_t *tcb);
// Such a task ended by another one, once it has suspended itself or may be
// stopped where it stands: at the return its stack and control block are free.
void moy_task_end_static(TaskHandle_t task);
// A task moy_task_spawn or moy_task_spawn_as made for the row, deleted as it
// was made: with its caps where the spawn put its stack in PSRAM, plainly
// where FreeRTOS owns its stack and control block (a row without PSRAM, or a
// board without it, where a delete with caps frees them twice).
void moy_task_delete(moy_task_id_t id, TaskHandle_t task);
#endif

#endif // MOY_TASKS_H
