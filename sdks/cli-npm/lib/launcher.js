/**
 * Runs `cm`, the Python CLI `callmodal-cli`, for people who reach for npx.
 *
 * Nothing is bundled and nothing is installed by this package. It hands over to `uvx`, else `pipx run`, which
 * download the pinned CLI version from PyPI into their own cache on first use; a line on stderr says so before
 * that happens. `CALLMODAL_CM` names an installed `cm` to run instead. An executable called `cm` on PATH is never
 * picked up by itself, because other tools use that name too.
 */
import { spawn } from "node:child_process";
import { accessSync, constants, readFileSync, statSync } from "node:fs";
import path from "node:path";

const manifest = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));

export const CLI_VERSION = manifest.callmodalCli;
export const EXIT_NOT_FOUND = 127;
export const EXIT_CANNOT_RUN = 126;

/** Python of the MCP extra: the cm-mcp package supports exactly this minor version. */
const MCP_PYTHON = "3.12";
const VALUE_OPTIONS = new Set(["--profile", "-p", "--api-key", "--base-url", "--org"]);
const FORWARDED_SIGNALS = ["SIGTERM", "SIGHUP"];

export const NO_RUNNER_MESSAGE = `cm: this npm package runs the Python CLI "callmodal-cli" and needs uv or pipx, but found neither on PATH.

Install one of them, then run the command again:
  uv    https://docs.astral.sh/uv/getting-started/installation/   (also provides Python)
  pipx  https://pipx.pypa.io/stable/installation/                 (needs Python 3.11 or later)

Or install the CLI yourself with "pip install callmodal-cli" and run cm directly.
Nothing was downloaded or installed.
`;

/** The command group being run (`mcp` in `cm --profile work mcp stdio`), or undefined. */
export function commandOf(args) {
  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index];
    if (VALUE_OPTIONS.has(arg)) index += 1;
    else if (!arg.startsWith("-")) return arg;
  }
  return undefined;
}

function isExecutable(file) {
  try {
    accessSync(file, constants.X_OK);
    return statSync(file).isFile();
  } catch {
    return false;
  }
}

/** The first executable called `name` on PATH, or undefined. */
export function findOnPath(name, env = process.env, platform = process.platform) {
  const extensions = platform === "win32" ? [".exe"] : [""];
  const folders = (env.PATH ?? env.Path ?? "").split(platform === "win32" ? ";" : ":");
  for (const folder of folders.filter(Boolean)) {
    for (const extension of extensions) {
      const file = path.join(folder, name + extension);
      if (isExecutable(file)) return file;
    }
  }
  return undefined;
}

/** What to run for `args`: `{ command, args, notice }`, or undefined when no runner is installed. */
export function plan(args, env = process.env, find = (name) => findOnPath(name, env)) {
  if (env.CALLMODAL_CM) return { command: env.CALLMODAL_CM, args, notice: undefined };
  const wantsMcp = commandOf(args) === "mcp";
  const spec = `callmodal-cli${wantsMcp ? "[mcp]" : ""}==${CLI_VERSION}`;
  const notice = (runner) =>
    `cm: running ${spec} with ${runner} (downloaded from PyPI on first use)\n`;
  const uvx = find("uvx");
  if (uvx) {
    const python = wantsMcp ? ["--python", MCP_PYTHON] : [];
    return {
      command: uvx,
      args: [...python, "--from", spec, "cm", ...args],
      notice: notice("uvx"),
    };
  }
  const pipx = find("pipx");
  if (pipx) {
    const python = wantsMcp ? ["--python", `python${MCP_PYTHON}`] : [];
    return {
      command: pipx,
      args: ["run", ...python, "--spec", spec, "cm", ...args],
      notice: notice("pipx"),
    };
  }
  return undefined;
}

/** Runs the plan with this process's stdio; resolves to `{ code, signal, error }`. */
function run(command, args) {
  return new Promise((resolve) => {
    const child = spawn(command, args, { stdio: "inherit" });
    const forward = (signal) => child.kill(signal);
    // Ctrl-C already reaches the CLI from the terminal: sending it twice would cut its cleanup short.
    const waitForChild = () => undefined;
    process.on("SIGINT", waitForChild);
    for (const signal of FORWARDED_SIGNALS) process.on(signal, forward);
    const finish = (result) => {
      process.off("SIGINT", waitForChild);
      for (const signal of FORWARDED_SIGNALS) process.off(signal, forward);
      resolve(result);
    };
    child.once("error", (error) => finish({ code: EXIT_CANNOT_RUN, signal: null, error }));
    child.once("exit", (code, signal) => finish({ code, signal, error: undefined }));
  });
}

export async function main(args) {
  const chosen = plan(args);
  if (!chosen) {
    process.stderr.write(NO_RUNNER_MESSAGE);
    process.exitCode = EXIT_NOT_FOUND;
    return;
  }
  if (chosen.notice) process.stderr.write(chosen.notice);
  const { code, signal, error } = await run(chosen.command, chosen.args);
  if (error) process.stderr.write(`cm: cannot run ${chosen.command}: ${error.message}\n`);
  if (signal) process.kill(process.pid, signal);
  else process.exitCode = code;
}
