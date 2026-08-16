/**
 * Tiered dense index (§8.3) — binary / int8 / float32.
 * Stage 5: pure JS SIMD-ish loops; native addon later.
 * Row index === chunks.rowid; never reuse.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

function l2normalize(vec) {
  let s = 0;
  for (let i = 0; i < vec.length; i += 1) s += vec[i] * vec[i];
  const n = Math.sqrt(s) || 1;
  for (let i = 0; i < vec.length; i += 1) vec[i] /= n;
  return vec;
}

/** Deterministic lexical pseudo-embedding — hermetic Stage 5 gate / offline degrade ONLY.
 * Live path uses Spark alias `embed` (1024-d) via stage4/sparkEmbed.js — never this. */
export function hashEmbed(text, dim = 64) {
  const out = new Float32Array(dim);
  const tokens =
    text.includes(" ") && !/[\u3040-\u9fff]{8,}/.test(text)
      ? text.split(/\s+/).filter(Boolean)
      : (text.match(/[\u3040-\u30ff\u3400-\u9fff]+|[A-Za-z0-9]+/g) || [text]).filter(Boolean);
  const scale = 1 / Math.sqrt(Math.max(1, tokens.length));
  for (const t of tokens) {
    const h = crypto.createHash("sha256").update(t, "utf8").digest();
    for (let i = 0; i < dim; i += 1) {
      const b = h[i % h.length];
      out[i] += ((b / 127.5) - 1) * scale;
    }
  }
  return l2normalize(out);
}

function toBinary(vec) {
  const bytes = Math.ceil(vec.length / 8);
  const buf = Buffer.alloc(bytes);
  for (let i = 0; i < vec.length; i += 1) {
    if (vec[i] >= 0) {
      buf[i >> 3] |= 1 << (i & 7);
    }
  }
  return buf;
}

function toInt8(vec) {
  const out = Buffer.alloc(vec.length);
  for (let i = 0; i < vec.length; i += 1) {
    // symmetric int8 approx on [-1,1]
    out[i] = Math.max(-127, Math.min(127, Math.round(vec[i] * 127)));
  }
  return out;
}

function hamming(a, b) {
  let d = 0;
  for (let i = 0; i < a.length; i += 1) {
    d += POPCNT[a[i] ^ b[i]];
  }
  return d;
}

const POPCNT = new Uint8Array(256);
for (let i = 0; i < 256; i += 1) {
  let x = i;
  let c = 0;
  while (x) {
    c += x & 1;
    x >>= 1;
  }
  POPCNT[i] = c;
}

function int8Dot(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i += 1) {
    const av = a[i] > 127 ? a[i] - 256 : a[i];
    const bv = b[i] > 127 ? b[i] - 256 : b[i];
    s += av * bv;
  }
  return s;
}

function f32Dot(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i += 1) s += a[i] * b[i];
  return s;
}

/** Best-effort durable publish (Windows may no-op some fsync cases — still rename after write). */
function fsyncFile(filePath) {
  const fd = fs.openSync(filePath, "r+");
  try {
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
}

/** Zero-padded generation stem: vectors.i8.g0003 */
export function i8GenerationName(generation) {
  return `vectors.i8.g${String(generation).padStart(4, "0")}`;
}

/**
 * Tiered dense index (§8.3) + DT-2 CoW compaction.
 * Never mutates a published generation file — write `*.new`, fsync, rename to next gen.
 */
export class DenseIndex {
  /**
   * @param {object} opts
   * @param {string} opts.dir vectors directory
   * @param {number} [opts.dim]
   * @param {number} [opts.binaryThreshold] build binary tier above this row count
   * @param {number} [opts.tombstoneCompactRatio] default 0.20 (desktop-runtime §8.3)
   */
  constructor({ dir, dim = 64, binaryThreshold = 200_000, tombstoneCompactRatio = 0.2 }) {
    this.dir = dir;
    this.dim = dim;
    this.binaryThreshold = binaryThreshold;
    this.tombstoneCompactRatio = tombstoneCompactRatio;
    this.binaryBytes = Math.ceil(dim / 8);
    this.rows = 0;
    this.generation = 0;
    this._f32 = []; // Float32Array[] — for small corpora / rescore
    this._i8 = null; // Buffer contiguous
    this._bin = null;
    this._tombstone = new Set();
    this._lastRowMap = null; // old→new after compact
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  }

  activeI8Path() {
    return path.join(this.dir, i8GenerationName(this.generation));
  }

  metaPath() {
    return path.join(this.dir, "meta.json");
  }

  /** Append vector; returns 0-based dense rowid. */
  append(vec) {
    const v = vec instanceof Float32Array ? Float32Array.from(vec) : Float32Array.from(vec);
    l2normalize(v);
    const rowid = this.rows;
    this._f32.push(v);
    this.rows += 1;
    return rowid;
  }

  /** Mark deleted; does not shrink the matrix (DT-2 — compact rewrites a new generation). */
  tombstone(rowid) {
    const r = Number(rowid);
    if (!Number.isInteger(r) || r < 0 || r >= this.rows) {
      throw new Error(`tombstone: invalid rowid ${rowid}`);
    }
    this._tombstone.add(r);
  }

  tombstoneRatio() {
    return this.rows === 0 ? 0 : this._tombstone.size / this.rows;
  }

  shouldCompact() {
    return this.tombstoneRatio() >= this.tombstoneCompactRatio;
  }

  /**
   * Publish int8 (+ optional binary) for the current in-memory rows as generation 0
   * (or current generation if already set). Uses CoW publish — never truncates in place.
   * Tombstones require {@link compact} instead.
   */
  buildTiers() {
    if (this._tombstone.size > 0) {
      throw new Error("buildTiers: tombstones present — call compact() for CoW rewrite");
    }
    return this.#publishGeneration({
      generation: this.generation || 0,
      liveRows: this._f32,
      replaceMemory: false,
    });
  }

  /**
   * DT-2 CoW compact: write next generation file; leave prior gen intact until gcPriorGenerations.
   * @param {{ force?: boolean, gcPrior?: boolean }} [opts]
   */
  compact({ force = false, gcPrior = false } = {}) {
    if (!force && !this.shouldCompact()) {
      return { compacted: false, reason: "below_threshold", ratio: this.tombstoneRatio() };
    }
    if (this._f32.length !== this.rows) {
      throw new Error("compact requires in-memory f32 rows (same process as append)");
    }

    const priorGen = this.generation;
    const priorPath = this.activeI8Path();
    const priorBytes = fs.existsSync(priorPath) ? fs.readFileSync(priorPath) : null;

    const live = [];
    const oldToNew = new Map();
    for (let r = 0; r < this.rows; r += 1) {
      if (this._tombstone.has(r)) continue;
      oldToNew.set(r, live.length);
      live.push(this._f32[r]);
    }

    const nextGen = priorGen + 1;
    const published = this.#publishGeneration({
      generation: nextGen,
      liveRows: live.map((vec, i) => ({ rowid: i, vec })),
      replaceMemory: true,
      rowMap: Object.fromEntries(oldToNew),
    });

    const priorStill = priorBytes && fs.existsSync(priorPath) ? fs.readFileSync(priorPath) : null;
    const priorUnchanged =
      priorBytes != null && priorStill != null && Buffer.compare(priorBytes, priorStill) === 0;

    const reclaimed = (priorBytes ? Math.floor(priorBytes.length / this.dim) : 0) - live.length;

    if (gcPrior) {
      this.gcPriorGenerations({ keep: 1 });
    }

    return {
      compacted: true,
      generation: nextGen,
      rows: live.length,
      reclaimed,
      prior_path: priorPath,
      prior_generation: priorGen,
      prior_unchanged: priorUnchanged,
      active_i8: published.active_i8,
      row_map: published.row_map,
    };
  }

  /**
   * Delete generation files older than (current - keep + 1). Production must wait for
   * reader epochs before calling; hermetic gates may call after proving prior_unchanged.
   */
  gcPriorGenerations({ keep = 1 } = {}) {
    const minKeep = this.generation - keep + 1;
    const removed = [];
    for (const name of fs.readdirSync(this.dir)) {
      const m = /^vectors\.i8\.g(\d+)(\.new)?$/.exec(name);
      if (!m || m[2]) continue;
      const g = Number(m[1]);
      if (g < minKeep) {
        fs.unlinkSync(path.join(this.dir, name));
        removed.push(name);
      }
      const bin = `vectors.bin.g${String(g).padStart(4, "0")}`;
      if (g < minKeep && fs.existsSync(path.join(this.dir, bin))) {
        fs.unlinkSync(path.join(this.dir, bin));
      }
    }
    return { removed };
  }

  /** Reload active generation from meta.json + vectors.i8.gN (int8 path; f32 empty). */
  loadFromDisk() {
    const meta = JSON.parse(fs.readFileSync(this.metaPath(), "utf8"));
    this.dim = meta.dim;
    this.rows = meta.rows;
    this.generation = meta.generation ?? 0;
    this.binaryBytes = Math.ceil(this.dim / 8);
    const active = meta.active_i8 || i8GenerationName(this.generation);
    this._i8 = fs.readFileSync(path.join(this.dir, active));
    this._f32 = [];
    this._tombstone = new Set();
    this._lastRowMap = meta.row_map || null;
    if (meta.binary) {
      const binName = meta.active_bin || `vectors.bin.g${String(this.generation).padStart(4, "0")}`;
      const binPath = path.join(this.dir, binName);
      this._bin = fs.existsSync(binPath) ? fs.readFileSync(binPath) : null;
    } else {
      this._bin = null;
    }
    return meta;
  }

  /**
   * @param {{ generation: number, liveRows: {rowid:number, vec:Float32Array}[]|Float32Array[], replaceMemory: boolean, rowMap?: object|null }} opts
   */
  #publishGeneration({ generation, liveRows, replaceMemory, rowMap = null }) {
    const rows = liveRows.map((x) => (x && x.vec ? x.vec : x));
    const n = rows.length;
    const i8 = Buffer.alloc(n * this.dim);
    for (let r = 0; r < n; r += 1) {
      toInt8(rows[r]).copy(i8, r * this.dim);
    }
    let bin = null;
    if (n >= this.binaryThreshold) {
      bin = Buffer.alloc(n * this.binaryBytes);
      for (let r = 0; r < n; r += 1) {
        toBinary(rows[r]).copy(bin, r * this.binaryBytes);
      }
    }

    const stem = i8GenerationName(generation);
    const tmp = path.join(this.dir, `${stem}.new`);
    const finalPath = path.join(this.dir, stem);
    fs.writeFileSync(tmp, i8);
    fsyncFile(tmp);
    fs.renameSync(tmp, finalPath);

    let activeBin = null;
    if (bin) {
      activeBin = `vectors.bin.g${String(generation).padStart(4, "0")}`;
      const binTmp = path.join(this.dir, `${activeBin}.new`);
      const binFinal = path.join(this.dir, activeBin);
      fs.writeFileSync(binTmp, bin);
      fsyncFile(binTmp);
      fs.renameSync(binTmp, binFinal);
    }

    if (replaceMemory) {
      this._f32 = rows.map((v) => Float32Array.from(v));
      this.rows = n;
      this._tombstone = new Set();
    }
    this.generation = generation;
    this._i8 = i8;
    this._bin = bin;
    this._lastRowMap = rowMap;

    const meta = {
      dim: this.dim,
      rows: n,
      binary: !!bin,
      generation,
      active_i8: stem,
      active_bin: activeBin,
      tombstones: this._tombstone.size,
      row_map: rowMap,
      // DT-2: legacy flat name is not written — Windows cannot replace a mapped file in place
      cow: true,
    };
    const metaTmp = path.join(this.dir, "meta.json.new");
    fs.writeFileSync(metaTmp, JSON.stringify(meta) + "\n");
    fsyncFile(metaTmp);
    fs.renameSync(metaTmp, this.metaPath());
    return meta;
  }

  /**
   * Search — returns topK {rowid, score} sorted desc.
   * 500k path: binary → int8 → f32 rescore.
   */
  search(queryVec, { topK = 40, allowRowids = null } = {}) {
    const q = queryVec instanceof Float32Array ? queryVec : Float32Array.from(queryVec);
    l2normalize(q);
    const allow = allowRowids ? new Set(allowRowids) : null;
    const n = this.rows;

    if (this._bin && n >= this.binaryThreshold) {
      const qBin = toBinary(q);
      const coarse = [];
      for (let r = 0; r < n; r += 1) {
        if (this._tombstone.has(r)) continue;
        if (allow && !allow.has(r)) continue;
        const slice = this._bin.subarray(r * this.binaryBytes, (r + 1) * this.binaryBytes);
        coarse.push({ rowid: r, ham: hamming(qBin, slice) });
      }
      coarse.sort((a, b) => a.ham - b.ham);
      const cand = coarse.slice(0, Math.min(20_000, coarse.length));
      return this.#int8Rescore(q, cand.map((c) => c.rowid), topK);
    }

    // int8 main path
    if (this._i8) {
      const q8 = toInt8(q);
      const scored = [];
      for (let r = 0; r < n; r += 1) {
        if (this._tombstone.has(r)) continue;
        if (allow && !allow.has(r)) continue;
        const slice = this._i8.subarray(r * this.dim, (r + 1) * this.dim);
        scored.push({ rowid: r, score: int8Dot(q8, slice) });
      }
      scored.sort((a, b) => b.score - a.score);
      const top = scored.slice(0, Math.min(200, scored.length));
      return this.#f32Rescore(q, top.map((t) => t.rowid), topK);
    }

    // f32 fallback
    const scored = [];
    for (let r = 0; r < n; r += 1) {
      if (this._tombstone.has(r)) continue;
      if (allow && !allow.has(r)) continue;
      scored.push({ rowid: r, score: f32Dot(q, this._f32[r]) });
    }
    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, topK);
  }

  #int8Rescore(q, rowids, topK) {
    const q8 = toInt8(q);
    const scored = rowids.map((r) => ({
      rowid: r,
      score: int8Dot(q8, this._i8.subarray(r * this.dim, (r + 1) * this.dim)),
    }));
    scored.sort((a, b) => b.score - a.score);
    return this.#f32Rescore(
      q,
      scored.slice(0, Math.min(500, scored.length)).map((s) => s.rowid),
      topK
    );
  }

  #f32Rescore(q, rowids, topK) {
    const scored = rowids.map((r) => ({
      rowid: r,
      score: f32Dot(q, this._f32[r]),
    }));
    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, topK);
  }
}

/**
 * Synthetic 500k binary-tier latency probe (§8.3 / §29).
 * Uint32 SWAR Hamming — JS stand-in for native SIMD; dim=64 → 2×u32/row.
 */
export function benchBinaryScan500k({ dim = 64, rows = 500_000, topK = 40 } = {}) {
  const binaryBytes = Math.ceil(dim / 8);
  const words = binaryBytes >> 2; // expect 2 for dim=64
  if (binaryBytes % 4 !== 0) {
    throw new Error("benchBinaryScan500k requires dim multiple of 32");
  }
  const matrix = new Uint32Array(rows * words);
  for (let r = 0; r < rows; r += 1) {
    const base = r * words;
    for (let w = 0; w < words; w += 1) {
      matrix[base + w] = ((r * 2654435761) ^ (w * 40503) ^ 0x9e3779b9) >>> 0;
    }
  }
  const q = new Uint32Array(words);
  q[0] = 0x4211abcd;
  if (words > 1) q[1] = 0x11223344;

  const pop32 = (x0) => {
    let x = x0;
    x = x - ((x >>> 1) & 0x55555555);
    x = (x & 0x33333333) + ((x >>> 2) & 0x33333333);
    return (((x + (x >>> 4)) & 0x0f0f0f0f) * 0x01010101) >>> 24;
  };

  // Warmup
  let best = 1e9;
  let bestRow = 0;
  for (let r = 0; r < Math.min(rows, 2000); r += 1) {
    const base = r * words;
    let ham = 0;
    for (let w = 0; w < words; w += 1) ham += pop32(matrix[base + w] ^ q[w]);
    if (ham < best) {
      best = ham;
      bestRow = r;
    }
  }

  best = 1e9;
  bestRow = 0;
  const t0 = performance.now();
  for (let r = 0; r < rows; r += 1) {
    const base = r * words;
    let ham = 0;
    for (let w = 0; w < words; w += 1) ham += pop32(matrix[base + w] ^ q[w]);
    if (ham < best) {
      best = ham;
      bestRow = r;
    }
  }
  const ms = performance.now() - t0;
  return {
    ms,
    rows,
    dim,
    binary_bytes_per_row: binaryBytes,
    top: [{ rowid: bestRow, ham: best }],
    topK_requested: topK,
  };
}
