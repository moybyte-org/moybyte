# moy_prof: whole-image PC sampling. Device-only -- there is no .mk twin
# because the unix and wasm ports have no CPU of ours to sample, and the module
# compiles there to a stub that says so.
#
# esp_driver_gptimer is the timer; esp_system carries the Xtensa backtrace
# helper the S3 arm walks with. Both are IDF components rather than sources, so
# this stays a two-line module.

add_library(usermod_moy_prof INTERFACE)

target_sources(usermod_moy_prof INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_prof.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_prof_cache.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_prof_xip.c
)

target_include_directories(usermod_moy_prof INTERFACE ${CMAKE_CURRENT_LIST_DIR})

target_link_libraries(usermod INTERFACE usermod_moy_prof)

# The frame meter (modmoy_steal.c), a bench image's alone: no release takes
# an image built with the bench keys (tools/bench_keys.py). The board build
# writes the switch (MOYBYTE_STEAL_METER=1 in its environment) into the
# included file only when it changed (moybyte_stage_native).
include(${CMAKE_CURRENT_LIST_DIR}/moy_steal.gen.cmake OPTIONAL)
if(MOY_STEAL_METER)
    if("$ENV{MOYBYTE_BENCH_KEYS}" STREQUAL "")
        message(FATAL_ERROR "MOYBYTE_STEAL_METER is a bench image's: export MOYBYTE_BENCH_KEYS")
    endif()
    target_sources(usermod_moy_prof INTERFACE ${CMAKE_CURRENT_LIST_DIR}/modmoy_steal.c)
    target_link_options(usermod_moy_prof INTERFACE "-Wl,--wrap=vTaskSwitchContext"
        "-Wl,--wrap=xTaskIncrementTick" "-Wl,--wrap=moy_idle_tick" "-Wl,--wrap=moy_perf_account")
endif()
