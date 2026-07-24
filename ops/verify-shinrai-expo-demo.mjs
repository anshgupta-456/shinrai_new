#!/usr/bin/env node
import { createHash } from "node:crypto";
import { lstat, readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const seedPath = resolve(root, "deploy/expo-demo/seed-data.json");
const invariant = (condition, message) => {
  if (!condition) throw new Error(message);
};
const seed = JSON.parse(await readFile(seedPath, "utf8"));
invariant(seed.schema === "shinrai.expo-seed.v1" && seed.synthetic === true, "expo seed must be explicitly synthetic");
invariant(JSON.stringify(Object.keys(seed).filter((key) => ["corporate", "education", "factory"].includes(key))) === JSON.stringify(["corporate", "education", "factory"]), "expo seed products differ");

const serialized = JSON.stringify(seed);
invariant(!/@(?:gmail|outlook|yahoo|icloud)\./iu.test(serialized), "expo seed contains a personal email domain");
invariant(!/(?:sk|ghp|hf)_[A-Za-z0-9_-]{16,}/u.test(serialized), "expo seed contains a credential-like token");
invariant(!/"(?:email|phone|mobile|password|secret|token|api_key)"\s*:/iu.test(serialized), "expo seed contains a forbidden contact or credential field");
invariant(seed.corporate.meetings.length >= 2 && seed.corporate.mail_drafts.length >= 1, "Corporate expo seed is incomplete");
invariant(seed.education.exams.length >= 1 && seed.education.grading_sets.length >= 2, "Education expo seed is incomplete");
invariant(seed.factory.assets.length >= 2 && seed.factory.reviews.length >= 2, "Factory expo seed is incomplete");

const assetDigests = {};
for (const asset of seed.factory.assets) {
  invariant(asset.classification === "draft_non_manufacturing", `${asset.id} is not safely classified`);
  const path = resolve(root, asset.path);
  invariant(path.startsWith(`${resolve(root, "deploy/expo-demo/factory-assets")}/`), `${asset.id} escapes the Factory asset root`);
  const metadata = await lstat(path);
  invariant(metadata.isFile() && !metadata.isSymbolicLink(), `${asset.id} is not a regular asset`);
  const bytes = await readFile(path);
  invariant(bytes.includes(Buffer.from("v ")) && bytes.includes(Buffer.from("f ")), `${asset.id} is not a populated OBJ mesh`);
  assetDigests[asset.id] = createHash("sha256").update(bytes).digest("hex");
}

export const expoSeedReceipt = Object.freeze({
  schema: seed.schema,
  synthetic: true,
  corporate_meetings: seed.corporate.meetings.length,
  education_grading_sets: seed.education.grading_sets.length,
  factory_assets: seed.factory.assets.length,
  asset_sha256: assetDigests,
});

const invoked = process.argv[1] ? pathToFileURL(resolve(process.argv[1])).href : "";
if (invoked === import.meta.url) {
  console.log(`[shinrai-expo] seed package PASS: ${JSON.stringify(expoSeedReceipt)}`);
}
