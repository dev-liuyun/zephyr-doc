# Zephyr RTOS 中文文档

> 在线阅读：**[https://zephyr.lyiot.cn](https://zephyr.lyiot.cn)**（[v4.5.0 最新稳定版](https://zephyr.lyiot.cn/4.5.0/) · [v3.7.0 LTS 长期支持版](https://zephyr.lyiot.cn/3.7.0/)）  
> 离线 PDF：**[zephyr-4.5.0-zh.pdf](https://zephyr.lyiot.cn/4.5.0/zephyr.pdf)**（1,980 页 / 16.62 MiB）· **[zephyr-3.7.0-zh.pdf](https://github.com/lyiot/zephyr-docs-zh/releases/download/pdf-v3.7.0/zephyr-3.7.0-zh.pdf)**（4,020 页 / 28.65 MiB，[GitHub Releases](https://github.com/lyiot/zephyr-docs-zh/releases)）  
> 当前维护版本：**`v4.5.0`**（最新稳定版）+ **`v3.7.0 (LTS)`**（长期支持版），同步自 [Zephyr Project 官方文档](https://docs.zephyrproject.org/)

Zephyr 是一套非常出色的嵌入式实时操作系统，但官方文档体量庞大，初次查阅门槛不低。本仓库基于 Sphinx 原生 i18n（`.po`）管线维护稳定版中文文档，并集成 Pagefind 中文全文检索，希望让查阅、学习和对照原版文档都变得更轻松一些。

---

## 版本与翻译范围

- **版本路线**：长期同步维护两个版本——**最新稳定版（`v4.5.0`）**与**当前 LTS 长期支持版（`v3.7.0 LTS`）**，两版本均已完成核心章节、代码示例、文字型架构图与离线 PDF 本地化，后续随官方发布滚动跟进。
- **核心章节优先**：优先译好 `introduction`、`develop`、`kernel`、`build`、`services`、`connectivity`、`hardware`、`security`、`safety`、`releases`、`project`、`contribute`、`glossary` 等日常最常查阅的核心内容。
- **参考类页面保留英文**：自动生成的 API 手册、Kconfig / Devicetree 绑定与开发板列表保留英文原文或指向官方页面，保证结构完整、不断链，也方便直接对照源码与社区资料。

---

## 反馈与纠错

文档仍在持续翻译与打磨中，难免会有疏漏。如果你在阅读时遇到以下情况，欢迎随手提一个 [Issue](../../issues)：

- 错译、漏译、语句拗口或技术含义不够准确
- 同一概念或术语前后译法不一致
- 页面排版、代码块显示异常或链接失效
- 你在项目中正急需、希望优先翻完的某个章节

如果方便，顺带附上**页面链接**以及对应的**原文 / 建议译文**，就能很快修正上线。

---

## 参与校对与翻译

如果你愿意顺手改几句译文，或帮忙补全某个章节，随时欢迎提交 Pull Request：

1. `v4.5.0` 译文位于 `locale/zh_CN/LC_MESSAGES/`，`v3.7.0 (LTS)` 译文位于 `locale/3.7.0/zh_CN/LC_MESSAGES/`，直接修改对应 `.po` 文件即可。
2. 校对与翻译时请参考术语表 [`config/glossary.json`](config/glossary.json)，并留意几条排版约定：
   - 保留 Sphinx 引用角色（如 `:ref:`、`:doc:`、`:c:func:`、`:kconfig:option:`、`:dtcompatible:`）中的目标标识，只翻译展示文字；
   - 行内代码与占位符（如 `%s`、`%(name)s`、`|version|`）保持原样；
   - 中文与行内标记（`` ``code`` ``、`**bold**`、`:role:` 等）之间留一个半角空格，读起来更舒展，也避免 Sphinx 解析出错。
3. 提交前可以在本地跑一下校验脚本，确认语法无误（需要 Node.js 18+）：

```bash
# 查看各模块翻译进度（默认 4.5.0，可加 --version 3.7.0）
node scripts/po-workbench.mjs status
node scripts/po-workbench.mjs status --version 3.7.0

# 校验全部版本的 .po 文件 RST 语法
node scripts/po-workbench.mjs verify --all
```

---

## 仓库结构

```text
.
├── locale/
│   ├── zh_CN/LC_MESSAGES/        # v4.5.0 中文 .po 翻译文件
│   └── 3.7.0/zh_CN/LC_MESSAGES/  # v3.7.0 (LTS) 中文 .po 翻译文件
├── config/
│   ├── glossary.json             # 术语表与不翻译清单
│   ├── svg_i18n_zh.json          # 文字型 SVG 图表本地化词典
│   └── translation_scope.json    # 核心翻译范围配置
├── overlay/                      # 中文站样式、模板、图表覆盖与 Sphinx 配置覆写
├── scripts/                      # PO 校验、翻译记忆库迁移、文档与 PDF 构建脚本
└── versions.json                 # 已发布稳定版与 LTS 版本清单
```

---

## 支持项目

希望这份中文文档能让更多开发者顺畅用上 Zephyr。如果它对你的工作或学习有所帮助，欢迎 **Star**、参与校对，或请作者喝杯咖啡，同时给网站续命。

| 微信赞赏 |
| :---: |
| <img src="assets/wechat-reward.jpg" width="220" alt="微信赞赏码" /> |

---

## 开源协议

- 上游 Zephyr 文档与源码遵循 **Apache-2.0** 协议。
- 本仓库中的翻译文件、页面定制与辅助脚本同样遵循 **Apache-2.0** 协议。
