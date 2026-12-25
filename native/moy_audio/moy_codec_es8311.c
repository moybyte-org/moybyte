// moy_codec_es8311: moy_codec_es8311.h has the contract. The sequence is the
// one Espressif's es8311 component writes for a slave codec on MCLK at 256 fs,
// 16-bit Philips I2S, DAC to the output driver (the factory firmware's and
// Waveshare's demo's).

#include "moy_codec_es8311.h"
#include "moy_aud.h"            // MOY_ON_BOARD

#if MOY_ON_BOARD
#include "py/mpconfig.h"        // MOY_HAS_SPEAKER_BCK: the board has a speaker
#endif

#if MOY_ON_BOARD && defined(MOY_HAS_SPEAKER_BCK)

#include <stddef.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_bus.h"

static uint16_t s_id;
static int s_mismatch = -1;

static int wr(uint8_t dev, uint8_t reg, uint8_t v) {
    uint8_t b[2] = {reg, v};
    return moy_bus_write(dev, b, 2);
}

static int rd(uint8_t dev, uint8_t reg, uint8_t *v) {
    return moy_bus_write_read(dev, &reg, 1, v, 1);
}

// What the sequence leaves in each register it sets, in the order it writes
// them: the I2C noise filter and the references (esp_codec_dev's open), the
// clock tree for 256 fs (pre-divider 1, multiplier 1, ADC and DAC dividers 1,
// single speed, LRCK 256, the 0x10 oversampling), the serial port as a 16-bit
// I2S slave, then the power-up, DAC on, output to the driver, the equaliser
// bypassed, 0 dB, unmuted.
static const uint8_t SEQ[][2] = {
    {0x44, 0x08}, {0x0B, 0x00}, {0x0C, 0x00}, {0x10, 0x1F}, {0x11, 0x7F},
    {0x01, 0x3F}, {0x02, 0x00}, {0x05, 0x00}, {0x03, 0x10}, {0x04, 0x10},
    {0x07, 0x00}, {0x08, 0xFF}, {0x06, 0x03},
    {0x09, 0x0C}, {0x0A, 0x0C},
    {0x0D, 0x01}, {0x0E, 0x02}, {0x12, 0x00}, {0x13, 0x10}, {0x1C, 0x6A},
    {0x37, 0x08}, {0x32, 0xBF}, {0x31, 0x00},
};

const char *moy_es8311_init(int rate) {
    (void)rate;                 // MCLK is 256 x whatever the channel runs at
    uint8_t dev, hi = 0, lo = 0;
    if (moy_bus_add(MOY_ES8311_ADDR, 50, &dev) != MOY_BUS_OK) {
        return "the I2C bus would not take the ES8311";
    }
    if (rd(dev, 0xFD, &hi) != MOY_BUS_OK || rd(dev, 0xFE, &lo) != MOY_BUS_OK) {
        return "the ES8311 does not answer on the bus";
    }
    s_id = (uint16_t)((hi << 8) | lo);
    if (s_id != 0x8311) {
        return "the chip at 0x18 is not an ES8311";
    }
    if (wr(dev, 0x00, 0x1F) != MOY_BUS_OK) {            // reset
        return "the ES8311 refused its reset";
    }
    vTaskDelay(pdMS_TO_TICKS(20));
    wr(dev, 0x00, 0x00);
    for (size_t i = 0; i < sizeof(SEQ) / sizeof(SEQ[0]); i++) {
        if (SEQ[i][0] == 0x01) {
            wr(dev, 0x00, 0x80);                        // power on, slave
        }
        if (wr(dev, SEQ[i][0], SEQ[i][1]) != MOY_BUS_OK) {
            return "an ES8311 register write failed";
        }
    }
    s_mismatch = 0;
    for (size_t i = 0; i < sizeof(SEQ) / sizeof(SEQ[0]); i++) {
        uint8_t v = 0;
        if (rd(dev, SEQ[i][0], &v) != MOY_BUS_OK || v != SEQ[i][1]) {
            s_mismatch++;
        }
    }
    return NULL;
}

// The amplifier on MIC1P/MIC1N at 3 dB a step, the ramp, the ADC's digital
// gain none and its volume 0 dB, as esp_codec_dev's start; muted, the volume
// at its least and the input off.
bool moy_es8311_mic(int gain_db) {
    uint8_t dev;
    if (moy_bus_add(MOY_ES8311_ADDR, 50, &dev) != MOY_BUS_OK) {
        return false;
    }
    if (gain_db <= 0) {
        return wr(dev, 0x17, 0x00) == MOY_BUS_OK && wr(dev, 0x14, 0x00) == MOY_BUS_OK;
    }
    return wr(dev, 0x14, (uint8_t)(0x10 | (gain_db / 3))) == MOY_BUS_OK
           && wr(dev, 0x15, 0x40) == MOY_BUS_OK && wr(dev, 0x16, 0x20) == MOY_BUS_OK
           && wr(dev, 0x1B, 0x0A) == MOY_BUS_OK && wr(dev, 0x17, 0xBF) == MOY_BUS_OK;
}

void moy_es8311_check(uint16_t *chip_id, int *mismatches) {
    *chip_id = s_id;
    *mismatches = s_mismatch;
}

#endif
