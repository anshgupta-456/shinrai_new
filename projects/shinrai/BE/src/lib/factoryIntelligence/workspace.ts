/**
 * Factory Workspace — drawing browser / projects / jobs / history folders.
 */

import type { Product } from "../product.ts";
import { listCases, getCase, getJobSnapshot } from "./factoryRuntime.ts";
import type {
    DrawingReviewStatus,
    FactoryFolder,
    FactoryWorkspaceItem,
} from "./types.ts";

function reviewStatusFromJob(jobId: string | null): DrawingReviewStatus {
    if (!jobId) return "not_started";
    const job = getJobSnapshot(jobId);
    if (!job) return "unknown";
    if (job.status === "failed") return "failed";
    if (job.quote_ready || job.readiness === "quote_ready") return "quote_ready";
    if (job.readiness === "review_required") return "review_required";
    if (job.status === "needs_clarify" || job.clarify.length > 0) return "needs_clarify";
    if (["extracting", "emitting", "rendering", "pending"].includes(job.status)) return "in_review";
    if (job.status === "ready") return "review_required";
    return "unknown";
}

function folderOf(stage: string): FactoryFolder {
    const s = String(stage || "");
    if (
        s === "email" ||
        s === "drawings" ||
        s === "files" ||
        s === "sketch" ||
        s === "quotes" ||
        s === "approvals"
    ) {
        return s;
    }
    return "recent";
}

export function listFactoryWorkspace(
    tenantId: string,
    product: Product,
    opts: { folder?: FactoryFolder | "all"; limit?: number } = {},
): FactoryWorkspaceItem[] {
    const limit = opts.limit ?? 100;
    const cases = listCases(tenantId, product, limit * 2);
    const items = cases.map((c) => {
        const item: FactoryWorkspaceItem = {
            case_id: c.case_id,
            title: c.title_en || c.title_ja || c.case_id,
            customer: c.customer_en || c.customer_ja || "",
            tier: c.tier,
            stage: c.stage,
            folder: folderOf(c.stage),
            priority: c.priority,
            job_id: c.job_id,
            review_status: reviewStatusFromJob(c.job_id),
            due: c.due,
            updated_at: c.updated_at,
        };
        return item;
    });
    const filtered =
        !opts.folder || opts.folder === "all"
            ? items
            : items.filter((i) => i.folder === opts.folder);
    return filtered
        .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))
        .slice(0, limit);
}

export function getFactoryMetadata(
    tenantId: string,
    product: Product,
    caseId: string,
): {
    case: ReturnType<typeof getCase>;
    workspace: FactoryWorkspaceItem | null;
    job: ReturnType<typeof getJobSnapshot>;
} {
    const detail = getCase(tenantId, product, caseId);
    const all = listFactoryWorkspace(tenantId, product, { limit: 500 });
    const workspace = all.find((w) => w.case_id === caseId) || null;
    const job = getJobSnapshot(detail?.job_id || workspace?.job_id || null);
    return { case: detail, workspace, job };
}
