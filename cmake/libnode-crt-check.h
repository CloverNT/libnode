#ifndef LIBNODE_CRT_CHECK_H_
#define LIBNODE_CRT_CHECK_H_

#if defined(__cplusplus)

#if defined(_MSC_VER) && !defined(LIBNODE_ALLOW_CRT_MISMATCH)
#if defined(_DEBUG) ||                                                         \
    (defined(_ITERATOR_DEBUG_LEVEL) && (_ITERATOR_DEBUG_LEVEL != 0))
#error                                                                         \
    "[libnode] MSVC CRT ABI mismatch: Prebuilt libnode.dll is linked against the Release UCRT (/MD), which cannot safely share std::string/std::vector allocations with Debug CRT (/MDd). Build with Configuration 'RelWithDebInfo' (and -DLIBNODE_DOWNLOAD_SYMBOLS=ON), or set CMAKE_MSVC_RUNTIME_LIBRARY to 'MultiThreadedDLL'. Define LIBNODE_ALLOW_CRT_MISMATCH (or -DLIBNODE_ALLOW_CRT_MISMATCH=ON) to override."
#endif
#endif

#if !defined(LIBNODE_SKIP_ABI_CHECK)
#include <version>
#define _LIBNODE_STRINGIFY_IMPL(x) #x
#define _LIBNODE_STRINGIFY(x) _LIBNODE_STRINGIFY_IMPL(x)

namespace _libnode_abi_check {
constexpr bool streq(const char *a, const char *b) {
  while (*a && *b) {
    if (*a++ != *b++) {
      return false;
    }
  }
  return *a == *b;
}
} // namespace _libnode_abi_check

#if defined(_LIBNODE_EXPECTED_LIBCXX)
#if !defined(_LIBCPP_VERSION)
#error                                                                         \
    "[libnode] C++ stdlib ABI mismatch: The downloaded libnode binary was built with LLVM libc++, but this target is compiling with MSVC STL / libstdc++. Configure your target with CloverNT/libcxx-build (use-libcxx.cmake), or set -DLIBNODE_STDLIB=system."
#endif
#if defined(_LIBNODE_EXPECTED_ABI_NS) && defined(_LIBCPP_ABI_NAMESPACE)
static_assert(
    _libnode_abi_check::streq(_LIBNODE_STRINGIFY(_LIBCPP_ABI_NAMESPACE),
                              _LIBNODE_STRINGIFY(_LIBNODE_EXPECTED_ABI_NS)),
    "[libnode] libc++ inline ABI namespace mismatch: consumer "
    "_LIBCPP_ABI_NAMESPACE does not match the downloaded libnode package!");
#endif
#elif defined(_LIBNODE_EXPECTED_SYSTEM_STL)
// On Apple platforms the system C++ runtime IS LLVM libc++ (libc++.1.dylib), so a defined
// _LIBCPP_VERSION is expected for a "system" package and must not be treated as a mismatch.
#if defined(_LIBCPP_VERSION) && !defined(__APPLE__)
#error                                                                         \
    "[libnode] C++ stdlib ABI mismatch: This target is compiling with LLVM libc++, but the system-STL (MSVC / libstdc++) libnode package was selected. Set LIBNODE_ABI_NAMESPACE (or include use-libcxx.cmake before FetchContent_MakeAvailable(libnode))."
#endif
#endif

#undef _LIBNODE_STRINGIFY
#undef _LIBNODE_STRINGIFY_IMPL
#endif /* !LIBNODE_SKIP_ABI_CHECK */

#endif /* __cplusplus */

#endif /* LIBNODE_CRT_CHECK_H_ */
