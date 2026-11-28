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


def parse_major(version_str: str) -> int:
    m = re.match(r"^v?(\d+)", version_str.strip())
    if not m:
        raise ValueError(f"Cannot parse major version from '{version_str}'")
    return int(m.group(1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-dir", required=True, type=Path, help="Path to Node.js source checkout")
    parser.add_argument("--version", required=True, help="Normalized Node.js version tag (e.g. v22.14.0)")
    parser.add_argument("--os", required=True, choices=("win", "linux"), help="Target OS")
    args = parser.parse_args()

    node_dir = args.node_dir.resolve()
    if not node_dir.is_dir():
        raise FileNotFoundError(f"Node source directory not found: {node_dir}")

    major = parse_major(args.version)
    if args.os == "win":
        patch_windows_mksnapshot_shared_mode(node_dir, major)

    print(f"[patch_node] Completed patch check for Node {args.version} ({args.os}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
