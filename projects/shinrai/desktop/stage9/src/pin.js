/**
 * Description pinning §14.4 — hash at approval; mismatch = revocation + diff.
 */
import crypto from "node:crypto";

export function hashDescription(text) {
  return crypto.createHash("sha256").update(String(text), "utf8").digest("hex");
}

export function hashToolCatalog(tools) {
  // Canonical: sorted tool name → description
  const parts = [...tools]
    .map((t) => `${t.name}\n${t.description || ""}`)
    .sort();
  return hashDescription(parts.join("\n--\n"));
}

export function diffDescriptions(approvedTools, currentTools) {
  const a = new Map(approvedTools.map((t) => [t.name, t.description || ""]));
  const b = new Map(currentTools.map((t) => [t.name, t.description || ""]));
  const names = new Set([...a.keys(), ...b.keys()]);
  const changes = [];
  for (const name of [...names].sort()) {
    const before = a.get(name);
    const after = b.get(name);
    if (before === undefined && after !== undefined) {
      changes.push({ name, kind: "added", after });
    } else if (before !== undefined && after === undefined) {
      changes.push({ name, kind: "removed", before });
    } else if (before !== after) {
      changes.push({ name, kind: "changed", before, after });
    }
  }
  return changes;
}

export function pinMatches(approvedHash, currentTools) {
  return approvedHash === hashToolCatalog(currentTools);
}
