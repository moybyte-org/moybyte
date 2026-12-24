# moy_world: the 2D event world (moy_world.h) and its Python face, the module
# `moy_world`. A console takes it in board.toml ([[native.shared.take]]); a
# board that runs no carts denies it.
# THIS FILE AND micropython.mk ARE TWINS.

add_library(usermod_moy_world INTERFACE)
target_sources(usermod_moy_world INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_world.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_world.c)
target_include_directories(usermod_moy_world INTERFACE ${CMAKE_CURRENT_LIST_DIR}
    ${CMAKE_CURRENT_LIST_DIR}/../moy_kernel)
# MOYCORE_WORLD: a build that takes this module opens its Lua face in moycore
# (native/moycore/moycore_world.h).
target_compile_definitions(usermod_moy_world INTERFACE MOYCORE_WORLD=1)
target_link_libraries(usermod INTERFACE usermod_moy_world)
