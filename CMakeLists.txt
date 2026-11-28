cmake_minimum_required(VERSION 3.20)

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  project(libnode_prebuilt LANGUAGES CXX)
endif()

set(LIBNODE_VERSION "" CACHE STRING
  "Node.js version to download (e.g. v26.13.1 or 'latest'). Defaults to FetchContent GIT_TAG if semver, else LIBNODE_DEFAULT_VERSION.")
set(LIBNODE_TRIPLET "" CACHE STRING
  "Override target triplet (win-x64, win-arm64, linux-x64, linux-arm64). Auto-detected if empty.")
set(LIBNODE_REPOSITORY "CloverNT/libnode" CACHE STRING
  "GitHub owner/repo hosting prebuilt libnode releases.")
set(LIBNODE_RELEASE_BASE_URL "https://github.com/${LIBNODE_REPOSITORY}/releases/download" CACHE STRING
  "Base URL for downloading prebuilt libnode release assets.")
set(LIBNODE_CACHE_DIR "" CACHE PATH
  "Directory used to cache downloaded and extracted libnode prebuilds.")

option(LIBNODE_DOWNLOAD_SYMBOLS
  "Download and extract separate debug symbol archives (.pdb on Windows, .debug on Linux)." OFF)
option(LIBNODE_VERIFY_SHA256
  "Verify SHA-256 checksums of downloaded archives against SHA256SUMS.txt." ON)
option(LIBNODE_DEFINE_NOMINMAX
  "Define NOMINMAX on Windows consumers to avoid min/max macro conflicts with V8 headers." ON)
option(LIBNODE_ALLOW_CRT_MISMATCH
  "Bypass MSVC Debug CRT (/MDd) compile-time check when linking Release libnode.dll." OFF)
option(LIBNODE_COPY_LINUX_RUNTIME
  "Also copy libnode.so.<ABI> next to target executables on Linux (in addition to RPATH)." OFF)

# Optional overrides for offline builds or CI smoke tests
set(LIBNODE_LOCAL_ARCHIVE "" CACHE FILEPATH
  "Path to a local pre-downloaded libnode SDK archive (.zip / .tar.gz).")
set(LIBNODE_LOCAL_SYMBOLS_ARCHIVE "" CACHE FILEPATH
  "Path to a local pre-downloaded libnode symbols archive (.zip / .tar.gz).")
set(LIBNODE_EXPECTED_SHA256 "" CACHE STRING
  "Explicit expected SHA-256 checksum for the SDK archive.")
set(LIBNODE_EXPECTED_SYMBOLS_SHA256 "" CACHE STRING
  "Explicit expected SHA-256 checksum for the symbols archive.")

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/cmake")

include(LibNodeDefaultVersion)
include(LibNodeDetectTriplet)
include(LibNodeDownload)
include(LibNodeTarget)

libnode_resolve_version(_libnode_version)
libnode_detect_triplet(_libnode_triplet)
libnode_fetch_artifacts("${_libnode_version}" "${_libnode_triplet}" _libnode_sdk_root)
libnode_create_imported_target("${_libnode_sdk_root}" "${_libnode_triplet}")

set(LIBNODE_RESOLVED_VERSION "${_libnode_version}" CACHE INTERNAL "Resolved libnode version")
set(LIBNODE_DETECTED_TRIPLET "${_libnode_triplet}" CACHE INTERNAL "Detected libnode triplet")
set(LIBNODE_SDK_ROOT "${_libnode_sdk_root}" CACHE INTERNAL "Extracted libnode SDK directory")

message(STATUS
  "[libnode] Ready: version=${LIBNODE_RESOLVED_VERSION}, triplet=${LIBNODE_DETECTED_TRIPLET}, "
  "symbols=${LIBNODE_DOWNLOAD_SYMBOLS}, root=${LIBNODE_SDK_ROOT}")
