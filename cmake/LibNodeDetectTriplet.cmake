include_guard(GLOBAL)

function(libnode_detect_triplet out_var)
  set(_supported_triplets "win-x64;win-arm64;linux-x64;linux-arm64;darwin-x64;darwin-arm64")

  if(DEFINED LIBNODE_TRIPLET AND NOT "${LIBNODE_TRIPLET}" STREQUAL "")
    if(NOT "${LIBNODE_TRIPLET}" IN_LIST _supported_triplets)
      message(FATAL_ERROR
        "[libnode] Unsupported LIBNODE_TRIPLET='${LIBNODE_TRIPLET}'. "
        "Supported triplets: ${_supported_triplets}")
    endif()
    set(${out_var} "${LIBNODE_TRIPLET}" PARENT_SCOPE)
    return()
  endif()

  if(CMAKE_SYSTEM_NAME STREQUAL "Windows")
    set(_os "win")
  elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set(_os "linux")
  elseif(CMAKE_SYSTEM_NAME STREQUAL "Darwin")
    set(_os "darwin")
  else()
    message(FATAL_ERROR
      "[libnode] Unsupported target OS CMAKE_SYSTEM_NAME='${CMAKE_SYSTEM_NAME}'. "
      "Supported triplets: ${_supported_triplets}.")
  endif()

  set(_raw_arch "")
  if(_os STREQUAL "darwin" AND DEFINED CMAKE_OSX_ARCHITECTURES AND NOT "${CMAKE_OSX_ARCHITECTURES}" STREQUAL "")
    # Honor an explicit Apple arch override (single arch; per-slice builds). Takes the first.
    list(GET CMAKE_OSX_ARCHITECTURES 0 _raw_arch)
  elseif(_os STREQUAL "win" AND DEFINED CMAKE_VS_PLATFORM_NAME AND NOT "${CMAKE_VS_PLATFORM_NAME}" STREQUAL "")
    set(_raw_arch "${CMAKE_VS_PLATFORM_NAME}")
  elseif(DEFINED CMAKE_CXX_COMPILER_ARCHITECTURE_ID AND NOT "${CMAKE_CXX_COMPILER_ARCHITECTURE_ID}" STREQUAL "")
    set(_raw_arch "${CMAKE_CXX_COMPILER_ARCHITECTURE_ID}")
  elseif(DEFINED CMAKE_C_COMPILER_ARCHITECTURE_ID AND NOT "${CMAKE_C_COMPILER_ARCHITECTURE_ID}" STREQUAL "")
    set(_raw_arch "${CMAKE_C_COMPILER_ARCHITECTURE_ID}")
  else()
    set(_raw_arch "${CMAKE_SYSTEM_PROCESSOR}")
  endif()

  string(TOLOWER "${_raw_arch}" _arch_lower)
  if(_arch_lower MATCHES "^(x64|amd64|x86_64)$")
    set(_arch "x64")
  elseif(_arch_lower MATCHES "^(arm64|aarch64)$")
    set(_arch "arm64")
  else()
    message(FATAL_ERROR
      "[libnode] Unsupported target CPU architecture '${_raw_arch}' on ${CMAKE_SYSTEM_NAME}. "
      "Supported triplets: ${_supported_triplets} (or override via -DLIBNODE_TRIPLET=...).")
  endif()

  set(${out_var} "${_os}-${_arch}" PARENT_SCOPE)
endfunction()
