#!/usr/bin/env node
import { createHash } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const [evidenceRoot, sourceSha, ...products] = process.argv.slice(2);
if (!evidenceRoot || !/^[a-f0-9]{40}$/u.test(sourceSha) || products.length < 1) {
  throw new Error("usage: finalize-report.mjs EVIDENCE_ROOT SOURCE_SHA PRODUCT...");
}
const results = [];
for (const product of products) {
  const runtime = JSON.parse(await readFile(resolve(evidenceRoot, product, "runtime-probe.json"), "utf8"));
  const restore = JSON.parse(await readFile(resolve(evidenceRoot, product, "restore-probe.json"), "utf8"));
  if (runtime.status !== "pass" || restore.status !== "pass" || runtime.product !== product || restore.product !== product) {
    throw new Error(`${product} extraction evidence did not pass`);
  }
  results.push({ product, runtime, restore });
}
const generatedAt = new Date().toISOString();
const body = {
  schema: "shinrai.standalone-extraction-report.v1",
  generated_at: generatedAt,
  source_sha: sourceSha,
  status: "pass",
  products: results,
};
const canonical = JSON.stringify(body);
body.report_sha256 = createHash("sha256").update(canonical).digest("hex");
await writeFile(resolve(evidenceRoot, "report.json"), `${JSON.stringify(body, null, 2)}\n`, { mode: 0o600 });
console.log(`[standalone-extraction] PASS: ${products.join(", ")}; report=${resolve(evidenceRoot, "report.json")}`);
