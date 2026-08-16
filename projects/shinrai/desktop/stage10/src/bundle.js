/**
 * Build a content-addressed plugin bundle (dir name = sha256 of code.js).
 */
import fs from "node:fs";
import path from "node:path";
import { hashBundle } from "./manifest.js";
import { signManifest } from "./signature.js";

export function writeBundle(pluginsRoot, {
  id,
  version = "1.0.0",
  tier = "compute",
  capabilities = {},
  hooks = [],
  resources = { memory_mb: 64, fuel: 10_000_000, timeout_ms: 500 },
  code,
}) {
  const codeBuf = Buffer.from(code, "utf8");
  const sha = hashBundle(codeBuf);
  const dir = path.join(pluginsRoot, sha);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const manifest = {
    id,
    version,
    tier,
    sha256: sha,
    capabilities,
    hooks,
    resources,
  };
  manifest.signature = signManifest(manifest);
  fs.writeFileSync(path.join(dir, "manifest.json"), JSON.stringify(manifest, null, 2) + "\n");
  fs.writeFileSync(path.join(dir, "code.js"), codeBuf);
  return { dir, sha, manifest };
}
