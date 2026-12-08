# The installer's ESP-IDF project (native/moy_installer/README.md), built per
# board by tools/esp32_build_lib.sh's moybyte_build_installer, which writes the
# board's inputs (tools/installer_build.py config) and names their directory in
# MOY_INSTALLER_GEN: an environment variable, because a component's
# CMakeLists runs again in script mode while requirements expand, where no -D
# variable is set.
cmake_minimum_required(VERSION 3.16)
if(NOT DEFINED ENV{MOY_INSTALLER_GEN})
    message(FATAL_ERROR "the installer builds through moybyte_build_installer (MOY_INSTALLER_GEN)")
endif()
include($ENV{MOY_INSTALLER_GEN}/installer.cmake)
set(SDKCONFIG_DEFAULTS ${MOY_INSTALLER_SDKCONFIG_DEFAULTS})
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
set(COMPONENTS main)
project(moy_installer)
