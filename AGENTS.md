# Zephyr 中文文档翻译协作规范（Antigravity & Codex 通用）

本仓库用于构建 `https://zephyr.lyiot.cn`（Zephyr RTOS 稳定版中文文档站）。无论你是在 **Antigravity** 还是 **Codex CLI** 中工作，都请严格遵守以下规则，确保双开协作不冲突、译文术语一致、Sphinx 编译零报错。

## 1. 标准工作流

1. 查看当前各模块进度和领用状态：
   ```bash
   node scripts/po-workbench.mjs status
   ```
2. 按模块导出紧凑翻译批次（Antigravity 用 `--worker agy`，Codex 用 `--worker codex`）：
   ```bash
   node scripts/po-workbench.mjs export --module introduction --worker agy --batch-size 40 --max-batches 5
   ```
   > `work/claims.json` 会自动记录模块领用情况，防止 agy 与 codex 同时修改同一模块造成冲突。
3. 翻译生成的 `work/batches/<worker>/<module>_NNN.json` 中每条记录的 `"zh"` 字段。
4. 回写并自动执行 RST 语法校验与空格修复：
   ```bash
   node scripts/po-workbench.mjs apply work/batches/agy
   ```
5. 如有报错条目，根据终端提示修正后重新 `apply`，最后运行全仓校验：
   ```bash
   node scripts/po-workbench.mjs verify
   ```

## 2. 翻译质量与语法红线

- **先读术语表**：翻译前必须遵守 `config/glossary.json` 中的不翻译清单与固定译法。
- **严禁破坏 Sphinx 角色与标识符**：
  - `:ref:\`kernel_threads\``、`:doc:\`...\``、`:c:func:\`k_thread_create\``、`:kconfig:option:\`CONFIG_BT\``、`:dtcompatible:\`...\`` 等，**目标名称绝对不可翻译**。
  - 带自定义标题的引用（如 `` :ref:`Threads <threads_v2>` ``）只能翻译尖括号前的显示文字：`` :ref:`线程 <threads_v2>` ``。
- **严禁翻译行内代码与占位符**：`` ``code`` ``、`|version|`、`%s`、`%(name)s` 必须原样保留。
- **中文与 RST 行内标记空格**：中文字符与 `` ``code`` ``、`**bold**`、`*italic*`、`:role:\`...\`` 之间保持一个半角空格（`apply` 脚本也会自动兜底补齐）。
- **风格**：面向专业嵌入式开发者的技术文档风格——简洁、准确、不强行直译缩写。
