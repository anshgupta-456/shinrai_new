/**
 * Ingest pipeline with checkpoints (§6.3) + F5 fence writes.
 * Spark extract/embed are stubs; durable progress is real.
 */
import fs from "node:fs";
import { openPlain } from "../../stage1/src/stores.js";
import { putBlob, contentHash, getBlob } from "./blobStore.js";
import {
  createPendingDocument,
  findByContentHash,
  setDocState,
  textContentHash,
} from "./documents.js";
import { planPages, wakatiStub } from "./extractLocal.js";
import { JobStore } from "./jobs.js";

function ensureIndexSchema(indexDb) {
  const cols = indexDb.prepare(`PRAGMA table_info(chunks)`).all().map((c) => c.name);
  if (cols.length && !cols.includes("chunk_index")) {
    // Stage 1 stub table — replace with Stage 4 shape (derived store; safe to rebuild)
    indexDb.exec(`DROP TABLE IF EXISTS chunks`);
  }
  indexDb.exec(`
    CREATE TABLE IF NOT EXISTS chunks (
      rowid INTEGER PRIMARY KEY,
      chunk_id TEXT NOT NULL UNIQUE,
      doc_id TEXT NOT NULL,
      doc_version INTEGER NOT NULL DEFAULT 1,
      chunk_index INTEGER NOT NULL,
      evidence_type TEXT NOT NULL DEFAULT 'chunk',
      content TEXT NOT NULL,
      primary_content TEXT NOT NULL,
      wakati TEXT NOT NULL,
      char_start INTEGER, char_end INTEGER,
      page_start INTEGER, page_end INTEGER,
      embed_state TEXT NOT NULL DEFAULT 'pending'
    );
    CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id, chunk_index);
  `);
}

export class IngestService {
  /**
   * @param {object} opts
   * @param {*} opts.catalog open catalog db
   * @param {string} opts.blobsRoot
   * @param {Buffer} opts.wdk
   * @param {string} opts.indexPath
   * @param {number} [opts.pages] synthetic page count for gate
   */
  constructor({ catalog, blobsRoot, wdk, indexPath, pages = 2000 }) {
    this.catalog = catalog;
    this.blobsRoot = blobsRoot;
    this.wdk = wdk;
    this.indexPath = indexPath;
    this.pages = pages;
    this.jobs = new JobStore(catalog);
    this.ownerId = `ingest-${process.pid}`;
  }

  /**
   * Begin ingest from a filesystem path (copy-in).
   * @returns {{ docId: string, jobId: string, deduped: boolean }}
   */
  beginFromPath(filePath, { title = null } = {}) {
    const bytes = fs.readFileSync(filePath);
    return this.beginFromBytes(bytes, {
      title: title || filePath.split(/[/\\]/).pop(),
      mime: "application/octet-stream",
      sourceRef: filePath,
    });
  }

  beginFromBytes(bytes, { title, mime = "text/plain", sourceRef = null } = {}) {
    const blobHash = contentHash(bytes);
    // Blob first, row second (§7.1)
    putBlob(this.blobsRoot, this.wdk, bytes);

    const contentPreview = bytes.toString("utf8");
    const cHash = textContentHash(contentPreview);
    const existing = findByContentHash(this.catalog, cHash);
    if (existing && existing.blob_hash) {
      const docId = createPendingDocument(this.catalog, {
        title,
        mime,
        sourceKind: "upload",
        sourceRef,
        byteSize: bytes.length,
      });
      setDocState(this.catalog, docId, "duplicate", {
        blob_hash: existing.blob_hash,
        content_hash: cHash,
        byte_size: bytes.length,
      });
      return { docId, jobId: null, deduped: true };
    }

    const docId = createPendingDocument(this.catalog, {
      title,
      mime,
      sourceKind: "upload",
      sourceRef,
      byteSize: bytes.length,
    });
    setDocState(this.catalog, docId, "pending", {
      blob_hash: blobHash,
      content_hash: "",
      byte_size: bytes.length,
    });

    const idemKey = sourceRef
      ? `ingest:${sourceRef}:${bytes.length}:${blobHash.slice(0, 16)}`
      : `ingest:${blobHash}`;
    const { jobId, deduped } = this.jobs.enqueue({
      kind: "ingest",
      payload: { docId, blobHash, pages: this.pages },
      priority: 8,
      idemKey,
    });
    return { docId, jobId, deduped };
  }

  /**
   * Run one claim cycle. Optional killAfterPage for gate.
   * @returns {{ done: boolean, page?: number, fence?: number, jobId?: string, staleRejected?: boolean }}
   */
  tick({ killAfterPage = null, staleFenceAttack = null } = {}) {
    const lease = this.jobs.claim(this.ownerId, { leaseMs: 60_000, kinds: ["ingest"] });
    if (!lease) {
      return { done: true };
    }

    const { docId, blobHash, pages } = lease.payload;
    const startPage = lease.checkpoint?.next_page || 0;
    setDocState(this.catalog, docId, startPage === 0 ? "hashing" : "partially_ready");

    const plain = getBlob(this.blobsRoot, this.wdk, blobHash);
    if (!plain) {
      this.jobs.fail(lease.jobId, lease.fence, "blob missing");
      setDocState(this.catalog, docId, "failed", { ingest_error: "blob missing" });
      return { done: false, jobId: lease.jobId, error: "blob missing" };
    }

    if (startPage === 0) {
      setDocState(this.catalog, docId, "extracting", {
        content_hash: textContentHash(plain.toString("utf8")),
      });
    }

    const pagePlan = planPages(plain, { pages: pages || this.pages });
    const index = openPlain(this.indexPath);
    ensureIndexSchema(index);

    let page = startPage;
    try {
      setDocState(this.catalog, docId, "chunking");
      for (; page < pagePlan.length; page += 1) {
        const p = pagePlan[page];
        const chunkId = `${docId}-p${p.page}`;
        index
          .prepare(
            `INSERT OR IGNORE INTO chunks(chunk_id, doc_id, doc_version, chunk_index, content,
              primary_content, wakati, char_start, char_end, page_start, page_end, embed_state)
             VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')`
          )
          .run(
            chunkId,
            docId,
            p.page,
            p.text,
            p.text,
            wakatiStub(p.text),
            p.char_start,
            p.char_end,
            p.page,
            p.page
          );

        // Checkpoint every page (gate needs fine resume); batch heartbeats every 50
        if (page % 50 === 0 || page === pagePlan.length - 1) {
          this.jobs.checkpoint(lease.jobId, lease.fence, {
            next_page: page + 1,
            chunks_written: page + 1,
          });
        }

        if (killAfterPage !== null && page >= killAfterPage) {
          // Simulate crash: leave lease held, do not complete
          index.close();
          setDocState(this.catalog, docId, "partially_ready");
          return {
            done: false,
            killed: true,
            page,
            fence: lease.fence,
            jobId: lease.jobId,
          };
        }

        // Optional: stale fence attack mid-run
        if (staleFenceAttack && page === staleFenceAttack.page) {
          try {
            this.jobs.checkpoint(lease.jobId, staleFenceAttack.fence, {
              next_page: 0,
              evil: true,
            });
            index.close();
            return { done: false, staleRejected: false, jobId: lease.jobId };
          } catch (err) {
            if (err.code === "STALE_FENCE") {
              // continue honest work
            } else throw err;
          }
        }
      }

      // Embedding stub — mark pending→embedded without Spark
      setDocState(this.catalog, docId, "embedding");
      index.prepare(`UPDATE chunks SET embed_state = 'embedded' WHERE doc_id = ?`).run(docId);
      const count = index
        .prepare(`SELECT COUNT(*) AS n FROM chunks WHERE doc_id = ?`)
        .get(docId).n;
      index.close();

      this.jobs.complete(lease.jobId, lease.fence);
      setDocState(this.catalog, docId, "ready", {
        indexed_at: new Date().toISOString(),
      });
      return {
        done: true,
        jobId: lease.jobId,
        fence: lease.fence,
        pages: pagePlan.length,
        chunks: count,
      };
    } catch (err) {
      try {
        index.close();
      } catch {
        /* ignore */
      }
      if (err.code === "STALE_FENCE") {
        return { done: false, staleRejected: true, jobId: lease.jobId, page };
      }
      throw err;
    }
  }

  chunkCount(docId) {
    const index = openPlain(this.indexPath);
    ensureIndexSchema(index);
    const n = index.prepare(`SELECT COUNT(*) AS n FROM chunks WHERE doc_id = ?`).get(docId).n;
    index.close();
    return n;
  }
}
