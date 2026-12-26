# moy_usb: the `usb` device API's driver (moy_usb.h) -- the USB host on a
# board's OTG port (a P4's high-speed one, an S3's full-speed one), its class
# drivers over ESP-IDF's USB Host Library (the `usb` component, already in the
# esp32 port's IDF_COMPONENTS), the OTG PHY's one owner (moy_usb_phy.h, which
# the drive, native/moy_usbdisk, shares) and a compiled program's handles on
# it (moy_usb_dev.c). Its records go through native/moy_input's rings.

add_library(usermod_moy_usb INTERFACE)

target_sources(usermod_moy_usb INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/moy_usb.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_usb_dev.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_usb_host.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_usb_keep.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_usb_phy.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_usb.c
)

target_include_directories(usermod_moy_usb INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CMAKE_CURRENT_LIST_DIR}/../moy_input
    ${CMAKE_CURRENT_LIST_DIR}/../moy_spine
    ${CMAKE_CURRENT_LIST_DIR}/../moy_kernel
)

target_link_libraries(usermod INTERFACE usermod_moy_usb)

# A bench build for an enumeration's every step (MOYBYTE_USB_DEBUG=1 in the
# build's environment): ESP-IDF's USB host component and moy_usb_host.c
# compiled with their DEBUG log lines over the image's ERROR ceiling, which
# moy_usb.trace(4) then turns on. The board build writes the
# switch into the included file only when it changed (moybyte_stage_native),
# so the next build without it configures again and drops it.
include(${CMAKE_CURRENT_LIST_DIR}/moy_usb_debug.gen.cmake OPTIONAL)
if(MOY_USB_DEBUG AND COMMAND idf_component_get_property)
    idf_component_get_property(moy_usb_idf_lib usb COMPONENT_LIB)
    target_compile_definitions(${moy_usb_idf_lib} PRIVATE LOG_LOCAL_LEVEL=4)
    target_compile_definitions(usermod_moy_usb INTERFACE MOY_USB_DEBUG_LOG=1)
endif()
