#!/usr/bin/env python3
"""
Overlay curated localized diagrams from overlay/images_zh/ into a Zephyr doc tree.

Supports:
1. Direct replacement when upstream already has the exact relative path (.svg/.png).
2. Automatic raster-to-vector upgrade when overlay provides <stem>.svg and upstream
   has <stem>.png: copies <stem>.svg, rewrites matching .. image:: / .. figure:: /
   substitution image directives in upstream .rst/.inc files without touching .po
   msgids, and removes the replaced .png when no unresolved .png references remain
   (so wildcard `.*` directives also pick the crisp vector .svg in HTML and LaTeX PDF).
3. Cross-version path fallback for Zephyr 3.7 LTS where `connectivity/` lived directly
   under `doc/` instead of `doc/services/`.
"""

import os
import re
import shutil
from pathlib import Path

IMG_DIRECTIVE_RE = re.compile(
    r"^([ \t]*\.\.[ \t]+(?:\|[^|\n]+\|[ \t]+)?(?:image|figure)::[ \t]+)([^\s]+\.png)([ \t]*)$",
    re.MULTILINE,
)
WILDCARD_DIRECTIVE_RE = re.compile(
    r"^[ \t]*\.\.[ \t]+(?:\|[^|\n]+\|[ \t]+)?(?:image|figure)::[ \t]+([^\s]+\.\*)[ \t]*$",
    re.MULTILINE,
)


def _resolve_doc_rel(rst_rel_dir: Path, raw_ref: str) -> str:
    if raw_ref.startswith("/"):
        return os.path.normpath(raw_ref.lstrip("/")).replace("\\", "/")
    return os.path.normpath((rst_rel_dir / raw_ref).as_posix()).replace("\\", "/")


def apply_localized_images(doc_dir: Path, repo_root: Path) -> dict[str, int]:
    zh_images_dir = repo_root / "overlay" / "images_zh"
    stats = {"direct": 0, "upgraded": 0, "rewritten_refs": 0, "skipped": 0}
    if not zh_images_dir.is_dir():
        return stats

    upgraded_pairs: list[tuple[Path, Path]] = []

    for src_img in sorted(zh_images_dir.rglob("*")):
        if not src_img.is_file() or src_img.suffix.lower() not in (".svg", ".png"):
            continue
        rel_img = src_img.relative_to(zh_images_dir)
        candidates = [rel_img]
        if len(rel_img.parts) > 1 and rel_img.parts[0] == "services":
            candidates.append(Path(*rel_img.parts[1:]))

        matched = False
        for cand_rel in candidates:
            dst_exact = doc_dir / cand_rel
            if dst_exact.is_file():
                shutil.copy2(src_img, dst_exact)
                stats["direct"] += 1
                if src_img.suffix.lower() == ".svg":
                    sibling_png = doc_dir / cand_rel.with_suffix(".png")
                    if sibling_png.is_file():
                        upgraded_pairs.append((cand_rel.with_suffix(".png"), cand_rel))
                        stats["upgraded"] += 1
                matched = True
                break
            if src_img.suffix.lower() == ".svg":
                dst_png = doc_dir / cand_rel.with_suffix(".png")
                if dst_png.is_file():
                    dst_svg = doc_dir / cand_rel
                    dst_svg.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_img, dst_svg)
                    upgraded_pairs.append((cand_rel.with_suffix(".png"), cand_rel))
                    stats["upgraded"] += 1
                    matched = True
                    break
        if not matched:
            stats["skipped"] += 1

    if upgraded_pairs:
        png_to_svg = {p_png.as_posix(): p_svg.as_posix() for p_png, p_svg in upgraded_pairs}
        stem_to_png = {p_png.with_suffix("").as_posix(): p_png for p_png, _ in upgraded_pairs}
        wildcard_matched_pngs: set[str] = set()
        remaining_png_refs: set[str] = set()

        source_files = [
            p for p in doc_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".rst", ".inc")
        ]
        for rst_file in source_files:
            try:
                orig_txt = rst_file.read_text(encoding="utf-8")
            except OSError:
                continue
            rst_rel_dir = rst_file.parent.relative_to(doc_dir)

            if ".png" in orig_txt:
                def _replace_img(m: re.Match) -> str:
                    raw_ref = m.group(2)
                    resolved = _resolve_doc_rel(rst_rel_dir, raw_ref)
                    if resolved in png_to_svg:
                        stats["rewritten_refs"] += 1
                        return f"{m.group(1)}{raw_ref[:-4]}.svg{m.group(3)}"
                    return m.group(0)

                new_txt = IMG_DIRECTIVE_RE.sub(_replace_img, orig_txt)
                if new_txt != orig_txt:
                    rst_file.write_text(new_txt, encoding="utf-8")
                    orig_txt = new_txt

                # Track if any non-directive .png reference still mentions one of the upgraded PNGs
                for p_png_posix in png_to_svg:
                    if Path(p_png_posix).name in orig_txt:
                        remaining_png_refs.add(p_png_posix)

            if ".*" in orig_txt:
                for m_wc in WILDCARD_DIRECTIVE_RE.finditer(orig_txt):
                    raw_wc = m_wc.group(1)
                    resolved_stem = _resolve_doc_rel(rst_rel_dir, raw_wc[:-2])
                    if resolved_stem in stem_to_png:
                        wildcard_matched_pngs.add(stem_to_png[resolved_stem].as_posix())

        # Remove superseded .png files when safe so Sphinx `.*` prefers the vector .svg even in LaTeX
        removed_pngs = 0
        for p_png, _ in upgraded_pairs:
            p_key = p_png.as_posix()
            if p_key not in remaining_png_refs:
                dst_png = doc_dir / p_png
                if dst_png.is_file():
                    dst_png.unlink()
                    removed_pngs += 1
        print(
            f"Applied localized diagrams from overlay/images_zh/: "
            f"{stats['direct']} direct, {stats['upgraded']} PNG->SVG vector upgrades "
            f"({stats['rewritten_refs']} .rst refs rewritten, {len(wildcard_matched_pngs)} wildcard, "
            f"{removed_pngs} superseded PNGs removed), {stats['skipped']} unmatched.",
            flush=True,
        )
    else:
        print(
            f"Applied localized diagrams from overlay/images_zh/: "
            f"{stats['direct']} direct, 0 PNG->SVG upgrades, {stats['skipped']} unmatched.",
            flush=True,
        )
    return stats
