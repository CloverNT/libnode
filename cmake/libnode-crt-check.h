#ifndef LIBNODE_CRT_CHECK_H_
#define LIBNODE_CRT_CHECK_H_

#if defined(_MSC_VER) && defined(__cplusplus) && !defined(LIBNODE_ALLOW_CRT_MISMATCH)
#  if defined(_DEBUG) || (defined(_ITERATOR_DEBUG_LEVEL) && (_ITERATOR_DEBUG_LEVEL != 0))
#    error "[libnode] MSVC CRT ABI mismatch: Prebuilt libnode.dll uses the Release CRT (/MD), which cannot safely link with Debug CRT (/MDd) C++ targets due to std::string/std::vector ABI differences. To debug with symbols, build with Configuration 'RelWithDebInfo' (and -DLIBNODE_DOWNLOAD_SYMBOLS=ON), or set CMAKE_MSVC_RUNTIME_LIBRARY to 'MultiThreadedDLL'. Define LIBNODE_ALLOW_CRT_MISMATCH (or -DLIBNODE_ALLOW_CRT_MISMATCH=ON) to override this check."
#  endif
#endif

#endif /* LIBNODE_CRT_CHECK_H_ */
