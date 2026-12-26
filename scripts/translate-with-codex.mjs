#!/usr/bin/env node
/**
 * 优先调用本地 Codex CLI（ChatGPT/Codex 订阅额度）自动分批翻译 Zephyr .po 文档。
 *
 * 特点：
 * - 使用 `codex exec --output-schema ... -s read-only --ephemeral --web-search disabled`
 *   纯文本结构化输出，零文件副作用、极省上下文 Token。
 * - 每完成一批立即通过 po-workbench.mjs 做 RST 语法强校验、中文空格修复并落盘到 .po，
 *   天然支持断点续传。
 * - 支持失败条目自动带错误信息重试 1 次。
 *
 * 用法：
 *   node scripts/translate-with-codex.mjs --module introduction --batch-size 35 --max-batches 5
 *   node scripts/translate-with-codex.mjs --module kernel --batch-size 35 --max-batches 20 --concurrency 2
 */

import fs from "node:fs";
import path from "node:path";
import cp from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");
const WORKBENCH = path.join(__dirname, "po-workbench.mjs");
const GLOSSARY_PATH = path.join(REPO_ROOT, "config", "glossary.json");
const SCHEMA_PATH = path.join(REPO_ROOT, "config", "batch_output_schema.json");
const CODEX_BIN = process.platform === "win32" ? "codex.cmd" : "codex";

function parseArgs(argv) {
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg.startsWith("--")) {
      const k = arg.slice(2);
      const next = argv[i + 1];
      if (!next || next.startsWith("--")) {
        flags[k] = true;
      } else {
        flags[k] = next;
        i++;
      }
    }
  }
  return flags;
}

function buildPrompt(glossary, items, retryFeedback = null) {
  const glossaryBrief = {
    do_not_translate: glossary.do_not_translate,
    preferred_terms: glossary.preferred_terms,
  };
  const payload = items.map(({ id, en }) => ({ id, en }));

  let prompt = [
    "你是资深嵌入式系统与 Zephyr RTOS 中文技术文档翻译专家。",
    "请将下面 JSON 数组中的每条英文技术文档 `en` 翻译为简洁、准确、自然的简体中文 `zh`，返回符合 JSON Schema 的 `{ \"translations\": [{ \"id\": \"...\", \"zh\": \"...\" }] }`。",
    "",
    "硬性规则（违反会导致 Sphinx 编译失败）：",
    "1. 必须覆盖输入中的每一条 `id`，且 `id` 原样返回，不得增删。",
    "2. 所有 Sphinx 角色中的目标标识符绝对不可翻译：如 `:ref:`kernel_threads``、`:doc:`...``、`:c:func:`k_thread_create``、`:kconfig:option:`CONFIG_BT``、`:dtcompatible:`...``、`:zephyr_file:`...``；带尖括号 `:ref:`Display Text <target>`` 仅翻译尖括号前的显示文字，`<target>` 原样保留。",
    "3. 所有行内代码 ``...``、替换变量 `|version|`、格式占位符 `%s`/`%(name)s` 必须原样保留。",
    "4. 中文字符与 RST 行内标记（``code``、`**bold**`、`*italic*`、`:role:`...``）之间保留一个半角空格；行内标记紧邻中文全角标点（如 `（` `）` `、` `，` `。` `：`）时在边界加 `\\ `。",
    "5. 严格遵守以下术语表（不翻清单保持英文，固定译法保持一致）：",
    JSON.stringify(glossaryBrief),
    "",
  ];

  if (retryFeedback) {
    prompt.push("上次输出中以下条目未通过 RST 语法校验，请务必严格修复：");
    prompt.push(retryFeedback);
    prompt.push("");
  }

  prompt.push("待翻译条目 JSON：");
  prompt.push(JSON.stringify(payload, null, 2));
  return prompt.join("\n");
}

function runCodexExec(prompt, outJsonPath, options) {
  return new Promise((resolve, reject) => {
    const args = [
      "exec",
      "--ephemeral",
      "--ignore-user-config",
      "--no-subagents",
      "--no-read-memories",
      "-s",
      "read-only",
      "--web-search",
      "disabled",
      "--skip-git-repo-check",
      "--color",
      "never",
      "--output-schema",
      SCHEMA_PATH,
      "-o",
      outJsonPath,
    ];
    if (options.model) args.push("-m", options.model);
    if (options.effort) args.push("--effort", options.effort);
    args.push("-");

    const isWin = process.platform === "win32";
    const child = isWin
      ? cp.spawn(process.env.ComSpec || "cmd.exe", ["/d", "/c", CODEX_BIN, ...args], {
          cwd: REPO_ROOT,
          stdio: ["pipe", "pipe", "pipe"],
          shell: false,
        })
      : cp.spawn(CODEX_BIN, args, {
          cwd: REPO_ROOT,
          stdio: ["pipe", "pipe", "pipe"],
          shell: false,
        });

    let stderr = "";
    child.stderr.on("data", (d) => {
      stderr += d.toString();
    });
    child.on("error", (err) => reject(err));
    child.on("close", (code) => {
      if (code !== 0) {
        reject(new Error(`codex exec exited with code ${code}: ${stderr.slice(-800)}`));
        return;
      }
      if (!fs.existsSync(outJsonPath)) {
        reject(new Error(`codex exec did not produce output file: ${outJsonPath}`));
        return;
      }
      try {
        const parsed = JSON.parse(fs.readFileSync(outJsonPath, "utf8"));
        resolve(parsed);
      } catch (err) {
        reject(new Error(`Failed to parse Codex JSON output: ${err.message}`));
      }
    });

    child.stdin.write(prompt, "utf8");
    child.stdin.end();
  });
}

function applyBatch(batchPath, version) {
  const args = [WORKBENCH, "apply", batchPath];
  if (version) args.push("--version", version);
  const res = cp.spawnSync("node", args, {
    cwd: REPO_ROOT,
    encoding: "utf8",
  });
  return {
    status: res.status,
    stdout: res.stdout || "",
    stderr: res.stderr || "",
  };
}

async function processBatchFile(batchPath, glossary, options) {
  const name = path.basename(batchPath);
  const batch = JSON.parse(fs.readFileSync(batchPath, "utf8"));
  const pending = (batch.items || []).filter((it) => !it.zh || !it.zh.trim());
  if (pending.length === 0) {
    console.log(`[${name}] 已有译文，直接回写校验...`);
    const ap = applyBatch(batchPath, options.version);
    console.log(ap.stdout.trim());
    return;
  }

  const outJsonPath = batchPath.replace(/\.json$/, ".codex_out.json");
  console.log(`[${name}] 调用 Codex 翻译 ${pending.length} 条...`);
  const prompt = buildPrompt(glossary, pending);
  const result = await runCodexExec(prompt, outJsonPath, options);

  const map = new Map((result.translations || []).map((t) => [t.id, t.zh]));
  for (const item of batch.items) {
    if (map.has(item.id) && map.get(item.id)?.trim()) {
      item.zh = map.get(item.id);
    }
  }
  fs.writeFileSync(batchPath, JSON.stringify(batch, null, 2) + "\n", "utf8");

  let ap = applyBatch(batchPath, options.version);
  console.log(`[${name}] ${ap.stdout.trim()}`);

  // If any RST validation errors occurred, retry ONLY the failing items once
  if (ap.status !== 0 && ap.stderr.includes("#")) {
    const failedIds = new Set([...ap.stderr.matchAll(/#([a-f0-9]{12})/g)].map((m) => m[1]));
    const retryItems = batch.items.filter((it) => failedIds.has(it.id));
    if (retryItems.length > 0) {
      console.log(`[${name}] 针对 ${retryItems.length} 条 RST 校验失败条目自动重试 1 次...`);
      const retryPrompt = buildPrompt(glossary, retryItems, ap.stderr.trim());
      const retryOut = batchPath.replace(/\.json$/, ".codex_retry.json");
      const retryRes = await runCodexExec(retryPrompt, retryOut, options);
      const retryMap = new Map((retryRes.translations || []).map((t) => [t.id, t.zh]));
      for (const item of batch.items) {
        if (retryMap.has(item.id) && retryMap.get(item.id)?.trim()) {
          item.zh = retryMap.get(item.id);
        }
      }
      fs.writeFileSync(batchPath, JSON.stringify(batch, null, 2) + "\n", "utf8");
      ap = applyBatch(batchPath, options.version);
      console.log(`[${name}] 重试后: ${ap.stdout.trim()}`);
      if (ap.stderr.trim()) console.error(ap.stderr.trim());
      if (fs.existsSync(retryOut)) fs.unlinkSync(retryOut);
    }
  }

  if (fs.existsSync(outJsonPath)) fs.unlinkSync(outJsonPath);
}

async function main() {
  const flags = parseArgs(process.argv.slice(2));
  const version = flags.version || "4.5.0";
  const mod = flags.module || null;
  const prefix = flags.prefix || null;
  const onlyTopIndex = Boolean(flags["only-top-index"]);

  if (!mod && !prefix && !onlyTopIndex) {
    console.log(`用法:
  node scripts/translate-with-codex.mjs [--version 4.5.0] (--module <模块名> | --prefix <路径前缀> | --only-top-index) [--batch-size 35] [--max-batches 5] [--concurrency 2] [--effort medium] [--model <model>] [--dedupe] [--force]`);
    process.exit(1);
  }

  const label = onlyTopIndex
    ? "top_index"
    : prefix
      ? prefix.replace(/[\\/]+/g, "_")
      : mod;

  const batchSize = String(flags["batch-size"] || 45);
  const maxBatches = String(flags["max-batches"] || 5);
  const concurrency = Math.max(1, Number(flags.concurrency || 3));
  const options = {
    version,
    model: flags.model || "gpt-6.3-astra",
    effort: flags.effort || "medium",
  };

  // 1. Export batches for codex worker
  const exportArgs = [
    WORKBENCH,
    "export",
    "--version",
    version,
    "--worker",
    "codex",
    "--batch-size",
    batchSize,
    "--max-batches",
    maxBatches,
  ];
  if (onlyTopIndex) exportArgs.push("--only-top-index");
  else if (prefix) exportArgs.push("--prefix", prefix);
  else exportArgs.push("--module", mod);
  if (flags.force) exportArgs.push("--force");
  if (flags.dedupe) exportArgs.push("--dedupe");

  const exp = cp.spawnSync("node", exportArgs, { cwd: REPO_ROOT, encoding: "utf8" });
  if (exp.stdout) console.log(exp.stdout.trim());
  if (exp.status !== 0) {
    if (exp.stderr) console.error(exp.stderr.trim());
    process.exit(exp.status || 1);
  }

  const codexDir =
    version === "4.5.0"
      ? path.join(REPO_ROOT, "work", "batches", "codex")
      : path.join(REPO_ROOT, "work", "batches", "codex", version);
  if (!fs.existsSync(codexDir)) return;

  const batchFiles = fs
    .readdirSync(codexDir)
    .filter((f) => f.startsWith(`${label}_`) && f.endsWith(".json") && !f.includes(".codex_"))
    .sort()
    .map((f) => path.join(codexDir, f));

  if (batchFiles.length === 0) {
    console.log(`[${version}] 范围 "${label}" 无待翻译批次。`);
    return;
  }

  const glossary = JSON.parse(fs.readFileSync(GLOSSARY_PATH, "utf8"));

  console.log(
    `启动 Codex 翻译: version=${version} | model=${options.model} | effort=${options.effort} | 批次=${batchFiles.length} | 并发=${concurrency} | --ignore-user-config`
  );

  // 2. Process batches with bounded concurrency and consecutive-failure circuit breaker
  let idx = 0;
  let consecutiveFailures = 0;
  let aborted = false;
  let failedBatches = 0;

  async function workerLoop() {
    while (idx < batchFiles.length && !aborted) {
      const current = batchFiles[idx++];
      try {
        await processBatchFile(current, glossary, options);
        consecutiveFailures = 0;
      } catch (err) {
        failedBatches++;
        consecutiveFailures++;
        console.error(`[${path.basename(current)}] 批次失败: ${err.message}`);
        if (consecutiveFailures >= 3) {
          aborted = true;
          console.error("连续 3 个批次失败（可能触发限额或网络异常），已安全停止并保留已完成译文。");
        }
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(concurrency, batchFiles.length) }, () => workerLoop()));

  // 3. Print updated module status
  console.log("\n--- 当前翻译进度 ---");
  cp.spawnSync("node", [WORKBENCH, "status", "--version", version], { cwd: REPO_ROOT, stdio: "inherit" });
  if (aborted || failedBatches > 0) {
    console.error(`\n提示: 本轮共有 ${failedBatches} 个批次未完成，重跑相同命令可从断点自动继续。`);
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.error("执行失败:", err.message);
  process.exit(1);
});
