#!/usr/bin/env python3
"""
Build Zephyr Chinese PDF documentation using Sphinx LaTeX builder + XeLaTeX +
xeCJK + Noto CJK fonts (configured via overlay/conf_zh_override.py).

Intended to run on Linux (GitHub Actions or WSL).
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path


def download_if_missing(url: str, dest: Path) -> Path | None:
    if dest.is_file() and dest.stat().st_size > 0:
        print(f"Using cached upstream file: {dest}", flush=True)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading upstream index: {url} -> {dest}", flush=True)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "zephyr-zh-pdf-builder/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as fp:
            shutil.copyfileobj(resp, fp)
        print(f"Downloaded {dest.name} ({dest.stat().st_size / (1024 * 1024):.2f} MiB)", flush=True)
        return dest
    except Exception as exc:
        print(f"WARNING: failed to download {url}: {exc}", flush=True)
        return None


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None, check: bool = True) -> int:
    print(f"+ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env, check=check)
    return proc.returncode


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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zephyr-dir", required=True, help="Path to cloned Zephyr repo")
    parser.add_argument("--version", default="4.5.0", help="Target stable version, e.g. 4.5.0")
    parser.add_argument("--repo-root", default=".", help="Path to this translation repo")
    parser.add_argument("--out-dir", default="dist-pdf", help="Output directory for generated PDF")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    zephyr_dir = Path(args.zephyr_dir).resolve()
    doc_dir = zephyr_dir / "doc"
    build_dir = doc_dir / f"_build_pdf_zh_{args.version}"
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    inject_override(doc_dir, repo_root)

    # Preserve upstream A-Z glossary ordering instead of Unicode-reordering translated Chinese terms
    glossary_rst = doc_dir / "glossary.rst"
    if glossary_rst.is_file():
        g_txt = glossary_rst.read_text(encoding="utf-8")
        g_txt = g_txt.replace("   :sorted:\n", "")
        glossary_rst.write_text(g_txt, encoding="utf-8")

    versions_cfg = json.loads((repo_root / "versions.json").read_text(encoding="utf-8"))
    upstream_base = f"{versions_cfg.get('upstream_url', 'https://docs.zephyrproject.org').rstrip('/')}/{args.version}"

    env = os.environ.copy()
    env["ZEPHYR_BASE"] = str(zephyr_dir)
    env["ZEPHYR_ZH_REPO"] = str(repo_root)
    env["ZEPHYR_ZH_VERSION"] = args.version
    env["ZEPHYR_ZH_UPSTREAM_BASE"] = upstream_base
    env["ZEPHYR_ZH_PAGEFIND"] = "0"
    env["ZEPHYR_ZH_COMPACT"] = "1"
    env["ZEPHYR_ZH_PDF"] = "1"

    cache_dir = repo_root / ".work" / "upstream_cache" / args.version
    inv_path = download_if_missing(f"{upstream_base}/objects.inv", cache_dir / "objects.inv")
    tag_path = download_if_missing(f"{upstream_base}/doxygen/html/zephyr.tag", cache_dir / "zephyr.tag")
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
        "-DDT_TURBO_MODE=1",
        "-DHW_FEATURES_TURBO_MODE=1",
        "-DSPHINXOPTS=-j auto --keep-going -T",
        "-DSPHINXOPTS_EXTRA=-t skip_doxygen -t skip_kconfig -t skip_external_content",
        "-DLATEXMKOPTS=-interaction=nonstopmode -no-shell-escape",
    ]
    run(cmake_args, cwd=doc_dir, env=env)
    run(["cmake", "--build", str(build_dir), "--target", "latex"], cwd=doc_dir, env=env)

    latex_dir = build_dir / "latex"
    tex_file = latex_dir / "zephyr.tex"
    if not tex_file.is_file():
        raise RuntimeError(f"Expected generated LaTeX file not found: {tex_file}")

    # Run latexmk / make in nonstopmode so minor LaTeX warnings do not abort the full manual
    make_env = env.copy()
    make_env["LATEXMKOPTS"] = "-interaction=nonstopmode -no-shell-escape"
    rc = run(["make", "all-pdf"], cwd=latex_dir, env=make_env, check=False)

    built_pdf = latex_dir / "zephyr.pdf"
    log_file = latex_dir / "zephyr.log"
    if log_file.is_file():
        shutil.copy2(log_file, out_dir / f"zephyr-{args.version}-zh.log")

    if not built_pdf.is_file() or built_pdf.stat().st_size < 512 * 1024:
        if log_file.is_file():
            tail = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
            print("\n--- zephyr.log (last 80 lines) ---", flush=True)
            print("\n".join(tail), flush=True)
        raise RuntimeError(
            f"XeLaTeX PDF build failed (exit={rc}): {built_pdf} missing or too small."
        )

    if rc != 0:
        print(
            f"WARNING: make all-pdf exited with code {rc}, but produced valid PDF "
            f"({built_pdf.stat().st_size / (1024 * 1024):.2f} MiB). Proceeding.",
            flush=True,
        )

    final_pdf = out_dir / f"zephyr-{args.version}-zh.pdf"
    shutil.copy2(built_pdf, final_pdf)

    digest = sha256_file(final_pdf)
    sha_file = out_dir / f"zephyr-{args.version}-zh.pdf.sha256"
    sha_file.write_text(f"{digest}  {final_pdf.name}\n", encoding="utf-8")

    size_mb = final_pdf.stat().st_size / (1024 * 1024)
    pages = "unknown"
    pdfinfo_bin = shutil.which("pdfinfo")
    if pdfinfo_bin:
        res = subprocess.run([pdfinfo_bin, str(final_pdf)], capture_output=True, text=True, check=False)
        for line in res.stdout.splitlines():
            if line.startswith("Pages:"):
                pages = line.split(":", 1)[1].strip()
                break

    meta = {
        "version": args.version,
        "filename": final_pdf.name,
        "size_bytes": final_pdf.stat().st_size,
        "size_mib": round(size_mb, 2),
        "pages": pages,
        "sha256": digest,
    }
    (out_dir / "pdf_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"PDF build complete: {final_pdf.name} | {size_mb:.2f} MiB | pages={pages} | sha256={digest}",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
