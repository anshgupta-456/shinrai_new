/**
 * localFirst/extract.ts — product Unlimited-OCR (NOT Spark /v1/ocr). P5-C4.
 */
import crypto from "node:crypto";

export const PRODUCT_OCR_ENV = "SIL_PRODUCT_OCR_URL";
export const UNLIMITED_OCR_ENV = "SHINRAI_UNLIMITED_OCR_URL";

export type ExtractChunk = {
    page: number;
    text: string;
    char_start: number;
    char_end: number;
    bbox: number[] | null;
};

export type ExtractResult = {
    markdown: string;
    chunks: ExtractChunk[];
    regions: { page: number; bbox: number[] | null; text: string }[];
    not_spark_ocr: true;
    backend: string;
    stub: boolean;
};

export function resolveProductOcrEndpoint(env: NodeJS.ProcessEnv = process.env): string {
    return (
        (env[PRODUCT_OCR_ENV] || "").trim() ||
        (env[UNLIMITED_OCR_ENV] || "").trim()
    ).replace(/\/$/, "");
}

/** Origin for ingest/PixelRAG (`${base}/v1/parse`). Compose name wins; plugin SIL is fallback. */
export function productOcrBaseUrl(env: NodeJS.ProcessEnv = process.env): string | null {
    const raw = ((env[UNLIMITED_OCR_ENV] || "").trim() || (env[PRODUCT_OCR_ENV] || "").trim())
        .replace(/\/+$/, "")
        .replace(/\/v1\/parse$/i, "");
    return raw || null;
}

/** Refuse Spark /v1/ocr as product parse endpoint (P5-C4). */
export function assertNotSparkOcr(endpoint: string): void {
    const u = String(endpoint || "").trim().toLowerCase();
    if (!u) return;
    // Allow …/v1/parse; reject bare Spark OCR plugin path.
    if (/\/v1\/ocr(\b|$|\?)/.test(u) && !u.includes("parse")) {
        throw new Error("product OCR URL must not be Spark /v1/ocr (P5-C4)");
    }
}

export function chunkMarkdown(markdown: string, maxChars = 800): ExtractChunk[] {
    const text = String(markdown || "").trim();
    if (!text) return [];
    const pages = text.split(/\n(?=#{1,3}\s)/).filter(Boolean);
    const source = pages.length > 1 ? pages : [text];
    const out: ExtractChunk[] = [];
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

export function extractStub(bytes: Buffer, _filename = "doc.bin"): ExtractResult {
    const markdown = bytes.toString("utf8");
    const chunks = chunkMarkdown(markdown);
    return {
        markdown,
        chunks,
        regions: chunks.map((c) => ({ page: c.page, bbox: c.bbox, text: c.text })),
        not_spark_ocr: true,
        backend: "product_ocr_stub",
        stub: true,
    };
}

export async function extractViaProductOcr(
    bytes: Buffer,
    opts: {
        filename?: string;
        env?: NodeJS.ProcessEnv;
        fetchImpl?: typeof fetch;
    } = {},
): Promise<ExtractResult> {
    const env = opts.env || process.env;
    const endpoint = resolveProductOcrEndpoint(env);
    if (!endpoint) {
        return extractStub(bytes, opts.filename);
    }
    assertNotSparkOcr(endpoint);
    const fetchImpl = opts.fetchImpl || globalThis.fetch;
    if (!fetchImpl) throw new Error("fetch unavailable for product OCR");

    const filename = String(opts.filename || "upload.bin").replace(/[/\\]/g, "_");
    const boundary = `----shinraibelf${crypto.randomBytes(8).toString("hex")}`;
    const header =
        `--${boundary}\r\n` +
        `Content-Disposition: form-data; name="file"; filename="${filename}"\r\n` +
        `Content-Type: application/octet-stream\r\n\r\n`;
    const footer = `\r\n--${boundary}--\r\n`;
    const body = Buffer.concat([Buffer.from(header, "utf8"), bytes, Buffer.from(footer, "utf8")]);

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
    const json = (await res.json()) as Record<string, unknown>;
    const markdown = String(json.markdown || json.text || "");
    const chunks = chunkMarkdown(markdown);
    return {
        markdown,
        chunks,
        regions: chunks.map((c) => ({ page: c.page, bbox: c.bbox, text: c.text })),
        not_spark_ocr: true,
        backend: "unlimited-ocr",
        stub: false,
    };
}

export async function localExtract(
    bytes: Buffer,
    opts: {
        filename?: string;
        forceStub?: boolean;
        env?: NodeJS.ProcessEnv;
        fetchImpl?: typeof fetch;
    } = {},
): Promise<ExtractResult> {
    const env = opts.env || process.env;
    if (opts.forceStub || !resolveProductOcrEndpoint(env)) {
        return extractStub(bytes, opts.filename);
    }
    return extractViaProductOcr(bytes, opts);
}
