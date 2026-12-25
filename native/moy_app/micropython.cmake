# moy_app: the app ABI's kernel half (README.md), over native/moy_spine's
# tables and settings rows, and the pointer type of native/moy_input. It also
# builds native/moy_store's user-files layer and its module `moy_ufiles`
# (moy_ufiles.h): the files role's server, which an image that denies this
# module carries none of. The layer reads covers with native/moy_png
# and writes pictures with the port's `deflate` compressor. A Lua app's role
# names (moy_app_lua.c) build against native/moy_lua's headers, and to nothing
# in an image without them. The crypto rows' body is native/moy_net's
# (moy_crypto.h), which every image that takes this module takes. The wasm
# import adapter (moy_app_wasm.c) is an engine's: an image that denies
# native/moy_wasm carries none, nor the module's names for it (MOY_APP_NO_WASM).
# THIS FILE AND micropython.mk ARE TWINS.

add_library(usermod_moy_app INTERFACE)
target_sources(usermod_moy_app INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/moy_app.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_app_lua.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_app_lua_dev.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_app.c
    ${CMAKE_CURRENT_LIST_DIR}/../moy_store/moy_ufiles.c
    ${CMAKE_CURRENT_LIST_DIR}/../moy_store/modmoy_ufiles.c)
if(EXISTS ${CMAKE_CURRENT_LIST_DIR}/../moy_wasm)
    target_sources(usermod_moy_app INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_app_wasm.c)
else()
    target_compile_definitions(usermod_moy_app INTERFACE MOY_APP_NO_WASM=1)
endif()
# -Os after the build's own level (the consoles build -O2) for the app ABI's
# own files: a grant, a policy check or a role row is a call an app makes
# now and then, never a frame's drawing. A usermod source is compiled where
# the image's executable links it, the project's top directory, so the
# property is set there as well as here.
set_source_files_properties(
    ${CMAKE_CURRENT_LIST_DIR}/moy_app.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_app_wasm.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_app_lua.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_app_lua_dev.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_app.c
    DIRECTORY ${CMAKE_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}
    PROPERTIES COMPILE_OPTIONS -Os)
target_include_directories(usermod_moy_app INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CMAKE_CURRENT_LIST_DIR}/../moy_spine
    ${CMAKE_CURRENT_LIST_DIR}/../moy_store
    ${CMAKE_CURRENT_LIST_DIR}/../moy_net
    ${CMAKE_CURRENT_LIST_DIR}/../moy_lua/lua)
# The pointer (native/moy_input) and the cover reader (native/moy_png), where
# the image stages them: the Zeros, which have neither, read no pointer and
# decode no cover.
foreach(dir moy_input moy_png)
    if(EXISTS ${CMAKE_CURRENT_LIST_DIR}/../${dir})
        target_include_directories(usermod_moy_app INTERFACE ${CMAKE_CURRENT_LIST_DIR}/../${dir})
    endif()
endforeach()
target_link_libraries(usermod INTERFACE usermod_moy_app)
