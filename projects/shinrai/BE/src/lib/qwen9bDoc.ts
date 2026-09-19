/** Qwen3.5-9B vision doc lane — PDF/image → structured markdown (fast tier).
 *  Fail-soft: any error → null (caller falls back to Unlimited-OCR or deterministic).
 *  Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 */

const DOC_SYSTEM = `You extract ALL readable content from document page image(s) as clean Markdown.
Preserve handwriting, printed text, tables, charts (numbers and axis labels), notes, and manufacturing callouts (φ, R, t=, hole patterns, part numbers).
Copy visible numbers verbatim. If a region is illegible, write [illegible] — never invent a rate or figure.
Do NOT invent text not visible.
Separate pages with a line containing only <PAGE> (one marker between each page).`;

const DOC_USER =
    "Convert this document page to structured Markdown for a CAD/RFQ pipeline.";

import { servedModel } from "./servedModel.ts";
import {
    ensureFactoryVlmReady,
    sparkManagedOpenAiUrl,
    sparkOpenAiAuthHeaders,
} from "./sparkAliasEnsure.ts";

function qwen9bDocBase(): string | null {
    const u = (process.env.SHINRAI_QWEN9B_DOC_URL || "").trim().replace(/\/+$/, "");
    return u || null;
}

/** What the vision endpoint serves. Resolved from the endpoint, never assumed:
 *  a literal default here is a guess that survives a model swap and 404s at request
 *  time inside a fail-soft path, which is how the original wiring bug hid. */
async function visionDocModel(base: string, signal?: AbortSignal): Promise<string> {
    return servedModel(base, process.env.SHINRAI_QWEN9B_DOC_MODEL, signal);
}

function mimeForFilename(filename: string): string {
    const ext = filename.toLowerCase().split(".").pop() || "";
    if (ext === "jpg" || ext === "jpeg") return "image/jpeg";
    if (ext === "webp") return "image/webp";
    if (ext === "png") return "image/png";
    if (ext === "pdf") return "application/pdf";
    return "application/octet-stream";
}

async function chunkMarkdown(sidecarUrl: string, md: string): Promise<unknown[] | null> {
    const cr = await fetch(`${sidecarUrl}/chunk-markdown`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ markdown: md }),
        signal: AbortSignal.timeout(60_000),
    });
    if (!cr.ok) return null;
    const cbody = (await cr.json()) as { chunks?: unknown[] };
    const chunks = Array.isArray(cbody?.chunks) ? cbody.chunks : [];
    return chunks.length ? chunks : null;
}

async function renderPdfPage(
    sidecarUrl: string,
    bytes: Buffer,
    filename: string,
    page: number,
): Promise<{ png: Buffer; pageCount: number }> {
    const form = new FormData();
    form.set("page", String(page));
    form.set("dpi", "150");
    form.set("file", new Blob([new Uint8Array(bytes)]), filename);
    const r = await fetch(`${sidecarUrl}/render`, {
        method: "POST",
        body: form,
        signal: AbortSignal.timeout(120_000),
    });
    if (!r.ok) throw new Error(`render ${r.status}`);
    const pageCount = Number.parseInt(r.headers.get("x-page-count") || "1", 10);
    return { png: Buffer.from(await r.arrayBuffer()), pageCount: Math.max(1, pageCount) };
}

async function visionImagesForFile(
    sidecarUrl: string,
    bytes: Buffer,
    filename: string,
): Promise<Array<{ mime: string; b64: string }>> {
    const ext = filename.toLowerCase().split(".").pop() || "";
    const maxPages = Number.parseInt(process.env.SHINRAI_QWEN9B_DOC_MAX_PAGES || "4", 10);
    if (ext === "pdf") {
        const first = await renderPdfPage(sidecarUrl, bytes, filename, 1);
        const total = Math.min(first.pageCount, Math.max(1, maxPages));
        const out: Array<{ mime: string; b64: string }> = [
            { mime: "image/png", b64: first.png.toString("base64") },
        ];
        for (let p = 2; p <= total; p += 1) {
            const rendered = await renderPdfPage(sidecarUrl, bytes, filename, p);
            out.push({ mime: "image/png", b64: rendered.png.toString("base64") });
        }
        return out;
    }
    return [{ mime: mimeForFilename(filename), b64: bytes.toString("base64") }];
}

/** Fetch structured markdown via Qwen3.5-9B vision; re-chunk via ingest sidecar. */
export async function qwen9bDocChunks(
    bytes: Buffer,
    filename: string,
    sidecarUrl: string,
): Promise<unknown[] | null> {
    const base = qwen9bDocBase();
    if (!base) return null;
    const apiBase = base.endsWith("/v1") ? base : `${base}/v1`;
    try {
        if (sparkManagedOpenAiUrl(apiBase)) {
            const { ok, detail } = await ensureFactoryVlmReady({ openaiUrl: apiBase });
            if (!ok) {
                // eslint-disable-next-line no-console
                console.warn(`[ingest] qwen9b-doc spark factory-vlm not ready (${detail})`);
                return null;
            }
        }
        const images = await visionImagesForFile(sidecarUrl.replace(/\/+$/, ""), bytes, filename);
        const content: Array<{ type: string; text?: string; image_url?: { url: string } }> = [
            { type: "text", text: DOC_USER },
        ];
        for (const img of images) {
            content.push({
                type: "image_url",
                image_url: { url: `data:${img.mime};base64,${img.b64}` },
            });
        }
        const timeoutMs = Number.parseInt(process.env.SHINRAI_QWEN9B_DOC_TIMEOUT_MS || "300000", 10);
        const pr = await fetch(`${apiBase}/chat/completions`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(sparkManagedOpenAiUrl(apiBase) ? sparkOpenAiAuthHeaders() : {}),
            },
            body: JSON.stringify({
                model: await visionDocModel(apiBase),
                messages: [
                    { role: "system", content: DOC_SYSTEM },
                    { role: "user", content },
                ],
                temperature: 0.1,
                max_tokens: Number.parseInt(process.env.SHINRAI_QWEN9B_DOC_MAX_TOKENS || "8192", 10),
                chat_template_kwargs: { enable_thinking: false },
            }),
            signal: AbortSignal.timeout(timeoutMs),
        });
        if (!pr.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[ingest] qwen9b-doc non-200 ${pr.status} (fallback)`);
            return null;
        }
        const body = (await pr.json()) as {
            choices?: Array<{ message?: { content?: string; reasoning_content?: string } }>;
        };
        const msg = body?.choices?.[0]?.message;
        let md = (msg?.content || "").trim();
        if (!md && msg?.reasoning_content) md = String(msg.reasoning_content).trim();
        if (!md) return null;
        const chunks = await chunkMarkdown(sidecarUrl.replace(/\/+$/, ""), md);
        if (chunks) {
            // eslint-disable-next-line no-console
            console.log(`[ingest] qwen9b-doc lane: ${chunks.length} chunks from ${md.length} chars`);
        }
        return chunks;
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[ingest] qwen9b-doc lane failed (fallback):", err);
        return null;
    }
}
