# moy_exec: code a native module makes (moy_exec.h), the P4s' and the
# ESP32-S3s' take. Its switch, MOY_OS_EXEC, reaches every usermod source, the
# native tier's among them (native/moy_elf/micropython.cmake says why that is
# harmless). It is a mapping of PSRAM, so a chip without one denies it in
# board.toml.
if(NOT (CONFIG_IDF_TARGET_ESP32P4 OR CONFIG_IDF_TARGET_ESP32S3))
    message(FATAL_ERROR "moy_exec is an ESP32-P4's or ESP32-S3's take: this board.toml should deny it")
endif()

add_library(usermod_moy_exec INTERFACE)
target_sources(usermod_moy_exec INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_exec.c)
target_include_directories(usermod_moy_exec INTERFACE ${CMAKE_CURRENT_LIST_DIR})
target_compile_definitions(usermod_moy_exec INTERFACE MOY_OS_EXEC=1)
target_link_libraries(usermod INTERFACE usermod_moy_exec)
