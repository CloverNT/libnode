#!/usr/bin/env python3

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re
import sys


def patch_windows_mksnapshot_shared_mode(node_dir: Path, major: int) -> None:
    if major < 26:
        return

    mksnapshot_cc = node_dir / "tools" / "snapshot" / "node_mksnapshot.cc"
    if not mksnapshot_cc.is_file():
        return

    content = mksnapshot_cc.read_text(encoding="utf-8")
    if "#undef NODE_SHARED_MODE" in content:
        print("[patch_node] node_mksnapshot.cc already contains #undef NODE_SHARED_MODE; skipping.")
        return

    guard = (
        "#ifdef _WIN32\n"
        "#undef NODE_SHARED_MODE\n"
        "#endif\n\n"
    )
    mksnapshot_cc.write_text(guard + content, encoding="utf-8")
    print("[patch_node] Applied #undef NODE_SHARED_MODE fix to tools/snapshot/node_mksnapshot.cc")


def patch_windows_crates_synchronization_lib(node_dir: Path) -> None:
    crates_gyp = node_dir / "deps" / "crates" / "crates.gyp"
    if not crates_gyp.is_file():
        return

    content = crates_gyp.read_text(encoding="utf-8")
    if "-lsynchronization" in content.lower():
        print("[patch_node] deps/crates/crates.gyp already links synchronization; skipping.")
        return

    updated, count = re.subn(
        r"(['\"]-lntdll['\"]\s*,)",
        r"\1\n              '-lsynchronization',",
        content,
        count=1,
    )
    if count == 0:
        raise RuntimeError("[patch_node] Expected '-lntdll' entry not found in deps/crates/crates.gyp")

    crates_gyp.write_text(updated, encoding="utf-8")
    print("[patch_node] Added '-lsynchronization' to deps/crates/crates.gyp (nodejs/node#67590)")


def patch_windows_cargo_build_platform_case(node_dir: Path) -> None:
    cargo_build_py = node_dir / "deps" / "crates" / "cargo_build.py"
    if not cargo_build_py.is_file():
        return

    content = cargo_build_py.read_text(encoding="utf-8")
    target_expr = "rust_target = rust_target_map.get(platform)"
    replacement = "rust_target = rust_target_map.get(platform.lower())"
    if replacement in content or target_expr not in content:
        return

    cargo_build_py.write_text(content.replace(target_expr, replacement, 1), encoding="utf-8")
    print("[patch_node] Patched deps/crates/cargo_build.py to normalize $(Platform) case for ARM64")


def patch_lief_spdlog_cstdlib(node_dir: Path) -> None:
    spdlog_common = node_dir / "deps" / "LIEF" / "third-party" / "spdlog" / "include" / "spdlog" / "common.h"
    if spdlog_common.is_file():
        text = spdlog_common.read_text(encoding="utf-8")
        if "#include <cstdlib>" not in text:
            text = text.replace("#pragma once", "#pragma once\n#include <cstdlib>", 1)
            spdlog_common.write_text(text, encoding="utf-8")
            print("[patch_node] Added #include <cstdlib> to deps/LIEF/.../spdlog/common.h")

    intmem_h = node_dir / "deps" / "LIEF" / "src" / "intmem.h"
    if intmem_h.is_file():
        im_text = intmem_h.read_text(encoding="utf-8")
        bad_block = "namespace intmem {"
        if "#ifdef _MSC_VER\n  #include <stdlib.h>" in im_text and "#include <stdlib.h>\nnamespace intmem {" not in im_text:
            im_text = im_text.replace("  #include <stdlib.h>\n", "")
            im_text = im_text.replace(
                bad_block,
                "#ifdef _MSC_VER\n#include <stdlib.h>\n#endif\n\nnamespace intmem {",
                1,
            )
            intmem_h.write_text(im_text, encoding="utf-8")
            print("[patch_node] Fixed <stdlib.h> inside namespace intmem in deps/LIEF/src/intmem.h")

    lief_gyp = node_dir / "deps" / "LIEF" / "lief.gyp"
    if lief_gyp.is_file():
        lief_text = lief_gyp.read_text(encoding="utf-8")
        if "'_GLIBCXX_USE_CXX11_ABI=1'," in lief_text:
            lief_gyp.write_text(lief_text.replace("'_GLIBCXX_USE_CXX11_ABI=1',\n", ""), encoding="utf-8")


def inject_windows_libcxx(node_dir: Path, libcxx_root: Path) -> None:
    libcxx_posix = libcxx_root.resolve().as_posix()
    inc_dir = f"{libcxx_posix}/include/c++/v1"
    lib_dir = f"{libcxx_posix}/lib/Release"

    if not (libcxx_root / "include" / "c++" / "v1" / "__config_site").is_file():
        raise FileNotFoundError(f"Missing libc++ headers under {inc_dir}")
    if not (libcxx_root / "lib" / "Release" / "libc++_static.lib").is_file():
        raise FileNotFoundError(f"Missing libc++_static.lib under {lib_dir}")

    vswhere_cmd = node_dir / "tools" / "msvs" / "vswhere_usability_wrapper.cmd"
    clang_toolset_Fallback_props = ""
    if vswhere_cmd.is_file():
        import os as _os
        import subprocess as _sp
        pf86 = _os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        vswhere_exe = Path(pf86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if vswhere_exe.is_file():
            res = _sp.run(
                [str(vswhere_exe), "-latest", "-products", "*", "-property", "installationPath"],
                capture_output=True,
                text=True,
                check=False,
            )
            vs_path = Path(res.stdout.strip()) if res.stdout.strip() else None
            if vs_path and vs_path.is_dir():
                clang_toolset_dirs = list((vs_path / "MSBuild" / "Microsoft" / "VC").glob("v*/Platforms/*/PlatformToolsets/ClangCL"))
                llvm_bin = vs_path / "VC" / "Tools" / "Llvm" / "x64" / "bin"
                if not clang_toolset_dirs and (llvm_bin / "clang-cl.exe").is_file():
                    wrapper_txt = vswhere_cmd.read_text(encoding="utf-8")
                    wrapper_txt = wrapper_txt.replace(
                        "set VSWHERE_REQ=%VSWHERE_REQ% -requires Microsoft.VisualStudio.Component.VC.Llvm.ClangToolset",
                        "rem ClangToolset optional when clang-cl.exe is invoked directly",
                    )
                    vswhere_cmd.write_text(wrapper_txt, encoding="utf-8")
                    cg_path = node_dir / "common.gypi"
                    if cg_path.is_file():
                        cg_txt = cg_path.read_text(encoding="utf-8")
                        cg_path.write_text(cg_txt.replace("'msbuild_toolset': 'ClangCL'", "'msbuild_toolset_unused': 'ClangCL'"), encoding="utf-8")
                    clang_toolset_Fallback_props = f"""  <PropertyGroup>
    <CLToolPath>{llvm_bin}</CLToolPath>
    <CLToolExe>clang-cl.exe</CLToolExe>
    <LinkToolPath>{llvm_bin}</LinkToolPath>
    <LinkToolExe>lld-link.exe</LinkToolExe>
    <LibToolPath>{llvm_bin}</LibToolPath>
    <LibToolExe>llvm-lib.exe</LibToolExe>
    <TrackFileAccess>false</TrackFileAccess>
  </PropertyGroup>
  <Target Name="DisableGypPchForDirectClangCl" BeforeTargets="ClCompile">
    <ItemGroup>
      <ClCompile>
        <PrecompiledHeader>NotUsing</PrecompiledHeader>
        <PrecompiledHeaderFile></PrecompiledHeaderFile>
        <ForcedIncludeFiles></ForcedIncludeFiles>
      </ClCompile>
    </ItemGroup>
  </Target>
"""
                    print(f"[patch_node] Enabled direct clang-cl/lld-link fallback via {llvm_bin}")

    targets_xml = f"""<Project>
{clang_toolset_Fallback_props}  <ItemDefinitionGroup>
    <ClCompile>
      <PrecompiledHeader>NotUsing</PrecompiledHeader>
      <AdditionalOptions>/clang:-nostdinc++ /clang:-cxx-isystem"{inc_dir}" /clang:-Wno-macro-redefined %(AdditionalOptions)</AdditionalOptions>
      <PreprocessorDefinitions>_LIBCPP_NO_AUTO_LINK;_CRT_STDIO_ISO_WIDE_SPECIFIERS;_LIBCPP_DISABLE_VISIBILITY_ANNOTATIONS;%(PreprocessorDefinitions)</PreprocessorDefinitions>
    </ClCompile>
    <Link>
      <AdditionalLibraryDirectories>{lib_dir};%(AdditionalLibraryDirectories)</AdditionalLibraryDirectories>
      <AdditionalDependencies>libc++_static.lib;msvcprt.lib;%(AdditionalDependencies)</AdditionalDependencies>
    </Link>
  </ItemDefinitionGroup>
</Project>
"""
    targets_path = node_dir / "Directory.Build.targets"
    targets_path.write_text(targets_xml, encoding="utf-8")
    print(f"[patch_node] Generated {targets_path} for Windows clang-cl static libc++ ({libcxx_posix})")


def inject_linux_libcxx(node_dir: Path, libcxx_root: Path, lld_name: str) -> None:
    libcxx_posix = libcxx_root.resolve().as_posix()
    inc_dir = f"{libcxx_posix}/include/c++/v1"
    lib_dir = f"{libcxx_posix}/lib/Release"

    for req in (
        libcxx_root / "include" / "c++" / "v1" / "__config_site",
        libcxx_root / "lib" / "Release" / "libc++.a",
        libcxx_root / "lib" / "Release" / "libc++abi.a",
        libcxx_root / "lib" / "Release" / "libunwind.a",
    ):
        if not req.is_file():
            raise FileNotFoundError(f"Missing required Linux libc++ artifact: {req}")

    common_gypi = node_dir / "common.gypi"
    content = common_gypi.read_text(encoding="utf-8")
    if "_LIBCPP_DISABLE_VISIBILITY_ANNOTATIONS" in content:
        print("[patch_node] common.gypi already patched for Linux libc++; skipping.")
        return

    content, n_def = re.subn(
        r"['\"]_GLIBCXX_USE_CXX11_ABI=1['\"]\s*,",
        "'_LIBCPP_NO_AUTO_LINK',\n      '_LIBCPP_DISABLE_VISIBILITY_ANNOTATIONS',",
        content,
        count=1,
    )
    if n_def == 0:
        raise RuntimeError("[patch_node] Could not locate '_GLIBCXX_USE_CXX11_ABI=1' in common.gypi")

    posix_cflags_pattern = re.compile(
        r"(\[\s*'OS in \"linux freebsd[^']*\"'\s*,\s*\{[\s\S]*?'cflags_cc'\s*:\s*\[)",
        re.MULTILINE,
    )
    cflags_injection = (
        r"\1\n"
        f"            '-nostdinc++',\n"
        f"            '-isystem{inc_dir}',\n"
        f"            '-include',\n"
        f"            'cstdlib',\n"
        f"            '-Wno-macro-redefined',"
    )
    content, n_cc = posix_cflags_pattern.subn(cflags_injection, content, count=1)
    if n_cc == 0:
        raise RuntimeError("[patch_node] Could not locate POSIX 'cflags_cc' block in common.gypi")

    target_cond_pattern = re.compile(
        r"(\[\s*'OS in \"linux freebsd[^']*\"'\s*,\s*\{[\s\S]*?'target_conditions'\s*:\s*\[)",
        re.MULTILINE,
    )
    fuse_ld_flag = f"-fuse-ld={lld_name}" if lld_name else "-fuse-ld=lld"
    link_injection = (
        r"\1\n"
        "            ['_type==\"executable\" or _type==\"shared_library\"', {\n"
        "              'ldflags': [\n"
        f"                '{fuse_ld_flag}',\n"
        "                '-nostdlib++',\n"
        "                '-Wl,--exclude-libs,libc++.a:libc++abi.a:libunwind.a',\n"
        "              ],\n"
        "              'libraries': [\n"
        f"                '{lib_dir}/libc++.a',\n"
        f"                '{lib_dir}/libc++abi.a',\n"
        f"                '{lib_dir}/libunwind.a',\n"
        "                '-lpthread',\n"
        "                '-ldl',\n"
        "              ],\n"
        "            }],\n"
    )
    content, n_ld = target_cond_pattern.subn(link_injection, content, count=1)
    if n_ld == 0:
        raise RuntimeError("[patch_node] Could not locate POSIX 'target_conditions' block in common.gypi")

    ast.literal_eval(content)
    common_gypi.write_text(content, encoding="utf-8")
    print(f"[patch_node] Patched common.gypi for Linux Clang + static libc++ ({libcxx_posix})")


def parse_major(version_str: str) -> int:
    m = re.match(r"^v?(\d+)", version_str.strip())
    if not m:
        raise ValueError(f"Cannot parse major version from '{version_str}'")
    return int(m.group(1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-dir", required=True, type=Path, help="Path to Node.js source checkout")
    parser.add_argument("--version", required=True, help="Normalized Node.js version tag (e.g. v26.13.1)")
    parser.add_argument("--os", required=True, choices=("win", "linux", "macos"), help="Target OS")
    parser.add_argument("--libcxx-root", type=Path, default=None, help="Extracted CloverNT/libcxx-build directory")
    parser.add_argument("--lld-name", default="lld-22", help="lld binary name for -fuse-ld on Linux")
    args = parser.parse_args()

    node_dir = args.node_dir.resolve()
    if not node_dir.is_dir():
        raise FileNotFoundError(f"Node source directory not found: {node_dir}")

    major = parse_major(args.version)
    if args.os == "win":
        patch_windows_mksnapshot_shared_mode(node_dir, major)
        patch_windows_crates_synchronization_lib(node_dir)
        patch_windows_cargo_build_platform_case(node_dir)

    if args.libcxx_root:
        patch_lief_spdlog_cstdlib(node_dir)
        if args.os == "win":
            inject_windows_libcxx(node_dir, args.libcxx_root)
        else:
            inject_linux_libcxx(node_dir, args.libcxx_root, args.lld_name)

    print(
        f"[patch_node] Completed patch check for Node {args.version} "
        f"(os={args.os}, libcxx={bool(args.libcxx_root)})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
