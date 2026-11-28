#!/usr/bin/env python3

from __future__ import annotations

import argparse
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
    """Ensure deps/crates/cargo_build.py accepts MSBuild $(Platform)='ARM64' (uppercase)."""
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


def parse_major(version_str: str) -> int:
    m = re.match(r"^v?(\d+)", version_str.strip())
    if not m:
        raise ValueError(f"Cannot parse major version from '{version_str}'")
    return int(m.group(1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-dir", required=True, type=Path, help="Path to Node.js source checkout")
    parser.add_argument("--version", required=True, help="Normalized Node.js version tag (e.g. v26.13.1)")
    parser.add_argument("--os", required=True, choices=("win", "linux"), help="Target OS")
    args = parser.parse_args()

    node_dir = args.node_dir.resolve()
    if not node_dir.is_dir():
        raise FileNotFoundError(f"Node source directory not found: {node_dir}")

    major = parse_major(args.version)
    if args.os == "win":
        patch_windows_mksnapshot_shared_mode(node_dir, major)
        patch_windows_crates_synchronization_lib(node_dir)
        patch_windows_cargo_build_platform_case(node_dir)

    print(f"[patch_node] Completed patch check for Node {args.version} ({args.os}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
