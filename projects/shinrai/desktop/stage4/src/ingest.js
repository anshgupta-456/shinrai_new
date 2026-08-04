/**
 * Ingest pipeline with checkpoints (§6.3) + F5 fence writes.
 *
 * Binding split:
 * - Laptop: blobs · catalog · index.db (permanent state)
 * - Server: Unlimited-OCR extract + Spark embed (when serverCompute)
 * - Hermetic Stage 4 gate keeps synthetic planPages (durable kill/resume proof)
 */
import fs from "node:fs";
import path from "node:path";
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
import { sparkExtract } from "./sparkExtract.js";
import { sparkEmbed, SPARK_EMBED_DIM } from "./sparkEmbed.js";

function ensureIndexSchema(indexDb) {
  const cols = indexDb.prepare(`PRAGMA table_info(chunks)`).all().map((c) => c.name);
  if (cols.length && !cols.includes("chunk_index")) {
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
      bbox_json TEXT,
      embed_state TEXT NOT NULL DEFAULT 'pending'
    );
    CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id, chunk_index);
  `);
  // Additive column for older stage4 index.db files
  const after = indexDb.prepare(`PRAGMA table_info(chunks)`).all().map((c) => c.name);
  if (!after.includes("bbox_json")) {
    try {
      indexDb.exec(`ALTER TABLE chunks ADD COLUMN bbox_json TEXT`);
    } catch {
      /* already present / race */
    }
  }
}

function vectorsDirFor(indexPath) {
  return path.join(path.dirname(indexPath), "vectors");
}

export class IngestService {
  /**
   * @param {object} opts
   * @param {*} opts.catalog open catalog db
   * @param {string} opts.blobsRoot
   * @param {Buffer} opts.wdk
   * @param {string} opts.indexPath
   * @param {number} [opts.pages] synthetic page count for hermetic gate
   * @param {boolean} [opts.serverCompute] use server OCR+embed (stubs if URLs unset)
   */
  constructor({
    catalog,
    blobsRoot,
    wdk,
    indexPath,
    pages = 2000,
    serverCompute = process.env.SHINRAI_SERVER_COMPUTE === "1",
  }) {
    this.catalog = catalog;
    this.blobsRoot = blobsRoot;
    this.wdk = wdk;
    this.indexPath = indexPath;
    this.pages = pages;
    this.serverCompute = !!serverCompute;
    this.jobs = new JobStore(catalog);
    this.ownerId = `ingest-${process.pid}`;
    this.lastExtractMeta = null;
    this.lastEmbedMeta = null;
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
    // Blob first, row second (§7.1) — local permanent state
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
      payload: {
        docId,
        blobHash,
        pages: this.pages,
        serverCompute: this.serverCompute,
        filename: title || "upload.bin",
      },
      priority: 8,
      idemKey,
    });
    return { docId, jobId, deduped };
  }

  /**
   * Run one claim cycle. Optional killAfterPage for gate.
   */
  tick({ killAfterPage = null, staleFenceAttack = null } = {}) {
    const lease = this.jobs.claim(this.ownerId, { leaseMs: 60_000, kinds: ["ingest"] });
    if (!lease) {
      return { done: true };
    }

    if (lease.payload.serverCompute) {
      return this.#tickServerCompute(lease, { killAfterPage, staleFenceAttack });
    }
    return this.#tickSynthetic(lease, { killAfterPage, staleFenceAttack });
  }

  /** Hermetic Stage 4 path — synthetic pages, durable checkpoints only. */
  #tickSynthetic(lease, { killAfterPage, staleFenceAttack }) {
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
              primary_content, wakati, char_start, char_end, page_start, page_end, bbox_json, embed_state)
             VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'pending')`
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

        if (page % 50 === 0 || page === pagePlan.length - 1) {
          this.jobs.checkpoint(lease.jobId, lease.fence, {
            next_page: page + 1,
            chunks_written: page + 1,
          });
        }

        if (killAfterPage !== null && page >= killAfterPage) {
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

        if (staleFenceAttack && page === staleFenceAttack.page) {
          try {
            this.jobs.checkpoint(lease.jobId, staleFenceAttack.fence, {
              next_page: 0,
              evil: true,
            });
            index.close();
            return { done: false, staleRejected: false, jobId: lease.jobId };
          } catch (err) {
            if (err.code !== "STALE_FENCE") throw err;
          }
        }
      }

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
        server_compute: false,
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

  /**
   * Server-compute path: local blob → product OCR → local chunks → Spark embed → local vectors.
   * Extract runs once (checkpointed); page loop allows kill/resume on chunk writes.
   */
  async #tickServerComputeAsync(lease, { killAfterPage }) {
    const { docId, blobHash, filename } = lease.payload;
    const startPage = lease.checkpoint?.next_page || 0;
    setDocState(this.catalog, docId, startPage === 0 ? "hashing" : "partially_ready");

    const plain = getBlob(this.blobsRoot, this.wdk, blobHash);
    if (!plain) {
      this.jobs.fail(lease.jobId, lease.fence, "blob missing");
      setDocState(this.catalog, docId, "failed", { ingest_error: "blob missing" });
      return { done: false, jobId: lease.jobId, error: "blob missing" };
    }

    let pagePlan = lease.checkpoint?.page_plan || null;
    let extractMeta = lease.checkpoint?.extract_meta || null;

    if (!pagePlan) {
      setDocState(this.catalog, docId, "extracting", {
        content_hash: textContentHash(plain.toString("utf8")),
      });
      const extracted = await sparkExtract(plain, {
        filename: filename || "upload.bin",
        forceStub: !process.env.SIL_PRODUCT_OCR_URL,
      });
      if (!extracted.not_spark_ocr) {
        throw new Error("product OCR must set not_spark_ocr");
      }
      pagePlan = extracted.chunks.map((c, i) => ({
        page: c.page ?? i,
        text: c.text,
        char_start: c.char_start,
        char_end: c.char_end,
        bbox: extracted.regions?.[i]?.bbox || c.bbox || null,
      }));
      if (!pagePlan.length) {
        pagePlan = [{ page: 0, text: extracted.markdown || "(empty)", char_start: 0, char_end: 0, bbox: null }];
      }
      extractMeta = {
        backend: extracted.backend,
        not_spark_ocr: true,
        stub: !!extracted.stub,
      };
      this.lastExtractMeta = extractMeta;
      this.jobs.checkpoint(lease.jobId, lease.fence, {
        next_page: 0,
        page_plan: pagePlan,
        extract_meta: extractMeta,
      });
    }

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
              primary_content, wakati, char_start, char_end, page_start, page_end, bbox_json, embed_state)
             VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')`
          )
          .run(
            chunkId,
            docId,
            p.page,
            p.text,
            p.text,
            wakatiStub(p.text),
            p.char_start ?? null,
            p.char_end ?? null,
            p.page,
            p.page,
            p.bbox ? JSON.stringify(p.bbox) : null
          );

        this.jobs.checkpoint(lease.jobId, lease.fence, {
          next_page: page + 1,
          chunks_written: page + 1,
          page_plan: pagePlan,
          extract_meta: extractMeta,
        });

        if (killAfterPage !== null && page >= killAfterPage) {
          index.close();
          setDocState(this.catalog, docId, "partially_ready");
          return {
            done: false,
            killed: true,
            page,
            fence: lease.fence,
            jobId: lease.jobId,
            server_compute: true,
          };
        }
      }

      setDocState(this.catalog, docId, "embedding");
      const rows = index
        .prepare(
          `SELECT chunk_id, content FROM chunks WHERE doc_id = ? ORDER BY chunk_index`
        )
        .all(docId);
      const emb = await sparkEmbed(
        rows.map((r) => r.content),
        { forceStub: !process.env.SHINRAI_SPARK_URL }
      );
      this.lastEmbedMeta = {
        backend: emb.backend,
        stub: emb.stub,
        dim: emb.dim,
      };

      // Persist vectors next to index.db (local state)
      const vdir = vectorsDirFor(this.indexPath);
      fs.mkdirSync(vdir, { recursive: true, mode: 0o700 });
      const metaPath = path.join(vdir, "embed-meta.json");
      const vectorsPath = path.join(vdir, `vectors.f32.${emb.dim}.bin`);
      const buf = Buffer.alloc(rows.length * emb.dim * 4);
      for (let i = 0; i < emb.vectors.length; i += 1) {
        const v = emb.vectors[i];
        for (let d = 0; d < emb.dim; d += 1) {
          buf.writeFloatLE(v[d], (i * emb.dim + d) * 4);
        }
      }
      fs.writeFileSync(vectorsPath, buf);
      fs.writeFileSync(
        metaPath,
        JSON.stringify(
          {
            dim: emb.dim,
            backend: emb.backend,
            stub: emb.stub,
            doc_id: docId,
            chunk_ids: rows.map((r) => r.chunk_id),
            expected_dim: SPARK_EMBED_DIM,
          },
          null,
          2
        ) + "\n"
      );

      index.prepare(`UPDATE chunks SET embed_state = 'embedded' WHERE doc_id = ?`).run(docId);
      const count = rows.length;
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
        server_compute: true,
        extract: extractMeta,
        embed: this.lastEmbedMeta,
        vectors_path: vectorsPath,
        vectors_dim: emb.dim,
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

  #tickServerCompute(_lease, _opts) {
    // Sync tick cannot await live OCR without blocking the event loop.
    throw new Error(
      "server_compute_requires_tickAsync — call ingest.tickAsync() when serverCompute=true"
    );
  }

  /** Preferred entry for server-compute ingest (live or hermetic stubs). */
  async tickAsync(opts = {}) {
    const lease = this.jobs.claim(this.ownerId, { leaseMs: 600_000, kinds: ["ingest"] });
    if (!lease) return { done: true };
    if (!lease.payload.serverCompute) {
      return this.#tickSynthetic(lease, opts);
    }
    return this.#tickServerComputeAsync(lease, opts);
  }

  chunkCount(docId) {
    const index = openPlain(this.indexPath);
    ensureIndexSchema(index);
    const n = index.prepare(`SELECT COUNT(*) AS n FROM chunks WHERE doc_id = ?`).get(docId).n;
    index.close();
    return n;
  }
}
