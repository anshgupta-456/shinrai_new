/**
 * Factory Memory — related drawings, reports, inspections, workspace context.
 */

import type { Product } from "../product.ts";
import { getCase, getJobSnapshot } from "./factoryRuntime.ts";
import { listFactoryWorkspace } from "./workspace.ts";
import { listFactoryReports } from "./reports.ts";
import { runFactoryQa } from "./qa.ts";
import type { FactoryMemory, FactoryWorkspaceItem } from "./types.ts";

export function buildFactoryMemory(
    tenant: string,
    product: Product,
    caseId: string,
): FactoryMemory {
    const all = listFactoryWorkspace(tenant, product, { limit: 200 });
    const current = all.find((c) => c.case_id === caseId) || null;
    const detail = getCase(tenant, product, caseId);
    const jobId = detail?.job_id || current?.job_id || null;
    const job = getJobSnapshot(jobId);

    const related_drawings = findRelated(current, all).slice(0, 12);
    const related_reports = [
        ...listFactoryReports(caseId),
        ...(jobId ? listFactoryReports(jobId) : []),
    ].slice(0, 20);

    const previous_inspections = jobId ? runFactoryQa(jobId).findings.slice(0, 30) : [];

    const engineering_references: string[] = [];
    if (job?.ir_summary.revision) {
        engineering_references.push(`revision:${job.ir_summary.revision}`);
    }
    if (job?.ir_summary.title) {
        engineering_references.push(`title:${job.ir_summary.title}`);
    }
    for (const r of job?.revisions || []) {
        engineering_references.push(`rev_hist:${r.revision}`);
    }
    if (current?.customer) {
        engineering_references.push(`customer:${current.customer}`);
    }

    return {
        case_id: caseId,
        related_drawings,
        related_reports,
        previous_inspections,
        workspace_context: {
            product,
            stage: current?.stage || detail?.stage || null,
            folder: current?.folder || null,
            job_id: jobId,
            review_status: current?.review_status || null,
            readiness: job?.readiness || null,
            quote_ready: job?.quote_ready ?? null,
            tier: current?.tier || detail?.tier || null,
            customer: current?.customer || detail?.customer_en || detail?.customer_ja || null,
        },
        engineering_references: engineering_references.slice(0, 40),
    };
}

function findRelated(
    current: FactoryWorkspaceItem | null,
    all: FactoryWorkspaceItem[],
): FactoryWorkspaceItem[] {
    if (!current) return all.slice(0, 5);
    const tokens = tokenize(`${current.title} ${current.customer}`);
    return all
        .filter((c) => c.case_id !== current.case_id)
        .map((c) => ({
            c,
            score: tokenize(`${c.title} ${c.customer}`).filter((t) => tokens.includes(t)).length,
        }))
        .filter((x) => x.score > 0)
        .sort((a, b) => b.score - a.score)
        .map((x) => x.c);
}

function tokenize(s: string): string[] {
    return String(s || "")
        .toLowerCase()
        .split(/[^a-z0-9\u3040-\u30ff\u4e00-\u9faf]+/i)
        .filter((t) => t.length >= 2);
}
