/**
 * Factory Reports — deterministic markdown from QA / job snapshots.
 */

import { randomUUID } from "node:crypto";
import { getJobSnapshot } from "./factoryRuntime.ts";
import { runFactoryQa } from "./qa.ts";
import { buildDrawingView } from "./drawing.ts";
import type { FactoryReport, JobSnapshot } from "./types.ts";

const reports = new Map<string, FactoryReport[]>();

export function buildFactoryReport(input: {
    kind: FactoryReport["kind"];
    job_id: string;
    case_id?: string | null;
}): { ok: boolean; report: FactoryReport | null; error?: string } {
    const job = getJobSnapshot(input.job_id);
    if (!job) return { ok: false, report: null, error: "job_not_found" };

    const qa = runFactoryQa(input.job_id);
    const drawing = buildDrawingView(input.job_id);
    const title =
        input.kind === "qa"
            ? `QA Report — ${job.ir_summary.title || job.job_id}`
            : input.kind === "engineering"
              ? `Engineering Report — ${job.ir_summary.title || job.job_id}`
              : input.kind === "inspection"
                ? `Inspection Report — ${job.ir_summary.title || job.job_id}`
                : `Review Summary — ${job.ir_summary.title || job.job_id}`;

    const lines: string[] = [
        `# ${title}`,
        "",
        `- Job: \`${job.job_id}\``,
        `- Status: ${job.status}`,
        `- Readiness: ${job.readiness}`,
        `- Quote ready: ${job.quote_ready ? "yes" : "no"}`,
        `- Revision: ${job.ir_summary.revision || "—"}`,
        `- Entities / features / holes: ${job.ir_summary.entity_count} / ${job.ir_summary.feature_count} / ${job.ir_summary.hole_count}`,
        "",
    ];

    if (input.kind === "qa" || input.kind === "inspection") {
        lines.push("## Findings", "");
        if (!qa.findings.length) lines.push("_No findings._", "");
        for (const f of qa.findings) {
            lines.push(`- **[${f.severity}]** (${f.category}) ${f.message}`);
        }
        lines.push("");
    }

    if (input.kind === "engineering" || input.kind === "review_summary") {
        lines.push("## Drawing", "");
        if (drawing.drawing) {
            lines.push(
                `- Review status: ${drawing.drawing.review_status}`,
                `- Title: ${drawing.drawing.title || "—"}`,
                "",
            );
        }
        lines.push("## Clarify", "");
        if (!job.clarify.length) lines.push("_None._", "");
        for (const c of job.clarify) {
            lines.push(`- ${String(c.message || c.prompt || JSON.stringify(c)).slice(0, 300)}`);
        }
        lines.push("");
        lines.push("## Annotations", "");
        const anns = drawing.annotations || [];
        if (!anns.length) lines.push("_None._", "");
        for (const a of anns.slice(0, 40)) {
            lines.push(`- (${a.kind}) ${a.text}`);
        }
        lines.push("");
    }

    if (input.kind === "review_summary") {
        lines.push("## Pipeline history", "");
        for (const h of job.pipeline_history.slice(-15)) {
            lines.push(`- ${h.at}: ${h.stage}${h.detail ? ` — ${h.detail}` : ""}`);
        }
        lines.push("");
    }

    const report: FactoryReport = {
        report_id: `fr_${randomUUID().slice(0, 10)}`,
        kind: input.kind,
        case_id: input.case_id || null,
        job_id: input.job_id,
        title,
        markdown: lines.join("\n"),
        created_at: new Date().toISOString(),
    };

    const key = input.case_id || input.job_id;
    const list = reports.get(key) || [];
    list.unshift(report);
    reports.set(key, list.slice(0, 50));
    return { ok: true, report };
}

export function listFactoryReports(caseOrJobId: string): FactoryReport[] {
    return [...(reports.get(caseOrJobId) || [])];
}

export function compareRevisions(jobId: string): {
    ok: boolean;
    current: string | null;
    revisions: Array<{ revision: string; at: string; note?: string }>;
    delta: {
        revision_count: number;
        from: string | null;
        to: string | null;
        notes: string[];
        ir_summary: JobSnapshot["ir_summary"];
    } | null;
    error?: string;
} {
    const job = getJobSnapshot(jobId);
    if (!job) {
        return { ok: false, current: null, revisions: [], delta: null, error: "job_not_found" };
    }
    const revs = [...job.revisions].sort((a, b) => a.at.localeCompare(b.at));
    const from = revs[0]?.revision || null;
    const to = revs[revs.length - 1]?.revision || job.ir_summary.revision;
    const notes = revs.map((r) => r.note || r.revision).filter(Boolean);
    return {
        ok: true,
        current: job.ir_summary.revision,
        revisions: revs,
        delta: {
            revision_count: revs.length,
            from,
            to,
            notes,
            ir_summary: job.ir_summary,
        },
    };
}

export function _resetFactoryReportsForTests(): void {
    reports.clear();
}
