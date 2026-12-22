# moy_exec: executable memory for a native module (moy_exec.h), the P4s'
# take. Its switch, MOY_OS_EXEC, reaches every usermod source, the native
# tier's among them (native/moy_elf/micropython.cmake says why that is
# harmless). Only a P4 runs modules in U-mode under the PMP the rule rests
# on, so a board on another chip denies it in board.toml.
if(NOT CONFIG_IDF_TARGET_ESP32P4)
    message(FATAL_ERROR "moy_exec is an ESP32-P4 board's take: this board.toml should deny it")
endif()

add_library(usermod_moy_exec INTERFACE)
target_sources(usermod_moy_exec INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_exec.c)
target_include_directories(usermod_moy_exec INTERFACE ${CMAKE_CURRENT_LIST_DIR})
target_compile_definitions(usermod_moy_exec INTERFACE MOY_OS_EXEC=1)
target_link_libraries(usermod INTERFACE usermod_moy_exec)
