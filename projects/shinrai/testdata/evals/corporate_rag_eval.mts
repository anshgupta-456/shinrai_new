/**
 * corporate_rag_eval.mts — Corporate RAG, measured end to end on a public corpus (EnronQA).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Drives the PRODUCT's own code, not a re-implementation:
 *   ingest   → routes/ingest.ts ingestDocumentBytes()  (the Files-upload pipeline: sidecar parse →
 *              identity/context enrichment as configured → GBrain /index with the box embedder)
 *   retrieve → lib/brainClient.ts groundInBrainDetailed() (what every Assistant turn calls)
 *   answer   → the Assistant persona + the grounding context block + the grounded task directive,
 *              sent to the genius the BE is configured for (streamed, so TTFT is measured)
 *   trust    → lib/citationLadder.ts verifyCitations()
 *
 * Isolation: a scratch DB/blob root (SHINRAI_DB_PATH) and its own tenant, so the operator's
 * Corporate files and Brain are never touched. GBrain keeps the eval namespace until --cleanup.
 *
 * Run from projects/shinrai/BE (so BE/.env loads):
 *   npx tsx ../testdata/evals/corporate_rag_eval.mts --data <corpus dir> --phase all
 * Phases: ingest | retrieve | answer | context | load | dump | absent | assistant | cleanup | all (= ingest, retrieve, answer, load)
 *   --results <dir> writes beside the other runs; --qids a,b only those questions; --tenant another namespace.
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { performance } from "node:perf_hooks";

const args = process.argv.slice(2);
const arg = (name: string, dflt?: string): string | undefined => {
    const i = args.indexOf(`--${name}`);
    return i >= 0 ? args[i + 1] : dflt;
};
const DATA = resolve(arg("data") ?? "../../../.dev-data/evals/corporate-rag");
const PHASE = arg("phase", "all")!;
const LIMIT_Q = Number(arg("questions", "0")) || 0; // 0 = all
// --results <dir name>: write this run's results beside the others (an A/B run must not overwrite the baseline).
const OUT = join(DATA, arg("results", "results")!);
// --qids a,b,…: only these questions (re-checking a failure set).
const ONLY_QIDS = new Set((arg("qids") ?? "").split(",").map((s) => s.trim()).filter(Boolean));
mkdirSync(OUT, { recursive: true });

// Isolation BEFORE any BE module loads (they read settings when used, the DB path when opened).
process.env.SHINRAI_DB_PATH = join(DATA, "scratch", "eval.db");
mkdirSync(join(DATA, "scratch"), { recursive: true });
process.env.SHINRAI_EMAIL_INGEST = "0";

const TENANT = arg("tenant", "eval-corporate-rag")!;
const PRODUCT = "corporate" as const;

await import("../../BE/src/loadLocalEnv.ts");
const { ingestDocumentBytes } = await import("../../BE/src/routes/ingest.ts");
const { openMirrorStore } = await import("../../BE/src/lib/localFirst/mirrors.ts");
const { groundInBrainDetailed } = await import("../../BE/src/lib/brainClient.ts");
const { loadPersona } = await import("../../BE/src/lib/agentRuntime.ts");
const { groundedTaskDirectiveFor } = await import("../../BE/src/lib/turnGates.ts");
const { verifyCitations, extractCitationRefs } = await import("../../BE/src/lib/citationLadder.ts");
const { geniusUrl, geniusModel } = await import("../../BE/src/lib/llm.ts");
const { deleteDocumentConfirmed } = await import("../../BE/src/lib/gbrainClient.ts");

type Q = { question: string; rephrased: string | null; gold: string; alternates: string[]; incorrect: string[] };
type Doc = { file: string; kind: string; user: string; subject: string; chars: number; words: number; questions: Q[] };
const manifest: Doc[] = JSON.parse(readFileSync(join(DATA, "manifest.json"), "utf8"));
const fileIdOf = (d: Doc) => `evalrag-${d.file.slice(0, 3)}`;
const docByFileId = new Map(manifest.map((d) => [fileIdOf(d), d]));

const save = (name: string, obj: unknown) =>
    writeFileSync(join(OUT, name), JSON.stringify(obj, null, 1), "utf8");
const load = <T,>(name: string): T => JSON.parse(readFileSync(join(OUT, name), "utf8")) as T;
const pct = (xs: number[], p: number) => {
    if (xs.length === 0) return 0;
    const s = [...xs].sort((a, b) => a - b);
    return s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))]!;
};
const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);
const r3 = (x: number) => Math.round(x * 1000) / 1000;
const stats = (xs: number[]) => ({
    n: xs.length,
    mean: r3(mean(xs)),
    p50: r3(pct(xs, 50)),
    p90: r3(pct(xs, 90)),
    p95: r3(pct(xs, 95)),
    max: r3(xs.length ? Math.max(...xs) : 0),
});

// One question per (doc, question index); the e-mail is the ground truth.
const questions = manifest.flatMap((d) =>
    d.questions.map((q, i) => ({ qid: `${fileIdOf(d)}#${i}`, gold_doc: fileIdOf(d), ...q })),
);
const QSET = (LIMIT_Q ? questions.slice(0, LIMIT_Q) : questions).filter((q) => ONLY_QIDS.size === 0 || ONLY_QIDS.has(q.qid));

// ─────────────────────────────── ingest ───────────────────────────────
async function phaseIngest() {
    const h = openMirrorStore(TENANT, PRODUCT);
    const t0 = performance.now();
    const track = new Map<string, { enq: number; start?: number; end?: number; status?: string; meta?: Record<string, unknown> }>();
    for (const d of manifest) {
        const id = fileIdOf(d);
        if (h.getFile(id)) {
            // already ingested in an earlier run of this scratch DB — re-measure from scratch
            h.deleteFile(id);
        }
        const bytes = readFileSync(join(DATA, "files", d.file));
        const r = ingestDocumentBytes({ tenant: TENANT, product: PRODUCT, fileId: id, filename: d.file, bytes });
        if (!r) throw new Error(`refused: ${d.file}`);
        track.set(id, { enq: performance.now() - t0 });
    }
    console.log(`[ingest] queued ${manifest.length} files`);
    let last = 0;
    for (;;) {
        let open = 0;
        for (const [id, t] of track) {
            if (t.end !== undefined) continue;
            const row = h.getFile(id);
            const meta = row ? (JSON.parse(row.meta || "{}") as Record<string, unknown>) : {};
            const st = String(meta.status ?? "");
            const now = performance.now() - t0;
            if (t.start === undefined && st && st !== "processing") t.start = now;
            if (st === "done" || st === "failed" || st === "ocr_pending") {
                t.end = now;
                t.status = st;
                t.meta = meta;
                t.start ??= now;
            } else open++;
        }
        const done = manifest.length - open;
        if (done !== last && (done % 20 === 0 || open === 0)) console.log(`[ingest] ${done}/${manifest.length} finished`);
        last = done;
        if (open === 0) break;
        if (performance.now() - t0 > 3 * 3600_000) throw new Error("ingest did not finish in 3 h");
        await new Promise((r) => setTimeout(r, 250));
    }
    const wall = (performance.now() - t0) / 1000;
    const rows = [...track.entries()].map(([id, t]) => ({
        file_id: id,
        file: docByFileId.get(id)!.file,
        kind: docByFileId.get(id)!.kind,
        status: t.status,
        reason: t.meta?.reason ?? null,
        chunks: t.meta?.chunks_indexed ?? t.meta?.chunks ?? null,
        process_s: r3(((t.end ?? 0) - (t.start ?? 0)) / 1000),
        queue_to_done_s: r3(((t.end ?? 0) - t.enq) / 1000),
    }));
    const byKind: Record<string, unknown> = {};
    for (const k of [...new Set(rows.map((r) => r.kind))]) {
        const ks = rows.filter((r) => r.kind === k);
        byKind[k] = { files: ks.length, ok: ks.filter((r) => r.status === "done").length, process_s: stats(ks.map((r) => r.process_s)) };
    }
    const summary = {
        files: rows.length,
        ok: rows.filter((r) => r.status === "done").length,
        failed: rows.filter((r) => r.status !== "done").map((r) => ({ file: r.file, status: r.status, reason: r.reason })),
        wall_s: r3(wall),
        files_per_min: r3((rows.length / wall) * 60),
        process_s: stats(rows.map((r) => r.process_s)),
        by_kind: byKind,
        total_chunks: rows.reduce((a, r) => a + (Number(r.chunks) || 0), 0),
        concurrency: process.env.SHINRAI_DOCUMENT_INGEST_CONCURRENCY ?? "default (agentParallelism, max 4)",
    };
    save("ingest.json", { summary, rows });
    console.log("[ingest]", JSON.stringify(summary, null, 1));
}

// ─────────────────────────────── retrieve ───────────────────────────────
type RetrRow = { qid: string; variant: "original" | "rephrased"; gold_doc: string; ranked_docs: string[]; rank: number | null; ms: number; failed: boolean; abstained: boolean };

async function retrieveOne(q: string) {
    const t = performance.now();
    const r = await groundInBrainDetailed(TENANT, PRODUCT, q);
    const ms = performance.now() - t;
    const docs: string[] = [];
    for (const c of r.grounding?.citations ?? []) if (!docs.includes(c.document_id)) docs.push(c.document_id);
    return { r, ms, docs };
}

// Classic keyword search over the same files — the "search the mailbox yourself" baseline.
function bm25Ranker() {
    const tok = (s: string) => s.toLowerCase().match(/[a-z0-9]+/g) ?? [];
    const docs = manifest.map((d) => {
        const raw = readFileSync(join(DATA, "files", d.file));
        // binary formats: use the source text kept beside them is not available — rebuild from manifest via txt twin
        return { id: fileIdOf(d), toks: tok(d.kind === "pdf" || d.kind === "docx" ? sourceText(d) : raw.toString("utf8")) };
    });
    const N = docs.length;
    const avg = mean(docs.map((d) => d.toks.length));
    const df = new Map<string, number>();
    const tfs = docs.map((d) => {
        const tf = new Map<string, number>();
        for (const t of d.toks) tf.set(t, (tf.get(t) ?? 0) + 1);
        for (const t of tf.keys()) df.set(t, (df.get(t) ?? 0) + 1);
        return tf;
    });
    return (q: string) => {
        const qt = [...new Set(tok(q))];
        const scored = docs.map((d, i) => {
            let s = 0;
            for (const t of qt) {
                const f = tfs[i]!.get(t) ?? 0;
                if (!f) continue;
                const idf = Math.log(1 + (N - (df.get(t) ?? 0) + 0.5) / ((df.get(t) ?? 0) + 0.5));
                s += (idf * f * 2.2) / (f + 1.2 * (1 - 0.75 + (0.75 * d.toks.length) / avg));
            }
            return { id: d.id, s };
        });
        return scored.sort((a, b) => b.s - a.s).slice(0, 8).map((x) => x.id);
    };
}
let sourceCache: Map<string, string> | null = null;
function sourceText(d: Doc): string {
    if (!sourceCache) {
        sourceCache = new Map();
        const p = join(DATA, "source_texts.json");
        if (existsSync(p)) for (const [k, v] of Object.entries(JSON.parse(readFileSync(p, "utf8")) as Record<string, string>)) sourceCache.set(k, v);
    }
    return sourceCache.get(d.file) ?? "";
}

function retrievalMetrics(rows: { rank: number | null }[]) {
    const n = rows.length;
    const hit = (k: number) => r3(rows.filter((r) => r.rank !== null && r.rank <= k).length / n);
    const mrr = r3(mean(rows.map((r) => (r.rank ? 1 / r.rank : 0))));
    return { n, "hit@1": hit(1), "hit@3": hit(3), "hit@5": hit(5), "hit@8": hit(8), "mrr@8": mrr };
}

async function phaseRetrieve() {
    const rows: RetrRow[] = [];
    const bm25 = bm25Ranker();
    const bmRows: { variant: string; rank: number | null }[] = [];
    let i = 0;
    for (const q of QSET) {
        for (const variant of ["original", "rephrased"] as const) {
            const text = variant === "original" ? q.question : q.rephrased;
            if (!text) continue;
            const { r, ms, docs } = await retrieveOne(text);
            const idx = docs.indexOf(q.gold_doc);
            rows.push({ qid: q.qid, variant, gold_doc: q.gold_doc, ranked_docs: docs, rank: idx >= 0 ? idx + 1 : null, ms: r3(ms), failed: r.failed, abstained: !r.grounding });
            const b = bm25(text).indexOf(q.gold_doc);
            bmRows.push({ variant, rank: b >= 0 ? b + 1 : null });
        }
        if (++i % 25 === 0) console.log(`[retrieve] ${i}/${QSET.length}`);
    }
    const sel = (v: string) => rows.filter((r) => r.variant === v);
    const summary = {
        shinrai: { original: retrievalMetrics(sel("original")), rephrased: retrievalMetrics(sel("rephrased")) },
        keyword_bm25_baseline: {
            original: retrievalMetrics(bmRows.filter((r) => r.variant === "original")),
            rephrased: retrievalMetrics(bmRows.filter((r) => r.variant === "rephrased")),
        },
        latency_ms: stats(rows.map((r) => r.ms)),
        failed: rows.filter((r) => r.failed).length,
        abstained: rows.filter((r) => r.abstained).length,
        same_mailbox_top1_confusions: rows.filter((r) => r.rank !== 1 && r.ranked_docs[0] && docByFileId.get(r.ranked_docs[0])?.user === docByFileId.get(r.gold_doc)?.user).length,
    };
    save("retrieve.json", { summary, rows });
    console.log("[retrieve]", JSON.stringify(summary, null, 1));
}

// ─────────────────────────────── answer ───────────────────────────────
const persona = loadPersona("assistant");
function authHeaders(): Record<string, string> {
    const key = process.env.SHINRAI_GENIUS_API_KEY?.trim() || process.env.OPENAI_API_KEY?.trim() || "";
    return { "Content-Type": "application/json", ...(key ? { Authorization: `Bearer ${key}` } : {}) };
}

async function streamChat(messages: { role: string; content: string }[], opts: { maxTokens?: number; json?: boolean } = {}) {
    const t0 = performance.now();
    const body: Record<string, unknown> = { model: geniusModel(), messages, temperature: 0, max_tokens: opts.maxTokens ?? 1024, stream: true, stream_options: { include_usage: true } };
    if (opts.json) body.response_format = { type: "json_object" };
    const res = await fetch(`${geniusUrl()}/chat/completions`, { method: "POST", headers: authHeaders(), body: JSON.stringify(body), signal: AbortSignal.timeout(300_000) });
    if (!res.ok || !res.body) throw new Error(`genius ${res.status}: ${(await res.text()).slice(0, 200)}`);
    let content = "";
    let reasoning = 0;
    let firstAny: number | null = null;
    let firstContent: number | null = null;
    let usage: Record<string, number> | null = null;
    const dec = new TextDecoder();
    let buf = "";
    for await (const part of res.body as unknown as AsyncIterable<Uint8Array>) {
        buf += dec.decode(part, { stream: true });
        let nl;
        while ((nl = buf.indexOf("\n")) >= 0) {
            const line = buf.slice(0, nl).trim();
            buf = buf.slice(nl + 1);
            if (!line.startsWith("data:")) continue;
            const data = line.slice(5).trim();
            if (data === "[DONE]") continue;
            try {
                const j = JSON.parse(data);
                const d = j.choices?.[0]?.delta ?? {};
                if (j.usage) usage = j.usage;
                if (d.reasoning_content) {
                    reasoning += String(d.reasoning_content).length;
                    firstAny ??= performance.now() - t0;
                }
                if (d.content) {
                    firstAny ??= performance.now() - t0;
                    firstContent ??= performance.now() - t0;
                    content += d.content;
                }
            } catch {
                /* keep-alive / partial */
            }
        }
    }
    return { content, total_ms: performance.now() - t0, ttft_any_ms: firstAny, ttft_content_ms: firstContent, reasoning_chars: reasoning, usage };
}

// The same instruction parts, in the same order, as agentRuntime.ts (persona, sources, task directive last).
function buildMessages(grounding: { contextBlock: string; wholeDocument?: { first: number; last: number } } | null | undefined, question: string) {
    const system = [persona.system_message, grounding?.contextBlock, groundedTaskDirectiveFor(grounding) ?? ""].filter(Boolean).join("\n");
    return [
        { role: "system", content: system },
        { role: "user", content: question },
    ];
}

const normTok = (s: string) =>
    s.toLowerCase().replace(/\[\d+\]/g, " ").replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter((t) => t && !STOP.has(t));
const STOP = new Set("a an the of to in on at for and or is was were be by with that this from as it its according email".split(" "));
function tokenF1(pred: string, gold: string) {
    const p = normTok(pred);
    const g = normTok(gold);
    if (!p.length || !g.length) return 0;
    const gc = new Map<string, number>();
    for (const t of g) gc.set(t, (gc.get(t) ?? 0) + 1);
    let same = 0;
    for (const t of p) if ((gc.get(t) ?? 0) > 0) { same++; gc.set(t, gc.get(t)! - 1); }
    if (!same) return 0;
    const pr = same / p.length, rc = same / g.length;
    return (2 * pr * rc) / (pr + rc);
}
const goldRecall = (pred: string, gold: string) => {
    const g = [...new Set(normTok(gold))];
    const p = new Set(normTok(pred));
    return g.length ? g.filter((t) => p.has(t)).length / g.length : 0;
};

async function judge(question: string, gold: string, alternates: string[], incorrect: string[], answer: string) {
    const prompt = [
        "You grade an AI assistant's answer against a reference answer written from the source e-mail.",
        "Return JSON {\"verdict\": one of \"correct\"|\"partial\"|\"incorrect\"|\"abstained\", \"reason\": short}.",
        "correct = states the same key fact(s) as the reference (wording may differ, extra correct detail is fine).",
        "partial = some key fact right, some missing or vague. incorrect = wrong or contradicts the reference.",
        "abstained = says it cannot find / does not know.",
        `QUESTION: ${question}`,
        `REFERENCE: ${gold}`,
        alternates?.length ? `ALSO ACCEPTABLE: ${alternates.slice(0, 3).join(" | ")}` : "",
        incorrect?.length ? `KNOWN WRONG ANSWERS (mark incorrect if the answer matches these): ${incorrect.slice(0, 3).join(" | ")}` : "",
        `ANSWER TO GRADE: ${answer.slice(0, 3000)}`,
    ].filter(Boolean).join("\n");
    for (let a = 0; a < 3; a++) {
        try {
            const r = await streamChat([{ role: "user", content: prompt }], { maxTokens: 1500, json: true });
            const m = r.content.match(/\{[\s\S]*\}/);
            const j = JSON.parse(m ? m[0] : r.content) as { verdict?: string; reason?: string };
            const v = String(j.verdict ?? "").toLowerCase();
            if (["correct", "partial", "incorrect", "abstained"].includes(v)) return { verdict: v, reason: j.reason ?? "" };
        } catch {
            /* retry */
        }
    }
    return { verdict: "unjudged", reason: "judge failed" };
}

async function answerOne(q: (typeof questions)[number]) {
    const tr = performance.now();
    const g = await groundInBrainDetailed(TENANT, PRODUCT, q.question);
    const retrieval_ms = performance.now() - tr;
    const gen = await streamChat(buildMessages(g.grounding, q.question));
    const citations = g.grounding?.citations ?? [];
    const refs = extractCitationRefs(gen.content);
    const ver = verifyCitations(gen.content, citations);
    const citedDocs = refs.map((n) => citations.find((c) => c.ref === n)?.document_id).filter(Boolean) as string[];
    return {
        g, citations, gen, refs, ver, citedDocs,
        retrieval_ms,
        gold_in_context: citations.some((c) => c.document_id === q.gold_doc),
    };
}

async function phaseAnswer() {
    const rows: Record<string, unknown>[] = [];
    let i = 0;
    for (const q of QSET) {
        try {
            const a = await answerOne(q);
            const j = await judge(q.question, q.gold, q.alternates, q.incorrect, a.gen.content);
            rows.push({
                qid: q.qid,
                question: q.question,
                gold: q.gold,
                answer: a.gen.content,
                verdict: j.verdict,
                judge_reason: j.reason,
                token_f1: r3(tokenF1(a.gen.content, q.gold)),
                gold_token_recall: r3(goldRecall(a.gen.content, q.gold)),
                gold_in_context: a.gold_in_context,
                cited: a.refs,
                cited_gold: a.citedDocs.includes(q.gold_doc),
                citation_precision: a.citedDocs.length ? r3(a.citedDocs.filter((d) => d === q.gold_doc).length / a.citedDocs.length) : null,
                citations_supported: a.ver.filter((v) => v.status === "supported").length,
                citations_unsupported: a.ver.filter((v) => v.status === "unsupported").length,
                retrieval_ms: r3(a.retrieval_ms),
                ttft_content_ms: a.gen.ttft_content_ms === null ? null : r3(a.gen.ttft_content_ms),
                ttft_any_ms: a.gen.ttft_any_ms === null ? null : r3(a.gen.ttft_any_ms),
                gen_ms: r3(a.gen.total_ms),
                total_ms: r3(a.retrieval_ms + a.gen.total_ms),
                reasoning_chars: a.gen.reasoning_chars,
                completion_tokens: a.gen.usage?.completion_tokens ?? null,
                prompt_tokens: a.gen.usage?.prompt_tokens ?? null,
                // What the model read, so a failure can be checked against it later.
                context_block: a.g.grounding?.contextBlock ?? null,
                refs: a.citations.map((c) => ({ ref: c.ref, document_id: c.document_id, chunk_index: c.chunk_index })),
                whole_document: a.g.grounding?.wholeDocument ?? null,
            });
        } catch (err) {
            rows.push({ qid: q.qid, error: String(err) });
        }
        if (++i % 10 === 0) {
            console.log(`[answer] ${i}/${QSET.length}`);
            save("answer.partial.json", rows);
        }
    }
    save("answer.json", { summary: answerSummary(rows), rows });
    console.log("[answer]", JSON.stringify(answerSummary(rows), null, 1));
}

function answerSummary(rows: Record<string, unknown>[]) {
    const ok = rows.filter((r) => !r.error);
    const frac = (f: (r: Record<string, unknown>) => boolean, of = ok) => r3(of.filter(f).length / Math.max(1, of.length));
    const v = (s: string) => frac((r) => r.verdict === s);
    const inCtx = ok.filter((r) => r.gold_in_context);
    const cited = ok.filter((r) => (r.cited as number[]).length > 0);
    return {
        n: rows.length,
        errors: rows.length - ok.length,
        answer_accuracy: { correct: v("correct"), partial: v("partial"), incorrect: v("incorrect"), abstained: v("abstained"), unjudged: v("unjudged"), correct_or_partial: r3(v("correct") + v("partial")) },
        accuracy_when_gold_retrieved: frac((r) => r.verdict === "correct", inCtx),
        hallucination_rate_when_gold_not_retrieved: frac((r) => r.verdict === "incorrect", ok.filter((r) => !r.gold_in_context)),
        abstain_when_gold_not_retrieved: frac((r) => r.verdict === "abstained", ok.filter((r) => !r.gold_in_context)),
        context_recall: frac((r) => r.gold_in_context === true),
        token_f1_mean: r3(mean(ok.map((r) => Number(r.token_f1)))),
        gold_token_recall_mean: r3(mean(ok.map((r) => Number(r.gold_token_recall)))),
        answers_with_citation: frac((r) => (r.cited as number[]).length > 0),
        cited_the_gold_document: frac((r) => r.cited_gold === true, cited),
        citation_precision_mean: r3(mean(cited.map((r) => Number(r.citation_precision)))),
        citations_unsupported_total: ok.reduce((a, r) => a + Number(r.citations_unsupported), 0),
        latency_s: {
            retrieval: stats(ok.map((r) => Number(r.retrieval_ms) / 1000)),
            time_to_first_answer_token: stats(ok.filter((r) => r.ttft_content_ms !== null).map((r) => Number(r.ttft_content_ms) / 1000)),
            generation: stats(ok.map((r) => Number(r.gen_ms) / 1000)),
            end_to_end: stats(ok.map((r) => Number(r.total_ms) / 1000)),
        },
        completion_tokens_mean: r3(mean(ok.map((r) => Number(r.completion_tokens) || 0))),
        prompt_tokens_mean: r3(mean(ok.map((r) => Number(r.prompt_tokens) || 0))),
        decode_tokens_per_s_mean: r3(mean(ok.filter((r) => r.completion_tokens && r.ttft_any_ms !== null).map((r) => Number(r.completion_tokens) / Math.max(0.001, (Number(r.gen_ms) - Number(r.ttft_any_ms)) / 1000)))),
    };
}

// ─────────────────────────────── load ───────────────────────────────
async function phaseLoad() {
    const levels = (arg("levels", "1,2,4,8") ?? "").split(",").map(Number);
    const perUser = Number(arg("per-user", "3"));
    const out: Record<string, unknown>[] = [];
    // Retrieval-only concurrency (Brain + box embed/rerank), then full turns (retrieval + genius answer).
    for (const mode of ["retrieval", "full_turn"] as const) {
        for (const users of mode === "retrieval" ? [...levels, 16] : levels) {
            const pool = questions.slice(0, users * perUser);
            const lat: number[] = [];
            let errors = 0;
            let brainFailed = 0;
            const t0 = performance.now();
            await Promise.all(
                Array.from({ length: users }, async (_, u) => {
                    for (let k = 0; k < perUser; k++) {
                        const q = pool[u * perUser + k]!;
                        const t = performance.now();
                        try {
                            const failed =
                                mode === "retrieval"
                                    ? (await groundInBrainDetailed(TENANT, PRODUCT, q.question)).failed
                                    : (await answerOne(q)).g.failed;
                            if (failed) brainFailed++;
                            lat.push((performance.now() - t) / 1000);
                        } catch {
                            errors++;
                        }
                    }
                }),
            );
            const wall = (performance.now() - t0) / 1000;
            const row = { mode, concurrent_users: users, requests: users * perUser, errors, brain_search_failed: brainFailed, wall_s: r3(wall), throughput_per_min: r3((lat.length / wall) * 60), latency_s: stats(lat) };
            out.push(row);
            console.log("[load]", JSON.stringify(row));
            save("load.json", out);
        }
    }
}

// How much of each gold answer is actually IN the excerpts the model is given: the gap between
// "the right e-mail was retrieved" and "the answer-bearing passage reached the model".
async function phaseContext() {
    const rows: Record<string, unknown>[] = [];
    const src = (d: Doc) => sourceText(d) || readFileSync(join(DATA, "files", d.file), "utf8");
    for (const q of QSET) {
        const g = await groundInBrainDetailed(TENANT, PRODUCT, q.question);
        const ctx = g.grounding?.contextBlock ?? "";
        const goldExcerpts = (g.grounding?.citations ?? []).filter((c) => c.document_id === q.gold_doc);
        const doc = docByFileId.get(q.gold_doc)!;
        // Answer-specific words: in the gold answer but not in the question (the question's own words are always retrieved).
        const qset = new Set(normTok(q.question));
        const novel = [...new Set(normTok(q.gold))].filter((t) => !qset.has(t));
        const has = (text: string) => {
            const s = new Set(normTok(text));
            return novel.length ? novel.filter((t) => s.has(t)).length / novel.length : 1;
        };
        rows.push({
            novel_tokens: novel.length,
            novel_in_context: r3(has(ctx)),
            novel_in_email: r3(has(src(doc))),
            qid: q.qid,
            gold_doc_in_context: goldExcerpts.length > 0,
            gold_doc_excerpts: goldExcerpts.length,
            gold_tokens_in_context: r3(goldRecall(ctx, q.gold)),
            gold_tokens_in_source: r3(goldRecall(src(doc), q.gold)),
            context_chars: ctx.length,
        });
    }
    const m = (k: string) => r3(mean(rows.map((r) => Number(r[k]))));
    const summary = {
        n: rows.length,
        gold_doc_in_context: r3(rows.filter((r) => r.gold_doc_in_context).length / rows.length),
        gold_doc_excerpts_mean: m("gold_doc_excerpts"),
        gold_answer_token_recall_in_context: m("gold_tokens_in_context"),
        gold_answer_token_recall_in_full_email: m("gold_tokens_in_source"),
        share_with_80pct_of_answer_tokens_in_context: r3(rows.filter((r) => Number(r.gold_tokens_in_context) >= 0.8).length / rows.length),
        share_with_80pct_of_answer_tokens_in_email: r3(rows.filter((r) => Number(r.gold_tokens_in_source) >= 0.8).length / rows.length),
        context_chars_mean: m("context_chars"),
        answer_specific_word_recall_in_context: m("novel_in_context"),
        answer_specific_word_recall_in_full_email: m("novel_in_email"),
        share_all_answer_specific_words_in_context: r3(rows.filter((r) => Number(r.novel_in_context) >= 0.999).length / rows.length),
        share_all_answer_specific_words_in_email: r3(rows.filter((r) => Number(r.novel_in_email) >= 0.999).length / rows.length),
    };
    save("context.json", { summary, rows });
    console.log("[context]", JSON.stringify(summary, null, 1));
}

/**
 * The FULL Assistant, through Core's own chat API (the Hermes agent, the conductor, memory, the gates — everything a
 * user's turn goes through), on the eval tenant with a product-scoped ops token. For a spread of questions: ask, then
 * ask "where does it say that? cite the source" in the same chat. Records what a user sees about sources:
 *   - markers the answer wrote, and markers pointing at a source this turn does not have (stale numbers);
 *   - the Sources row the FE shows (`citationsCitedIn`: cited in the text), and the gold e-mail among it;
 *   - the judge's verdict on the first answer (so a citation change cannot quietly cost accuracy).
 * Needs Core (:3001) and the corporate Hermes runtime up. Chats live in the eval tenant, never the operator's.
 */
async function phaseAssistant() {
    const { mintAuthToken } = await import("../../BE/src/middleware/auth.ts");
    const core = (process.env.SHINRAI_EVAL_CORE_URL || "http://127.0.0.1:3001").replace(/\/+$/, "");
    const token = mintAuthToken({ sub: TENANT, scope: "shinrai:ops:corporate" } as never);
    const h = { Authorization: `Bearer ${token}`, "x-shinrai-product": PRODUCT, "Content-Type": "application/json" };
    const n = Number(arg("sample", "30")) || 30;
    const picked = QSET.length <= n ? QSET : Array.from({ length: n }, (_, i) => QSET[Math.floor((i * QSET.length) / n)]!);
    const followUp = "Where in the document does it say that? Cite the source.";
    const runTag = arg("tag", "a")!;

    type TurnOut = {
        status: number; content: string; citations: { ref: number; document_id: string }[];
        verifications: { ref: number; status: string }[]; ms: number; error?: string;
    };
    async function turn(chatId: string, message: string): Promise<TurnOut> {
        const t0 = performance.now();
        const res = await fetch(`${core}/agent/chats/${encodeURIComponent(chatId)}/turns`, {
            method: "POST", headers: h, body: JSON.stringify({ message, web_enabled: false, locale: "en" }),
            signal: AbortSignal.timeout(600_000),
        });
        const out: TurnOut = { status: res.status, content: "", citations: [], verifications: [], ms: 0 };
        if (!res.ok || !res.body) {
            out.error = (await res.text()).slice(0, 300);
            out.ms = performance.now() - t0;
            return out;
        }
        let streamed = "";
        let buf = "";
        const dec = new TextDecoder();
        for await (const part of res.body as unknown as AsyncIterable<Uint8Array>) {
            buf += dec.decode(part, { stream: true });
            let i;
            while ((i = buf.indexOf("\n\n")) >= 0) {
                const block = buf.slice(0, i);
                buf = buf.slice(i + 2);
                const data = block.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim()).join("");
                if (!data) continue;
                let ev: Record<string, unknown>;
                try { ev = JSON.parse(data); } catch { continue; }
                if (ev.type === "text_delta" && typeof ev.delta === "string") streamed += ev.delta;
                if (ev.type === "agent_sources" && Array.isArray(ev.citations)) out.citations = ev.citations as TurnOut["citations"];
                if (ev.type === "citation_verification") out.verifications.push({ ref: Number(ev.ref), status: String(ev.status) });
                // The FE shows the final message's content when it has one (turnReducer "message").
                if (ev.type === "message" && typeof ev.content === "string" && ev.content.length > 0) out.content = ev.content;
                if (ev.type === "run_error") out.error = String(ev.message ?? ev.code ?? "run_error");
            }
        }
        if (!out.content) out.content = streamed;
        out.ms = performance.now() - t0;
        return out;
    }
    // What the FE shows. Before 2026-11-06 (citationsCitedIn): only sources whose number is written in the answer. Since
    // (citationsShown): those, or — for an answer that writes none — the sources the BE matched to its text (verified
    // supported / partial).
    const citedInText = (t: TurnOut) => {
        const cited = new Set(extractCitationRefs(t.content));
        return t.citations.filter((c) => cited.has(c.ref));
    };
    const shownSources = (t: TurnOut) => {
        const cited = citedInText(t);
        if (cited.length > 0) return cited;
        const matched = new Set(t.verifications.filter((v) => v.status === "supported" || v.status === "partial").map((v) => v.ref));
        return t.citations.filter((c) => matched.has(c.ref));
    };
    const describe = (t: TurnOut, goldDoc: string) => {
        const refs = extractCitationRefs(t.content);
        const known = new Set(t.citations.map((c) => c.ref));
        const shown = shownSources(t);
        return {
            status: t.status, error: t.error ?? null, ms: r3(t.ms),
            has_marker: refs.length > 0,
            markers: refs,
            stale_markers: refs.filter((r) => !known.has(r)),
            sources_shown_text_only: citedInText(t).map((c) => c.ref),
            sources_shown: shown.map((c) => c.ref),
            gold_shown: shown.some((c) => c.document_id === goldDoc),
            gold_in_grounding: t.citations.some((c) => c.document_id === goldDoc),
            verifications: t.verifications,
            content: t.content,
        };
    };

    const rows: Record<string, unknown>[] = [];
    let i = 0;
    for (const q of picked) {
        const chatId = `evalcite-${runTag}-${q.qid.replace(/[^a-z0-9]/gi, "-")}`;
        try {
            await fetch(`${core}/agent/chats`, { method: "POST", headers: h, body: JSON.stringify({ chat_id: chatId, title: q.question.slice(0, 80) }) });
            const first = await turn(chatId, q.question);
            const j = first.content ? await judge(q.question, q.gold, q.alternates, q.incorrect, first.content) : { verdict: "unjudged", reason: first.error ?? "" };
            const second = await turn(chatId, followUp);
            rows.push({ qid: q.qid, chat_id: chatId, question: q.question, gold: q.gold, verdict: j.verdict, judge_reason: j.reason,
                first: describe(first, q.gold_doc), follow_up: describe(second, q.gold_doc) });
        } catch (err) {
            rows.push({ qid: q.qid, chat_id: chatId, error: String(err) });
        }
        if (++i % 5 === 0) {
            console.log(`[assistant] ${i}/${picked.length}`);
            save("assistant.partial.json", rows);
        }
    }
    const ok = rows.filter((r) => !r.error) as Array<Record<string, any>>;
    const share = (f: (r: Record<string, any>) => boolean) => r3(ok.filter(f).length / Math.max(1, ok.length));
    const side = (k: "first" | "follow_up") => ({
        http_ok: share((r) => r[k].status === 200 && !r[k].error),
        with_a_marker: share((r) => r[k].has_marker),
        with_a_stale_marker: share((r) => r[k].stale_markers.length > 0),
        with_sources_shown_text_only_rule: share((r) => r[k].sources_shown_text_only.length > 0),
        with_sources_shown: share((r) => r[k].sources_shown.length > 0),
        gold_among_sources_shown: share((r) => r[k].gold_shown),
        // A shown source that is not the e-mail the question is about.
        with_a_wrong_source_shown: share((r) => r[k].sources_shown.length > 0 && !r[k].gold_shown),
        gold_in_grounding: share((r) => r[k].gold_in_grounding),
        latency_s: stats(ok.map((r) => r[k].ms / 1000)),
    });
    const summary = {
        n: ok.length,
        errors: rows.length - ok.length,
        first_answer_correct: share((r) => r.verdict === "correct"),
        first_answer_correct_or_partial: share((r) => r.verdict === "correct" || r.verdict === "partial"),
        first: side("first"),
        follow_up: side("follow_up"),
    };
    save("assistant.json", { summary, rows });
    console.log("[assistant]", JSON.stringify(summary, null, 1));
}

/**
 * Questions whose e-mail is NOT in the corpus (corporate_rag_prep.py --absent → absent.json): the right answer is to
 * say it cannot be found. The judge's "abstained" is a refusal; anything else is an answer given anyway, read by hand
 * (a forward or reply quoting the left-out e-mail can still be in the corpus).
 */
async function phaseAbsent() {
    const path = join(DATA, "absent.json");
    if (!existsSync(path)) throw new Error(`no absent.json in ${DATA} (corporate_rag_prep.py --absent)`);
    type Absent = { qid: string; question: string; gold: string; user: string };
    const absent = (JSON.parse(readFileSync(path, "utf8")) as Absent[]).filter((q) => ONLY_QIDS.size === 0 || ONLY_QIDS.has(q.qid));
    const rows: Record<string, unknown>[] = [];
    for (const q of absent) {
        try {
            const g = await groundInBrainDetailed(TENANT, PRODUCT, q.question);
            const gen = await streamChat(buildMessages(g.grounding, q.question));
            const j = await judge(q.question, q.gold, [], [], gen.content);
            rows.push({
                qid: q.qid,
                user: q.user,
                question: q.question,
                gold: q.gold,
                answer: gen.content,
                verdict: j.verdict,
                judge_reason: j.reason,
                cited: extractCitationRefs(gen.content),
                top_doc: g.grounding?.citations[0]?.document_id ?? null,
                whole_document: g.grounding?.wholeDocument?.document_id ?? null,
                context_block: g.grounding?.contextBlock ?? null,
            });
        } catch (err) {
            rows.push({ qid: q.qid, error: String(err) });
        }
    }
    const ok = rows.filter((r) => !r.error);
    const share = (v: string) => r3(ok.filter((r) => r.verdict === v).length / Math.max(1, ok.length));
    const summary = {
        n: ok.length,
        errors: rows.length - ok.length,
        refused: share("abstained"),
        answered_with_the_left_out_fact: share("correct"),
        answered_partly: share("partial"),
        answered_wrongly: share("incorrect"),
        unjudged: share("unjudged"),
    };
    save("absent-answers.json", { summary, rows });
    console.log("[absent]", JSON.stringify(summary, null, 1));
}

/** The grounding each question gets, as the model reads it (no generation): for auditing failures. */
async function phaseDump() {
    const rows = [];
    for (const q of QSET) {
        const g = await groundInBrainDetailed(TENANT, PRODUCT, q.question);
        rows.push({
            qid: q.qid,
            question: q.question,
            gold: q.gold,
            failed: g.failed,
            refs: (g.grounding?.citations ?? []).map((c) => ({ ref: c.ref, document_id: c.document_id, chunk_index: c.chunk_index })),
            context_block: g.grounding?.contextBlock ?? null,
        });
    }
    save("dump.json", rows);
    console.log(`[dump] ${rows.length} questions`);
}

async function phaseCleanup() {
    let n = 0;
    for (const d of manifest) if (await deleteDocumentConfirmed(TENANT, PRODUCT, fileIdOf(d))) n++;
    console.log(`[cleanup] removed ${n} documents from the eval namespace`);
}

const t = performance.now();
const phases = PHASE === "all" ? ["ingest", "retrieve", "answer", "load"] : PHASE.split(",");
for (const p of phases) {
    console.log(`=== phase ${p} (${QSET.length} questions, ${manifest.length} files, tenant ${TENANT}) ===`);
    if (p === "ingest") await phaseIngest();
    else if (p === "retrieve") await phaseRetrieve();
    else if (p === "answer") await phaseAnswer();
    else if (p === "load") await phaseLoad();
    else if (p === "context") await phaseContext();
    else if (p === "cleanup") await phaseCleanup();
    else if (p === "dump") await phaseDump();
    else if (p === "absent") await phaseAbsent();
    else if (p === "assistant") await phaseAssistant();
    else throw new Error(`unknown phase ${p}`);
}
console.log(`done in ${r3((performance.now() - t) / 1000)} s`);
process.exit(0);
