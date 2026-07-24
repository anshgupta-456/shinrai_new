import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { verifyStandaloneExtraction } from "../verify-shinrai-standalone-extraction.mjs";

const root = new URL("../../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");

test("all standalone product ownership graphs are product-scoped", async () => {
  const results = await verifyStandaloneExtraction(new URL("../../", import.meta.url).pathname);
  assert.deepEqual(results.map((entry) => entry.product), ["corporate", "education", "factory"]);
  assert.ok(results.every((entry) => entry.services >= 3));
  assert.ok(results.every((entry) => entry.domain_volumes >= 1));
});

test("runtime drill uses separate databases, internal networking, and public-key-only handoff", async () => {
  const [compose, issuer, runtime, probe, drill] = await Promise.all([
    read("deploy/standalone-extraction/docker-compose.yml"),
    read("ops/standalone-extraction/identity-issuer.mjs"),
    read("ops/standalone-extraction/product-runtime.mjs"),
    read("ops/standalone-extraction/isolation-probe.mjs"),
    read("ops/ws-standalone-extraction-drill.sh"),
  ]);
  assert.match(compose, /product-net:\n    internal: true/u);
  assert.match(compose, /identity-data:\/var\/lib\/shinrai-identity/u);
  assert.match(compose, /product-data:\/var\/lib\/shinrai-product/u);
  assert.equal((compose.match(/cap_add: \[DAC_READ_SEARCH\]/gu) ?? []).length, 2);
  assert.match(issuer, /new PrimaryIdentityStore/u);
  assert.match(issuer, /memberships\.length !== 1/u);
  assert.match(runtime, /assertionPublicKey/u);
  assert.doesNotMatch(runtime, /SIGNING_PRIVATE_KEY/u);
  assert.match(probe, /sibling_aliases_unresolvable/u);
  assert.match(drill, /restart product-runtime/u);
  assert.match(drill, /restore-probe\.mjs/u);
  assert.match(drill, /down --volumes --remove-orphans/u);
});
