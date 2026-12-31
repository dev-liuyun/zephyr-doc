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

# Selectively mount samples/ (HTML) or snippets/ (PDF) while skipping boards/ to stay
# well under EdgeOne Pages' 20,000-file / 25 MiB limits without disabling zephyr:code-sample*.
if (_zh_skip_boards or _zh_pdf) and not _skip_ext_tag:
    if _zh_pdf:
        # Keep snippets/ (~12 pages) so 5.5.2 Built-in snippets stays 100% intact in PDF
        _skip_prefixes = ("boards/", "samples/")
    else:
        _skip_prefixes = ("boards/", "snippets/")
        if not _zh_include_samples:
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
locale_dirs = [str(_zh_repo / "locale" / _zh_version)]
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
togglebutton_hint = "点击展开"
togglebutton_hint_hide = "点击收起"
if os.environ.get("ZEPHYR_ZH_COMPACT", "1") == "1":
    html_copy_source = False
    html_show_sourcelink = False

# 5. Strip official-domain-only third-party widgets (e.g. Kapa AI / external trackers)
html_js_files = [
    js
    for js in globals().get("html_js_files", [])
    if "kapa" not in str(js).lower() and "plausible" not in str(js).lower()
]
if not any("zh_upstream.js" in str(js) for js in html_js_files):
    html_js_files.append(("zh_upstream.js", {"defer": "defer"}))
if not any("zh_readers.js" in str(js) for js in html_js_files):
    html_js_files.append(("zh_readers.js", {"defer": "defer"}))

# 5b. Enable Noto Sans CJK SC font fallback for Graphviz SVG diagrams
graphviz_dot_args = [
    (
        arg.replace("fontname=", "fontname=Noto Sans CJK SC,PingFang SC,Microsoft YaHei,", 1)
        if isinstance(arg, str) and "fontname=" in arg and "Noto Sans CJK SC" not in arg
        else arg
    )
    for arg in globals().get("graphviz_dot_args", [])
]

# 5c. Render Mermaid diagrams via mmdc + preinstalled Chrome in PDF builds (Sphinx LaTeX
# builder invokes mmdc to emit crisp vector PDFs with embedded Noto Sans CJK SC labels)
_mermaid_puppeteer_cfg = os.environ.get("ZEPHYR_ZH_MERMAID_PUPPETEER_CFG", "").strip()
if _zh_pdf and _mermaid_puppeteer_cfg and Path(_mermaid_puppeteer_cfg).is_file():
    mermaid_output_format = "png"
    mermaid_params = ["-p", _mermaid_puppeteer_cfg, "-b", "white", "-s", "2"]

# 6. Chinese PDF (XeLaTeX + xeCJK + Noto CJK) configuration
_zh_channel_key = str(_ver_item.get("channel", "stable")).strip().lower()
_zh_channel_text = "长期支持版 LTS" if _zh_channel_key == "lts" else "稳定版"
_zh_release_label = f"{_zh_version} (LTS)" if _zh_channel_key == "lts" else _zh_version
_zh_build_date = (
    os.environ.get("ZEPHYR_ZH_BUILD_DATE", "").strip()
    or datetime.now(timezone.utc).strftime("%Y-%m-%d")
)
if _zh_pdf:
    today = _zh_build_date
    if _zh_channel_key == "lts":
        release = _zh_release_label

latex_engine = "xelatex"
latex_use_xindy = False
latex_documents = [
    (
        "index-tex",
        "zephyr.tex",
        "Zephyr Project 中文文档",
        "The Zephyr Project Contributors",
        "manual",
    ),
]

# Preface is copied as pdf_preface_zh.inc by scripts/build_pdf.py so Sphinx's
# latex/Makefile $(wildcard *.tex) does not try to compile it as a standalone PDF.

latex_elements = dict(globals().get("latex_elements", {}))
_existing_sphinxsetup = str(latex_elements.get("sphinxsetup", "")).strip()
if "HeaderFamily=" in _existing_sphinxsetup:
    _existing_sphinxsetup = _existing_sphinxsetup.replace(
        r"HeaderFamily=\rmfamily\bfseries",
        r"HeaderFamily=\sffamily\bfseries",
    )
else:
    _existing_sphinxsetup = (
        f"{_existing_sphinxsetup},HeaderFamily=\\sffamily\\bfseries"
        if _existing_sphinxsetup
        else r"HeaderFamily=\sffamily\bfseries"
    )
if "TitleColor=" not in _existing_sphinxsetup:
    _existing_sphinxsetup = (
        f"{_existing_sphinxsetup},TitleColor={{HTML}}{{333f67}}"
        if _existing_sphinxsetup
        else "TitleColor={HTML}{333f67}"
    )
if "verbatimforcewraps=" not in _existing_sphinxsetup:
    _existing_sphinxsetup = (
        f"{_existing_sphinxsetup},verbatimforcewraps=true"
        if _existing_sphinxsetup
        else "verbatimforcewraps=true"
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
  pdftitle={Zephyr Project 中文文档（v\ZephyrZhVersion）},
  pdfauthor={The Zephyr Project Contributors · 中文翻译：工程师流云},
  pdfsubject={Zephyr RTOS v\ZephyrZhVersion{}（\ZephyrZhChannel）简体中文技术文档},
}
\newgeometry{top=3cm,left=0cm,right=0cm,bottom=2.5cm}

\backgroundsetup{
  scale=2.3,
  contents={\IfFileExists{logo-latex.pdf}{\raisebox{3.48cm}[10.66cm][0pt]{\includegraphics[width=\textwidth,trim=0pt 143pt 0pt 0pt,clip]{logo-latex.pdf}}}{\sphinxlogo}},
  opacity=0.2,
  angle=0,
  position={0.25\textwidth,-0.4\textheight}
}

\thispagestyle{empty}
\BgThispage

\begingroup
\linespread{1.0}\selectfont

\noindent
\begin{minipage}{2cm}
  \color{bg-color} \rule{2cm}{1.7cm}
\end{minipage}
\hspace{0.2cm}
\begin{minipage}{3cm}
  \sphinxlogo
\end{minipage}
\hspace{0.2cm}
\begin{minipage}{15cm}
  \Huge \textbf{\@title}\\
  \LARGE \py@release\releaseinfo
\end{minipage}

\vspace{20.6cm}

\begin{flushright}
  \begin{minipage}{9.6cm}
    \raggedleft
    \large \@author\\
    中文翻译：工程师流云\\
    \@date
  \end{minipage}
  \hspace{0.3cm}%
  \begin{minipage}{1.5cm}
    \color{bg-color} \rule{1.5cm}{1.3cm}
  \end{minipage}
\end{flushright}

\endgroup
\restoregeometry
\setcounter{footnote}{0}
\clearpage
\if@openright\cleardoublepage\else\clearpage\fi
\sphinxrestorepageanchorsetting
\makeatother
"""

_zh_preamble_body = r"""
\usepackage[some]{background}
\usepackage{booktabs}
\usepackage{etoolbox}
\usepackage{needspace}
\usepackage{titlesec}
\usepackage{pdflscape}
\usepackage{newunicodechar}
\definecolor{bg-color}{HTML}{333f67}
\setlength{\headheight}{14pt}
\setcounter{tocdepth}{2}
\linespread{1.2}
\AtBeginEnvironment{sphinxVerbatim}{\linespread{1.0}\selectfont}
\BeforeBeginEnvironment{sphinxadmonition}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinxnote}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinxwarning}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinxtip}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinximportant}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinxcaution}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinxLightBox}{\needspace{6\baselineskip}}
\BeforeBeginEnvironment{sphinxHeavyBox}{\needspace{6\baselineskip}}
% Allow long underscore-joined macros (CONFIG_*, NET_BUF_*) inside tables to wrap cleanly at '_'
\NewCommandCopy{\zephyrzhorigtextunderscore}{\textunderscore}
\newcommand{\zephyrzhtableunderscore}{\zephyrzhorigtextunderscore\hspace{0pt}}
\AtBeginEnvironment{tabulary}{\renewcommand{\textunderscore}{\zephyrzhtableunderscore}}
\AtBeginEnvironment{tabular}{\renewcommand{\textunderscore}{\zephyrzhtableunderscore}}
\AtBeginEnvironment{longtable}{\renewcommand{\textunderscore}{\zephyrzhtableunderscore}}
% Running-header (normal pages) & chapter-number line English original link via e-TeX \marks
\newmarks\zephyrzhenurlmark
\newcommand{\ZephyrSetEnUrl}[1]{\marks\zephyrzhenurlmark{\detokenize{#1}}}
\newcommand{\ZephyrClearEnUrl}{\marks\zephyrzhenurlmark{\detokenize{NONE}}}
\makeatletter
\newcommand{\zephyrzh@chapurl}{}
\newcommand{\ZephyrSetChapterEnUrl}[1]{\xdef\zephyrzh@chapurl{\detokenize{#1}}}
\newcommand{\zephyrzhchapenlink}{%
  \ifx\zephyrzh@chapurl\@empty\else
    \hfill{\footnotesize\sffamily\mdseries\href{\zephyrzh@chapurl}{\textcolor{black!50}{英文原版\,\ensuremath{\nearrow}}}}%
  \fi
}
\makeatother
\renewcommand{\contentsname}{目录}
\renewcommand{\figurename}{图}
\renewcommand{\tablename}{表}
\renewcommand{\bibname}{参考文献}
\renewcommand{\appendixname}{附录}
\renewcommand{\indexname}{索引}
\renewcommand{\chaptername}{第}
\titleformat{\chapter}[display]
  {\sffamily\Huge\bfseries\color{bg-color}}
  {\sffamily\huge\bfseries 第~\thechapter~章\zephyrzhchapenlink}
  {20pt}
  {\sffamily\Huge\bfseries}
\titleformat{name=\chapter,numberless}[block]
  {\sffamily\Huge\bfseries\color{bg-color}}
  {}
  {0pt}
  {\sffamily\Huge\bfseries}
\titlespacing*{\chapter}{0pt}{50pt}{40pt}
\appto\appendix{%
  \titleformat{\chapter}[display]
    {\sffamily\Huge\bfseries\color{bg-color}}
    {\sffamily\huge\bfseries 附录~\thechapter\zephyrzhchapenlink}
    {20pt}
    {\sffamily\Huge\bfseries}%
}
\makeatletter
\edef\zephyrzh@none{\detokenize{NONE}}
\newcommand{\zephyrzhheaderenlink}{%
  \edef\zephyrzh@enurl{\firstmarks\zephyrzhenurlmark}%
  \ifx\zephyrzh@enurl\@empty
    \edef\zephyrzh@enurl{\topmarks\zephyrzhenurlmark}%
  \fi
  \ifx\zephyrzh@enurl\@empty\else
    \ifx\zephyrzh@enurl\zephyrzh@none\else
      {\normalfont\footnotesize\sffamily\href{\zephyrzh@enurl}{\textcolor{black!50}{英文原版\,\ensuremath{\nearrow}}}}%
    \fi
  \fi
}
\renewcommand*\l@subsection{\@dottedtocline{2}{3.8em}{4.0em}}
\appto\ps@normal{%
  \renewcommand{\chaptermark}[1]{%
    \markboth{\ifnum\value{chapter}>0 第~\thechapter~章\quad #1\else #1\fi}{}%
  }%
  \if@twoside
    \fancyhead[RE,LO]{\zephyrzhheaderenlink}%
  \else
    \fancyhead[R]{\zephyrzhheaderenlink}%
  \fi
}
\newcommand{\zephyrzhtableofcontents}{%
  \pagenumbering{roman}%
  \pagestyle{plain}%
  \IfFileExists{pdf_preface_zh.inc}{\input{pdf_preface_zh.inc}}{}%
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
% Replace decorative emoji bullets from introduction/index.rst with clean uniform bullets
% (modifiers U+1F3FD & U+FE0F map to empty so multi-codepoint emojis emit a single bullet)
\newunicodechar{🌐}{{\color{bg-color}\textbullet}\ }
\newunicodechar{📧}{{\color{bg-color}\textbullet}\ }
\newunicodechar{📖}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🚀}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🙋}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🏽}{}
\newunicodechar{💻}{{\color{bg-color}\textbullet}\ }
\newunicodechar{📦}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🤝}{{\color{bg-color}\textbullet}\ }
\newunicodechar{💬}{{\color{bg-color}\textbullet}\ }
\newunicodechar{📬}{{\color{bg-color}\textbullet}\ }
\newunicodechar{📚}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🐛}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🔒}{{\color{bg-color}\textbullet}\ }
\newunicodechar{🛡}{{\color{bg-color}\textbullet}\ }
\newunicodechar{⚠}{{\color{bg-color}\textbullet}\ }
\newunicodechar{📺}{{\color{bg-color}\textbullet}\ }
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
\setCJKmainfont{Noto Serif CJK SC}[Scale=0.95,AutoFakeSlant=0.2]
\setCJKsansfont{Noto Sans CJK SC}[Scale=0.95,AutoFakeSlant=0.2]
\setCJKmonofont{Noto Sans Mono CJK SC}[Scale=0.85,AutoFakeSlant=0.2]
\xeCJKsetup{CJKspace=true}
""",
        "preamble": _zh_tex_macros + _zh_preamble_body,
    }
)
