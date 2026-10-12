/** PixelRAG doc lane — Unlimited-OCR baseline + per-page Qwen3.5-9B pixel fusion.
 *  Adapted from StarTrail-org/PixelRAG + baidu/Unlimited-OCR. On-prem only.
 *  Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 */

import { productOcrBaseUrl } from "./localFirst/extract.ts";
import { htmlTablesToMarkdown } from "./htmlTableToMarkdown.ts";

const SKILL = `You read ONE page image plus a verbatim OCR baseline and produce structured Markdown.
Reproduce the page faithfully: handwriting, printed text, charts, tables, title blocks, and manufacturing callouts (φ, ø, R, t=).
Copy visible numbers, axis labels, and table cells verbatim. Image wins over OCR on conflicts.
If a figure or rate is unreadable, write [illegible] — never invent a number.
Preserve crossed-out corrections and margin notes. Use markdown tables for tabular layout.
Do NOT invent text. Do NOT emit <PAGE> markers — one page only.`;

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

function unlimitedOcrBase(): string | null {
    return productOcrBaseUrl();
}

function mimeForFilename(filename: string): string {
    const ext = filename.toLowerCase().split(".").pop() || "";
    if (ext === "jpg" || ext === "jpeg") return "image/jpeg";
    if (ext === "webp") return "image/webp";
    if (ext === "png") return "image/png";
    return "application/octet-stream";
}

function stripVisionPlaceholders(md: string): string {
    // The vision lane returns tabular layout as real HTML. Keep the structure,
    // drop the markup: raw <td> reaches Files as tag soup and pollutes the
    // embedding with meaningless tokens (see htmlTableToMarkdown.ts).
    return htmlTablesToMarkdown(md)
        .replace(/\[Non-Text\]/gi, "")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}

async function chunkMarkdown(sidecarUrl: string, md: string): Promise<unknown[] | null> {
    const cleaned = stripVisionPlaceholders(md);
    if (!cleaned) return null;
    const cr = await fetch(`${sidecarUrl}/chunk-markdown`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ markdown: cleaned }),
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
    dpi: number,
): Promise<{ png: Buffer; pageCount: number }> {
    const form = new FormData();
    form.set("page", String(page));
    form.set("dpi", String(dpi));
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

async function pageImagesForFile(
    sidecarUrl: string,
    bytes: Buffer,
    filename: string,
): Promise<Array<{ mime: string; b64: string }>> {
    const ext = filename.toLowerCase().split(".").pop() || "";
    const maxPages = Number.parseInt(process.env.SHINRAI_PIXELRAG_MAX_PAGES || "20", 10);
    const dpi = Number.parseInt(process.env.SHINRAI_PIXELRAG_DPI || "200", 10);
    if (ext === "pdf") {
        const first = await renderPdfPage(sidecarUrl, bytes, filename, 1, dpi);
        // The caller REPLACES the document's index with what this lane reads. A reading of the first 20 pages of a 25-page document
        // is not the document: pages 21+ would silently leave the index. Refuse it (raise SHINRAI_PIXELRAG_MAX_PAGES to read more).
        if (first.pageCount > Math.max(1, maxPages)) {
            // eslint-disable-next-line no-console
            console.warn(
                `[ingest] pixelrag-doc lane skipped for ${filename}: ${first.pageCount} pages exceed SHINRAI_PIXELRAG_MAX_PAGES=${maxPages}, ` +
                    "and a partial reading must not replace the index",
            );
            return [];
        }
        const total = first.pageCount;
        const out: Array<{ mime: string; b64: string }> = [
            { mime: "image/png", b64: first.png.toString("base64") },
        ];
        for (let p = 2; p <= total; p += 1) {
            const rendered = await renderPdfPage(sidecarUrl, bytes, filename, p, dpi);
            out.push({ mime: "image/png", b64: rendered.png.toString("base64") });
        }
        return out;
    }
    if (["png", "jpg", "jpeg", "webp", "tif", "tiff", "gif", "bmp"].includes(ext)) {
        return [{ mime: mimeForFilename(filename), b64: bytes.toString("base64") }];
    }
    return [];
}

function splitBaselinePages(md: string, pageCount: number): string[] {
    const parts = md.split(/<PAGE>\s*/i).map((p) => p.trim()).filter(Boolean);
    if (!parts.length) return Array.from({ length: pageCount }, () => md.trim());
    while (parts.length < pageCount) parts.push("");
    return parts.slice(0, pageCount);
}

async function unlimitedOcrBaseline(bytes: Buffer, filename: string): Promise<string | null> {
    const base = unlimitedOcrBase();
    if (!base) return null;
    try {
        const form = new FormData();
        form.set("file", new Blob([new Uint8Array(bytes)]), filename);
        const pr = await fetch(`${base}/v1/parse?filename=${encodeURIComponent(filename)}`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(300_000),
        });
        if (!pr.ok) return null;
        const body = (await pr.json()) as { markdown?: string };
        const md = (body.markdown || "").trim();
        return md || null;
    } catch {
        return null;
    }
}

/** OCR ONE page image through Unlimited-OCR.
 *
 *  The whole-document baseline is not always per-page: a 2-page PDF came back
 *  with a single <PAGE> marker, so page 2's slice was empty and its text never
 *  reached the index — the deterministic lane had only 620 chars of it, and the
 *  VLM fuser is cold. Handed that page as an image, the SAME OCR service
 *  returns 2059 chars. So a page the baseline missed is read on its own rather
 *  than written off.
 */
async function unlimitedOcrPage(b64: string, mime: string): Promise<string | null> {
    const base = unlimitedOcrBase();
    if (!base) return null;
    try {
        const bytes = Buffer.from(b64, "base64");
        const form = new FormData();
        form.set("file", new Blob([new Uint8Array(bytes)], { type: mime }), "page.png");
        const r = await fetch(`${base}/v1/parse?filename=page.png`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(300_000),
        });
        if (!r.ok) return null;
        const body = (await r.json()) as { markdown?: string };
        // strip the service's own page marker: this lane stitches its own
        const md = (body.markdown || "").replace(/<PAGE>\s*/gi, "").trim();
        return md || null;
    } catch {
        return null;
    }
}

async function fusePageMarkdown(
    pageB64: string,
    mime: string,
    ocrSlice: string,
    pageNum: number,
    total: number,
): Promise<string | null> {
    const base = qwen9bDocBase();
    if (!base) return null;
    const apiBase = base.endsWith("/v1") ? base : `${base}/v1`;
    const prompt =
        `Synthesize page ${pageNum} of ${total}.\n\n` +
        `## OCR baseline (image wins on conflict)\n\n${ocrSlice || "[no OCR text]"}\n\n` +
        "## Task\nOutput Markdown for this page only. Copy visible numbers verbatim; write [illegible] when a figure is unreadable.";
    const timeoutMs = Number.parseInt(process.env.SHINRAI_PIXELRAG_TIMEOUT_MS || "300000", 10);
    const maxTokens = Number.parseInt(process.env.SHINRAI_PIXELRAG_MAX_TOKENS || "8192", 10);
    try {
        const pr = await fetch(`${apiBase}/chat/completions`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...(sparkManagedOpenAiUrl(apiBase) ? sparkOpenAiAuthHeaders() : {}),
            },
            body: JSON.stringify({
                model: await visionDocModel(apiBase),
                messages: [
                    { role: "system", content: SKILL },
                    {
                        role: "user",
                        content: [
                            { type: "text", text: prompt },
                            {
                                type: "image_url",
                                image_url: { url: `data:${mime};base64,${pageB64}` },
                            },
                        ],
                    },
                ],
                temperature: 0.05,
                max_tokens: maxTokens,
                chat_template_kwargs: { enable_thinking: false },
            }),
            signal: AbortSignal.timeout(timeoutMs),
        });
        if (!pr.ok) return null;
        const body = (await pr.json()) as {
            choices?: Array<{ message?: { content?: string; reasoning_content?: string } }>;
        };
        const msg = body?.choices?.[0]?.message;
        let text = (msg?.content || "").trim();
        if (!text && msg?.reasoning_content) text = String(msg.reasoning_content).trim();
        return text || null;
    } catch {
        return null;
    }
}

/** True when an OCR service is configured AND something answers at its address (any HTTP response counts). */
async function ocrServiceAnswers(): Promise<boolean> {
    const base = unlimitedOcrBase();
    if (!base) return false;
    try {
        await fetch(base, { signal: AbortSignal.timeout(3000) });
        return true;
    } catch {
        return false;
    }
}

/** PixelRAG lane: UOCR baseline + per-page Qwen fusion → chunked markdown. */
export async function pixelragDocChunks(
    bytes: Buffer,
    filename: string,
    sidecarUrl: string,
): Promise<unknown[] | null> {
    const side = sidecarUrl.replace(/\/+$/, "");
    try {
        const visionBase = qwen9bDocBase();
        if (visionBase && sparkManagedOpenAiUrl(visionBase)) {
            const { ok, detail } = await ensureFactoryVlmReady({ openaiUrl: visionBase });
            if (!ok) {
                // eslint-disable-next-line no-console
                console.warn(`[ingest] pixelrag-doc spark factory-vlm not ready (${detail})`);
                return null;
            }
        }
        // Without a vision model or an OCR service that answers, nothing can read a page: do not render up to 20 of them to find out
        // (a finished PDF used to sit on "Embedding" for a minute or more while this happened).
        if (!visionBase && !(await ocrServiceAnswers())) return null;
        const pages = await pageImagesForFile(side, bytes, filename);
        if (!pages.length) return null;
        const baseline = await unlimitedOcrBaseline(bytes, filename);
        const slices = splitBaselinePages(baseline || "", pages.length);
        const fused: string[] = [];
        for (let i = 0; i < pages.length; i += 1) {
            const page = pages[i];
            const md =
                (await fusePageMarkdown(page.b64, page.mime, slices[i] || "", i + 1, pages.length)) ||
                slices[i] ||
                // the baseline skipped this page — read it on its own
                (await unlimitedOcrPage(page.b64, page.mime)) ||
                `[page ${i + 1}: unreadable]`;
            fused.push(md);
        }
        // A placeholder is not text — never index one. It used to bail only when
        // EVERY page was a placeholder, so a document whose page 1 fused and
        // page 2 did not was indexed as "…page 1 text… [page 2: fusion
        // unavailable]", putting an apology in the user's extract.
        //
        // Dropping the whole enrichment is not the answer either: measured on a
        // scanned job description, the readable page carried 3055 chars against
        // 620 from the deterministic parse, so discarding it lost far more than
        // the placeholder did. So: keep the pages that ARE readable, omit the
        // ones that are not, and let the caller's volume guard decide whether
        // the result beats what is already indexed.
        const readable = fused.filter((t) => t.trim() && !t.startsWith("[page "));
        if (!readable.length) {
            return baseline?.trim() ? chunkMarkdown(side, baseline) : null;
        }
        if (readable.length < fused.length) {
            // eslint-disable-next-line no-console
            console.warn(
                `[ingest] pixelrag-doc lane: ${filename} — ${fused.length - readable.length}/` +
                    `${fused.length} page(s) unreadable, indexing the rest`,
            );
        }
        const stitched = readable.join("\n<PAGE>\n");
        const chunks = await chunkMarkdown(side, stitched);
        if (chunks) {
            // eslint-disable-next-line no-console
            console.log(
                `[ingest] pixelrag-doc lane: ${chunks.length} chunks, ${pages.length} pages, baseline=${baseline?.length ?? 0}c`,
            );
        }
        return chunks;
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[ingest] pixelrag-doc lane failed (fallback):", err);
        return null;
    }
}