#!/usr/bin/env node
/**
 * Generate curated localized Chinese SVG diagrams for core Zephyr architecture
 * and workflow figures while preserving C identifiers, Kconfig/DTS symbols,
 * filenames, and protocol acronyms for easy source-code cross-referencing.
 *
 * Usage:
 *   node scripts/generate-zh-svgs.mjs --src-dir .work/svg_audit
 *   node scripts/generate-zh-svgs.mjs --src-dir .work/zephyr/doc
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");
const OUT_ROOT = path.join(REPO_ROOT, "overlay", "images_zh");

const CJK_SANS = "'Noto Sans CJK SC', 'PingFang SC', 'Microsoft YaHei', Helvetica, Arial, sans-serif";

// Curated replacements per SVG: each entry is [exactOldText, newText].
// Longer/more specific strings MUST come before shorter substrings.
const SVG_SPECS = {
  "kernel/drivers/device_driver_model.svg": {
    replacements: [
      ["Instance 1 of Device Driver 1", "设备驱动 1 实例 1"],
      ["Instance 2 of Device Driver 1", "设备驱动 1 实例 2"],
      ["Instance 1 of Device Driver 2", "设备驱动 2 实例 1"],
      ["Instance 1 of Device Driver 3", "设备驱动 3 实例 1"],
      ["Device Driver Implementations", "设备驱动实现"],
      ["Device Driver Instances", "设备驱动实例"],
      ["Device Driver APIs", "设备驱动 API"],
      ["Device Driver 1", "设备驱动 1"],
      ["Device Driver 2", "设备驱动 2"],
      ["Device Driver 3", "设备驱动 3"],
      ["Subsystem 1", "子系统 1"],
      ["Subsystem 2", "子系统 2"],
      ["API Impl 1", "API 实现 1"],
      ["API Impl 2", "API 实现 2"],
      ["API Impl 3", "API 实现 3"],
      ["Generic<br />Type API", "通用<br />类型 API"],
      ["Generic Type API", "通用类型 API"],
      ["Generic", "通用"],
      ["Type API", "类型 API"],
      ["Application", "应用程序"],
    ],
  },

  "kernel/services/threads/thread_states.svg": {
    centerDrawioLabels: true,
    replacements: [
      ["I/O or event completion", "I/O 或事件完成"],
      ["I/O or event wait", "等待 I/O 或事件"],
      ["Terminated", "终止 (Terminated)"],
      ["Suspended", "挂起 (Suspended)"],
      ["Running", "运行 (Running)"],
      ["Waiting", "等待 (Waiting)"],
      ["Ready", "就绪 (Ready)"],
      ["New", "新建 (New)"],
      ["dispatch", "调度 (dispatch)"],
      ["interrupt", "中断 (interrupt)"],
      ["suspend", "挂起 (suspend)"],
      ["resume", "恢复 (resume)"],
      ["abort", "中止 (abort)"],
      ["start", "启动 (start)"],
    ],
  },

  "kernel/services/threads/priorities.svg": {
    replacements: [
      ["cooperative threads", "协作式线程 (Cooperative)"],
      ["preemptible threads", "可抢占线程 (Preemptible)"],
      ["Higher priority", "更高优先级"],
      ["Lower priority", "更低优先级"],
      ["Idle thread", "空闲线程 (Idle)"],
    ],
  },

  "kernel/services/scheduling/cooperative.svg": {
    centerDrawioLabels: true,
    replacements: [
      ["ISR makes the high priority<br />Thread ready", "ISR 使高优先级<br />线程就绪"],
      ["ISR makes the high priority", "ISR 使高优先级"],
      ["Thread ready", "线程就绪"],
      ["Low priority thread relinquishes<br />the CPU", "低优先级线程主动<br />让出 CPU"],
      ["Low priority thread relinquishes", "低优先级线程主动"],
      ["the CPU", "让出 CPU"],
      ["Thread Priority", "线程优先级"],
      ["Thread 1", "线程 1"],
      ["Thread 2", "线程 2"],
      ["Ready", "就绪 (Ready)"],
      ["Time", "时间"],
      ["High", "高"],
      ["Low", "低"],
    ],
  },

  "kernel/services/scheduling/preemptive.svg": {
    centerDrawioLabels: true,
    replacements: [
      ["Thread Priority", "线程优先级"],
      ["Preemption", "抢占 (Preemption)"],
      ["Completion", "完成 (Completion)"],
      ["Thread 1", "线程 1"],
      ["Thread 2", "线程 2"],
      ["Thread 3", "线程 3"],
      ["Time", "时间"],
      ["High", "高"],
      ["Low", "低"],
    ],
  },

  "kernel/services/scheduling/timeslicing.svg": {
    centerDrawioLabels: true,
    replacements: [
      ["Thread Priority", "线程优先级"],
      ["Time Slice", "时间片 (Time Slice)"],
      ["Preemption", "抢占 (Preemption)"],
      ["Completion", "完成 (Completion)"],
      ["Thread 1", "线程 1"],
      ["Thread 2", "线程 2"],
      ["Thread 3", "线程 3"],
      ["Thread 4", "线程 4"],
      ["Time", "时间"],
      ["High", "高"],
      ["Low", "低"],
    ],
  },

  "kernel/services/smp/smpinit.svg": {
    replacements: [
      ["Core/device", "内核/设备"],
      ["initialization", "初始化"],
      [">init<", ">初始化<"],
      [">stack<", ">栈<"],
    ],
  },

  "build/dts/zephyr_dt_build_flow.svg": {
    replacements: [
      ["Zephyr and application source code files", "Zephyr 与应用程序源代码文件"],
      ["Devicetree bindings", "Devicetree Bindings"],
      ["Devicetree source", "Devicetree 源文件"],
      ["Generated C header", "生成的 C 头文件"],
    ],
  },

  "build/dts/zephyr_dt_inputs_outputs.svg": {
    replacements: [
      ["Devicetree overlays:", "Devicetree Overlays："],
      ["optional DTS format files", "可选 DTS 格式文件，"],
      ["which override", "用于覆盖"],
      ["In board directory.", "位于开发板目录中，"],
      ["In board directory", "位于开发板目录中"],
      ['The "base" devicetree.', "基础 Devicetree 文件。"],
      ["Includes SoC", "包含 SoC 的"],
      ["file,", "文件，"],
      ["may include other files.", "也可包含其他文件。"],
      ["Devicetree bindings:", "Devicetree Bindings："],
      ["contain rules for devicetree's", "定义 Devicetree 内容的"],
      ["contents.", "校验与生成规则。"],
      ["Devicetree scripts in", "Devicetree 脚本目录："],
      ["Intermediate output in", "中间产物目录："],
      [". C preprocessor output of including", "。包含以下文件经 C 预处理后的输出："],
      ["and overlays.", "及 Overlays。"],
      ["Generated C header files, in", "生成的 C 头文件，位于"],
      ["Access these via", "通过以下头文件访问："],
      ["Generated C headers", "生成的 C 头文件"],
      ["Final merged devicetree in", "最终合并的 Devicetree，位于"],
      [". Useful for debugging. Passed to", "，便于调试。若已安装则传给"],
      ["if it is installed.", "进行检查。"],
      ["(optional, just for errors/warnings)", "（可选，仅用于检查错误/警告）"],
    ],
  },

  "build/dts/zephyr_dt_i2c_high_level.svg": {
    replacements: [
      ["I2C bus controller", "I2C 总线控制器"],
      ["I2C peripheral 1", "I2C 外设 1"],
      ["I2C peripheral 2", "I2C 外设 2"],
      ["I2C peripheral 3", "I2C 外设 3"],
    ],
  },

  "build/sysbuild/sysbuild.svg": {
    replacements: [
      ["Board specific build", "开发板专用构建"],
      ["Sample specific build", "示例专用构建"],
      ["Board / sample Kconfig", "开发板 / 示例 Kconfig"],
      ["Board / sample CMake", "开发板 / 示例 CMake"],
      ["&lt;app&gt; CMake build", "&lt;app&gt; CMake 构建"],
      ["MCUboot build", "MCUboot 构建"],
      ["&lt;app&gt; settings", "&lt;app&gt; 配置"],
      ["mcuboot settings", "MCUboot 配置"],
      ["Bootloader settings", "Bootloader 配置"],
      ["Other settings", "其他配置"],
      ["Extra image", "额外镜像"],
      [">enabled<", ">已启用<"],
      [">Actor<", ">开发者<"],
    ],
  },

  "build/cmake/build-config-phase.svg": {
    replacements: [
      ["(runs during the CMake configuration step)", "（在 CMake 配置阶段执行）"],
      ["Configuration overview", "配置阶段总览"],
      ["Kconfig can read devicetree data", "Kconfig 可读取 Devicetree 数据"],
      ["Makefile or Ninja file (from CMake)", "Makefile 或 Ninja 构建文件（CMake 生成）"],
      ["and other configuration files", "及其他配置文件"],
      ["(checked-in file with", "（源码内头文件，含"],
      ["'s)", "语句）"],
      ["(optional, for warnings/errors)", "（可选，用于警告/错误检查）"],
      ["Preprocessed devicetree,", "预处理后的 Devicetree："],
      ["Final devicetree,", "最终 Devicetree："],
      ["C preprocessor", "C 预处理器"],
      ["(YAML files)", "（YAML 文件）"],
      ["Scripts in", "脚本目录："],
      ["Kconfig files", "Kconfig 文件"],
      [" files", " 文件"],
      [">files<", ">文件<"],
      [">Outputs<", ">输出产物<"],
    ],
  },

  "hardware/porting/board/board-terminology.svg": {
    stripBase64ImageFallback: true,
    replacements: [
      ["Board qualifiers", "限定符 (Qualifiers)"],
      ["Board revision", "修订版本 (Revision)"],
      ["Board target", "构建目标 (Target)"],
      ["Board name", "开发板名称 (Name)"],
      ["CPU cluster", "CPU 簇 (Cluster)"],
      ["Variant", "变体 (Variant)"],
    ],
  },

  "project/release_cycle.svg": {
    centerDrawioLabels: true,
    replacements: [
      ["Stabilisation", "稳定期 (Stabilisation)"],
      ["Development", "开发期 (Development)"],
      [">stable<", ">稳定版 (stable)<"],
    ],
  },

  "services/connectivity/networking/zephyr_netstack_overview.svg": {
    visioCenterText: true,
    replacements: [
      ["Network Interface Abstraction", "网络接口抽象层 (Net Interface)"],
      ["Network Management API", "网络管理 API (Net Mgmt)"],
      ["Application Protocols", "应用层协议 (Application)"],
      ["L2 Network Technologies", "L2 链路层技术 (L2 Technologies)"],
      ["Network Device Drivers", "网络设备驱动 (Device Drivers)"],
      ["IPv6 Header Compression", "IPv6 报头压缩"],
      ["Network Application", "网络应用程序 (Application)"],
      ["Network Protocols", "网络/传输层协议 (Protocols)"],
      ["Non-IP sockets", "非 IP Socket"],
      ["Other drivers", "其他驱动"],
      [">drivers<", ">驱动<"],
    ],
  },
};

function addCjkFonts(svg) {
  let out = svg;
  // Update CSS font-family declarations (Draw.io & Visio)
  out = out.replace(
    /font-family:\s*(Helvetica|Verdana|Arial|Calibri|Tahoma|sans-serif)/gi,
    `font-family: ${CJK_SANS}`
  );
  // Update SVG font-family attributes (keep double outer quotes, single inner quotes)
  out = out.replace(
    /font-family="(Helvetica|Verdana|Arial|Calibri|Tahoma|sans-serif)"/gi,
    `font-family="${CJK_SANS}"`
  );
  return out;
}

function centerVisioTexts(svg) {
  // For Visio SVGs with <v:textRect cx="..." .../> followed by <text x="..." ...>
  return svg.replace(
    /(<v:textRect\s+cx="([0-9.]+)"[^>]*\/>[\s\S]*?<text\s+)x="[0-9.]+"([^>]*>)/g,
    (full, before, cx, after) => {
      if (after.includes("text-anchor=")) return full;
      return `${before}x="${cx}" text-anchor="middle"${after}`;
    }
  );
}

function centerDrawioForeignObjects(svg) {
  // Prevent tight fixed widths in Draw.io labels from wrapping bilingual labels awkwardly,
  // while keeping labels visually centered around their original midpoint.
  return svg.replace(
    /(<div xmlns="http:\/\/www\.w3\.org\/1999\/xhtml" style="display:inline-block;text-align:inherit;text-decoration:inherit;)([^"]*)">([^<]+)<\/div>/g,
    (full, prefix, extraStyle, text) => {
      if (!/[\u4e00-\u9fff]/.test(text)) return full;
      const cleanExtra = extraStyle.replace(/white-space:\s*normal;?/g, "");
      return `${prefix}${cleanExtra}white-space:nowrap;transform:translateX(-50%);margin-left:50%;">${text}</div>`;
    }
  );
}

function addWhiteHaloToEdgeTexts(svg) {
  // For Draw.io SVGs, <foreignObject> labels on arrows use background-color:#ffffff in browsers,
  // while rsvg-convert (PDF) falls back to the sibling <text> element which lacks a background box.
  // Add a crisp white stroke halo behind those <text> labels so arrow lines never cut through text.
  return svg.replace(
    /(<foreignObject\b[^>]*>[\s\S]*?background-color:#ffffff;[\s\S]*?<\/foreignObject>\s*<text\b)([^>]*>)/g,
    (full, before, rest) => {
      if (rest.includes("paint-order=")) return full;
      return `${before} paint-order="stroke" stroke="#ffffff" stroke-width="5px" stroke-linejoin="round"${rest}`;
    }
  );
}

function localizeSvg(content, spec) {
  // Never mutate draw.io's embedded content="..." attribute (keep original metadata untouched)
  let savedContentAttr = null;
  let out = content.replace(/ content="[^"]*"/, (m) => {
    savedContentAttr = m;
    return " __DRAWIOCONTENT__";
  });

  if (spec.stripBase64ImageFallback) {
    // Replace raster base64 fallback inside <switch> so PDF rsvg-convert doesn't fall back to English PNG
    out = out.replace(/<image\b[^>]*xlink:href="data:image\/png;base64,[^"]*"[^>]*\/>/g, "");
  }

  for (const [src, dst] of spec.replacements) {
    if (src.startsWith(">") && src.endsWith("<")) {
      out = out.split(src).join(dst);
    } else if (src.includes("<")) {
      out = out.split(src).join(dst);
    } else {
      // Replace inside text nodes only (> ... <) in a single pass (no recursive self-matching)
      out = out.replace(/>([^<]+)</g, (match, inner) => {
        if (!inner.includes(src)) return match;
        return `>${inner.split(src).join(dst)}<`;
      });
    }
  }

  if (spec.centerDrawioLabels) {
    out = centerDrawioForeignObjects(out);
    out = addWhiteHaloToEdgeTexts(out);
  }

  if (spec.visioCenterText) {
    out = centerVisioTexts(out);
  }

  out = addCjkFonts(out);

  if (savedContentAttr !== null) {
    out = out.replace(" __DRAWIOCONTENT__", savedContentAttr);
  }
  return out;
}

function applyDictionarySvg(content, dictEntries) {
  let savedContentAttr = null;
  let out = content.replace(/ content="[^"]*"/, (m) => {
    savedContentAttr = m;
    return " __DRAWIOCONTENT__";
  });

  // Only replace inside <foreignObject>...</foreignObject> and <text>...</text>,
  // leaving <style>, <script>, <!-- comments --> and attributes untouched.
  const replaceInMarkup = (segment) => {
    return segment.replace(/>([^<]+)</g, (match, inner) => {
      const normalized = inner.replace(/\s+/g, " ").trim();
      if (!normalized) return match;
      // Direct exact match first
      if (Object.prototype.hasOwnProperty.call(dictEntries, normalized)) {
        const zh = dictEntries[normalized];
        if (!zh || zh === normalized) return match;
        // Guard XML special chars in translated output (only allow existing XML entities)
        const safeZh = zh
          .replace(/&(?!lt;|gt;|amp;|quot;|apos;|#x?[0-9a-fA-F]+;)/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;");
        const lead = inner.match(/^\s*/)[0];
        const trail = inner.match(/\s*$/)[0];
        return `>${lead}${safeZh}${trail}<`;
      }
      return match;
    });
  };

  out = out.replace(/<foreignObject\b[^>]*>[\s\S]*?<\/foreignObject>/g, replaceInMarkup);
  out = out.replace(/<text\b[^>]*>[\s\S]*?<\/text>/g, replaceInMarkup);

  // Strip base64 PNG fallback inside <switch> ONLY if SVG has <foreignObject> with Chinese text
  if (/<foreignObject\b/.test(out) && /[\u4e00-\u9fff]/.test(out) && !/<text\b/.test(out)) {
    out = out.replace(/<image\b[^>]*xlink:href="data:image\/png;base64,[^"]*"[^>]*\/>/g, "");
  }

  // Center Visio SVG text labels if Visio export
  if (out.includes("<v:textRect")) {
    out = centerVisioTexts(out);
  }

  out = addCjkFonts(out);

  if (savedContentAttr !== null) {
    out = out.replace(" __DRAWIOCONTENT__", savedContentAttr);
  }
  return out;
}

function main() {
  const args = process.argv.slice(2);
  let srcDir = path.join(REPO_ROOT, ".work", "svg_audit");
  let dictSrcDir = path.join(REPO_ROOT, ".work", "diagrams_audit", "svgs");
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--src-dir" && args[i + 1]) {
      srcDir = path.resolve(REPO_ROOT, args[++i]);
      dictSrcDir = srcDir;
    } else if (args[i] === "--dict-src-dir" && args[i + 1]) {
      dictSrcDir = path.resolve(REPO_ROOT, args[++i]);
    }
  }

  let count = 0;
  for (const [rel, spec] of Object.entries(SVG_SPECS)) {
    const srcPath = path.join(srcDir, rel);
    if (!fs.existsSync(srcPath)) {
      console.error(`MISSING source SVG: ${srcPath}`);
      process.exitCode = 1;
      continue;
    }
    const raw = fs.readFileSync(srcPath, "utf8");
    const localized = localizeSvg(raw, spec);
    const outPath = path.join(OUT_ROOT, rel);
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, localized, "utf8");
    count++;
    console.log(`[CURATED] ${rel} (changed=${localized !== raw}, ${(localized.length / 1024).toFixed(1)} KB)`);
  }

  // Apply dictionary-based localization to remaining editable text SVGs
  const dictPath = path.join(REPO_ROOT, "config", "svg_i18n_zh.json");
  const skipSet = new Set([
    ...Object.keys(SVG_SPECS),
    "build/dts/zephyr_dt_i2c_example.svg",
    "services/input/diodes-cr.svg",
    "services/input/diodes-rc.svg",
    "services/input/no-diodes.svg",
    "services/input/no-sw4.svg",
  ]);
  let dictCount = 0;
  if (fs.existsSync(dictPath) && fs.existsSync(dictSrcDir)) {
    const dict = JSON.parse(fs.readFileSync(dictPath, "utf8"));
    const walk = (d, out = []) => {
      for (const e of fs.readdirSync(d, { withFileTypes: true })) {
        const p = path.join(d, e.name);
        if (e.isDirectory()) walk(p, out);
        else if (e.name.endsWith(".svg")) out.push(p);
      }
      return out;
    };
    for (const full of walk(dictSrcDir).sort()) {
      const rel = path.relative(dictSrcDir, full).replace(/\\/g, "/");
      if (skipSet.has(rel)) continue;
      const raw = fs.readFileSync(full, "utf8");
      const localized = applyDictionarySvg(raw, dict);
      if (localized !== raw && /[\u4e00-\u9fff]/.test(localized)) {
        const outPath = path.join(OUT_ROOT, rel);
        fs.mkdirSync(path.dirname(outPath), { recursive: true });
        fs.writeFileSync(outPath, localized, "utf8");
        dictCount++;
        console.log(`[DICT]    ${rel} (${(localized.length / 1024).toFixed(1)} KB)`);
      }
    }
  }
  console.log(`\nGenerated ${count} curated + ${dictCount} dictionary = ${count + dictCount} localized SVG diagrams into overlay/images_zh/`);
}

main();
