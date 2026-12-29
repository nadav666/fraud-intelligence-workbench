#!/usr/bin/env node
/**
 * Launch the fraud-workbench MCP server through uv.
 * Claude Code on Windows often cannot spawn bare `python` or a user-PATH `uv`.
 * This launcher finds uv.exe in standard install locations and never writes to stdout.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

function projectRoot() {
  const fromEnv = (process.env.FRAUD_WORKBENCH_ROOT || process.env.CLAUDE_PROJECT_DIR || "").trim();
  if (fromEnv && !fromEnv.includes("${") && existsSync(join(fromEnv, "pyproject.toml"))) {
    return resolve(fromEnv);
  }
  return resolve(dirname(fileURLToPath(import.meta.url)), "..");
}

const root = projectRoot();

function candidateUvPaths() {
  const home = homedir();
  const paths = [];
  if (process.env.UV) paths.push(process.env.UV);
  if (process.env.UV_BIN) paths.push(process.env.UV_BIN);
  paths.push(join(home, ".local", "bin", process.platform === "win32" ? "uv.exe" : "uv"));
  paths.push(join(home, ".cargo", "bin", process.platform === "win32" ? "uv.exe" : "uv"));
  if (process.platform === "win32") {
    paths.push(join(home, "AppData", "Local", "uv", "uv.exe"));
    paths.push(join(home, "AppData", "Roaming", "uv", "uv.exe"));
  }
  return paths;
}

function findUv() {
  for (const candidate of candidateUvPaths()) {
    if (candidate && existsSync(candidate)) return candidate;
  }
  return process.platform === "win32" ? "uv.exe" : "uv";
}

const uv = findUv();
const child = spawn(
  uv,
  ["run", "--frozen", "--directory", root, "python", "-m", "fraud_workbench", "mcp-serve"],
  {
    cwd: root,
    stdio: "inherit",
    env: {
      ...process.env,
      FRAUD_WORKBENCH_ROOT: root,
      PYTHONUTF8: "1",
      PYTHONIOENCODING: "utf-8",
      FRAUD_LLM_PROVIDER: process.env.FRAUD_LLM_PROVIDER || "mock",
      AUDITOR_LLM_PROVIDER: process.env.AUDITOR_LLM_PROVIDER || "mock",
    },
    windowsHide: true,
  },
);

child.on("error", (err) => {
  process.stderr.write(
    `fraud-workbench MCP launcher could not start uv (${uv}): ${err.message}\n` +
      "Run scripts/setup.ps1, then restart Claude Code.\n",
  );
  process.exit(1);
});

child.on("exit", (code, signal) => {
  if (signal) process.exit(1);
  process.exit(code ?? 1);
});
