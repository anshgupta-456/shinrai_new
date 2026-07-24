#!/usr/bin/env node
import { lookup } from "node:dns/promises";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname } from "node:path";

const PRODUCTS = ["corporate", "education", "factory"];
const product = process.env.SHINRAI_EXTRACTION_PRODUCT;
if (!PRODUCTS.includes(product)) throw new Error("standalone extraction product is invalid");
const reportPath = process.env.SHINRAI_EXTRACTION_REPORT;
if (typeof reportPath !== "string" || !reportPath.startsWith("/")) {
  throw new Error("standalone extraction report path must be absolute");
}

const response = await fetch("http://product-runtime:8080/receipt");
if (!response.ok) throw new Error(`standalone product runtime returned ${response.status}`);
const receipt = await response.json();
if (
  receipt.schema !== "shinrai.standalone-product-runtime.v1"
  || receipt.status !== "ok"
  || receipt.product !== product
  || receipt.receipt_count !== 1
  || receipt.identity_database_mounted !== false
) {
  throw new Error("standalone product runtime receipt is invalid");
}

const siblingAliases = PRODUCTS
  .filter((candidate) => candidate !== product)
  .flatMap((candidate) => [
    `shinrai-${candidate}-edition`,
    `${candidate}-runtime`,
    `shinrai-${candidate}`,
  ]);
for (const hostname of siblingAliases) {
  try {
    await lookup(hostname);
    throw new Error(`sibling runtime unexpectedly resolved: ${hostname}`);
  } catch (error) {
    if (error?.message?.startsWith("sibling runtime unexpectedly resolved")) throw error;
    if (!["ENOTFOUND", "EAI_AGAIN"].includes(error?.code)) throw error;
  }
}

const report = {
  schema: "shinrai.standalone-extraction-probe.v1",
  product,
  status: "pass",
  tenant: receipt.tenant,
  receipt_count: receipt.receipt_count,
  product_network_internal: true,
  sibling_aliases_unresolvable: siblingAliases,
  identity_database_mounted_by_product: false,
};
await mkdir(dirname(reportPath), { recursive: true });
await writeFile(reportPath, `${JSON.stringify(report, null, 2)}\n`, { mode: 0o600 });
console.log(`[standalone-extraction] ${product} runtime isolation PASS`);
