// moy_aud_out: the board's speaker -- the I2S channel, the codec where the board
// has one, and the feeder task that pulls the mix (moy_aud.h has the contract).
//
// THE FEEDER (#41's crackle fix) is a FreeRTOS task pinned to the board's
// MOY_AUDIO_CORE that renders blocks out of moy_aud_render and writes them to
// I2S, blocking on the DMA drain -- which is what paces it to the audio clock
// whatever the frame loop is doing. It never touches the VM. It renders in
// 32-frame chunks, taking the lock per chunk, so a verb waits tens of
// microseconds, not a block. Its CPU comes out of whatever else shares its
// core: on the VM's core (1) that is the frame.
//
// LAZY: nothing here runs until the first session is focused. A board whose
// output cannot start has no audio: the state says FAILED and why, and nothing
// else feeds the speaker.
//
// MADE AT THE BOOT. What the speaker takes of internal SRAM stays for
// the board's life: the channel, the locks, the task's block, and an S3's DMA
// ring (a P4's is in ESP-IDF's DMA reserve, a heap of its own:
// patches/p4_lasting_dma_in_reserve.patch).
// Placed at a first sound under a compiled run or the radios, it landed in
// the middle of what they held and split the free space until the next boot.
// So the boot makes it (moy_aud_out_reserve), the free space one piece:
// the channel disabled, an S3's clock and the master clock
// pin off, the task waiting, the codec and the amplifier untouched. The first
// sound turns them on.
//
// While a compiled cart streams, the task runs a SHALLOW pipeline: 128-frame
// blocks into a ring of 4 x 128 (about 29 ms from mix to speaker) where the
// synth's own is 256-frame blocks into 6 x 512 (about 150 ms): a cart's samples
// arrive with the picture that caused them. The task swaps the channel itself,
// between blocks, in the memory the ring has (chan_swap). Frames here are the mix's; a STEREO output (the P4s') plays
// each as two at twice the rate, so its ring is twice as many frames of four
// bytes where a mono one's are two: the same time, four times the bytes.
//
// The board names its output in board.toml's `speaker` row (the pins) and
// mpconfigboard.h (the rest):
// From the board's profile (native/moy_kernel/moy_board.h), read when the
// speaker starts:
//   speaker {bck, ws, dout}             the I2S pins (MOY_HAS_SPEAKER_BCK compiles the speaker)
//   speaker mclk                        the master clock pin, where a codec needs one
//   speaker pa                          the amplifier's enable, driven high once the codec is up
//   [profile.speaker] codec             es8311, the codec on the kernel's I2C bus
//                                       (moy_codec_es8311.c), or aw88298, the I2S
//                                       amplifier on it (moy_codec_aw88298.c)
//   [profile.speaker] pa_active_low     the enable driven low instead
//   [profile.speaker] rate              the output rate
//   [profile.speaker] i2s               the controller (a PDM microphone takes I2S0)
//   [profile.speaker] mclk_whole        the master clock a whole division of its source:
//                                       the rate moves to the nearest that divides
//                                       (moy_aud_out_rate says which), for an
//                                       amplifier whose PLL loses lock on a fractional
//                                       divider's jitter (the CoreS3's AW88298)
// and from its mpconfigboard.h, the mix's layout and the feeder's core:
//   MOY_AUDIO_STEREO                    16-bit stereo at the profile's rate, twice the
//                                       mix's (moy_aud_render_st); mono otherwise
//   MOY_AUDIO_DAC_MONO                  the codec reads one slot: both carry the mean
//   MOY_AUDIO_CORE                      the feeder's core, 1 (the VM's) unless named

#include "moy_tasks.h"

#include "moy_l2.h"
#include "moy_platform.h"

#include <stdio.h>
#include <string.h>

#include "moy_aud.h"

#if MOY_ON_BOARD
#include "py/mpconfig.h"        // the board's MOY_AUDIO_* (mpconfigboard.h)
#endif

#if MOY_ON_BOARD && defined(MOY_HAS_SPEAKER_BCK)

#include "driver/gpio.h"
#include "driver/i2s_std.h"
#include "esp_clk_tree.h"
#include "hal/i2s_ll.h"
#include "esp_attr.h"
#include "esp_task.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "moy_board.h"
#include "moy_codec_aw88298.h"
#include "moy_codec_es8311.h"

#if defined(MOY_AUDIO_STEREO) && MOY_AUDIO_STEREO
#define OUT_UP 2                // output frames per mix frame
#define OUT_CH 2
#define SLOT_MODE I2S_SLOT_MODE_STEREO
#else
#define OUT_UP 1
#define OUT_CH 1
#define SLOT_MODE I2S_SLOT_MODE_MONO
#endif
#define MIX_RATE ((int)s_hz / OUT_UP)

// In the mix's frames; the DMA's are the output's.
#define BLOCK_FRAMES 256
#define STREAM_BLOCK 128
#define STREAM_DESC 4
#define MIX_CHUNK 32
// A game's start has half the ring's room (moy_l2.h).
#define DMA_DESC (6 * OUT_UP / (moy_l2_is_game() ? 2 : 1))
#define DMA_FRAMES 512
#define OUT_SAMPLES (BLOCK_FRAMES * OUT_UP * OUT_CH)
#define WRITE_TIMEOUT_MS 100

static i2s_chan_handle_t s_tx;

// The microphone's receive half, where it shares the speaker's clocks (a P4's
// and the CoreS3's ES7210: only DIN of its own, native/moy_audio/moy_mic.h).
// The channel opens full duplex, its receive half set up with it (rx_mode): the
// driver's records of that half last as long as the channel, so the boot's
// reserve makes them, not the first recording among a running console's blocks.
// Its stereo DMA ring is internal SRAM, held while the mic is and given back at
// its close (rx_stop). ESP-IDF's set-up of a receive half moves MCLK onto the
// receive clock (i2s_hal_set_rx_clock) and its delete stops that clock, so a
// half deleted beside a playing speaker takes the codec's master clock with it.
// The ring alone is the driver's own two calls below, which write no clock and
// nothing of the speaker's. s_rx_lock orders a read against both.
#if defined(MOY_API_MIC) && defined(MOY_HAS_MIC_DIN) && !defined(MOY_HAS_MIC_SCK)
#define AUD_DUPLEX 1
static i2s_chan_handle_t s_rx;
static SemaphoreHandle_t s_rx_lock;
static volatile int s_rx_on;
static int s_rx_ready;                  // the receive half's mode is set up
static i2s_std_config_t s_rx_cfg;       // ... from this, the speaker's clocks
static int rx_mode(void);
static int rx_start(void);
// Its ring: 46 ms, the T-Deck's own mic channel's (moy_mic.c), in reads of its
// reader's size.
#define RX_DESC (4 * OUT_UP)
#define RX_FRAMES 256
#define RX_BYTES (RX_FRAMES * 2 * sizeof(int16_t))
// esp_driver_i2s's i2s_private.h, which the component exports to nobody.
esp_err_t i2s_free_dma_desc(i2s_chan_handle_t handle);
esp_err_t i2s_alloc_dma_desc(i2s_chan_handle_t handle, uint32_t bufsize);
#endif
static TaskHandle_t s_task;
static SemaphoreHandle_t s_mutex;
static volatile int s_running;
static volatile uint32_t s_ovf;         // the ring ran a whole ring behind (ISR)
// THE SPEAKER'S CLOCK (moy_aud.h), as of the feeder's last write.
static portMUX_TYPE s_clk_mux = portMUX_INITIALIZER_UNLOCKED;
static uint32_t s_clk_frame;
static int64_t s_clk_us;
static bool s_clk_set;
static volatile int s_shallow_want;
static int s_shallow;
static int s_state = MOY_AUD_OUT_NONE;
static const char *s_why = "";

void moy_aud_lock(void) {
    if (s_mutex != NULL) {
        xSemaphoreTake(s_mutex, portMAX_DELAY);
    }
}

int moy_aud_trylock(void) {
    return s_mutex == NULL || xSemaphoreTake(s_mutex, 0) == pdTRUE;
}

void moy_aud_unlock(void) {
    if (s_mutex != NULL) {
        xSemaphoreGive(s_mutex);
    }
}

uint64_t moy_aud_now_us(void) {
    return (uint64_t)moy_now_us();
}

int moy_aud_out_plays(void) {
    return s_running;
}

// The speaker's profile, taken once (speaker_cfg): the output rate, the
// controller, the codec and whether the master clock divides whole.
static uint32_t s_hz;
static i2s_port_t s_i2s;
static uint8_t s_codec;
static bool s_whole;
// The rate the channel runs at: the profile's, or under mclk_whole the one its
// whole divider gives (chan_whole).
static int s_rate;

static void speaker_cfg(void) {
    if (s_hz == 0) {
        const moy_board_t *b = moy_board();
        s_hz = b->speaker.rate;
        s_i2s = (i2s_port_t)b->speaker.i2s;
        s_codec = b->speaker.codec;
        s_whole = b->speaker.mclk_whole;
        s_rate = (int)s_hz;
    }
}

int moy_aud_out_rate(void) {
    speaker_cfg();
    return s_rate;
}

int moy_aud_out_channels(void) {
    return OUT_CH;
}

void moy_aud_out_shallow(int on) {
    s_shallow_want = on;
}

int moy_aud_out_is_shallow(void) {
    return s_shallow_want;
}

// In IRAM: a board with CONFIG_I2S_ISR_IRAM_SAFE runs it with the cache off.
static bool IRAM_ATTR on_ovf(i2s_chan_handle_t h, i2s_event_data_t *e, void *ctx) {
    (void)h;
    (void)e;
    (void)ctx;
    s_ovf++;
    return false;
}

// The master clock as a whole division of the channel's source, its fraction
// (and the jitter the fraction's dither puts on BCK) gone: both halves' dividers,
// the channel already set up at the profile's rate (256 fs). s_rate takes the
// rate that division gives. Only under mclk_whole.
static void chan_whole(void) {
    if (!s_whole) {
        return;
    }
    uint32_t hz = 0;
    if (esp_clk_tree_src_get_freq_hz((soc_module_clk_t)I2S_CLK_SRC_DEFAULT,
                                     ESP_CLK_TREE_SRC_FREQ_PRECISION_CACHED, &hz) != ESP_OK
        || hz == 0) {
        return;
    }
    uint32_t mclk = s_hz * 256u;
    uint32_t n = (hz + mclk / 2) / mclk;
    i2s_dev_t *hw = I2S_LL_GET_HW(s_i2s);
    i2s_ll_tx_set_raw_clk_div(hw, n, 0, 0, 0, 0);       // as the driver sets it: no update,
    i2s_ll_rx_set_raw_clk_div(hw, n, 0, 0, 0, 0);       // which would wait on a stopped clock
    s_rate = (int)((hz + 128u * n) / (256u * n));
}

// The channel's clocks and the master clock pin with them (on the receive
// clock where there is that half), which the driver's set-up leaves running:
// off between an S3's reserve and its first sound.
static void chan_clock(bool on) {
#if CONFIG_IDF_TARGET_ESP32S3
    if (on) {
        i2s_ll_tx_enable_clock(I2S_LL_GET_HW(s_i2s));
    } else {
        i2s_ll_tx_disable_clock(I2S_LL_GET_HW(s_i2s));
    }
#ifdef AUD_DUPLEX
    if (on) {
        i2s_ll_rx_enable_clock(I2S_LL_GET_HW(s_i2s));
    } else {
        i2s_ll_rx_disable_clock(I2S_LL_GET_HW(s_i2s));
    }
#endif
#else
    (void)on;
#endif
}

static bool s_on;                       // the channel runs

static bool chan_on(void) {
    chan_clock(true);
    return s_on = i2s_channel_enable(s_tx) == ESP_OK;
}

// The channel on the board's pins with the long ring, at rest: 0, or -1 with
// nothing left open.
static int chan_open(void) {
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(s_i2s, I2S_ROLE_MASTER);
    cc.dma_desc_num = DMA_DESC;
    cc.dma_frame_num = DMA_FRAMES;
    cc.auto_clear = true;       // silence, not stale DMA, on an under-run
    if (i2s_new_channel(&cc, &s_tx, NULL) != ESP_OK) {
        s_tx = NULL;
        return -1;
    }
#ifdef AUD_DUPLEX
    // On its own for a ring of its own; the driver pairs the two at the
    // receive half's set-up, their pins and clocks being one.
    cc.dma_desc_num = RX_DESC;
    cc.dma_frame_num = RX_FRAMES;
    if (i2s_new_channel(&cc, NULL, &s_rx) != ESP_OK) {
        s_rx = NULL;
        i2s_del_channel(s_tx);
        s_tx = NULL;
        return -1;
    }
#endif
    i2s_std_config_t sc = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(s_hz),
        // MSB-justified, mono on the left slot (the MAX98357's mono input) or,
        // where the board names MOY_AUDIO_STEREO, two slots for two amplifiers;
        // Philips I2S below where a codec reads it.
        .slot_cfg = I2S_STD_MSB_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,
                                                    SLOT_MODE),
        .gpio_cfg = {
            .mclk = (gpio_num_t)moy_board_pin("speaker", "mclk"),
            .bclk = (gpio_num_t)moy_board_pin("speaker", "bck"),
            .ws = (gpio_num_t)moy_board_pin("speaker", "ws"),
            .dout = (gpio_num_t)moy_board_pin("speaker", "dout"),
            .din = I2S_GPIO_UNUSED,
            .invert_flags = {.mclk_inv = false, .bclk_inv = false, .ws_inv = false},
        },
    };
    if (s_codec != MOY_BOARD_NONE) {
        // Philips I2S, a mono sample on both slots: the codec's DAC reads the left.
        sc.slot_cfg = (i2s_std_slot_config_t)I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
            I2S_DATA_BIT_WIDTH_16BIT, SLOT_MODE);
        sc.slot_cfg.slot_mask = I2S_STD_SLOT_BOTH;
        sc.clk_cfg.mclk_multiple = I2S_MCLK_MULTIPLE_256;
    }
    i2s_event_callbacks_t cbs = {.on_send_q_ovf = on_ovf};
    int ok = i2s_channel_init_std_mode(s_tx, &sc) == ESP_OK;
    if (ok) {
        chan_whole();
#ifdef AUD_DUPLEX
        // The pair's shared BCK and WS, before the speaker runs: the receive
        // half's set-up finds it as it would set it.
        i2s_ll_share_bck_ws(I2S_LL_GET_HW(s_i2s), true);
#endif
    }
    if (!ok
        || i2s_channel_register_event_callback(s_tx, &cbs, NULL) != ESP_OK) {
        i2s_del_channel(s_tx);
        s_tx = NULL;
#ifdef AUD_DUPLEX
        i2s_del_channel(s_rx);
        s_rx = NULL;
#endif
        return -1;
    }
#ifdef AUD_DUPLEX
    // The receive half on the same clocks, both slots: the ES7210's MIC1 and
    // MIC2. One that has no memory now is tried again by rx_start.
    s_rx_cfg = sc;
    s_rx_cfg.slot_cfg = (i2s_std_slot_config_t)I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
        I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO);
    s_rx_cfg.gpio_cfg.dout = I2S_GPIO_UNUSED;
    s_rx_cfg.gpio_cfg.din = (gpio_num_t)moy_board_pin("mic", "din");
    s_rx_ready = 0;
    (void)rx_mode();
#endif
    return 0;
}

#ifdef AUD_DUPLEX
// The receive half's mode, once a channel's life, after the speaker's half's:
// the later one takes the other's clocks. The ring its set-up makes goes back.
static int rx_mode(void) {
    if (i2s_channel_init_std_mode(s_rx, &s_rx_cfg) != ESP_OK) {
        return -1;
    }
    chan_whole();               // its set-up wrote the shared divider again
    i2s_free_dma_desc(s_rx);
    s_rx_ready = 1;
    return 0;
}

// The receive half running, its ring made.
static int rx_start(void) {
    if (s_rx == NULL || (!s_rx_ready && rx_mode() != 0)
        || i2s_alloc_dma_desc(s_rx, RX_BYTES) != ESP_OK) {
        return -1;
    }
    if (i2s_channel_enable(s_rx) != ESP_OK) {
        i2s_free_dma_desc(s_rx);
        return -1;
    }
    return 0;
}

// Stopped, its ring given back.
static void rx_stop(void) {
    i2s_channel_disable(s_rx);
    i2s_free_dma_desc(s_rx);
}

static void rx_drop(void) {
    if (s_rx != NULL) {
        if (s_rx_on) {
            i2s_channel_disable(s_rx);
        }
        i2s_del_channel(s_rx);
        s_rx = NULL;
        s_rx_ready = 0;
    }
}
#endif

// The long ring for the short one a stream plays from, and back: the channel
// stopped, its descriptors linked anew over the buffers it has
// (patches/i2s_channel_ring.patch) and started from silence. Nothing is
// allocated or freed. Made again by the driver, the ring came back wherever
// the heap had room when the stream ended: radios that came up during it left
// the free space split until the next boot. The receive half and the master
// clock run on.
static void chan_swap(void) {
    int want = s_shallow_want;
    i2s_channel_disable(s_tx);
    bool ok = i2s_channel_ring(s_tx, want ? STREAM_DESC : DMA_DESC,
                               (want ? STREAM_BLOCK * OUT_UP : DMA_FRAMES) * OUT_CH * sizeof(int16_t))
              == ESP_OK;
    s_shallow = want;
    s_on = ok && i2s_channel_enable(s_tx) == ESP_OK;
    if (!s_on) {
        s_running = 0;
        s_state = MOY_AUD_OUT_FAILED;
        s_why = "the I2S ring would not change";
    }
}

int moy_aud_out_rx_enable(int on) {
#ifdef AUD_DUPLEX
    if (s_rx_lock == NULL) {
        return -1;
    }
    xSemaphoreTake(s_rx_lock, portMAX_DELAY);
    int rc = 0;
    if (s_rx == NULL) {
        rc = on ? -1 : 0;
    } else if (on && !s_rx_on) {
        rc = rx_start();
    } else if (!on && s_rx_on) {
        rx_stop();
    }
    s_rx_on = on && rc == 0;
    xSemaphoreGive(s_rx_lock);
    return rc;
#else
    (void)on;
    return -1;
#endif
}

int moy_aud_out_rx_read(void *buf, size_t bytes, size_t *got, uint32_t timeout_ms) {
#ifdef AUD_DUPLEX
    *got = 0;
    if (s_rx_lock == NULL || xSemaphoreTake(s_rx_lock, moy_ticks(timeout_ms)) != pdTRUE) {
        return -1;
    }
    int rc = -1;
    if (s_rx != NULL && s_rx_on) {
        rc = i2s_channel_read(s_rx, buf, bytes, got, moy_ticks(timeout_ms)) == ESP_OK ? 0 : -1;
    }
    xSemaphoreGive(s_rx_lock);
    return rc;
#else
    (void)buf;
    (void)bytes;
    (void)timeout_ms;
    *got = 0;
    return -1;
#endif
}

static void feeder(void *arg) {
    (void)arg;
    int16_t block[OUT_SAMPLES];     // on the task's stack: nothing static until a start
    while (!s_running) {            // made at the boot, for a first sound
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    }
    uint32_t ovf_seen = s_ovf;
    while (s_running) {
        if (s_shallow_want != s_shallow) {
            chan_swap();
            if (!s_running) {
                break;
            }
            ovf_seen = s_ovf;       // a fresh ring starts empty
        }
        int frames = (s_shallow ? STREAM_BLOCK : BLOCK_FRAMES) * OUT_UP;
#if OUT_CH == 2
        moy_aud_render_st(block, frames);
#if MOY_AUDIO_DAC_MONO
        for (int i = 0; i < frames; i++) {
            block[2 * i] = block[2 * i + 1] =
                (int16_t)(((int32_t)block[2 * i] + block[2 * i + 1]) >> 1);
        }
#endif
#else
        for (int off = 0; off < frames; off += MIX_CHUNK) {
            moy_aud_render(block + off, MIX_CHUNK);
        }
#endif
        // Blocks here while the DMA drains: that IS the pacing. NEVER abandon
        // rendered frames (the celeste 1.6x): the driver may accept
        // part of a block per call, and an abandoned tail advances the mix
        // without reaching the speaker -- the seam measured it at the audible
        // tempo error while both per-side clocks read 1.000. A timeout loops.
        size_t done = 0, bytes = (size_t)frames * OUT_CH * sizeof(int16_t);
        while (done < bytes && s_running) {
            size_t w = 0;
            i2s_channel_write(s_tx, (const char *)block + done, bytes - done, &w,
                              pdMS_TO_TICKS(WRITE_TIMEOUT_MS));
            done += w;
        }
        uint32_t ovf = s_ovf;
        moy_aud_count_out((uint32_t)(done / (OUT_CH * sizeof(int16_t))), ovf - ovf_seen);
        ovf_seen = ovf;
        uint32_t ring = (uint32_t)(s_shallow ? STREAM_DESC * STREAM_BLOCK * OUT_UP : DMA_DESC * DMA_FRAMES);
        // In 32 bits (tools/hot64.py keeps 64-bit divides off the feeder): a
        // ring is a few thousand frames, and every rate is whole hundreds but
        // 22050, which this puts 0.2% long.
        uint32_t ring_us = ring * 10000u / ((uint32_t)s_rate / 100u);
        int64_t heard = moy_now_us() + (int64_t)ring_us;
        portENTER_CRITICAL(&s_clk_mux);
        s_clk_frame = moy_aud_rendered();
        s_clk_us = heard;
        s_clk_set = true;
        portEXIT_CRITICAL(&s_clk_mux);
    }
    if (s_tx != NULL) {
        i2s_channel_disable(s_tx);
    }
    s_task = NULL;
    moy_task_delete(MOY_TASK_AUDIO, NULL);
}

// A start that ends without a speaker, everything it made given back. For
// memory the state goes back to NONE, so the next focus or stream asks again;
// a codec that does not answer is FAILED, asked once a boot.
static int no_start(int state, const char *why) {
    if (s_tx != NULL) {
        if (s_on) {
            i2s_channel_disable(s_tx);
            s_on = false;
        }
        i2s_del_channel(s_tx);
        s_tx = NULL;
    }
#ifdef AUD_DUPLEX
    rx_drop();
#endif
    s_why = why;
    return s_state = state;
}

// What the speaker keeps, made: the locks, the channel disabled and the task
// waiting. NULL, or what there was no memory for. A second call makes what
// the first could not.
static const char *made(void) {
#ifdef AUD_DUPLEX
    if (s_rx_lock == NULL && (s_rx_lock = xSemaphoreCreateMutex()) == NULL) {
        return "no memory for the lock";
    }
#endif
    if (s_mutex == NULL && (s_mutex = xSemaphoreCreateMutex()) == NULL) {
        return "no memory for the lock";
    }
    if (s_tx == NULL) {
        if (chan_open() != 0) {
            return "no memory for the I2S channel";
        }
        chan_clock(false);
    }
    if (s_task == NULL
        && !moy_task_spawn_as(MOY_TASK_AUDIO, NULL, 4096 + OUT_SAMPLES * 2, 0, 0, feeder, NULL,
                              &s_task)) {
        s_task = NULL;
        return "no memory for the feeder task";
    }
    return NULL;
}

void moy_aud_out_reserve(void) {
    if (s_state == MOY_AUD_OUT_NONE && s_tx == NULL) {
        speaker_cfg();
        (void)made();
    }
}

int moy_aud_out_start(void) {
    if (s_state != MOY_AUD_OUT_NONE) {
        return s_state;
    }
    s_state = MOY_AUD_OUT_FAILED;       // until it runs: one task starts it
    speaker_cfg();
    moy_aud_set_rate(MIX_RATE);
    const char *none = made();
    if (none == NULL && !chan_on()) {
        none = "the I2S channel would not start";
    }
    if (none != NULL) {
        return no_start(MOY_AUD_OUT_NONE, none);
    }
    if (s_whole) {
        moy_aud_set_rate(s_rate / OUT_UP);  // the rate the whole divider gives
    }
    // The ES8311 takes its clocks from the channel's MCLK, so it is set up with
    // the channel running (silence) and the amplifier still off; the AW88298
    // clocks from BCK, so it is set up with the channel running too.
    const char *why = s_codec == MOY_BOARD_CODEC_ES8311 ? moy_es8311_init((int)s_hz)
                    : s_codec == MOY_BOARD_CODEC_AW88298 ? moy_aw88298_init((int)s_hz)
                    : NULL;
    if (why != NULL) {
        return no_start(MOY_AUD_OUT_FAILED, why);
    }
    s_running = 1;
    xTaskNotifyGive(s_task);
    // The amplifier last: a start that failed never powered it.
    int pa = moy_board_pin("speaker", "pa");
    if (pa >= 0) {
        gpio_config_t io = {.pin_bit_mask = 1ULL << pa, .mode = GPIO_MODE_OUTPUT};
        gpio_config(&io);
        gpio_set_level(pa, moy_board()->speaker.pa_active_low ? 0 : 1);
    }
    s_state = MOY_AUD_OUT_RUNNING;
    s_why = "";
    return s_state;
}

int moy_aud_out_state(const char **why) {
    if (why != NULL) {
        *why = s_why;
    }
    return s_state;
}

int moy_aud_out_holds(void) {
    return s_tx != NULL;
}

int moy_aud_out_lead_ms(void) {
    speaker_cfg();
    return (int)(((uint32_t)DMA_DESC * DMA_FRAMES + (uint32_t)BLOCK_FRAMES * OUT_UP) * 1000u
                 / s_hz);
}

bool moy_aud_out_clock(uint32_t *frame, int64_t *heard_us) {
    portENTER_CRITICAL(&s_clk_mux);
    bool set = s_clk_set && s_running;
    *frame = s_clk_frame;
    *heard_us = s_clk_us;
    portEXIT_CRITICAL(&s_clk_mux);
    return set;
}

#else   // no output in this build: the host, the browser, a board with no pins

static int s_state = MOY_AUD_OUT_ABSENT;

void moy_aud_lock(void) {
}

int moy_aud_trylock(void) {
    return 1;
}

void moy_aud_unlock(void) {
}

#ifdef __EMSCRIPTEN__
uint64_t moy_aud_now_us(void) {
    return 0;
}
#else
uint64_t moy_aud_now_us(void) {
    return (uint64_t)moy_now_us();
}
#endif

// What pulls the mix on a host or in the browser is the per-frame render,
// which plays a compiled cart's stream as it mixes it; a board without pins
// has nothing that would.
int moy_aud_out_plays(void) {
#if MOY_ON_BOARD
    return 0;
#else
    return 1;
#endif
}

void moy_aud_out_shallow(int on) {
    (void)on;
}

int moy_aud_out_is_shallow(void) {
    return 0;
}

int moy_aud_out_rx_enable(int on) {
    (void)on;
    return -1;
}

int moy_aud_out_rx_read(void *buf, size_t bytes, size_t *got, uint32_t timeout_ms) {
    (void)buf;
    (void)bytes;
    (void)timeout_ms;
    *got = 0;
    return -1;
}

void moy_aud_out_reserve(void) {
}

int moy_aud_out_holds(void) {
    return 0;
}

int moy_aud_out_start(void) {
    return s_state;
}

int moy_aud_out_rate(void) {
#if MOY_ON_BOARD
    return moy_aud_rate();
#else
    return moy_aud_out_rate_get();
#endif
}

int moy_aud_out_channels(void) {
    return 1;
}

int moy_aud_out_state(const char **why) {
    if (why != NULL) {
        *why = "this build has no speaker";
    }
    return s_state;
}

int moy_aud_out_lead_ms(void) {
    return 0;
}

bool moy_aud_out_clock(uint32_t *frame, int64_t *heard_us) {
    *frame = 0;
    *heard_us = 0;
    return false;
}

#endif

// -- the probe: the speaker's rate against the mix's --------------------------------

static void fixed(char *out, size_t cap, uint32_t num, uint32_t den, int places) {
    uint32_t scale = places == 3 ? 1000u : 10000u;
    uint64_t v = den ? ((uint64_t)num * scale + den / 2u) / den : 0u;
    snprintf(out, cap, places == 3 ? "%u.%03u" : "%u.%04u",
             (unsigned)(v / scale), (unsigned)(v % scale));
}

size_t moy_aud_out_probe(char *buf, size_t cap) {
    static uint32_t last_w, w0, st0_rendered, st0_written;
    static uint64_t last_t, t0;
    moy_aud_stats_t st;
    moy_aud_stats(&st);
    uint64_t now = moy_aud_now_us();
    if (st.written == last_w || now - last_t < 1000000u) {
        if (st.written == last_w) {
            last_t = now;
        }
        return 0;
    }
    if (last_t == 0u || t0 == 0u) {
        // The first sample after sound starts is the base of every window.
        last_w = w0 = st.written;
        last_t = t0 = now;
        st0_rendered = st.rendered_out;
        st0_written = st.written;
        return 0;
    }
    uint32_t rate = (uint32_t)moy_aud_out_rate();
    uint32_t win_us = (uint32_t)(now - last_t);
    uint32_t eff = (uint32_t)(((uint64_t)(st.written - last_w) * 1000000u) / win_us);
    uint32_t ceff = (uint32_t)(((uint64_t)(st.written - w0) * 1000000u) / (uint32_t)(now - t0));
    char ratio[16], cum[16], seam[16];
    fixed(ratio, sizeof ratio, eff, rate, 3);
    fixed(cum, sizeof cum, ceff, rate, 4);
    fixed(seam, sizeof seam, st.rendered_out - st0_rendered, st.written - st0_written, 4);
    last_w = st.written;
    last_t = now;
    uint32_t sc[5];
    int open = 0;
    char snd[64] = "";
    if (moy_aud_snd_counts(0, sc, &open)) {
        snprintf(snd, sizeof snd, " snd=%u/%u/%u/%u/%u", (unsigned)sc[0],
                 (unsigned)sc[1], (unsigned)sc[2], (unsigned)sc[3], (unsigned)sc[4]);
    }
    int n = snprintf(buf, cap,
                     "AUDIORATE eff=%u want=%u ratio=%s cum=%s seam=%s under=%u "
                     "lockw=%u lockh=%u parse=%u trig=%u lat=%u/%u%s",
                     (unsigned)eff, (unsigned)rate, ratio, cum, seam,
                     (unsigned)st.underruns, (unsigned)st.lock_wait_us_max,
                     (unsigned)st.lock_hold_us_max, (unsigned)st.bank_parse_us_max,
                     (unsigned)st.trig, (unsigned)st.trig_us_last,
                     (unsigned)st.trig_us_max, snd);
    return n > 0 ? ((size_t)n < cap ? (size_t)n : cap - 1u) : 0u;
}
