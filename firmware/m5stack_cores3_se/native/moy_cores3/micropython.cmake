# moy_cores3: the CoreS3 SE's own chips (the AXP2101, the AW9523, the BM8563,
# the Faces Bottom3's bar); modmoy_cores3.c's header says what it serves, and
# moy_cores3_power.c (moy_cores3.h) is the plain-C half the installer takes.

add_library(usermod_moy_cores3 INTERFACE)

target_sources(usermod_moy_cores3 INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_cores3.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_cores3_power.c
)

target_include_directories(usermod_moy_cores3 INTERFACE ${CMAKE_CURRENT_LIST_DIR})

target_link_libraries(usermod INTERFACE usermod_moy_cores3)
