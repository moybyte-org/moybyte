include(${CMAKE_CURRENT_LIST_DIR}/../../first_light/common.cmake)
idf_component_register(SRCS main.c ${FIRST_LIGHT_SRCS} INCLUDE_DIRS ${FIRST_LIGHT_INCS}
                       PRIV_REQUIRES ${FIRST_LIGHT_REQS} esp_driver_i2s esp_driver_rmt)
