/**
 * Plugin manifest §13.2 — capabilities, not identity.
 */
import crypto from "node:crypto";

const TIERS = new Set(["compute", "integration"]);

export function validateManifest(raw) {
  if (!raw || typeof raw !== "object") throw new Error("manifest missing");
  if (typeof raw.id !== "string" || !raw.id.includes(".")) {
    throw new Error("manifest.id must be reverse-dns");
  }
  if (typeof raw.version !== "string") throw new Error("manifest.version required");
  if (!TIERS.has(raw.tier)) throw new Error("manifest.tier must be compute|integration");
  if (typeof raw.sha256 !== "string" || raw.sha256.length !== 64) {
    throw new Error("manifest.sha256 must be 64-hex bundle hash");
  }
  if (typeof raw.signature !== "string" || raw.signature.length < 16) {
    throw new Error("manifest.signature required");
  }
  const caps = raw.capabilities || {};
  if (caps["net.fetch"]) {
    if (raw.tier !== "integration") {
      throw new Error("net.fetch only on integration tier");
    }
    const hosts = caps["net.fetch"].hosts;
    if (!Array.isArray(hosts) || hosts.length === 0) {
      throw new Error("net.fetch.hosts required");
    }
    for (const h of hosts) {
      if (typeof h !== "string" || h.includes("*") || h.includes(" ")) {
        throw new Error("net.fetch hosts must be exact (no wildcards)");
      }
    }
  }
  const resources = raw.resources || {};
  return {
    id: raw.id,
    version: raw.version,
    tier: raw.tier,
    sha256: raw.sha256.toLowerCase(),
    signature: raw.signature,
    capabilities: caps,
    hooks: Array.isArray(raw.hooks) ? raw.hooks : [],
    resources: {
      memory_mb: Number(resources.memory_mb ?? 64),
      fuel: Number(resources.fuel ?? 10_000_000),
      timeout_ms: Number(resources.timeout_ms ?? 5000),
    },
  };
}

export function hashBundle(bytes) {
  return crypto.createHash("sha256").update(bytes).digest("hex");
}

/** Capability widening between versions — requires re-consent. */
export function capabilityDiff(oldCaps, newCaps) {
  const widened = [];
  const narrowed = [];
  const keys = new Set([...Object.keys(oldCaps || {}), ...Object.keys(newCaps || {})]);
  for (const k of keys) {
    const a = oldCaps?.[k];
    const b = newCaps?.[k];
    if (!a && b) widened.push({ key: k, after: b });
    else if (a && !b) narrowed.push({ key: k, before: a });
    else if (JSON.stringify(a) !== JSON.stringify(b)) {
      // net.fetch host growth = widen
      if (k === "net.fetch") {
        const ah = new Set(a.hosts || []);
        const bh = b.hosts || [];
        if (bh.some((h) => !ah.has(h))) widened.push({ key: k, before: a, after: b });
        else narrowed.push({ key: k, before: a, after: b });
      } else {
        widened.push({ key: k, before: a, after: b });
      }
    }
  }
  return { widened, narrowed, requiresReapproval: widened.length > 0 };
}
