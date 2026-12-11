# Resolve libnode version & ABI variant, download prebuilt SDK (and optional symbols), verify SHA-256, and extract.

include_guard(GLOBAL)

function(_libnode_detect_fetchcontent_git_tag out_tag)
  set(_detected "")

  get_property(_saved_details GLOBAL PROPERTY _FetchContent_libnode_savedDetails)
  if(_saved_details)
    list(FIND _saved_details "GIT_TAG" _tag_idx)
    if(_tag_idx GREATER -1)
      math(EXPR _val_idx "${_tag_idx} + 1")
      list(LENGTH _saved_details _len)
      if(_val_idx LESS _len)
        list(GET _saved_details ${_val_idx} _candidate)
        if(_candidate MATCHES "^v?[0-9]+\\.[0-9]+\\.[0-9]+(-[0-9A-Za-z.-]+)?$")
          set(_detected "${_candidate}")
        endif()
      endif()
    endif()
  endif()

  if("${_detected}" STREQUAL "" AND DEFINED FETCHCONTENT_BASE_DIR)
    set(_gitinfo "${FETCHCONTENT_BASE_DIR}/libnode-subbuild/libnode-populate-prefix/src/libnode-populate-stamp/libnode-populate-gitinfo.txt")
    if(EXISTS "${_gitinfo}")
      file(STRINGS "${_gitinfo}" _tag_lines REGEX "^tag=")
      foreach(_line IN LISTS _tag_lines)
        string(REGEX REPLACE "^tag=" "" _candidate "${_line}")
        if(_candidate MATCHES "^v?[0-9]+\\.[0-9]+\\.[0-9]+(-[0-9A-Za-z.-]+)?$")
          set(_detected "${_candidate}")
          break()
        endif()
      endforeach()
    endif()
  endif()

  set(${out_tag} "${_detected}" PARENT_SCOPE)
endfunction()

function(libnode_resolve_version out_version)
  if(DEFINED LIBNODE_VERSION AND NOT "${LIBNODE_VERSION}" STREQUAL "")
    set(_ver "${LIBNODE_VERSION}")
  else()
    _libnode_detect_fetchcontent_git_tag(_fc_tag)
    if(NOT "${_fc_tag}" STREQUAL "")
      set(_ver "${_fc_tag}")
    else()
      set(_ver "${LIBNODE_DEFAULT_VERSION}")
    endif()
  endif()

  string(STRIP "${_ver}" _ver)
  string(TOLOWER "${_ver}" _ver_lower)
  if("${_ver_lower}" STREQUAL "latest")
    set(_latest_json "${CMAKE_BINARY_DIR}/_deps/libnode-latest-release.json")
    file(DOWNLOAD
      "https://api.github.com/repos/${LIBNODE_REPOSITORY}/releases/latest"
      "${_latest_json}"
      TLS_VERIFY ON
      STATUS _latest_status
    )
    list(GET _latest_status 0 _latest_code)
    if(NOT _latest_code EQUAL 0)
      file(REMOVE "${_latest_json}")
      message(FATAL_ERROR "[libnode] Failed to query latest release from GitHub API for ${LIBNODE_REPOSITORY}.")
    endif()
    file(READ "${_latest_json}" _json_content)
    file(REMOVE "${_latest_json}")
    string(JSON _ver GET "${_json_content}" "tag_name")
  endif()

  if(NOT _ver MATCHES "^v")
    set(_ver "v${_ver}")
  endif()

  set(${out_version} "${_ver}" PARENT_SCOPE)
endfunction()

function(_libnode_detect_project_libcxx_namespace out_ns)
  set(_ns "")

  if(DEFINED LIBNODE_ABI_NAMESPACE AND NOT "${LIBNODE_ABI_NAMESPACE}" STREQUAL "")
    set(_ns "${LIBNODE_ABI_NAMESPACE}")
  elseif(DEFINED LIBCXX_ABI_NAMESPACE AND NOT "${LIBCXX_ABI_NAMESPACE}" STREQUAL "")
    set(_ns "${LIBCXX_ABI_NAMESPACE}")
  elseif(DEFINED LIBCXX_ROOT AND EXISTS "${LIBCXX_ROOT}/include/c++/v1/__config_site")
    file(STRINGS "${LIBCXX_ROOT}/include/c++/v1/__config_site" _cfg_lines
      REGEX "^[ \t]*#[ \t]*define[ \t]+_LIBCPP_ABI_NAMESPACE[ \t]+")
    foreach(_line IN LISTS _cfg_lines)
      if(_line MATCHES "#[ \t]*define[ \t]+_LIBCPP_ABI_NAMESPACE[ \t]+(__[A-Za-z0-9_]+)")
        set(_ns "${CMAKE_MATCH_1}")
        break()
      endif()
    endforeach()
  endif()

  string(STRIP "${_ns}" _ns)
  set(${out_ns} "${_ns}" PARENT_SCOPE)
endfunction()

function(libnode_resolve_variant out_stdlib out_abi_ns out_suffix)
  set(_mode "${LIBNODE_STDLIB}")
  string(STRIP "${_mode}" _mode)
  string(TOLOWER "${_mode}" _mode)
  if("${_mode}" STREQUAL "")
    set(_mode "auto")
  endif()

  set(_allowed_modes "auto;libcxx;system")
  if(NOT "${_mode}" IN_LIST _allowed_modes)
    message(FATAL_ERROR
      "[libnode] Unsupported LIBNODE_STDLIB='${LIBNODE_STDLIB}'. Allowed values: auto, libcxx, system.")
  endif()

  # macOS publishes only the system-libc++ variant: the system C++ runtime there already IS
  # libc++, so there is no separately-namespaced (__Cr/__qq) darwin prebuild. Force system even
  # when the project set LIBCXX_ABI_NAMESPACE for its own (non-Apple) builds.
  if(APPLE)
    if("${_mode}" STREQUAL "libcxx")
      message(WARNING "[libnode] macOS has only the system-libc++ variant; ignoring LIBNODE_STDLIB=libcxx.")
    endif()
    set(${out_stdlib} "system" PARENT_SCOPE)
    set(${out_abi_ns} "" PARENT_SCOPE)
    set(${out_suffix} "" PARENT_SCOPE)
    return()
  endif()

  _libnode_detect_project_libcxx_namespace(_detected_ns)

  if("${_mode}" STREQUAL "system")
    set(_resolved_stdlib "system")
    set(_resolved_ns "")
    set(_suffix "")
  elseif("${_mode}" STREQUAL "libcxx")
    if("${_detected_ns}" STREQUAL "")
      message(FATAL_ERROR
        "[libnode] LIBNODE_STDLIB='libcxx' requires an inline ABI namespace (e.g. '__qq' or '__Cr').\n"
        "Set -DLIBNODE_ABI_NAMESPACE=__qq (or configure LIBCXX_ABI_NAMESPACE / LIBCXX_ROOT via use-libcxx.cmake before FetchContent_MakeAvailable(libnode)).")
    endif()
    set(_resolved_stdlib "libcxx")
    set(_resolved_ns "${_detected_ns}")
    set(_suffix "-libcxx-${_detected_ns}")
  else()
    if(NOT "${_detected_ns}" STREQUAL "")
      set(_resolved_stdlib "libcxx")
      set(_resolved_ns "${_detected_ns}")
      set(_suffix "-libcxx-${_detected_ns}")
    else()
      set(_resolved_stdlib "system")
      set(_resolved_ns "")
      set(_suffix "")
    endif()
  endif()

  set(${out_stdlib} "${_resolved_stdlib}" PARENT_SCOPE)
  set(${out_abi_ns} "${_resolved_ns}" PARENT_SCOPE)
  set(${out_suffix} "${_suffix}" PARENT_SCOPE)
endfunction()

function(_libnode_lookup_sha256 sums_file target_filename out_hash)
  set(_found_hash "")
  if(EXISTS "${sums_file}")
    file(STRINGS "${sums_file}" _lines)
    foreach(_line IN LISTS _lines)
      string(STRIP "${_line}" _line)
      if(_line MATCHES "^([0-9a-fA-F]+)[ \t]+\\*?(.+)$")
        set(_hash "${CMAKE_MATCH_1}")
        set(_name "${CMAKE_MATCH_2}")
        get_filename_component(_basename "${_name}" NAME)
        if("${_basename}" STREQUAL "${target_filename}")
          string(TOLOWER "${_hash}" _found_hash)
          break()
        endif()
      endif()
    endforeach()
  endif()
  set(${out_hash} "${_found_hash}" PARENT_SCOPE)
endfunction()

function(_libnode_download_file url dest_file expected_sha256 description)
  get_filename_component(_dest_dir "${dest_file}" DIRECTORY)
  file(MAKE_DIRECTORY "${_dest_dir}")

  if(EXISTS "${dest_file}" AND NOT "${expected_sha256}" STREQUAL "")
    file(SHA256 "${dest_file}" _existing_hash)
    if("${_existing_hash}" STREQUAL "${expected_sha256}")
      return()
    endif()
    file(REMOVE "${dest_file}")
  endif()

  message(STATUS "[libnode] Downloading ${description} from ${url}")
  set(_tmp_file "${dest_file}.part")
  file(REMOVE "${_tmp_file}")

  file(DOWNLOAD
    "${url}"
    "${_tmp_file}"
    SHOW_PROGRESS
    TLS_VERIFY ON
    STATUS _dl_status
  )
  list(GET _dl_status 0 _status_code)
  list(GET _dl_status 1 _status_msg)
  if(NOT _status_code EQUAL 0)
    file(REMOVE "${_tmp_file}")
    message(FATAL_ERROR
      "[libnode] Failed to download ${description} from '${url}': "
      "[${_status_code}] ${_status_msg}")
  endif()

  if(NOT "${expected_sha256}" STREQUAL "")
    file(SHA256 "${_tmp_file}" _actual_hash)
    string(TOLOWER "${expected_sha256}" _expected_lower)
    if(NOT "${_actual_hash}" STREQUAL "${_expected_lower}")
      file(REMOVE "${_tmp_file}")
      message(FATAL_ERROR
        "[libnode] SHA-256 mismatch for ${description}:\n"
        "  Expected: ${_expected_lower}\n"
        "  Actual:   ${_actual_hash}")
    endif()
  endif()

  file(RENAME "${_tmp_file}" "${dest_file}")
endfunction()

function(_libnode_extract_with_stamp archive_file dest_dir stamp_file)
  file(SHA256 "${archive_file}" _archive_hash)
  if(EXISTS "${stamp_file}")
    file(READ "${stamp_file}" _recorded_hash)
    string(STRIP "${_recorded_hash}" _recorded_hash)
    if("${_recorded_hash}" STREQUAL "${_archive_hash}")
      return()
    endif()
  endif()

  file(MAKE_DIRECTORY "${dest_dir}")
  message(STATUS "[libnode] Extracting ${archive_file} -> ${dest_dir}")
  file(ARCHIVE_EXTRACT INPUT "${archive_file}" DESTINATION "${dest_dir}")
  file(WRITE "${stamp_file}" "${_archive_hash}\n")
endfunction()

function(libnode_fetch_artifacts version triplet stdlib_mode abi_ns variant_suffix out_extracted_dir)
  if(triplet MATCHES "^win-")
    set(_ext "zip")
  else()
    set(_ext "tar.gz")
  endif()

  set(_sdk_filename "libnode-${version}-${triplet}${variant_suffix}.${_ext}")
  set(_sym_filename "libnode-${version}-${triplet}${variant_suffix}-symbols.${_ext}")

  if(DEFINED LIBNODE_CACHE_DIR AND NOT "${LIBNODE_CACHE_DIR}" STREQUAL "")
    set(_cache_base "${LIBNODE_CACHE_DIR}")
  elseif(DEFINED ENV{LIBNODE_CACHE_DIR} AND NOT "$ENV{LIBNODE_CACHE_DIR}" STREQUAL "")
    file(TO_CMAKE_PATH "$ENV{LIBNODE_CACHE_DIR}" _cache_base)
  elseif(DEFINED FETCHCONTENT_BASE_DIR AND NOT "${FETCHCONTENT_BASE_DIR}" STREQUAL "")
    set(_cache_base "${FETCHCONTENT_BASE_DIR}/libnode-prebuilt")
  else()
    set(_cache_base "${CMAKE_BINARY_DIR}/_deps/libnode-prebuilt")
  endif()

  set(_pkg_root "${_cache_base}/${version}/${triplet}${variant_suffix}")
  set(_dl_dir "${_cache_base}/downloads/${version}")
  set(_extract_dir "${_pkg_root}/root")
  file(MAKE_DIRECTORY "${_dl_dir}")

  string(REGEX REPLACE "/+$" "" _base_url "${LIBNODE_RELEASE_BASE_URL}")
  set(_release_url "${_base_url}/${version}")

  set(_sums_file "${_dl_dir}/SHA256SUMS.txt")
  set(_sdk_sha256 "${LIBNODE_EXPECTED_SHA256}")
  set(_sym_sha256 "${LIBNODE_EXPECTED_SYMBOLS_SHA256}")

  set(_need_remote_sums FALSE)
  if(LIBNODE_VERIFY_SHA256)
    if(("${LIBNODE_LOCAL_ARCHIVE}" STREQUAL "" AND "${_sdk_sha256}" STREQUAL "") OR
       (LIBNODE_DOWNLOAD_SYMBOLS AND "${LIBNODE_LOCAL_SYMBOLS_ARCHIVE}" STREQUAL "" AND "${_sym_sha256}" STREQUAL ""))
      set(_need_remote_sums TRUE)
    endif()
  endif()

  if(_need_remote_sums AND NOT EXISTS "${_sums_file}")
    file(DOWNLOAD
      "${_release_url}/SHA256SUMS.txt"
      "${_sums_file}.part"
      TLS_VERIFY ON
      STATUS _sums_status
    )
    list(GET _sums_status 0 _sums_code)
    if(_sums_code EQUAL 0)
      file(RENAME "${_sums_file}.part" "${_sums_file}")
    else()
      file(REMOVE "${_sums_file}.part")
      message(WARNING
        "[libnode] Could not download ${_release_url}/SHA256SUMS.txt (status ${_sums_code}); "
        "proceeding without remote checksum lookup.")
    endif()
  endif()

  if(LIBNODE_VERIFY_SHA256 AND EXISTS "${_sums_file}")
    if("${_sdk_sha256}" STREQUAL "")
      _libnode_lookup_sha256("${_sums_file}" "${_sdk_filename}" _sdk_sha256)
    endif()
    if("${_sym_sha256}" STREQUAL "")
      _libnode_lookup_sha256("${_sums_file}" "${_sym_filename}" _sym_sha256)
    endif()
  endif()

  # 1. SDK Archive
  if(DEFINED LIBNODE_LOCAL_ARCHIVE AND NOT "${LIBNODE_LOCAL_ARCHIVE}" STREQUAL "")
    if(NOT EXISTS "${LIBNODE_LOCAL_ARCHIVE}")
      message(FATAL_ERROR "[libnode] LIBNODE_LOCAL_ARCHIVE does not exist: ${LIBNODE_LOCAL_ARCHIVE}")
    endif()
    set(_sdk_archive "${LIBNODE_LOCAL_ARCHIVE}")
  else()
    set(_sdk_archive "${_dl_dir}/${_sdk_filename}")
    if(NOT EXISTS "${_extract_dir}/.sdk.stamp")
      _libnode_download_file(
        "${_release_url}/${_sdk_filename}"
        "${_sdk_archive}"
        "${_sdk_sha256}"
        "${_sdk_filename}"
      )
    endif()
  endif()

  if(EXISTS "${_sdk_archive}")
    _libnode_extract_with_stamp("${_sdk_archive}" "${_extract_dir}" "${_extract_dir}/.sdk.stamp")
  endif()

  # 2. Optional Symbols Archive
  if(LIBNODE_DOWNLOAD_SYMBOLS)
    if(DEFINED LIBNODE_LOCAL_SYMBOLS_ARCHIVE AND NOT "${LIBNODE_LOCAL_SYMBOLS_ARCHIVE}" STREQUAL "")
      if(NOT EXISTS "${LIBNODE_LOCAL_SYMBOLS_ARCHIVE}")
        message(FATAL_ERROR "[libnode] LIBNODE_LOCAL_SYMBOLS_ARCHIVE does not exist: ${LIBNODE_LOCAL_SYMBOLS_ARCHIVE}")
      endif()
      set(_sym_archive "${LIBNODE_LOCAL_SYMBOLS_ARCHIVE}")
    else()
      set(_sym_archive "${_dl_dir}/${_sym_filename}")
      if(NOT EXISTS "${_extract_dir}/.symbols.stamp")
        _libnode_download_file(
          "${_release_url}/${_sym_filename}"
          "${_sym_archive}"
          "${_sym_sha256}"
          "${_sym_filename}"
        )
      endif()
    endif()

    if(EXISTS "${_sym_archive}")
      _libnode_extract_with_stamp("${_sym_archive}" "${_extract_dir}" "${_extract_dir}/.symbols.stamp")
    endif()
  endif()

  set(${out_extracted_dir} "${_extract_dir}" PARENT_SCOPE)
endfunction()
