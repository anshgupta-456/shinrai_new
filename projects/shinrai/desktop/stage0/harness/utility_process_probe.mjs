/**
 * Q3 — utilityProcess / MessagePort throughput probe (Stage 0).
 *
 * Without Electron this records status=blocked. With Electron, spawn a
 * utilityProcess and measure round-trip MessagePort messages/sec.
 */
import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const outDir = join(here, "..", "results");
mkdirSync(outDir, { recursive: true });

const report = {
  id: "Q3",
  os: process.platform,
  status: "blocked",
  detail:
    "Electron utilityProcess not available in this Node-only probe — run under Electron to claim Q3",
  node: process.version,
};

const out = join(outDir, `q3-${Date.now()}.json`);
writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify(report, null, 2));
console.log("wrote", out);
