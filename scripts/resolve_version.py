#!/usr/bin/env python3
"""Resolve and validate Node.js / libc++ versions and generate the GitHub Actions build matrix."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any

NODE_DIST_INDEX_URL = "https://nodejs.org/dist/index.json"
NODE_RAW_VCBUILD_URL = "https://raw.githubusercontent.com/nodejs/node/{tag}/vcbuild.bat"
NODE_GIT_REPO = "https://github.com/nodejs/node.git"

ALL_TRIPLETS = ("win-x64", "win-arm64", "linux-x64", "linux-arm64", "darwin-x64", "darwin-arm64")
EXACT_SEMVER_RE = re.compile(r"^v?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?P<pre>-[0-9A-Za-z.-]+)?$")
PARTIAL_VER_RE = re.compile(r"^v?(?P<major>\d+)(?:\.(?P<minor>\d+|x))?(?:\.x)?$", re.IGNORECASE)
ABI_NS_RE = re.compile(r"^__[A-Za-z0-9_]+$")


def http_headers(accept_github: bool = False) -> dict[str, str]:
    headers = {"User-Agent": "libnode-ci/1.0"}
    if accept_github:
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_json(url: str, github_api: bool = False) -> Any:
    req = urllib.request.Request(url, headers=http_headers(accept_github=github_api))
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_text_optional(url: str) -> str | None:
    req = urllib.request.Request(url, headers=http_headers())
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def verify_git_tag_exists(tag: str) -> bool:
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", "--tags", NODE_GIT_REPO, f"refs/tags/{tag}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def resolve_node_version(raw_input: str) -> tuple[str, int]:
    cleaned = raw_input.strip()
    if not cleaned:
        raise ValueError("node_version input cannot be empty.")

    lower = cleaned.lower()
    if lower in ("lts", "latest", "current"):
        dist_index = fetch_json(NODE_DIST_INDEX_URL)
        for entry in dist_index:
            ver = entry.get("version", "")
            if lower == "lts" and not entry.get("lts"):
                continue
            m = EXACT_SEMVER_RE.match(ver)
            if m:
                return f"v{m.group('major')}.{m.group('minor')}.{m.group('patch')}{m.group('pre') or ''}", int(m.group("major"))
        raise RuntimeError(f"Could not resolve '{cleaned}' from {NODE_DIST_INDEX_URL}")

    exact_match = EXACT_SEMVER_RE.match(cleaned)
    if exact_match:
        tag = f"v{exact_match.group('major')}.{exact_match.group('minor')}.{exact_match.group('patch')}{exact_match.group('pre') or ''}"
        major = int(exact_match.group("major"))
        if fetch_text_optional(NODE_RAW_VCBUILD_URL.format(tag=tag)) is None and not verify_git_tag_exists(tag):
            raise ValueError(f"Node.js tag '{tag}' does not exist in upstream nodejs/node.")
        return tag, major

    partial_match = PARTIAL_VER_RE.match(cleaned)
    if partial_match:
        target_major = partial_match.group("major")
        target_minor = partial_match.group("minor")
        prefix = f"v{target_major}." if (not target_minor or target_minor.lower() == "x") else f"v{target_major}.{target_minor}."
        dist_index = fetch_json(NODE_DIST_INDEX_URL)
        for entry in dist_index:
            ver = entry.get("version", "")
            if ver.startswith(prefix):
                m = EXACT_SEMVER_RE.match(ver)
                if m:
                    return ver, int(m.group("major"))
        raise ValueError(f"No official Node.js release found matching '{cleaned}'.")

    raise ValueError(
        f"Invalid node_version '{cleaned}'. Expected e.g. 'v26.13.1', '26.13.1', '24.x', 'lts', or 'latest'."
    )


def resolve_libcxx_version(repo: str, raw_version: str) -> str:
    cleaned = raw_version.strip()
    if not cleaned or cleaned.lower() == "latest":
        data = fetch_json(f"https://api.github.com/repos/{repo}/releases/latest", github_api=True)
        return data["tag_name"]
    tag = cleaned if cleaned.startswith("v") else f"v{cleaned}"
    data = fetch_json(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", github_api=True)
    return data["tag_name"]


def detect_vs2026_support(tag: str) -> bool:
    vcbuild_text = fetch_text_optional(NODE_RAW_VCBUILD_URL.format(tag=tag))
    if not vcbuild_text:
        return False
    return "vs2026" in vcbuild_text.lower() or "[18.0," in vcbuild_text


def parse_triplets(raw_triplets: str) -> list[str]:
    cleaned = raw_triplets.strip().lower()
    if not cleaned or cleaned == "all":
        return list(ALL_TRIPLETS)
    items = [p.strip() for p in re.split(r"[,\s]+", cleaned) if p.strip()]
    unknown = [t for t in items if t not in ALL_TRIPLETS]
    if unknown:
        raise ValueError(f"Unsupported triplet(s): {unknown}. Allowed: {', '.join(ALL_TRIPLETS)} or 'all'.")
    seen: set[str] = set()
    ordered: list[str] = []
    for t in items:
        if t not in seen:
            seen.add(t)
            ordered.append(t)
    return ordered


def parse_abi_namespaces(raw_ns: str) -> list[str]:
    cleaned = raw_ns.strip()
    if not cleaned:
        return ["__qq", "__Cr"]

    if cleaned.startswith("["):
        parsed = json.loads(cleaned)
        if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
            raise ValueError(f"Invalid JSON array for abi_namespaces: {raw_ns}")
        items = [x.strip() for x in parsed if x.strip()]
    else:
        items = [p.strip() for p in re.split(r"[,\s]+", cleaned) if p.strip()]

    if not items:
        raise ValueError("At least one ABI namespace is required when stdlib includes 'libcxx'.")

    seen: set[str] = set()
    ordered: list[str] = []
    for ns in items:
        if not ABI_NS_RE.match(ns):
            raise ValueError(f"Invalid libc++ ABI namespace '{ns}': must start with '__' (e.g. '__qq', '__Cr').")
        if ns not in seen:
            seen.add(ns)
            ordered.append(ns)
    return ordered


def build_matrix(
    triplets: list[str],
    stdlib_mode: str,
    abi_namespaces: list[str],
    vs2026_supported: bool,
) -> list[dict[str, Any]]:
    win_x64_runner = "windows-2025" if vs2026_supported else "windows-2022"
    win_arm64_runner = "windows-11-arm" if vs2026_supported else "windows-2022"
    win_arm64_native = vs2026_supported

    base_specs: dict[str, dict[str, Any]] = {
        "win-x64": {
            "triplet": "win-x64",
            "os": "win",
            "arch": "x64",
            "runner": win_x64_runner,
            "archive_ext": "zip",
            "cmake_arch": "x64",
            "can_run_smoke": True,
        },
        "win-arm64": {
            "triplet": "win-arm64",
            "os": "win",
            "arch": "arm64",
            "runner": win_arm64_runner,
            "archive_ext": "zip",
            "cmake_arch": "ARM64",
            "can_run_smoke": win_arm64_native,
        },
        "linux-x64": {
            "triplet": "linux-x64",
            "os": "linux",
            "arch": "x64",
            "runner": "ubuntu-24.04",
            "archive_ext": "tar.gz",
            "cmake_arch": "",
            "can_run_smoke": True,
        },
        "linux-arm64": {
            "triplet": "linux-arm64",
            "os": "linux",
            "arch": "arm64",
            "runner": "ubuntu-24.04-arm",
            "archive_ext": "tar.gz",
            "cmake_arch": "",
            "can_run_smoke": True,
        },
        # macOS standard runners (per GitHub docs): arm64 = macos-15 / macos-26 / macos-latest
        # (native Apple Silicon); Intel = macos-15-intel / macos-26-intel (standard x64, available
        # until ~Aug 2027). macos-13 and macos-14 are retired. Both arches build natively here.
        "darwin-x64": {
            "triplet": "darwin-x64",
            "os": "macos",
            "arch": "x64",
            "runner": "macos-26-intel",
            "archive_ext": "tar.gz",
            "cmake_arch": "",
            "can_run_smoke": True,
        },
        "darwin-arm64": {
            "triplet": "darwin-arm64",
            "os": "macos",
            "arch": "arm64",
            "runner": "macos-26",
            "archive_ext": "tar.gz",
            "cmake_arch": "",
            "can_run_smoke": True,
        },
    }

    variants: list[dict[str, str]] = []
    if stdlib_mode in ("libcxx", "both"):
        for ns in abi_namespaces:
            variants.append(
                {
                    "variant": f"libcxx-{ns}",
                    "stdlib": "libcxx",
                    "abi_namespace": ns,
                    "artifact_suffix": f"-libcxx-{ns}",
                }
            )
    if stdlib_mode in ("system", "both"):
        variants.append(
            {
                "variant": "system",
                "stdlib": "system",
                "abi_namespace": "",
                "artifact_suffix": "",
            }
        )

    system_variant = {
        "variant": "system",
        "stdlib": "system",
        "abi_namespace": "",
        "artifact_suffix": "",
    }

    matrix: list[dict[str, Any]] = []
    for variant in variants:
        for t in triplets:
            # macOS is handled separately below: it has only the system-libc++ variant (its
            # system C++ runtime already IS libc++; no __Cr prebuild exists for Darwin).
            if t.startswith("darwin-"):
                continue
            entry = dict(base_specs[t])
            entry.update(variant)
            matrix.append(entry)

    # Always emit the darwin system build when darwin is requested, independent of the stdlib
    # input — otherwise a default dispatch with stdlib=libcxx would silently drop all macOS jobs.
    for t in triplets:
        if t.startswith("darwin-"):
            entry = dict(base_specs[t])
            entry.update(system_variant)
            matrix.append(entry)
    return matrix


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Node.js version (e.g., v26.13.1, lts, latest)")
    parser.add_argument("--triplets", default="all", help="Comma-separated triplets or 'all'")
    parser.add_argument(
        "--stdlib",
        default="libcxx",
        choices=("libcxx", "system", "both"),
        help="C++ standard library mode to build",
    )
    parser.add_argument(
        "--abi-namespaces",
        default="__qq,__Cr",
        help="Comma-separated or JSON array of libc++ ABI namespaces (used when --stdlib is libcxx or both)",
    )
    parser.add_argument("--libcxx-repo", default="CloverNT/libcxx-build", help="GitHub repo for prebuilt libc++")
    parser.add_argument("--libcxx-version", default="latest", help="libcxx-build release tag or 'latest'")
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""), help="Path to GITHUB_OUTPUT")
    args = parser.parse_args()

    tag, major = resolve_node_version(args.version)
    if major < 18:
        raise ValueError(f"Node.js {tag} (major={major}) is too old; Node.js >= 18 is required.")

    triplets = parse_triplets(args.triplets)
    vs2026_supported = detect_vs2026_support(tag)

    abi_namespaces: list[str] = []
    libcxx_tag = ""
    if args.stdlib in ("libcxx", "both"):
        abi_namespaces = parse_abi_namespaces(args.abi_namespaces)
        libcxx_tag = resolve_libcxx_version(args.libcxx_repo, args.libcxx_version)

    matrix_include = build_matrix(
        triplets=triplets,
        stdlib_mode=args.stdlib,
        abi_namespaces=abi_namespaces,
        vs2026_supported=vs2026_supported,
    )

    bare_version = tag.lstrip("v")
    result = {
        "node_version": tag,
        "node_version_bare": bare_version,
        "node_major": major,
        "vs2026_supported": vs2026_supported,
        "libcxx_version": libcxx_tag,
        "matrix": {"include": matrix_include},
    }

    print(json.dumps(result, indent=2))

    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as f:
            f.write(f"node_version={tag}\n")
            f.write(f"node_version_bare={bare_version}\n")
            f.write(f"node_major={major}\n")
            f.write(f"vs2026_supported={'true' if vs2026_supported else 'false'}\n")
            f.write(f"libcxx_version={libcxx_tag}\n")
            f.write(f"matrix={json.dumps({'include': matrix_include}, separators=(',', ':'))}\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
