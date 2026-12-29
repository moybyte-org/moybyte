# Moybyte moy_gfx native module: VM-neutral RGB565 pixel kernel for the compositor.
# Modeled on ext_mod/moy_alloc/micropython.cmake.
#
# libmoy/ is moy-spec's own raster, vendored verbatim (libmoy/UPSTREAM.md) and
# compiled in with MOY_PIXEL_RGB565 -- the direct-colour build, because this
# console's canvas holds 16-bit words rather than palette indices (SPEC.md 1.1
# leaves that to the host). Some of moy_gfx's verbs are thin wrappers over it and
# the rest are still moybyte's own; UPSTREAM.md says which and why.

add_library(usermod_moy_gfx INTERFACE)

# libmoy's three .c files are NOT listed here: they are #included by
# libmoy_kernels.c, which exists to compile them at -O3 alongside the kernel
# that calls them. Listing them here as well would define every symbol twice.
# That file's header explains why the pragma cannot live in the vendored copies.
#
# moy_gfx_kernels.c is the COMPOSITOR and the libmoy bridge (the host's
# runtime/host/gfx_binding.py links the same file); it carries its own -O3 pragma. moy_text.c is
# the one UI text path, over its rasterizer; moy_backdrop.c a theme's
# backdrop; moy_table.c a picture whose 256 colours move, moy_stamp.c what is laid into one and taken off again, moy_swarm.c the small lights that fly over it; moy_shape.c the 2026-10 look's shapes and shadows; moy_scr.c a
# whole screen with no canvas (the boot splash, the kernel's screens); moy_path.c
# filled paths and the outline faces; moy_gfx_dma.c the S3's copies and
# fills by DMA; moy_gfx_base.c the wire order they all
# write in (each its header).
# THIS LIST AND
# micropython.mk'S ARE TWINS -- the .mk is what the unix build reads, and the
# two have drifted before (when six verbs became libmoy calls, cmake gained the
# sources and the .mk did not, and the unix port stopped linking).
target_sources(usermod_moy_gfx INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_gfx.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_gfx_kernels.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_gfx_dma.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_gfx_base.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_text.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_shape.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_path.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_scr.c
    ${CMAKE_CURRENT_LIST_DIR}/libmoy_kernels.c
)

# A theme's backdrop, an app's drawing and the toolkit's large smooth letters, and a
# picture whose colours move: the widget toolkit's, so an image without it (the XIAO Zero) has none of them.
if(EXISTS ${CMAKE_CURRENT_LIST_DIR}/../moy_ui)
    target_sources(usermod_moy_gfx INTERFACE
        ${CMAKE_CURRENT_LIST_DIR}/moy_backdrop.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_table.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_stamp.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_swarm.c)
else()
    target_compile_definitions(usermod_moy_gfx INTERFACE MOY_GFX_NO_TOOLKIT=1)
endif()

target_include_directories(usermod_moy_gfx INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CMAKE_CURRENT_LIST_DIR}/libmoy
)

# The pixel format is a libmoy BUILD option and must be the same for every
# translation unit that sees moy.h -- it changes the size of moy_pixel and
# therefore the layout of moy_canvas. A mismatch links cleanly and corrupts
# memory, so it is set here, once, for the whole module.
target_compile_definitions(usermod_moy_gfx INTERFACE MOY_PIXEL_RGB565=1)

# moy_gfx_dma.c has the numbers a memory-to-memory pair may go by.
if(IDF_TARGET STREQUAL "esp32s3")
    target_link_options(usermod_moy_gfx INTERFACE
        "-Wl,--wrap=gdma_get_free_m2m_trig_id_mask")
endif()

target_link_libraries(usermod INTERFACE usermod_moy_gfx)
