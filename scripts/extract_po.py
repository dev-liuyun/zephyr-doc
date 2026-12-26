#!/usr/bin/env python3
"""
Extract Sphinx gettext (.pot) from a Zephyr stable tag and sync filtered
core catalogs into locale/zh_CN/LC_MESSAGES/*.po via sphinx-intl.

Intended to run on Linux (GitHub Actions or WSL).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def parse_version_tuple(version: str) -> tuple[int, int, int]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"Invalid version format (expected X.Y.Z): {version!r}")
    parts = version.split(".")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def resolve_locale_root(repo_root: Path, version: str) -> Path:
    ver_dir = repo_root / "locale" / version
    if ver_dir.is_dir():
        return ver_dir
    if version == "4.5.0":
        return repo_root / "locale"
    return ver_dir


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


def match_scope(
    rel_pot: str,
    include_prefixes: list[str],
    exclude_prefixes: list[str],
    version_tuple: tuple[int, int, int] | None = None,
) -> bool:
    # Normalize "introduction/index.pot" -> check against prefixes
    stem = rel_pot[:-4] if rel_pot.endswith(".pot") else rel_pot

    # Always keep the current version's own release notes & migration guide
    if version_tuple is not None:
        mm = f"{version_tuple[0]}.{version_tuple[1]}"
        if stem in (f"releases/release-notes-{mm}", f"releases/migration-guide-{mm}"):
            return True

    for ex in exclude_prefixes:
        if ex.endswith("/"):
            if rel_pot.startswith(ex) or (stem + "/").startswith(ex):
                return False
        else:
            if stem == ex or stem.startswith(ex):
                return False

    for inc in include_prefixes:
        if inc.endswith("/"):
            if rel_pot.startswith(inc):
                return True
        else:
            if stem == inc:
                return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zephyr-dir", required=True, help="Path to cloned Zephyr repo")
    parser.add_argument("--version", default="4.5.0", help="Target stable version, e.g. 4.5.0")
    parser.add_argument("--repo-root", default=".", help="Path to this translation repo")
    parser.add_argument("--build-dir", default=None, help="CMake build dir inside zephyr/doc")
    args = parser.parse_args()

    ver_tuple = parse_version_tuple(args.version)
    is_v4_plus = ver_tuple >= (4, 0, 0)

    repo_root = Path(args.repo_root).resolve()
    zephyr_dir = Path(args.zephyr_dir).resolve()
    doc_dir = zephyr_dir / "doc"
    build_dir = Path(args.build_dir).resolve() if args.build_dir else (doc_dir / f"_build_gettext_{args.version}")

    scope_cfg = json.loads((repo_root / "config" / "translation_scope.json").read_text(encoding="utf-8"))
    include_prefixes = scope_cfg["include_prefixes"]
    exclude_prefixes = scope_cfg["exclude_prefixes"]

    inject_override(doc_dir, repo_root)

    env = os.environ.copy()
    env["ZEPHYR_BASE"] = str(zephyr_dir)
    env["ZEPHYR_ZH_REPO"] = str(repo_root)
    env["ZEPHYR_ZH_VERSION"] = args.version
    env["ZEPHYR_ZH_INCLUDE_SAMPLES"] = "1"
    env["ZEPHYR_ZH_SKIP_BOARDS"] = "1"
    env["ZEPHYR_ZH_EXTRACT_PO"] = "1"

    # 1. Configure Zephyr doc CMake in fast/minimal mode to prepare DOCS_SRC_DIR
    cmake_cmd = [
        "cmake",
        "-GNinja",
        f"-B{build_dir}",
        f"-S{doc_dir}",
        "-DDOC_TAG=release",
        "-DDT_TURBO_MODE=1",
        "-DSPHINXOPTS=-j auto --keep-going -T",
    ]
    if is_v4_plus:
        cmake_cmd.extend(
            [
                "-DHW_FEATURES_TURBO_MODE=1",
                "-DSPHINXOPTS_EXTRA=-t skip_doxygen -t skip_kconfig",
            ]
        )
    run(cmake_cmd, cwd=doc_dir, env=env)

    # 2. Generate prerequisite src tree (devicetree, plus requirements on 4.x+)
    prereq_targets = ["devicetree", "requirements"] if is_v4_plus else ["devicetree"]
    run(["cmake", "--build", str(build_dir), "--target", *prereq_targets], cwd=doc_dir, env=env)

    docs_src_dir = build_dir / "src"
    if not docs_src_dir.exists():
        # Fallback if Zephyr version builds directly from doc_dir
        docs_src_dir = doc_dir

    pot_dir = build_dir / "gettext_raw"
    doctree_dir = build_dir / "doctrees_gettext"
    if pot_dir.exists():
        shutil.rmtree(pot_dir)

    # 3. Extract .pot via sphinx-build -b gettext (mounts samples/, skips boards/ via conf_zh_override.py)
    sphinx_env = env.copy()
    sphinx_env["OUTPUT_DIR"] = str(pot_dir)
    sphinx_env["DOXYGEN_EXECUTABLE"] = shutil.which("doxygen") or "doxygen"
    sphinx_env["DOT_EXECUTABLE"] = shutil.which("dot") or "dot"
    sphinx_env["DOCS_HTML_DIR"] = str(build_dir / "html")
    if is_v4_plus:
        sphinx_env["DOXY_REQ_INPUT"] = str(build_dir / "requirements" / "dox")

    sphinx_cmd = [
        "sphinx-build",
        "-b",
        "gettext",
        "-c",
        str(doc_dir),
        "-d",
        str(doctree_dir),
        "-t",
        "release",
    ]
    if is_v4_plus:
        sphinx_cmd.extend(["-t", "hw_features_turbo", "-t", "skip_doxygen", "-t", "skip_kconfig"])
    sphinx_cmd.extend(["-j", "auto", "--keep-going", str(docs_src_dir), str(pot_dir)])
    run(sphinx_cmd, cwd=doc_dir, env=sphinx_env)

    # 4. Filter .pot files by translation_scope.json
    filtered_pot_dir = build_dir / "gettext_filtered"
    if filtered_pot_dir.exists():
        shutil.rmtree(filtered_pot_dir)
    filtered_pot_dir.mkdir(parents=True)

    kept = 0
    skipped = 0
    for pot in sorted(pot_dir.rglob("*.pot")):
        rel = pot.relative_to(pot_dir).as_posix()
        if match_scope(rel, include_prefixes, exclude_prefixes, version_tuple=ver_tuple):
            dst = filtered_pot_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pot, dst)
            kept += 1
        else:
            skipped += 1

    print(f"Filtered POT catalogs: kept={kept}, skipped={skipped}", flush=True)

    # 5. Update locale/(<version>/)zh_CN/LC_MESSAGES/*.po
    locale_dir = resolve_locale_root(repo_root, args.version)
    locale_dir.mkdir(parents=True, exist_ok=True)
    run(
        [
            "sphinx-intl",
            "update",
            "-p",
            str(filtered_pot_dir),
            "-d",
            str(locale_dir),
            "-l",
            "zh_CN",
        ],
        cwd=repo_root,
        env=env,
    )
    print(f"PO catalog sync complete -> {locale_dir}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
