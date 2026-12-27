// The P4's ESP-NOW: the C6's radio behind the esp_now_* C API (#7/#65).
//
// This file is what makes `MICROPY_PY_ESPNOW (1)` link on a board whose SoC
// has no radio: it implements the seventeen esp_now_*/espnow-rate symbols
// MicroPython's stock modespnow.c calls, as thin wrappers over ESP-Hosted's
// custom-RPC seam to the C6 (protocol: espnow_shim_proto.h, ONE body with the
// slave; plan + verdicts: docs/espnow_p4_2026-08.md). Everything above this
// file is stock: modespnow.c owns the Python API, and the kernel's link
// (native/moy_net/moy_link.c, native/moy_play/moy_match.c) the ring,
// discovery, pairing and lockstep, the same as on the S3s.
//
// Division of labour, decided:
//   * The PEER TABLE lives HERE, mirrored to the slave fire-and-forget. Every
//     peer verb modespnow calls (add/del/mod/get/fetch/num/exist) answers
//     from the mirror without an RPC round-trip; the slave upserts on
//     ADD_PEER so mirror and radio converge. The table is only ever touched
//     from the MicroPython task (modespnow is the sole caller).
//   * INIT/DEINIT/PING are synchronous handshakes (semaphore + timeout): a
//     console with a stock C6 -- no shim on the slave -- gets a TIMEOUT, so
//     esp_now_init() fails cleanly, modespnow raises OSError, and
//     the link's start degrades to "no radio", never a crash. That is the
//     same soft-fail rule the S3 boards live by.
//   * SEND is fire-and-forget with an error-only ACK. The real delivery
//     report is SEND_STATUS (the radio's own send callback, forwarded); an
//     error ACK synthesizes a FAILED send_cb so modespnow's sync accounting
//     (tx_responses vs tx_packets) never hangs on a slave-side error.
//   * From shim 4 (MOYC6_SHIM_BATCH) the queued sends leave as SEND_BATCH,
//     every frame queued when the TX task wakes in one RPC, and frames run to
//     ESP-NOW v2's 1470 bytes (moy_c6_frame_max, the link's frame). An older
//     slave keeps one SEND per frame of at most 250, so this image needs no
//     new C6.
//
// The hosted callbacks (ACK/RECV/SEND_STATUS) run on the hosted RPC task.
// modespnow's recv_cb is safe there by upstream's own design -- on a radio
// SoC it runs on the WiFi task: single producer into the ring, consumer on
// the MP task, callbacks scheduled via mp_sched_schedule.

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"

#include "py/obj.h"
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mperrno.h"

#include "esp_err.h"
#include "esp_heap_caps.h"
#include "esp_now.h"
#include "esp_wifi.h"
#include "esp_hosted.h"

#include "espnow_shim_proto.h"
#include "moy_kmem.h"
#include "moy_c6.h"

#define MOYC6_PEERS_MAX     (8)     // broadcast + a match peer + slack
#define MOYC6_HANDSHAKE_MS  (2000)  // covers a busy SDIO; a stock slave never answers

// -- state -------------------------------------------------------------------

static esp_now_recv_cb_t s_recv_cb;
static esp_now_send_cb_t s_send_cb;
static bool s_inited;

static esp_now_peer_info_t s_peers[MOYC6_PEERS_MAX];
static bool s_peer_used[MOYC6_PEERS_MAX];
static int s_fetch_at;              // esp_now_fetch_peer iterator

static SemaphoreHandle_t s_ack_sem;
static uint8_t s_ack_verb;          // the verb the waiter wants answered
static volatile int32_t s_ack_err;

static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static uint32_t s_rx_packets, s_rx_dropped, s_tx_packets;
static uint32_t s_acks, s_ack_errors;
static uint32_t s_tx_qfull, s_tx_rpc_err;
// Frames esp_now_send queued that the TX task has not yet handed the slave
// (moy_c6_tx_idle).
static uint32_t s_tx_owed;
static uint32_t s_tx_batches;
static int32_t s_last_err;

// The slave's shim version as it last answered (-1: never), and the longest
// frame esp_now_send takes, which follows from it at init.
static int s_shim = -1;
static uint16_t s_frame = MOYC6_FRAME_V1;

// -- the TX queue ------------------------------------------------------------
//
// The hosted custom-RPC seam is a BLOCKING request/response: rpc_slaveif waits
// for the slave's reply, measured at ~10ms median per call on this desk
// (200-send bench, 2026-08-24). Calling it inline from esp_now_send() put that
// wait ON THE VM CORE once per packet -- a linked match sends every frame
// (~45/s), so the frame loop lost ~10ms per frame to the radio and every
// lockstep tick jittered by the same. This queue + task move the wait off the
// VM: esp_now_send() is a memcpy + xQueueSend and returns in microseconds.
// One queue, one consumer, so espnow's send ORDER is preserved; a full queue
// answers ESP_ERR_ESPNOW_NO_MEM, which is espnow's own backpressure word for
// "TX buffers exhausted" (the sender counts a drop).

// With SEND_BATCH the queue is what a batch is made of, so it is deeper and
// its items v2-long, in PSRAM; below shim 4 it is the 12 v1 items it always
// was.
//
// The queue, the batch and the task live as long as the link: esp_now_init
// makes them and esp_now_deinit ends them. The task's stack is internal SRAM,
// and one kept for the boot sat wherever the heap had room at the link's
// first start: under a grown Lua heap, the middle of the largest free block,
// split for good. The end is an item the task takes after every send queued
// before it (MOYC6_TX_END), so a send in flight finishes first; the task says
// it is gone (s_tx_gone) and deletes itself, and only then are the queue and
// the batch freed. A task still inside an RPC when the wait runs out keeps
// them until a later init or deinit finds it gone (moyc6_tx_reap).

#define MOYC6_TX_QUEUE_LEN  (12)
#define MOYC6_TX_QUEUE_V2   (32)

typedef struct {
    moyc6_send_t msg;
    uint16_t payload_len;
    uint8_t payload[MOYC6_FRAME_V2];
} moyc6_tx_item_t;

// An item's bytes for frames up to `frame`: the queue copies no more.
#define MOYC6_TX_ITEM(frame) (offsetof(moyc6_tx_item_t, payload) + (frame))

// The item a caller queues and the one the TX task took, off their stacks and
// made at the first link for good: only the CPU copies them, so PSRAM.
typedef struct {
    moyc6_tx_item_t out, in;
} moyc6_tx_items_t;
static moyc6_tx_items_t *s_items;

static QueueHandle_t s_tx_queue;
static uint8_t *s_batch;            // MOYC6_BATCH_BYTES, the TX task's own

#define MOYC6_TX_END     (0xFFFFu)  // payload_len of the item that ends the task
#define MOYC6_TX_END_MS  (2000)     // an RPC in flight; a stock slave never answers

static bool s_tx_ending;            // the end is queued; the task has not said gone
static StaticSemaphore_t s_tx_gone_buf;
static SemaphoreHandle_t s_tx_gone; // given by the task as it ends (static: no heap)

static int moyc6_shim(void);

// -- hosted plumbing ---------------------------------------------------------

static esp_err_t moyc6_rpc(const void *msg, size_t msg_len,
    const uint8_t *payload, size_t payload_len) {
    if (payload_len == 0) {
        return esp_hosted_send_custom_data(MOYC6_H2S, (const uint8_t *)msg, msg_len);
    }
    // One contiguous message: the seam has no scatter-gather.
    uint8_t buf[sizeof(moyc6_send_t) + MOYC6_FRAME_V2];
    if (msg_len + payload_len > sizeof(buf)) {
        return ESP_ERR_INVALID_SIZE;
    }
    memcpy(buf, msg, msg_len);
    memcpy(buf + msg_len, payload, payload_len);
    return esp_hosted_send_custom_data(MOYC6_H2S, buf, msg_len + payload_len);
}

// `n` frames the radio never took: modespnow's tx accounting balanced with a
// FAILED send_cb each, exactly as the error-ACK path does.
static void moyc6_tx_failed(uint32_t n) {
    for (uint32_t i = 0; s_send_cb != NULL && i < n; i++) {
        esp_now_send_info_t info = { 0 };
        s_send_cb(&info, ESP_NOW_SEND_FAIL);
    }
}

static void moyc6_tx_done(esp_err_t err, uint32_t frames) {
    portENTER_CRITICAL(&s_lock);
    s_tx_owed = s_tx_owed > frames ? s_tx_owed - frames : 0;
    if (err == ESP_OK) {
        s_tx_packets += frames;
    } else {
        s_tx_rpc_err += frames;
        s_last_err = err;
    }
    portEXIT_CRITICAL(&s_lock);
    if (err != ESP_OK) {
        moyc6_tx_failed(frames);
    }
}

// The batch: the item already taken, then every queued item that fits,
// taken without waiting (the queue fills while the last RPC is out, so a
// busy link batches by itself and a quiet one sends at once).
static void moyc6_tx_batch(moyc6_tx_item_t *item) {
    uint32_t used = 0, frames = 0;
    for (;;) {
        uint32_t next = moyc6_batch_put(s_batch, used,
            item->msg.dst_valid ? item->msg.dst : NULL,
            item->payload, item->payload_len);
        if (next == 0) {
            break;                  // cannot happen: fit is checked first
        }
        used = next;
        frames++;
        if (frames >= MOYC6_BATCH_FRAMES
                || xQueuePeek(s_tx_queue, item, 0) != pdTRUE
                || item->payload_len == MOYC6_TX_END
                || !moyc6_batch_fits(used, item->payload_len)) {
            break;
        }
        xQueueReceive(s_tx_queue, item, 0);
    }
    moyc6_tx_done(esp_hosted_send_custom_data(MOYC6_H2S, s_batch, used), frames);
    portENTER_CRITICAL(&s_lock);
    s_tx_batches++;
    portEXIT_CRITICAL(&s_lock);
}

static void moyc6_tx_task(void *arg) {
    (void)arg;
    moyc6_tx_item_t *item = &s_items->in;       // one consumer
    for (;;) {
        if (xQueueReceive(s_tx_queue, item, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        if (item->payload_len == MOYC6_TX_END) {
            break;
        }
        if (s_batch != NULL) {
            moyc6_tx_batch(item);
        } else {
            moyc6_tx_done(moyc6_rpc(&item->msg, sizeof(item->msg),
                item->payload, item->payload_len), 1);
        }
    }
    xSemaphoreGive(s_tx_gone);
    vTaskDelete(NULL);
}

// The queue and the batch freed, whichever kind init made of them.
static void moyc6_tx_free(void) {
    if (s_batch != NULL) {
        if (s_tx_queue != NULL) {
            vQueueDeleteWithCaps(s_tx_queue);
        }
        heap_caps_free(s_batch);
        s_batch = NULL;
    } else if (s_tx_queue != NULL) {
        vQueueDelete(s_tx_queue);
    }
    s_tx_queue = NULL;
    s_frame = MOYC6_FRAME_V1;
}

// The queue and the batch freed once the ended task has said it is gone,
// waiting up to `wait`; false while it is still inside an RPC.
static bool moyc6_tx_reap(TickType_t wait) {
    if (!s_tx_ending) {
        return true;
    }
    if (xSemaphoreTake(s_tx_gone, wait) != pdTRUE) {
        return false;
    }
    s_tx_ending = false;
    moyc6_tx_free();
    return true;
}

// Queued sends dropped, then the end queued behind the one in flight.
static void moyc6_tx_end(void) {
    moyc6_tx_item_t *end = &s_items->out;       // the queue copies it
    xQueueReset(s_tx_queue);        // queued sends die with the session
    end->payload_len = MOYC6_TX_END;
    xQueueSend(s_tx_queue, end, 0);   // just emptied: room for one
    s_tx_ending = true;
    moyc6_tx_reap(pdMS_TO_TICKS(MOYC6_TX_END_MS));
}

static bool s_s2h_registered;
static void moyc6_on_s2h(uint32_t id, const uint8_t *data, size_t len, void *ctx);

static esp_err_t moyc6_ensure_s2h(void) {
    // Idempotent: every entry point that expects an answer registers first.
    // Found on glass 2026-08-24: ping() before any espnow init timed out
    // forever, because registration lived only in esp_now_init() and the
    // slave's ACK arrived with nobody listening.
    if (s_s2h_registered) {
        return ESP_OK;
    }
    esp_err_t err = esp_hosted_register_custom_callback(MOYC6_S2H, moyc6_on_s2h, NULL);
    s_s2h_registered = err == ESP_OK;
    return err;
}

void moy_c6_reserve(void) {
    (void)moyc6_ensure_s2h();
}

static esp_err_t moyc6_handshake(uint8_t verb) {
    esp_err_t reg = moyc6_ensure_s2h();
    if (reg != ESP_OK) {
        return reg;
    }
    if (s_ack_sem == NULL) {
        static StaticSemaphore_t ack;   // no heap block made in mid session
        s_ack_sem = xSemaphoreCreateBinaryStatic(&ack);
    }
    xSemaphoreTake(s_ack_sem, 0);   // drain a stale give
    s_ack_verb = verb;
    moyc6_hdr_t msg = { .proto = MOYC6_PROTO_VERSION, .verb = verb };
    esp_err_t err = moyc6_rpc(&msg, sizeof(msg), NULL, 0);
    if (err != ESP_OK) {
        return err;                 // transport down beats waiting on it
    }
    if (xSemaphoreTake(s_ack_sem, pdMS_TO_TICKS(MOYC6_HANDSHAKE_MS)) != pdTRUE) {
        return ESP_ERR_TIMEOUT;     // a stock slave: no shim, no answer
    }
    return (esp_err_t)s_ack_err;
}

static void moyc6_on_ack(const uint8_t *data, size_t len) {
    if (len < sizeof(moyc6_ack_t)) {
        return;
    }
    moyc6_ack_t ack;
    memcpy(&ack, data, sizeof(ack));
    portENTER_CRITICAL(&s_lock);
    s_acks++;
    // V_VERSION's ACK carries the shim's build identity in err (positive),
    // not a failure -- counting it would salt the error meters.
    if (ack.err != ESP_OK && ack.verb != MOYC6_V_VERSION) {
        s_ack_errors++;
        s_last_err = ack.err;
    }
    portEXIT_CRITICAL(&s_lock);
    if (ack.verb == MOYC6_V_SEND && ack.err != ESP_OK) {
        // The radio never took this one, so its real send callback will
        // never fire.
        moyc6_tx_failed(1);
    }
    if (s_ack_sem != NULL && ack.verb == s_ack_verb) {
        // THE ANSWER TRAVELS HERE. s_ack_err was declared on day one and
        // never written, so every handshake returned the static 0 -- PING
        // "worked" because 0 == ESP_OK, a slave-side INIT failure would have
        // read as success, and the first consumer that needed a real value
        // (V_VERSION: the ACK's err carries the shim version) got None from
        // a slave that was answering correctly (found on glass 2026-08-25).
        s_ack_err = ack.err;
        xSemaphoreGive(s_ack_sem);
    }
}

static void moyc6_on_batch_status(const uint8_t *data, size_t len) {
    if (len < sizeof(moyc6_batch_status_t)) {
        return;
    }
    moyc6_batch_status_t st;
    memcpy(&st, data, sizeof(st));
    portENTER_CRITICAL(&s_lock);
    s_acks++;
    s_ack_errors += st.failed;
    s_last_err = st.err;
    portEXIT_CRITICAL(&s_lock);
    moyc6_tx_failed(st.failed);
}

static moyc6_diag_t s_diag;

static void moyc6_on_diag(const uint8_t *data, size_t len) {
    if (len < sizeof(moyc6_diag_t)) {
        return;
    }
    memcpy(&s_diag, data, sizeof(s_diag));
    if (s_ack_sem != NULL && s_ack_verb == MOYC6_V_DIAG) {
        s_ack_err = ESP_OK;
        xSemaphoreGive(s_ack_sem);
    }
}

static void moyc6_on_recv(const uint8_t *data, size_t len) {
    if (len < sizeof(moyc6_recv_t)) {
        return;
    }
    moyc6_recv_t hdr;
    memcpy(&hdr, data, sizeof(hdr));
    if (len < sizeof(hdr) + hdr.len || s_recv_cb == NULL) {
        portENTER_CRITICAL(&s_lock);
        s_rx_dropped++;
        portEXIT_CRITICAL(&s_lock);
        return;
    }
    // modespnow reads src_addr and rx_ctrl->rssi; give it exactly that shape.
    wifi_pkt_rx_ctrl_t rx_ctrl = { 0 };
    rx_ctrl.rssi = hdr.rssi;
    esp_now_recv_info_t info = { 0 };
    info.src_addr = hdr.src;
    info.des_addr = hdr.dst;
    info.rx_ctrl = &rx_ctrl;
    portENTER_CRITICAL(&s_lock);
    s_rx_packets++;
    portEXIT_CRITICAL(&s_lock);
    s_recv_cb(&info, data + sizeof(hdr), hdr.len);
}

static void moyc6_on_send_status(const uint8_t *data, size_t len) {
    if (len < sizeof(moyc6_send_status_t) || s_send_cb == NULL) {
        return;
    }

    moyc6_send_status_t st;
    memcpy(&st, data, sizeof(st));
    esp_now_send_info_t info = { 0 };
    s_send_cb(&info, st.status == ESP_NOW_SEND_SUCCESS
        ? ESP_NOW_SEND_SUCCESS : ESP_NOW_SEND_FAIL);
}

// ONE hosted callback for everything slave->host: the handler table defaults
// to 3 slots per processor, so each side registers exactly one id and the
// verb byte does the fan-out (see the proto header's rationale).
static void moyc6_on_s2h(uint32_t id, const uint8_t *data, size_t len, void *ctx) {
    (void)id; (void)ctx;
    if (len < sizeof(moyc6_hdr_t) || data[0] != MOYC6_PROTO_VERSION) {
        return;
    }
    switch (data[1]) {
        case MOYC6_V_ACK:
            moyc6_on_ack(data, len);
            break;
        case MOYC6_V_RECV:
            moyc6_on_recv(data, len);
            break;
        case MOYC6_V_SEND_STATUS:
            moyc6_on_send_status(data, len);
            break;
        case MOYC6_V_BATCH_STATUS:
            moyc6_on_batch_status(data, len);
            break;
        case MOYC6_V_DIAG_REPLY:
            moyc6_on_diag(data, len);
            break;
        default:
            break;
    }
}

// -- the esp_now_* surface modespnow.c links ---------------------------------

esp_err_t esp_now_init(void) {
    if (s_inited) {
        return ESP_OK;
    }
    if (!moyc6_tx_reap(pdMS_TO_TICKS(MOYC6_TX_END_MS))) {
        return ESP_ERR_TIMEOUT;     // the last link's task is still in an RPC
    }
    if (s_tx_gone == NULL) {
        s_tx_gone = xSemaphoreCreateBinaryStatic(&s_tx_gone_buf);
    }
    esp_err_t err = moyc6_handshake(MOYC6_V_INIT);
    if (err != ESP_OK) {
        return err;
    }
    if (s_items == NULL) {
        s_items = moy_kalloc(sizeof *s_items, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (s_items == NULL) {
            return ESP_ERR_NO_MEM;
        }
    }
    if (s_tx_queue == NULL) {
        if (moyc6_shim() >= MOYC6_SHIM_BATCH) {
            s_batch = heap_caps_malloc(MOYC6_BATCH_BYTES, MALLOC_CAP_SPIRAM);
            s_tx_queue = s_batch == NULL ? NULL : xQueueCreateWithCaps(
                MOYC6_TX_QUEUE_V2, MOYC6_TX_ITEM(MOYC6_FRAME_V2), MALLOC_CAP_SPIRAM);
            if (s_tx_queue == NULL) {
                moyc6_tx_free();
            } else {
                s_frame = MOYC6_FRAME_V2;
            }
        }
        if (s_tx_queue == NULL) {
            s_frame = MOYC6_FRAME_V1;
            s_tx_queue = xQueueCreate(MOYC6_TX_QUEUE_LEN, MOYC6_TX_ITEM(MOYC6_FRAME_V1));
        }
        if (s_tx_queue == NULL) {
            return ESP_ERR_NO_MEM;
        }
        if (xTaskCreate(moyc6_tx_task, "moyc6_tx", 3072, NULL, 5, NULL) != pdPASS) {
            moyc6_tx_free();
            return ESP_ERR_NO_MEM;
        }
    }
    memset(s_peer_used, 0, sizeof(s_peer_used));
    s_fetch_at = 0;
    s_inited = true;
    return ESP_OK;
}

esp_err_t esp_now_deinit(void) {
    if (!s_inited) {
        return ESP_OK;
    }
    s_inited = false;
    if (s_tx_queue != NULL && !s_tx_ending) {
        moyc6_tx_end();
    }
    // Best-effort: the slave tears its side down or times out; either way
    // this host is done listening.
    moyc6_handshake(MOYC6_V_DEINIT);
    esp_hosted_register_custom_callback(MOYC6_S2H, NULL, NULL);
    s_s2h_registered = false;
    return ESP_OK;
}

esp_err_t esp_now_register_recv_cb(esp_now_recv_cb_t cb) {
    s_recv_cb = cb;
    return ESP_OK;
}

esp_err_t esp_now_unregister_recv_cb(void) {
    s_recv_cb = NULL;
    return ESP_OK;
}

esp_err_t esp_now_register_send_cb(esp_now_send_cb_t cb) {
    s_send_cb = cb;
    return ESP_OK;
}

esp_err_t esp_now_unregister_send_cb(void) {
    s_send_cb = NULL;
    return ESP_OK;
}

esp_err_t esp_now_send(const uint8_t *peer_addr, const uint8_t *data, size_t len) {
    if (!s_inited) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    if (len > s_frame) {
        return ESP_ERR_ESPNOW_ARG;
    }
    moyc6_tx_item_t *item = &s_items->out;      // modespnow is the sole caller (MP task)
    memset(&item->msg, 0, sizeof(item->msg));
    item->msg.hdr.proto = MOYC6_PROTO_VERSION;
    item->msg.hdr.verb = MOYC6_V_SEND;
    item->msg.dst_valid = peer_addr != NULL;
    if (peer_addr != NULL) {
        memcpy(item->msg.dst, peer_addr, 6);
    }
    item->msg.len = (uint16_t)len;
    item->payload_len = (uint16_t)len;
    if (len > 0) {
        memcpy(item->payload, data, len);
    }
    portENTER_CRITICAL(&s_lock);
    s_tx_owed++;                    // before the queue: the task may take it at once
    portEXIT_CRITICAL(&s_lock);
    if (xQueueSend(s_tx_queue, item, 0) != pdTRUE) {
        portENTER_CRITICAL(&s_lock);
        s_tx_owed--;
        s_tx_qfull++;
        portEXIT_CRITICAL(&s_lock);
        return ESP_ERR_ESPNOW_NO_MEM;
    }
    return ESP_OK;
}

static int moyc6_peer_find(const uint8_t *mac) {
    for (int i = 0; i < MOYC6_PEERS_MAX; i++) {
        if (s_peer_used[i] && memcmp(s_peers[i].peer_addr, mac, 6) == 0) {
            return i;
        }
    }
    return -1;
}

static esp_err_t moyc6_peer_push(const esp_now_peer_info_t *peer) {
    moyc6_peer_t msg = { .hdr = { MOYC6_PROTO_VERSION, MOYC6_V_ADD_PEER } };
    memcpy(msg.mac, peer->peer_addr, 6);
    msg.channel = peer->channel;
    msg.ifidx = (uint8_t)peer->ifidx;
    msg.encrypt = peer->encrypt;
    memcpy(msg.lmk, peer->lmk, sizeof(msg.lmk));
    return moyc6_rpc(&msg, sizeof(msg), NULL, 0);
}

esp_err_t esp_now_add_peer(const esp_now_peer_info_t *peer) {
    if (!s_inited) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    if (peer == NULL) {
        return ESP_ERR_ESPNOW_ARG;
    }
    if (moyc6_peer_find(peer->peer_addr) >= 0) {
        return ESP_ERR_ESPNOW_EXIST;
    }
    for (int i = 0; i < MOYC6_PEERS_MAX; i++) {
        if (!s_peer_used[i]) {
            s_peers[i] = *peer;
            s_peer_used[i] = true;
            return moyc6_peer_push(peer);
        }
    }
    return ESP_ERR_ESPNOW_FULL;
}

esp_err_t esp_now_mod_peer(const esp_now_peer_info_t *peer) {
    if (!s_inited) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    int i = peer ? moyc6_peer_find(peer->peer_addr) : -1;
    if (i < 0) {
        return ESP_ERR_ESPNOW_NOT_FOUND;
    }
    s_peers[i] = *peer;
    return moyc6_peer_push(peer);    // the slave handler upserts
}

esp_err_t esp_now_del_peer(const uint8_t *peer_addr) {
    if (!s_inited) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    int i = peer_addr ? moyc6_peer_find(peer_addr) : -1;
    if (i < 0) {
        return ESP_ERR_ESPNOW_NOT_FOUND;
    }
    s_peer_used[i] = false;
    moyc6_mac_t msg = { .hdr = { MOYC6_PROTO_VERSION, MOYC6_V_DEL_PEER } };
    memcpy(msg.mac, peer_addr, 6);
    return moyc6_rpc(&msg, sizeof(msg), NULL, 0);
}

esp_err_t esp_now_get_peer(const uint8_t *peer_addr, esp_now_peer_info_t *peer) {
    int i = peer_addr ? moyc6_peer_find(peer_addr) : -1;
    if (i < 0) {
        return ESP_ERR_ESPNOW_NOT_FOUND;
    }
    *peer = s_peers[i];
    return ESP_OK;
}

bool esp_now_is_peer_exist(const uint8_t *peer_addr) {
    return peer_addr != NULL && moyc6_peer_find(peer_addr) >= 0;
}

esp_err_t esp_now_fetch_peer(bool from_head, esp_now_peer_info_t *peer) {
    if (from_head) {
        s_fetch_at = 0;
    }
    while (s_fetch_at < MOYC6_PEERS_MAX) {
        int i = s_fetch_at++;
        if (s_peer_used[i]) {
            *peer = s_peers[i];
            return ESP_OK;
        }
    }
    return ESP_ERR_ESPNOW_NOT_FOUND;
}

esp_err_t esp_now_get_peer_num(esp_now_peer_num_t *num) {
    int total = 0, enc = 0;
    for (int i = 0; i < MOYC6_PEERS_MAX; i++) {
        if (s_peer_used[i]) {
            total++;
            if (s_peers[i].encrypt) {
                enc++;
            }
        }
    }
    num->total_num = total;
    num->encrypt_num = enc;
    return ESP_OK;
}

esp_err_t esp_now_set_pmk(const uint8_t *pmk) {
    if (!s_inited) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    moyc6_pmk_t msg = { .hdr = { MOYC6_PROTO_VERSION, MOYC6_V_SET_PMK } };
    memcpy(msg.pmk, pmk, sizeof(msg.pmk));
    return moyc6_rpc(&msg, sizeof(msg), NULL, 0);
}

esp_err_t esp_wifi_config_espnow_rate(wifi_interface_t ifx, wifi_phy_rate_t rate) {
    if (!s_inited) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    moyc6_rate_t msg = { .hdr = { MOYC6_PROTO_VERSION, MOYC6_V_SET_RATE } };
    msg.ifidx = (uint8_t)ifx;
    msg.rate = (uint32_t)rate;
    return moyc6_rpc(&msg, sizeof(msg), NULL, 0);
}

// -- the moy_c6 Python module: C6 plumbing that is NOT espnow ----------------
//
// fwversion/ping are the Phase D preflight (what does the C6 run, does it
// carry the shim); the streamed slave OTA below is the kernel updater's C6
// sink, with no Python verb.

static mp_obj_t moy_c6_bt_up(void) {
    // The hosted >= ~2.8 BT contract (esp-hosted-mcu#212): the slave's BT
    // controller is NOT initialised or enabled by default -- the host does
    // both, BEFORE NimBLE's first HCI command. And the transport must be UP
    // first: at boot the keyboard driver runs before any network use, so the
    // controller RPCs here would fail against a transport nobody has brought
    // up yet -- which is exactly how the 2026-08-24 hunt produced "first
    // activation times out cleanly, every retry panics" (the failed attempt's
    // deinit corrupts NimBLE's npl pool while hosted keeps delivering).
    // connect_to_slave() is hosted's own idempotent bring-up -- the working
    // bleprph example leads with the same call. All three results returned,
    // never raised: a console with no BT must stay a console.
    esp_err_t e0 = esp_hosted_connect_to_slave();
    esp_err_t e1 = esp_hosted_bt_controller_init();
    esp_err_t e2 = esp_hosted_bt_controller_enable();
    mp_obj_t items[3] = { mp_obj_new_int(e0), mp_obj_new_int(e1),
                          mp_obj_new_int(e2) };
    return mp_obj_new_tuple(3, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_c6_bt_up_obj, moy_c6_bt_up);

static mp_obj_t moy_c6_fwversion(void) {
    esp_hosted_coprocessor_fwver_t ver = { 0 };
    if (esp_hosted_get_coprocessor_fwversion(&ver) != 0) {
        return mp_const_none;      // a factory slave may not answer this RPC
    }
    char buf[48];
    int n = snprintf(buf, sizeof(buf), "%u.%u.%u",
        (unsigned)ver.major1, (unsigned)ver.minor1, (unsigned)ver.patch1);
    return mp_obj_new_str(buf, n);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_c6_fwversion_obj, moy_c6_fwversion);

static mp_obj_t moy_c6_ping(void) {
    // TIMEOUT means "no shim on the slave" -- the honest capability probe.
    return mp_obj_new_bool(moyc6_handshake(MOYC6_V_PING) == ESP_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_c6_ping_obj, moy_c6_ping);

// The shim's version as the slave reports it (MOYC6_SHIM_VERSION), or -1: a
// stock slave has no shim and the v1 shim predates the verb, and the updater
// reads both as older than everything. The handshake's return IS the ACK's err
// field, where this verb carries the version; ESP-IDF's error codes are
// POSITIVE (ESP_ERR_TIMEOUT is 0x107), and a version is small by construction.
int moy_c6_version(void) {
    esp_err_t got = moyc6_handshake(MOYC6_V_VERSION);
    int v = got <= 0 || got >= 0x100 ? -1 : (int)got;
    if (v >= 0) {
        s_shim = v;
    }
    return v;
}

// Asked once: a slave that does not answer (a stock one, or the v1 shim)
// costs one handshake timeout a boot, not one per caller.
static int moyc6_shim(void) {
    static bool asked;
    if (!asked) {
        asked = true;
        moy_c6_version();
    }
    return s_shim;
}

// The longest frame this console's ESP-NOW carries (native/moy_net/
// moy_link.c's moy_link_frame_max on a SoC without a radio): v2's 1470 from
// shim 4 on, 250 below it or before the slave has answered.
uint32_t moy_c6_frame_max(void) {
    return moyc6_shim() >= MOYC6_SHIM_BATCH ? MOYC6_FRAME_V2 : MOYC6_FRAME_V1;
}

// Whether every frame esp_now_send took has been handed to the slave: a
// channel move the link makes after it (an RPC on the same seam) reaches the
// slave behind them, so they go out on the channel they were sent for.
bool moy_c6_tx_idle(void) {
    portENTER_CRITICAL(&s_lock);
    bool idle = s_tx_owed == 0;
    portEXIT_CRITICAL(&s_lock);
    return idle;
}

static mp_obj_t moy_c6_shim_version(void) {
    int v = moy_c6_version();
    return v < 0 ? mp_const_none : mp_obj_new_int(v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_c6_shim_version_obj, moy_c6_shim_version);

static mp_obj_t moy_c6_stats(void) {
    mp_obj_t items[9];
    portENTER_CRITICAL(&s_lock);
    items[0] = mp_obj_new_int(s_rx_packets);
    items[1] = mp_obj_new_int(s_rx_dropped);
    items[2] = mp_obj_new_int(s_tx_packets);
    items[3] = mp_obj_new_int(s_acks);
    items[4] = mp_obj_new_int(s_ack_errors);
    items[5] = mp_obj_new_int(s_last_err);
    items[6] = mp_obj_new_int(s_tx_qfull);
    items[7] = mp_obj_new_int(s_tx_rpc_err);
    items[8] = mp_obj_new_int(s_tx_batches);
    portEXIT_CRITICAL(&s_lock);
    return mp_obj_new_tuple(9, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_c6_stats_obj, moy_c6_stats);

// The C6's own view (moyc6_diag_t) as a tuple: heap free, its low-water
// mark, the largest block, frames and control messages its forwarder
// dropped, ticks its batches waited for the radio, frames the radio refused.
// None from a slave below shim 4.
static mp_obj_t moy_c6_diag(void) {
    if (moyc6_shim() < MOYC6_SHIM_BATCH || moyc6_handshake(MOYC6_V_DIAG) != ESP_OK) {
        return mp_const_none;
    }
    const uint32_t v[7] = { s_diag.heap_free, s_diag.heap_min, s_diag.heap_largest,
        s_diag.rx_dropped, s_diag.ctl_dropped, s_diag.batch_waits, s_diag.batch_failed };
    mp_obj_t items[7];
    for (int i = 0; i < 7; i++) {
        items[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(7, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_c6_diag_obj, moy_c6_diag);

// The streamed slave OTA, as native/moy_net/moy_ota.c's C6 sink: 0, or the
// hosted error. Activate reboots the C6; the updater's caller reboots the
// console after it (device/moy_ota.py's C6Updater says why).
int moy_c6_ota_begin(void) {
    return esp_hosted_slave_ota_begin();
}

int moy_c6_ota_write(const void *p, size_t n) {
    return esp_hosted_slave_ota_write((uint8_t *)p, (uint32_t)n);
}

int moy_c6_ota_end(void) {
    return esp_hosted_slave_ota_end();
}

int moy_c6_ota_activate(void) {
    return esp_hosted_slave_ota_activate();
}

static const mp_rom_map_elem_t moy_c6_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_c6) },
    { MP_ROM_QSTR(MP_QSTR_bt_up), MP_ROM_PTR(&moy_c6_bt_up_obj) },
    { MP_ROM_QSTR(MP_QSTR_fwversion), MP_ROM_PTR(&moy_c6_fwversion_obj) },
    { MP_ROM_QSTR(MP_QSTR_ping), MP_ROM_PTR(&moy_c6_ping_obj) },
    { MP_ROM_QSTR(MP_QSTR_shim_version), MP_ROM_PTR(&moy_c6_shim_version_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&moy_c6_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_slave_diag), MP_ROM_PTR(&moy_c6_diag_obj) },
};
static MP_DEFINE_CONST_DICT(moy_c6_module_globals, moy_c6_module_globals_table);

const mp_obj_module_t moy_c6_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_c6_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_c6, moy_c6_module);
