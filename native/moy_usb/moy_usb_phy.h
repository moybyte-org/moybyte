// moy_usb_phy: the OTG controller's PHY, one owner for the drive
// (native/moy_usbdisk) and the host (moy_usb_host.c), which take the port in
// turn (moy_usb.h's THE PORT).
//
// WHICH PHY, by chip:
//   ESP32-S3  the one internal full-speed PHY, which USB-Serial/JTAG has at
//             every start: the console's serial, its dev channel and the
//             flasher. Taking it for the OTG controller takes all three until
//             it is let go, which hands it back to USB-Serial/JTAG (the USJ
//             device enumerates again). A restart while the OTG side has it
//             hands it back first (a shutdown handler), and the image's start
//             puts it on USB-Serial/JTAG before anything prints (the RTC
//             domain keeps the selection across a software reset). The ROM
//             loader is reached by the board's BOOT button either way.
//   ESP32-P4  the high-speed port's UTMI PHY, the OTG controller's alone: the
//             dev channel is elsewhere and nothing switches.
//
// IDF's PHY driver holds a PHY for one handle at a time ("selected PHY is in
// use"), so the USB-Serial/JTAG handle the hand-back makes is this file's,
// let go when the OTG side takes the PHY again.

#ifndef MOY_USB_PHY_H
#define MOY_USB_PHY_H

#if defined(__has_include)
#if __has_include("sdkconfig.h")
#include "sdkconfig.h"
#endif
#endif

#if defined(CONFIG_IDF_TARGET_ESP32S3)
#define MOY_USB_PHY_SERIAL 1            // the PHY is the dev channel's
#else
#define MOY_USB_PHY_SERIAL 0
#endif

// The PHY on the OTG controller, as a host (`host` 1) or a device: 0, or -1.
int moy_usb_phy_otg(int host);
// The OTG side let go; on the S3 the PHY back on USB-Serial/JTAG.
void moy_usb_phy_free(void);

#endif // MOY_USB_PHY_H
