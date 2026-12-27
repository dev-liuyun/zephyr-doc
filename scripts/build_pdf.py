#!/usr/bin/env python3
"""
Build Zephyr Chinese PDF documentation using Sphinx LaTeX builder + XeLaTeX +
xeCJK + Noto CJK fonts (configured via overlay/conf_zh_override.py).

Intended to run on Linux (GitHub Actions or WSL).
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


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
        req = urllib.request.Request(url, headers={"User-Agent": "zephyr-zh-pdf-builder/1.0"})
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


def run_with_idle_watchdog(
    cmd: list[str],
    cwd: Path,
    env: dict,
    idle_timeout: int = 120,
    total_timeout: int = 900,
) -> tuple[int, bool, str, int | None]:
    """Run a command while streaming output and aborting if silent for idle_timeout seconds."""
    print(f"+ {' '.join(cmd)}", flush=True)
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    assert proc.stdout is not None
    fd = proc.stdout.fileno()
    os.set_blocking(fd, False)

    start_ts = time.monotonic()
    last_out_ts = start_ts
    tail_buf = ""
    last_line_no: int | None = None
    timed_out = False
    reason = ""

    def _kill_group() -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    try:
        while True:
            now = time.monotonic()
            if now - total_timeout > start_ts:
                timed_out = True
                reason = f"total timeout ({total_timeout}s)"
                _kill_group()
                break
            if now - last_out_ts > idle_timeout:
                timed_out = True
                reason = f"no output for {idle_timeout}s (likely TeX infinite loop)"
                _kill_group()
                break

            ready, _, _ = select.select([fd], [], [], 1.0)
            if ready:
                try:
                    chunk = os.read(fd, 8192)
                except BlockingIOError:
                    chunk = b""
                if chunk:
                    last_out_ts = time.monotonic()
                    text = chunk.decode("utf-8", errors="replace")
                    sys.stdout.write(text)
                    sys.stdout.flush()
                    tail_buf = (tail_buf + text)[-16384:]
                    for m in re.finditer(
                        r"(?:zephyr\.tex:(\d+):|^l\.(\d+)\b|input line (\d+)|lines (\d+)--(\d+))",
                        text,
                        flags=re.MULTILINE,
                    ):
                        nums = [int(g) for g in m.groups() if g]
                        if nums:
                            last_line_no = max(nums)
                else:
                    # EOF
                    break
            elif proc.poll() is not None:
                break
    finally:
        try:
            proc.wait(timeout=10)
        except Exception:
            _kill_group()
            proc.wait(timeout=5)

    return proc.returncode if not timed_out else -1, timed_out, reason, last_line_no


def _probe_xelatex_text(
    latex_dir: Path,
    env: dict,
    tex_text: str,
    probe_name: str = "_probe_hang",
    timeout_s: int = 35,
    no_pdf: bool = True,
) -> tuple[bool, int, str]:
    """Run a single xelatex pass on tex_text. Returns (timed_out, rc, tail_stdout)."""
    probe_tex = latex_dir / f"{probe_name}.tex"
    probe_tex.write_text(tex_text, encoding="utf-8")
    for ext in (".aux", ".toc", ".out", ".idx", ".log", ".xdv", ".pdf"):
        (latex_dir / f"{probe_name}{ext}").unlink(missing_ok=True)

    cmd = [
        "xelatex",
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-file-line-error",
        "-no-shell-escape",
    ]
    if no_pdf:
        cmd.append("-no-pdf")
    cmd.append(probe_tex.name)

    proc = subprocess.Popen(
        cmd,
        cwd=str(latex_dir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=timeout_s)
        return False, proc.returncode, out.decode("utf-8", errors="replace")[-3000:]
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            proc.kill()
        out_b = exc.output or b""
        try:
            rem, _ = proc.communicate(timeout=5)
            out_b += rem or b""
        except Exception:
            pass
        return True, -1, out_b.decode("utf-8", errors="replace")[-3000:]


def diagnose_tex_hang(latex_dir: Path, env: dict, hint_line: int | None) -> None:
    tex_file = latex_dir / "zephyr.tex"
    if not tex_file.is_file():
        return
    tex_lines = tex_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    n_lines = len(tex_lines)
    print(f"\n=== TeX Hang Diagnostics (total lines={n_lines}, hint_line={hint_line}) ===", flush=True)

    latexmkrc = latex_dir / "latexmkrc"
    if latexmkrc.is_file():
        print("--- latexmkrc ---\n" + latexmkrc.read_text(encoding="utf-8", errors="replace"), flush=True)

    # First check if -no-pdf reproduces the hang (separates xelatex vs xdvipdfmx)
    base_hi = min(n_lines, (hint_line or 27600) + 250)
    probe_text = "".join(tex_lines[:base_hi]) + "\n\\makeatletter\\@@end\n"
    t0 = time.monotonic()
    hung_nopdf, rc_nopdf, out_nopdf = _probe_xelatex_text(
        latex_dir, env, probe_text, "_probe_nopdf", timeout_s=35, no_pdf=True
    )
    print(
        f"[probe -no-pdf @ line {base_hi}] hung={hung_nopdf} rc={rc_nopdf} dt={time.monotonic()-t0:.1f}s",
        flush=True,
    )
    if not hung_nopdf:
        # Try wider cutoff or full file
        for cand in (min(n_lines, base_hi + 1000), n_lines):
            t0 = time.monotonic()
            cand_text = "".join(tex_lines[:cand]) + ("\n\\makeatletter\\@@end\n" if cand < n_lines else "")
            hung_nopdf, rc_nopdf, out_nopdf = _probe_xelatex_text(
                latex_dir, env, cand_text, "_probe_nopdf", timeout_s=45, no_pdf=True
            )
            print(
                f"[probe -no-pdf @ line {cand}] hung={hung_nopdf} rc={rc_nopdf} dt={time.monotonic()-t0:.1f}s",
                flush=True,
            )
            if hung_nopdf:
                base_hi = cand
                break

    if not hung_nopdf:
        print("NOTE: -no-pdf did NOT hang! Checking with PDF output (xdvipdfmx)...", flush=True)
        print("Last -no-pdf output:\n" + out_nopdf[-1500:], flush=True)
        return

    # Find lower bound that finishes cleanly
    lo = max(1, (hint_line or 27600) - 50)
    lo_text = "".join(tex_lines[:lo]) + "\n\\makeatletter\\@@end\n"
    hung_lo, rc_lo, _ = _probe_xelatex_text(latex_dir, env, lo_text, "_probe_lo", timeout_s=35, no_pdf=True)
    if hung_lo:
        lo = 1

    hi = base_hi
    print(f"Binary searching hang line in ({lo}, {hi}]...", flush=True)
    steps = 0
    while hi - lo > 1 and steps < 14:
        steps += 1
        mid = (lo + hi) // 2
        mid_text = "".join(tex_lines[:mid]) + "\n\\makeatletter\\@@end\n"
        t0 = time.monotonic()
        hung_mid, rc_mid, _ = _probe_xelatex_text(
            latex_dir, env, mid_text, "_probe_mid", timeout_s=30, no_pdf=True
        )
        print(
            f"  step {steps:2d}: mid={mid} hung={hung_mid} rc={rc_mid} dt={time.monotonic()-t0:.1f}s",
            flush=True,
        )
        if hung_mid:
            hi = mid
        else:
            lo = mid

    print(f"\n>>> EXACT HANG LINE: {hi} (passes at {lo}, hangs at {hi}) <<<", flush=True)
    ctx_lo = max(0, hi - 45)
    ctx_hi = min(n_lines, hi + 45)
    print(f"--- zephyr.tex lines {ctx_lo + 1}..{ctx_hi} ---", flush=True)
    for idx in range(ctx_lo, ctx_hi):
        mark = ">>>" if (idx + 1 == hi) else "   "
        print(f"{mark} {idx + 1:6d}: {tex_lines[idx].rstrip()}", flush=True)

    # Short bounded macro trace right before the hang line (avoid injecting inside sphinxVerbatim)
    trace_pos = max(0, hi - 3)
    in_verb = False
    last_verb_start = None
    for idx in range(trace_pos):
        ln = tex_lines[idx]
        if "\\begin{sphinxVerbatim}" in ln:
            in_verb = True
            last_verb_start = idx
        elif "\\end{sphinxVerbatim}" in ln:
            in_verb = False
    if in_verb and last_verb_start is not None:
        trace_pos = last_verb_start
    trace_lines = (
        tex_lines[:trace_pos]
        + ["\\tracingmacros=1\\tracingonline=1\n"]
        + tex_lines[trace_pos : min(n_lines, hi + 5)]
        + ["\n\\makeatletter\\@@end\n"]
    )
    print(f"\n--- Macro trace starting at line {trace_pos + 1} (bounded 2 MiB / 20s) ---", flush=True)
    trace_tex = latex_dir / "_probe_trace.tex"
    trace_tex.write_text("".join(trace_lines), encoding="utf-8")
    tproc = subprocess.Popen(
        [
            "xelatex",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-no-shell-escape",
            "-no-pdf",
            trace_tex.name,
        ],
        cwd=str(latex_dir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    assert tproc.stdout is not None
    tfd = tproc.stdout.fileno()
    os.set_blocking(tfd, False)
    chunks: list[bytes] = []
    total_bytes = 0
    t_deadline = time.monotonic() + 25.0
    max_trace_bytes = 2 * 1024 * 1024
    try:
        while time.monotonic() < t_deadline and total_bytes < max_trace_bytes:
            rdy, _, _ = select.select([tfd], [], [], 0.5)
            if rdy:
                try:
                    c = os.read(tfd, 16384)
                except BlockingIOError:
                    c = b""
                if not c:
                    break
                chunks.append(c)
                total_bytes += len(c)
            elif tproc.poll() is not None:
                break
    finally:
        try:
            os.killpg(tproc.pid, signal.SIGKILL)
        except Exception:
            try:
                tproc.kill()
            except Exception:
                pass
        try:
            tproc.wait(timeout=5)
        except Exception:
            pass
    ttext = b"".join(chunks).decode("utf-8", errors="replace").splitlines()
    t_start = 0
    for i, ln in enumerate(ttext):
        if "->" in ln and i > 20:
            t_start = max(0, i - 5)
            break
    print(f"Trace captured {total_bytes} bytes ({len(ttext)} lines):", flush=True)
    for ln in ttext[t_start : t_start + 80]:
        print("  T1| " + ln, flush=True)
    print("  ...", flush=True)
    for ln in ttext[-100:]:
        print("  T2| " + ln, flush=True)

    # Quick A/B workaround probes on the hanging prefix
    cut_end = min(n_lines, hi + 40)
    base_prefix = "".join(tex_lines[:cut_end]) + "\n\\makeatletter\\@@end\n"
    variants = [
        ("remove_sloppy", base_prefix.replace("\\sloppy\n", "").replace("\\emergencystretch=3em\n", "")),
        ("verbatimwithframe_true", base_prefix.replace("verbatimwithframe=false", "verbatimwithframe=true")),
        ("remove_background", base_prefix.replace("\\usepackage[some]{background}", "% no background")),
        ("remove_xeCJKVerbAddon", base_prefix.replace(",formatcom=\\xeCJKVerbAddon", "")),
        ("remove_CJKspace", base_prefix.replace("\\xeCJKsetup{CJKspace=true}", "")),
    ]
    print("\n--- Quick A/B Workaround Probes ---", flush=True)
    for name, vtext in variants:
        if vtext == base_prefix:
            print(f"  [{name}] skipped (pattern not present)", flush=True)
            continue
        t0 = time.monotonic()
        vhung, vrc, _ = _probe_xelatex_text(
            latex_dir, env, vtext, f"_probe_{name}", timeout_s=30, no_pdf=True
        )
        print(f"  [{name}] hung={vhung} rc={vrc} dt={time.monotonic()-t0:.1f}s", flush=True)


def dump_latex_diagnostics(latex_dir: Path, hint_line: int | None = None) -> None:
    log_file = latex_dir / "zephyr.log"
    tex_file = latex_dir / "zephyr.tex"
    if not log_file.is_file():
        return
    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    print("\n--- zephyr.log (last 120 lines) ---", flush=True)
    print("\n".join(log_lines[-120:]), flush=True)

    # Try to locate the last referenced line number in zephyr.tex
    last_line_no = hint_line
    if not last_line_no:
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


def fix_sphinxurl_hyphens(tex_file: Path) -> None:
    """Fix upstream Sphinx parsed-literal bug where '-' inside \\sphinxurl{...} /
    \\sphinxnolinkurl{...} is active inside \\begin{sphinxalltt} (expanding to raw
    '\\unhbox\\voidb@x...' tokens) or emitted as \\sphinxhyphen{}."""
    text = tex_file.read_text(encoding="utf-8", errors="replace")
    fixed_urls = 0
    url_re = re.compile(
        r"(\\sphinx(?:nolink|link)?url)\{((?:\\sphinxhyphen\{\}|\\-|[^{}])+)\}"
    )

    def _clean_general(m: re.Match) -> str:
        nonlocal fixed_urls
        body = m.group(2)
        cleaned = body.replace(r"\sphinxhyphen{}", "-").replace(r"\-", "-")
        if cleaned != body:
            fixed_urls += 1
        return f"{m.group(1)}{{{cleaned}}}"

    def _format_alltt_url(s: str) -> str:
        # Inside sphinxalltt, emit plain monospace text matching Sphinx's own token
        # style (\sphinxhyphen{} for '-') so neither url.sty nor hyperref collides with
        # alltt/xeCJK active characters (which otherwise leak \unhbox\voidb@x or fail
        # with "Argument of \TU\. has an extra }").
        s = s.replace(r"\sphinxhyphen{}", "-").replace(r"\-", "-")
        s = s.replace("-", r"\sphinxhyphen{}")
        return s

    href_nolink_re = re.compile(
        r"\\sphinxhref\{([^{}]+)\}\{\\sphinxnolinkurl\{((?:\\sphinxhyphen\{\}|\\-|[^{}])+)\}\}"
    )

    def _clean_alltt_block(block_match: re.Match) -> str:
        nonlocal fixed_urls
        block = block_match.group(0)

        def _replace_href_nolink(m: re.Match) -> str:
            nonlocal fixed_urls
            fixed_urls += 1
            return _format_alltt_url(m.group(2))

        def _replace_in_alltt(m: re.Match) -> str:
            nonlocal fixed_urls
            fixed_urls += 1
            return _format_alltt_url(m.group(2))

        block = href_nolink_re.sub(_replace_href_nolink, block)
        return url_re.sub(_replace_in_alltt, block)

    new_text = re.sub(
        r"\\begin\{sphinxalltt\}[\s\S]*?\\end\{sphinxalltt\}",
        _clean_alltt_block,
        text,
    )
    new_text = url_re.sub(_clean_general, new_text)
    if fixed_urls:
        tex_file.write_text(new_text, encoding="utf-8")
        print(f"Fixed {fixed_urls} \\sphinxurl occurrence(s) in {tex_file.name}.", flush=True)


def include_security_citations_for_pdf(doc_dir: Path) -> None:
    """Include orphan security/security-citations.rst in PDF toctree so Sphinx LaTeX emits
    \\bibitem entries instead of leaving 26 broken [?] citations in Chapter 9."""
    cit_rst = doc_dir / "security" / "security-citations.rst"
    sec_idx = doc_dir / "security" / "index.rst"
    if not (cit_rst.is_file() and sec_idx.is_file()):
        return
    cit_txt = cit_rst.read_text(encoding="utf-8")
    if cit_txt.startswith(":orphan:\n"):
        cit_rst.write_text(cit_txt[len(":orphan:\n") :].lstrip("\n"), encoding="utf-8")
    idx_txt = sec_idx.read_text(encoding="utf-8")
    if "security-citations" not in idx_txt:
        idx_txt = idx_txt.rstrip() + "\n   security-citations.rst\n"
        sec_idx.write_text(idx_txt, encoding="utf-8")
        print("Included security/security-citations.rst in security/index.rst for PDF citations.", flush=True)


def wrap_cortex_m_wide_table(doc_dir: Path) -> None:
    """Wrap the mega-wide Arm Cortex-M feature matrix grid table in landscape + scaled columns
    so all Cortex-M0..M85 columns render cleanly inside A4 PDF instead of clipping 822pt off-page."""
    rst_path = doc_dir / "hardware" / "arch" / "arm_cortex_m.rst"
    if not rst_path.is_file():
        return
    lines = rst_path.read_text(encoding="utf-8").splitlines(keepends=True)
    # Locate the "Key supported features" heading and the grid table immediately following it
    sec_idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == "Key supported features":
            sec_idx = i
            break
    if sec_idx is None:
        return
    # Idempotency guard in case build_pdf.py is re-run against an existing checkout
    if any(r"\begin{landscape}" in ln for ln in lines[max(0, sec_idx) : min(len(lines), sec_idx + 20)]):
        return
    tbl_start = None
    for i in range(sec_idx + 1, min(len(lines), sec_idx + 30)):
        if re.match(r"^\+[-+]+\+\s*$", lines[i]):
            tbl_start = i
            break
    if tbl_start is None:
        return
    tbl_end = tbl_start
    for i in range(tbl_start, len(lines)):
        if lines[i].startswith(("+", "|")):
            tbl_end = i
        elif lines[i].strip() == "":
            break
        else:
            break
    n_cols = lines[tbl_start].count("+") - 1
    if n_cols < 8:
        return
    # Build proportional ragged-right \X column spec summing to 100 (col 0 = 20%, rest shared equally)
    first_w = 20
    rem = 100 - first_w
    other_cols = n_cols - 1
    base_w, extra = divmod(rem, other_cols)
    widths = [first_w] + [base_w + (1 if k < extra else 0) for k in range(other_cols)]
    colspec = "|" + "|".join(f">{{\\raggedright\\arraybackslash}}\\X{{{w}}}{{100}}" for w in widths) + "|"
    prefix_block = (
        "\n.. raw:: latex\n\n"
        "   \\begin{landscape}\\begingroup\\scriptsize\\setlength{\\tabcolsep}{2.5pt}\n\n"
        f".. tabularcolumns:: {colspec}\n\n"
    )
    suffix_block = (
        "\n.. raw:: latex\n\n"
        "   \\endgroup\\end{landscape}\n\n"
    )
    new_lines = lines[:tbl_start] + [prefix_block] + lines[tbl_start : tbl_end + 1] + [suffix_block] + lines[tbl_end + 1 :]
    rst_path.write_text("".join(new_lines), encoding="utf-8")
    print(f"Wrapped {n_cols}-column Arm Cortex-M feature table in landscape ({colspec}).", flush=True)


def inject_pdf_english_links(tex_file: Path, upstream_base: str) -> None:
    """Emit e-TeX \\ZephyrSetEnUrl{url} marks at every source document boundary
    (\\label{\\detokenize{<docname>::doc}}) so every body page running header shows
    a 1-click '英文原版 ↗' link, and emit \\ZephyrSetChapterEnUrl{url} right before
    \\chapter{...} so headerless chapter-opening pages display '英文原版 ↗' flush-right
    on the same baseline as '第 X 章' with zero vertical rhythm change."""
    base = upstream_base.rstrip("/")
    doc_label_re = re.compile(r"\\label\{\\detokenize\{([A-Za-z0-9_./-]+)::doc\}\}")
    lines = tex_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    skip_docs = {"index-tex", "security/security-citations", "build/dts/api/bindings"}

    # Pre-scan \chapter{...} lines to pair each chapter with its upcoming ::doc docname
    chapter_url_by_line: dict[int, str] = {}
    in_verb_scan = False
    for idx, ln in enumerate(lines):
        if "\\begin{sphinxVerbatim}" in ln or "\\begin{sphinxalltt}" in ln:
            in_verb_scan = True
        if not in_verb_scan and ln.lstrip().startswith("\\chapter{"):
            for look in range(idx, min(len(lines), idx + 5)):
                if look > idx and lines[look].lstrip().startswith(("\\chapter{", "\\section{")):
                    break
                m = doc_label_re.search(lines[look])
                if m:
                    docname = m.group(1)
                    if docname not in skip_docs and not docname.startswith("index-tex"):
                        chapter_url_by_line[idx] = f"{base}/{docname}.html"
                    break
        if "\\end{sphinxVerbatim}" in ln or "\\end{sphinxalltt}" in ln:
            in_verb_scan = False

    out: list[str] = []
    seen_docs: set[str] = set()
    marked_docs = 0
    in_verbatim = False

    for idx, ln in enumerate(lines):
        if "\\begin{sphinxVerbatim}" in ln or "\\begin{sphinxalltt}" in ln:
            in_verbatim = True

        if idx in chapter_url_by_line:
            out.append(f"\\ZephyrSetChapterEnUrl{{{chapter_url_by_line[idx]}}}\n")

        if in_verbatim:
            out.append(ln)
            if "\\end{sphinxVerbatim}" in ln or "\\end{sphinxalltt}" in ln:
                in_verbatim = False
            continue
        if "\\begin{sphinxthebibliography}" in ln:
            out.append(ln)
            out.append("\\ZephyrClearEnUrl\n")
            continue
        m = doc_label_re.search(ln)
        if not m:
            out.append(ln)
            continue
        docname = m.group(1)
        if docname in seen_docs or docname in skip_docs or docname.startswith("index-tex"):
            out.append(ln)
            continue
        seen_docs.add(docname)
        url = f"{base}/{docname}.html"
        inject_cmd = f"\\ZephyrSetEnUrl{{{url}}}\\ZephyrSetChapterEnUrl{{}}"
        # Insert right after ::doc \label{...} and BEFORE any trailing \begin{description}/etc. on the same line
        insert_pos = m.end()
        tail = ln[insert_pos:]
        if tail.strip():
            out.append(ln[:insert_pos] + f"\n{inject_cmd}\n" + tail.lstrip())
        else:
            out.append(ln)
            out.append(f"{inject_cmd}\n")
        marked_docs += 1

    if marked_docs:
        tex_file.write_text("".join(out), encoding="utf-8")
        print(
            f"Injected {marked_docs} running-header English URL marks "
            f"(+ {len(chapter_url_by_line)} chapter-line links) into {tex_file.name}.",
            flush=True,
        )


def verify_built_pdf(final_pdf: Path, log_file: Path, version: str) -> dict[str, int]:
    """Hard post-build quality gate verifying zero missing chars, zero LaTeX errors,
    zero undefined citations/references, single-page Preface integrity, and zero macro leaks."""
    errors: list[str] = []
    stats: dict[str, int] = {
        "missing_chars": 0,
        "latex_errors": 0,
        "undefined_citations": 0,
        "undefined_refs": 0,
        "overfull_hbox_gt50": 0,
        "overfull_vbox_gt50": 0,
    }

    if not log_file.is_file():
        errors.append(f"Expected XeLaTeX log file missing: {log_file}")
    else:
        log_txt = log_file.read_text(encoding="utf-8", errors="replace")
        missing_chars = re.findall(r"^Missing character:.*$", log_txt, flags=re.MULTILINE)
        latex_errs = re.findall(r"^! .*$", log_txt, flags=re.MULTILINE)
        undef_cits = re.findall(r"LaTeX Warning: Citation `[^']+' .* undefined", log_txt)
        undef_refs = re.findall(r"LaTeX Warning: (?:Hyper )?[Rr]eference `[^']+' .* undefined", log_txt)
        hbox_vals = [float(x) for x in re.findall(r"Overfull \\hbox \(([0-9.]+)pt too wide\)", log_txt)]
        vbox_vals = [float(x) for x in re.findall(r"Overfull \\vbox \(([0-9.]+)pt too high\)", log_txt)]

        stats["missing_chars"] = len(missing_chars)
        stats["latex_errors"] = len(latex_errs)
        stats["undefined_citations"] = len(undef_cits)
        stats["undefined_refs"] = len(undef_refs)
        stats["overfull_hbox_gt50"] = sum(1 for v in hbox_vals if v > 50.0)
        stats["overfull_vbox_gt50"] = sum(1 for v in vbox_vals if v > 50.0)

        if missing_chars:
            errors.append(f"Found {len(missing_chars)} Missing character warning(s), e.g.: {missing_chars[0]}")
        if latex_errs:
            errors.append(f"Found {len(latex_errs)} LaTeX error line(s), e.g.: {latex_errs[0]}")
        if undef_cits:
            errors.append(f"Found {len(undef_cits)} undefined citation(s), e.g.: {undef_cits[0]}")
        if undef_refs:
            errors.append(f"Found {len(undef_refs)} undefined reference(s), e.g.: {undef_refs[0]}")

    pdftotext_bin = shutil.which("pdftotext")
    if not pdftotext_bin:
        errors.append("Required pdftotext binary not found in PATH for PDF content verification.")
    else:
        p2 = subprocess.run(
            [pdftotext_bin, "-f", "2", "-l", "2", str(final_pdf), "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        if p2.returncode != 0:
            errors.append(f"pdftotext failed on Page 2 (rc={p2.returncode}).")
        p2_txt = p2.stdout or ""
        if "译者序" not in p2_txt or "工程师流云" not in p2_txt:
            errors.append(
                "Single-page Preface check failed on Page 2 (expected both '译者序' and '工程师流云' on Page 2)."
            )
        p_full = subprocess.run(
            [pdftotext_bin, str(final_pdf), "-"],
            capture_output=True,
            text=True,
            check=False,
        )
        if p_full.returncode != 0:
            errors.append(f"pdftotext failed on full PDF (rc={p_full.returncode}).")
        full_txt = p_full.stdout or ""
        if r"\unhbox\voidb@x" in full_txt:
            errors.append("Detected raw TeX macro leak '\\unhbox\\voidb@x' inside PDF!")
        if "Traceback (most recent call last):" in full_txt and "ModuleNotFoundError:" in full_txt:
            errors.append("Detected Python ModuleNotFoundError traceback rendered inside PDF!")
        if "The API overview was skipped in this build." in full_txt:
            errors.append("Detected untranslated English placeholder 'The API overview was skipped in this build.'")

    if errors:
        raise RuntimeError(f"PDF quality gate failed for v{version}:\n  - " + "\n  - ".join(errors))
    print(
        f"PDF quality gate PASSED for v{version}: 0 missing chars, 0 LaTeX errors, "
        f"0 undef refs/cits, single-page Preface OK, 0 macro leaks "
        f"(hbox>50pt={stats['overfull_hbox_gt50']}, vbox>50pt={stats['overfull_vbox_gt50']}).",
        flush=True,
    )
    return stats


def wrap_oversized_tex_lines(tex_file: Path, threshold: int = 40_000) -> None:
    """Break mega-long generated TeX lines (e.g. DT_TURBO_MODE dummy bindings labels)
    using '%\\n' so XeLaTeX never exceeds TeX's input buf_size."""
    lines = tex_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    wrapped_count = 0
    max_before = 0
    max_after = 0
    new_lines: list[str] = []
    for ln in lines:
        b_len = len(ln.encode("utf-8"))
        if b_len > max_before:
            max_before = b_len
        if b_len > threshold:
            broken = re.sub(
                r"(?<!^)(\\(?:label|index)\{|\\phantomsection\b)",
                r"%\n\1",
                ln,
            )
            if broken != ln:
                wrapped_count += 1
                ln = broken
        for sub in ln.splitlines(keepends=True):
            sub_len = len(sub.encode("utf-8"))
            if sub_len > max_after:
                max_after = sub_len
            new_lines.append(sub)
    if wrapped_count:
        tex_file.write_text("".join(new_lines), encoding="utf-8")
        print(
            f"Wrapped {wrapped_count} oversized TeX line(s) in {tex_file.name} "
            f"(max line bytes: {max_before} -> {max_after}).",
            flush=True,
        )


def install_zh_index_sanitizer(latex_dir: Path) -> None:
    """Wrap makeindex in latexmkrc so invalid single-byte UTF-8 group headings
    emitted by ASCII makeindex (e.g. '\\bigletter \\xe7') are merged into a
    single valid UTF-8 '中文条目' group heading."""
    helper = latex_dir / "fix_zh_index.py"
    helper.write_text(
        r'''#!/usr/bin/env python3
"""Sanitize ASCII makeindex UTF-8 lead-byte headings in Sphinx .ind files."""

import re
import sys
from pathlib import Path

ZH_GROUP_BYTES = "中文条目".encode("utf-8")
BIGLETTER_RE = re.compile(rb"^([ \t]*\\bigletter[ \t]+)(.+?)(\r?\n?)$")
STYLEGROUP_RE = re.compile(rb"^([ \t]*\\sphinxstyleindexlettergroup\{)(.*?)(\}[ \t]*)(\r?\n?)$")


def is_corrupt_or_non_ascii_heading(payload: bytes) -> bool:
    stripped = payload.strip()
    if stripped.startswith(b"{") and stripped.endswith(b"}"):
        stripped = stripped[1:-1].strip()
    if not stripped:
        return False
    # Valid ASCII headings (A-Z, Symbols, Numbers, \sphinxsymbolsname, etc.) stay untouched
    if all(b < 0x80 for b in stripped):
        return False
    return True


def sanitize_ind_bytes(data: bytes) -> bytes:
    lines = data.splitlines(keepends=True)
    out: list[bytes] = []
    emitted_zh = False

    def drop_trailing_indexspace() -> None:
        # Remove whitespace + lone \indexspace immediately preceding a merged duplicate ZH group
        idx = len(out) - 1
        while idx >= 0 and out[idx].strip() == b"":
            idx -= 1
        if idx >= 0 and out[idx].strip() == b"\\indexspace":
            del out[idx:]

    for line in lines:
        if b"\\begin{sphinxtheindex}" in line:
            out.append(line)
            out.append(b"\\ZephyrClearEnUrl\n")
            continue
        m_big = BIGLETTER_RE.match(line)
        if m_big and is_corrupt_or_non_ascii_heading(m_big.group(2)):
            if not emitted_zh:
                out.append(m_big.group(1) + b"{" + ZH_GROUP_BYTES + b"}" + m_big.group(3))
                emitted_zh = True
            else:
                drop_trailing_indexspace()
            continue

        m_grp = STYLEGROUP_RE.match(line)
        if m_grp and is_corrupt_or_non_ascii_heading(m_grp.group(2)):
            if not emitted_zh:
                out.append(m_grp.group(1) + ZH_GROUP_BYTES + m_grp.group(3) + m_grp.group(4))
                emitted_zh = True
            else:
                drop_trailing_indexspace()
            continue

        out.append(line)

    return b"".join(out)


def main() -> None:
    if len(sys.argv) < 2:
        return
    ind_path = Path(sys.argv[1])
    if not ind_path.is_file():
        return
    raw = ind_path.read_bytes()
    cleaned = sanitize_ind_bytes(raw)
    if cleaned != raw:
        ind_path.write_bytes(cleaned)


if __name__ == "__main__":
    main()
''',
        encoding="utf-8",
    )

    latexmkrc = latex_dir / "latexmkrc"
    marker = "# --- ZEPHYR_ZH_INDEX_FIX ---"
    existing = latexmkrc.read_text(encoding="utf-8") if latexmkrc.is_file() else ""
    if marker not in existing:
        patch = (
            f"\n{marker}\n"
            "$makeindex = 'makeindex -s python.ist %O -o %D %S && python3 fix_zh_index.py %D';\n"
        )
        latexmkrc.write_text(existing + patch, encoding="utf-8")
        print("Installed UTF-8 index sanitizer hook into latexmkrc.", flush=True)


def optimize_diagram_pdfs(latex_dir: Path, min_bytes: int = 30 * 1024) -> None:
    """Convert embedded fonts inside Sphinx-generated diagram PDFs (rsvg-convert / dot)
    to pure vector outlines via Ghostscript -dNoOutputFonts.

    Eliminates Cairo's repeated CFF CJK font embedding (up to ~890 KiB per SVG/Graphviz PDF)
    while preserving 100% vector crispness and avoiding lossy raster downsampling on zephyr.pdf.
    """
    gs_bin = shutil.which("gs")
    if not gs_bin:
        print("WARNING: Ghostscript (gs) not found; skipping diagram PDF font outlining.", flush=True)
        return

    skip_names = {"zephyr.pdf", "logo-latex.pdf"}
    optimized = 0
    saved_bytes = 0
    for pdf_path in sorted(latex_dir.rglob("*.pdf")):
        if pdf_path.name in skip_names or pdf_path.name.startswith("."):
            continue
        orig_size = pdf_path.stat().st_size
        if orig_size < min_bytes:
            continue
        opt_path = pdf_path.with_suffix(".opt.pdf")
        try:
            res = subprocess.run(
                [
                    gs_bin,
                    "-sDEVICE=pdfwrite",
                    "-dNoOutputFonts",
                    "-dNOPAUSE",
                    "-dBATCH",
                    "-dQUIET",
                    f"-sOutputFile={opt_path}",
                    str(pdf_path),
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            print(f"WARNING: Ghostscript -dNoOutputFonts timed out on {pdf_path.name}; keeping original.", flush=True)
            opt_path.unlink(missing_ok=True)
            continue
        if res.returncode == 0 and opt_path.is_file():
            new_size = opt_path.stat().st_size
            if 512 < new_size < orig_size:
                os.replace(opt_path, pdf_path)
                optimized += 1
                saved_bytes += orig_size - new_size
            else:
                opt_path.unlink(missing_ok=True)
        else:
            if res.returncode != 0:
                print(f"WARNING: Ghostscript failed on {pdf_path.name} (rc={res.returncode}); keeping original.", flush=True)
            opt_path.unlink(missing_ok=True)

    if optimized:
        print(
            f"Outlined fonts in {optimized} diagram PDF(s) via Ghostscript -dNoOutputFonts "
            f"(saved {saved_bytes / (1024 * 1024):.2f} MiB).",
            flush=True,
        )
    remaining = sorted(
        (p.stat().st_size, p.relative_to(latex_dir).as_posix())
        for p in latex_dir.rglob("*.pdf")
        if p.name not in skip_names and not p.name.startswith(".")
    )
    if remaining:
        top_str = ", ".join(f"{name} ({sz / 1024:.0f} KiB)" for sz, name in remaining[-5:][::-1])
        print(f"Top diagram PDFs after outlining: {top_str}", flush=True)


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

    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        raise ValueError(f"Invalid version format (expected X.Y.Z): {args.version!r}")
    ver_parts = tuple(int(p) for p in args.version.split("."))
    is_v4_plus = ver_parts >= (4, 0, 0)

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

    include_security_citations_for_pdf(doc_dir)
    wrap_cortex_m_wide_table(doc_dir)

    # Overlay localized core SVG diagrams into PDF source tree as well (only overwrite existing upstream SVGs)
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
    env["ZEPHYR_ZH_PAGEFIND"] = "0"
    env["ZEPHYR_ZH_COMPACT"] = "1"
    env["ZEPHYR_ZH_PDF"] = "1"
    env["ZEPHYR_ZH_BUILD_DATE"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")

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
        "-DDT_TURBO_MODE=1",
        "-DSPHINXOPTS=-j auto --keep-going -T",
        "-DLATEXMKOPTS=-interaction=nonstopmode -no-shell-escape",
    ]
    if is_v4_plus:
        cmake_args.extend(
            [
                "-DHW_FEATURES_TURBO_MODE=1",
                "-DSPHINXOPTS_EXTRA=-t skip_doxygen -t skip_kconfig",
            ]
        )
    run(cmake_args, cwd=doc_dir, env=env)
    run(["cmake", "--build", str(build_dir), "--target", "latex"], cwd=doc_dir, env=env)

    latex_dir = build_dir / "latex"
    tex_file = latex_dir / "zephyr.tex"
    if not tex_file.is_file():
        raise RuntimeError(f"Expected generated LaTeX file not found: {tex_file}")

    fix_sphinxurl_hyphens(tex_file)
    inject_pdf_english_links(tex_file, upstream_base)
    wrap_oversized_tex_lines(tex_file)
    install_zh_index_sanitizer(latex_dir)
    optimize_diagram_pdfs(latex_dir)

    preface_src = repo_root / "overlay" / "pdf_preface_zh.tex"
    if not preface_src.is_file():
        raise RuntimeError(f"Required PDF preface file not found: {preface_src}")
    shutil.copy2(preface_src, latex_dir / "pdf_preface_zh.inc")
    print("Staged overlay/pdf_preface_zh.tex -> pdf_preface_zh.inc.", flush=True)

    # Run latexmk with halt-on-error + nonstopmode + file-line-error + idle/total watchdog
    make_env = env.copy()
    make_env["LATEXMKOPTS"] = "-interaction=nonstopmode -halt-on-error -file-line-error -no-shell-escape"
    make_env["buf_size"] = "2000000"
    make_env["save_size"] = "200000"
    rc, timed_out, timeout_reason, hint_line = run_with_idle_watchdog(
        ["make", "zephyr.pdf"],
        cwd=latex_dir,
        env=make_env,
        idle_timeout=180,
        total_timeout=1800,
    )
    if timed_out:
        print(f"\nERROR: make all-pdf aborted: {timeout_reason} (last_line={hint_line}).", flush=True)

    log_file = latex_dir / "zephyr.log"
    if log_file.is_file():
        shutil.copy2(log_file, out_dir / f"zephyr-{args.version}-zh.log")

    built_pdf = latex_dir / "zephyr.pdf"
    if timed_out or not built_pdf.is_file() or built_pdf.stat().st_size < 512 * 1024:
        dump_latex_diagnostics(latex_dir, hint_line=hint_line)
        if timed_out:
            diagnose_tex_hang(latex_dir, make_env, hint_line)
        raise RuntimeError(
            f"XeLaTeX PDF build failed (exit={rc}, timed_out={timed_out}): "
            f"{built_pdf} missing or too small."
        )

    if rc != 0:
        dump_latex_diagnostics(latex_dir, hint_line=hint_line)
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
                    f"optimizing from master PDF via Ghostscript ({preset})...",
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
                        str(built_pdf),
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
    quality_stats = verify_built_pdf(final_pdf, log_file, args.version)
    sha_file = out_dir / f"zephyr-{args.version}-zh.pdf.sha256"
    sha_file.write_text(f"{digest}  {final_pdf.name}\n", encoding="utf-8")

    size_mb = final_pdf.stat().st_size / (1024 * 1024)
    edgeone_eligible = final_pdf.stat().st_size < 25 * 1024 * 1024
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
        "edgeone_eligible": edgeone_eligible,
        "pages": pages,
        "sha256": digest,
        "quality": quality_stats,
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
