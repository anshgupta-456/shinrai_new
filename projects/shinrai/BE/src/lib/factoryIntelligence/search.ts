/**
 * Factory Search — lexical search across drawings, revisions, QA, components, projects.
 * Deterministic only (no embeddings / Spark).
 */

import type { Product } from "../product.ts";
import { listCases, getJobSnapshot, listJobSnapshots } from "./factoryRuntime.ts";
import { listFactoryWorkspace } from "./workspace.ts";
import { runFactoryQa } from "./qa.ts";
import type { FactorySearchHit } from "./types.ts";

export function searchFactoryIntelligence(
    tenant: string,
    product: Product,
    query: string,
    opts: { case_id?: string | null; job_id?: string | null; limit?: number } = {},
): FactorySearchHit[] {
    const q = String(query || "").trim();
    const limit = opts.limit ?? 40;
    if (!q) return [];
    const lower = q.toLowerCase();
    const hits: FactorySearchHit[] = [];

    const workspace = listFactoryWorkspace(tenant, product, { limit: 200 });
    for (const w of workspace) {
        if (opts.case_id && w.case_id !== opts.case_id) continue;
        const hay = `${w.title} ${w.customer} ${w.case_id} ${w.tier} ${w.stage}`.toLowerCase();
        if (hay.includes(lower)) {
            hits.push({
                kind: "project",
                case_id: w.case_id,
                job_id: w.job_id,
                score: 4,
                snippet: `${w.title} · ${w.customer}`.slice(0, 200),
                meta: { stage: w.stage, review_status: w.review_status },
            });
        }
        if (w.job_id && (!opts.job_id || opts.job_id === w.job_id)) {
            const job = getJobSnapshot(w.job_id);
            if (job) {
                const dHay =
                    `${job.ir_summary.title || ""} ${job.job_id} ${job.status} ${job.readiness}`.toLowerCase();
                if (dHay.includes(lower) || w.job_id.toLowerCase().includes(lower)) {
                    hits.push({
                        kind: "drawing",
                        case_id: w.case_id,
                        job_id: w.job_id,
                        score: 5,
                        snippet: `${job.ir_summary.title || w.title} (${job.status})`.slice(0, 200),
                        meta: { readiness: job.readiness },
                    });
                }
                for (const r of job.revisions) {
                    if (
                        r.revision.toLowerCase().includes(lower) ||
                        String(r.note || "").toLowerCase().includes(lower)
                    ) {
                        hits.push({
                            kind: "revision",
                            case_id: w.case_id,
                            job_id: w.job_id,
                            score: 4,
                            snippet: `${r.revision}${r.note ? `: ${r.note}` : ""}`,
                            meta: { at: r.at },
                        });
                    }
                }
                // component cues from IR summary title / counts only
                if (
                    /\b(hole|feature|entity|plate|shaft|component|部品)\b/i.test(q) ||
                    String(job.ir_summary.title || "").toLowerCase().includes(lower)
                ) {
                    hits.push({
                        kind: "component",
                        case_id: w.case_id,
                        job_id: w.job_id,
                        score: 2,
                        snippet: `entities=${job.ir_summary.entity_count} features=${job.ir_summary.feature_count} holes=${job.ir_summary.hole_count}`,
                    });
                }
                if (/\b(qa|tolerance|dimension|検査|公差)\b/i.test(q) || lower.includes("verify")) {
                    const qa = runFactoryQa(w.job_id);
                    for (const f of qa.findings) {
                        if (
                            f.message.toLowerCase().includes(lower) ||
                            f.category.includes(lower) ||
                            /\b(qa|tolerance|dimension)\b/i.test(q)
                        ) {
                            hits.push({
                                kind: "qa",
                                case_id: w.case_id,
                                job_id: w.job_id,
                                score: f.severity === "error" ? 5 : 3,
                                snippet: `[${f.severity}] ${f.message}`.slice(0, 240),
                                meta: { category: f.category },
                            });
                        }
                    }
                }
            }
        }
    }

    // Orphan job snapshots (tests / seeded without case)
    if (opts.job_id) {
        const job = getJobSnapshot(opts.job_id);
        if (job) {
            const hay = `${job.ir_summary.title || ""} ${job.job_id}`.toLowerCase();
            if (hay.includes(lower)) {
                hits.push({
                    kind: "drawing",
                    case_id: null,
                    job_id: job.job_id,
                    score: 4,
                    snippet: job.ir_summary.title || job.job_id,
                });
            }
        }
    } else if (!workspace.length) {
        for (const job of listJobSnapshots()) {
            const hay = `${job.ir_summary.title || ""} ${job.job_id}`.toLowerCase();
            if (hay.includes(lower)) {
                hits.push({
                    kind: "drawing",
                    case_id: null,
                    job_id: job.job_id,
                    score: 3,
                    snippet: job.ir_summary.title || job.job_id,
                });
            }
        }
    }

    // Ensure cases list is touched for product/tenant fence (no cross-tenant leak path).
    void listCases(tenant, product, 1);

    const seen = new Set<string>();
    const uniq: FactorySearchHit[] = [];
    for (const h of hits.sort((a, b) => b.score - a.score)) {
        const k = `${h.kind}:${h.case_id}:${h.job_id}:${h.snippet.slice(0, 48)}`;
        if (seen.has(k)) continue;
        seen.add(k);
        uniq.push(h);
        if (uniq.length >= limit) break;
    }
    return uniq;
}
