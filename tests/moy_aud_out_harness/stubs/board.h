// What moy_aud_out.c takes of ESP-IDF, FreeRTOS and the kernel, as one header:
// the stubs beside it only include this. The I2S driver's rules are main.c's.
#ifndef H_BOARD_H
#define H_BOARD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERR_NO_MEM 0x101
#define ESP_ERR_INVALID_STATE 0x103
#define IRAM_ATTR

// -- FreeRTOS: one thread runs every scenario
typedef int BaseType_t;
typedef uint32_t TickType_t;
typedef void *TaskHandle_t;
typedef void *SemaphoreHandle_t;
typedef int portMUX_TYPE;
#define pdTRUE 1
#define portMAX_DELAY 0xffffffffu
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(m) ((void)(m))
#define portEXIT_CRITICAL(m) ((void)(m))
#define pdMS_TO_TICKS(ms) ((TickType_t)(ms) / 10u)
static inline SemaphoreHandle_t xSemaphoreCreateMutex(void) { return malloc(1); }
static inline BaseType_t xSemaphoreTake(SemaphoreHandle_t s, TickType_t t) { (void)s; (void)t; return pdTRUE; }
static inline void xSemaphoreGive(SemaphoreHandle_t s) { (void)s; }
static inline void vTaskDelete(TaskHandle_t t) { (void)t; }
static inline void moy_task_delete(int id, TaskHandle_t t) { (void)id; (void)t; }

// -- GPIO
typedef int gpio_num_t;
typedef struct { uint64_t pin_bit_mask; int mode; } gpio_config_t;
#define GPIO_MODE_OUTPUT 2
static inline esp_err_t gpio_config(const gpio_config_t *c) { (void)c; return ESP_OK; }
extern int g_amp;
static inline esp_err_t gpio_set_level(int p, int v) { (void)p; (void)v; g_amp++; return ESP_OK; }

// -- I2S
typedef int i2s_port_t;
typedef struct h_chan *i2s_chan_handle_t;
typedef enum { I2S_SLOT_MODE_MONO = 1, I2S_SLOT_MODE_STEREO = 2 } i2s_slot_mode_t;
typedef struct { int id, role, dma_desc_num, dma_frame_num; bool auto_clear; } i2s_chan_config_t;
typedef struct { uint32_t sample_rate_hz; int mclk_multiple; } i2s_std_clk_config_t;
typedef struct { int bits; i2s_slot_mode_t slot_mode; int slot_mask; } i2s_std_slot_config_t;
typedef struct {
    gpio_num_t mclk, bclk, ws, dout, din;
    struct { bool mclk_inv, bclk_inv, ws_inv; } invert_flags;
} i2s_std_gpio_config_t;
typedef struct {
    i2s_std_clk_config_t clk_cfg;
    i2s_std_slot_config_t slot_cfg;
    i2s_std_gpio_config_t gpio_cfg;
} i2s_std_config_t;
typedef struct { void *data; } i2s_event_data_t;
typedef struct { bool (*on_send_q_ovf)(i2s_chan_handle_t, i2s_event_data_t *, void *); } i2s_event_callbacks_t;
#define I2S_ROLE_MASTER 0
#define I2S_GPIO_UNUSED -1
#define I2S_MCLK_MULTIPLE_256 256
#define I2S_STD_SLOT_BOTH 3
#define I2S_DATA_BIT_WIDTH_16BIT 16
#define I2S_CHANNEL_DEFAULT_CONFIG(i, r) {.id = (i), .role = (r), .dma_desc_num = 6, .dma_frame_num = 240}
#define I2S_STD_CLK_DEFAULT_CONFIG(hz) {.sample_rate_hz = (hz), .mclk_multiple = 256}
#define I2S_STD_MSB_SLOT_DEFAULT_CONFIG(b, m) {.bits = (b), .slot_mode = (m), .slot_mask = 1}
#define I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(b, m) {.bits = (b), .slot_mode = (m), .slot_mask = 3}
esp_err_t i2s_new_channel(const i2s_chan_config_t *c, i2s_chan_handle_t *tx, i2s_chan_handle_t *rx);
esp_err_t i2s_del_channel(i2s_chan_handle_t h);
esp_err_t i2s_channel_init_std_mode(i2s_chan_handle_t h, const i2s_std_config_t *c);
esp_err_t i2s_channel_register_event_callback(i2s_chan_handle_t h, const i2s_event_callbacks_t *c, void *ctx);
esp_err_t i2s_channel_enable(i2s_chan_handle_t h);
esp_err_t i2s_channel_disable(i2s_chan_handle_t h);
esp_err_t i2s_channel_ring(i2s_chan_handle_t h, uint32_t desc, uint32_t size);
esp_err_t i2s_channel_write(i2s_chan_handle_t h, const void *p, size_t n, size_t *w, uint32_t ms);
esp_err_t i2s_channel_read(i2s_chan_handle_t h, void *p, size_t n, size_t *got, uint32_t ms);

// -- the I2S registers chan_whole and chan_open write
typedef int i2s_dev_t;
extern i2s_dev_t h_i2s_dev;
#define I2S_LL_GET_HW(i) ((void)(i), &h_i2s_dev)
void i2s_ll_tx_set_raw_clk_div(i2s_dev_t *hw, uint32_t n, uint32_t x, uint32_t y, uint32_t z, uint32_t yn1);
void i2s_ll_rx_set_raw_clk_div(i2s_dev_t *hw, uint32_t n, uint32_t x, uint32_t y, uint32_t z, uint32_t yn1);
void i2s_ll_share_bck_ws(i2s_dev_t *hw, bool on);
void i2s_ll_tx_enable_clock(i2s_dev_t *hw);
void i2s_ll_tx_disable_clock(i2s_dev_t *hw);
void i2s_ll_rx_enable_clock(i2s_dev_t *hw);
void i2s_ll_rx_disable_clock(i2s_dev_t *hw);
typedef int soc_module_clk_t;
#define I2S_CLK_SRC_DEFAULT 0
#define ESP_CLK_TREE_SRC_FREQ_PRECISION_CACHED 0
static inline esp_err_t esp_clk_tree_src_get_freq_hz(soc_module_clk_t c, int p, uint32_t *hz) {
    (void)c; (void)p;
    *hz = 160000000u;
    return ESP_OK;
}

// -- the kernel's
#define MOY_BOARD_NONE 0
#define MOY_BOARD_CODEC_ES8311 1
#define MOY_BOARD_CODEC_AW88298 2
typedef struct { struct { uint32_t rate; uint8_t i2s, codec; bool pa_active_low, mclk_whole; } speaker; } moy_board_t;
const moy_board_t *moy_board(void);
int moy_board_pin(const char *row, const char *pin);
static inline int64_t moy_now_us(void) { return 0; }
static inline TickType_t moy_ticks(uint32_t ms) { return ms / 10u + 1u; }
#define MOY_TASK_AUDIO 0
bool moy_task_spawn_as(int id, const char *name, uint32_t stack, int prio, int core,
                       void (*fn)(void *), void *arg, TaskHandle_t *out);
static inline uint32_t ulTaskNotifyTake(int clear, TickType_t t) { (void)clear; (void)t; return 1; }
extern int g_woken;
static inline void xTaskNotifyGive(TaskHandle_t t) { (void)t; g_woken++; }
#endif // H_BOARD_H
