/**
 * WorkspaceHandle — the only way into a workspace (§4.1 / §4.4).
 * Opaque: mutation APIs take the handle object, never a workspace id string.
 */
import crypto from "node:crypto";
import { openCatalog } from "../../stage1/src/stores.js";
import { ulid } from "../../stage1/src/ulid.js";

const INTERNAL = Symbol("shinrai.workspace.internal");

export function isWorkspaceHandle(h) {
  return Boolean(h && h[INTERNAL]);
}

export function peekInternal(h) {
  if (!isWorkspaceHandle(h)) {
    const err = new Error("API requires WorkspaceHandle — ambient workspace id refused");
    err.code = "NO_HANDLE";
    throw err;
  }
  return h[INTERNAL];
}

function assertMutable(h) {
  const inn = peekInternal(h);
  if (inn.state === "Closed") {
    const err = new Error("workspace handle is closed");
    err.code = "HANDLE_CLOSED";
    throw err;
  }
  if (!inn.catalog) {
    const err = new Error("workspace catalog not open");
    err.code = "NOT_OPEN";
    throw err;
  }
  return inn;
}

export function createHandle({ id, product, paths, wdk, passphrase, catalog, state = "Ready" }) {
  const handle = {
    get product() {
      return product;
    },
    get state() {
      return this[INTERNAL].state;
    },
    summary() {
      return {
        id,
        product,
        state: this[INTERNAL].state,
        lastActiveAt: this[INTERNAL].lastActiveAt,
      };
    },
    addDocument({ title, mime = "text/plain", bytes = Buffer.alloc(0), blobHash }) {
      const inn = assertMutable(this);
      const now = new Date().toISOString();
      const docId = ulid();
      const hash =
        blobHash || crypto.createHash("sha256").update(bytes).digest("hex");
      inn.catalog
        .prepare(
          `INSERT INTO documents(doc_id, title, mime, byte_size, blob_hash, source_kind,
            content_hash, state, added_at) VALUES (?, ?, ?, ?, ?, 'upload', ?, 'ready', ?)`
        )
        .run(docId, title, mime, bytes.length, hash, hash, now);
      inn.lastActiveAt = Date.now();
      return docId;
    },
    listDocuments() {
      const inn = assertMutable(this);
      inn.lastActiveAt = Date.now();
      return inn.catalog
        .prepare(`SELECT doc_id, title, blob_hash, state FROM documents ORDER BY added_at`)
        .all();
    },
    indexCapability() {
      assertMutable(this);
      const cap = {
        kind: "index.paths",
        workspaceId: id,
        indexDb: paths.index,
        vectorsDir: paths.vectors,
        revoked: false,
      };
      cap.revoke = () => {
        cap.revoked = true;
      };
      return Object.seal(cap);
    },
    close(reason = "close") {
      const inn = this[INTERNAL];
      if (inn.state === "Closed") return;
      inn.state = "Closing";
      try {
        if (inn.catalog) {
          try {
            inn.catalog.pragma("wal_checkpoint(TRUNCATE)");
          } catch {
            /* ignore */
          }
          inn.catalog.close();
        }
      } finally {
        if (inn.wdk) inn.wdk.fill(0);
        inn.wdk = null;
        inn.passphrase = null;
        inn.catalog = null;
        inn.state = "Closed";
        inn.closeReason = reason;
      }
    },
  };

  Object.defineProperty(handle, INTERNAL, {
    value: {
      id,
      product,
      paths,
      wdk,
      passphrase,
      catalog,
      state,
      lastActiveAt: Date.now(),
      closeReason: null,
    },
    enumerable: false,
  });

  return handle;
}

/** Mutation probe: open foreign catalog with this handle's key — must not read foreign rows. */
export function tryOpenForeignCatalog(handle, foreignCatalogPath) {
  const inn = peekInternal(handle);
  if (!inn.passphrase) {
    return { ok: false, error: "no passphrase (closed)" };
  }
  try {
    const db = openCatalog(foreignCatalogPath, inn.passphrase);
    let versionRow;
    try {
      versionRow = db
        .prepare(`SELECT value FROM schema_meta WHERE key = 'catalog_version'`)
        .get();
    } catch (err) {
      db.close();
      return { ok: false, error: `query_failed: ${err.message || err}` };
    }
    // Wrong SQLCipher key often opens as an empty DB illusion — treat as sealed.
    if (!versionRow) {
      db.close();
      return { ok: false, error: "wrong_key_empty_illusion" };
    }
    const docs = db.prepare(`SELECT title FROM documents`).all();
    db.close();
    return { ok: true, docs, version: versionRow.value };
  } catch (err) {
    return { ok: false, error: String(err.message || err) };
  }
}
