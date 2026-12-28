cmake_minimum_required(VERSION 3.22.1)
project(lsx4_retro_host LANGUAGES C CXX)
add_link_options("-Wl,-z,max-page-size=16384")
add_subdirectory("${CMAKE_CURRENT_LIST_DIR}/../../third_party/libretrodroid/libretrodroid" libretrodroid)
