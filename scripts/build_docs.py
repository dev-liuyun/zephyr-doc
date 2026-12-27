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
    ver_parts = tuple(int(p) for p in args.version.split("."))
    is_v4_plus = ver_parts >= (4, 0, 0)

    repo_root = Path(args.repo_root).resolve()
    zephyr_dir = Path(args.zephyr_dir).resolve()
    doc_dir = zephyr_dir / "doc"
    build_dir = doc_dir / f"_build_zh_{args.version}"
    out_root = Path(args.out_dir).resolve()
    version_out = (out_root / args.version).resolve()
    if version_out.parent != out_root:
        raise ValueError(f"Unsafe output path derived from version: {version_out}")

    inject_override(doc_dir, repo_root)

    versions_cfg = json.loads((repo_root / "versions.json").read_text(encoding="utf-8"))
    upstream_base = f"{versions_cfg.get('upstream_url', 'https://docs.zephyrproject.org').rstrip('/')}/{args.version}"

    # Replace raw HTML landing page cards on Zephyr 4.x (where doc/index.html exists)
    zh_landing_tpl = repo_root / "overlay" / "doc_index_zh.html"
    if (doc_dir / "index.html").is_file() and zh_landing_tpl.is_file():
        zh_landing_html = zh_landing_tpl.read_text(encoding="utf-8").replace("__VERSION__", args.version)
        (doc_dir / "index.html").write_text(zh_landing_html, encoding="utf-8")

    # Localize inline raw HTML blocks in doc/index.rst (4.x version note & 3.7.x landing grid)
    index_rst = doc_dir / "index.rst"
    if index_rst.is_file():
        rst_txt = index_rst.read_text(encoding="utf-8")
        rst_txt = rst_txt.replace(
            'Use the <a href="#" onclick="openVersionSelector(); return false;">version selector</a>\n           for the documentation of other Zephyr versions.',
            '使用 <a href="#" onclick="openVersionSelector(); return false;">版本切换器</a> 查阅其他稳定版本文档。',
        )
        if not (doc_dir / "index.html").is_file() and '<ul class="grid">' in rst_txt:
            boards_href = f"{upstream_base}/boards/index.html" if args.mode == "core" else "boards/index.html"
            boards_attrs = ' target="_blank" rel="noopener noreferrer"' if args.mode == "core" else ""
            zh_grid = f"""   <ul class="grid">
       <li class="grid-item">
           <a href="introduction/index.html">
               <img alt="" src="_static/images/kite.png"/>
               <h2>简介</h2>
           </a>
           <p>了解 Zephyr RTOS：项目概览、系统架构、核心特性与开源许可。</p>
       </li>
       <li class="grid-item">
           <a href="develop/getting_started/index.html">
               <span class="grid-icon fa fa-map-signs"></span>
               <h2>快速入门指南</h2>
           </a>
           <p>按步骤搭建 Zephyr 开发环境，编译并运行你的第一个示例程序。</p>
       </li>
       <li class="grid-item">
           <a href="contribute/index.html">
               <span class="grid-icon fa fa-github"></span>
               <h2>贡献指南</h2>
           </a>
           <p>作为开源社区项目，欢迎直接向 Zephyr 提交代码补丁与改进。</p>
       </li>
       <li class="grid-item">
           <a href="samples/index.html">
               <span class="grid-icon fa fa-cogs"></span>
               <h2>示例与演示</h2>
           </a>
           <p>探索可在多种 Zephyr 支持硬件上开箱运行的示例工程与演示。</p>
       </li>
       <li class="grid-item">
           <a href="hardware/index.html">
               <span class="grid-icon fa fa-sign-in"></span>
               <h2>硬件支持</h2>
           </a>
           <p>查阅受支持的体系架构、外设驱动模型及 SoC/开发板移植指南。</p>
       </li>
       <li class="grid-item">
           <a href="security/index.html">
               <span class="grid-icon fa fa-lock"></span>
               <h2>安全性</h2>
           </a>
           <p>了解 Zephyr 在信息安全需求、流程规范与安全开发方面的实践。</p>
       </li>
       <li class="grid-item">
           <a href="{boards_href}"{boards_attrs}>
               <span class="grid-icon fa fa-object-group"></span>
               <h2>支持的开发板 ↗</h2>
           </a>
           <p>前往官网原版浏览受支持的开发板与硬件平台列表。</p>
       </li>
       <li class="grid-item">
           <a href="services/index.html">
               <span class="grid-icon fa fa-puzzle-piece"></span>
               <h2>操作系统服务</h2>
           </a>
           <p>深入了解 Zephyr 提供的各类子系统服务与使用指南。</p>
       </li>
   </ul>"""
            rst_txt = re.sub(r'   <ul class="grid">.*?   </ul>', zh_grid, rst_txt, count=1, flags=re.DOTALL)
        if args.mode == "core":
            rst_txt = rst_txt.replace("   boards/index.rst\n", "")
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
        if not inv_path:
            raise RuntimeError(
                f"Required upstream objects.inv could not be downloaded from {upstream_base}/objects.inv; "
                "aborting to avoid shipping broken cross-references."
            )
        env["ZEPHYR_ZH_OBJECTS_INV"] = str(inv_path)
        if is_v4_plus:
            tag_path = download_if_missing(
                f"{upstream_base}/doxygen/html/zephyr.tag",
                cache_dir / "zephyr.tag",
                expected_prefix=b"<?xml",
            )
            if not tag_path:
                raise RuntimeError(
                    f"Required upstream zephyr.tag could not be downloaded from {upstream_base}/doxygen/html/zephyr.tag; "
                    "aborting to avoid shipping degraded C API references."
                )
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
        cmake_args.append("-DDT_TURBO_MODE=1")
        if is_v4_plus:
            cmake_args.extend(
                [
                    "-DHW_FEATURES_TURBO_MODE=1",
                    "-DSPHINXOPTS_EXTRA=-t skip_doxygen -t skip_kconfig",
                ]
            )
    elif args.mode == "fast":
        cmake_args.append("-DDT_TURBO_MODE=1")
        if is_v4_plus:
            cmake_args.append("-DHW_FEATURES_TURBO_MODE=1")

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

    # Prune Sphinx build metadata, raw source copies & stray doxygen HTML in compact/core mode
    if args.mode == "core":
        for junk in ("_sources", ".buildinfo", ".doctrees", "doxygen"):
            p = version_out / junk
            if p.is_dir():
                shutil.rmtree(p)
            elif p.is_file():
                p.unlink()

    if not args.skip_pagefind:
        pagefind_bin = shutil.which("pagefind")
        if not pagefind_bin:
            raise RuntimeError(
                "pagefind binary not found in PATH while ZEPHYR_ZH_PAGEFIND=1. "
                "Install pagefind or pass --skip-pagefind."
            )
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

    # Write root redirect config (EdgeOne HTTP 302), fallback index.html & versions.json
    versions_cfg = json.loads((repo_root / "versions.json").read_text(encoding="utf-8"))
    default_ver = versions_cfg.get("default", args.version)
    redirects = [
        {"source": "/", "destination": f"/{default_ver}/", "statusCode": 302},
        {"source": "/index.html", "destination": f"/{default_ver}/", "statusCode": 302},
        {"source": "/latest", "destination": f"/{default_ver}/", "statusCode": 302},
        {"source": "/latest/", "destination": f"/{default_ver}/", "statusCode": 302},
    ]
    for item in versions_cfg.get("versions", []):
        ver = item.get("version")
        pdf_url = (item.get("pdf_url") or "").strip()
        if ver and pdf_url.startswith(("http://", "https://")):
            redirects.append(
                {
                    "source": f"/{ver}/zephyr.pdf",
                    "destination": pdf_url,
                    "statusCode": 302,
                }
            )
    edgeone_cfg = {"redirects": redirects}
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

    verify_built_html(version_out, args.version, enable_pagefind=(not args.skip_pagefind))
    audit_dist(out_root, enforce_edgeone=(args.check_edgeone_limits or args.mode == "core"))


def verify_built_html(version_out: Path, version: str, enable_pagefind: bool) -> None:
    """Post-build HTML quality gate catching legacy PO links, Python tracebacks,
    malformed upstream URLs, and untranslated placeholders."""
    errors: list[str] = []
    bad_legacy_po = 0
    bad_traceback = 0
    bad_url = 0
    bad_placeholder = 0
    bad_mjs = 0

    for html_file in version_out.rglob("*.html"):
        txt = html_file.read_text(encoding="utf-8", errors="replace")
        if "/blob/main/locale/zh_CN/" in txt:
            bad_legacy_po += 1
        if "Traceback (most recent call last):" in txt and "ModuleNotFoundError:" in txt:
            bad_traceback += 1
        if "https:/docs.zephyrproject.org/" in txt:
            bad_url += 1
        if "The API overview was skipped in this build." in txt:
            bad_placeholder += 1
        if "dark-mode-toggle.min.mjs" in txt:
            bad_mjs += 1

    if bad_legacy_po:
        errors.append(f"Found {bad_legacy_po} HTML file(s) with legacy locale/zh_CN/ GitHub links.")
    if bad_traceback:
        errors.append(f"Found {bad_traceback} HTML file(s) containing Python ModuleNotFoundError tracebacks.")
    if bad_url:
        errors.append(f"Found {bad_url} HTML file(s) with malformed 'https:/docs.zephyrproject.org/' URLs.")
    if bad_placeholder:
        errors.append(f"Found {bad_placeholder} HTML file(s) with untranslated English API overview placeholder.")
    if bad_mjs:
        errors.append(f"Found {bad_mjs} HTML file(s) still referencing dark-mode-toggle.min.mjs.")
    if enable_pagefind and not (version_out / "_pagefind" / "pagefind-ui.js").is_file():
        errors.append("Pagefind UI bundle (_pagefind/pagefind-ui.js) missing.")

    if errors:
        raise RuntimeError(f"HTML quality gate failed for v{version}:\n  - " + "\n  - ".join(errors))
    print(f"HTML quality gate PASSED for v{version}: 0 legacy links, 0 tracebacks, 0 malformed URLs.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
