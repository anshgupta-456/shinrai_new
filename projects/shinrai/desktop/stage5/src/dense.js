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

/** Deterministic lexical pseudo-embedding (stand-in for Spark embed). */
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

export class DenseIndex {
  /**
   * @param {object} opts
   * @param {string} opts.dir vectors directory
   * @param {number} [opts.dim]
   * @param {number} [opts.binaryThreshold] build binary tier above this row count
   */
  constructor({ dir, dim = 64, binaryThreshold = 200_000 }) {
    this.dir = dir;
    this.dim = dim;
    this.binaryThreshold = binaryThreshold;
    this.binaryBytes = Math.ceil(dim / 8);
    this.rows = 0;
    this._f32 = []; // Float32Array[] — for small corpora / rescore
    this._i8 = null; // Buffer contiguous
    this._bin = null;
    this._tombstone = new Set();
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  }

  /** Append vector; returns rowid (1-based to match SQLite rowid style, or 0-based — use index). */
  append(vec) {
    const v = vec instanceof Float32Array ? Float32Array.from(vec) : Float32Array.from(vec);
    l2normalize(v);
    const rowid = this.rows;
    this._f32.push(v);
    this.rows += 1;
    return rowid;
  }

  buildTiers() {
    const n = this.rows;
    const i8 = Buffer.alloc(n * this.dim);
    for (let r = 0; r < n; r += 1) {
      toInt8(this._f32[r]).copy(i8, r * this.dim);
    }
    this._i8 = i8;
    if (n >= this.binaryThreshold) {
      const bin = Buffer.alloc(n * this.binaryBytes);
      for (let r = 0; r < n; r += 1) {
        toBinary(this._f32[r]).copy(bin, r * this.binaryBytes);
      }
      this._bin = bin;
    } else {
      this._bin = null;
    }
    // Persist int8 for mmap-style reload
    fs.writeFileSync(path.join(this.dir, "vectors.i8"), i8);
    if (this._bin) fs.writeFileSync(path.join(this.dir, "vectors.bin"), this._bin);
    const meta = { dim: this.dim, rows: n, binary: !!this._bin };
    fs.writeFileSync(path.join(this.dir, "meta.json"), JSON.stringify(meta) + "\n");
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
