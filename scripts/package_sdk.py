#!/usr/bin/env python3

from __future__ import annotations

import argparse
import ast
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from typing import Any


def find_windows_artifacts(node_dir: Path) -> tuple[Path, Path, Path]:
    candidate_dirs = [
        node_dir / "out" / "Release",
        node_dir / "Release",
    ]
    for d in candidate_dirs:
        dll = d / "libnode.dll"
        lib = d / "libnode.lib"
        pdb = d / "libnode.pdb"
        if dll.is_file() and lib.is_file():
            if not pdb.is_file():
                raise FileNotFoundError(f"Found {dll} and {lib}, but missing debug symbol file {pdb}")
            return dll, lib, pdb
    raise FileNotFoundError(
        f"Could not find libnode.dll / libnode.lib under {[str(p) for p in candidate_dirs]}"
    )


def find_linux_shared_object(node_dir: Path) -> Path:
    search_dirs = [
        node_dir / "out" / "Release",
        node_dir / "out" / "Release" / "lib",
        node_dir / "out" / "Release" / "lib.target",
    ]
    so_pattern = re.compile(r"^libnode\.so\.\d+$")
    for d in search_dirs:
        if not d.is_dir():
            continue
        for entry in sorted(d.iterdir()):
            if so_pattern.match(entry.name) and entry.is_file() and not entry.is_symlink():
                return entry
    for d in search_dirs:
        candidate = d / "libnode.so"
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    raise FileNotFoundError(
        f"Could not locate built libnode.so.<ABI> in {[str(p) for p in search_dirs]}"
    )


def find_macos_dylib(node_dir: Path) -> Path:
    search_dirs = [
        node_dir / "out" / "Release",
        node_dir / "out" / "Release" / "lib",
        node_dir / "out" / "Release" / "lib.target",
    ]
    # Prefer a versioned libnode.<abi>.dylib, else plain libnode.dylib.
    ver_pattern = re.compile(r"^libnode\.\d+\.dylib$")
    for d in search_dirs:
        if not d.is_dir():
            continue
        for entry in sorted(d.iterdir()):
            if ver_pattern.match(entry.name) and entry.is_file() and not entry.is_symlink():
                return entry
    for d in search_dirs:
        candidate = d / "libnode.dylib"
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    raise FileNotFoundError(
        f"Could not locate built libnode*.dylib in {[str(p) for p in search_dirs]}"
    )


def stage_macos_dylib(src_dylib: Path, sdk_lib_dir: Path) -> str:
    """Copy the dylib into the SDK and normalize its install_name to @rpath so the package is
    relocatable (the CMake consumer adds an @loader_path rpath). Returns the dylib file name."""
    sdk_lib_dir.mkdir(parents=True, exist_ok=True)
    dylib_name = src_dylib.name
    staged = sdk_lib_dir / dylib_name
    shutil.copy2(src_dylib, staged)
    os.chmod(staged, 0o755)
    install_name_tool = shutil.which("install_name_tool")
    if install_name_tool:
        subprocess.run([install_name_tool, "-id", f"@rpath/{dylib_name}", str(staged)], check=True)
    # Provide a stable libnode.dylib alias alongside the versioned name.
    if dylib_name != "libnode.dylib":
        alias = sdk_lib_dir / "libnode.dylib"
        if alias.exists() or alias.is_symlink():
            alias.unlink()
        os.symlink(dylib_name, alias)
    return dylib_name


def split_linux_debug_symbols(src_so: Path, sdk_lib_dir: Path, sym_lib_dir: Path) -> str:
    sdk_lib_dir.mkdir(parents=True, exist_ok=True)
    sym_lib_dir.mkdir(parents=True, exist_ok=True)

    so_name = src_so.name
    staged_so = sdk_lib_dir / so_name
    debug_file = sym_lib_dir / f"{so_name}.debug"

    shutil.copy2(src_so, staged_so)

    objcopy = shutil.which("objcopy")
    if not objcopy:
        raise RuntimeError("'objcopy' is required on Linux to split debug symbols from libnode.so")

    subprocess.run([objcopy, "--only-keep-debug", str(staged_so), str(debug_file)], check=True)
    os.chmod(debug_file, 0o644)

    subprocess.run([objcopy, "--strip-debug", "--strip-unneeded", str(staged_so)], check=True)

    subprocess.run(
        [objcopy, f"--add-gnu-debuglink={debug_file}", str(staged_so)],
        cwd=str(sym_lib_dir),
        check=True,
    )
    os.chmod(staged_so, 0o755)

    if so_name != "libnode.so":
        symlink_path = sdk_lib_dir / "libnode.so"
        if symlink_path.exists() or symlink_path.is_symlink():
            symlink_path.unlink()
        os.symlink(so_name, symlink_path)

    return so_name


def copy_header_tree(src_root: Path, dst_root: Path) -> None:
    if not src_root.is_dir():
        return
    for root, _, files in os.walk(src_root):
        rel = Path(root).relative_to(src_root)
        target_dir = dst_root / rel
        for fname in files:
            if fname.endswith(".h"):
                target_dir.mkdir(parents=True, exist_ok=True)
                dst_file = target_dir / fname
                if not dst_file.exists():
                    shutil.copy2(Path(root) / fname, dst_file)


def install_headers(node_dir: Path, stage_sdk: Path) -> None:
    install_py = node_dir / "tools" / "install.py"
    if install_py.is_file():
        subprocess.run(
            [
                sys.executable,
                str(install_py),
                "install",
                "--headers-only",
                "--root-dir",
                str(node_dir),
                "--config-gypi-path",
                str(node_dir / "config.gypi"),
                "--dest-dir",
                str(stage_sdk),
                "--prefix",
                "",
                "--silent",
            ],
            cwd=str(node_dir),
            check=True,
        )

    include_node = stage_sdk / "include" / "node"
    include_node.mkdir(parents=True, exist_ok=True)

    for core_header in (
        "src/node.h",
        "src/node_api.h",
        "src/node_api_types.h",
        "src/js_native_api.h",
        "src/js_native_api_types.h",
        "src/node_buffer.h",
        "src/node_object_wrap.h",
        "src/node_version.h",
    ):
        src_h = node_dir / core_header
        if src_h.is_file():
            shutil.copy2(src_h, include_node / src_h.name)

    copy_header_tree(node_dir / "deps" / "v8" / "include", include_node)
    copy_header_tree(node_dir / "deps" / "uv" / "include", include_node)

    for gypi_name in ("config.gypi", "common.gypi"):
        gypi_file = node_dir / gypi_name
        if gypi_file.is_file():
            shutil.copy2(gypi_file, include_node / gypi_name)

    license_file = node_dir / "LICENSE"
    if license_file.is_file():
        shutil.copy2(license_file, stage_sdk / "LICENSE")


def parse_config_gypi(config_gypi_path: Path) -> dict[str, Any]:
    if not config_gypi_path.is_file():
        raise FileNotFoundError(f"Missing config.gypi at {config_gypi_path}")
    raw = config_gypi_path.read_text(encoding="utf-8")
    parsed = ast.literal_eval(raw)
    variables = parsed.get("variables", {})
    if not isinstance(variables, dict):
        raise ValueError("Invalid config.gypi structure: 'variables' is not a dictionary")
    return variables


def parse_node_module_version_fallback(node_dir: Path) -> str:
    nv_header = node_dir / "src" / "node_version.h"
    if nv_header.is_file():
        text = nv_header.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"#\s*define\s+NODE_MODULE_VERSION\s+(\d+)", text)
        if m:
            return m.group(1)
    return ""


def is_enabled(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes")
    return False


def extract_feature_defines(variables: dict[str, Any]) -> list[str]:
    defines: list[str] = []

    ptr_comp = is_enabled(variables.get("v8_enable_pointer_compression", 0))
    ptr_cage = is_enabled(variables.get("v8_enable_pointer_compression_shared_cage", 0))
    smi_31bit = is_enabled(variables.get("v8_enable_31bit_smis_on_64bit_arch", 0))

    if ptr_comp:
        defines.append("V8_COMPRESS_POINTERS")
    if ptr_cage:
        defines.append("V8_COMPRESS_POINTERS_IN_SHARED_CAGE")
    if ptr_comp or smi_31bit:
        defines.append("V8_31BIT_SMIS_ON_64BIT_ARCH")
    if is_enabled(variables.get("v8_enable_sandbox", 0)):
        defines.append("V8_ENABLE_SANDBOX")
    if is_enabled(variables.get("v8_enable_zone_compression", 0)):
        defines.append("V8_COMPRESS_ZONES")
    if is_enabled(variables.get("v8_enable_external_code_space", 0)):
        defines.append("V8_EXTERNAL_CODE_SPACE")
    if is_enabled(variables.get("v8_enable_short_builtin_calls", 0)):
        defines.append("V8_SHORT_BUILTIN_CALLS")

    if is_enabled(variables.get("node_use_v8_platform", "true")):
        defines.append("NODE_USE_V8_PLATFORM=1")
    if is_enabled(variables.get("v8_enable_i18n_support", 0)):
        defines.append("NODE_HAVE_I18N_SUPPORT=1")
    if is_enabled(variables.get("node_use_openssl", "true")):
        defines.append("HAVE_OPENSSL=1")

    return defines


def write_metadata_cmake(
    stage_sdk: Path,
    version: str,
    triplet: str,
    stdlib_mode: str,
    abi_namespace: str,
    module_version: str,
    soname: str,
    feature_defines: list[str],
) -> None:
    meta_dir = stage_sdk / "share" / "libnode"
    meta_dir.mkdir(parents=True, exist_ok=True)
    meta_file = meta_dir / "libnode-metadata.cmake"

    joined_defines = ";".join(feature_defines)
    lines = [
        "# Auto-generated by scripts/package_sdk.py during libnode prebuild packaging.",
        f'set(LIBNODE_PACKAGE_VERSION "{version}")',
        f'set(LIBNODE_PACKAGE_TRIPLET "{triplet}")',
        f'set(LIBNODE_PACKAGE_STDLIB "{stdlib_mode}")',
        f'set(LIBNODE_PACKAGE_ABI_NAMESPACE "{abi_namespace}")',
        f'set(LIBNODE_MODULE_VERSION "{module_version}")',
        f'set(LIBNODE_SONAME "{soname}")',
        f'set(LIBNODE_FEATURE_DEFINES "{joined_defines}")',
        "",
    ]
    meta_file.write_text("\n".join(lines), encoding="utf-8")


def create_zip_archive(source_dir: Path, archive_path: Path) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_path.exists():
        archive_path.unlink()
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in sorted(source_dir.rglob("*")):
            if item.is_file():
                rel = item.relative_to(source_dir).as_posix()
                zf.write(item, arcname=rel)


def create_targz_archive(source_dir: Path, archive_path: Path) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_path.exists():
        archive_path.unlink()
    with tarfile.open(archive_path, "w:gz", dereference=False) as tf:
        for item in sorted(source_dir.rglob("*")):
            rel = item.relative_to(source_dir).as_posix()
            if item.is_symlink() or item.is_file():
                tf.add(item, arcname=rel, recursive=False)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-dir", required=True, type=Path, help="Built Node.js source root")
    parser.add_argument("--version", required=True, help="Normalized version tag (e.g. v26.13.1)")
    parser.add_argument("--triplet", required=True,
                        choices=("win-x64", "win-arm64", "linux-x64", "linux-arm64", "darwin-x64", "darwin-arm64"))
    parser.add_argument("--stdlib", default="system", choices=("system", "libcxx"), help="C++ stdlib variant")
    parser.add_argument("--abi-namespace", default="", help="libc++ ABI namespace when --stdlib=libcxx")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output directory for archives")
    parser.add_argument("--work-dir", type=Path, default=None, help="Temporary staging directory")
    args = parser.parse_args()

    node_dir = args.node_dir.resolve()
    out_dir = args.out_dir.resolve()
    version = args.version if args.version.startswith("v") else f"v{args.version}"
    triplet = args.triplet

    if args.stdlib == "libcxx":
        if not args.abi_namespace:
            raise ValueError("--abi-namespace is required when --stdlib=libcxx")
        variant_suffix = f"-libcxx-{args.abi_namespace}"
    else:
        variant_suffix = ""

    work_dir = (args.work_dir or (out_dir / f"_stage_{triplet}{variant_suffix}")).resolve()
    if work_dir.exists():
        shutil.rmtree(work_dir)

    stage_sdk = work_dir / "sdk"
    stage_sym = work_dir / "symbols"
    stage_sdk.mkdir(parents=True, exist_ok=True)
    stage_sym.mkdir(parents=True, exist_ok=True)

    is_windows = triplet.startswith("win-")
    is_macos = triplet.startswith("darwin-")
    soname = ""

    if is_windows:
        dll_path, lib_path, pdb_path = find_windows_artifacts(node_dir)
        (stage_sdk / "bin").mkdir(parents=True, exist_ok=True)
        (stage_sdk / "lib").mkdir(parents=True, exist_ok=True)
        (stage_sym / "bin").mkdir(parents=True, exist_ok=True)
        shutil.copy2(dll_path, stage_sdk / "bin" / "libnode.dll")
        shutil.copy2(lib_path, stage_sdk / "lib" / "libnode.lib")
        shutil.copy2(pdb_path, stage_sym / "bin" / "libnode.pdb")
    elif is_macos:
        src_dylib = find_macos_dylib(node_dir)
        soname = stage_macos_dylib(src_dylib, stage_sdk / "lib")
    else:
        src_so = find_linux_shared_object(node_dir)
        soname = split_linux_debug_symbols(src_so, stage_sdk / "lib", stage_sym / "lib")

    install_headers(node_dir, stage_sdk)

    variables = parse_config_gypi(node_dir / "config.gypi")
    module_version = str(variables.get("node_module_version") or parse_node_module_version_fallback(node_dir))
    feature_defines = extract_feature_defines(variables)

    write_metadata_cmake(
        stage_sdk=stage_sdk,
        version=version,
        triplet=triplet,
        stdlib_mode=args.stdlib,
        abi_namespace=args.abi_namespace if args.stdlib == "libcxx" else "",
        module_version=module_version,
        soname=soname,
        feature_defines=feature_defines,
    )

    ext = "zip" if is_windows else "tar.gz"
    sdk_archive = out_dir / f"libnode-{version}-{triplet}{variant_suffix}.{ext}"
    sym_archive = out_dir / f"libnode-{version}-{triplet}{variant_suffix}-symbols.{ext}"

    if is_windows:
        create_zip_archive(stage_sdk, sdk_archive)
        create_zip_archive(stage_sym, sym_archive)
    else:
        create_targz_archive(stage_sdk, sdk_archive)
        create_targz_archive(stage_sym, sym_archive)

    shutil.rmtree(work_dir)

    for artifact in (sdk_archive, sym_archive):
        size_mb = artifact.stat().st_size / (1024 * 1024)
        digest = sha256_file(artifact)
        print(f"[package_sdk] Created {artifact.name} ({size_mb:.2f} MiB) sha256={digest}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
