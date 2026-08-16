/**
 * Server extract client — product Unlimited-OCR (NOT Spark /v1/ocr).
 * Desktop owns returned markdown + bboxes after the round-trip.
 */
import crypto from "node:crypto";

const PRODUCT_OCR_ENV = "SIL_PRODUCT_OCR_URL";

/**
 * Split markdown/text into chunk pages for local index.
 */
export function chunkMarkdown(markdown, { maxChars = 800 } = {}) {
  const text = String(markdown || "").trim();
  if (!text) return [];
  const pages = text.split(/\n(?=#{1,3}\s)/).filter(Boolean);
  const source = pages.length > 1 ? pages : [text];
  const out = [];
  let offset = 0;
  let idx = 0;
  for (const block of source) {
    let rest = block.trim();
    while (rest.length) {
      const slice = rest.slice(0, maxChars);
      rest = rest.slice(maxChars);
      out.push({
        page: idx,
        text: slice,
        char_start: offset,
        char_end: offset + slice.length,
        bbox: null,
      });
      offset += slice.length;
      idx += 1;
    }
  }
  return out;
}

function regionsFromMeta(meta, chunks) {
  const regions = Array.isArray(meta?.regions) ? meta.regions : [];
  if (regions.length) {
    return regions.map((r, i) => ({
      page: r.page ?? i,
      bbox: r.bbox || r.box || null,
      text: r.text || chunks[i]?.text || "",
    }));
  }
  return chunks.map((c) => ({
    page: c.page,
    bbox: c.bbox,
    text: c.text,
  }));
}

/**
 * Hermetic stub: decode bytes as UTF-8 and chunk locally (honest product_ocr_stub).
 */
export function extractStub(bytes, { filename = "doc.bin" } = {}) {
  const markdown = Buffer.from(bytes).toString("utf8");
  const chunks = chunkMarkdown(markdown);
  return {
    markdown,
    chunks,
    regions: regionsFromMeta({}, chunks),
    not_spark_ocr: true,
    backend: "product_ocr_stub",
    stub: true,
    filename,
  };
}

/**
 * Live Unlimited-OCR multipart POST — same contract as SIL product_ocr.
 * @param {Buffer|Uint8Array} bytes
 * @param {{ filename?: string, endpoint?: string, fetchImpl?: typeof fetch }} [opts]
 */
export async function extractViaProductOcr(bytes, opts = {}) {
  const endpoint = (opts.endpoint || process.env[PRODUCT_OCR_ENV] || "").replace(/\/$/, "");
  if (!endpoint) {
    return extractStub(bytes, { filename: opts.filename });
  }
  if (endpoint.includes("/v1/ocr") && !endpoint.includes("parse")) {
    throw new Error("SIL_PRODUCT_OCR_URL must not be Spark /v1/ocr");
  }
  const fetchImpl = opts.fetchImpl || globalThis.fetch;
  if (!fetchImpl) throw new Error("fetch unavailable for product OCR");

  const filename = String(opts.filename || "upload.bin").replace(/[/\\]/g, "_");
  const raw = Buffer.from(bytes);
  const boundary = `----shinraiextract${crypto.randomBytes(8).toString("hex")}`;
  const header =
    `--${boundary}\r\n` +
    `Content-Disposition: form-data; name="file"; filename="${filename}"\r\n` +
    `Content-Type: application/octet-stream\r\n\r\n`;
  const footer = `\r\n--${boundary}--\r\n`;
  const body = Buffer.concat([Buffer.from(header, "utf8"), raw, Buffer.from(footer, "utf8")]);

  const res = await fetchImpl(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": `multipart/form-data; boundary=${boundary}`,
      Accept: "application/json",
    },
    body,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`product_ocr_http_${res.status}:${text.slice(0, 200)}`);
  }
  const json = await res.json();
  const markdown = String(json.markdown || json.text || "");
  const chunks = chunkMarkdown(markdown);
  return {
    markdown,
    chunks,
    regions: regionsFromMeta(json, chunks),
    not_spark_ocr: true,
    backend: "unlimited-ocr",
    stub: false,
    filename,
  };
}

/**
 * Resolve extract path: live URL → Unlimited-OCR; else hermetic stub.
 */
export async function sparkExtract(bytes, opts = {}) {
  const endpoint = (opts.endpoint || process.env[PRODUCT_OCR_ENV] || "").trim();
  if (!endpoint || opts.forceStub) {
    return extractStub(bytes, { filename: opts.filename });
  }
  return extractViaProductOcr(bytes, opts);
}

export { PRODUCT_OCR_ENV };
