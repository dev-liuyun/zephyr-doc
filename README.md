# Zephyr RTOS 稳定版中文文档（zephyr.lyiot.cn）

本项目用于将 [Zephyr Project 官方文档](https://docs.zephyrproject.org/) 的**稳定版本**（首个目标版本 `4.5.0`）通过 Sphinx 原生 i18n（`.po`）管线翻译并构建为中文文档站，默认通过 `site` 分支零成本部署至 **腾讯云 EdgeOne Pages（`zephyr.lyiot.cn`）**（同时预留腾讯云 COS 增量同步能力）。

## 架构特点

- **只做稳定版**：按上游 Tag（如 `v4.5.0`）冻结构建，未来新增 `4.6.0` / LTS 时可基于 `.po` 高比例复用已有译文。
- **分级翻译、全站零死链**：翻译范围对齐官方 2,656 页 PDF 入口（`doc/index-tex.rst` 12 大核心板块 + `releases/`）；默认 `core` 模式精简产物确保满足 EdgeOne Pages 20,000 文件 / 25 MiB 单文件限制。
- **零额外 API 费用双开协作**：内置纯 Node.js（零依赖）工作台 `scripts/po-workbench.mjs`，支持 **Antigravity + Codex CLI** 按模块分批双开翻译，自动校验 Sphinx 角色并修复中文 RST 行内空格。
- **云端构建 + EdgeOne Pages 自动上线**：GitHub Actions 负责 Linux 环境下的 `.po` 提取、Sphinx 编译与 Pagefind 中文全文索引生成，并自动推送到 `site` 分支触发 EdgeOne Pages 零成本发布。

---

## 快速开始

### 1. 提取 `v4.5.0` 翻译模板（云端一次性执行）

将本仓库推送至 GitHub 后，打开仓库的 **Actions → Extract PO Catalogs → Run workflow**（默认 `version=4.5.0`）。完成后执行 `git pull`，`locale/zh_CN/LC_MESSAGES/` 下就会生成所有核心章节的 `.po` 文件。

### 2. 本地翻译（优先用 Codex CLI 自动批跑，也可与 Antigravity 双开）

已安装全局 `@openai/codex` 并登录后，可一键按模块调用 Codex 额度全自动分批翻译（内置术语表、严格 JSON Schema、RST 校验与失败自动重试、断点续传）：

```powershell
# 查看各模块翻译进度
node scripts/po-workbench.mjs status

# 优先使用 Codex CLI 自动翻译（例如一次跑 5 个批次，每批 35 条，2 并发）
node scripts/translate-with-codex.mjs --module introduction --batch-size 35 --max-batches 5 --concurrency 2
```

如需同时使用 Antigravity 并行翻译其他模块（双开不冲突）：

```powershell
node scripts/po-workbench.mjs export --module develop --worker agy --batch-size 40 --max-batches 5
node scripts/po-workbench.mjs apply work/batches/agy
node scripts/po-workbench.mjs verify
```

### 3. 零成本发布到腾讯云 EdgeOne Pages（推荐）

本仓库默认使用 `core` 模式构建（关闭 `_sources/*.rst.txt` 拷贝、跳过海量枚举页，自动校验 `< 20,000` 文件且单文件 `< 25 MiB`），并将构建结果自动推送到本仓库的 `site` 分支（同时保留已发布的其他稳定版本目录）。

1. 在 GitHub 打开 **Actions → Build & Deploy Chinese Docs → Run workflow**，保持默认参数（`version=4.5.0`、`build_mode=core`、`publish_site_branch=true`），等待生成 `site` 分支。
2. 在腾讯云 **EdgeOne Pages** 控制台导入本 GitHub 仓库：
   - 生产分支选择 **`site`**
   - 构建命令（Build Command）：**留空**
   - 输出目录（Output Directory）：**`.`**
   - 绑定自定义域名 **`zephyr.lyiot.cn`**
3. （可选）如需在页脚展示备案号，在 GitHub 仓库 `Settings → Secrets and variables → Actions → Variables` 中新增 `ZEPHYR_ZH_ICP`。

> 以后每次翻译完新批次，重新运行一次 **Build & Deploy Chinese Docs** 更新 `site` 分支，EdgeOne Pages 就会自动触发零成本部署上线。如未来需要托管包含 Doxygen/全量开发板的超 2 万文件完整版，可随时切到内置的 `deploy_cos.py`（COS + EdgeOne）模式。

---

## 开源协议说明

- 上游 Zephyr 文档与源码遵循 **Apache-2.0** 协议。
- 本仓库构建脚本、翻译文件与样式定制同样采用 Apache-2.0 协议。
