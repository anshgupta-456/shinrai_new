/**
 * Local retrieval runtime (§9) — plan → wakati → BM25 + dense → RRF.
 * Rerank/verify are Spark stages; offline/local path returns fusion order.
 *
 * Live dense vectors: pass `embedFn` (e.g. stage4 sparkEmbed) with dim=1024.
 * Hermetic Stage 5 gate keeps hashEmbed(dim=64).
 */
import { openPlain } from "../../stage1/src/stores.js";
import { DenseIndex, hashEmbed } from "./dense.js";
import { rrfFuse } from "./rrf.js";
import { SudachiTokenizer } from "./sudachi.js";
import { applyLocalQuality, validateCitations } from "./quality.js";

export function ensureRetrievalSchema(indexDb) {
  const cols = indexDb.prepare(`PRAGMA table_info(chunks)`).all().map((c) => c.name);
  if (cols.length && !cols.includes("wakati")) {
    indexDb.exec(`DROP TABLE IF EXISTS chunks`);
    indexDb.exec(`DROP TABLE IF EXISTS chunks_fts`);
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
      embed_state TEXT NOT NULL DEFAULT 'pending',
      project_id TEXT,
      bbox_json TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id, chunk_index);
  `);
  const after = indexDb.prepare(`PRAGMA table_info(chunks)`).all().map((c) => c.name);
  if (!after.includes("bbox_json")) {
    try {
      indexDb.exec(`ALTER TABLE chunks ADD COLUMN bbox_json TEXT`);
    } catch {
      /* ignore */
    }
  }
  const fts = indexDb
    .prepare(`SELECT name FROM sqlite_master WHERE type='table' AND name='chunks_fts'`)
    .get();
  if (!fts) {
    indexDb.exec(`
      CREATE VIRTUAL TABLE chunks_fts USING fts5(
        wakati,
        content='chunks',
        content_rowid='rowid'
      );
    `);
  }
}

export function planQuery(query) {
  const filters = {};
  let q = query;
  const proj = q.match(/\bin:(\S+)/);
  if (proj) {
    filters.project = proj[1];
    q = q.replace(proj[0], "").trim();
  }
  const lang = /[\u3040-\u30ff\u3400-\u9fff]/.test(q) ? "ja" : "en";
  return { text: q, filters, lang, k: 40 };
}

export class RetrievalRuntime {
  /**
   * @param {object} opts
   * @param {string} opts.indexPath
   * @param {string} opts.vectorsDir
   * @param {number} [opts.dim=64] hermetic default; use 1024 with Spark embedFn
   * @param {Function} [opts.embedFn] async (texts) => Float32Array[] | {vectors, backend}
   * @param {Function} [opts.rerankFn] async (query, passages) => {results, backend}
   */
  constructor({
    indexPath,
    vectorsDir,
    dim = 64,
    tokenizer = null,
    embedFn = null,
    rerankFn = null,
  }) {
    this.indexPath = indexPath;
    this.vectorsDir = vectorsDir;
    this.dim = dim;
    this.tokenizer = tokenizer || new SudachiTokenizer();
    this.embedFn = embedFn;
    this.rerankFn = rerankFn;
    this.dense = new DenseIndex({ dir: vectorsDir, dim, binaryThreshold: 200_000 });
    this._db = null;
    this.lastEmbedBackend = embedFn ? "spark_or_custom" : "hashEmbed_hermetic";
  }

  db() {
    if (!this._db) {
      this._db = openPlain(this.indexPath);
      ensureRetrievalSchema(this._db);
    }
    return this._db;
  }

  async #embedTexts(texts) {
    if (this.embedFn) {
      const out = await this.embedFn(texts);
      const vecs = out?.vectors || out;
      this.lastEmbedBackend = out?.backend || "custom_embedFn";
      return Array.from(vecs).map((v) =>
        v instanceof Float32Array ? v : Float32Array.from(v)
      );
    }
    this.lastEmbedBackend = "hashEmbed_hermetic";
    return texts.map((t) => hashEmbed(t, this.dim));
  }

  async indexChunk({
    chunkId,
    docId,
    chunkIndex,
    content,
    projectId = null,
    page = null,
    bbox = null,
    vector = null,
  }) {
    const db = this.db();
    const wakati = await this.tokenizer.wakati(content);
    const info = db
      .prepare(
        `INSERT INTO chunks(chunk_id, doc_id, doc_version, chunk_index, content, primary_content,
          wakati, page_start, page_end, embed_state, project_id, bbox_json)
         VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, 'embedded', ?, ?)`
      )
      .run(
        chunkId,
        docId,
        chunkIndex,
        content,
        content,
        wakati,
        page,
        page,
        projectId,
        bbox ? JSON.stringify(bbox) : null
      );
    const rowid = Number(info.lastInsertRowid);
    db.prepare(`INSERT INTO chunks_fts(rowid, wakati) VALUES (?, ?)`).run(rowid, wakati);
    const vec = vector || (await this.#embedTexts([wakati]))[0];
    if (vec.length !== this.dim) {
      throw new Error(`embed dim mismatch: got ${vec.length} expected ${this.dim}`);
    }
    const denseRow = this.dense.append(vec);
    return { rowid, denseRow, wakati, dim: this.dim, backend: this.lastEmbedBackend };
  }

  finalizeIndex() {
    this.dense.buildTiers();
  }

  bm25(wakatiQuery, { topK = 40, projectId = null } = {}) {
    const db = this.db();
    const q = wakatiQuery
      .split(/\s+/)
      .filter(Boolean)
      .map((t) => `"${t.replace(/"/g, "")}"`)
      .join(" ");
    if (!q) return [];
    let sql = `
      SELECT c.rowid AS rowid, c.chunk_id AS chunk_id, c.doc_id AS doc_id, c.content AS content,
             bm25(chunks_fts) AS score
      FROM chunks_fts
      JOIN chunks c ON c.rowid = chunks_fts.rowid
      WHERE chunks_fts MATCH ?
    `;
    const params = [q];
    if (projectId) {
      sql += ` AND c.project_id = ?`;
      params.push(projectId);
    }
    sql += ` ORDER BY score LIMIT ?`;
    params.push(topK);
    const rows = db.prepare(sql).all(...params);
    return rows.map((r, i) => ({
      id: r.chunk_id,
      rowid: r.rowid,
      doc_id: r.doc_id,
      content: r.content,
      score: r.score,
      rank: i,
    }));
  }

  denseSearch(wakatiQuery, { topK = 40, allowRowids = null, queryVector = null } = {}) {
    const qv = queryVector || hashEmbed(wakatiQuery, this.dim);
    const hits = this.dense.search(qv, { topK, allowRowids });
    const db = this.db();
    return hits.map((h, i) => {
      const row = db
        .prepare(`SELECT chunk_id, doc_id, content FROM chunks WHERE rowid = ?`)
        .get(h.rowid + 1);
      return {
        id: row?.chunk_id || `row-${h.rowid}`,
        rowid: h.rowid + 1,
        doc_id: row?.doc_id,
        content: row?.content,
        score: h.score,
        rank: i,
      };
    });
  }

  async retrieve(query, { topK = 12, offline = false, quality = true, rerank = false } = {}) {
    const t0 = performance.now();
    const plan = planQuery(query);
    const wakatiQ = await this.tokenizer.wakati(plan.text);
    const tTok = performance.now();

    const bm25Hits = this.bm25(wakatiQ, {
      topK: plan.k,
      projectId: plan.filters.project || null,
    });
    const tBm = performance.now();

    let denseHits = [];
    let denseMs = 0;
    let queryVector = null;
    if (!offline || this.dense.rows > 0) {
      const d0 = performance.now();
      if (!offline && this.embedFn) {
        queryVector = (await this.#embedTexts([wakatiQ]))[0];
      }
      let allow = null;
      if (plan.filters.project) {
        allow = this.db()
          .prepare(`SELECT rowid - 1 AS r FROM chunks WHERE project_id = ?`)
          .all(plan.filters.project)
          .map((x) => x.r);
      }
      denseHits = this.denseSearch(wakatiQ, {
        topK: plan.k,
        allowRowids: allow,
        queryVector,
      });
      denseMs = performance.now() - d0;
    }
    const fused = rrfFuse(
      denseHits.map((h) => ({ id: h.id, rank: h.rank })),
      bm25Hits.map((h) => ({ id: h.id, rank: h.rank }))
    ).slice(0, Math.max(topK, rerank ? 40 : topK));

    const byId = new Map([...bm25Hits, ...denseHits].map((h) => [h.id, h]));
    let results = fused.map((f) => ({
      ...f,
      ...(byId.get(f.id) || {}),
    }));

    let rerankMeta = null;
    if (rerank && this.rerankFn && !offline && results.length) {
      const passages = results.map((r) => r.content || "");
      const rr = await this.rerankFn(plan.text, passages);
      rerankMeta = { backend: rr.backend || "spark-rerank", stub: !!rr.stub };
      const order = (rr.results || [])
        .slice()
        .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
        .map((r) => r.index);
      if (order.length) {
        results = order.map((i, rank) => ({ ...results[i], rank })).filter(Boolean);
      }
    }
    results = results.slice(0, topK);

    let qualityOut = null;
    if (quality) {
      qualityOut = applyLocalQuality(plan.text, results, {
        denseIds: denseHits.map((h) => h.id),
        bm25Ids: bm25Hits.map((h) => h.id),
      });
      results = qualityOut.results;
    }

    return {
      plan,
      wakati: wakatiQ,
      results,
      evidence: qualityOut?.evidence || null,
      sufficiency: qualityOut?.sufficiency || null,
      dropped: qualityOut?.dropped || null,
      timings: {
        tokenize_ms: tTok - t0,
        bm25_ms: tBm - tTok,
        dense_ms: denseMs,
        total_local_ms: performance.now() - t0,
      },
      degraded: offline ? "bm25_or_cached_dense" : null,
      embed_backend: this.lastEmbedBackend,
      rerank: rerankMeta,
    };
  }

  validateAnswerCitations(answerText, evidence) {
    return validateCitations(answerText, evidence || []);
  }

  close() {
    if (this._db) {
      this._db.close();
      this._db = null;
    }
    return this.tokenizer.close();
  }
}
