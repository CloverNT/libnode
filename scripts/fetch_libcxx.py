#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from typing import Any


def github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "libnode-ci/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers=github_headers())
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "libnode-ci/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def find_matching_asset(
    release_data: dict[str, Any],
    os_name: str,
    arch: str,
    abi_namespace: str,
) -> tuple[str, str]:
    platform_name = "windows" if os_name == "win" else "linux"
    ext_re = r"\.zip$" if os_name == "win" else r"\.(?:tar\.gz|tar\.xz|zip)$"
    pattern = re.compile(rf"{re.escape(platform_name)}-{re.escape(arch)}-{re.escape(abi_namespace)}{ext_re}")

    for asset in release_data.get("assets", []):
        name = asset.get("name", "")
        if pattern.search(name):
            return name, asset["browser_download_url"]

    available = [a.get("name", "") for a in release_data.get("assets", [])]
    raise FileNotFoundError(
        f"No libcxx asset matching '{platform_name}-{arch}-{abi_namespace}' in release "
        f"'{release_data.get('tag_name')}'. Available assets: {available}"
    )


def extract_archive(archive_path: Path, dest_dir: Path) -> None:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if archive_path.name.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(dest_dir)
    else:
        with tarfile.open(archive_path, "r:*") as tf:
            tf.extractall(dest_dir)


def verify_libcxx_tree(dest_dir: Path, abi_namespace: str) -> None:
    config_site = dest_dir / "include" / "c++" / "v1" / "__config_site"
    if not config_site.is_file():
        raise FileNotFoundError(f"Invalid libcxx archive: missing {config_site}")

    text = config_site.read_text(encoding="utf-8", errors="replace")
    expected_re = re.compile(rf"#\s*define\s+_LIBCPP_ABI_NAMESPACE\s+{re.escape(abi_namespace)}\b")
    if not expected_re.search(text):
        raise ValueError(
            f"{config_site} does not define _LIBCPP_ABI_NAMESPACE={abi_namespace}:\n{text}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="CloverNT/libcxx-build", help="GitHub repo hosting prebuilt libc++")
    parser.add_argument("--version", default="latest", help="Release tag (e.g. v22.1.8) or 'latest'")
    parser.add_argument("--os", required=True, choices=("win", "linux"), help="Target OS")
    parser.add_argument("--arch", required=True, choices=("x64", "arm64"), help="Target CPU architecture")
    parser.add_argument("--abi-namespace", required=True, help="libc++ inline ABI namespace (e.g. __qq, __Cr)")
    parser.add_argument("--dest-dir", required=True, type=Path, help="Destination directory for extracted libc++")
    args = parser.parse_args()

    ver = args.version.strip()
    if not ver or ver.lower() == "latest":
        api_url = f"https://api.github.com/repos/{args.repo}/releases/latest"
    else:
        tag = ver if ver.startswith("v") else f"v{ver}"
        api_url = f"https://api.github.com/repos/{args.repo}/releases/tags/{tag}"

    release_data = fetch_json(api_url)
    resolved_tag = release_data.get("tag_name", ver)
    asset_name, download_url = find_matching_asset(
        release_data=release_data,
        os_name=args.os,
        arch=args.arch,
        abi_namespace=args.abi_namespace,
    )

    dest_dir = args.dest_dir.resolve()
    tmp_archive = dest_dir.parent / f"_dl_{asset_name}"
    print(f"[fetch_libcxx] Downloading {asset_name} ({resolved_tag}) from {download_url}")
    download_file(download_url, tmp_archive)
    try:
        extract_archive(tmp_archive, dest_dir)
    finally:
        if tmp_archive.exists():
            tmp_archive.unlink()

    verify_libcxx_tree(dest_dir, args.abi_namespace)
    print(f"[fetch_libcxx] Extracted and verified libc++ ({args.abi_namespace}) -> {dest_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
