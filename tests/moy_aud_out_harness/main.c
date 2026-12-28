// moy_aud_out.c, the file the boards build, against a fake of the ESP-IDF I2S
// driver (v5.5.6, esp_driver_i2s) that keeps the rules a receive half beside a
// playing speaker lives by:
//   - a receive half set up beside a running transmit half with the same pins
//     and clocks is paired with it, and takes MCLK onto the receive clock
//     (i2s_hal_set_rx_clock); nothing puts it back;
//   - deleting a receive half stops the receive clock (i2s_del_channel);
//   - a ring is made by the mode's set-up or i2s_alloc_dma_desc, and freed by
//     i2s_free_dma_desc or the delete.
// Whatever stops, deletes or re-clocks the speaker while it plays is counted.
#include <stdio.h>
#include <string.h>

#include "moy_aud_out.c"

#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __func__, __LINE__, #c); exit(1); } } while (0)

struct h_chan {
    bool tx, ready, on;
    int desc, frames, slots;
    size_t ring;
};
static struct h_chan *g_tx, *g_rx;
static bool g_rx_clk, g_mclk_rx, g_share, g_no_mem, g_no_rx, g_no_task;
static const char *g_codec;
static int g_inits, g_tx_hits, g_codecs;
static bool g_tx_clk;
int g_amp, g_woken;
i2s_dev_t h_i2s_dev;

static moy_board_t g_board;
const moy_board_t *moy_board(void) { return &g_board; }
int moy_board_pin(const char *row, const char *pin) { (void)row; return pin[0]; }
bool moy_task_spawn_as(int id, const char *name, uint32_t stack, int prio, int core,
                       void (*fn)(void *), void *arg, TaskHandle_t *out) {
    (void)id; (void)name; (void)stack; (void)prio; (void)core; (void)fn; (void)arg;
    *out = &g_board;
    return !g_no_task;
}
const char *moy_es8311_init(int hz) { (void)hz; g_codecs++; return g_codec; }
const char *moy_aw88298_init(int hz) { (void)hz; g_codecs++; return g_codec; }
void moy_aud_render(int16_t *o, int n) { (void)o; (void)n; }
void moy_aud_render_st(int16_t *o, int n) { (void)o; (void)n; }
void moy_aud_set_rate(int hz) { (void)hz; }
uint32_t moy_aud_rendered(void) { return 0; }
void moy_aud_count_out(uint32_t w, uint32_t u) { (void)w; (void)u; }
void moy_aud_stats(moy_aud_stats_t *st) { memset(st, 0, sizeof(*st)); }
int moy_aud_snd_counts(int s, uint32_t c[5], int *open) { (void)s; (void)c; (void)open; return 0; }

// The codec's master clock runs while the speaker plays.
static void h_mclk(void) {
    if (g_tx != NULL && g_tx->on && g_mclk_rx) {
        CHECK(g_rx_clk);
    }
}

static struct h_chan *h_new(const i2s_chan_config_t *c, bool tx) {
    struct h_chan *h = calloc(1, sizeof(*h));
    h->tx = tx;
    h->desc = c->dma_desc_num;
    h->frames = c->dma_frame_num;
    return h;
}

esp_err_t i2s_new_channel(const i2s_chan_config_t *c, i2s_chan_handle_t *tx, i2s_chan_handle_t *rx) {
    if (tx != NULL) {
        CHECK(g_tx == NULL);
        *tx = g_tx = h_new(c, true);
    }
    if (rx != NULL) {
        CHECK(g_rx == NULL);
        *rx = g_rx = h_new(c, false);
    }
    return ESP_OK;
}

esp_err_t i2s_del_channel(i2s_chan_handle_t h) {
    CHECK(h != NULL && !h->on);
    if (h->tx) {
        g_tx = NULL;
    } else {
        g_rx = NULL;
        g_rx_clk = false;
    }
    free(h);
    h_mclk();
    return ESP_OK;
}

esp_err_t i2s_free_dma_desc(i2s_chan_handle_t h) {
    CHECK(!h->on && !h->tx);
    h->ring = 0;
    return ESP_OK;
}

esp_err_t i2s_alloc_dma_desc(i2s_chan_handle_t h, uint32_t bufsize) {
    CHECK(!h->on && h->ring == 0);
    if (g_no_mem) {
        return ESP_ERR_NO_MEM;
    }
    CHECK(bufsize == (uint32_t)(h->frames * h->slots * 2));
    h->ring = (size_t)h->desc * bufsize;
    return ESP_OK;
}

esp_err_t i2s_channel_init_std_mode(i2s_chan_handle_t h, const i2s_std_config_t *c) {
    CHECK(!h->ready);
    h->slots = c->slot_cfg.slot_mode == I2S_SLOT_MODE_MONO ? 1 : 2;
    if (g_no_rx && !h->tx) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t e = i2s_alloc_dma_desc(h, (uint32_t)(h->frames * h->slots * 2));
    if (e != ESP_OK) {
        return e;
    }
    if (h->tx) {
        g_share = g_mclk_rx = false;
    } else {
        g_inits++;
        CHECK(g_tx != NULL && g_tx->ready && g_share);
        g_rx_clk = g_mclk_rx = true;
    }
    h->ready = true;
    h_mclk();
    return ESP_OK;
}

esp_err_t i2s_channel_register_event_callback(i2s_chan_handle_t h, const i2s_event_callbacks_t *c, void *ctx) {
    (void)h; (void)c; (void)ctx;
    return ESP_OK;
}

esp_err_t i2s_channel_enable(i2s_chan_handle_t h) {
    CHECK(h->ready && !h->on && h->ring != 0);
    h->on = true;
    h_mclk();
    return ESP_OK;
}

esp_err_t i2s_channel_disable(i2s_chan_handle_t h) {
    CHECK(h->on);
    h->on = false;
    g_tx_hits += h->tx;
    return ESP_OK;
}

esp_err_t i2s_channel_ring(i2s_chan_handle_t h, uint32_t desc, uint32_t size) {
    CHECK(h->tx && !h->on && desc <= (uint32_t)h->desc);
    CHECK(size <= (uint32_t)(h->frames * h->slots * 2));
    h->ring = (size_t)desc * size;
    return ESP_OK;
}

esp_err_t i2s_channel_write(i2s_chan_handle_t h, const void *p, size_t n, size_t *w, uint32_t ms) {
    (void)h; (void)p; (void)ms;
    *w = n;
    return ESP_OK;
}

esp_err_t i2s_channel_read(i2s_chan_handle_t h, void *p, size_t n, size_t *got, uint32_t ms) {
    (void)ms;
    CHECK(h->on && h->ring != 0);
    memset(p, 1, n);
    *got = n;
    return ESP_OK;
}

void i2s_ll_tx_set_raw_clk_div(i2s_dev_t *hw, uint32_t n, uint32_t x, uint32_t y, uint32_t z, uint32_t yn1) {
    (void)hw; (void)n; (void)x; (void)y; (void)z; (void)yn1;
}
void i2s_ll_rx_set_raw_clk_div(i2s_dev_t *hw, uint32_t n, uint32_t x, uint32_t y, uint32_t z, uint32_t yn1) {
    (void)hw; (void)n; (void)x; (void)y; (void)z; (void)yn1;
}
void i2s_ll_share_bck_ws(i2s_dev_t *hw, bool on) {
    (void)hw;
    CHECK(g_tx != NULL && !g_tx->on);
    g_share = on;
}

void i2s_ll_tx_enable_clock(i2s_dev_t *hw) {
    (void)hw;
    g_tx_clk = true;
}
void i2s_ll_tx_disable_clock(i2s_dev_t *hw) {
    (void)hw;
    CHECK(g_tx != NULL && !g_tx->on);
    g_tx_clk = false;
}
void i2s_ll_rx_enable_clock(i2s_dev_t *hw) {
    (void)hw;
    g_rx_clk = true;
}
void i2s_ll_rx_disable_clock(i2s_dev_t *hw) {
    (void)hw;
    g_rx_clk = false;
    h_mclk();
}

// 46 ms of two slots, at the profile's rate.
#define RING ((size_t)RX_DESC * 256u * 4u)

static void hears(void) {
    uint8_t buf[64];
    size_t got = 0;
    CHECK(moy_aud_out_rx_read(buf, sizeof(buf), &got, 50) == 0 && got == sizeof(buf));
}

int main(int argc, char **argv) {
    g_board.speaker.rate = 22050u * OUT_UP;
    g_board.speaker.codec = OUT_UP == 2 ? MOY_BOARD_CODEC_ES8311 : MOY_BOARD_CODEC_AW88298;
    g_board.speaker.mclk_whole = OUT_UP == 1;
    CHECK(RING * 1000u / (g_board.speaker.rate * 4u) == 46u);

    // A start with no memory for its ring or its task gives back all it made
    // and is no verdict on the speaker: the next one starts it.
    g_no_mem = true;
    CHECK(moy_aud_out_start() == MOY_AUD_OUT_NONE && g_tx == NULL && g_rx == NULL);
    g_no_mem = false;
    g_no_task = true;
    CHECK(moy_aud_out_start() == MOY_AUD_OUT_NONE && g_tx == NULL && g_rx == NULL);
    g_no_task = false;
    g_tx_hits = 0;

    if (argc > 1) {                     // a codec that does not answer is dead for the boot
        g_codec = argv[1];
        CHECK(moy_aud_out_start() == MOY_AUD_OUT_FAILED && g_tx == NULL && g_rx == NULL);
        g_codec = NULL;
        CHECK(moy_aud_out_start() == MOY_AUD_OUT_FAILED && !strcmp(s_why, argv[1]));
        CHECK(s_task != NULL && !moy_aud_out_plays());      // its task waits: no stream opens on it
        printf("PASS\n");
        return 0;
    }

    // A receive half with no memory at the boot leaves the speaker made, and the
    // first recording sets it up.
    g_no_rx = true;
    g_inits = 0;
    CHECK(moy_aud_out_start() == MOY_AUD_OUT_RUNNING && g_tx->on && !g_rx->ready);
    CHECK(moy_aud_out_rx_enable(1) != 0 && g_inits == 0);
    g_no_rx = false;
    CHECK(moy_aud_out_rx_enable(1) == 0 && g_inits == 1 && g_rx->ring == RING);
    hears();
    CHECK(moy_aud_out_rx_enable(0) == 0 && g_tx_hits == 0);
    no_start(MOY_AUD_OUT_NONE, NULL);
    CHECK(g_tx == NULL && g_rx == NULL);
    s_running = 0;
    g_tx_hits = 0;

    // Made at the boot: the ring held, the receive half set up with none, and
    // nothing of it on.
    g_inits = 0;
    g_amp = g_woken = g_codecs = 0;
    moy_aud_out_reserve();
    struct h_chan *made_at = g_tx;
    CHECK(g_tx != NULL && !g_tx->on && g_tx->ring != 0 && moy_aud_out_holds());
    CHECK(g_inits == 1 && g_rx->ready && !g_rx->on && g_rx->ring == 0);
#if CONFIG_IDF_TARGET_ESP32S3
    CHECK(!g_tx_clk && !g_rx_clk);
#endif
    moy_aud_out_reserve();
    CHECK(g_tx == made_at);
    CHECK(moy_aud_out_state(NULL) == MOY_AUD_OUT_NONE && !moy_aud_out_plays());
    CHECK(g_codecs == 0 && g_amp == 0 && g_woken == 0);

    // The speaker alone holds no receive ring.
    CHECK(moy_aud_out_start() == MOY_AUD_OUT_RUNNING && moy_aud_out_plays());
    CHECK((made_at == NULL || g_tx == made_at) && g_tx->on);
#if CONFIG_IDF_TARGET_ESP32S3
    CHECK(g_tx_clk && g_rx_clk);
#endif
    CHECK(g_codecs == 1 && g_amp == 1 && g_woken == 1);
    size_t speaker = g_tx->ring;
    struct h_chan *ran = g_tx;
    CHECK(speaker == (size_t)DMA_DESC * DMA_FRAMES * OUT_CH * 2u && g_rx->ring == 0);
    CHECK(speaker * 1000u / (g_board.speaker.rate * OUT_CH * 2u) == (moy_l2_is_game() ? 69u : 139u));

    // Recordings: a ring while each lasts, the speaker never touched.
    for (int i = 0; i < 3; i++) {
        CHECK(moy_aud_out_rx_enable(1) == 0 && moy_aud_out_rx_enable(1) == 0);
        CHECK(g_rx->ring == RING);
        hears();
        CHECK(moy_aud_out_rx_enable(0) == 0 && moy_aud_out_rx_enable(0) == 0);
        CHECK(g_rx->ring == 0 && g_tx->on && g_tx->ring == speaker);
    }
    CHECK(g_inits == 1 && g_tx_hits == 0);

    // No memory for the ring: the open refuses, and the next one is asked.
    g_no_mem = true;
    CHECK(moy_aud_out_rx_enable(1) != 0 && g_rx->ring == 0 && g_tx->on);
    size_t got = 0;
    uint8_t b[4];
    CHECK(moy_aud_out_rx_read(b, sizeof(b), &got, 50) != 0);
    g_no_mem = false;
    CHECK(moy_aud_out_rx_enable(1) == 0);

    // A compiled cart's stream swaps the channel under the recording.
    moy_aud_out_shallow(1);
    chan_swap();
    CHECK(s_shallow && g_tx->on && g_rx->ring == RING);
    CHECK(g_tx == ran && g_tx->ring < speaker);     // short, in the memory it has
    hears();
    CHECK(moy_aud_out_rx_enable(0) == 0 && g_rx->ring == 0 && g_tx->on);

    // ...and between recordings: the receive half stands as it was set up.
    moy_aud_out_shallow(0);
    chan_swap();
    CHECK(g_rx->ring == 0 && g_inits == 1);
    CHECK(g_tx == ran && g_tx->ring == speaker);
    CHECK(moy_aud_out_rx_enable(1) == 0 && g_inits == 1);
    hears();
    CHECK(moy_aud_out_rx_enable(0) == 0 && g_rx->ring == 0 && g_tx->on);
    printf("PASS\n");
    return 0;
}
