import { existsSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { spawnSync } from "node:child_process";

const root = process.cwd();
const hiddenRoutes = [
  [resolve(root, "app/api"), resolve(root, "app/_trace_pages_api")],
  [resolve(root, "app/r/[token]"), resolve(root, "app/r/_trace_dynamic_token")],
];
const moved = [];
let exitCode = 0;

try {
  for (const [source, hidden] of hiddenRoutes) {
    if (!existsSync(source)) continue;
    if (existsSync(hidden)) throw new Error(`Temporary Pages build path already exists: ${hidden}`);
    renameSync(source, hidden);
    moved.push([source, hidden]);
  }

  rmSync(resolve(root, ".next"), { recursive: true, force: true });
  rmSync(resolve(root, "out"), { recursive: true, force: true });

  const npmCli = process.env.npm_execpath;
  const command = npmCli ? process.execPath : (process.platform === "win32" ? "npm.cmd" : "npm");
  const args = npmCli ? [npmCli, "run", "build"] : ["run", "build"];
  const result = spawnSync(command, args, {
    cwd: root,
    stdio: "inherit",
    env: {
      ...process.env,
      TRACE_GITHUB_PAGES: "1",
      NEXT_PUBLIC_TRACE_STATIC_PAGES: "true",
      NEXT_PUBLIC_SITE_URL: "https://sam-coder531.github.io/Olaniyan-Samuel-Akorede-",
    },
  });
  if (result.error) throw result.error;
  exitCode = result.status ?? 1;

  if (exitCode === 0) {
    const output = resolve(root, "out");
    const homePath = resolve(output, "index.html");
    const sharedReportNoticePath = resolve(output, "r", "index.html");
    if (!existsSync(homePath) || !existsSync(sharedReportNoticePath)) {
      throw new Error("The static export is missing the TRACE homepage or shared-report notice.");
    }

    const homeHtml = readFileSync(homePath, "utf8");
    const sharedReportHtml = readFileSync(sharedReportNoticePath, "utf8");
    if (!homeHtml.includes("/Olaniyan-Samuel-Akorede-/_next/") || !homeHtml.includes("GitHub Pages static edition")) {
      throw new Error("The static homepage is missing its Pages base path or limitations notice.");
    }
    if (!sharedReportHtml.includes("server runtime")) {
      throw new Error("The static shared-report route does not explain its server requirement.");
    }

    writeFileSync(resolve(output, ".nojekyll"), "");
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  exitCode = 1;
} finally {
  for (const [source, hidden] of moved.reverse()) {
    if (existsSync(hidden)) renameSync(hidden, source);
  }
}

process.exitCode = exitCode;
