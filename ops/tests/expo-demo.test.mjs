import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { expoSeedReceipt } from "../verify-shinrai-expo-demo.mjs";

const root = new URL("../../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");

test("expo seed is synthetic, complete, and contains two local Factory meshes", () => {
  assert.equal(expoSeedReceipt.synthetic, true);
  assert.ok(expoSeedReceipt.corporate_meetings >= 2);
  assert.ok(expoSeedReceipt.education_grading_sets >= 2);
  assert.equal(expoSeedReceipt.factory_assets, 2);
  assert.equal(Object.keys(expoSeedReceipt.asset_sha256).length, 2);
});

test("twenty-worker stress gate covers sessions, all mode switches, inference, and slots", async () => {
  const source = await read("ops/ws-expo-mode-switch-stress.mjs");
  assert.match(source, /minimum, maximum/u);
  assert.match(source, /SHINRAI_EXPO_CLIENTS, 20, 20, 40/u);
  assert.match(source, /password\.length >= 11 && password\.length <= 1024/u);
  assert.match(source, /request as httpRequest.*from "node:http"/u);
  assert.match(source, /clientRequest\.setTimeout\(timeout/u);
  assert.match(source, /MAX_RESPONSE_BYTES/u);
  assert.match(source, /SHINRAI_EXPO_RUNTIME_ROOT_SHA/u);
  assert.match(source, /RETRYABLE_INFERENCE_STATUSES = new Set\(\[502, 503, 504\]\)/u);
  assert.match(source, /inferenceAttempts < 2/u);
  assert.match(source, /retried_workers/u);
  assert.match(source, /for \(const product of PRODUCTS\)/u);
  assert.match(source, /Factory origin gate/u);
  assert.match(source, /__shinrai\/agent\/turn/u);
  assert.match(source, /unique_platform_sessions/u);
  assert.match(source, /unique_product_assertions/u);
  assert.match(source, /slots\.length === 20/u);
  assert.match(source, /issued\["__Host-shinrai_active_product"\]/u);
  assert.doesNotMatch(source, /issued\.__Host-/u);
  assert.doesNotMatch(source, /workers:[\s\S]*platform:/u);
});
