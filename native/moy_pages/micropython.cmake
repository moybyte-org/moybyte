# moy_pages: big PSRAM blocks of scattered 64 KB pages mapped side by side
# through the MMU (moy_pages.h). The wrap makes ESP-IDF's PSRAM pointer check
# know the window (moy_pages_esp.c); a board with no PSRAM never calls it.


add_library(usermod_moy_pages INTERFACE)

target_sources(usermod_moy_pages INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/moy_pages.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_pages_esp.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_pages.c
)

target_include_directories(usermod_moy_pages INTERFACE ${CMAKE_CURRENT_LIST_DIR})

# -u pulls the wrap's object in: its only callers are in a library linked
# after this one, and the kernel's call to moy_pages_boot is weak.
target_link_options(usermod_moy_pages INTERFACE "-Wl,--wrap=esp_psram_check_ptr_addr"
    "-Wl,-u,__wrap_esp_psram_check_ptr_addr")

target_link_libraries(usermod INTERFACE usermod_moy_pages)
