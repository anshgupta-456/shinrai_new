// Weak pages are read by the vision model and ADDED to the deterministic reading — never substituted for it.
//
// Measured 2026-10-12 on a handwritten 78-page deck: PaddleOCR read page 5 as "k.tempealure 9q'e IHEN Fever and Cough … snderstanel
// Dedt Hobems"; the box's vision model read the same page as "Rule 1: If temperature > 99°C THEN fever … Easy to understand" in 6 s.
// The existing PixelRAG lane could not be switched on for this: it reads only the first 20 pages and then REPLACES the whole
// document's index with that text, so pages 21+ would silently leave it, and the replacement carries no boxes. This lane reads only the
// pages the quality card calls weak (low-confidence OCR), adds page-numbered chunks, and leaves every deterministic chunk where it is.
//
// Run: node --experimental-strip-types --test tests/unit/weakPageVision.test.mts

import assert from "node:assert/strict";
import { createServer, type IncomingMessage, type Server } from "node:http";
import test from "node:test";

import {
    mergeVisionIntoQuality,
    readWeakPages,
    weakPagesOf,
    weakPageVisionBase,
} from "../../src/lib/weakPageVision.ts";
import { clearServedModelCache } from "../../src/lib/servedModel.ts";

const PNG = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64",
);

type Fakes = {
    sidecar: Server;
    vision: Server;
    sidecarUrl: string;
    visionBase: string;
    renders: number[];
    prompts: string[];
    images: number;
    close: () => Promise<void>;
};

async function body(req: IncomingMessage): Promise<Buffer> {
    const chunks: Buffer[] = [];
    for await (const c of req) chunks.push(c as Buffer);
    return Buffer.concat(chunks);
}

/** The vision model answers `read(page)`; a null reading is an HTTP 500, a thrown string an HTTP 400. */
async function fakes(read: (page: number) => string | null | Error, opts: { overlap?: boolean } = {}): Promise<Fakes> {
    clearServedModelCache();
    const state = { renders: [] as number[], prompts: [] as string[], images: 0 };
    const sidecar = createServer(async (req, res) => {
        const raw = await body(req);
        if (req.url === "/render") {
            const m = /name="page"\r\n\r\n(\d+)/.exec(raw.toString("latin1"));
            state.renders.push(m ? Number(m[1]) : -1);
            res.writeHead(200, { "content-type": "image/png", "x-page-count": "78" });
            res.end(PNG);
        } else if (req.url === "/chunk-markdown") {
            const md = String(JSON.parse(raw.toString()).markdown ?? "");
            const parts = md.split(/\n{2,}/).filter((p) => p.trim());
            let at = 0;
            const chunks = parts.map((primary, index) => {
                // The real chunker prefixes each chunk after the first with the tail of the previous one (`content`), and
                // reports the clean text on its own as `primary_content`; the char span is that of the primary text.
                const tail = opts.overlap && index > 0 ? `${parts[index - 1].slice(-12)}
` : "";
                const row = {
                    index,
                    content: tail + primary,
                    ...(opts.overlap ? { primary_content: primary } : {}),
                    char_start: at,
                    char_end: at + primary.length,
                    page_start: 1,
                    page_end: 1,
                };
                at += primary.length + 2;
                return row;
            });
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ chunks }));
        } else {
            res.writeHead(404).end();
        }
    });
    const vision = createServer(async (req, res) => {
        const raw = await body(req);
        if (req.url === "/v1/models") {
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ data: [{ id: "fake-vision" }] }));
            return;
        }
        const payload = JSON.parse(raw.toString()) as { messages: Array<{ content: unknown }> };
        const user = payload.messages.at(-1)?.content as Array<{ type: string; text?: string }>;
        const text = user.find((p) => p.type === "text")?.text ?? "";
        state.prompts.push(text);
        if (user.some((p) => p.type === "image_url")) state.images += 1;
        const page = Number(/page (\d+)/i.exec(text)?.[1]);
        const out = read(page);
        if (out === null) {
            res.writeHead(500).end("boom");
        } else if (out instanceof Error) {
            res.writeHead(400).end("bad");
        } else {
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ choices: [{ message: { content: out } }] }));
        }
    });
    await Promise.all([new Promise<void>((r) => sidecar.listen(0, "127.0.0.1", r)), new Promise<void>((r) => vision.listen(0, "127.0.0.1", r))]);
    const sp = (sidecar.address() as { port: number }).port;
    const vp = (vision.address() as { port: number }).port;
    return {
        sidecar,
        vision,
        sidecarUrl: `http://127.0.0.1:${sp}`,
        visionBase: `http://127.0.0.1:${vp}/v1`,
        get renders() {
            return state.renders;
        },
        get prompts() {
            return state.prompts;
        },
        get images() {
            return state.images;
        },
        close: () => Promise.all([new Promise((r) => sidecar.close(r)), new Promise((r) => vision.close(r))]).then(() => undefined),
    } as Fakes;
}

const pdf = Buffer.from("%PDF-1.4 fake");

test("each weak page is read and comes back as page-numbered chunks marked as a vision reading", async () => {
    const f = await fakes((p) => `# Page ${p} heading\n\nBody of page ${p}.`);
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "notes.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [5, 20], startOffset: 1000 });
        assert.deepEqual(out.readPages, [5, 20]);
        assert.deepEqual(f.renders, [5, 20], "one render per weak page, nothing else");
        assert.equal(f.images, 2, "the page IMAGE reaches the model");
        const byPage = (p: number) => out.chunks.filter((c) => c.page_start === p);
        assert.match(String(byPage(5)[0].content), /Page 5 heading/);
        assert.match(String(byPage(20).at(-1)!.content), /Body of page 20/);
        for (const c of out.chunks) {
            assert.equal(c.page_end, c.page_start);
            assert.equal((c.meta as Record<string, unknown>).source_lane, "qwen9b");
        }
        assert.equal(out.unreachable, false);
        assert.equal(out.truncated, false);
    } finally {
        await f.close();
    }
});

test("a page's chunks carry only their own text: the chunker's overlap tail is not repeated in the next chunk", async () => {
    // Measured live on tpc_brochure.pdf page 10: the Extracted view showed the end of one chunk twice, because the lane kept `content`
    // (previous chunk's tail + this chunk) and dropped `primary_content` (this chunk alone) — and the spans overshot by the tail.
    const reading = (p: number) => `Alpha paragraph of page ${p}.\n\nBravo paragraph of page ${p}.\n\nCharlie paragraph of page ${p}.`;
    const f = await fakes(reading, { overlap: true });
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [10], startOffset: 0 });
        assert.equal(out.chunks.length, 3);
        const text = out.chunks.map((c) => String(c.content)).join("\n\n");
        assert.equal(text, reading(10), "each paragraph exactly once");
        assert.equal(text.split("Alpha paragraph").length - 1, 1);
        // the span is the chunk's own text: it ends where the chunk's text ends, and the next one starts after it
        for (const c of out.chunks) assert.equal((c.char_end as number) - (c.char_start as number), String(c.content).length);
    } finally {
        await f.close();
    }
});

test("appended chunks never overlap the deterministic ones: their character spans start after startOffset and only grow", async () => {
    const f = await fakes((p) => `First paragraph of ${p}.\n\nSecond paragraph of ${p}.`);
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [3, 4], startOffset: 5000 });
        let last = 5000;
        for (const c of out.chunks) {
            assert.ok((c.char_start as number) >= last, `chunk starts at ${c.char_start}, previous ended ${last}`);
            assert.ok((c.char_end as number) > (c.char_start as number));
            last = c.char_end as number;
        }
        assert.ok(out.chunks.length >= 4);
    } finally {
        await f.close();
    }
});

test("a long reading is cut into index-sized chunks: nothing over the cap, nothing lost, spans still ordered", async () => {
    // A model can run on (a page of tabular handwriting, a repetition loop). One chunk of several thousand characters is more than the
    // embedder behind the Brain accepts in one input — it refused one such chunk and the whole 76-page document failed to index.
    const sentence = "The agent observes the state and chooses an action to maximise the reward. ";
    const long = Array.from({ length: 90 }, (_, i) => `${sentence}Step ${i}.`).join("");
    const f = await fakes(() => long);
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [4], startOffset: 100 });
        assert.deepEqual(out.readPages, [4]);
        assert.ok(out.chunks.length >= 5, `${out.chunks.length} chunks`);
        for (const c of out.chunks) assert.ok(String(c.content).length <= 1500, `a chunk of ${String(c.content).length} characters`);
        const joined = out.chunks.map((c) => String(c.content)).join("");
        assert.equal(joined.replace(/\s+/g, ""), long.replace(/\s+/g, ""), "every character is still there");
        let last = 100;
        for (const c of out.chunks) {
            assert.ok((c.char_start as number) >= last && (c.char_end as number) > (c.char_start as number));
            last = c.char_end as number;
        }
    } finally {
        await f.close();
    }
});

test("text with no break at all (a run of one script) is still cut at the cap", async () => {
    const f = await fakes(() => "議事録の決定事項です".repeat(400)); // 4000 characters, no spaces
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1], startOffset: 0 });
        assert.ok(out.chunks.length >= 3);
        for (const c of out.chunks) assert.ok(String(c.content).length <= 1500);
        assert.equal(out.chunks.map((c) => String(c.content)).join("").length, 4000);
    } finally {
        await f.close();
    }
});

test("the model is not shown the garbled OCR it is meant to replace", async () => {
    const f = await fakes((p) => `Page ${p} text`);
    try {
        await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [5], startOffset: 0 });
        assert.equal(f.prompts.length, 1);
        assert.doesNotMatch(f.prompts[0], /baseline|Heuard/i);
    } finally {
        await f.close();
    }
});

test("a page the model cannot read (empty, or only [illegible]) adds nothing and does not stop the pass", async () => {
    const f = await fakes((p) => (p === 2 ? "" : p === 3 ? "[illegible]" : `Page ${p} text`));
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1, 2, 3, 4], startOffset: 0 });
        assert.deepEqual(out.readPages, [1, 4]);
        assert.deepEqual([...new Set(out.chunks.map((c) => c.page_start))], [1, 4]);
    } finally {
        await f.close();
    }
});

test("a page the model refuses (4xx) is skipped; the rest are still read", async () => {
    const f = await fakes((p) => (p === 2 ? new Error("bad") : `Page ${p} text`));
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1, 2, 3], startOffset: 0 });
        assert.deepEqual(out.readPages, [1, 3]);
        assert.equal(out.unreachable, false);
    } finally {
        await f.close();
    }
});

test("a model that is down ends the pass at once: no page after the first is rendered, and it says so", async () => {
    const f = await fakes(() => null);
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1, 2, 3, 4, 5], startOffset: 0 });
        assert.deepEqual(out.readPages, []);
        assert.deepEqual(out.chunks, []);
        assert.equal(out.unreachable, true);
        assert.deepEqual(f.renders, [1], "it is not asked 76 times");
    } finally {
        await f.close();
    }
});

test("a model whose port is closed is unreachable too", async () => {
    const f = await fakes((p) => `Page ${p}`);
    const base = f.visionBase;
    await new Promise((r) => f.vision.close(r));
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: base, pages: [1, 2], startOffset: 0 });
        assert.equal(out.unreachable, true);
        assert.deepEqual(out.readPages, []);
    } finally {
        await new Promise((r) => f.sidecar.close(r));
    }
});

test("the page cap and the time budget stop the pass and say it was cut short, keeping what was read", async () => {
    const f = await fakes((p) => `Page ${p} text`);
    try {
        const capped = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1, 2, 3, 4], startOffset: 0, maxPages: 2 });
        assert.deepEqual(capped.readPages, [1, 2]);
        assert.equal(capped.truncated, true);

        let t = 0;
        const timed = await readWeakPages({
            bytes: pdf,
            filename: "n.pdf",
            sidecarUrl: f.sidecarUrl,
            visionBase: f.visionBase,
            pages: [1, 2, 3, 4],
            startOffset: 0,
            budgetMs: 1000,
            now: () => (t += 400),
        });
        assert.ok(timed.readPages.length >= 1 && timed.readPages.length < 4, `read ${timed.readPages.length}`);
        assert.equal(timed.truncated, true);
    } finally {
        await f.close();
    }
});

test("a picture file is sent to the model as it is, with no render", async () => {
    const f = await fakes((p) => `Page ${p} text`);
    try {
        const out = await readWeakPages({ bytes: PNG, filename: "page.png", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1], startOffset: 0 });
        assert.deepEqual(out.readPages, [1]);
        assert.deepEqual(f.renders, []);
        assert.equal(f.images, 1);
    } finally {
        await f.close();
    }
});

test("the weak pages come from the quality card: whole positive integers, once each, in order", () => {
    assert.deepEqual(weakPagesOf({ low_confidence_pages: [10, 3, 3, 0, -1, 2.5, "7", null, 5] }), [3, 5, 10]);
    assert.deepEqual(weakPagesOf({}), []);
    assert.deepEqual(weakPagesOf(undefined), []);
    assert.deepEqual(weakPagesOf("nope"), []);
});

test("the lane is off unless its own endpoint is set (not the replacing PixelRAG one), and takes the base with or without /v1", () => {
    const keep = { a: process.env.SHINRAI_WEAK_PAGE_VISION_URL, b: process.env.SHINRAI_QWEN9B_DOC_URL };
    try {
        delete process.env.SHINRAI_WEAK_PAGE_VISION_URL;
        process.env.SHINRAI_QWEN9B_DOC_URL = "http://127.0.0.1:8910/v1";
        assert.equal(weakPageVisionBase(), null, "setting the PixelRAG endpoint must not switch this on");
        process.env.SHINRAI_WEAK_PAGE_VISION_URL = " http://127.0.0.1:8910/ ";
        assert.equal(weakPageVisionBase(), "http://127.0.0.1:8910/v1");
        process.env.SHINRAI_WEAK_PAGE_VISION_URL = "http://127.0.0.1:8910/v1/";
        assert.equal(weakPageVisionBase(), "http://127.0.0.1:8910/v1");
        process.env.SHINRAI_WEAK_PAGE_VISION_URL = "";
        assert.equal(weakPageVisionBase(), null);
    } finally {
        for (const [k, v] of [["SHINRAI_WEAK_PAGE_VISION_URL", keep.a], ["SHINRAI_QWEN9B_DOC_URL", keep.b]] as const) {
            if (v === undefined) delete process.env[k];
            else process.env[k] = v;
        }
    }
});

test("the quality card records which pages were re-read, and leaves everything else alone", () => {
    const q = { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], low_confidence_pages: [1, 2, 3], mean_confidence: 0.79 };
    assert.deepEqual(mergeVisionIntoQuality(q, [1, 3]), { ...q, vision_read_pages: [1, 3] });
    assert.equal(mergeVisionIntoQuality(q, []), q, "nothing read, nothing recorded");
    assert.deepEqual(mergeVisionIntoQuality(undefined, [2]), { vision_read_pages: [2] });
});

// ── what the Files "Extracted" tab shows ─────────────────────────────────────────────────────────────────────────────
// The row stores the first 100,000 characters of the chunk text. With the vision chunks appended after a document's garbled OCR, the readable
// text was exactly what the cap cut off. For a page the vision model re-read, the extract shows the vision reading (in page order);
// the INDEX keeps both, so nothing is lost for retrieval.
import { chunksForExtract } from "../../src/lib/weakPageVision.ts";

const det = (page: number, content: string) => ({ content, page_start: page, page_end: page });
const vis = (page: number, content: string) => ({ content, page_start: page, page_end: page, meta: { source_lane: "qwen9b" } });

test("the extract shows the vision reading in place of the garbled OCR of the same page, in page order", () => {
    const out = chunksForExtract([det(1, "cover"), det(2, "k.tempealure 9q'e"), det(3, "Heulard policy"), vis(2, "If temperature > 99 THEN fever"), vis(3, "Rewards and policy")]);
    assert.deepEqual(out.map((c) => c.content), ["cover", "If temperature > 99 THEN fever", "Rewards and policy"]);
});

test("a document with no vision reading is returned exactly as it was", () => {
    const chunks = [det(2, "b"), det(1, "a"), det(3, "c")];
    assert.deepEqual(chunksForExtract(chunks), chunks);
});

test("pages the vision model did not read keep their OCR text; several chunks of one page stay in order", () => {
    const out = chunksForExtract([det(1, "p1 a"), det(1, "p1 b"), det(2, "garbled"), vis(2, "clean 1"), vis(2, "clean 2")]);
    assert.deepEqual(out.map((c) => c.content), ["p1 a", "p1 b", "clean 1", "clean 2"]);
});

test("a chunk with no page number is kept, and nothing else is dropped", () => {
    const out = chunksForExtract([{ content: "no page" }, det(2, "garbled"), vis(2, "clean")]);
    assert.deepEqual(out.map((c) => c.content), ["no page", "clean"]);
});

// ── the model's own wrapping is not part of the reading ──────────────────────────────────────────────────────────────
test("a markdown code fence and a 'Page N' title the model adds around its reading are removed", async () => {
    const f = await fakes((p) => "```markdown\n# Page " + p + "\n\nRule 1: if fever then rest.\n```");
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [5], startOffset: 0 });
        const text = out.chunks.map((c) => String(c.content)).join("\n");
        assert.match(text, /Rule 1: if fever then rest\./);
        assert.doesNotMatch(text, /```/);
        assert.doesNotMatch(text, /# Page 5/);
    } finally {
        await f.close();
    }
});

test("a heading the page really has is kept (only the model's own 'Page N' title goes)", async () => {
    const f = await fakes(() => "# Rule-Based Systems\n\nIf temperature then fever.");
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [5], startOffset: 0 });
        assert.match(out.chunks.map((c) => String(c.content)).join("\n"), /# Rule-Based Systems/);
    } finally {
        await f.close();
    }
});

import { weakPageVisionLimits } from "../../src/lib/weakPageVision.ts";

test("the per-page model timeout is 150 s by default and can be raised for a slower model (a CPU-served 26B takes ~170 s a page)", () => {
    const saved = process.env.SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S;
    try {
        delete process.env.SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S;
        assert.equal(weakPageVisionLimits().pageTimeoutMs, 150_000);
        process.env.SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S = "420";
        assert.equal(weakPageVisionLimits().pageTimeoutMs, 420_000);
        for (const junk of ["0", "-5", "abc", "1.5", ""]) {
            process.env.SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S = junk;
            assert.equal(weakPageVisionLimits().pageTimeoutMs, 150_000, `junk ${JSON.stringify(junk)} falls back to the default`);
        }
    } finally {
        if (saved === undefined) delete process.env.SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S;
        else process.env.SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S = saved;
    }
});

test("image links the model invents for photos are dropped; a URL printed on the page is kept", async () => {
    // Gemma 26B wraps a photo in ![caption](https://replicate.delivery/…/8e8e8e8e/image.png) — a URL it made up. A page reading
    // is words on the page: an image tag is never one of them, and the invented link must not reach the index.
    const reading = [
        "# Student Achievements",
        "![Cubesatellite made by Krishnendra Singh](https://replicate.delivery/xpbkg/f9f6f7e8-8e8e-4e8e-8e8e-8e8e8e8e8e8e/image.png)",
        "Cubesatellite made by Krishnendra Singh — Winner of Acceler8.",
        "Details at https://tnp.du.ac.in/placements and ![logo](data:image/png;base64,AAAA) end.",
    ].join("\n\n");
    const f = await fakes(() => reading);
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [15], startOffset: 0 });
        const text = out.chunks.map((c) => String(c.content)).join("\n");
        assert.ok(!text.includes("replicate.delivery"), "the invented URL is gone");
        assert.ok(!text.includes("!["), "no image tag survives");
        assert.ok(!text.includes("base64"), "nor an inline data image");
        assert.match(text, /Cubesatellite made by Krishnendra Singh — Winner of Acceler8\./, "the printed caption stays");
        assert.match(text, /https:\/\/tnp\.du\.ac\.in\/placements/, "a URL printed on the page stays");
    } finally {
        await f.close();
    }
});

test("LaTeX arrows the model writes for handwritten arrows become real arrows", async () => {
    const f = await fakes(() => String.raw`$\Rightarrow$ RL is a branch of ML` + "\n\n" + String.raw`$\rightarrow$ feedback in the form of rewards` + "\n\nCost is $5 and $10 today.");
    try {
        const out = await readWeakPages({ bytes: pdf, filename: "n.pdf", sidecarUrl: f.sidecarUrl, visionBase: f.visionBase, pages: [1], startOffset: 0 });
        const text = out.chunks.map((c) => String(c.content)).join("\n");
        assert.match(text, /⇒ RL is a branch of ML/);
        assert.match(text, /→ feedback in the form of rewards/);
        assert.ok(!text.includes(String.raw`\Rightarrow`) && !text.includes(String.raw`\rightarrow`));
        assert.match(text, /Cost is \$5 and \$10 today\./, "ordinary dollar signs are untouched");
    } finally {
        await f.close();
    }
});
