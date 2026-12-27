#!/usr/bin/env node
/**
 * Zephyr 中文文档双开协作翻译工作台（纯 Node.js ESM，零外部依赖）
 *
 * 子命令：
 *   node scripts/po-workbench.mjs status
 *   node scripts/po-workbench.mjs export --module introduction --worker agy --batch-size 40 --max-batches 5
 *   node scripts/po-workbench.mjs apply work/batches/agy
 *   node scripts/po-workbench.mjs verify
 */

import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");
const VERSIONS_FILE = path.join(REPO_ROOT, "versions.json");
const WORK_DIR = path.join(REPO_ROOT, "work");
const BATCHES_DIR = path.join(WORK_DIR, "batches");
const CLAIMS_FILE = path.join(WORK_DIR, "claims.json");

function getDefaultVersion() {
  try {
    const cfg = JSON.parse(fs.readFileSync(VERSIONS_FILE, "utf8"));
    return cfg.default || "4.5.0";
  } catch {
    return "4.5.0";
  }
}

function resolveLocaleDir(version) {
  const ver = version || getDefaultVersion();
  return path.join(REPO_ROOT, "locale", ver, "zh_CN", "LC_MESSAGES");
}

function listAvailableVersions() {
  const seen = new Set();
  const list = [];
  const localeRoot = path.join(REPO_ROOT, "locale");
  if (fs.existsSync(localeRoot)) {
    for (const entry of fs.readdirSync(localeRoot, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      if (!/^\d+\.\d+\.\d+$/.test(entry.name)) continue;
      const lc = path.join(localeRoot, entry.name, "zh_CN", "LC_MESSAGES");
      if (fs.existsSync(lc) && !seen.has(entry.name)) {
        seen.add(entry.name);
        list.push(entry.name);
      }
    }
  }
  return list.sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
}

function claimKey(version, mod) {
  return version === "4.5.0" ? mod : `${version}:${mod}`;
}

function resolveBatchOutDir(worker, version) {
  return version === "4.5.0"
    ? path.join(BATCHES_DIR, worker)
    : path.join(BATCHES_DIR, worker, version);
}

// ---------------------------------------------------------------------------
// Minimal, lossless GNU gettext .po parser & serializer
// ---------------------------------------------------------------------------

function unescapePo(str) {
  let out = "";
  for (let i = 0; i < str.length; i++) {
    if (str[i] === "\\" && i + 1 < str.length) {
      const next = str[++i];
      if (next === "n") out += "\n";
      else if (next === "t") out += "\t";
      else if (next === "r") out += "\r";
      else if (next === '"') out += '"';
      else if (next === "\\") out += "\\";
      else out += "\\" + next;
    } else {
      out += str[i];
    }
  }
  return out;
}

function escapePo(str) {
  return str
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/\t/g, "\\t")
    .replace(/\r/g, "\\r")
    .replace(/\n/g, "\\n");
}

function formatPoField(keyword, value) {
  if (!value.includes("\n")) {
    return `${keyword} "${escapePo(value)}"`;
  }
  const lines = [`${keyword} ""`];
  const parts = value.split("\n");
  for (let i = 0; i < parts.length; i++) {
    const suffix = i < parts.length - 1 ? "\n" : "";
    const segment = parts[i] + suffix;
    if (segment.length > 0) {
      lines.push(`"${escapePo(segment)}"`);
    }
  }
  return lines.join("\n");
}

function extractQuoted(line) {
  const first = line.indexOf('"');
  const last = line.lastIndexOf('"');
  if (first === -1 || last <= first) return "";
  return unescapePo(line.slice(first + 1, last));
}

function parsePoFile(content) {
  const normalized = content.replace(/\r\n/g, "\n");
  const rawBlocks = normalized.split(/\n{2,}/);
  const blocks = [];

  for (const raw of rawBlocks) {
    const trimmed = raw.trim();
    if (!trimmed) continue;

    const lines = raw.split("\n");
    const comments = [];
    let msgctxt = null;
    let msgid = null;
    let msgstr = null;
    let hasPlural = false;
    let isObsolete = false;
    let currentField = null;

    for (const line of lines) {
      if (line.startsWith("#~")) {
        isObsolete = true;
        break;
      }
      if (line.startsWith("#")) {
        comments.push(line);
        continue;
      }
      if (line.startsWith("msgid_plural ") || line.startsWith("msgstr[")) {
        hasPlural = true;
        break;
      }
      if (line.startsWith("msgctxt ")) {
        currentField = "msgctxt";
        msgctxt = extractQuoted(line);
      } else if (line.startsWith("msgid ")) {
        currentField = "msgid";
        msgid = extractQuoted(line);
      } else if (line.startsWith("msgstr ")) {
        currentField = "msgstr";
        msgstr = extractQuoted(line);
      } else if (line.trimStart().startsWith('"')) {
        const piece = extractQuoted(line);
        if (currentField === "msgctxt") msgctxt += piece;
        else if (currentField === "msgid") msgid += piece;
        else if (currentField === "msgstr") msgstr += piece;
      }
    }

    const isFuzzy = comments.some((c) => /^#,.*\bfuzzy\b/.test(c));
    blocks.push({
      raw,
      comments,
      msgctxt,
      msgid,
      msgstr,
      hasPlural,
      isObsolete,
      isFuzzy,
      modified: false,
    });
  }

  return blocks;
}

function serializePoBlocks(blocks) {
  const rendered = blocks.map((b) => {
    if (!b.modified || b.hasPlural || b.isObsolete || b.msgid === null) {
      return b.raw;
    }
    const out = [];
    for (const c of b.comments) out.push(c);
    if (b.msgctxt !== null) out.push(formatPoField("msgctxt", b.msgctxt));
    out.push(formatPoField("msgid", b.msgid));
    out.push(formatPoField("msgstr", b.msgstr ?? ""));
    return out.join("\n");
  });
  return rendered.join("\n\n") + "\n";
}

function removeFuzzyFlag(comments) {
  return comments
    .map((line) => {
      if (!line.startsWith("#,")) return line;
      const flags = line
        .slice(2)
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s && s !== "fuzzy");
      return flags.length > 0 ? `#, ${flags.join(", ")}` : null;
    })
    .filter((x) => x !== null);
}

// ---------------------------------------------------------------------------
// Skip heuristics & RST/Sphinx validator/fixer
// ---------------------------------------------------------------------------

function shouldSkipTranslation(msgid) {
  if (!msgid) return true;
  const s = msgid.trim();
  if (!s) return true;

  // No ASCII letters at all (numbers, versions, punctuation, symbols)
  if (!/[A-Za-z]/.test(s)) return true;

  // Pure URL or email
  if (/^(https?:\/\/\S+|\S+@\S+\.\S+)$/.test(s)) return true;

  // Single code/macro/path/file token without spaces
  if (!/\s/.test(s)) {
    if (/^[A-Z0-9_]{2,}$/.test(s)) return true; // CONFIG_FOO, GPIO_ACTIVE_HIGH
    if (/^[a-z0-9_.-]+\.(c|h|py|rst|dts|dtsi|overlay|conf|yaml|yml|json|cmake|txt|sh)$/i.test(s)) return true;
    if (/^:?[a-z0-9_:-]+:`[^`]+`$/.test(s)) return true; // pure Sphinx role
    if (/^``[^`]+``$/.test(s)) return true; // pure inline literal
    if (/^\|[^|]+\|$/.test(s)) return true; // pure substitution
    if (/^[a-zA-Z0-9_./:-]+$/.test(s) && (s.includes("_") || s.includes("/") || s.includes("::"))) {
      return true;
    }
  }

  return false;
}

const TOKEN_REGEX =
  /(``[^`]+``|:[a-zA-Z0-9_:-]+:`[^`]+`|`[^`]+`_?_?|\*\*[^*\n]+\*\*|\*[^*\n]+\*)/g;

const CJK_CHAR_RE = /[\u4e00-\u9fff]/;
const CJK_PUNCT_RE = /[（）、，。：；《》“”‘’【】！？—…]/;

/**
 * Automatically inserts required RST whitespace between CJK characters /
 * full-width CJK punctuation and inline markup delimiters without touching
 * interior token text.
 * - Between Han characters and markup: insert a normal ASCII space " ".
 * - Between full-width CJK punctuation and markup: insert an escaped RST
 *   space "\ " (valid Docutils boundary that renders with zero visible gap).
 */
function fixCjkRstSpacing(text) {
  const parts = text.split(TOKEN_REGEX);

  for (let i = 1; i < parts.length; i += 2) {
    let prev = parts[i - 1] ?? "";
    let next = parts[i + 1] ?? "";

    if (prev.length > 0) {
      const lastChar = prev[prev.length - 1];
      if (CJK_CHAR_RE.test(lastChar)) {
        prev = prev + " ";
      } else if (CJK_PUNCT_RE.test(lastChar)) {
        prev = prev + "\\ ";
      }
      parts[i - 1] = prev;
    }

    if (next.length > 0) {
      const firstChar = next[0];
      if (CJK_CHAR_RE.test(firstChar)) {
        next = " " + next;
      } else if (CJK_PUNCT_RE.test(firstChar)) {
        next = "\\ " + next;
      }
      parts[i + 1] = next;
    }
  }
  return parts.join("");
}

function findRstBoundaryIssues(text) {
  const issues = [];
  const parts = text.split(TOKEN_REGEX);
  for (let i = 1; i < parts.length; i += 2) {
    const token = parts[i];
    const prev = parts[i - 1] ?? "";
    const next = parts[i + 1] ?? "";
    if (prev.length > 0) {
      const last = prev[prev.length - 1];
      if (CJK_CHAR_RE.test(last) || CJK_PUNCT_RE.test(last)) {
        issues.push(`标记前缺少空格或 \\ : "${last}${token.slice(0, 20)}"`);
      }
    }
    if (next.length > 0) {
      const first = next[0];
      if (CJK_CHAR_RE.test(first) || CJK_PUNCT_RE.test(first)) {
        issues.push(`标记后缺少空格或 \\ : "${token.slice(-20)}${first}"`);
      }
    }
  }
  return issues;
}

function extractRoleTargets(text) {
  const re = /:([a-zA-Z0-9_:-]+):`([^`]+)`/g;
  const targets = [];
  let m;
  while ((m = re.exec(text)) !== null) {
    const role = m[1];
    const body = m[2];
    const angle = body.match(/<([^<>]+)>\s*$/);
    const target = angle ? angle[1].trim() : body.trim();
    targets.push(`${role}:${target}`);
  }
  return targets.sort();
}

function extractInlineCodes(text) {
  const re = /``([^`]+)``/g;
  const items = [];
  let m;
  while ((m = re.exec(text)) !== null) {
    items.push(m[1]);
  }
  return items.sort();
}

function extractPlaceholders(text) {
  const items = [];
  const re = /(%\([a-zA-Z0-9_]+\)[sdif]|%[sdif]|\|[a-zA-Z0-9_.-]+\|)/g;
  let m;
  while ((m = re.exec(text)) !== null) {
    items.push(m[1]);
  }
  return items.sort();
}

function arraysEqual(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

function validateAndFixRst(src, rawZh) {
  const errors = [];
  if (typeof rawZh !== "string" || !rawZh.trim()) {
    return { ok: false, fixed: rawZh, errors: ["译文为空"] };
  }

  const fixed = fixCjkRstSpacing(rawZh);

  // 1. Check Sphinx role targets
  const srcRoles = extractRoleTargets(src);
  const zhRoles = extractRoleTargets(fixed);
  if (!arraysEqual(srcRoles, zhRoles)) {
    errors.push(
      `Sphinx 角色目标不匹配: 原文=[${srcRoles.join(", ")}] vs 译文=[${zhRoles.join(", ")}]`
    );
  }

  // 2. Check inline literal code blocks ``...``
  const srcCodes = extractInlineCodes(src);
  const zhCodes = extractInlineCodes(fixed);
  if (!arraysEqual(srcCodes, zhCodes)) {
    errors.push(
      `行内代码 \`\`...\`\` 不匹配: 原文=[${srcCodes.join(", ")}] vs 译文=[${zhCodes.join(", ")}]`
    );
  }

  // 3. Check format placeholders & substitutions
  const srcPh = extractPlaceholders(src);
  const zhPh = extractPlaceholders(fixed);
  if (!arraysEqual(srcPh, zhPh)) {
    errors.push(
      `占位符/替换变量不匹配: 原文=[${srcPh.join(", ")}] vs 译文=[${zhPh.join(", ")}]`
    );
  }

  // 4. Backtick parity check (allow odd count only when source itself has the exact same odd count)
  const srcBackticks = (src.match(/`/g) || []).length;
  const zhBackticks = (fixed.match(/`/g) || []).length;
  if (zhBackticks % 2 !== 0 && zhBackticks !== srcBackticks) {
    errors.push(`反引号数量为奇数 (${zhBackticks}, 原文=${srcBackticks})，存在未闭合标记`);
  }

  return { ok: errors.length === 0, fixed, errors };
}

// ---------------------------------------------------------------------------
// File traversal & helpers
// ---------------------------------------------------------------------------

function walkPoFiles(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walkPoFiles(full, out);
    else if (entry.isFile() && entry.name.endsWith(".po")) out.push(full);
  }
  return out.sort();
}

function getRelPoPath(absPath, localeDir) {
  return path.relative(localeDir, absPath).split(path.sep).join("/");
}

function getTopModule(relPoPath) {
  const parts = relPoPath.split("/");
  if (parts.length === 1) return parts[0].replace(/\.po$/, "");
  return parts[0];
}

function entryKey(relPoPath, msgctxt, msgid) {
  return crypto
    .createHash("sha1")
    .update(`${relPoPath}\0${msgctxt ?? ""}\0${msgid}`)
    .digest("hex")
    .slice(0, 12);
}

function loadClaims() {
  if (!fs.existsSync(CLAIMS_FILE)) return {};
  return JSON.parse(fs.readFileSync(CLAIMS_FILE, "utf8"));
}

function saveClaims(claims) {
  fs.mkdirSync(path.dirname(CLAIMS_FILE), { recursive: true });
  fs.writeFileSync(CLAIMS_FILE, JSON.stringify(claims, null, 2) + "\n", "utf8");
}

function parseArgs(argv) {
  const cmd = argv[0];
  const positional = [];
  const flags = {};
  for (let i = 1; i < argv.length; i++) {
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
    } else {
      positional.push(arg);
    }
  }
  return { cmd, positional, flags };
}

// ---------------------------------------------------------------------------
// Commands
// ---------------------------------------------------------------------------

function cmdStatus(flags = {}) {
  const version = flags.version || getDefaultVersion();
  const localeDir = resolveLocaleDir(version);
  const files = walkPoFiles(localeDir);
  if (files.length === 0) {
    console.log(`当前 ${path.relative(REPO_ROOT, localeDir)} 下暂无 .po 文件（版本 ${version}）。`);
    console.log(`请先运行 GitHub Actions「Extract PO Catalogs」或本地 scripts/extract_po.py --version ${version} 提取模板。`);
    return;
  }

  const stats = new Map();
  let grandTotal = 0;
  let grandTranslated = 0;
  let grandTodo = 0;
  let grandSkipped = 0;

  for (const file of files) {
    const rel = getRelPoPath(file, localeDir);
    const mod = getTopModule(rel);
    if (!stats.has(mod)) {
      stats.set(mod, { files: 0, total: 0, translated: 0, todo: 0, skipped: 0 });
    }
    const s = stats.get(mod);
    s.files++;

    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      s.total++;
      grandTotal++;
      if (shouldSkipTranslation(b.msgid)) {
        s.skipped++;
        grandSkipped++;
      } else if (b.msgstr && b.msgstr.trim() && !b.isFuzzy) {
        s.translated++;
        grandTranslated++;
      } else {
        s.todo++;
        grandTodo++;
      }
    }
  }

  const claims = loadClaims();
  console.log(`[Zephyr v${version}] (${path.relative(REPO_ROOT, localeDir)})`);
  console.log("模块".padEnd(18) + "文件".padStart(6) + "已翻".padStart(8) + "待翻".padStart(8) + "跳过".padStart(8) + "进度".padStart(9) + "  领用");
  console.log("-".repeat(70));
  for (const [mod, s] of [...stats.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
    const effective = s.translated + s.todo;
    const pct = effective === 0 ? "100.0%" : `${((s.translated / effective) * 100).toFixed(1)}%`;
    const owner = claims[claimKey(version, mod)]?.worker || "-";
    console.log(
      mod.padEnd(18) +
        String(s.files).padStart(6) +
        String(s.translated).padStart(8) +
        String(s.todo).padStart(8) +
        String(s.skipped).padStart(8) +
        pct.padStart(9) +
        `  ${owner}`
    );
  }
  console.log("-".repeat(70));
  const grandEff = grandTranslated + grandTodo;
  const grandPct = grandEff === 0 ? "100.0%" : `${((grandTranslated / grandEff) * 100).toFixed(1)}%`;
  console.log(
    "TOTAL".padEnd(18) +
      String(files.length).padStart(6) +
      String(grandTranslated).padStart(8) +
      String(grandTodo).padStart(8) +
      String(grandSkipped).padStart(8) +
      grandPct.padStart(9)
  );
}

function cmdExport(flags) {
  const version = flags.version || getDefaultVersion();
  const localeDir = resolveLocaleDir(version);
  const mod = flags.module;
  const prefix = flags.prefix || null;
  const onlyTopIndex = Boolean(flags["only-top-index"]);
  const worker = flags.worker || "agy";
  const batchSize = Number(flags["batch-size"] || 40);
  const maxBatches = Number(flags["max-batches"] || 10);
  const force = Boolean(flags.force);
  const dedupe = Boolean(flags.dedupe);

  if (!mod && !prefix && !onlyTopIndex) {
    console.error("错误: 请指定 --module <模块名>、--prefix <路径前缀> 或 --only-top-index");
    process.exit(1);
  }

  const label = onlyTopIndex
    ? "top_index"
    : prefix
      ? prefix.replace(/[\\/]+/g, "_")
      : mod;

  const claims = loadClaims();
  const ck = mod ? claimKey(version, mod) : null;
  if (mod && !prefix && !onlyTopIndex && claims[ck] && claims[ck].worker !== worker && !force) {
    console.error(
      `冲突: [${version}] 模块 "${mod}" 当前已被 worker "${claims[ck].worker}" 领用（${claims[ck].updatedAt}）。` +
        `\n如确认接管请加 --force，或选择其他模块实现 agy / codex 无冲突双开。`
    );
    process.exit(1);
  }

  let files = walkPoFiles(localeDir);
  if (onlyTopIndex) {
    files = files.filter((f) => {
      const rel = getRelPoPath(f, localeDir);
      return rel === "index.po" || /^[^/]+\/index\.po$/.test(rel);
    });
  } else if (prefix) {
    const norm = prefix.replace(/\\/g, "/");
    files = files.filter((f) => getRelPoPath(f, localeDir).startsWith(norm));
  } else {
    files = files.filter((f) => getTopModule(getRelPoPath(f, localeDir)) === mod);
  }

  if (files.length === 0) {
    console.error(`[${version}] 未找到匹配 "${label}" 的 .po 文件。`);
    process.exit(1);
  }

  const items = [];
  const seenKeys = new Set();
  for (const file of files) {
    const rel = getRelPoPath(file, localeDir);
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (shouldSkipTranslation(b.msgid)) continue;
      if (b.msgstr && b.msgstr.trim() && !b.isFuzzy) continue;

      if (dedupe) {
        const dk = `${b.msgctxt ?? ""}\0${b.msgid}`;
        if (seenKeys.has(dk)) continue;
        seenKeys.add(dk);
      }

      items.push({
        id: entryKey(rel, b.msgctxt, b.msgid),
        file: rel,
        ...(b.msgctxt !== null ? { ctx: b.msgctxt } : {}),
        en: b.msgid,
        zh: "",
      });
    }
  }

  if (items.length === 0) {
    console.log(`[${version}] 范围 "${label}" 已全部翻译完成，无待导出条目。`);
    return;
  }

  const outDir = resolveBatchOutDir(worker, version);
  fs.mkdirSync(outDir, { recursive: true });

  // Clean previous batches with the same label prefix to avoid applying stale files
  for (const old of fs.readdirSync(outDir)) {
    if (old.startsWith(`${label}_`) && old.endsWith(".json")) {
      fs.unlinkSync(path.join(outDir, old));
    }
  }

  let written = 0;
  for (let i = 0; i < items.length && written < maxBatches; i += batchSize) {
    const slice = items.slice(i, i + batchSize);
    written++;
    const batchName = `${label}_${String(written).padStart(3, "0")}.json`;
    const batchPath = path.join(outDir, batchName);
    const payload = {
      version,
      module: label,
      worker,
      batch: written,
      instructions:
        "按 config/glossary.json 翻译每条 en -> zh；保留所有 Sphinx 角色目标、行内代码 ``...`` 与占位符；完成后运行 node scripts/po-workbench.mjs apply 回写。",
      items: slice,
    };
    fs.writeFileSync(batchPath, JSON.stringify(payload, null, 2) + "\n", "utf8");
  }

  if (mod && !prefix && !onlyTopIndex) {
    claims[ck] = { worker, version, updatedAt: new Date().toISOString() };
    saveClaims(claims);
  }

  console.log(
    `[${version}] 已为 [${worker}] 导出 "${label}" 共 ${written} 个批次文件到 ${path.relative(REPO_ROOT, outDir)}（总待翻 ${items.length} 条，本次导出 ${Math.min(items.length, written * batchSize)} 条）。`
  );
}

function cmdApply(positional, flags) {
  const target = positional[0];
  const strict = Boolean(flags.strict);
  const explicitVersion = flags.version || null;
  if (!target) {
    console.error("错误: 请指定要回写的批次文件或目录，例如: apply work/batches/agy");
    process.exit(1);
  }

  const absTarget = path.resolve(REPO_ROOT, target);
  if (!fs.existsSync(absTarget)) {
    console.error(`错误: 路径不存在: ${target}`);
    process.exit(1);
  }

  const batchFiles = fs.statSync(absTarget).isDirectory()
    ? fs
        .readdirSync(absTarget)
        .filter((f) => f.endsWith(".json"))
        .sort()
        .map((f) => path.join(absTarget, f))
    : [absTarget];

  // Group valid translations by (version, relative .po path)
  const updatesByVersion = new Map();
  let totalChecked = 0;
  let totalValid = 0;
  let totalFailed = 0;
  let totalUnfilled = 0;
  const failures = [];

  for (const bf of batchFiles) {
    const data = JSON.parse(fs.readFileSync(bf, "utf8"));
    const batchVersion = data.version || explicitVersion || getDefaultVersion();
    if (explicitVersion && data.version && explicitVersion !== data.version) {
      console.error(
        `错误: 批次文件 ${path.relative(REPO_ROOT, bf)} 属于版本 ${data.version}，与 --version ${explicitVersion} 冲突！`
      );
      process.exit(1);
    }
    if (!updatesByVersion.has(batchVersion)) updatesByVersion.set(batchVersion, new Map());
    const updatesByFile = updatesByVersion.get(batchVersion);

    for (const item of data.items || []) {
      if (!item.zh || !item.zh.trim()) {
        totalUnfilled++;
        continue;
      }
      totalChecked++;
      const res = validateAndFixRst(item.en, item.zh);
      if (!res.ok) {
        totalFailed++;
        failures.push({
          batch: path.relative(REPO_ROOT, bf),
          id: item.id,
          file: item.file,
          errors: res.errors,
        });
        continue;
      }
      totalValid++;
      if (!updatesByFile.has(item.file)) updatesByFile.set(item.file, new Map());
      updatesByFile.get(item.file).set(item.id, res.fixed);
    }
  }

  if (failures.length > 0) {
    console.error(`\n发现 ${failures.length} 条 RST 校验不通过：`);
    for (const f of failures.slice(0, 30)) {
      console.error(`  - [${f.batch}] #${f.id} (${f.file}): ${f.errors.join(" ; ")}`);
    }
    if (failures.length > 30) {
      console.error(`  ... 另有 ${failures.length - 30} 条错误`);
    }
    if (strict) {
      console.error("\n--strict 模式下存在校验失败，已中止回写。");
      process.exit(1);
    }
  }

  let writtenEntries = 0;
  let touchedFiles = 0;

  for (const [ver, updatesByFile] of updatesByVersion.entries()) {
    const localeDir = resolveLocaleDir(ver);
    for (const [relPo, idMap] of updatesByFile.entries()) {
      const absPo = path.join(localeDir, relPo);
      if (!fs.existsSync(absPo)) {
        console.warn(`警告: [${ver}] 目标 .po 不存在，已跳过: ${relPo}`);
        continue;
      }
      const blocks = parsePoFile(fs.readFileSync(absPo, "utf8"));
      let changed = false;
      for (const b of blocks) {
        if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
        const k = entryKey(relPo, b.msgctxt, b.msgid);
        if (idMap.has(k)) {
          const nextStr = idMap.get(k);
          if (b.msgstr !== nextStr || b.isFuzzy) {
            b.msgstr = nextStr;
            b.comments = removeFuzzyFlag(b.comments);
            b.isFuzzy = false;
            b.modified = true;
            changed = true;
            writtenEntries++;
          }
        }
      }
      if (changed) {
        fs.writeFileSync(absPo, serializePoBlocks(blocks), "utf8");
        touchedFiles++;
      }
    }
  }

  console.log(
    `\n回写完成: 检查 ${totalChecked} 条 | 通过 ${totalValid} 条 | 失败 ${totalFailed} 条 | 未填 ${totalUnfilled} 条 | 实际写入 ${writtenEntries} 条（更新 ${touchedFiles} 个 .po 文件）。`
  );
  if (totalFailed > 0) process.exitCode = 2;
}

function verifySingleVersion(version) {
  const localeDir = resolveLocaleDir(version);
  const files = walkPoFiles(localeDir);
  let checked = 0;
  let failed = 0;

  for (const file of files) {
    const rel = getRelPoPath(file, localeDir);
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (!b.msgstr || !b.msgstr.trim() || b.isFuzzy) continue;
      checked++;
      const res = validateAndFixRst(b.msgid, b.msgstr);
      const boundaryIssues = findRstBoundaryIssues(b.msgstr);
      const allErrors = [...res.errors, ...boundaryIssues];
      if (allErrors.length > 0) {
        failed++;
        if (failed <= 50) {
          console.error(`[FAIL][${version}] ${rel} #${entryKey(rel, b.msgctxt, b.msgid)}: ${allErrors.join(" ; ")}`);
        }
      }
    }
  }

  console.log(`[${version}] 全仓校验完成: 共检查 ${files.length} 个 .po 文件 / ${checked} 条译文，失败 ${failed} 条。`);
  if (files.length === 0 || checked === 0) {
    console.error(`[FAIL][${version}] 未找到有效 .po 译文目录或译文条数为 0: ${path.relative(REPO_ROOT, localeDir)}`);
    return failed + 1;
  }
  return failed;
}

function cmdVerify(flags = {}) {
  if (flags.all) {
    const versions = listAvailableVersions();
    let totalFailed = 0;
    try {
      const cfg = JSON.parse(fs.readFileSync(VERSIONS_FILE, "utf8"));
      for (const item of cfg.versions || []) {
        if (item.published !== false && item.version && !versions.includes(item.version)) {
          console.error(`[FAIL] versions.json 已发布版本 ${item.version} 缺少 locale/${item.version}/zh_CN/LC_MESSAGES/ 目录。`);
          totalFailed++;
        }
      }
    } catch {}
    if (versions.length === 0) {
      console.error("[FAIL] locale/ 下未发现任何版本目录。");
      process.exit(1);
    }
    for (const ver of versions) {
      totalFailed += verifySingleVersion(ver);
    }
    if (totalFailed > 0) process.exit(1);
    return;
  }
  const version = flags.version || getDefaultVersion();
  const failed = verifySingleVersion(version);
  if (failed > 0) process.exit(1);
}

function cmdFix(flags = {}) {
  const version = flags.version || getDefaultVersion();
  const localeDir = resolveLocaleDir(version);
  const files = walkPoFiles(localeDir);
  let fixedCount = 0;
  let touchedFiles = 0;

  for (const file of files) {
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    let changed = false;
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (!b.msgstr || !b.msgstr.trim() || b.isFuzzy) continue;
      const fixed = fixCjkRstSpacing(b.msgstr);
      if (fixed !== b.msgstr) {
        b.msgstr = fixed;
        b.modified = true;
        changed = true;
        fixedCount++;
      }
    }
    if (changed) {
      fs.writeFileSync(file, serializePoBlocks(blocks), "utf8");
      touchedFiles++;
    }
  }

  console.log(`[${version}] 全仓 RST 边界修复完成: 修复 ${fixedCount} 条译文（更新 ${touchedFiles} 个 .po 文件）。`);
}

function cmdPropagate(flags = {}) {
  const version = flags.version || getDefaultVersion();
  const localeDir = resolveLocaleDir(version);
  const mod = flags.module || null;
  let files = walkPoFiles(localeDir);
  if (mod) {
    files = files.filter((f) => getTopModule(getRelPoPath(f, localeDir)) === mod);
  }
  const dict = new Map();
  for (const file of files) {
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (!b.msgstr || !b.msgstr.trim() || b.isFuzzy) continue;
      const dk = `${b.msgctxt ?? ""}\0${b.msgid}`;
      if (!dict.has(dk)) dict.set(dk, b.msgstr);
    }
  }

  let filled = 0;
  let touched = 0;
  for (const file of files) {
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    let changed = false;
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (shouldSkipTranslation(b.msgid)) continue;
      if (b.msgstr && b.msgstr.trim() && !b.isFuzzy) continue;
      const dk = `${b.msgctxt ?? ""}\0${b.msgid}`;
      if (dict.has(dk)) {
        const res = validateAndFixRst(b.msgid, dict.get(dk));
        if (res.ok) {
          b.msgstr = res.fixed;
          b.comments = removeFuzzyFlag(b.comments);
          b.isFuzzy = false;
          b.modified = true;
          changed = true;
          filled++;
        }
      }
    }
    if (changed) {
      fs.writeFileSync(file, serializePoBlocks(blocks), "utf8");
      touched++;
    }
  }
  console.log(`[${version}] 同模块去重回填完成${mod ? ` (${mod})` : ""}: 填充 ${filled} 条重复译文（更新 ${touched} 个 .po 文件）。`);
}

function cmdSeedTm(flags = {}) {
  const fromVer = flags.from || "4.5.0";
  const toVer = flags.to;
  if (!toVer) {
    console.error("错误: 请指定目标版本，例如: seed-tm --from 4.5.0 --to 3.7.0");
    process.exit(1);
  }
  const fromDir = resolveLocaleDir(fromVer);
  const toDir = resolveLocaleDir(toVer);
  const fromFiles = walkPoFiles(fromDir);
  const toFiles = walkPoFiles(toDir);

  if (fromFiles.length === 0) {
    console.error(`错误: 来源版本 ${fromVer} 在 ${path.relative(REPO_ROOT, fromDir)} 下无 .po 文件。`);
    process.exit(1);
  }
  if (toFiles.length === 0) {
    console.error(`错误: 目标版本 ${toVer} 在 ${path.relative(REPO_ROOT, toDir)} 下无 .po 文件。`);
    process.exit(1);
  }

  // Build verified Translation Memory from source version (never read fuzzy/empty)
  const exactDocTm = new Map(); // relPo\0ctx\0msgid -> msgstr
  const crossDocTm = new Map(); // ctx\0msgid -> Set<msgstr>
  let tmSourceEntries = 0;

  for (const file of fromFiles) {
    const rel = getRelPoPath(file, fromDir);
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (!b.msgstr || !b.msgstr.trim() || b.isFuzzy) continue;
      tmSourceEntries++;
      const exactKey = `${rel}\0${b.msgctxt ?? ""}\0${b.msgid}`;
      if (!exactDocTm.has(exactKey)) exactDocTm.set(exactKey, b.msgstr);

      const crossKey = `${b.msgctxt ?? ""}\0${b.msgid}`;
      if (!crossDocTm.has(crossKey)) crossDocTm.set(crossKey, new Set());
      crossDocTm.get(crossKey).add(b.msgstr);
    }
  }

  let exactMatched = 0;
  let crossUniqueMatched = 0;
  let crossAmbiguousSkipped = 0;
  let validationRejected = 0;
  let unmatched = 0;
  let alreadyTranslated = 0;
  let touchedFiles = 0;

  for (const file of toFiles) {
    const rel = getRelPoPath(file, toDir);
    const blocks = parsePoFile(fs.readFileSync(file, "utf8"));
    let changed = false;

    for (const b of blocks) {
      if (b.isObsolete || b.hasPlural || b.msgid === null || b.msgid === "") continue;
      if (shouldSkipTranslation(b.msgid)) continue;
      if (b.msgstr && b.msgstr.trim() && !b.isFuzzy) {
        alreadyTranslated++;
        continue;
      }

      const exactKey = `${rel}\0${b.msgctxt ?? ""}\0${b.msgid}`;
      const crossKey = `${b.msgctxt ?? ""}\0${b.msgid}`;
      let candidate = null;
      let matchType = null;

      if (exactDocTm.has(exactKey)) {
        candidate = exactDocTm.get(exactKey);
        matchType = "exact";
      } else if (crossDocTm.has(crossKey)) {
        const candidates = crossDocTm.get(crossKey);
        if (candidates.size === 1) {
          candidate = [...candidates][0];
          matchType = "cross";
        } else {
          crossAmbiguousSkipped++;
          continue;
        }
      } else {
        unmatched++;
        continue;
      }

      const res = validateAndFixRst(b.msgid, candidate);
      if (!res.ok || findRstBoundaryIssues(res.fixed).length > 0) {
        validationRejected++;
        continue;
      }

      b.msgstr = res.fixed;
      b.comments = removeFuzzyFlag(b.comments);
      b.isFuzzy = false;
      b.modified = true;
      changed = true;
      if (matchType === "exact") exactMatched++;
      else crossUniqueMatched++;
    }

    if (changed) {
      fs.writeFileSync(file, serializePoBlocks(blocks), "utf8");
      touchedFiles++;
    }
  }

  const totalSeeded = exactMatched + crossUniqueMatched;
  const totalCandidates = totalSeeded + crossAmbiguousSkipped + validationRejected + unmatched;
  const reusePct = totalCandidates === 0 ? "0.0%" : `${((totalSeeded / totalCandidates) * 100).toFixed(1)}%`;

  console.log(`\n翻译记忆库迁移完成: v${fromVer} (${tmSourceEntries} 条已审译文) -> v${toVer}`);
  console.log(`  - 同文档精确复用: ${exactMatched}`);
  console.log(`  - 跨文档唯一复用: ${crossUniqueMatched}`);
  console.log(`  - 跨文档多义跳过: ${crossAmbiguousSkipped}`);
  console.log(`  - RST 校验拦截:   ${validationRejected}`);
  console.log(`  - 未匹配待翻译:   ${unmatched}`);
  console.log(`  - 原已译跳过:     ${alreadyTranslated}`);
  console.log(`  - 本轮总复用率:   ${reusePct}（写入 ${totalSeeded} 条，更新 ${touchedFiles} 个 .po 文件）`);
}

// ---------------------------------------------------------------------------
// Entrypoint
// ---------------------------------------------------------------------------

const { cmd, positional, flags } = parseArgs(process.argv.slice(2));
if (cmd === "status") cmdStatus(flags);
else if (cmd === "export") cmdExport(flags);
else if (cmd === "apply") cmdApply(positional, flags);
else if (cmd === "verify") cmdVerify(flags);
else if (cmd === "fix") cmdFix(flags);
else if (cmd === "propagate") cmdPropagate(flags);
else if (cmd === "seed-tm") cmdSeedTm(flags);
else {
  console.log(`用法:
  node scripts/po-workbench.mjs status [--version 4.5.0]
  node scripts/po-workbench.mjs export [--version 4.5.0] --module <name> --worker <agy|codex> [--batch-size 40] [--max-batches 10] [--dedupe]
  node scripts/po-workbench.mjs apply <batch.json | dir> [--version 4.5.0] [--strict]
  node scripts/po-workbench.mjs propagate [--version 4.5.0] [--module <name>]
  node scripts/po-workbench.mjs seed-tm --from 4.5.0 --to 3.7.0
  node scripts/po-workbench.mjs fix [--version 4.5.0]
  node scripts/po-workbench.mjs verify [--version 4.5.0 | --all]`);
}
