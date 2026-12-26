import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { chmodSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { CLI_VERSION, commandOf, findOnPath, plan } from "../lib/launcher.js";

const BIN = fileURLToPath(new URL("../bin/cm.js", import.meta.url));
const SPEC = `callmodal-cli==${CLI_VERSION}`;
const MCP_SPEC = `callmodal-cli[mcp]==${CLI_VERSION}`;

/** A PATH folder holding shell scripts with the given bodies. */
function folderWith(scripts) {
  const folder = mkdtempSync(path.join(tmpdir(), "cm-npm-"));
  for (const [name, body] of Object.entries(scripts)) {
    const file = path.join(folder, name);
    writeFileSync(file, `#!/bin/sh\n${body}\n`);
    chmodSync(file, 0o755);
  }
  return folder;
}

function cm(args, env) {
  return spawnSync(process.execPath, [BIN, ...args], { env, encoding: "utf8" });
}

test("the pinned CLI version is the version of sdks/cli", () => {
  const pyproject = readFileSync(new URL("../../cli/pyproject.toml", import.meta.url), "utf8");
  assert.equal(CLI_VERSION, /^version = "(.+)"$/m.exec(pyproject)[1]);
});

test("commandOf skips global options and their values", () => {
  assert.equal(commandOf(["--json", "-p", "mcp", "calls", "list"]), "calls");
  assert.equal(commandOf(["--profile", "work", "mcp", "stdio"]), "mcp");
  assert.equal(commandOf(["--org=org-1", "usage"]), "usage");
  assert.equal(commandOf(["--version"]), undefined);
});

test("uvx is preferred over pipx", () => {
  const chosen = plan(["calls", "list"], {}, (name) => `/bin/${name}`);
  assert.equal(chosen.command, "/bin/uvx");
  assert.deepEqual(chosen.args, ["--from", SPEC, "cm", "calls", "list"]);
});

test("the mcp group gets the extra and Python 3.12", () => {
  const uvx = plan(["mcp", "stdio"], {}, (name) => (name === "uvx" ? "uvx" : undefined));
  assert.deepEqual(uvx.args, ["--python", "3.12", "--from", MCP_SPEC, "cm", "mcp", "stdio"]);
  const pipx = plan(["mcp", "stdio"], {}, (name) => (name === "pipx" ? "pipx" : undefined));
  assert.deepEqual(pipx.args, [
    "run",
    "--python",
    "python3.12",
    "--spec",
    MCP_SPEC,
    "cm",
    "mcp",
    "stdio",
  ]);
});

test("findOnPath ignores files that are not executable", () => {
  const folder = folderWith({ uvx: "true" });
  assert.equal(findOnPath("uvx", { PATH: folder }, "linux"), path.join(folder, "uvx"));
  chmodSync(path.join(folder, "uvx"), 0o644);
  assert.equal(findOnPath("uvx", { PATH: folder }, "linux"), undefined);
});

test("arguments, stdout and the exit code pass through; the notice goes to stderr", () => {
  const result = cm(["calls", "get", "a b", "--json"], {
    PATH: folderWith({ uvx: 'printf "%s\\n" "$@"; exit 7' }),
  });
  assert.equal(result.status, 7);
  assert.deepEqual(result.stdout.trim().split("\n"), [
    "--from",
    SPEC,
    "cm",
    "calls",
    "get",
    "a b",
    "--json",
  ]);
  assert.match(result.stderr, /with uvx \(downloaded from PyPI on first use\)/);
});

test("pipx is the fallback", () => {
  const result = cm(["--version"], { PATH: folderWith({ pipx: 'printf "%s " "$@"' }) });
  assert.equal(result.status, 0);
  assert.equal(result.stdout.trim(), `run --spec ${SPEC} cm --version`);
});

test("CALLMODAL_CM runs that program without a notice", () => {
  const folder = folderWith({ mycm: 'echo "mine $1"' });
  const result = cm(["usage"], { PATH: "", CALLMODAL_CM: path.join(folder, "mycm") });
  assert.equal(result.stdout, "mine usage\n");
  assert.equal(result.stderr, "");
});

test("a CALLMODAL_CM that does not exist is reported", () => {
  const result = cm([], { PATH: "", CALLMODAL_CM: "/nonexistent/cm" });
  assert.equal(result.status, 126);
  assert.match(result.stderr, /cannot run \/nonexistent\/cm/);
});

test("without uvx and pipx it explains what to install, even when another cm is on PATH", () => {
  const result = cm(["usage"], { PATH: folderWith({ cm: "echo other tool" }) });
  assert.equal(result.status, 127);
  assert.equal(result.stdout, "");
  assert.match(result.stderr, /needs uv or pipx/);
  assert.match(result.stderr, /Nothing was downloaded/);
});

test("SIGTERM reaches the CLI and ends the launcher the same way", async () => {
  const folder = folderWith({ uvx: "echo ready; exec /bin/sleep 30" });
  const child = spawn(process.execPath, [BIN, "webhooks", "listen"], { env: { PATH: folder } });
  await new Promise((resolve) => child.stdout.once("data", resolve));
  child.kill("SIGTERM");
  const signal = await new Promise((resolve) => child.once("exit", (_code, name) => resolve(name)));
  assert.equal(signal, "SIGTERM");
});
