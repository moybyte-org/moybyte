# moy_sh: the terminal's C shell (README.md) -- dash's sources, the session,
# the C built-ins, the board's host table and the serial face -- and the
# MicroPython module the console's door handler writes a program's streams
# through (modmoy_sh.c). Its .mk twin is the browser console's
# (firmware/web_runner/build.sh): the shell for the site's, the Terminal's
# face over the serving board's shell for the bundle the boards bake.
#
# The shell builds as its OWN static library, as moy_wasm's runtime does,
# because dash's sources take `-include dash_config.h` and the shell's POSIX
# shim (moy_sh_posix.h renames read, write, open, kill ... to the session's),
# which must reach no other usermod file, and because dash's generic header
# names (error.h, var.h, init.h, ...) must not join the MicroPython
# component's include path. moy_sh_board.c rides in the library without the
# shim: it is the kernel's side, over moy_kernel's and moy_store's headers.
# A usermod runs inside the main component's CMakeLists, so the library takes
# the IDF build's flags explicitly. The screen face (moy_sh_screen.c) and its
# grid (moy_term.c) ride in it beside the serial face, without the shim too,
# and so does the faceless job (moy_sh_job.c),
# and on an image that carries the toolkit (native/moy_ui staged beside it)
# the Terminal's face (moy_sh_face.c), which draws through its engine, and
# the recovery floor's screen over it (moy_sh_floor.c); on one without it,
# the console's palette alone (moy_sh_palette.c, generated), so that the
# shell's colours are the console's there too.

set(MOY_SH ${CMAKE_CURRENT_LIST_DIR})
file(GLOB MOY_SH_DASH_SRCS ${MOY_SH}/dash/*.c)
list(APPEND MOY_SH_DASH_SRCS
    ${MOY_SH}/dash/bltin/printf.c
    ${MOY_SH}/dash/bltin/test.c
    ${MOY_SH}/moy_sh.c
    ${MOY_SH}/moy_sh_sys.c
    ${MOY_SH}/moy_sh_cmds.c)

add_library(moy_sh_core STATIC ${MOY_SH_DASH_SRCS}
    ${MOY_SH}/moy_sh_arena.c
    ${MOY_SH}/moy_sh_fmt.c
    ${MOY_SH}/moy_sh_cands.c
    ${MOY_SH}/moy_sh_board.c
    ${MOY_SH}/moy_sh_screen.c
    ${MOY_SH}/moy_sh_job.c
    ${MOY_SH}/moy_sh_store.c
    ${MOY_SH}/moy_term.c
    ${MOY_SH}/moy_sh_app.c
    ${MOY_SH}/moy_sh_edit.c
    ${MOY_SH}/moy_sh_top.c
    ${MOY_SH}/moy_sh_ssh.c)
if(EXISTS ${MOY_SH}/../moy_ui/moy_ui_api.h)
    target_sources(moy_sh_core PRIVATE ${MOY_SH}/moy_sh_face.c ${MOY_SH}/moy_sh_floor.c)
endif()
set_source_files_properties(${MOY_SH_DASH_SRCS} PROPERTIES
    COMPILE_OPTIONS "-include;${MOY_SH}/dash_config.h;-I${MOY_SH}/dash")

idf_build_get_property(_moy_sh_inc INCLUDE_DIRECTORIES GENERATOR_EXPRESSION)
idf_build_get_property(_moy_sh_opts COMPILE_OPTIONS GENERATOR_EXPRESSION)
idf_build_get_property(_moy_sh_copts C_COMPILE_OPTIONS GENERATOR_EXPRESSION)
idf_build_get_property(_moy_sh_defs COMPILE_DEFINITIONS GENERATOR_EXPRESSION)
idf_build_get_property(_moy_sh_cfg CONFIG_DIR)

target_include_directories(moy_sh_core PRIVATE
    ${MOY_SH}
    ${MOY_SH}/../moy_store
    ${MOY_SH}/../moy_spine
    ${MOY_SH}/../moy_kernel
    ${MOY_SH}/../moy_net
    ${MOY_SH}/../moy_ui
    ${MOY_SH}/../moy_gfx
    ${MOY_SH}/../moy_glass
    ${_moy_sh_cfg}
    "${_moy_sh_inc}")
# the ssh app's client (moy_sh_ssh.c): moy_ssh's header where the board
# stages it, its calls weak where the board builds no client
if(EXISTS ${MOY_SH}/../moy_ssh/moy_ssh.h)
    target_include_directories(moy_sh_core PRIVATE ${MOY_SH}/../moy_ssh)
endif()
target_compile_definitions(moy_sh_core PRIVATE "${_moy_sh_defs}")
# -Os after the build's own level (the consoles build -O2): a shell is typed
# at, never on a frame's path, and its image cost is what each board's
# headroom floor pays.
target_compile_options(moy_sh_core PRIVATE
    "${_moy_sh_opts}"
    $<$<COMPILE_LANGUAGE:C>:${_moy_sh_copts}>
    -Os)
# md5sum and sha256sum hash with the ESP-IDF's mbedTLS (its headers and its
# config come with idf::mbedtls).
target_link_libraries(moy_sh_core PRIVATE
    idf::freertos idf::heap idf::newlib idf::vfs idf::esp_common idf::esp_system
    idf::esp_hw_support idf::esp_timer idf::soc idf::hal idf::log idf::mbedtls)

add_library(usermod_moy_sh INTERFACE)
target_sources(usermod_moy_sh INTERFACE ${MOY_SH}/modmoy_sh.c)
target_include_directories(usermod_moy_sh INTERFACE ${MOY_SH})
target_link_libraries(usermod_moy_sh INTERFACE moy_sh_core)
# The palette alone where the toolkit is not: an object of the image's own,
# since the shell's references to it are weak and a weak reference pulls no
# archive member.
if(NOT EXISTS ${MOY_SH}/../moy_ui/moy_ui_api.h)
    target_sources(usermod_moy_sh INTERFACE ${MOY_SH}/moy_sh_palette.c)
endif()
target_link_libraries(usermod INTERFACE usermod_moy_sh)
