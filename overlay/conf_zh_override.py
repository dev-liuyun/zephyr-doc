"""
Injected at the end of Zephyr's doc/conf.py during Chinese documentation builds.
Reads environment variables:
  ZEPHYR_ZH_REPO    - Root path of this translation repository
  ZEPHYR_ZH_VERSION - Target stable version string, e.g. "4.5.0"
  ZEPHYR_ZH_ICP     - Optional ICP filing text for footer
"""

from datetime import datetime, timezone
import json
import os
import sys
from pathlib import Path

_zh_repo = Path(os.environ.get("ZEPHYR_ZH_REPO", ".")).resolve()
_zh_overlay_dir = str(_zh_repo / "overlay")
if _zh_overlay_dir not in sys.path:
    sys.path.insert(0, _zh_overlay_dir)

extensions = list(globals().get("extensions", []))
if "zh_upstream_xref" not in extensions:
    extensions.append("zh_upstream_xref")
_zh_version = os.environ.get("ZEPHYR_ZH_VERSION", globals().get("version", "4.5.0"))
_zh_icp = os.environ.get("ZEPHYR_ZH_ICP", "").strip()
_zh_include_samples = os.environ.get("ZEPHYR_ZH_INCLUDE_SAMPLES", "1") == "1"
_zh_skip_boards = os.environ.get("ZEPHYR_ZH_SKIP_BOARDS", "1") == "1"
_zh_compact = os.environ.get("ZEPHYR_ZH_COMPACT", "1") == "1"
_zh_extract_po = os.environ.get("ZEPHYR_ZH_EXTRACT_PO", "0") == "1"
_zh_pdf = os.environ.get("ZEPHYR_ZH_PDF", "0") == "1"
_sphinx_tags = globals().get("tags")
_skip_ext_tag = bool(_sphinx_tags and _sphinx_tags.has("skip_external_content"))
_has_partial_build = "zephyr.partial_build" in extensions

_zephyr_base_path = Path(globals().get("ZEPHYR_BASE", os.environ.get("ZEPHYR_BASE", "."))).resolve()
_has_cmake_ref = (_zephyr_base_path / "doc" / "build" / "cmake-ref").is_dir()
_has_dmt_loader = (
    _zephyr_base_path / "doc" / "_static" / "js" / "dark-mode-toggle-stylesheets-loader.min.js"
).is_file()

# Pre-4.0 (e.g. v3.7.0 LTS) compatibility: upstream lacks zephyr.partial_build
# and -t skip_doxygen / skip_kconfig / skip_external_content tags.
if not _has_partial_build:
    if _zh_extract_po or _zh_compact or _zh_pdf:
        kconfig_generate_db = False
        exclude_patterns = list(globals().get("exclude_patterns", []))
        for _pat in ("kconfig.rst", "reference/kconfig/*"):
            if _pat not in exclude_patterns:
                exclude_patterns.append(_pat)

    if _zh_extract_po:
        # Skip Doxygen & API overview during gettext PO extraction (breathe stays loaded for RST syntax)
        extensions = [e for e in extensions if e not in ("zephyr.doxyrunner", "zephyr.api_overview")]
    elif _zh_pdf:
        # Skip Doxygen & API overview during pre-4.0 PDF builds; zh_upstream_xref stubs Breathe
        # directives and resolves C/C++ references against upstream zephyr.tag.
        extensions = [e for e in extensions if e not in ("zephyr.doxyrunner", "zephyr.api_overview")]
        os.environ["ZEPHYR_ZH_SKIP_DOXYGEN"] = "1"
    elif _zh_compact and "ZEPHYR_BUILD" in globals():
        # Keep Doxygen output OUTSIDE html/ so Breathe works without bloating EdgeOne Pages file count
        doxyrunner_outdir = Path(globals()["ZEPHYR_BUILD"]).resolve().parent / "doxygen"
        if "breathe_projects" in globals() and isinstance(globals()["breathe_projects"], dict):
            breathe_projects = dict(globals()["breathe_projects"])
            breathe_projects["Zephyr"] = str(doxyrunner_outdir / "xml")

# Selectively mount samples/ while skipping boards/ and snippets/ to stay well
# under EdgeOne Pages' 20,000-file limit without disabling zephyr:code-sample*.
if (_zh_skip_boards or _zh_pdf) and not _skip_ext_tag:
    _skip_prefixes = ("boards/", "snippets/")
    if not _zh_include_samples or _zh_pdf:
        _skip_prefixes = ("boards/", "snippets/", "samples/")

    if "external_content_contents" in globals():
        external_content_contents = [
            entry
            for entry in globals()["external_content_contents"]
            if not str(entry[1]).startswith(_skip_prefixes)
        ]

    if "html_redirect_pages" in globals():
        html_redirect_pages = tuple(
            (old, new)
            for old, new in globals()["html_redirect_pages"]
            if not str(new).startswith(_skip_prefixes)
        )

    suppress_warnings = list(globals().get("suppress_warnings", []))
    for _w in ("ref.ref", "ref.doc", "toc.not_readable"):
        if _w not in suppress_warnings:
            suppress_warnings.append(_w)

_versions_file = _zh_repo / "versions.json"
_versions_cfg = json.loads(_versions_file.read_text(encoding="utf-8"))
_site_url = _versions_cfg.get("site_url", "https://zephyr.lyiot.cn").rstrip("/")
_upstream_url = _versions_cfg.get("upstream_url", "https://docs.zephyrproject.org").rstrip("/")

# 1. Sphinx i18n configuration (strict version isolation; never fallback to another version)
language = "zh_CN"
_ver_locale_dir = _zh_repo / "locale" / _zh_version
if _ver_locale_dir.is_dir():
    locale_dirs = [str(_ver_locale_dir)]
elif _zh_version == "4.5.0":
    locale_dirs = [str(_zh_repo / "locale")]
else:
    locale_dirs = [str(_ver_locale_dir)]
gettext_compact = False
gettext_uuid = False
gettext_additional_targets = ["literal-block"] if os.environ.get("ZEPHYR_ZH_TRANSLATE_LITERALS") == "1" else []

# 2. Localized title, baseurl & version selector (published stable/LTS releases only)
html_title = f"Zephyr { _zh_version } 中文文档"
html_baseurl = f"{_site_url}/{_zh_version}/"

_stable_versions = tuple(
    (item.get("label", item["version"]), item["path"])
    for item in _versions_cfg.get("versions", [])
    if item.get("published", True)
)
if not _stable_versions:
    _stable_versions = ((_zh_version, f"/{_zh_version}/"),)

html_context = globals().get("html_context", {})
_upstream_ver_base = f"{_upstream_url}/{_zh_version}"
_zh_repo_url = os.environ.get("ZEPHYR_ZH_REPO_URL", "https://github.com/lyiot/zephyr-docs-zh").rstrip("/")
_ver_item = next(
    (item for item in _versions_cfg.get("versions", []) if item.get("version") == _zh_version),
    {},
)
_zh_pdf_url = os.environ.get(
    "ZEPHYR_ZH_PDF_URL",
    _ver_item.get("pdf_url") or f"/{_zh_version}/zephyr.pdf",
)

if not _has_partial_build and _zh_compact:
    # Point API overview links directly to official Doxygen HTML when local doxygen/ is pruned
    api_overview_doxygen_base_url = f"{_upstream_ver_base}/doxygen/html"

_reference_links = {
    "API 参考手册 ↗": f"{_upstream_ver_base}/doxygen/html/index.html",
    "Kconfig 配置选项 ↗": f"{_upstream_ver_base}/kconfig.html",
    "Devicetree Bindings ↗": f"{_upstream_ver_base}/build/dts/api/bindings.html",
}
if _has_cmake_ref:
    _reference_links["CMake 模块参考"] = f"/{_zh_version}/build/cmake-ref/index.html"
_reference_links["West 项目清单"] = f"/{_zh_version}/develop/manifest/index.html"
_reference_links["术语表"] = f"/{_zh_version}/glossary.html"
if not (_zh_include_samples and not _skip_ext_tag):
    _reference_links["代码示例 ↗"] = f"{_upstream_ver_base}/samples/index.html"
_reference_links["支持的开发板 ↗"] = f"{_upstream_ver_base}/boards/index.html"

html_context.update(
    {
        "current_version": _zh_version,
        "versions": _stable_versions,
        "is_release": True,
        "zh_site_url": _site_url,
        "zh_upstream_base": _upstream_ver_base,
        "zh_repo_url": _zh_repo_url,
        "zh_pdf_url": _zh_pdf_url,
        "zh_icp": _zh_icp,
        "zh_has_dmt_loader": _has_dmt_loader,
        "zh_enable_pagefind": os.environ.get("ZEPHYR_ZH_PAGEFIND", "1") == "1",
        "reference_links": _reference_links,
    }
)

# 3. Prepend custom templates & static assets
_overlay_templates = str(_zh_repo / "overlay" / "_templates")
_overlay_static = str(_zh_repo / "overlay" / "_static")

templates_path = [_overlay_templates] + [
    p for p in globals().get("templates_path", []) if p != _overlay_templates
]
html_static_path = list(globals().get("html_static_path", []))
if _overlay_static not in html_static_path:
    html_static_path.append(_overlay_static)

html_css_files = list(globals().get("html_css_files", []))
if "zh_custom.css" not in html_css_files:
    html_css_files.append("zh_custom.css")

# 4. EdgeOne Pages compact mode: avoid copying thousands of raw .rst.txt files into _sources/
if os.environ.get("ZEPHYR_ZH_COMPACT", "1") == "1":
    html_copy_source = False
    html_show_sourcelink = False

# 5. Strip official-domain-only third-party widgets (e.g. Kapa AI / external trackers)
html_js_files = [
    js
    for js in globals().get("html_js_files", [])
    if "kapa" not in str(js).lower() and "plausible" not in str(js).lower()
]

# 5b. Enable Noto Sans CJK SC font fallback for Graphviz SVG diagrams
graphviz_dot_args = [
    (
        arg.replace("fontname=", "fontname=Noto Sans CJK SC,PingFang SC,Microsoft YaHei,", 1)
        if isinstance(arg, str) and "fontname=" in arg and "Noto Sans CJK SC" not in arg
        else arg
    )
    for arg in globals().get("graphviz_dot_args", [])
]

# 6. Chinese PDF (XeLaTeX + xeCJK + Noto CJK) configuration
_zh_channel_key = str(_ver_item.get("channel", "stable")).strip().lower()
_zh_channel_text = "长期支持版 LTS" if _zh_channel_key == "lts" else "最新稳定版"
_zh_release_label = f"{_zh_version} (LTS)" if _zh_channel_key == "lts" else _zh_version
_zh_build_date = (
    os.environ.get("ZEPHYR_ZH_BUILD_DATE", "").strip()
    or datetime.now(timezone.utc).strftime("%Y-%m-%d")
)
if _zh_pdf and _zh_channel_key == "lts":
    release = _zh_release_label

latex_engine = "xelatex"
latex_use_xindy = False
latex_documents = [
    (
        "index-tex",
        "zephyr.tex",
        f"Zephyr {_zh_version} 中文文档",
        "Zephyr 中文文档维护团队（zephyr.lyiot.cn）",
        "manual",
    ),
]

latex_additional_files = list(globals().get("latex_additional_files", []))
_preface_tex_file = _zh_repo / "overlay" / "pdf_preface_zh.tex"
if _preface_tex_file.is_file() and str(_preface_tex_file) not in latex_additional_files:
    latex_additional_files.append(str(_preface_tex_file))

latex_elements = dict(globals().get("latex_elements", {}))
_existing_sphinxsetup = str(latex_elements.get("sphinxsetup", "")).strip()
if "TitleColor=" not in _existing_sphinxsetup:
    _existing_sphinxsetup = (
        f"{_existing_sphinxsetup},TitleColor={{HTML}}{{333f67}}"
        if _existing_sphinxsetup
        else "TitleColor={HTML}{333f67}"
    )

_zh_tex_macros = (
    f"\\newcommand{{\\ZephyrZhVersion}}{{{_zh_version}}}\n"
    f"\\newcommand{{\\ZephyrZhChannel}}{{{_zh_channel_text}}}\n"
    f"\\newcommand{{\\ZephyrZhReleaseLabel}}{{{_zh_release_label}}}\n"
    f"\\newcommand{{\\ZephyrZhBuildDate}}{{{_zh_build_date}}}\n"
    f"\\newcommand{{\\ZephyrZhSiteUrl}}{{{_site_url}}}\n"
    f"\\newcommand{{\\ZephyrZhUpstreamUrl}}{{{_upstream_url}}}\n"
    f"\\newcommand{{\\ZephyrZhRepoUrl}}{{{_zh_repo_url}}}\n"
)

_zh_maketitle = r"""
\makeatletter
\let\sphinxrestorepageanchorsetting\relax
\ifHy@pageanchor\def\sphinxrestorepageanchorsetting{\Hy@pageanchortrue}\fi
\hypersetup{
  pageanchor=false,
  pdftitle={Zephyr RTOS v\ZephyrZhVersion\ 中文文档},
  pdfauthor={Zephyr Project 社区 · 中文翻译（zephyr.lyiot.cn）},
  pdfsubject={Zephyr RTOS v\ZephyrZhVersion{}（\ZephyrZhChannel）简体中文技术文档},
}
\newgeometry{top=2.6cm,left=2.4cm,right=2.4cm,bottom=2.4cm}
\begin{titlepage}
\thispagestyle{empty}
\noindent{\color{bg-color}\rule{\textwidth}{5pt}}\par
\vspace{1.2cm}
\noindent
\begin{minipage}[c]{3.6cm}
  \IfFileExists{logo-latex.pdf}{\includegraphics[width=3.4cm]{logo-latex.pdf}}{\sphinxlogo}
\end{minipage}
\hfill
\begin{minipage}[c]{11.6cm}
  \raggedleft
  {\color{bg-color}\large\bfseries\sffamily ZEPHYR RTOS DOCUMENTATION}\\[0.35em]
  {\color{black!55}\normalsize 非官方简体中文翻译版}
\end{minipage}
\par
\vspace{2.8cm}
{\color{bg-color}\fontsize{32}{40}\selectfont\bfseries Zephyr RTOS 中文文档\par}
\vspace{0.9cm}
\noindent\colorbox{bg-color}{%
  \parbox{0.96\textwidth}{%
    \vspace{0.45em}\hspace{0.7em}%
    {\color{white}\Large\bfseries v\ZephyrZhVersion\quad ·\quad \ZephyrZhChannel}%
    \vspace{0.45em}%
  }%
}\par
\vspace{1.2cm}
{\color{black!75}\large 面向嵌入式与物联网开发者的开源实时操作系统技术手册\par}
\vspace{0.5cm}
{\color{black!55}\normalsize 涵盖内核调度、设备树、Kconfig、构建系统、连接性协议栈、驱动与功能安全\par}
\vfill
{\color{bg-color!40}\rule{\textwidth}{0.6pt}}\par
\vspace{0.7cm}
\noindent
\begin{minipage}[b]{0.62\textwidth}
  \raggedright
  {\color{black!80}\normalsize\textbf{在线阅读}：\href{\ZephyrZhSiteUrl/\ZephyrZhVersion/}{\texttt{\ZephyrZhSiteUrl/\ZephyrZhVersion/}}}\\[0.35em]
  {\color{black!70}\small 译文仓库：\href{\ZephyrZhRepoUrl}{\texttt{\ZephyrZhRepoUrl}}}\\[0.25em]
  {\color{black!55}\footnotesize 基于 Zephyr 官方文档翻译 · 沿用 Apache-2.0 开源协议}
\end{minipage}
\hfill
\begin{minipage}[b]{0.35\textwidth}
  \raggedleft
  {\color{bg-color}\normalsize\bfseries Zephyr 中文文档维护团队}\\[0.35em]
  {\color{black!65}\small 构建日期：\ZephyrZhBuildDate}\\[0.25em]
  {\color{black!55}\footnotesize 发行版本：\ZephyrZhReleaseLabel}
\end{minipage}
\end{titlepage}
\restoregeometry
\setcounter{footnote}{0}
\clearpage
\if@openright\cleardoublepage\else\clearpage\fi
\sphinxrestorepageanchorsetting
\makeatother
"""

_zh_preamble_body = r"""
\usepackage{booktabs}
\usepackage{etoolbox}
\usepackage{titlesec}
\usepackage{pdflscape}
\usepackage{newunicodechar}
\definecolor{bg-color}{HTML}{333f67}
\setlength{\headheight}{14pt}
\setcounter{tocdepth}{2}
\renewcommand{\contentsname}{目录}
\renewcommand{\figurename}{图}
\renewcommand{\tablename}{表}
\renewcommand{\bibname}{参考文献}
\renewcommand{\appendixname}{附录}
\renewcommand{\indexname}{索引}
\renewcommand{\chaptername}{第}
\titleformat{\chapter}[display]
  {\normalfont\Huge\bfseries\color{bg-color}}
  {\Large 第~\thechapter~章}
  {0.4em}
  {\Huge\bfseries}
  [\vspace{0.35em}{\color{bg-color}\titlerule[0.8pt]}]
\titleformat{name=\chapter,numberless}[block]
  {\normalfont\Huge\bfseries\color{bg-color}}
  {}
  {0pt}
  {\Huge\bfseries}
  [\vspace{0.35em}{\color{bg-color}\titlerule[0.8pt]}]
\titlespacing*{\chapter}{0pt}{8pt}{22pt}
\makeatletter
\appto\ps@normal{%
  \renewcommand{\chaptermark}[1]{%
    \markboth{\ifnum\value{chapter}>0 第~\thechapter~章\quad #1\else #1\fi}{}%
  }%
}
\newcommand{\zephyrzhtableofcontents}{%
  \pagenumbering{roman}%
  \pagestyle{plain}%
  \IfFileExists{pdf_preface_zh.tex}{\input{pdf_preface_zh.tex}}{}%
  \if@openright\cleardoublepage\else\clearpage\fi
  \begingroup
    \parskip \z@skip
    \sphinxtableofcontentshook
    \phantomsection\pdfbookmark[0]{\contentsname}{toc}%
    \tableofcontents
  \endgroup
  \if@openright\cleardoublepage\else\clearpage\fi
  \pagenumbering{arabic}%
}
\makeatother
% Map math/arrow symbols missing from Noto Serif (bookmark-safe via \texorpdfstring)
\newunicodechar{→}{\texorpdfstring{\ensuremath{\rightarrow}}{→}}
\newunicodechar{←}{\texorpdfstring{\ensuremath{\leftarrow}}{←}}
\newunicodechar{↑}{\texorpdfstring{\ensuremath{\uparrow}}{↑}}
\newunicodechar{↓}{\texorpdfstring{\ensuremath{\downarrow}}{↓}}
\newunicodechar{≥}{\texorpdfstring{\ensuremath{\ge}}{≥}}
\newunicodechar{≤}{\texorpdfstring{\ensuremath{\le}}{≤}}
\newunicodechar{≠}{\texorpdfstring{\ensuremath{\ne}}{≠}}
\newunicodechar{±}{\texorpdfstring{\ensuremath{\pm}}{±}}
\newunicodechar{×}{\texorpdfstring{\ensuremath{\times}}{×}}
\newunicodechar{μ}{\texorpdfstring{\ensuremath{\mu}}{μ}}
\newunicodechar{Ω}{\texorpdfstring{\ensuremath{\Omega}}{Ω}}
% Strip decorative emoji bullets & modifiers from introduction/index.rst to eliminate tofu boxes
\newunicodechar{🌐}{}
\newunicodechar{📧}{}
\newunicodechar{📖}{}
\newunicodechar{🚀}{}
\newunicodechar{🙋}{}
\newunicodechar{🏽}{}
\newunicodechar{💻}{}
\newunicodechar{📦}{}
\newunicodechar{🤝}{}
\newunicodechar{💬}{}
\newunicodechar{📬}{}
\newunicodechar{📚}{}
\newunicodechar{🐛}{}
\newunicodechar{🔒}{}
\newunicodechar{🛡}{}
\newunicodechar{⚠}{}
\newunicodechar{📺}{}
\newunicodechar{^^^^fe0f}{}
\sloppy
\emergencystretch=3em
% Fix xeCJK infinite loop when full-width opening punctuation immediately follows
% a non-removable hlist inside a \discretionary (e.g. Sphinx \sphinxupquote{...\textbackslash{}}（Windows）),
% where \lastbox returns a void box while \lastnodetype stays hlist_node (1).
\ExplSyntaxOn
\int_new:N \l__zephyr_xecjk_guard_int
\cs_if_exist:cT { __xeCJK_bound_type_1_glue:Nn }
  {
    \cs_set_protected:cpn { __xeCJK_bound_type_1_glue:Nn } #1
      {
        \int_zero:N \l__zephyr_xecjk_guard_int
        \bool_while_do:nn
          {
            \int_compare_p:nNn { \tex_lastnodetype:D } = { \c__xeCJK_hlist_node }
            &&
            \int_compare_p:nNn { \l__zephyr_xecjk_guard_int } < { 32 }
          }
          {
            \box_set_to_last:N \l__xeCJK_tmp_box
            \ifvoid \l__xeCJK_tmp_box
              \int_set:Nn \l__zephyr_xecjk_guard_int { 32 }
            \else
              \int_incr:N \l__zephyr_xecjk_guard_int
              \hbox_set:Nn \l__xeCJK_indent_box
                {
                  \box_use:N \l__xeCJK_tmp_box
                  \hbox_unpack:N \l__xeCJK_indent_box
                }
            \fi
          }
        \__xeCJK_if_last_none:TF
          {
            \dim_case:nnF { \box_wd:N \l__xeCJK_indent_box }
              {
                { \tex_parindent:D } { \__xeCJK_bound_hbox_auxii:nn }
                { \c_zero_dim }      { \use_i:nn }
              }
              { \use:nn }
          }
          { \use:nn }
          { \hbox_unpack_drop:N \l__xeCJK_indent_box }
      }
  }
\ExplSyntaxOff
"""

latex_elements.update(
    {
        "papersize": "a4paper",
        "extraclassoptions": "openany",
        "babel": "",
        "polyglossia": "",
        "fncychap": "",
        "sphinxsetup": _existing_sphinxsetup,
        "maketitle": _zh_maketitle,
        "tableofcontents": r"\zephyrzhtableofcontents",
        "fontpkg": r"""
\usepackage{fontspec}
\usepackage{xeCJK}
\setmainfont{Noto Serif}[Ligatures={TeX,NoCommon}]
\setsansfont{Noto Sans}[Ligatures={TeX,NoCommon}]
\setmonofont{DejaVu Sans Mono}[Scale=0.85]
\setCJKmainfont{Noto Serif CJK SC}[AutoFakeSlant=0.2]
\setCJKsansfont{Noto Sans CJK SC}[AutoFakeSlant=0.2]
\setCJKmonofont{Noto Sans Mono CJK SC}[Scale=0.85,AutoFakeSlant=0.2]
\xeCJKsetup{CJKspace=true}
""",
        "preamble": _zh_tex_macros + _zh_preamble_body,
    }
)
