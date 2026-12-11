include_guard(GLOBAL)

set(_LIBNODE_CMAKE_DIR "${CMAKE_CURRENT_LIST_DIR}")

function(libnode_create_imported_target sdk_root triplet)
  if(TARGET libnode::libnode)
    return()
  endif()

  set(_meta_file "${sdk_root}/share/libnode/libnode-metadata.cmake")
  set(LIBNODE_FEATURE_DEFINES
    "NODE_USE_V8_PLATFORM=1"
    "NODE_HAVE_I18N_SUPPORT=1"
    "HAVE_OPENSSL=1"
  )
  set(LIBNODE_PACKAGE_STDLIB "system")
  set(LIBNODE_PACKAGE_ABI_NAMESPACE "")
  set(LIBNODE_SONAME "")
  set(LIBNODE_MODULE_VERSION "")

  if(EXISTS "${_meta_file}")
    include("${_meta_file}")
  endif()

  set(_include_dir "${sdk_root}/include/node")
  if(NOT EXISTS "${_include_dir}/node.h")
    message(FATAL_ERROR "[libnode] Missing header '${_include_dir}/node.h' in extracted SDK '${sdk_root}'.")
  endif()

  add_library(libnode::libnode SHARED IMPORTED GLOBAL)

  set_target_properties(libnode::libnode PROPERTIES
    INTERFACE_INCLUDE_DIRECTORIES "${_include_dir}"
    INTERFACE_SYSTEM_INCLUDE_DIRECTORIES "${_include_dir}"
  )

  target_compile_features(libnode::libnode INTERFACE cxx_std_20)

  target_compile_definitions(libnode::libnode INTERFACE
    NODE_SHARED_MODE
    BUILDING_NODE_EXTENSION
    USING_UV_SHARED=1
    USING_V8_SHARED=1
    USING_V8_PLATFORM_SHARED=1
    ${LIBNODE_FEATURE_DEFINES}
  )

  if("${LIBNODE_PACKAGE_STDLIB}" STREQUAL "libcxx")
    target_compile_definitions(libnode::libnode INTERFACE
      _LIBNODE_EXPECTED_LIBCXX=1
      _LIBNODE_EXPECTED_ABI_NS=${LIBNODE_PACKAGE_ABI_NAMESPACE}
    )
  else()
    target_compile_definitions(libnode::libnode INTERFACE
      _LIBNODE_EXPECTED_SYSTEM_STL=1
    )
  endif()

  if(LIBNODE_SKIP_ABI_CHECK)
    target_compile_definitions(libnode::libnode INTERFACE LIBNODE_SKIP_ABI_CHECK)
  endif()

  set(_crt_header "${_LIBNODE_CMAKE_DIR}/libnode-crt-check.h")

  if(triplet MATCHES "^win-")
    set(_dll_path "${sdk_root}/bin/libnode.dll")
    set(_lib_path "${sdk_root}/lib/libnode.lib")
    set(_pdb_path "${sdk_root}/bin/libnode.pdb")

    if(NOT EXISTS "${_dll_path}" OR NOT EXISTS "${_lib_path}")
      message(FATAL_ERROR
        "[libnode] Missing Windows artifacts in '${sdk_root}': expected bin/libnode.dll and lib/libnode.lib")
    endif()

    set_target_properties(libnode::libnode PROPERTIES
      IMPORTED_LOCATION "${_dll_path}"
      IMPORTED_IMPLIB "${_lib_path}"
    )

    if(LIBNODE_DEFINE_NOMINMAX)
      target_compile_definitions(libnode::libnode INTERFACE NOMINMAX)
    endif()

    if(LIBNODE_ALLOW_CRT_MISMATCH)
      target_compile_definitions(libnode::libnode INTERFACE LIBNODE_ALLOW_CRT_MISMATCH)
    endif()

    if(MSVC)
      target_compile_options(libnode::libnode INTERFACE
        $<$<COMPILE_LANGUAGE:CXX>:/Zc:__cplusplus>
      )
      if(NOT LIBNODE_ALLOW_CRT_MISMATCH OR NOT LIBNODE_SKIP_ABI_CHECK)
        target_compile_options(libnode::libnode INTERFACE
          "$<$<COMPILE_LANGUAGE:CXX>:/FI${_crt_header}>"
        )
      endif()
    elseif(NOT LIBNODE_SKIP_ABI_CHECK)
      target_compile_options(libnode::libnode INTERFACE
        "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include \"${_crt_header}\">"
      )
    endif()

    set(LIBNODE_RUNTIME_LIBRARY "${_dll_path}" CACHE INTERNAL "Path to libnode runtime shared library")
    if(EXISTS "${_pdb_path}")
      set(LIBNODE_SYMBOL_FILE "${_pdb_path}" CACHE INTERNAL "Path to libnode debug symbol file")
    else()
      set(LIBNODE_SYMBOL_FILE "" CACHE INTERNAL "Path to libnode debug symbol file")
    endif()
  elseif(triplet MATCHES "^darwin-")
    # macOS: a single libnode dylib (install_name @rpath/libnode.dylib); the consumer gets an
    # @loader_path rpath via libnode_copy_runtime. System libc++ is the only ABI here.
    if(NOT "${LIBNODE_SONAME}" STREQUAL "" AND EXISTS "${sdk_root}/lib/${LIBNODE_SONAME}")
      set(_dylib_path "${sdk_root}/lib/${LIBNODE_SONAME}")
    else()
      file(GLOB _dylib_candidates "${sdk_root}/lib/libnode.*.dylib" "${sdk_root}/lib/libnode.dylib")
      if(_dylib_candidates)
        list(GET _dylib_candidates 0 _dylib_path)
      else()
        message(FATAL_ERROR "[libnode] Missing libnode dylib in '${sdk_root}/lib'")
      endif()
    endif()

    set_target_properties(libnode::libnode PROPERTIES IMPORTED_LOCATION "${_dylib_path}")

    find_package(Threads REQUIRED)
    target_link_libraries(libnode::libnode INTERFACE Threads::Threads ${CMAKE_DL_LIBS})
    target_compile_definitions(libnode::libnode INTERFACE _FILE_OFFSET_BITS=64)

    if(NOT LIBNODE_SKIP_ABI_CHECK)
      target_compile_options(libnode::libnode INTERFACE
        "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include \"${_crt_header}\">"
      )
    endif()

    set(LIBNODE_RUNTIME_LIBRARY "${_dylib_path}" CACHE INTERNAL "Path to libnode runtime shared library")
    set(LIBNODE_SYMBOL_FILE "" CACHE INTERNAL "Path to libnode debug symbol file")
  else()
    if(NOT "${LIBNODE_SONAME}" STREQUAL "" AND EXISTS "${sdk_root}/lib/${LIBNODE_SONAME}")
      set(_so_path "${sdk_root}/lib/${LIBNODE_SONAME}")
      set(_soname "${LIBNODE_SONAME}")
    else()
      file(GLOB _so_candidates "${sdk_root}/lib/libnode.so.*")
      list(FILTER _so_candidates EXCLUDE REGEX "\\.debug$")
      if(_so_candidates)
        list(GET _so_candidates 0 _so_path)
        get_filename_component(_soname "${_so_path}" NAME)
      elseif(EXISTS "${sdk_root}/lib/libnode.so")
        set(_so_path "${sdk_root}/lib/libnode.so")
        set(_soname "libnode.so")
      else()
        message(FATAL_ERROR "[libnode] Missing libnode.so in '${sdk_root}/lib'")
      endif()
    endif()

    set(_debug_path "${_so_path}.debug")

    set_target_properties(libnode::libnode PROPERTIES
      IMPORTED_LOCATION "${_so_path}"
      IMPORTED_SONAME "${_soname}"
    )

    find_package(Threads REQUIRED)
    target_link_libraries(libnode::libnode INTERFACE
      Threads::Threads
      ${CMAKE_DL_LIBS}
    )

    target_compile_definitions(libnode::libnode INTERFACE _FILE_OFFSET_BITS=64)
    if(NOT "${LIBNODE_PACKAGE_STDLIB}" STREQUAL "libcxx")
      target_compile_definitions(libnode::libnode INTERFACE _GLIBCXX_USE_CXX11_ABI=1)
    endif()

    if(NOT LIBNODE_SKIP_ABI_CHECK)
      target_compile_options(libnode::libnode INTERFACE
        "$<$<COMPILE_LANGUAGE:CXX>:SHELL:-include \"${_crt_header}\">"
      )
    endif()

    set(LIBNODE_RUNTIME_LIBRARY "${_so_path}" CACHE INTERNAL "Path to libnode runtime shared library")
    if(EXISTS "${_debug_path}")
      set(LIBNODE_SYMBOL_FILE "${_debug_path}" CACHE INTERNAL "Path to libnode debug symbol file")
    else()
      set(LIBNODE_SYMBOL_FILE "" CACHE INTERNAL "Path to libnode debug symbol file")
    endif()
  endif()

  set(LIBNODE_INCLUDE_DIR "${_include_dir}" CACHE INTERNAL "Path to libnode headers")
endfunction()

function(libnode_copy_runtime target_name)
  if(NOT TARGET "${target_name}")
    message(FATAL_ERROR "[libnode] libnode_copy_runtime: target '${target_name}' does not exist.")
  endif()

  get_target_property(_target_type "${target_name}" TYPE)
  if("${_target_type}" STREQUAL "INTERFACE_LIBRARY" OR "${_target_type}" STREQUAL "STATIC_LIBRARY")
    return()
  endif()

  if(CMAKE_SYSTEM_NAME STREQUAL "Windows")
    add_custom_command(TARGET "${target_name}" POST_BUILD
      COMMAND "${CMAKE_COMMAND}" -E copy_if_different
        "${LIBNODE_RUNTIME_LIBRARY}"
        "$<TARGET_FILE_DIR:${target_name}>"
      COMMENT "[libnode] Copying libnode.dll to output directory of ${target_name}"
      VERBATIM
    )
    if(NOT "${LIBNODE_SYMBOL_FILE}" STREQUAL "" AND EXISTS "${LIBNODE_SYMBOL_FILE}")
      add_custom_command(TARGET "${target_name}" POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different
          "${LIBNODE_SYMBOL_FILE}"
          "$<TARGET_FILE_DIR:${target_name}>"
        COMMENT "[libnode] Copying libnode.pdb to output directory of ${target_name}"
        VERBATIM
      )
    endif()
  elseif(CMAKE_SYSTEM_NAME STREQUAL "Darwin")
    set_property(TARGET "${target_name}" APPEND PROPERTY BUILD_RPATH "@loader_path")
    set_property(TARGET "${target_name}" APPEND PROPERTY INSTALL_RPATH "@loader_path")
    # libnode's install_name is @rpath/libnode.dylib, so it must sit next to the consumer.
    add_custom_command(TARGET "${target_name}" POST_BUILD
      COMMAND "${CMAKE_COMMAND}" -E copy_if_different
        "${LIBNODE_RUNTIME_LIBRARY}"
        "$<TARGET_FILE_DIR:${target_name}>"
      COMMENT "[libnode] Copying libnode.dylib to output directory of ${target_name}"
      VERBATIM
    )
  elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set_property(TARGET "${target_name}" APPEND PROPERTY BUILD_RPATH "$ORIGIN")
    set_property(TARGET "${target_name}" APPEND PROPERTY INSTALL_RPATH "$ORIGIN")

    if(LIBNODE_COPY_LINUX_RUNTIME)
      add_custom_command(TARGET "${target_name}" POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different
          "${LIBNODE_RUNTIME_LIBRARY}"
          "$<TARGET_FILE_DIR:${target_name}>"
        COMMENT "[libnode] Copying ${LIBNODE_RUNTIME_LIBRARY} to output directory of ${target_name}"
        VERBATIM
      )
      if(NOT "${LIBNODE_SYMBOL_FILE}" STREQUAL "" AND EXISTS "${LIBNODE_SYMBOL_FILE}")
        add_custom_command(TARGET "${target_name}" POST_BUILD
          COMMAND "${CMAKE_COMMAND}" -E copy_if_different
            "${LIBNODE_SYMBOL_FILE}"
            "$<TARGET_FILE_DIR:${target_name}>"
          COMMENT "[libnode] Copying debug symbols to output directory of ${target_name}"
          VERBATIM
        )
      endif()
    endif()
  endif()
endfunction()

function(libnode_configure_target target_name)
  set(_options NO_COPY_RUNTIME)
  set(_one_value_args "")
  set(_multi_value_args "")
  cmake_parse_arguments(_ARG "${_options}" "${_one_value_args}" "${_multi_value_args}" ${ARGN})

  set(_allowed_scopes "PRIVATE;PUBLIC;INTERFACE")
  set(_scope "PRIVATE")
  foreach(_unparsed IN LISTS _ARG_UNPARSED_ARGUMENTS)
    if("${_unparsed}" IN_LIST _allowed_scopes)
      set(_scope "${_unparsed}")
    else()
      message(FATAL_ERROR "[libnode] Unknown argument '${_unparsed}' passed to libnode_configure_target.")
    endif()
  endforeach()

  target_link_libraries("${target_name}" ${_scope} libnode::libnode)

  if(NOT _ARG_NO_COPY_RUNTIME AND NOT "${_scope}" STREQUAL "INTERFACE")
    libnode_copy_runtime("${target_name}")
  endif()
endfunction()
