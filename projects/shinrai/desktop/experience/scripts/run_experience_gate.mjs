/**
 * Phase 6 Wave 3 — Desktop Experience gate.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import {
  DesktopExperience,
  MemoryStorage,
  isDesktopExperienceEnabled,
  DESKTOP_LAW,
} from "../src/index.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });

const report = {
  programme: "desktop-experience",
  wave: "phase6-wave3",
  generated_at: new Date().toISOString(),
  checks: [],
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

check("law_presentation", DESKTOP_LAW.role === "presentation");
check("flag_off_default", isDesktopExperienceEnabled({}) === false);
check("flag_on", isDesktopExperienceEnabled({ SHINRAI_DESKTOP_EXPERIENCE: "1" }) === true);

const storage = new MemoryStorage();
const exp = new DesktopExperience({
  baseUrl: "http://127.0.0.1:9",
  storage,
  fetchImpl: async () => ({
    ok: true,
    status: 200,
    async text() {
      return JSON.stringify({
        workspaces: [],
        projects: [{ id: "p1", name: "P" }],
        pipelines: [],
        tasks: [],
        runs: [],
      });
    },
  }),
});
exp.tabs.openTab({ path: "x.ts" });
exp.notifications.push({ kind: "workspace", title: "hello" });
exp.history.record({ category: "file", label: "x.ts" });
exp.settings.update({ appearance: { theme: "dark" } });
check("tabs_persist", exp.tabs.state.open.length === 1);
check("notifications_unread", exp.notifications.unreadCount() === 1);
check("history_files", exp.history.recentFiles().length === 1);
check("settings_no_secrets", exp.settings.assertNoSecrets() === true);
check("snapshot_law", exp.snapshot().law === "presentation");

const test = spawnSync(
  process.execPath,
  ["--test", ...fs.readdirSync(path.join(root, "tests")).filter((f) => f.endsWith(".test.mjs")).map((f) => path.join(root, "tests", f))],
  {
    cwd: root,
    encoding: "utf8",
  },
);
check("node_tests", test.status === 0, (test.stderr || test.stdout || "").slice(-600));

report.ok = report.checks.every((c) => c.ok);
const out = path.join(
  resultsDir,
  `experience-wave3-${new Date().toISOString().slice(0, 10)}.json`,
);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log(`\nGate ${report.ok ? "GREEN" : "RED"} → ${out}`);
process.exit(report.ok ? 0 : 1);
