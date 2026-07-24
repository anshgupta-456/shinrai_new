#!/usr/bin/env node
import { readFile, writeFile } from "node:fs/promises";
import { DatabaseSync } from "node:sqlite";

const PRODUCTS = new Set(["corporate", "education", "factory"]);
const [product, databasePath, runtimeReportPath, outputPath] = process.argv.slice(2);
if (!PRODUCTS.has(product) || ![databasePath, runtimeReportPath, outputPath].every((value) => value?.startsWith("/"))) {
  throw new Error("usage: restore-probe.mjs PRODUCT DATABASE RUNTIME_REPORT OUTPUT");
}
const runtime = JSON.parse(await readFile(runtimeReportPath, "utf8"));
const database = new DatabaseSync(databasePath, { readOnly: true });
const rows = database.prepare(`
  SELECT product, tenant, COUNT(*) AS count
  FROM extraction_receipts
  GROUP BY product, tenant
`).all();
database.close();
if (
  rows.length !== 1
  || rows[0].product !== product
  || rows[0].tenant !== runtime.tenant
  || rows[0].count !== 1
) {
  throw new Error("standalone domain database restore verification failed");
}
await writeFile(outputPath, `${JSON.stringify({
  schema: "shinrai.standalone-extraction-restore.v1",
  product,
  status: "pass",
  tenant: rows[0].tenant,
  receipt_count: rows[0].count,
  restored_from_product_scoped_backup: true,
}, null, 2)}\n`, { mode: 0o600 });
console.log(`[standalone-extraction] ${product} backup/restore PASS`);
