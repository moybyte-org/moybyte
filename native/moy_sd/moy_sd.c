// moy_sd: the board's card in C (moy_sd.h). modmoy_sd.c is its Python face.
//
// THE T-DECK shares ONE SPI host (SPI2) between the ST7789 panel and the
// microSD card. machine.SDCard hard-hangs the board when the panel is live
// because it calls spi_bus_initialize() again on a host esp_lcd already owns
// -- two driver stacks fighting over one peripheral. The ESP-IDF-documented
// fix ("Sharing the SPI Bus Among SD Cards and Other SPI Devices") is to
// initialize the bus ONCE and ATTACH each driver as a device: esp_lcd already
// ran spi_bus_initialize(), so here only sdspi_host_init() and
// sdspi_host_init_device() (which spi_bus_add_device's the card) run, and the
// card is probed. No bus re-init, no teardown of the panel -- SD reads AND
// writes work while the display runs, as long as nothing flushes the panel
// mid-transaction (the console's store sessions run between frames, and the
// recovery floor's shell between its draws).
//
// THE GUITION S3's card is the same sdspi card on a host of its own (SPI3):
// the bus is initialised here, once, and never torn down -- a machine.SDCard's
// finaliser frees its host at a VM stop, which the kernel's store must
// outlive. THE P4s' card is on SDMMC slot 0, powered by LDO4, likewise
// initialised once and kept: the host is shared with the C6's slot 1, so only
// the card's slot is ever deinitialised, and only by a failed bring-up.
//
// A TRANSFER NEVER ALLOCATES: what it moves through is made at bring-up and
// kept for the card's life, so a card op is never refused for want of memory
// (a refused write inside a FAT close is a lost write). Callers are one at a
// time: native/moy_store's card volume under the store's lock, and the USB
// disk (native/moy_usbdisk) only while the store holds no card.

#include "moy_kmem.h"

#include <string.h>

#include "py/mpconfig.h"         // the board's MOY_HAS_<ROW>_<PIN>
#include "moy_sd.h"

#ifdef MOY_ON_BOARD
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "driver/gpio.h"
#include "driver/sdspi_host.h"
#include "driver/spi_master.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdmmc_cmd.h"
#include "esp_private/sdmmc_common.h"
#include "soc/soc_caps.h"
#if SOC_SDMMC_HOST_SUPPORTED
#include "driver/sdmmc_host.h"
#endif
#include "moy_board.h"
#define MOY_SD_HAVE_IDF 1
#else
#define MOY_SD_HAVE_IDF 0
#endif

#define MOY_SD_KHZ 20000

#if MOY_SD_HAVE_IDF && CONFIG_IDF_TARGET_ESP32P4
#include "esp_rom_sys.h"
#include "soc/reg_base.h"
#include "soc/lp_wdt_reg.h"
#include "soc/hp_system_reg.h"
#include "soc/reset_reasons.h"
// THE AXI DEADLOCK. The SDMMC host's DMA reaches memory through the AXI
// interconnect's CPU port, and a restart that cuts one of its write bursts
// leaves the interconnect holding the transfer: ICM_DLOCK_STATUS names the
// CPU port, a write, and the deadlock interrupt's raw bit is set. Nothing
// but a chip reset clears it -- not ESP-IDF's restart (a CPU reset), not
// the SDMMC module's own reset -- and until one, both of the host's slots
// time out every data transfer (the card's reads, the C6's SDIO), which
// loops the console to the recovery floor. ESP-IDF's restart idles the DMA
// first (patches/p4_restart_idles_the_sdmmc_dma.patch); this is the floor
// under it: a boot that finds the deadlock held resets the chip through the
// LP watchdog's RTC stage, once (a boot that the watchdog's reset began
// leaves it be and says so). The bootloader's own watchdog is still counting
// here (ESP-IDF disables it as the app's main task starts, after the
// constructors), so the stage is armed with its counter fed back to 0: a
// stage-0 hold below a count already past it never matches, and the boot
// hung in the wait with nothing on its console. A reset that has not come
// within the wait's bound lets the boot go on, to the recovery floor at worst.
// HELD, not recorded: the deadlock bit and DLOCK_STATUS are sticky, and a
// healthy Guition P4 sets them while it runs (INT_RAW 0x3, DLOCK_STATUS
// 0x8ca, its card and Wi-Fi working), so a boot after any reset may find
// them. What a healthy board never shows is the CPU port's AHB-to-AXI bridge
// busy with nothing running (HP_SYSTEM_ICM_CPU_H2X_CFG's BRIDGE_BUSY: 0 in
// 2000 reads of a running Guition, set on the bad boots #320 read): the bit and a
// bridge still busy across MOY_H2X_HELD_US are the deadlock.
#define MOY_ICM_DLOCK_STATUS (DR_REG_AXI_ICM_BASE + 0x8)
#define MOY_ICM_INT_RAW (DR_REG_AXI_ICM_BASE + 0xc)
#define MOY_ICM_DLOCK_BIT 1u
#define MOY_RWDT_STG_RESET_RTC 4u
#define MOY_RWDT_WAIT_US 200000u
#define MOY_H2X_HELD_US 1000u

static bool sd_h2x_busy(void) {
    return (REG_READ(HP_SYSTEM_ICM_CPU_H2X_CFG_REG) & HP_SYSTEM_CPU_ICM_H2X_BRIDGE_BUSY) != 0;
}

__attribute__((constructor)) static void sd_axi_deadlock_check(void) {
    if (!(REG_READ(MOY_ICM_INT_RAW) & MOY_ICM_DLOCK_BIT) || !sd_h2x_busy()) {
        return;
    }
    esp_rom_delay_us(MOY_H2X_HELD_US);
    if (!sd_h2x_busy()) {
        return;
    }
    uint32_t st = REG_READ(MOY_ICM_DLOCK_STATUS);
    if (esp_rom_get_reset_reason(0) == RESET_REASON_SYS_RWDT) {
        esp_rom_printf("Moybyte P4: AXI deadlock (ICM %08x) after a chip reset; left be\n", (unsigned)st);
        return;
    }
    esp_rom_printf("Moybyte P4: AXI deadlock (ICM %08x) held over the restart; resetting the chip\n",
        (unsigned)st);
    esp_rom_delay_us(2000);
    REG_WRITE(LP_WDT_WPROTECT_REG, 0x50D83AA1u);
    REG_WRITE(LP_WDT_CONFIG1_REG, 100);
    REG_WRITE(LP_WDT_CONFIG0_REG, LP_WDT_WDT_EN | (MOY_RWDT_STG_RESET_RTC << LP_WDT_WDT_STG0_S)
        | LP_WDT_WDT_FLASHBOOT_MOD_EN | (7u << LP_WDT_WDT_SYS_RESET_LENGTH_S)
        | (7u << LP_WDT_WDT_CPU_RESET_LENGTH_S));
    REG_WRITE(LP_WDT_FEED_REG, LP_WDT_FEED);
    REG_WRITE(LP_WDT_WPROTECT_REG, 0);
    esp_rom_delay_us(MOY_RWDT_WAIT_US);
    esp_rom_printf("Moybyte P4: the chip reset did not come; booting on\n");
}
#endif

// A card on the SPI panel's host is reached only with the panel's gate held:
// the bus's turn, and where the card's MISO is the panel's D/C pad (the
// CoreS3's), the feeder drained and the pad turned to the card
// (native/moy_lcd's moy_lcd_card_gate, which nests). Weak, as is
// moy_lcd_rail_settled below: a board without that panel calls nothing.
#if __has_include("moy_lcd.h")
#include "moy_lcd.h"
#else
void moy_lcd_card_gate(int on);
void moy_lcd_rail_settled(void);
#endif
#pragma weak moy_lcd_card_gate
static void card_gate(int on) {
    if (moy_lcd_card_gate != NULL) {
        moy_lcd_card_gate(on);
    }
}

// The card rides the rail the panel's bring-up raised: it is asked once that
// has settled (moy_lcd_rail_settled), however soon after the panel its asker
// comes: the recovery floor straight after it, the VM's boot at the edge of
// the rail's settling, so a boot that came quicker met the card unanswering
// and fell back to the internal store. Before the gate, so the wait holds
// no bus.
#pragma weak moy_lcd_rail_settled
static void rail_settled(void) {
    if (moy_lcd_rail_settled != NULL) {
        moy_lcd_rail_settled();
    }
}

// Which card the board has, from which of its board.toml [hardware] rows it
// has (tools/board_config.py's hw_defines): `sdmmc0` an SDMMC card on slot 0;
// an `sd_cs` on `spi2` a card attached to the panel's bus, the `radio_cs`
// beside it parked where there is one; `spi3` a card on a bus of its own. The
// pins are the profile's, read at the bring-up (moy_board.h).
#if defined(MOY_HAS_SDMMC0_CLK)
#define SD_MMC 1
#elif defined(MOY_HAS_SPI2_SD_CS)
#define SD_SPI_HOST SPI2_HOST
#define SD_SPI_ROW "spi2"
#define SD_SPI_CS "sd_cs"
#define SD_SPI_ATTACH 1
#elif defined(MOY_HAS_SPI3_CS)
#define SD_SPI_HOST SPI3_HOST
#define SD_SPI_ROW "spi3"
#define SD_SPI_CS "cs"
#endif

#define MOY_SD_SECTOR 512
// Sectors per multi-block command, so a transfer holds a shared SPI bus for
// at most this many sectors at a time; on SDMMC also the bounce's size.
#define MOY_SD_RUN 32

#if MOY_SD_HAVE_IDF
static sdmmc_card_t *s_card = NULL;
static sdspi_dev_handle_t s_dev = -1;
static bool s_host_inited = false;
static int s_mmc_slot = -1;
static moy_sd_stats_t s_stats;
// An SDMMC transfer's bounce, MOY_SD_RUN sectors made at bring-up: PSRAM on
// cache-line bounds where the host reaches PSRAM (the P4's), else internal
// DMA memory.
static uint8_t *s_bounce = NULL;

#if defined(SD_SPI_HOST) && defined(MOY_HAS_PSRAM)
// sdspi keeps each command, token and CRC it clocks out in its caller's stack
// frame; on a stack in PSRAM (the saver's, a shell's) the SPI driver took an
// internal DMA block for every one of them, per transaction, and with internal
// DMA memory short the card op failed ESP_ERR_NO_MEM. The patched sdspi moves
// them through its slot's own DMA-capable bounce instead, so a transfer runs
// on whichever stack asked for it and takes nothing.
#if !defined(SDSPI_HOST_STACK_BOUNCE)
#error "an SPI card on a PSRAM board needs sdspi's stack bounce: moybyte_patch_sdspi_stack_bounce"
#endif
#define MOY_SD_PSRAM_STACKS 1
#endif

const moy_sd_stats_t *moy_sd_stats(int reset) {
    if (reset) {
        memset(&s_stats, 0, sizeof(s_stats));
    }
    return &s_stats;
}

void moy_sd_card_release(void) {
    if (s_card != NULL) {
        moy_kfree(s_card);
        s_card = NULL;
    }
    if (s_bounce != NULL) {
        heap_caps_free(s_bounce);
        s_bounce = NULL;
    }
#if SOC_SDMMC_HOST_SUPPORTED
    if (s_mmc_slot >= 0) {
        sdmmc_host_deinit_slot(s_mmc_slot);
        s_mmc_slot = -1;
    }
#endif
    if (s_dev >= 0) {
        sdspi_host_remove_device(s_dev);
        s_dev = -1;
    }
    if (s_host_inited) {
        sdspi_host_deinit();
        s_host_inited = false;
    }
}

uint32_t moy_sd_card_sectors(void) {
    return s_card != NULL ? (uint32_t)s_card->csd.capacity : 0u;
}

// A failed step gives back what the bring-up took and names itself.
static int failed(esp_err_t err, const char *step, const char **what) {
    moy_sd_card_release();
    *what = step;
    return err;
}

// The card's state is no DMA buffer: PSRAM.
static sdmmc_card_t *card_state(void) {
    return moy_kalloc(sizeof(sdmmc_card_t), MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
}

static int probe(sdmmc_host_t *host, const char **what) {
    s_card = card_state();
    if (s_card == NULL) {
        return failed(ESP_ERR_NO_MEM, "card_state", what);
    }
    esp_err_t err = sdmmc_card_init(host, s_card);
    return err != ESP_OK ? failed(err, "card_init", what) : ESP_OK;
}

#if defined(SD_SPI_HOST)
// `count` sectors through sdspi as multi-block commands of up to MOY_SD_RUN
// sectors: on a write the card's busy time is paid once per command instead
// of once per sector, and that wait is most of what a single-block write
// costs. sdspi moves every block through its own DMA buffer (516 bytes,
// internal, taken at the card's first data command, at mount, and kept) and
// copies to or from `buf` with the CPU, so `buf` goes to the card as it is,
// through sdmmc_{read,write}_sectors_dma: the public sdmmc_read_sectors would
// refuse a PSRAM `buf` and take a DMA block per call for it.
static int spi_io(uint32_t start, uint8_t *buf, uint32_t count, int write) {
    esp_err_t err = ESP_OK;
    for (uint32_t i = 0; i < count && err == ESP_OK; i += MOY_SD_RUN) {
        uint32_t n = count - i < MOY_SD_RUN ? count - i : MOY_SD_RUN;
        uint8_t *at = buf + (size_t)i * MOY_SD_SECTOR;
        size_t len = (size_t)n * MOY_SD_SECTOR;
        err = write ? sdmmc_write_sectors_dma(s_card, at, start + i, n, len)
                    : sdmmc_read_sectors_dma(s_card, at, start + i, n, len);
    }
    return err;
}

#endif

#if defined(SD_SPI_HOST)
// The card as an sdspi device on the host's bus.
static int spi_up(const char **what) {
#if !defined(SD_SPI_ATTACH)
    spi_bus_config_t bus = {
        .sclk_io_num = moy_board_pin(SD_SPI_ROW, "sclk"),
        .mosi_io_num = moy_board_pin(SD_SPI_ROW, "mosi"),
        .miso_io_num = moy_board_pin(SD_SPI_ROW, "miso"),
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = MOY_SD_RUN * MOY_SD_SECTOR,
    };
    // A bus initialised before (a bring-up that failed later) is kept.
    esp_err_t err = spi_bus_initialize(SD_SPI_HOST, &bus,
                                       SPI_DMA_CH_AUTO);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        *what = "bus";
        return err;
    }
#else
    esp_err_t err;
#endif
    int park_cs = moy_board_pin(SD_SPI_ROW, "radio_cs");
    if (park_cs >= 0) {
        gpio_set_level(park_cs, 1);
        gpio_config_t park = {
            .pin_bit_mask = 1ULL << park_cs,
            .mode = GPIO_MODE_OUTPUT,
        };
        gpio_config(&park);
        gpio_set_level(park_cs, 1);
    }
    err = sdspi_host_init();
    if (err != ESP_OK) {
        return failed(err, "host_init", what);
    }
    s_host_inited = true;
    sdspi_device_config_t dev = SDSPI_DEVICE_CONFIG_DEFAULT();
    dev.host_id = SD_SPI_HOST;
    dev.gpio_cs = (gpio_num_t)moy_board_pin(SD_SPI_ROW, SD_SPI_CS);
    err = sdspi_host_init_device(&dev, &s_dev);
    if (err != ESP_OK) {
        return failed(err, "init_device", what);
    }
    sdmmc_host_t host = SDSPI_HOST_DEFAULT();
    host.slot = s_dev;
    host.max_freq_khz = MOY_SD_KHZ;
    return probe(&host, what);
}
#endif

#if defined(SD_MMC) && SOC_SDMMC_HOST_SUPPORTED
// The card on its SDMMC slot, its LDO switched on first: software-owned, tied
// to the 3.3V rail, then powered, and given 10 ms to settle before CMD0.
// Stock MicroPython never enables it, and without it the card times out
// whether one is there or not.
static int mmc_up(const char **what) {
    uint32_t ldo_reg = moy_board()->card.ldo_reg;
    if (ldo_reg != 0) {
        volatile uint32_t *ldo = (volatile uint32_t *)ldo_reg;
        *ldo |= (1u << 7) | (1u << 14);
        *ldo |= 1u << 8;
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    sdmmc_slot_config_t cfg = SDMMC_SLOT_CONFIG_DEFAULT();
    cfg.clk = (gpio_num_t)moy_board_pin("sdmmc0", "clk");
    cfg.cmd = (gpio_num_t)moy_board_pin("sdmmc0", "cmd");
    cfg.d0 = (gpio_num_t)moy_board_pin("sdmmc0", "d0");
    // A row with no d1 is a 1-bit bus: the pins D1 to D3 would use are other
    // signals on that board.
    cfg.d1 = (gpio_num_t)moy_board_pin("sdmmc0", "d1");
    cfg.d2 = (gpio_num_t)moy_board_pin("sdmmc0", "d2");
    cfg.d3 = (gpio_num_t)moy_board_pin("sdmmc0", "d3");
    cfg.width = cfg.d1 == GPIO_NUM_NC ? 1 : 4;
    // The host is initialised here or by whoever holds another slot
    // (ESP-Hosted's).
    esp_err_t err = sdmmc_host_init();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        return failed(err, "mmc host_init", what);
    }
    err = sdmmc_host_init_slot(0, &cfg);
    if (err != ESP_OK) {
        return failed(err, "mmc slot", what);
    }
    s_mmc_slot = 0;
#if SOC_SDMMC_PSRAM_DMA_CAPABLE
    const uint32_t caps = MALLOC_CAP_SPIRAM | MALLOC_CAP_CACHE_ALIGNED;
#else
    const uint32_t caps = MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL;
#endif
    s_bounce = heap_caps_malloc(MOY_SD_RUN * MOY_SD_SECTOR, caps);
    if (s_bounce == NULL) {
        return failed(ESP_ERR_NO_MEM, "bounce", what);
    }
    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.slot = 0;
    host.max_freq_khz = MOY_SD_KHZ;
    return probe(&host, what);
}
#endif

int moy_sd_card_up(uint32_t *sectors, const char **what) {
    *what = "";
    if (s_card == NULL) {
#if defined(SD_SPI_HOST)
        rail_settled();
        card_gate(1);
        int err = spi_up(what);
        card_gate(0);
#elif defined(SD_MMC) && SOC_SDMMC_HOST_SUPPORTED
        int err = mmc_up(what);
#else
        int err = ESP_ERR_NOT_SUPPORTED;
        *what = "no card";
#endif
        if (err != ESP_OK) {
            return err;
        }
    }
    *sectors = moy_sd_card_sectors();
    return ESP_OK;
}

// `count` sectors from or to `buf`, which may live anywhere (a PSRAM
// bytearray, unaligned). On SPI through spi_io, on the caller's stack. On
// SDMMC as runs of up to MOY_SD_RUN sectors through the bounce, which the
// host's DMA reaches (aligned PSRAM on the P4); each run is one multi-block
// command.
int moy_sd_card_io(uint32_t start, uint8_t *buf, uint32_t count, int write) {
    if (s_card == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (count == 0) {
        return ESP_OK;
    }
    s_stats.calls++;
    s_stats.sectors += count;
    esp_err_t err = ESP_OK;
#if defined(SD_SPI_HOST)
#ifdef MOY_SD_PSRAM_STACKS
    volatile uint8_t here = 0;
    s_stats.psram_stack += esp_ptr_external_ram((const void *)&here);
#endif
    card_gate(1);
    err = spi_io(start, buf, count, write);
    card_gate(0);
#else
    for (uint32_t i = 0; i < count && err == ESP_OK; i += MOY_SD_RUN) {
        uint32_t n = count - i < MOY_SD_RUN ? count - i : MOY_SD_RUN;
        uint8_t *at = buf + (size_t)i * MOY_SD_SECTOR;
        if (write) {
            memcpy(s_bounce, at, (size_t)n * MOY_SD_SECTOR);
            err = sdmmc_write_sectors(s_card, s_bounce, start + i, n);
        } else {
            err = sdmmc_read_sectors(s_card, s_bounce, start + i, n);
            if (err == ESP_OK) {
                memcpy(at, s_bounce, (size_t)n * MOY_SD_SECTOR);
            }
        }
    }
#endif
    if (err != ESP_OK) {
        s_stats.errors++;
        s_stats.nomem += err == ESP_ERR_NO_MEM;
    }
    return err;
}

#endif // MOY_SD_HAVE_IDF
