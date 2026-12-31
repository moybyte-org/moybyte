# moy_net: the links: WiFi, the ESP-NOW link, the HTTP core, the webhost, the
# sync RPC, the updater, the `http` device API (moy_fetch.c, the module
# moy_http, a compiled program's handles moy_fetch_dev.c) and the `lora` one (moy_lora.c over the LoRaWAN MAC moy_lorawan.c
# and moy_aes.c, the module moy_lora, a compiled program's handles
# moy_lora_dev.c) (docs/history/kernel_survival_2026-10.md section 6). Its
# CPython face is runtime/host/net_binding.py over the same C.
#
# The JSON scanner it reads a batch with is native/moy_spine/moy_json.c, and
# the store it applies one into and pulls from is native/moy_store, which
# compiles both: every image that takes moy_net takes moy_store. The bundle it
# serves is native/moy_web's, where the image takes that too. The sign-in's
# crypto (moy_seal.c) and the crypto rows' body (moy_crypto.c, which
# native/moy_app's door calls) are the ESP-IDF's mbedTLS here; the host and
# the browser compile the vendored copy (mbedtls/README.md). The crypto rows'
# Ed25519 is the vendored Monocypher on every tier (monocypher/README.md).

add_library(usermod_moy_net INTERFACE)

target_sources(usermod_moy_net INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/moy_http.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_net_port.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_sync.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_wifi.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_rxref.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_link.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_radio.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_radio_stream.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_sync_apply.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_webhost.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_webauth.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_tls_srv.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_live.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_live_dev.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_live_svc.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_seal.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_crypto.c
    ${CMAKE_CURRENT_LIST_DIR}/monocypher/monocypher.c
    ${CMAKE_CURRENT_LIST_DIR}/monocypher/monocypher-ed25519.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_ota.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_page.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_webconsole.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_gpio.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_dns.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_fetch.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_fetch_dev.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_http.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_aes.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_lorawan.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_lora.c
    ${CMAKE_CURRENT_LIST_DIR}/moy_lora_dev.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_lora.c
    ${CMAKE_CURRENT_LIST_DIR}/modmoy_net.c)

# -Os after the build's own level (the consoles build -O2) for Monocypher: a
# signature is checked or made at a connection's start or an update's check,
# never on a frame's path. A usermod source is compiled where the image's
# executable links it, the project's top directory, so the property is set
# there as well as here.
set_source_files_properties(
    ${CMAKE_CURRENT_LIST_DIR}/monocypher/monocypher.c
    ${CMAKE_CURRENT_LIST_DIR}/monocypher/monocypher-ed25519.c
    DIRECTORY ${CMAKE_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}
    PROPERTIES COMPILE_OPTIONS -Os)

target_include_directories(usermod_moy_net INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}
    ${CMAKE_CURRENT_LIST_DIR}/monocypher
    ${CMAKE_CURRENT_LIST_DIR}/../moy_spine
    ${CMAKE_CURRENT_LIST_DIR}/../moy_store
    ${CMAKE_CURRENT_LIST_DIR}/../moy_web)

# An app's prefs rows shared by its service here and its window in the page
# (moy_svc_prefs.c), where the image runs the apps' services (it takes
# moycore: the XIAO Zero, #256); the board's half links to it weakly.
if(EXISTS ${CMAKE_CURRENT_LIST_DIR}/../moycore)
    target_sources(usermod_moy_net INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_svc_prefs.c)
endif()

# The apps' secrets (moy_vault.c), where the image takes the widget toolkit: elsewhere no
# window asks for one.
if(EXISTS ${CMAKE_CURRENT_LIST_DIR}/../moy_ui)
    target_sources(usermod_moy_net INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_vault.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_proof.c)
    # ...and a person's sign-in to their Home Assistant on their phone.
    target_sources(usermod_moy_net INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_signin.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_token.c)
    # An app's open WebSocket too: a board with no window runs none that would hold one.
    target_sources(usermod_moy_net INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_sock.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_sock_in.c ${CMAKE_CURRENT_LIST_DIR}/moy_sock_dev.c)
    # And the console as a device in the house.
    target_sources(usermod_moy_net INTERFACE ${CMAKE_CURRENT_LIST_DIR}/moy_house.c
        ${CMAKE_CURRENT_LIST_DIR}/moy_house_wire.c ${CMAKE_CURRENT_LIST_DIR}/moy_house_dev.c)
else()
    target_compile_definitions(usermod_moy_net INTERFACE MOY_NO_VAULT=1 MOY_NO_SOCK=1 MOY_NO_SIGNIN=1 MOY_NO_HOUSE=1)
endif()

# The ring sources the device APIs post to (moy_fetch.c, moy_lora.c), where
# the image takes moy_input; the headless Zero does not, and they post nothing.
if(EXISTS ${CMAKE_CURRENT_LIST_DIR}/../moy_input)
    target_include_directories(usermod_moy_net INTERFACE ${CMAKE_CURRENT_LIST_DIR}/../moy_input)
endif()

# The received packets' references (moy_rxref.c).
target_link_options(usermod_moy_net INTERFACE "-Wl,--wrap=esp_pbuf_allocate")
# A certificate's dates (moy_net_port.c).
target_link_options(usermod_moy_net INTERFACE "-Wl,--wrap=mbedtls_platform_gmtime_r")

target_link_libraries(usermod INTERFACE usermod_moy_net)
