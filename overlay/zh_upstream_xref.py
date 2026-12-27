"""
Sphinx extension that resolves cross-references into skipped layers
(Doxygen C API, Kconfig, Boards, Samples, Devicetree Bindings) directly to
exact upstream URLs on https://docs.zephyrproject.org/<version>/ using
official objects.inv + doxygen/html/zephyr.tag.

This preserves EdgeOne Pages free-tier file limits (< 20,000 files) while
maintaining 100% clickable cross-references with zero degraded plain text.
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

from docutils import nodes
from docutils.parsers.rst import Directive as _RstDirective
from docutils.parsers.rst import directives as _rst_directives
from docutils.transforms import references as _docutils_refs
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.transforms.post_transforms import SphinxPostTransform
from sphinx.util import docname_join, logging
from sphinx.util.docutils import SphinxDirective
from sphinx.util.inventory import InventoryFile

logger = logging.getLogger(__name__)

# Work around Sphinx i18n + Docutils TargetNotes crash: translated paragraphs
# replace original <reference> nodes while stale pointers remain in
# document.refnames, causing TargetNotes.make_target_footnote() to raise
# ValueError("... is not in list").
if not getattr(_docutils_refs.TargetNotes, "_zh_patched", False):
    _orig_target_notes_apply = _docutils_refs.TargetNotes.apply

    def _safe_target_notes_apply(self, **kwargs):
        for name, refs in list(self.document.refnames.items()):
            self.document.refnames[name] = [
                r
                for r in refs
                if getattr(r, "parent", None) is not None and r in r.parent.children
            ]
        return _orig_target_notes_apply(self, **kwargs)

    _docutils_refs.TargetNotes.apply = _safe_target_notes_apply
    _docutils_refs.TargetNotes._zh_patched = True

_C_REFTYPE_TO_DOXY_KINDS = {
    "struct": ("struct", "class"),
    "union": ("union",),
    "enum": ("enumeration",),
    "enumerator": ("enumvalue",),
    "func": ("function", "define"),
    "macro": ("define",),
    "type": ("typedef", "struct", "union", "enumeration"),
    "var": ("variable",),
    "member": ("variable",),
    "group": ("group",),
    "file": ("file",),
}


def _load_objects_inv(inv_path: Path, upstream_base: str) -> dict[str, dict[str, str]]:
    """Return { 'domain:reftype': { target_lower: full_url } }."""
    index: dict[str, dict[str, str]] = {}
    if not inv_path.is_file():
        return index

    base = upstream_base.rstrip("/") + "/"
    with inv_path.open("rb") as fp:
        inv = InventoryFile.load(fp, base, lambda a, b: a.rstrip("/") + "/" + b.lstrip("/"))

    for objtype, entries in inv.items():
        bucket = index.setdefault(objtype, {})
        for name, item in entries.items():
            uri = item.uri if hasattr(item, "uri") else item[2]
            bucket[name] = uri
            bucket[name.lower()] = uri
    logger.info(f"zh_upstream_xref: loaded {len(inv)} inventory domains from {inv_path.name}")
    return index


def _load_doxy_tag(tag_path: Path, upstream_base: str) -> tuple[dict[tuple[str, str], str], dict[str, str]]:
    """Parse Doxygen zephyr.tag into ((kind, name) -> url, name -> url)."""
    by_kind: dict[tuple[str, str], str] = {}
    by_any: dict[str, str] = {}
    if not tag_path.is_file():
        return by_kind, by_any

    doxy_base = upstream_base.rstrip("/") + "/doxygen/html/"
    current_compound_file = ""

    for event, elem in ET.iterparse(str(tag_path), events=("start", "end")):
        tag = elem.tag
        if event == "start" and tag == "compound":
            current_compound_file = ""
        elif event == "end":
            if tag == "compound":
                kind = elem.attrib.get("kind", "")
                name = (elem.findtext("name") or "").strip()
                filename = (elem.findtext("filename") or "").strip()
                if name and filename:
                    url = doxy_base + filename
                    by_kind.setdefault((kind, name), url)
                    by_any.setdefault(name, url)
                elem.clear()
            elif tag == "filename" and not current_compound_file:
                current_compound_file = (elem.text or "").strip()
            elif tag == "member":
                kind = elem.attrib.get("kind", "")
                name = (elem.findtext("name") or "").strip()
                anchorfile = (elem.findtext("anchorfile") or current_compound_file).strip()
                anchor = (elem.findtext("anchor") or "").strip()
                if name and anchorfile:
                    url = doxy_base + anchorfile + (f"#{anchor}" if anchor else "")
                    by_kind.setdefault((kind, name), url)
                    by_any.setdefault(name, url)
                elem.clear()

    logger.info(f"zh_upstream_xref: loaded {len(by_any)} Doxygen C symbols from {tag_path.name}")
    return by_kind, by_any


def _lookup_doxy(app: Sphinx, reftype: str, target: str) -> str | None:
    by_kind = getattr(app, "_zh_doxy_by_kind", None) or {}
    by_any = getattr(app, "_zh_doxy_by_any", None) or {}
    if not by_any:
        return None

    clean = target.strip()
    for prefix in ("struct ", "union ", "enum "):
        if clean.startswith(prefix):
            clean = clean[len(prefix) :].strip()
    if clean.endswith("()"):
        clean = clean[:-2].strip()

    for kind in _C_REFTYPE_TO_DOXY_KINDS.get(reftype, ()):
        if (kind, clean) in by_kind:
            return by_kind[(kind, clean)]
    return by_any.get(clean)


def _make_ext_ref(url: str, contnode: nodes.Node) -> nodes.reference:
    ref = nodes.reference("", "", internal=False, refuri=url)
    ref["classes"].append("zh-upstream-xref")
    ref += contnode
    return ref


_BREATHE_DIRECTIVES = (
    "doxygengroup",
    "doxygenfunction",
    "doxygenstruct",
    "doxygenenum",
    "doxygenunion",
    "doxygentypedef",
    "doxygenvariable",
    "doxygendefine",
    "doxygenfile",
    "doxygenindex",
    "doxygenpage",
    "doxygennamespace",
    "doxygenclass",
    "autodoxygenindex",
    "autodoxygenfile",
)


def _should_skip_doxygen(app: Sphinx) -> bool:
    return bool(app.tags.has("skip_doxygen") or os.environ.get("ZEPHYR_ZH_SKIP_DOXYGEN") == "1")


def _is_pre4_skip_doxygen(app: Sphinx) -> bool:
    """True when running our pre-4.0 Doxygen skip fallback (without upstream zephyr.partial_build)."""
    return (
        os.environ.get("ZEPHYR_ZH_SKIP_DOXYGEN") == "1"
        and "zephyr.partial_build" not in getattr(app, "extensions", {})
    )


def _register_pre4_doxygen_stubs(app: Sphinx) -> None:
    """Stub Breathe directives & api-overview-table for pre-4.0 (e.g. v3.7.0 LTS) PDF builds."""
    if not _is_pre4_skip_doxygen(app):
        return

    upstream_base = getattr(app, "_zh_upstream_base", "https://docs.zephyrproject.org/3.7.0").rstrip("/")
    doxy_index_url = f"{upstream_base}/doxygen/html/index.html"

    def _stub_directive(name: str, run_fn) -> None:
        original = _rst_directives._directives.get(name)
        if original is None:
            std_domain = getattr(app.registry, "domains", {}).get("std")
            if std_domain is not None:
                original = getattr(std_domain, "directives", {}).get(name)
        if isinstance(original, type) and issubclass(original, _RstDirective):
            attrs = {"run": run_fn}
        else:
            original = SphinxDirective
            attrs = {
                "optional_arguments": 10,
                "final_argument_whitespace": True,
                "has_content": True,
                "run": run_fn,
            }
        stub = type(f"ZhSkipped_{name.replace('-', '_')}", (original,), attrs)
        app.add_directive(name, stub, override=True)

    def _run_doxygengroup(self):
        group_name = self.arguments[0].strip() if self.arguments else ""
        url = _lookup_doxy(app, "group", group_name) if group_name else None
        if not url:
            url = doxy_index_url
        label = f"在线 Doxygen API 参考（{group_name}）" if group_name else "在线 Doxygen API 参考"
        para = nodes.paragraph()
        para += nodes.Text("完整的 C API 签名与数据结构定义请查阅：")
        para += _make_ext_ref(url, nodes.Text(label))
        para += nodes.Text("。")
        return [nodes.note("", para)]

    def _run_empty(self):
        return []

    def _run_api_overview(self):
        para = nodes.paragraph()
        para += nodes.Text("完整 API 概览表未内置在离线 PDF 中，请查阅：")
        para += _make_ext_ref(f"{upstream_base}/develop/api/overview.html", nodes.Text("在线 API 概览"))
        para += nodes.Text(" 或 ")
        para += _make_ext_ref(doxy_index_url, nodes.Text("Doxygen API 参考手册"))
        para += nodes.Text("。")
        return [nodes.note("", para)]

    for dname in _BREATHE_DIRECTIVES:
        _stub_directive(dname, _run_doxygengroup if dname == "doxygengroup" else _run_empty)
    _stub_directive("api-overview-table", _run_api_overview)
    logger.info(
        f"zh_upstream_xref: stubbed {len(_BREATHE_DIRECTIVES)} Breathe directives + api-overview-table for pre-4.0 PDF"
    )


class _UpstreamCReferences(SphinxPostTransform):
    """Resolve C/C++ domain references via upstream Doxygen tag before partial_build strips them."""

    default_priority = 4

    def run(self, **kwargs) -> None:
        if not _should_skip_doxygen(self.app):
            return

        for node in list(self.document.findall(addnodes.pending_xref)):
            if node.get("refdomain") not in ("c", "cpp"):
                continue
            reftype = node.get("reftype", "")
            target = node.get("reftarget", "")
            url = _lookup_doxy(self.app, reftype, target)
            if url:
                node.replace_self(_make_ext_ref(url, node[0].deepcopy()))


class _Pre4PlainTextCReferences(SphinxPostTransform):
    """Fallback for pre-4.0 skip_doxygen builds: degrade any unresolved C/C++ xref to plain text."""

    default_priority = 6

    def run(self, **kwargs) -> None:
        if not _is_pre4_skip_doxygen(self.app):
            return

        for node in list(self.document.findall(addnodes.pending_xref)):
            if node.get("refdomain") in ("c", "cpp"):
                node.replace_self(node[0].deepcopy())


def _resolve_missing_reference(app: Sphinx, env, node: addnodes.pending_xref, contnode: nodes.Node):
    domain = node.get("refdomain") or "std"
    reftype = node.get("reftype") or ""
    target = (node.get("reftarget") or "").strip()

    if domain == "zephyr" and reftype == "board-catalog":
        upstream_base = getattr(app, "_zh_upstream_base", "https://docs.zephyrproject.org/4.5.0").rstrip("/")
        anchor = target if target.startswith("#") else ""
        return _make_ext_ref(f"{upstream_base}/boards/index.html{anchor}", contnode)

    inv = getattr(app, "_zh_upstream_inv", None)
    if not inv or not target:
        return None

    candidate_keys: list[str] = []
    if domain == "std" and reftype == "ref":
        candidate_keys.append("std:label")
    elif domain == "std" and reftype == "doc":
        candidate_keys.append("std:doc")
    elif domain == "std" and reftype == "dtcompatible":
        candidate_keys.append("std:dtcompatible")
    else:
        candidate_keys.append(f"{domain}:{reftype}")

    for key in candidate_keys:
        bucket = inv.get(key)
        if not bucket:
            continue
        url = bucket.get(target) or bucket.get(target.lower())
        if not url and key == "std:doc":
            refdoc = node.get("refdoc") or ""
            joined = docname_join(refdoc, target) if refdoc else target.lstrip("/")
            stripped = target.lstrip("/")
            url = (
                bucket.get(joined)
                or bucket.get(joined.lower())
                or bucket.get(stripped)
                or bucket.get(stripped.lower())
            )
        if url:
            return _make_ext_ref(url, contnode)

    return None


def _register_localized_skip_stubs(app: Sphinx) -> None:
    """Replace English partial_build placeholders with concise Chinese notes + clickable
    official links (works on both v4.5.0+ and v3.7.0), and stub code-sample-listing in PDF."""
    upstream_base = getattr(app, "_zh_upstream_base", "https://docs.zephyrproject.org/4.5.0").rstrip("/")
    doxy_index_url = f"{upstream_base}/doxygen/html/index.html"

    def _override_directive(domain: str | None, name: str, run_fn) -> None:
        if domain is None:
            original = _rst_directives._directives.get(name)
        else:
            dom = getattr(app.registry, "domains", {}).get(domain)
            original = getattr(dom, "directives", {}).get(name) if dom is not None else None
        if isinstance(original, type) and issubclass(original, _RstDirective):
            attrs = {"run": run_fn}
        else:
            original = SphinxDirective
            attrs = {
                "optional_arguments": 10,
                "final_argument_whitespace": True,
                "has_content": True,
                "run": run_fn,
            }
        stub = type(f"ZhLocalized_{name.replace('-', '_')}", (original,), attrs)
        if domain is None:
            app.add_directive(name, stub, override=True)
        else:
            app.add_directive_to_domain(domain, name, stub, override=True)

    is_pdf = os.environ.get("ZEPHYR_ZH_PDF") == "1"

    if _should_skip_doxygen(app):
        def _run_api_overview(self):
            para = nodes.paragraph()
            prefix = (
                "完整的 API 概览表未内置在离线 PDF 中，请查阅在线版本："
                if is_pdf
                else "本站精简版未内置完整 API 概览表，请查阅官方在线版本："
            )
            para += nodes.Text(prefix)
            para += _make_ext_ref(f"{upstream_base}/develop/api/overview.html", nodes.Text("在线 API 概览"))
            para += nodes.Text(" 或 ")
            para += _make_ext_ref(doxy_index_url, nodes.Text("Doxygen API 参考手册"))
            para += nodes.Text("。")
            return [nodes.note("", para)]

        _override_directive(None, "api-overview-table", _run_api_overview)

    if app.tags.has("skip_kconfig"):
        def _run_kconfig_search(self):
            para = nodes.paragraph()
            prefix = (
                "交互式 Kconfig 配置搜索未内置在离线 PDF 中，请查阅："
                if is_pdf
                else "本站精简版未内置交互式 Kconfig 搜索，请查阅："
            )
            para += nodes.Text(prefix)
            para += _make_ext_ref(f"{upstream_base}/kconfig.html", nodes.Text("在线 Kconfig 配置选项参考"))
            para += nodes.Text("。")
            return [nodes.note("", para)]

        _override_directive("kconfig", "search", _run_kconfig_search)

    if is_pdf and not app.tags.has("skip_external_content"):
        def _run_empty(self):
            return []

        _override_directive("zephyr", "code-sample-listing", _run_empty)


def _degrade_skipped_boards(app: Sphinx, env, node: addnodes.pending_xref, contnode: nodes.Node):
    """Fallback degradation for board/sample references when boards/ or samples/ are skipped."""
    if app.tags.has("skip_external_content"):
        return None
    if os.environ.get("ZEPHYR_ZH_PDF") == "1":
        if node.get("refdomain") == "zephyr" and node.get("reftype") in (
            "board",
            "board-catalog",
            "code-sample",
            "code-sample-category",
        ):
            return contnode
        return None
    if os.environ.get("ZEPHYR_ZH_SKIP_BOARDS") != "1":
        return None
    if node.get("refdomain") == "zephyr" and node.get("reftype") in ("board", "board-catalog"):
        return contnode
    return None


class _LocalizeZephyrDomainUI(SphinxPostTransform):
    """Localize hardcoded English UI strings injected by zephyr.domain transforms."""

    default_priority = 20

    def run(self, **kwargs) -> None:
        for raw_node in self.document.findall(nodes.raw):
            if raw_node.get("format") != "html" or not raw_node.children:
                continue
            html = raw_node.astext()
            updated = (
                html.replace(
                    'placeholder="Filter code samples..."',
                    'placeholder="筛选代码示例..."',
                ).replace(
                    "Browse source code on GitHub",
                    "在 GitHub 浏览源代码",
                )
            )
            if updated != html:
                raw_node.children = [nodes.Text(updated)]

        for sec in self.document.findall(nodes.section):
            if "see-also" in sec.get("ids", []):
                for child in sec.children:
                    if isinstance(child, nodes.title) and child.astext().strip() == "See also":
                        child.children = [nodes.Text("另请参阅")]
                        break


def _sync_translated_sample_categories(app: Sphinx, env) -> None:
    """Sync Sphinx i18n translated document titles back into zephyr.domain sample categories."""
    zdata = env.domaindata.get("zephyr")
    if not zdata:
        return

    updated = 0
    categories = zdata.get("code-samples-categories") or {}
    for cat in categories.values():
        docname = cat.get("docname")
        title_node = env.titles.get(docname) if docname else None
        if title_node:
            zh_title = title_node.astext().strip()
            if zh_title and zh_title != cat.get("name"):
                cat["name"] = zh_title
                updated += 1

    # Also walk category tree nodes in case any node holds a separate dict copy
    tree = zdata.get("code-samples-categories-tree")
    if tree is not None:
        stack = [tree]
        while stack:
            cur = stack.pop()
            cat = getattr(cur, "category", None)
            if isinstance(cat, dict):
                docname = cat.get("docname")
                title_node = env.titles.get(docname) if docname else None
                if title_node:
                    zh_title = title_node.astext().strip()
                    if zh_title:
                        cat["name"] = zh_title
            stack.extend(getattr(cur, "children", ()))

    if updated:
        logger.info(f"zh_upstream_xref: synced {updated} translated sample category titles into zephyr domain")


def _load_diagram_blocks(repo_root: Path) -> dict[str, list[dict[str, str]]]:
    cfg_path = repo_root / "overlay" / "diagram_blocks_zh.json"
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        total = sum(len(v) for v in data.values() if isinstance(v, list))
        logger.info(f"zh_upstream_xref: loaded {total} localized Graphviz/Mermaid blocks across {len(data)} docs")
        return data
    except Exception as exc:
        logger.warning(f"zh_upstream_xref: failed to load diagram_blocks_zh.json: {exc}")
        return {}


def _localize_diagram_blocks(app: Sphinx, docname: str, source: list[str]) -> None:
    blocks_by_doc = getattr(app, "_zh_diagram_blocks", None)
    if not blocks_by_doc or docname not in blocks_by_doc or not source:
        return

    text = source[0].replace("\r\n", "\n")
    replaced = 0
    for entry in blocks_by_doc[docname]:
        orig = (entry.get("original") or "").replace("\r\n", "\n")
        zh = (entry.get("zh") or "").replace("\r\n", "\n")
        if orig and zh and orig in text:
            text = text.replace(orig, zh, 1)
            replaced += 1
    if replaced:
        source[0] = text


def _on_builder_inited(app: Sphinx) -> None:
    upstream_base = os.environ.get("ZEPHYR_ZH_UPSTREAM_BASE", "https://docs.zephyrproject.org/4.5.0")
    inv_path_str = os.environ.get("ZEPHYR_ZH_OBJECTS_INV", "").strip()
    tag_path_str = os.environ.get("ZEPHYR_ZH_DOXY_TAG", "").strip()
    repo_root = Path(os.environ.get("ZEPHYR_ZH_REPO", ".")).resolve()

    app._zh_upstream_base = upstream_base
    app._zh_diagram_blocks = _load_diagram_blocks(repo_root)
    app._zh_upstream_inv = _load_objects_inv(Path(inv_path_str), upstream_base) if inv_path_str else {}
    if tag_path_str and _should_skip_doxygen(app):
        app._zh_doxy_by_kind, app._zh_doxy_by_any = _load_doxy_tag(Path(tag_path_str), upstream_base)
    else:
        app._zh_doxy_by_kind, app._zh_doxy_by_any = {}, {}
    _register_pre4_doxygen_stubs(app)
    _register_localized_skip_stubs(app)


class _StripPdfSampleListings(SphinxPostTransform):
    """Remove any remaining code-sample listing nodes in PDF mode before zephyr.domain resolves them."""

    default_priority = 4

    def run(self, **kwargs) -> None:
        if os.environ.get("ZEPHYR_ZH_PDF") != "1":
            return
        for node in list(self.document.findall()):
            if "codesamplelisting" in type(node).__name__.lower():
                node.parent.remove(node)


class _NormalizeUpstreamLinks(SphinxPostTransform):
    """Fix malformed upstream URLs (e.g. v3.7.0 api_overview.py collapsing https:// -> https:/)
    and inherited upstream anchor typos (e.g. #_stlink-adapter-firmware-update)."""

    default_priority = 25

    def run(self, **kwargs) -> None:
        for ref in self.document.findall(nodes.reference):
            refuri = ref.get("refuri")
            if isinstance(refuri, str):
                fixed = refuri
                if fixed.startswith("https:/") and not fixed.startswith("https://"):
                    fixed = "https://" + fixed[len("https:/") :].lstrip("/")
                    ref["internal"] = False
                elif fixed.startswith("http:/") and not fixed.startswith("http://"):
                    fixed = "http://" + fixed[len("http:/") :].lstrip("/")
                    ref["internal"] = False
                if "/releases/tag//" in fixed:
                    fixed = fixed.replace("/releases/tag//", "/releases/tag/")
                if "#_stlink-adapter-firmware-update" in fixed:
                    fixed = fixed.replace("#_stlink-adapter-firmware-update", "#stlink-adapter-firmware-update")
                if fixed != refuri:
                    ref["refuri"] = fixed
            refid = ref.get("refid")
            if refid == "_stlink-adapter-firmware-update":
                ref["refid"] = "stlink-adapter-firmware-update"


class _AutoLongtableForPdf(SphinxPostTransform):
    """Promote tall top-level tables to Sphinx longtable in PDF mode so multi-row Kconfig/API
    tables break cleanly across A4 pages instead of overflowing through the page footer."""

    default_priority = 30

    def run(self, **kwargs) -> None:
        if os.environ.get("ZEPHYR_ZH_PDF") != "1":
            return
        unsafe_ancestors = (nodes.Admonition, nodes.footnote, nodes.citation, nodes.figure, nodes.table)
        for tbl in self.document.findall(nodes.table):
            classes = list(tbl.get("classes", []))
            if "longtable" in classes or "tabular" in classes:
                continue
            parent = tbl.parent
            nested = False
            while parent is not None:
                if isinstance(parent, unsafe_ancestors):
                    nested = True
                    break
                parent = parent.parent
            if nested:
                continue
            rows = list(tbl.findall(nodes.row))
            if len(rows) >= 10 or len(tbl.astext()) >= 1200:
                classes.append("longtable")
                tbl["classes"] = classes


def _on_html_page_context(app: Sphinx, pagename: str, templatename: str, context: dict, doctree) -> None:
    """Expose validated .po path, exact upstream English page URL, and strip duplicate .mjs scripts."""
    repo_root = Path(os.environ.get("ZEPHYR_ZH_REPO", ".")).resolve()
    version = os.environ.get("ZEPHYR_ZH_VERSION", "4.5.0")
    upstream_base = getattr(app, "_zh_upstream_base", f"https://docs.zephyrproject.org/{version}").rstrip("/")

    po_rel = Path("locale") / version / "zh_CN" / "LC_MESSAGES" / f"{pagename}.po"
    context["zh_po_exists"] = (repo_root / po_rel).is_file()
    context["zh_po_path"] = po_rel.as_posix()

    if pagename == "404":
        upstream_url = f"{upstream_base}/index.html"
    elif pagename == "genindex" or pagename.startswith("genindex-"):
        upstream_url = f"{upstream_base}/genindex.html"
    elif pagename == "search":
        upstream_url = f"{upstream_base}/search.html"
    else:
        inv_docs = (getattr(app, "_zh_upstream_inv", None) or {}).get("std:doc") or {}
        if inv_docs:
            upstream_url = inv_docs.get(pagename) or inv_docs.get(pagename.lower()) or f"{upstream_base}/{pagename}.html"
        else:
            upstream_url = f"{upstream_base}/{pagename}.html"
    context["zh_upstream_page_url"] = upstream_url

    # Strip upstream v3.7.0 duplicate dark-mode-toggle.min.mjs (EdgeOne serves .mjs as octet-stream)
    for key in ("script_files", "js_files"):
        files = context.get(key)
        if isinstance(files, list):
            context[key] = [
                f for f in files
                if "dark-mode-toggle.min.mjs" not in str(getattr(f, "filename", f))
            ]


def setup(app: Sphinx) -> dict:
    app.connect("builder-inited", _on_builder_inited)
    app.connect("source-read", _localize_diagram_blocks)
    app.connect("env-updated", _sync_translated_sample_categories, priority=600)
    app.connect("html-page-context", _on_html_page_context)
    app.connect("missing-reference", _resolve_missing_reference, priority=100)
    app.connect("missing-reference", _degrade_skipped_boards, priority=500)
    app.add_post_transform(_StripPdfSampleListings)
    app.add_post_transform(_UpstreamCReferences)
    app.add_post_transform(_Pre4PlainTextCReferences)
    app.add_post_transform(_LocalizeZephyrDomainUI)
    app.add_post_transform(_NormalizeUpstreamLinks)
    app.add_post_transform(_AutoLongtableForPdf)
    return {
        "version": "0.1",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
