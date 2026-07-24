#!/usr/bin/env node
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { DatabaseSync } from "node:sqlite";
import { assertionPublicKey, verifyAssertion } from "../../projects/Shinrai-Design/src/identity.mjs";

const PRODUCTS = new Set(["corporate", "education", "factory"]);
const ASSERTION_FIELDS = new Set([
  "sub",
  "tenant",
  "product",
  "role",
  "purpose",
  "auth_version",
  "entitlement_version",
  "iat",
  "exp",
  "jti",
]);
const product = process.env.SHINRAI_EXTRACTION_PRODUCT;
if (!PRODUCTS.has(product)) throw new Error("standalone extraction product is invalid");

const databasePath = process.env.SHINRAI_EXTRACTION_DOMAIN_DB;
const handoffPath = process.env.SHINRAI_EXTRACTION_HANDOFF;
const publicKeyPath = process.env.SHINRAI_EXTRACTION_ASSERTION_PUBLIC_KEY_FILE;
if (![databasePath, handoffPath, publicKeyPath].every((value) => typeof value === "string" && value.startsWith("/"))) {
  throw new Error("standalone extraction runtime paths must be absolute");
}

const [token, publicKeyBytes] = await Promise.all([
  readFile(handoffPath, "utf8"),
  readFile(publicKeyPath),
]);
const publicKey = assertionPublicKey(publicKeyBytes);
const assertion = verifyAssertion(token, publicKey, { product, purpose: "product" });
if (
  Object.keys(assertion).length !== ASSERTION_FIELDS.size
  || Object.keys(assertion).some((field) => !ASSERTION_FIELDS.has(field))
  || assertion.product !== product
  || assertion.purpose !== "product"
) {
  throw new Error("standalone extraction assertion contract rejected");
}

const sha256 = (value) => createHash("sha256").update(value).digest("hex");
const database = new DatabaseSync(databasePath);
database.exec(`
  PRAGMA journal_mode=WAL;
  PRAGMA synchronous=FULL;
  CREATE TABLE IF NOT EXISTS extraction_receipts (
    assertion_sha256 TEXT PRIMARY KEY,
    product TEXT NOT NULL,
    tenant TEXT NOT NULL,
    subject_sha256 TEXT NOT NULL,
    jti_sha256 TEXT NOT NULL,
    created_at INTEGER NOT NULL
  );
`);
database.prepare(`
  INSERT OR IGNORE INTO extraction_receipts(
    assertion_sha256, product, tenant, subject_sha256, jti_sha256, created_at
  ) VALUES(?, ?, ?, ?, ?, ?)
`).run(
  sha256(token),
  product,
  assertion.tenant,
  sha256(assertion.sub),
  sha256(assertion.jti),
  Math.floor(Date.now() / 1000),
);
const receiptCount = database.prepare(
  "SELECT COUNT(*) AS count FROM extraction_receipts WHERE product=?",
).get(product).count;
if (receiptCount !== 1) throw new Error("standalone product database is not idempotent");

const response = Object.freeze({
  schema: "shinrai.standalone-product-runtime.v1",
  status: "ok",
  product,
  tenant: assertion.tenant,
  receipt_count: receiptCount,
  identity_database_mounted: false,
});
const server = createServer((request, reply) => {
  if (request.method !== "GET" || !["/health", "/receipt"].includes(request.url)) {
    reply.writeHead(404, { "content-type": "application/json" });
    reply.end('{"error":"not_found"}');
    return;
  }
  reply.writeHead(200, {
    "cache-control": "no-store",
    "content-type": "application/json",
  });
  reply.end(JSON.stringify(response));
});
const port = Number(process.env.PORT ?? 8080);
if (!Number.isSafeInteger(port) || port < 1 || port > 65_535) throw new Error("standalone runtime port is invalid");
server.listen(port, "0.0.0.0");

const stop = () => {
  server.close(() => {
    database.close();
    process.exit(0);
  });
  setTimeout(() => process.exit(1), 5_000).unref();
};
process.once("SIGINT", stop);
process.once("SIGTERM", stop);
