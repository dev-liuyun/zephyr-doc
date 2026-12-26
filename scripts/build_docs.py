#!/usr/bin/env python3
"""
Build Zephyr Chinese HTML documentation for a stable version, generate
Pagefind Chinese search index, validate EdgeOne Pages limits, and prepare
the multi-version dist/ tree.

Intended to run on Linux (GitHub Actions or WSL).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

EDGEONE_MAX_FILES = 20_000
EDGEONE_MAX_FILE_BYTES = 25 * 1024 * 1024


def download_if_missing(url: str, dest: Path, expected_prefix: bytes | None = None) -> Path | None:
    if dest.is_file() and dest.stat().st_size > 0:
        if not expected_prefix or dest.read_bytes()[: len(expected_prefix)] == expected_prefix:
            print(f"Using cached upstream file: {dest}", flush=True)
            return dest
        print(f"WARNING: cached file failed integrity check, re-downloading: {dest}", flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_suffix(dest.suffix + ".tmp")
    print(f"Downloading upstream index: {url} -> {dest}", flush=True)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "zephyr-zh-doc-builder/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, tmp_dest.open("wb") as fp:
            shutil.copyfileobj(resp, fp)
        head = tmp_dest.read_bytes()[:64]
        if expected_prefix and not head.startswith(expected_prefix):
            raise ValueError(f"Unexpected file header from {url}: {head[:32]!r}")
        if tmp_dest.stat().st_size == 0:
            raise ValueError(f"Empty download from {url}")
        os.replace(tmp_dest, dest)
        print(f"Downloaded {dest.name} ({dest.stat().st_size / (1024 * 1024):.2f} MiB)", flush=True)
        return dest
    except Exception as exc:
        if tmp_dest.exists():
            tmp_dest.unlink(missing_ok=True)
        print(f"WARNING: failed to download {url}: {exc}", flush=True)
        return None


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> None:
    print(f"+ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env, check=True)


def inject_override(zephyr_doc_dir: Path, repo_root: Path) -> None:
    conf_py = zephyr_doc_dir / "conf.py"
    marker = "# --- ZEPHYR_ZH_OVERRIDE ---"
    text = conf_py.read_text(encoding="utf-8")
    if marker in text:
        return
    override_path = (repo_root / "overlay" / "conf_zh_override.py").resolve()
    snippet = (
        f"\n{marker}\n"
        f"exec(open({str(override_path)!r}, encoding='utf-8').read(), globals())\n"
    )
    conf_py.write_text(text + snippet, encoding="utf-8")


def audit_dist(out_root: Path, enforce_edgeone: bool) -> None:
    files = [p for p in out_root.rglob("*") if p.is_file()]
    total_files = len(files)
    total_bytes = 0
    largest_size = 0
    largest_rel = ""
    oversized: list[tuple[str, int]] = []

    for p in files:
        sz = p.stat().st_size
        total_bytes += sz
        rel = p.relative_to(out_root).as_posix()
        if sz > largest_size:
            largest_size = sz
            largest_rel = rel
        if sz >= EDGEONE_MAX_FILE_BYTES:
            oversized.append((rel, sz))

    print(
        f"Dist audit: files={total_files} | total={total_bytes / (1024 * 1024):.1f} MiB | "
        f"largest={largest_rel} ({largest_size / (1024 * 1024):.2f} MiB)",
        flush=True,
    )

    if enforce_edgeone:
        if total_files >= EDGEONE_MAX_FILES:
            raise RuntimeError(
                f"EdgeOne Pages limit exceeded: {total_files} files >= {EDGEONE_MAX_FILES}. "
                "Consider pruning boards/samples or switching to COS + EdgeOne."
            )
        if oversized:
            summary = ", ".join(f"{r} ({s / (1024 * 1024):.1f} MiB)" for r, s in oversized[:5])
            raise RuntimeError(f"EdgeOne Pages 25 MiB single-file limit exceeded: {summary}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zephyr-dir", required=True, help="Path to cloned Zephyr repo")
    parser.add_argument("--version", default="4.5.0", help="Target stable version, e.g. 4.5.0")
    parser.add_argument(
        "--mode",
        choices=["core", "fast", "full"],
        default="core",
        help="core=EdgeOne Pages friendly (skips doxygen/kconfig/boards & _sources); fast=turbo DT; full=complete release build",
    )
    parser.add_argument("--repo-root", default=".", help="Path to this translation repo")
    parser.add_argument("--out-dir", default="dist", help="Output multi-version site root")
    parser.add_argument("--skip-pagefind", action="store_true", help="Skip Pagefind index generation")
    parser.add_argument(
        "--pdf-file",
        default="",
        help="Optional pre-built PDF file to bundle at /<version>/zephyr.pdf",
    )
    parser.add_argument(
        "--check-edgeone-limits",
        action="store_true",
        help="Fail build if dist exceeds EdgeOne Pages limits (20,000 files / 25 MiB per file)",
    )
    args = parser.parse_args()

    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        raise ValueError(f"Invalid version format (expected X.Y.Z): {args.version!r}")

    repo_root = Path(args.repo_root).resolve()
    zephyr_dir = Path(args.zephyr_dir).resolve()
    doc_dir = zephyr_dir / "doc"
    build_dir = doc_dir / f"_build_zh_{args.version}"
    out_root = Path(args.out_dir).resolve()
    version_out = (out_root / args.version).resolve()
    if version_out.parent != out_root:
        raise ValueError(f"Unsafe output path derived from version: {version_out}")

    inject_override(doc_dir, repo_root)

    # Replace raw HTML landing page cards with localized Chinese version
    zh_landing_tpl = repo_root / "overlay" / "doc_index_zh.html"
    if zh_landing_tpl.is_file():
        zh_landing_html = zh_landing_tpl.read_text(encoding="utf-8").replace("__VERSION__", args.version)
        (doc_dir / "index.html").write_text(zh_landing_html, encoding="utf-8")

    # Localize inline raw HTML version selector note in doc/index.rst
    index_rst = doc_dir / "index.rst"
    if index_rst.is_file():
        rst_txt = index_rst.read_text(encoding="utf-8")
        rst_txt = rst_txt.replace(
            'Use the <a href="#" onclick="openVersionSelector(); return false;">version selector</a>\n           for the documentation of other Zephyr versions.',
            '使用 <a href="#" onclick="openVersionSelector(); return false;">版本切换器</a> 查阅其他稳定版本文档。',
        )
        index_rst.write_text(rst_txt, encoding="utf-8")

    # Preserve upstream A-Z glossary ordering instead of Unicode-reordering translated Chinese terms
    glossary_rst = doc_dir / "glossary.rst"
    if glossary_rst.is_file():
        g_txt = glossary_rst.read_text(encoding="utf-8")
        g_txt = g_txt.replace("   :sorted:\n", "")
        glossary_rst.write_text(g_txt, encoding="utf-8")

    # Overlay curated localized core SVG diagrams (only overwrite existing upstream SVGs)
    zh_images_dir = repo_root / "overlay" / "images_zh"
    if zh_images_dir.is_dir():
        copied_imgs = 0
        skipped_imgs = 0
        for src_img in sorted(zh_images_dir.rglob("*.svg")):
            if not src_img.is_file():
                continue
            rel_img = src_img.relative_to(zh_images_dir)
            dst_img = doc_dir / rel_img
            if dst_img.is_file():
                shutil.copy2(src_img, dst_img)
                copied_imgs += 1
            else:
                skipped_imgs += 1
        print(
            f"Applied {copied_imgs} localized SVG diagrams from overlay/images_zh/ "
            f"(skipped {skipped_imgs} unmatched).",
            flush=True,
        )

    versions_cfg = json.loads((repo_root / "versions.json").read_text(encoding="utf-8"))
    upstream_base = f"{versions_cfg.get('upstream_url', 'https://docs.zephyrproject.org').rstrip('/')}/{args.version}"

    env = os.environ.copy()
    env["ZEPHYR_BASE"] = str(zephyr_dir)
    env["ZEPHYR_ZH_REPO"] = str(repo_root)
    env["ZEPHYR_ZH_VERSION"] = args.version
    env["ZEPHYR_ZH_UPSTREAM_BASE"] = upstream_base
    env["ZEPHYR_ZH_PAGEFIND"] = "0" if args.skip_pagefind else "1"
    env["ZEPHYR_ZH_COMPACT"] = "1" if args.mode == "core" else "0"
    env["ZEPHYR_ZH_INCLUDE_SAMPLES"] = "1"
    env["ZEPHYR_ZH_SKIP_BOARDS"] = "1" if args.mode == "core" else "0"

    if args.mode == "core":
        cache_dir = repo_root / ".work" / "upstream_cache" / args.version
        inv_path = download_if_missing(
            f"{upstream_base}/objects.inv",
            cache_dir / "objects.inv",
            expected_prefix=b"# Sphinx inventory version",
        )
        tag_path = download_if_missing(
            f"{upstream_base}/doxygen/html/zephyr.tag",
            cache_dir / "zephyr.tag",
            expected_prefix=b"<?xml",
        )
        if inv_path:
            env["ZEPHYR_ZH_OBJECTS_INV"] = str(inv_path)
        if tag_path:
            env["ZEPHYR_ZH_DOXY_TAG"] = str(tag_path)

    cmake_args = [
        "cmake",
        "-GNinja",
        f"-B{build_dir}",
        f"-S{doc_dir}",
        "-DDOC_TAG=release",
        "-DSPHINXOPTS=-j auto --keep-going -T",
    ]

    if args.mode == "core":
        cmake_args.extend(
            [
                "-DDT_TURBO_MODE=1",
                "-DHW_FEATURES_TURBO_MODE=1",
                "-DSPHINXOPTS_EXTRA=-t skip_doxygen -t skip_kconfig",
            ]
        )
    elif args.mode == "fast":
        cmake_args.extend(
            [
                "-DDT_TURBO_MODE=1",
                "-DHW_FEATURES_TURBO_MODE=1",
            ]
        )

    run(cmake_args, cwd=doc_dir, env=env)
    run(["cmake", "--build", str(build_dir), "--target", "html"], cwd=doc_dir, env=env)

    built_html = build_dir / "html"
    if not built_html.exists():
        raise RuntimeError(f"Expected built HTML directory not found: {built_html}")

    if version_out.exists():
        shutil.rmtree(version_out)
    out_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(built_html, version_out)

    # Work around CDNs (e.g. EdgeOne) serving .mjs as application/octet-stream
    mjs_toggle = version_out / "_static" / "js" / "dark-mode-toggle.min.mjs"
    if mjs_toggle.is_file():
        shutil.copy2(mjs_toggle, mjs_toggle.with_suffix(".js"))

    # Prune Sphinx build metadata & raw source copies in compact/core mode
    if args.mode == "core":
        for junk in ("_sources", ".buildinfo", ".doctrees"):
            p = version_out / junk
            if p.is_dir():
                shutil.rmtree(p)
            elif p.is_file():
                p.unlink()

    if not args.skip_pagefind:
        pagefind_bin = shutil.which("pagefind")
        if pagefind_bin:
            run(
                [
                    pagefind_bin,
                    "--site",
                    str(version_out),
                    "--output-subdir",
                    "_pagefind",
                    "--force-language",
                    "zh",
                ],
                cwd=repo_root,
                env=env,
            )
            # Remove redundant Sphinx English searchindex.js once Pagefind index is ready
            old_search_idx = version_out / "searchindex.js"
            if old_search_idx.is_file():
                old_search_idx.unlink()
        else:
            print("WARNING: pagefind binary not found in PATH; skipping Pagefind index.", flush=True)

    # Write root redirect config (EdgeOne HTTP 302), fallback index.html & versions.json
    versions_cfg = json.loads((repo_root / "versions.json").read_text(encoding="utf-8"))
    default_ver = versions_cfg.get("default", args.version)
    edgeone_cfg = {
        "redirects": [
            {"source": "/", "destination": f"/{default_ver}/", "statusCode": 302},
            {"source": "/index.html", "destination": f"/{default_ver}/", "statusCode": 302},
            {"source": "/latest", "destination": f"/{default_ver}/", "statusCode": 302},
            {"source": "/latest/", "destination": f"/{default_ver}/", "statusCode": 302},
        ]
    }
    (out_root / "edgeone.json").write_text(
        json.dumps(edgeone_cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    root_tpl = (repo_root / "overlay" / "root_index.html").read_text(encoding="utf-8")
    (out_root / "index.html").write_text(
        root_tpl.replace("__DEFAULT_VERSION__", default_ver),
        encoding="utf-8",
    )
    shutil.copy2(repo_root / "versions.json", out_root / "versions.json")

    if args.pdf_file:
        pdf_src = Path(args.pdf_file).resolve()
        if pdf_src.is_file():
            shutil.copy2(pdf_src, version_out / "zephyr.pdf")
            print(
                f"Bundled site-hosted PDF: {version_out / 'zephyr.pdf'} "
                f"({pdf_src.stat().st_size / (1024 * 1024):.2f} MiB)",
                flush=True,
            )

    audit_dist(out_root, enforce_edgeone=(args.check_edgeone_limits or args.mode == "core"))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
