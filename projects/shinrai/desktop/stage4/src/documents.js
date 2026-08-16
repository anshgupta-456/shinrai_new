/**
 * Document lifecycle (§6.2) — Pending → … → Ready / PartiallyReady / Failed / Stale.
 */
import crypto from "node:crypto";
import { ulid } from "../../stage1/src/ulid.js";

export const DOC_STATES = Object.freeze([
  "pending",
  "hashing",
  "duplicate",
  "extracting",
  "chunking",
  "embedding",
  "partially_ready",
  "ready",
  "stale",
  "failed",
  "deleting",
]);

export function createPendingDocument(catalog, { title, mime, sourceKind = "upload", sourceRef = null, byteSize = 0 }) {
  const docId = ulid();
  const now = new Date().toISOString();
  catalog
    .prepare(
      `INSERT INTO documents(doc_id, title, mime, byte_size, blob_hash, source_kind, source_ref,
        content_hash, state, added_at)
       VALUES (?, ?, ?, ?, '', ?, ?, '', 'pending', ?)`
    )
    .run(docId, title, mime, byteSize, sourceKind, sourceRef, now);
  return docId;
}

export function setDocState(catalog, docId, state, extra = {}) {
  if (!DOC_STATES.includes(state)) {
    throw new Error(`bad doc state: ${state}`);
  }
  const sets = ["state = ?"];
  const vals = [state];
  if (extra.blob_hash !== undefined) {
    sets.push("blob_hash = ?");
    vals.push(extra.blob_hash);
  }
  if (extra.content_hash !== undefined) {
    sets.push("content_hash = ?");
    vals.push(extra.content_hash);
  }
  if (extra.byte_size !== undefined) {
    sets.push("byte_size = ?");
    vals.push(extra.byte_size);
  }
  if (extra.ingest_error !== undefined) {
    sets.push("ingest_error = ?");
    vals.push(extra.ingest_error);
  }
  if (extra.indexed_at !== undefined) {
    sets.push("indexed_at = ?");
    vals.push(extra.indexed_at);
  }
  vals.push(docId);
  catalog.prepare(`UPDATE documents SET ${sets.join(", ")} WHERE doc_id = ?`).run(...vals);
}

export function getDocument(catalog, docId) {
  return catalog.prepare(`SELECT * FROM documents WHERE doc_id = ?`).get(docId);
}

export function findByContentHash(catalog, contentHash) {
  return catalog
    .prepare(`SELECT * FROM documents WHERE content_hash = ? AND state = 'ready' LIMIT 1`)
    .get(contentHash);
}

export function textContentHash(text) {
  return crypto.createHash("sha256").update(text, "utf8").digest("hex");
}
