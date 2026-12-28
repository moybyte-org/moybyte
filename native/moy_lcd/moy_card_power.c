// The rail the panel's bring-up raises (`power poweron`) and the power of the
// card that rides it (moy_lcd.h): one body for the OS's bring-up
// (modmoy_lcd.c) and the installer's (native/moy_installer's screen_lcd.c).

#include "moy_platform.h"

#include <stdio.h>

#include "driver/gpio.h"
#include "esp_attr.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_board.h"
#include "moy_lcd.h"

// THE RAIL: when the bring-up raised it, 0 where the board names none. What
// rides it -- the card on this bus, the T-Deck keyboard's C3 -- answers only
// once it has settled: a card asked straight after the panel's bring-up
// answered card_init with a timeout (#354).
#define MOY_LCD_RAIL_SETTLE_US 400000
static int64_t s_rail_us;

void moy_lcd_rail_settled(void) {
    if (s_rail_us == 0) {
        return;
    }
    int64_t left = s_rail_us + MOY_LCD_RAIL_SETTLE_US - moy_now_us();
    if (left > 0) {
        vTaskDelay(moy_ticks((uint32_t)((left + 999) / 1000)));
    }
}

// THE CARD'S POWER. The T-Deck's card is on the rail, but the lines into it
// hold it up through their pads while they are driven high (its CS above
// all), so the rail held low alone keeps the card's state for seconds; with
// the rail and every line of the bus low, 50 ms takes it. A card left
// answering its init but never ready (moy_sd.c, THE STUCK CARD) comes back
// only from that power cycle, which a CPU reset never gives: the card's
// bring-up asks for it (moy_lcd_card_power_cycle) and restarts, and the next
// bring-up gives it before it raises the rail. Kept in RTC memory, which a
// CPU reset leaves; the boot that took the cut asks for none, so a card the
// cut does not bring back costs one restart, never a loop.
#define MOY_LCD_CARD_CUT_MS 250
#define MOY_LCD_CARD_CUT_ASKED 0x5dc4c07u
static RTC_NOINIT_ATTR uint32_t s_card_cut;
static bool s_card_cut_done;

bool moy_lcd_card_power_cycle(void) {
    if (moy_board_pin("power", "poweron") < 0 || s_card_cut_done) {
        return false;
    }
    s_card_cut = MOY_LCD_CARD_CUT_ASKED;
    return true;
}

void moy_lcd_park_pin(int gpio, int level) {
    if (gpio < 0) {
        return;
    }
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << gpio,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&cfg);
    gpio_set_level(gpio, level);
}

void moy_lcd_rail_up(bool cut) {
    int rail = moy_board_pin("power", "poweron");
    cut |= s_card_cut == MOY_LCD_CARD_CUT_ASKED;
    s_card_cut = 0;
    if (rail < 0) {
        return;
    }
    if (cut) {
        static const char *const LINES[] = {"sck", "mosi", "tft_dc", "tft_cs", "sd_cs", "radio_cs"};
        moy_lcd_park_pin(rail, 0);
        for (size_t i = 0; i < sizeof(LINES) / sizeof(LINES[0]); i++) {
            moy_lcd_park_pin(moy_board_pin("spi2", LINES[i]), 0);
        }
        vTaskDelay(pdMS_TO_TICKS(MOY_LCD_CARD_CUT_MS));
        s_card_cut_done = true;
        printf("Moybyte SD: the card's power cut for %d ms\n", MOY_LCD_CARD_CUT_MS);
    }
    moy_lcd_park_pin(rail, 1);
    if (s_rail_us == 0) {
        s_rail_us = moy_now_us();
    }
}
