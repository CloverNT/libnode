cmake_minimum_required(VERSION 3.20)

project(libnode_smoke_test LANGUAGES CXX)

enable_testing()

set(LIBNODE_SOURCE_DIR "${CMAKE_CURRENT_LIST_DIR}/../.." CACHE PATH
  "Path to libnode CMake wrapper root")

include(FetchContent)
FetchContent_Declare(
  libnode
  SOURCE_DIR "${LIBNODE_SOURCE_DIR}"
)
FetchContent_MakeAvailable(libnode)

add_executable(libnode_smoke main.cpp)
libnode_configure_target(libnode_smoke)

add_test(
  NAME libnode_embed_smoke
  COMMAND libnode_smoke
)
