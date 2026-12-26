# The ESP32-P4X-EYE's first light (README.md): an ESP-IDF project of its own,
# built by experiments/first_light/build.sh.
cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
set(COMPONENTS main)
project(p4x_eye_first_light)
