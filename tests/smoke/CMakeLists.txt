cmake_minimum_required(VERSION 3.20)

project(libnode_smoke_test LANGUAGES C CXX)

enable_testing()

option(SMOKE_USE_LIBCXX "Configure smoke test target with CloverNT/libcxx-build use-libcxx.cmake" OFF)

if(SMOKE_USE_LIBCXX)
  include("${LIBCXX_ROOT}/cmake/use-libcxx.cmake")
endif()

set(LIBNODE_SOURCE_DIR "${CMAKE_CURRENT_LIST_DIR}/../.." CACHE PATH
  "Path to libnode CMake wrapper root")

include(FetchContent)
FetchContent_Declare(
  libnode
  SOURCE_DIR "${LIBNODE_SOURCE_DIR}"
)
FetchContent_MakeAvailable(libnode)

add_executable(libnode_smoke main.cpp)

if(SMOKE_USE_LIBCXX)
  target_use_libcxx(libnode_smoke)
endif()

libnode_configure_target(libnode_smoke)

add_test(
  NAME libnode_embed_smoke
  COMMAND libnode_smoke
)
