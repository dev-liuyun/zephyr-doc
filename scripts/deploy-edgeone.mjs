#!/usr/bin/env node
/**
 * 拉取远程最新 origin/site 分支，打包 zip 并直接通过本机 edgeone CLI 部署至 EdgeOne Makers。
 *
 * 用法：
 *   node scripts/deploy-edgeone.mjs
 *   node scripts/deploy-edgeone.mjs --project zephyr-doc --env production
 */

import fs from "node:fs";
import path from "node:path";
import cp from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");
const EDGEONE_BIN = process.platform === "win32" ? "edgeone.cmd" : "edgeone";

function run(cmd, args, extraEnv = {}) {
  const isWin = process.platform === "win32";
  const actualCmd = isWin && cmd.endsWith(".cmd") ? process.env.ComSpec || "cmd.exe" : cmd;
  const actualArgs = isWin && cmd.endsWith(".cmd") ? ["/d", "/c", cmd, ...args] : args;
  const res = cp.spawnSync(actualCmd, actualArgs, {
    cwd: REPO_ROOT,
    stdio: "inherit",
    env: { ...process.env, ...extraEnv },
  });
  if (res.status !== 0) {
    process.exit(res.status || 1);
  }
}

const argv = process.argv.slice(2);
let project = "zephyr-doc";
let env = "production";
for (let i = 0; i < argv.length; i++) {
  if (argv[i] === "--project" && argv[i + 1]) project = argv[++i];
  else if (argv[i] === "--env" && argv[i + 1]) env = argv[++i];
}

const workDir = path.join(REPO_ROOT, ".work");
fs.mkdirSync(workDir, { recursive: true });
const zipPath = path.join(workDir, "site-dist.zip");

console.log("1/3 拉取最新 origin/site 分支...");
run("git", ["fetch", "--depth", "1", "origin", "+refs/heads/site:refs/remotes/origin/site"], { GIT_TERMINAL_PROMPT: "0" });

console.log("2/3 打包静态站点 zip...");
run("git", ["archive", "--format=zip", "-o", zipPath, "origin/site"]);
const mb = (fs.statSync(zipPath).size / (1024 * 1024)).toFixed(2);
console.log(`打包完成: ${zipPath} (${mb} MiB)`);

console.log(`3/3 部署至 EdgeOne Makers (${project} / ${env})...`);
run(EDGEONE_BIN, ["makers", "deploy", zipPath, "-n", project, "-e", env, "--json"]);
