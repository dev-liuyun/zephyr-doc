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
import re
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


def run(
    cmd: list[str],
    cwd: Path | None = None,
    env: dict | None = None,
    check: bool = True,
    timeout: int | None = None,
) -> int:
    print(f"+ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdin=subprocess.DEVNULL,
        check=check,
        timeout=timeout,
    )
    return proc.returncode


def dump_latex_diagnostics(latex_dir: Path) -> None:
    log_file = latex_dir / "zephyr.log"
    tex_file = latex_dir / "zephyr.tex"
    if not log_file.is_file():
        return
    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    print("\n--- zephyr.log (last 120 lines) ---", flush=True)
    print("\n".join(log_lines[-120:]), flush=True)

    # Try to locate the last referenced line number in zephyr.tex
    last_line_no = None
    for ln in reversed(log_lines[-300:]):
        m = (
            re.search(r"zephyr\.tex:(\d+):", ln)
            or re.search(r"^l\.(\d+)\b", ln)
            or re.search(r"input line (\d+)", ln)
        )
        if m:
            last_line_no = int(m.group(1))
            break
    if last_line_no and tex_file.is_file():
        tex_lines = tex_file.read_text(encoding="utf-8", errors="replace").splitlines()
        lo = max(0, last_line_no - 25)
        hi = min(len(tex_lines), last_line_no + 35)
        print(f"\n--- zephyr.tex around line {last_line_no} ({lo + 1}..{hi}) ---", flush=True)
        for idx in range(lo, hi):
            marker = ">>>" if idx + 1 == last_line_no else "   "
            print(f"{marker} {idx + 1:6d}: {tex_lines[idx]}", flush=True)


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
    parser.add_argument(
        "--max-size-mib",
        type=float,
        default=24.5,
        help="If >0 and PDF exceeds this size (MiB), optimize with Ghostscript to fit static host limits (e.g. EdgeOne 25 MiB)",
    )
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

    # Run latexmk with halt-on-error + nonstopmode + file-line-error + bounded timeout
    make_env = env.copy()
    make_env["LATEXMKOPTS"] = "-interaction=nonstopmode -halt-on-error -file-line-error -no-shell-escape"
    timed_out = False
    rc = -1
    try:
        rc = run(["make", "all-pdf"], cwd=latex_dir, env=make_env, check=False, timeout=900)
    except subprocess.TimeoutExpired:
        timed_out = True
        print("ERROR: make all-pdf timed out after 900s (possible TeX infinite loop).", flush=True)
    finally:
        log_file = latex_dir / "zephyr.log"
        if log_file.is_file():
            shutil.copy2(log_file, out_dir / f"zephyr-{args.version}-zh.log")

    built_pdf = latex_dir / "zephyr.pdf"
    if timed_out or not built_pdf.is_file() or built_pdf.stat().st_size < 512 * 1024:
        dump_latex_diagnostics(latex_dir)
        raise RuntimeError(
            f"XeLaTeX PDF build failed (exit={rc}, timed_out={timed_out}): "
            f"{built_pdf} missing or too small."
        )

    if rc != 0:
        dump_latex_diagnostics(latex_dir)
        raise RuntimeError(f"make all-pdf failed with exit code {rc}.")

    final_pdf = out_dir / f"zephyr-{args.version}-zh.pdf"
    shutil.copy2(built_pdf, final_pdf)

    max_bytes = int(args.max_size_mib * 1024 * 1024) if args.max_size_mib > 0 else 0
    if max_bytes and final_pdf.stat().st_size > max_bytes:
        gs_bin = shutil.which("gs")
        if gs_bin:
            for preset in ("/ebook", "/screen"):
                cur_mb = final_pdf.stat().st_size / (1024 * 1024)
                print(
                    f"PDF size ({cur_mb:.2f} MiB) exceeds {args.max_size_mib:.1f} MiB; "
                    f"optimizing via Ghostscript ({preset})...",
                    flush=True,
                )
                opt_pdf = out_dir / f".zephyr-{args.version}-zh.opt.pdf"
                gs_rc = run(
                    [
                        gs_bin,
                        "-sDEVICE=pdfwrite",
                        "-dCompatibilityLevel=1.5",
                        f"-dPDFSETTINGS={preset}",
                        "-dNOPAUSE",
                        "-dQUIET",
                        "-dBATCH",
                        f"-sOutputFile={opt_pdf}",
                        str(final_pdf),
                    ],
                    check=False,
                )
                if gs_rc == 0 and opt_pdf.is_file() and opt_pdf.stat().st_size > 512 * 1024:
                    if opt_pdf.stat().st_size < final_pdf.stat().st_size:
                        shutil.move(str(opt_pdf), str(final_pdf))
                    else:
                        opt_pdf.unlink(missing_ok=True)
                    if final_pdf.stat().st_size <= max_bytes:
                        break
                else:
                    opt_pdf.unlink(missing_ok=True)
        else:
            print(
                f"WARNING: PDF ({final_pdf.stat().st_size / (1024 * 1024):.2f} MiB) exceeds "
                f"{args.max_size_mib:.1f} MiB, but Ghostscript (gs) is not installed.",
                flush=True,
            )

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
