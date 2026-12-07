// moy_usb_phy: the OTG controller's PHY (moy_usb_phy.h).

#include "moy_usb_phy.h"

#include <stddef.h>

#if defined(__has_include)
#if __has_include("esp_private/usb_phy.h")
#define PHY_ON_BOARD 1
#endif
#endif

#if defined(PHY_ON_BOARD)

#include "esp_private/usb_phy.h"
#include "esp_system.h"

static usb_phy_handle_t s_otg;          // the OTG side's, while it has the PHY

#if MOY_USB_PHY_SERIAL
#include "soc/rtc_cntl_reg.h"

static usb_phy_handle_t s_usj;          // USB-Serial/JTAG's, made by a hand-back
static int s_shutdown;

static void usj_back(void) {
    if (s_otg != NULL) {
        usb_del_phy(s_otg);
        s_otg = NULL;
    }
    if (s_usj == NULL) {
        usb_phy_config_t c = {.controller = USB_PHY_CTRL_SERIAL_JTAG};
        usb_new_phy(&c, &s_usj);
    }
}

// A restart while the OTG side has the PHY: back on USB-Serial/JTAG first,
// so the next start's console and the ROM's loader are where the dev
// channel is.
static void on_shutdown(void) {
    if (s_otg != NULL) {
        usj_back();
    }
}

// Before anything prints: a selection that outlived the reset (the RTC
// domain keeps it across a software reset) put back on USB-Serial/JTAG.
__attribute__((constructor)) static void usj_at_start(void) {
    if (REG_GET_BIT(RTC_CNTL_USB_CONF_REG, RTC_CNTL_SW_HW_USB_PHY_SEL)) {
        REG_CLR_BIT(RTC_CNTL_USB_CONF_REG, RTC_CNTL_SW_HW_USB_PHY_SEL | RTC_CNTL_SW_USB_PHY_SEL);
    }
}
#endif

int moy_usb_phy_otg(int host) {
    if (s_otg != NULL) {
        return 0;
    }
    usb_phy_config_t c = {
        .controller = USB_PHY_CTRL_OTG,
        .otg_mode = host ? USB_OTG_MODE_HOST : USB_OTG_MODE_DEVICE,
        #if CONFIG_IDF_TARGET_ESP32P4
        .target = USB_PHY_TARGET_UTMI,
        .otg_speed = host ? USB_PHY_SPEED_UNDEFINED : USB_PHY_SPEED_HIGH,
        #else
        .target = USB_PHY_TARGET_INT,
        #endif
    };
    #if MOY_USB_PHY_SERIAL
    if (s_usj != NULL) {
        usb_del_phy(s_usj);
        s_usj = NULL;
    }
    #endif
    if (usb_new_phy(&c, &s_otg) != ESP_OK) {
        s_otg = NULL;
        #if MOY_USB_PHY_SERIAL
        usj_back();
        #endif
        return -1;
    }
    #if MOY_USB_PHY_SERIAL
    if (!s_shutdown) {
        esp_register_shutdown_handler(on_shutdown);
        s_shutdown = 1;
    }
    #endif
    return 0;
}

void moy_usb_phy_free(void) {
    #if MOY_USB_PHY_SERIAL
    usj_back();
    #else
    if (s_otg != NULL) {
        usb_del_phy(s_otg);
        s_otg = NULL;
    }
    #endif
}

#endif
